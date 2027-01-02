# -*- coding: utf-8 -*-
"""BQ Widget Cache Provider (universal, per-skin).

Serves pre-captured Home widget directory listings from a local JSON cache.
Every item is rebuilt as a real Kodi ListItem with native video info labels
(title, plot, year, rating, studio, duration, uniqueid, ...) and all original
custom properties, so the skin's widget labels/plots and helper scripts work
exactly as with the live widget plugins - but with zero network at startup.

Works with any skin that stores Home widget sources in
script-skinshortcuts-includes.xml in one of these forms:
    <content ...>plugin://... or addons://...</content>          (Reloaded, Aeon)
    <param name="content" value="plugin://..."/>                 (Beeflix)
    <param name="widgetPath" value="plugin://..."/>              (Bingie)

URLs:
    plugin://plugin.video.bqwidgetcache/?widget=w001        serve cached widget
    plugin://plugin.video.bqwidgetcache/?action=refresh     capture + patch active skin
    plugin://plugin.video.bqwidgetcache/?action=revert      restore dynamic widgets
    plugin://plugin.video.bqwidgetcache/?action=status      write widgets_status.txt
Optional parameters (for preparing another skin folder while Kodi runs):
    &skin_dir=<abs path to skin folder>&profile_dir=<abs path to userdata>&reload=0
"""
import hashlib
import json
import os
import re
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse

import xbmc
import xbmcgui
import xbmcplugin
import xbmcvfs

ADDON_NAME = 'BQ Widgeturi Instant'
MAX_ITEMS = 30
CACHE_PREFIX = 'plugin://plugin.video.bqwidgetcache/?widget='
CONTENT_RE = re.compile(
    r'(?P<indent>[ \t]*)<content(?P<attrs>[^>]*)>(?P<body>.*?)</content>', re.S)
PARAM_CONTENT_RE = re.compile(
    r'(<param name="content" value=")(?P<val>[^"]*)(")')
PARAM_WP_RE = re.compile(
    r'(<param name="widgetPath" value=")(?P<val>[^"]*)(")')

# Exact field set accepted by Kodi's FileItem JSON-RPC (no 'label'/'file'/'path').
LIST_PROPS = [
    'art', 'thumbnail', 'fanart', 'title', 'plot', 'rating', 'year',
    'tagline', 'showtitle', 'customproperties', 'duration', 'genre',
    'studio', 'director', 'premiered', 'votes', 'trailer', 'dateadded',
    'lastplayed', 'playcount', 'cast', 'country', 'writer', 'tag',
    'uniqueid', 'set', 'setid', 'sorttitle', 'originaltitle', 'season',
    'episode', 'firstaired', 'imdbnumber', 'mpaa', 'description',
    'album', 'artist',
]
# Fields forwarded to ListItem.setInfo('video', ...).
VIDEO_INFO_KEYS = (
    'title', 'plot', 'year', 'rating', 'tagline', 'duration',
    'genre', 'studio', 'director', 'premiered', 'votes', 'trailer',
    'dateadded', 'lastplayed', 'playcount', 'cast', 'country', 'writer',
    'tag', 'set', 'setid', 'sorttitle', 'originaltitle',
    'season', 'episode', 'firstaired', 'imdbnumber', 'mpaa', 'description',
    'album', 'artist',
)
KEEP_ART = {
    'poster', 'tvshow.poster', 'thumb', 'icon', 'fanart', 'landscape',
    'clearlogo', 'banner', 'clearart', 'discart', 'keyart',
}


def _log(msg):
    xbmc.log('[BQ Widget Cache] {0}'.format(msg), level=xbmc.LOGINFO)


def _notify(msg):
    xbmc.executebuiltin('Notification({0},{1},4000,special://skin/icon.png)'.format(
        ADDON_NAME, str(msg).replace(',', ' ').replace('"', '')))


def _read(path):
    if not path or not os.path.isfile(path):
        return ''
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()


def _write(path, text):
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def _rpc(method, params):
    try:
        payload = json.dumps({'jsonrpc': '2.0', 'method': method,
                              'params': params, 'id': 1})
        return json.loads(xbmc.executeJSONRPC(payload))
    except Exception as exc:
        _log('JSON-RPC {0} failed: {1}'.format(method, exc))
        return {}


# ---------------------------------------------------------------------------
# Skin paths
# ---------------------------------------------------------------------------

def _find_includes(skin_dir, hash_file):
    folder = ''
    try:
        for pair in json.loads(_read(hash_file)):
            if (isinstance(pair, list) and len(pair) >= 2
                    and isinstance(pair[0], str)
                    and pair[0].lower().endswith('script-skinshortcuts-includes.xml')):
                parts = pair[0].replace('\\', '/').split('/')
                if len(parts) >= 2:
                    folder = parts[-2]
                break
    except Exception:
        folder = ''
    candidates = ([folder] if folder else []) + ['1080i', '16x9', '720p', '1080p']
    for name in candidates:
        path = os.path.join(skin_dir, name, 'script-skinshortcuts-includes.xml')
        if os.path.isfile(path):
            return path
    return ''


def _paths(skin_dir=None, profile_dir=None):
    if not skin_dir:
        skin_dir = xbmcvfs.translatePath('special://skin/')
    if not profile_dir:
        profile_dir = xbmcvfs.translatePath('special://profile/')
    skin_dir = os.path.normpath(skin_dir)
    profile_dir = os.path.normpath(profile_dir)
    skin_id = os.path.basename(skin_dir)
    hash_file = os.path.join(profile_dir, 'addon_data', 'script.skinshortcuts',
                             skin_id + '.hash')
    return {
        'skin_dir': skin_dir,
        'skin_id': skin_id,
        'profile_dir': profile_dir,
        'hash_file': hash_file,
        'includes': _find_includes(skin_dir, hash_file),
        'backup': os.path.join(skin_dir, 'widgets_dynamic.xml'),
        'cache_json': os.path.join(skin_dir, 'widgets_cache.json'),
        'cache_dir': os.path.join(skin_dir, 'widgets_cache'),
        'legacy': os.path.join(skin_dir, 'widgets_static_cache.json'),
        'diag': os.path.join(skin_dir, 'widgets_diag.txt'),
        'status': os.path.join(skin_dir, 'widgets_status.txt'),
    }


# ---------------------------------------------------------------------------
# Widget reference parsing (3 skinshortcuts styles)
# ---------------------------------------------------------------------------

def _clean_source(raw):
    """Turn a skinshortcuts widget value into the real plugin/addons URL."""
    url = raw.replace('&amp;', '&').strip()
    url = re.sub(r'([?&])reload=[^&]*(?=&|$)', r'\1', url)
    url = re.sub(r'(?:\$INFO|%24INFO)(?:\[|%5B).*$', '', url)
    while '&&' in url:
        url = url.replace('&&', '&')
    url = url.replace('?&', '?')
    url = re.sub(r'[?&]+$', '', url)
    return url


def _target_for(url):
    if url.startswith('addons://sources/audio'):
        return 'music'
    if url.startswith('addons://sources/executable') or \
            url.startswith('plugin://plugin.program.'):
        return 'programs'
    return 'videos'


def _add_param_ref(out, raw, kind):
    val = raw.replace('&amp;', '&').strip()
    if val.startswith(CACHE_PREFIX):
        out.append({'kind': kind, 'raw': raw, 'cached': True, 'dynamic': False,
                    'target': _target_for(val)})
    elif val.startswith('plugin://') or val.startswith('addons://'):
        out.append({'kind': kind, 'raw': raw, 'source': _clean_source(raw),
                    'cached': False, 'dynamic': True, 'target': _target_for(val)})


def _refs(text):
    out = []
    if not text:
        return out
    for m in CONTENT_RE.finditer(text):
        body = ' '.join(m.group('body').split())
        tm = re.search(r'target="([^"]*)"', m.group('attrs'))
        target = tm.group(1) if tm else ''
        if body.startswith(CACHE_PREFIX):
            out.append({'kind': 'content', 'raw': body, 'cached': True,
                        'dynamic': False, 'target': target})
        elif body.startswith('<item'):
            continue
        elif 'plugin://' in body or 'addons://' in body:
            out.append({'kind': 'content', 'raw': body, 'source': _clean_source(body),
                        'cached': False, 'dynamic': True,
                        'target': target or _target_for(body)})
    for m in PARAM_CONTENT_RE.finditer(text):
        _add_param_ref(out, m.group('val'), 'param_content')
    for m in PARAM_WP_RE.finditer(text):
        _add_param_ref(out, m.group('val'), 'param_widgetPath')
    return out


def _transform(text, url_to_wid):
    """Replace dynamic widget sources with cache URLs. Returns (text, stats)."""
    stats = {'replaced': 0, 'skipped': 0}

    def sub_content(m):
        body = ' '.join(m.group('body').split())
        if body.startswith(CACHE_PREFIX) or body.startswith('<item'):
            return m.group(0)
        if 'plugin://' not in body and 'addons://' not in body:
            return m.group(0)
        wid = url_to_wid.get(_clean_source(body))
        if not wid:
            stats['skipped'] += 1
            return m.group(0)
        stats['replaced'] += 1
        return '{0}<content{1}>{2}{3}</content>'.format(
            m.group('indent'), m.group('attrs'), CACHE_PREFIX + wid, m.group('indent'))

    def sub_param(m):
        raw = m.group('val')
        val = raw.replace('&amp;', '&').strip()
        if val.startswith(CACHE_PREFIX):
            return m.group(0)
        if not (val.startswith('plugin://') or val.startswith('addons://')):
            return m.group(0)
        wid = url_to_wid.get(_clean_source(raw))
        if not wid:
            stats['skipped'] += 1
            return m.group(0)
        stats['replaced'] += 1
        return m.group(1) + CACHE_PREFIX + wid + m.group(3)

    new_text = CONTENT_RE.sub(sub_content, text)
    new_text = PARAM_CONTENT_RE.sub(sub_param, new_text)
    new_text = PARAM_WP_RE.sub(sub_param, new_text)
    return new_text, stats


def _update_hash(P):
    path = P['hash_file']
    if not os.path.isfile(path) or not P['includes']:
        _log('Hash update skipped: no hash file for {0}'.format(P['skin_id']))
        return False
    try:
        data = json.loads(_read(path))
        h = hashlib.md5()
        with open(P['includes'], 'rb') as f:
            for chunk in iter(lambda: f.read(16384), b''):
                h.update(chunk)
        digest = h.hexdigest()
        changed = False
        for pair in data:
            if (isinstance(pair, list) and len(pair) >= 2
                    and isinstance(pair[0], str)
                    and pair[0].lower().endswith('script-skinshortcuts-includes.xml')):
                if pair[1] != digest:
                    pair[1] = digest
                    changed = True
        if changed:
            _write(path, json.dumps(data, indent=4))
            _log('Updated skinshortcuts hash for {0} -> {1}'.format(P['skin_id'], digest))
        return changed
    except Exception as exc:
        _log('Hash update skipped: {0}'.format(exc))
        return False


# ---------------------------------------------------------------------------
# Capture helpers
# ---------------------------------------------------------------------------

def _is_pagination(item):
    label = str(item.get('label') or item.get('title') or '').strip().lower()
    cp = item.get('customproperties') or {}
    if cp.get('item.page') or cp.get('page'):
        return True
    if any(tok in label for tok in ('nextpage', 'next page', 'more...', 'pagina urm')):
        return True
    if any('nextpage' in str(v).lower() for v in (item.get('art') or {}).values()):
        return True
    return False


def _trim_item(item):
    """Keep every metadata field, drop bulky contextmenu/script props."""
    out = dict(item)
    art = out.get('art') or {}
    out['art'] = {k: v for k, v in art.items()
                  if k in KEEP_ART or not re.match(r'^fanart\d+$', k)}
    cp = out.get('customproperties') or {}
    out['customproperties'] = {
        k: v for k, v in cp.items()
        if not k.lower().startswith(('contextmenuaction(', 'contextmenulabel('))
    }
    return out


def _capture(url):
    resp = _rpc('Files.GetDirectory', {'directory': url, 'properties': LIST_PROPS})
    files = (resp.get('result') or {}).get('files') or []
    items, extras, seen = [], [], set()
    for item in files[:MAX_ITEMS + 8]:
        if not item.get('file'):
            continue
        key = (str(item.get('label') or item.get('title') or ''),
               str(item.get('file') or ''))
        if key in seen:
            continue
        seen.add(key)
        trimmed = _trim_item(item)
        # Keep the "Next page" item at the end, like original TMDbHelper widgets.
        if _is_pagination(item):
            extras.append(trimmed)
        elif len(items) < MAX_ITEMS:
            items.append(trimmed)
    items.extend(extras)
    return items


def _dbtype(item):
    cp = item.get('customproperties') or {}
    raw = str(item.get('type') or cp.get('dbtype') or
               cp.get('item.tmdb_type') or '').lower()
    mapping = {'tv': 'tvshow', 'tvshow': 'tvshow', 'show': 'tvshow',
               'movie': 'movie', 'episode': 'episode', 'set': 'set',
               'season': 'season', 'album': 'album', 'artist': 'artist',
               'song': 'song', 'musicvideo': 'musicvideo'}
    return mapping.get(raw, '')


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

def refresh(capture_only=False, skin_dir=None, profile_dir=None, do_reload=True):
    """Capture every dynamic widget source and repoint includes to local cache."""
    P = _paths(skin_dir, profile_dir)
    if not P['includes']:
        _log('No script-skinshortcuts-includes.xml found in {0}'.format(P['skin_dir']))
        if do_reload:
            _notify('Lipseste script-skinshortcuts-includes.xml')
        return False
    backup = _read(P['backup'])
    current = _read(P['includes'])
    backup_dyn = any(r['dynamic'] for r in _refs(backup))
    current_dyn = any(r['dynamic'] for r in _refs(current))
    if backup_dyn:
        dynamic = backup
    elif current_dyn:
        dynamic = current
    else:
        _log('Nothing dynamic to capture for {0}'.format(P['skin_id']))
        if do_reload:
            _notify('Nimic de actualizat (deja in cache)')
        return False
    if not backup_dyn:
        _write(P['backup'], dynamic)

    order, seen = [], {}
    for r in _refs(dynamic):
        if not r['dynamic']:
            continue
        src = r['source']
        if not src or src in seen:
            continue
        wid = 'w{0:03d}'.format(len(order) + 1)
        seen[src] = wid
        order.append((src, wid, r.get('target') or _target_for(src)))

    widgets = {}
    for src, wid, target in order:
        items = _capture(src)
        widgets[wid] = {'source': src, 'target': target, 'items': items}
        _log('Captured {0} items for {1} {2} -> {3}'.format(
            len(items), P['skin_id'], wid, src[:110]))

    valid = {wid: w for wid, w in widgets.items() if w['items']}
    if not valid:
        _log('Capture failed for all {0} widgets of {1}; cache untouched'.format(
            len(order), P['skin_id']))
        if do_reload:
            _notify('Captura a esuat - cache-ul vechi a fost pastrat')
        return False

    if os.path.isdir(P['cache_dir']):
        for name in os.listdir(P['cache_dir']):
            if name.endswith('.json'):
                try:
                    os.remove(os.path.join(P['cache_dir'], name))
                except Exception:
                    pass
    updated = time.strftime('%Y-%m-%d %H:%M:%S')
    index = {'version': 3, 'skin': P['skin_id'], 'updated_at': updated,
             'widgets': {wid: {'source': w['source'], 'target': w['target'],
                               'count': len(w['items'])}
                         for wid, w in valid.items()}}
    _write(P['cache_json'], json.dumps(index, ensure_ascii=True))
    for wid, w in valid.items():
        _write(os.path.join(P['cache_dir'], wid + '.json'),
               json.dumps(w['items'], ensure_ascii=True))
    total = sum(len(w['items']) for w in valid.values())
    stats = {'version': 1, 'updated_at': updated,
             'urls': {w['source']: len(w['items']) for wid, w in valid.items()},
             'items': total, 'cached_art': 0}
    _write(P['legacy'], json.dumps(stats, indent=1, ensure_ascii=True))
    _log('Cache written for {0}: {1} widgets / {2} items (failed: {3})'.format(
        P['skin_id'], len(valid), total, len(widgets) - len(valid)))
    if capture_only:
        return True

    new_text, st = _transform(dynamic, {w['source']: wid for wid, w in valid.items()})
    _write(P['includes'], new_text)
    _update_hash(P)
    _log('Patched includes for {0}: replaced={1} skipped={2}'.format(
        P['skin_id'], st['replaced'], st['skipped']))
    if do_reload:
        _notify('Widgeturi actualizate: {0} iteme'.format(total))
        threading.Timer(1.5, lambda: xbmc.executebuiltin('ReloadSkin()')).start()
    return True


def apply_cache(limit=None, reload_skin=True, skin_dir=None, profile_dir=None):
    """Repoint dynamic widget refs to already-captured local cache IDs."""
    P = _paths(skin_dir, profile_dir)
    if not os.path.isfile(P['cache_json']):
        _notify('Ruleaza mai intai refresh-ul cache-ului')
        return False
    cache = json.loads(_read(P['cache_json']))
    widgets = cache.get('widgets') or {}
    url_to_wid = {w.get('source'): wid for wid, w in widgets.items()
                  if w.get('count', 0) > 0}
    current = _read(P['includes'])
    if not any(r['dynamic'] for r in _refs(current)):
        _log('Already cached: nothing dynamic in {0}'.format(P['skin_id']))
        return True
    dynamic = _read(P['backup']) or current
    if limit is not None:
        # Apply to at most `limit` refs (used for step-by-step testing).
        urls = [w.get('source') for w in widgets.values() if w.get('count', 0) > 0]
        if urls:
            url_to_wid = {urls[0]: url_to_wid[urls[0]]}
    new_text, st = _transform(dynamic, url_to_wid)
    if st['replaced']:
        _write(P['includes'], new_text)
        _update_hash(P)
        _log('Applied cache to {0} widget refs for {1}'.format(st['replaced'], P['skin_id']))
        if reload_skin:
            threading.Timer(1.2, lambda: xbmc.executeBuiltin('ReloadSkin()')).start()
    return st['replaced'] > 0


def selfheal(skin_dir=None, profile_dir=None, do_reload=True):
    """Re-apply existing cache if skinshortcuts regenerated dynamic widget refs.

    Never touches the network: only repoints refs whose source is already in
    widgets_cache.json. Used by service.py at startup (any skin).
    """
    P = _paths(skin_dir, profile_dir)
    if not P['includes'] or not os.path.isfile(P['cache_json']):
        return False
    current = _read(P['includes'])
    if not any(r['dynamic'] for r in _refs(current)):
        return False
    try:
        cache = json.loads(_read(P['cache_json']))
    except Exception:
        return False
    widgets = cache.get('widgets') or {}
    url_to_wid = {w.get('source'): wid for wid, w in widgets.items()
                  if w.get('count', 0) > 0}
    new_text, st = _transform(current, url_to_wid)
    if not st['replaced']:
        return False
    _write(P['includes'], new_text)
    _update_hash(P)
    _log('Self-heal applied cache to {0} refs for {1}'.format(st['replaced'], P['skin_id']))
    if do_reload:
        threading.Timer(1.0, lambda: xbmc.executebuiltin('ReloadSkin()')).start()
    return True


def revert(skin_dir=None, profile_dir=None, do_reload=True):
    """Restore the pristine dynamic includes file from widgets_dynamic.xml."""
    P = _paths(skin_dir, profile_dir)
    backup = _read(P['backup'])
    if not backup:
        _notify('Nu exista backup dinamic')
        return False
    _write(P['includes'], backup)
    _update_hash(P)
    _log('Reverted {0} to dynamic widgets'.format(P['skin_id']))
    if do_reload:
        _notify('Widgeturi revenite la dinamic')
        threading.Timer(1.2, lambda: xbmc.executeBuiltin('ReloadSkin()')).start()
    return True


def status(skin_dir=None, profile_dir=None):
    P = _paths(skin_dir, profile_dir)
    refs = _refs(_read(P['includes']))
    cached = sum(1 for r in refs if r['cached'])
    dynamic = [r['source'] for r in refs if r['dynamic']]
    idx = {}
    try:
        idx = json.loads(_read(P['cache_json'])).get('widgets') or {}
    except Exception:
        idx = {}
    missing = [wid for wid in idx
               if not os.path.isfile(os.path.join(P['cache_dir'], wid + '.json'))]
    lines = [
        'skin: {0}'.format(P['skin_id']),
        'includes: {0}'.format(P['includes']),
        'hash: {0}'.format(P['hash_file']),
        'cached_refs: {0}'.format(cached),
        'dynamic_refs: {0}'.format(len(dynamic)),
        'cache_widgets: {0}'.format(len(idx)),
        'cache_items: {0}'.format(sum(int(m.get('count') or 0) for m in idx.values())),
        'missing_cache_files: {0}'.format(','.join(missing) or '-'),
        'backup: {0}'.format('yes' if os.path.isfile(P['backup']) else 'no'),
    ]
    for src in dynamic:
        lines.append('  dynamic: ' + src)
    _write(P['status'], '\n'.join(lines))
    _log('STATUS ' + ' | '.join(lines[:8]))
    return lines


def patch_pagination(skin_dir=None, profile_dir=None):
    """Add missing 'Next page' items to already captured widget caches."""
    P = _paths(skin_dir, profile_dir)
    if not os.path.isfile(P['cache_json']):
        return False
    index = json.loads(_read(P['cache_json']))
    added = 0
    for wid, meta in (index.get('widgets') or {}).items():
        src = meta.get('source') or ''
        part = os.path.join(P['cache_dir'], wid + '.json')
        if not os.path.isfile(part):
            continue
        if not src.startswith(('plugin://', 'addons://')):
            continue
        try:
            items = json.loads(_read(part))
        except Exception:
            continue
        if any(_is_pagination(x) for x in items):
            continue
        existing = {str(x.get('file') or '') for x in items}
        resp = _rpc('Files.GetDirectory', {'directory': src, 'properties': LIST_PROPS})
        files = (resp.get('result') or {}).get('files') or []
        extra = [_trim_item(x) for x in files
                 if _is_pagination(x) and str(x.get('file') or '') not in existing]
        if extra:
            items.extend(extra)
            _write(part, json.dumps(items, ensure_ascii=True))
            meta['count'] = len(items)
            added += len(extra)
            _log('Added {0} Next page item(s) to {1}'.format(len(extra), wid))
    _write(P['cache_json'], json.dumps(index, ensure_ascii=True))
    _log('Pagination patch complete for {0}: {1} Next page items'.format(
        P['skin_id'], added))
    _notify('Next page adaugat: {0} widgeturi'.format(added))
    threading.Timer(1.2, lambda: xbmc.executebuiltin('ReloadSkin()')).start()
    return True


def _as_int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _as_list(value):
    if isinstance(value, list):
        return [str(v) for v in value if v not in (None, '')]
    return [str(value)] if value not in (None, '') else []


def _apply_video_info(li, info):
    """Write the video labels through InfoTagVideo setters (Kodi 21) instead of the
    deprecated ListItem.setInfo('video', ...): same labels, no deprecation warning per
    item and a faster widget refresh. Falls back to setInfo only if the tag is missing."""
    try:
        tag = li.getVideoInfoTag()
    except Exception:
        tag = None
    if tag is None:
        try:
            li.setInfo('video', info)
        except Exception as exc:
            _log('setInfo fallback for {0}: {1}'.format(str(info.get('title') or '')[:40], exc))
        return

    votes = _as_int(info.get('votes')) if info.get('votes') not in (None, '') else 0
    if info.get('rating') not in (None, ''):
        try:
            tag.setRating(_as_float(info['rating']), votes, 'imdb', True)
        except Exception as exc:
            _log('setRating fallback: {0}'.format(exc))
    if info.get('votes') not in (None, ''):
        try:
            tag.setVotes(votes)
        except Exception as exc:
            _log('setVotes fallback: {0}'.format(exc))

    text_setters = (
        ('title', 'setTitle'), ('originaltitle', 'setOriginalTitle'),
        ('sorttitle', 'setSortTitle'), ('plot', 'setPlot'),
        ('tagline', 'setTagLine'), ('mpaa', 'setMpaa'),
        ('premiered', 'setPremiered'), ('firstaired', 'setFirstAired'),
        ('trailer', 'setTrailer'), ('dateadded', 'setDateAdded'),
        ('lastplayed', 'setLastPlayed'), ('tvshowtitle', 'setTvShowTitle'),
        ('set', 'setSet'), ('imdbnumber', 'setIMDBNumber'),
        ('album', 'setAlbum'), ('mediatype', 'setMediaType'),
    )
    for key, setter in text_setters:
        val = info.get(key)
        if val in (None, ''):
            continue
        fn = getattr(tag, setter, None)
        if fn is None:
            continue
        try:
            fn(str(val))
        except Exception as exc:
            _log('{0} fallback: {1}'.format(setter, exc))

    list_setters = (
        ('genre', 'setGenres'), ('country', 'setCountries'),
        ('director', 'setDirectors'), ('writer', 'setWriters'),
        ('studio', 'setStudios'), ('tag', 'setTags'),
        ('artist', 'setArtists'),
    )
    for key, setter in list_setters:
        vals = _as_list(info.get(key))
        if not vals:
            continue
        fn = getattr(tag, setter, None)
        if fn is None:
            continue
        try:
            fn(vals)
        except Exception as exc:
            _log('{0} fallback: {1}'.format(setter, exc))

    int_setters = (
        ('year', 'setYear'), ('season', 'setSeason'),
        ('episode', 'setEpisode'), ('playcount', 'setPlaycount'),
        ('setid', 'setSetId'), ('top250', 'setTop250'),
        ('userrating', 'setUserRating'), ('dbid', 'setDbId'),
    )
    for key, setter in int_setters:
        val = info.get(key)
        if val in (None, ''):
            continue
        fn = getattr(tag, setter, None)
        if fn is None:
            continue
        try:
            fn(_as_int(val))
        except Exception as exc:
            _log('{0} fallback: {1}'.format(setter, exc))

    if info.get('duration') not in (None, ''):
        try:
            tag.setDuration(_as_int(info['duration']))
        except Exception as exc:
            _log('setDuration fallback: {0}'.format(exc))

    cast = info.get('cast')
    if isinstance(cast, list) and cast:
        # Kodi 21: InfoTagVideo.setCast() accepts only xbmc.Actor objects
        # (xbmc.Actor(name, role, order, thumbnail)) - plain dicts are rejected.
        actor_cls = getattr(xbmc, 'Actor', None)
        if actor_cls is None:
            return
        actors = []
        for entry in cast:
            try:
                if isinstance(entry, dict):
                    name = entry.get('name') or entry.get('title')
                    if not name:
                        continue
                    order = entry.get('order')
                    actors.append(actor_cls(
                        str(name),
                        str(entry.get('role') or ''),
                        _as_int(order) if order not in (None, '') else -1,
                        str(entry.get('thumbnail') or '')))
                elif entry not in (None, ''):
                    actors.append(actor_cls(str(entry)))
            except Exception:
                continue
        if actors:
            try:
                tag.setCast(actors)
            except Exception:
                pass


def _make_listitem(item):
    label = str(item.get('label') or item.get('title') or '')
    li = xbmcgui.ListItem(label=label)
    li.setLabel(label)
    li.setLabel2(str(item.get('label2') or ''))

    art = {k: v for k, v in (item.get('art') or {}).items()
           if isinstance(v, str) and v}
    if item.get('thumbnail') and 'thumb' not in art:
        art['thumb'] = item['thumbnail']
    if item.get('fanart') and 'fanart' not in art:
        art['fanart'] = item['fanart']
    # Cai locale sub forma image://special://... nu se incarca direct ca
    # texturi (CImageLoader esueaza pe fisierul-cache); pastram calea
    # special:// simpla, rezolvata direct de Kodi.
    for _k, _v in list(art.items()):
        if isinstance(_v, str) and _v.startswith('image://special://'):
            art[_k] = _v[len('image://'):]
    # Itemuri de addon (widgeturi System): iconul real sta in thumb, iar
    # 'icon' e placeholder-ul DefaultAddon.png, absent din media acestui skin.
    # Promoveaza thumb-ul real la poster/icon, altfel tile-urile raman gri.
    _thumb_real = art.get('thumb') or item.get('thumbnail') or ''
    if _thumb_real and 'DefaultAddon' not in _thumb_real:
        if not art.get('poster'):
            art['poster'] = _thumb_real
        if not art.get('icon') or 'DefaultAddon' in art.get('icon', ''):
            art['icon'] = _thumb_real
    if art:
        li.setArt(art)

    info = {}
    for key in VIDEO_INFO_KEYS:
        val = item.get(key)
        if val in (None, '', [], {}, -1):
            continue
        if isinstance(val, list):
            out = []
            for entry in val:
                if isinstance(entry, dict):
                    name = entry.get('name') or entry.get('title')
                    if name:
                        out.append(str(name))
                elif entry not in (None, ''):
                    out.append(str(entry))
            if out:
                info[key] = out
        elif isinstance(val, dict):
            continue
        else:
            info[key] = str(val)
    dbtype = _dbtype(item)
    if dbtype:
        info['mediatype'] = dbtype
    # Duration is returned only inside customproperties by TMDbHelper.
    cp = item.get('customproperties') or {}
    if 'duration' not in info and str(cp.get('duration.mins', '')).isdigit():
        info['duration'] = str(int(cp['duration.mins']) * 60)
    # Keep the raw cast (dicts with name/role/thumbnail/order): the generic loop above
    # flattens lists to names, which would drop the roles and thumbnails.
    raw_cast = item.get('cast')
    if isinstance(raw_cast, list) and raw_cast:
        info['cast'] = raw_cast
    if item.get('showtitle'):
        info['tvshowtitle'] = str(item['showtitle'])
    if info:
        _apply_video_info(li, info)
    uid = item.get('uniqueid')
    if isinstance(uid, dict) and uid:
        clean_uid = {}
        for uid_type, uid_val in uid.items():
            if isinstance(uid_val, str) and uid_val:
                clean_uid[str(uid_type)] = uid_val
        default_uid = ('tmdb' if 'tmdb' in clean_uid else
                       'imdb' if 'imdb' in clean_uid else
                       'tvdb' if 'tvdb' in clean_uid else '')
        if clean_uid:
            tag = None
            try:
                tag = li.getVideoInfoTag()
            except Exception:
                tag = None
            # Kodi Matrix: ListItem has NO setUniqueID() (singular); the
            # typed IDs live on InfoTagVideo. Without this, cached items only
            # expose imdbnumber -> "unknown", so auto-trailer helpers that
            # read Container.ListItem.UniqueId(tmdb) stop firing.
            done = False
            if tag is not None and hasattr(tag, 'setUniqueIDs'):
                try:
                    tag.setUniqueIDs(clean_uid, default_uid)
                    done = True
                except Exception as exc:
                    _log('setUniqueIDs fallback for {0}: {1}'.format(label[:40], exc))
            if not done and hasattr(li, 'setUniqueIDs'):
                try:
                    li.setUniqueIDs(clean_uid, default_uid)
                    done = True
                except Exception as exc:
                    _log('ListItem.setUniqueIDs fallback for {0}: {1}'.format(
                        label[:40], exc))
            if not done:
                setter = tag if tag is not None and hasattr(tag, 'setUniqueID') else li
                if hasattr(setter, 'setUniqueID'):
                    for uid_type, uid_val in clean_uid.items():
                        try:
                            setter.setUniqueID(uid_val, uid_type)
                        except Exception:
                            pass

    for key, val in cp.items():
        if val not in (None, ''):
            try:
                li.setProperty(str(key), str(val))
            except Exception:
                pass
    if dbtype:
        li.setProperty('dbtype', dbtype)
    return li


def serve(widget_id, skin_dir=None):
    P = _paths(skin_dir)
    part = os.path.join(P['cache_dir'], widget_id + '.json')
    try:
        if os.path.isfile(part):
            items = json.loads(_read(part))
        else:
            # Backward compatibility with the monolithic v2 cache.
            cache = json.loads(_read(P['cache_json']))
            items = (cache.get('widgets') or {}).get(widget_id, {}).get('items') or []
    except Exception as exc:
        _log('Cache read error for {0}: {1}'.format(widget_id, exc))
        return False
    if not items:
        _log('Empty cache for {0}'.format(widget_id))
        return False
    handle = int(sys.argv[1]) if len(sys.argv) > 1 else -1
    xbmcplugin.setContent(handle, 'videos')
    for item in items:
        path = str(item.get('file') or '')
        if not path:
            continue
        li = _make_listitem(item)
        is_folder = str(item.get('filetype') or '').lower() == 'directory'
        xbmcplugin.addDirectoryItem(handle, path, li, isFolder=is_folder,
                                    totalItems=len(items))
    xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)
    return True


def diag(skin_dir=None, profile_dir=None):
    P = _paths(skin_dir, profile_dir)
    labels = [
        'Container(301).ListItem.Label', 'Container(301).ListItem.Title',
        'Container(301).ListItem.Plot', 'Container(301).ListItem.DBType',
        'Container(301).ListItem.Year', 'Container(301).ListItem.Rating',
        'Container(301).ListItem.Duration(mins)',
        'Container(301).ListItem.Studio',
        'Container(301).ListItem.UniqueId(tmdb)',
        'Container(301).ListItem.Property(dbtype)',
        'Container(301).ListItem.Property(Plot)',
        'Container(301).ListItem.Property(Year)',
        'Container(301).ListItem.Property(widget)',
        '$VAR[WidgetTitle]', '$VAR[WidgetPlot]', '$VAR[WidgetSubLabel]',
        'Window(Home).Property(TMDbHelper.ListItem.Title)',
        'Window(Home).Property(TMDbHelper.ListItem.Studio)',
        'Window(Home).Property(TMDbHelper.ListItem.IMDb_Rating)',
    ]
    lines = ['diag at ' + time.strftime('%Y-%m-%d %H:%M:%S')]
    for label in labels:
        try:
            lines.append('{0} = {1}'.format(
                label, xbmc.getInfoLabel(label).encode('ascii', 'replace').decode('ascii')))
        except Exception as exc:
            lines.append('{0} = ERR {1}'.format(label, exc))
    _write(P['diag'], '\n'.join(lines))
    return True


def main():
    query = urlparse(sys.argv[2] if len(sys.argv) > 2 else '').query
    params = parse_qs(query)
    action = (params.get('action') or [''])[0]
    widget = (params.get('widget') or [''])[0].strip()
    skin_dir = (params.get('skin_dir') or [None])[0]
    profile_dir = (params.get('profile_dir') or [None])[0]
    do_reload = (params.get('reload') or ['1'])[0] != '0'
    handle = int(sys.argv[1]) if len(sys.argv) > 1 else -1

    if action == 'refresh':
        refresh(skin_dir=skin_dir, profile_dir=profile_dir, do_reload=do_reload)
    elif action == 'capture':
        refresh(capture_only=True, skin_dir=skin_dir, profile_dir=profile_dir,
                do_reload=do_reload)
    elif action == 'apply':
        apply_cache(reload_skin=do_reload, skin_dir=skin_dir, profile_dir=profile_dir)
    elif action == 'apply_one':
        apply_cache(limit=1, reload_skin=do_reload, skin_dir=skin_dir,
                    profile_dir=profile_dir)
    elif action == 'selfheal':
        selfheal(skin_dir=skin_dir, profile_dir=profile_dir, do_reload=do_reload)
    elif action == 'revert':
        revert(skin_dir=skin_dir, profile_dir=profile_dir, do_reload=do_reload)
    elif action == 'status':
        status(skin_dir=skin_dir, profile_dir=profile_dir)
    elif action == 'patch_pagination':
        patch_pagination(skin_dir=skin_dir, profile_dir=profile_dir)
    elif action == 'diag':
        diag(skin_dir=skin_dir, profile_dir=profile_dir)
    elif action == 'screenshot':
        xbmc.executebuiltin('TakeScreenshot()')
    elif action == 'reloadskin':
        threading.Timer(0.8, lambda: xbmc.executebuiltin('ReloadSkin()')).start()
    elif widget:
        serve(widget, skin_dir=skin_dir)
        return
    else:
        dlg = xbmcgui.Dialog()
        sel = dlg.select('BQ Widget Cache Provider', [
            'Reincarca widgeturile (captureaza din nou)',
            'Revino la widgeturile dinamice',
            'Inchide'])
        if sel == 0:
            refresh()
        elif sel == 1:
            revert()

    if action or widget:
        xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)


if __name__ == '__main__':
    main()
