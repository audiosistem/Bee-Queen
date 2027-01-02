# -*- coding: utf-8 -*-
"""Generic Auto Sync Subtitles for Kodi, imported from SubStudio 1.0.54.

SubStudio implements timing alignment of an external SRT against the subtitle
track embedded in the playing video (HTTP/debrid MKV and the tmdbm:// Usenet VFS
used by TMDb Movies), with an OpenSubtitles another-language SRT as fallback.
In SubStudio that logic is reachable only from its own subtitle dialog and is
tuned around TMDb Movies.

This module keeps the same alignment engine (subtitle_sync.py, mkv_remote.py,
mkv_live.py) but attaches it to script.stream.watcher's playback monitor, so it
runs automatically for EVERY video plugin (and direct files / VOD), not only
TMDb Movies. Only confident matches replace the active subtitle timing.
"""
import json
import os
import re
import sys
import threading
import time
from urllib.parse import parse_qs, unquote, urlsplit

_LIB_DIR = os.path.dirname(os.path.abspath(__file__))
if _LIB_DIR not in sys.path:
    sys.path.insert(0, _LIB_DIR)

try:
    import xbmc
    import xbmcgui
    import xbmcvfs
except ImportError:  # allows offline unit tests on a PC without Kodi
    xbmc = None
    xbmcgui = None
    xbmcvfs = None

try:
    import requests
except ImportError:
    requests = None

subtitle_sync = None
mkv_remote = None
mkv_live = None
try:
    import subtitle_sync as _ss
    subtitle_sync = _ss
except Exception:
    pass
try:
    import mkv_remote as _mr
    mkv_remote = _mr
except Exception:
    pass
try:
    import mkv_live as _ml
    mkv_live = _ml
except Exception:
    pass

ADDON_NAME = 'StreamWatcher Auto Sync'
TOLERANCE_OPTIONS = (0, 100, 200, 300, 400, 500)
TARGET_EXT = ('.srt',)
MAX_TARGET_BYTES = 20 * 1024 * 1024
OS_REST_HEADERS = {'User-Agent': 'HotSubtitlesV1'}
ALLOWED_ALT_LANGS = ('en', 'fr', 'es', 'de', 'it', 'pt', 'ru')


def log(message, level=None):
    if xbmc is None:
        return
    try:
        lvl = level if level is not None else xbmc.LOGINFO
        xbmc.log('[StreamWatcher/Sync] {0}'.format(message), lvl)
    except Exception:
        pass


def notify(message, duration=3200):
    if xbmcgui is None:
        return
    try:
        xbmcgui.Dialog().notification(ADDON_NAME, message, xbmcgui.NOTIFICATION_INFO, duration)
    except Exception:
        pass


def translate(path):
    try:
        return xbmcvfs.translatePath(path)
    except Exception:
        try:
            return xbmc.translatePath(path)
        except Exception:
            return path


def read_text(path):
    """Decode an SRT with the SubStudio decoder (UTF-8/UTF-16/ANSI)."""
    try:
        with open(path, 'rb') as handle:
            raw = handle.read()
    except Exception:
        return ''
    if not raw or len(raw) > MAX_TARGET_BYTES:
        return ''
    if subtitle_sync is not None:
        try:
            text = subtitle_sync.decode_subtitle_bytes(raw)
            if text and '-->' in text:
                return text.lstrip('\ufeff')
        except Exception:
            pass
    for enc in ('utf-8-sig', 'utf-16', 'cp1250', 'iso-8859-2', 'latin-1'):
        try:
            text = raw.decode(enc)
            if '-->' in text:
                return text.lstrip('\ufeff')
        except Exception:
            continue
    return ''


def _iter_files(folder, max_age=7200):
    if not folder or not os.path.isdir(folder):
        return
    now = time.time()
    try:
        for name in os.listdir(folder):
            if not name.lower().endswith(TARGET_EXT):
                continue
            full = os.path.join(folder, name)
            try:
                st = os.stat(full)
            except Exception:
                continue
            if st.st_size <= 0 or st.st_size > MAX_TARGET_BYTES:
                continue
            if now - st.st_mtime > max_age:
                continue
            yield full, st.st_mtime
    except Exception:
        pass


def target_folders():
    folders = [
        translate('special://temp/tmdbmovies_subs/'),
        translate('special://temp/substudio_subs/'),
        translate('special://profile/addon_data/service.subtitles.substudio/'),
        translate('special://temp/'),
    ]
    return [f for f in folders if f]


def active_subtitle_names():
    """Names of the subtitle tracks currently attached by Kodi."""
    names = set()
    try:
        player = xbmc.Player()
        for name in (player.getAvailableSubtitleStreams() or []):
            if name:
                names.add(os.path.basename(str(name)).lower())
    except Exception:
        pass
    try:
        resp = xbmc.executeJSONRPC(json.dumps({
            'jsonrpc': '2.0', 'method': 'Player.GetSubtitles',
            'params': {'playerid': 1}, 'id': 1,
        }))
        data = json.loads(resp)
        for sub in (data.get('result') or {}).get('subtitles') or []:
            name = sub.get('name')
            if name:
                names.add(os.path.basename(str(name)).lower())
    except Exception:
        pass
    return names


def find_target_subtitle(playback_start=0.0, names=None):
    """Find the external SRT currently active for the playing video."""
    names = names or set()
    candidates = []
    for folder in target_folders():
        for path, mtime in _iter_files(folder):
            candidates.append((mtime, path))
    if not candidates:
        return '', ''
    candidates.sort(reverse=True)
    # 1) exact match to a name reported by Kodi's player
    for mtime, path in candidates:
        if os.path.basename(path).lower() in names:
            return path, read_text(path)
    # 2) partial match (Kodi sometimes strips the extension or adds a suffix)
    for mtime, path in candidates:
        stem = os.path.splitext(os.path.basename(path))[0].lower()
        if any(stem in name or name in stem for name in names if len(name) > 4):
            return path, read_text(path)
    # 3) most recent SRT written at/after playback start (or very recently)
    floor = max(0.0, float(playback_start or 0.0) - 45.0)
    for mtime, path in candidates:
        if mtime >= floor:
            return path, read_text(path)
    return '', ''


def http_link(raw_link):
    link = str(raw_link or '').split('|', 1)[0].strip()
    if link.lower().startswith(('http://', 'https://')):
        return link
    return ''


def is_p2p(link):
    """Skip TorrServer/P2P loopback streams: no cheap HTTP Range read-ahead."""
    try:
        parts = urlsplit(str(link or ''))
        host = (parts.hostname or '').lower()
        if host in ('127.0.0.1', 'localhost', '::1', '0.0.0.0'):
            return True
        query = parse_qs(parts.query)
        if '/stream/' in (parts.path or '') and 'link' in query and 'index' in query:
            return True
    except Exception:
        pass
    return False


def vfs_link(raw_link):
    if mkv_live is None:
        return ''
    try:
        return mkv_live.vfs_link(raw_link)
    except Exception:
        return ''


def track_score(track):
    name = str(track.get('name') or '').lower()
    if 'forced' in name or 'commentary' in name:
        return -1
    try:
        cues = int(track.get('cues') or track.get('lines') or 0)
    except Exception:
        cues = 0
    if cues and cues < 8:
        return -1
    score = 100000 if 'sdh' not in name else 0
    return score + min(cues, 10000)


def pick_tracks(tracks, require_index=False, limit=2):
    ranked = []
    seen = set()
    for track in tracks or []:
        try:
            number = int(track.get('num') or 0)
        except Exception:
            continue
        if number <= 0 or number in seen:
            continue
        if require_index:
            try:
                if int(track.get('cues') or 0) < 8:
                    continue
            except Exception:
                continue
        score = track_score(track)
        if score < 0:
            continue
        seen.add(number)
        ranked.append((score, number))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [number for _score, number in ranked[:limit]]


def reference_from_http(link, stop_event=None):
    """Read an embedded SRT track from an HTTP/debrid MKV via Range requests."""
    if mkv_remote is None or not link or is_p2p(link):
        return ''
    try:
        mkv = mkv_remote.probe(link)
        mkv.wait_rate_limit = True
        tracks = [{'num': t.get('num'), 'name': t.get('name') or '',
                   'cues': t.get('cue_count') or 0} for t in mkv.text_tracks()]
        for track_num in pick_tracks(tracks, require_index=False, limit=2):
            if stop_event is not None and stop_event.is_set():
                return ''
            text, _ = mkv_remote.fetch_track_srt(link, track_num)
            if text and '-->' in text:
                return text
    except Exception as exc:
        log('HTTP embedded reference unavailable: {0}'.format(exc))
    return ''


def reference_from_vfs(link, stop_event=None):
    """Read an embedded SRT track from TMDb Movies tmdbm:// Usenet VFS."""
    if mkv_live is None or not link:
        return ''
    try:
        info = mkv_live.probe(link)
        for track_num in pick_tracks(info.get('tracks') or [], require_index=True, limit=1):
            if stop_event is not None and stop_event.is_set():
                return ''
            text, _stats = mkv_live.extract_ahead(link, track_num)
            if text and '-->' in text:
                return text
    except Exception as exc:
        log('Usenet VFS embedded reference unavailable: {0}'.format(exc))
    return ''


def reference_from_opensubtitles(imdb_id, exclude_lang='', stop_event=None):
    """Another-language SRT from OpenSubtitles REST as generic timing reference."""
    if requests is None or not imdb_id:
        return ''
    imdb_digits = str(imdb_id).replace('tt', '').strip()
    if not imdb_digits.isdigit():
        return ''
    try:
        url = 'https://rest.opensubtitles.org/search/imdbid-{0}'.format(imdb_digits)
        resp = requests.get(url, timeout=12, headers=OS_REST_HEADERS)
        if not resp.ok:
            return ''
        for item in (resp.json() or [])[:12]:
            if stop_event is not None and stop_event.is_set():
                return ''
            lang = str(item.get('SubLanguageID') or '').lower()
            if lang and lang not in ALLOWED_ALT_LANGS:
                continue
            if exclude_lang and lang == str(exclude_lang).lower():
                continue
            sub_url = item.get('SubDownloadLink')
            if not sub_url:
                continue
            try:
                dl = requests.get(sub_url, timeout=15, headers=OS_REST_HEADERS)
                if not dl.ok or b'<html' in dl.content.lower():
                    continue
                text = ''
                if subtitle_sync is not None:
                    text = subtitle_sync.decode_subtitle_bytes(dl.content)
                if not text:
                    text = dl.content.decode('utf-8', 'replace')
                if text and '-->' in text:
                    log('Timing reference from OpenSubtitles ({0})'.format(lang or 'alt'))
                    return text
            except Exception:
                continue
    except Exception as exc:
        log('OpenSubtitles reference unavailable: {0}'.format(exc))
    return ''


def _imdb_id():
    for label in ('VideoPlayer.IMDBNumber', 'ListItem.Property(imdb_id)'):
        try:
            val = str(xbmc.getInfoLabel(label) or '').strip()
            if val.startswith('tt') and val[2:].isdigit():
                return val
            if val.isdigit():
                return 'tt' + val
        except Exception:
            pass
    return ''


def _language_of(path):
    base = os.path.basename(str(path or '')).lower()
    parts = re.split(r'[._\-\s]+', base)
    for part in parts:
        if part in ALLOWED_ALT_LANGS or part in ('ro', 'rum', 'romanian'):
            return 'ro' if part.startswith('ro') else part
    return ''


def _write_srt(path, text):
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(text.lstrip('\ufeff'))


def sync_once(settings, stop_event=None, playback_start=0.0):
    """Run one generic subtitle sync pass. Returns a short status string."""
    if subtitle_sync is None or xbmc is None:
        return 'unavailable'
    player = xbmc.Player()
    raw_link = ''
    try:
        raw_link = player.getPlayingFile()
    except Exception:
        pass
    target_path, target_text = find_target_subtitle(playback_start)
    if not target_path or not target_text:
        return 'no_target'
    tolerance = int(settings.get('tolerance', 300))
    alt_mode = str(settings.get('alt_lang', 'auto')).lower()
    hide_notifications = bool(settings.get('hide_notifications', False))

    reference = ''
    link_http = http_link(raw_link)
    link_vfs = '' if link_http else vfs_link(raw_link)
    if link_http:
        reference = reference_from_http(link_http, stop_event)
    elif link_vfs:
        reference = reference_from_vfs(link_vfs, stop_event)
    if not reference and alt_mode != 'off':
        reference = reference_from_opensubtitles(_imdb_id(), _language_of(target_path), stop_event)
    if not reference:
        log('No readable timing reference for {0}'.format(raw_link[:160]))
        return 'no_reference'
    if stop_event is not None and stop_event.is_set():
        return 'cancelled'

    try:
        result = subtitle_sync.sync_srt(target_text, reference, tolerance_ms=tolerance)
    except Exception as exc:
        log('Alignment failed: {0}'.format(exc))
        return 'error'
    status = result.get('status')
    log('track={0} status={1} scale={2:.6f} shift={3:.0f}ms score={4:.3f} cues={5}'.format(
        os.path.basename(target_path), status, float(result.get('scale', 1.0)),
        float(result.get('shift_ms', 0.0)), float(result.get('score', 0.0)),
        result.get('cues', 0)))
    if status != 'synced':
        if status == 'not_needed' and not hide_notifications:
            notify('Auto Sync: timing already matches')
        return status

    out_folder = translate('special://temp/stream_watcher_subs/')
    base = os.path.splitext(os.path.basename(target_path))[0]
    out_path = os.path.join(out_folder, base + '_synced.srt')
    try:
        _write_srt(out_path, result.get('srt') or target_text)
        player.setSubtitles(out_path)
        player.showSubtitles(True)
    except Exception as exc:
        log('Could not activate synced subtitle: {0}'.format(exc))
        return 'activate_failed'
    if not hide_notifications:
        detail = ''
        shift = float(result.get('shift_ms', 0.0))
        scale = float(result.get('scale', 1.0))
        if abs(shift) >= 50:
            detail += ' {0:+.0f} ms'.format(shift)
        if abs(scale - 1.0) >= 0.0005:
            detail += ' (x{0:.4f})'.format(scale)
        notify('Auto Sync: subtitle synchronized' + detail)
    return 'synced'


class SubtitleSyncController(object):
    """Run SubStudio-derived auto sync in a daemon thread on every video playback."""

    def __init__(self, settings_getter):
        self.settings_getter = settings_getter
        self.stop_event = threading.Event()
        self.thread = None
        self.run_token = 0

    def cancel(self):
        self.run_token += 1
        self.stop_event.set()
        self.thread = None

    def start(self, is_live=False):
        settings = self.settings_getter() or {}
        if not bool(settings.get('enabled', True)):
            return
        if is_live and not bool(settings.get('include_live', False)):
            return
        if subtitle_sync is None:
            log('Alignment engine unavailable', xbmc.LOGWARNING if xbmc else None)
            return
        self.cancel()
        stop_event = self.stop_event
        token = self.run_token
        playback_start = time.time()

        def worker():
            try:
                # Plugins (TMDb Movies, SubStudio, etc.) often attach the
                # downloaded subtitle 2-8 seconds after onAVStarted.
                for _ in range(30):
                    if stop_event.is_set() or token != self.run_token:
                        return
                    if find_target_subtitle(playback_start, active_subtitle_names())[0]:
                        break
                    stop_event.wait(1.0)
                if stop_event.is_set() or token != self.run_token:
                    return
                sync_once(settings, stop_event, playback_start)
            except Exception as exc:
                log('Background sync error: {0}'.format(exc))

        self.thread = threading.Thread(target=worker, daemon=True)
        self.thread.name = 'StreamWatcherSubSync'
        self.thread.start()
