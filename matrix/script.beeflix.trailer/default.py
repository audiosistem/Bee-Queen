import os
import re
import sys
import time

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

LOG_PREFIX = '[beeflix-trailer]'
ADDON = xbmcaddon.Addon('script.beeflix.trailer')


def _log(msg, level=xbmc.LOGINFO):
    xbmc.log('{} {}'.format(LOG_PREFIX, msg), level)


def _parse_args(argv):
    params = {}
    positional = []
    for token in argv:
        if '=' in token and not token.startswith(('plugin://', 'http')):
            key, value = token.split('=', 1)
            params[key.strip().lower()] = value.strip()
        else:
            positional.append(token)
    return params, positional


def _extract_video_id(url):
    if not url:
        return ''
    url = url.strip()
    for pattern in (r'[?&]video_id=([\w-]{6,20})', r'[?&]videoid=([\w-]{6,20})',
                    r'[?&]v=([\w-]{6,20})',
                    r'youtu\.be/([\w-]{6,20})', r'watch/([\w-]{6,20})'):
        m = re.search(pattern, url)
        if m:
            return m.group(1)
    if re.fullmatch(r'[\w-]{6,20}', url):
        return url
    return ''


def _has_addon(addon_id):
    try:
        xbmcaddon.Addon(addon_id)
        return True
    except Exception:
        return False


def _set_home_props(play_trailer, src, video_id):
    try:
        window = xbmcgui.Window(10000)
        if play_trailer:
            window.setProperty('PlayTrailer', play_trailer)
        if src:
            window.setProperty('PlayTrailerSrc', src)
        if video_id:
            window.setProperty('PlayTrailerId', video_id)
    except Exception as exc:
        _log('home props failed: {}'.format(exc), xbmc.LOGWARNING)



def _probe(params):
    src = params.get('src', 'unknown')
    window = xbmcgui.Window(10000)
    names = ['TMDbHelper.ListItem.Trailer', 'TMDbHelper.ListItem.Title',
             'TMDbHelper.ListItem.tmdb_id', 'TMDbHelper.ListItem.base_dbtype',
             'PlayTrailer', 'PlayTrailerSrc', 'AutoTrailer']
    for name in names:
        _log('[probe:{}] prop {} = {!r}'.format(src, name, window.getProperty(name) or ''))
    for label in ('ListItem.Trailer', 'ListItem.Title', 'Window(Home).Property(TMDbHelper.ListItem.Trailer)',
                  'Container.ListItem.FolderPath', 'Container.ListItem.Path', 'Container.ListItem.Trailer',
                  'Container.ListItem.DBType', 'ListItem.Property(TMDb_ID)',
                  'Container.ListItem.FileNameAndPath', 'Container.ListItem.UniqueId(tmdb)'):
        try:
            _log('[probe:{}] info {} = {!r}'.format(src, label, xbmc.getInfoLabel(label) or ''))
        except Exception as exc:
            _log('[probe:{}] info {} failed {}'.format(src, label, exc), xbmc.LOGWARNING)
    conds = [
        'System.HasAddon(tmdbm.trailers)',
        'System.HasAddon(script.beeflix.trailer)',
        '!String.IsEmpty(Window(Home).Property(TMDbHelper.ListItem.Trailer))',
        '!String.IsEqual(Window(Home).Property(PlayTrailerSrc),Window(Home).Property(TMDbHelper.ListItem.Trailer))',
        'System.HasAddon(tmdbm.trailers) + System.HasAddon(script.beeflix.trailer)',
    ]
    for cond in conds:
        try:
            _log('[probe:{}] cond {!r} = {}'.format(src, cond, xbmc.getCondVisibility(cond)))
        except Exception as exc:
            _log('[probe:{}] cond {!r} failed {}'.format(src, cond, exc), xbmc.LOGWARNING)


def _zoom_until_stop():
    """Fill the Home video box like fullscreen (zoom crop), restore on stop.

    With zoom the picture fills the whole videowindow height, so subtitles sit
    on the film itself at the window bottom - exactly like normal movie viewing.
    Restores 'normal' as soon as playback stops so movies are unaffected.
    """
    player = xbmc.Player()
    for _ in range(90):
        if player.isPlaying():
            break
        xbmc.sleep(1000)
    else:
        return
    try:
        xbmc.executeJSONRPC(
            '{"jsonrpc":"2.0","method":"Player.SetViewMode",'
            '"params":{"playerid":1,"viewmode":"zoom"},"id":1}')
        _log('viewmode zoom set for Home trailer')
    except Exception as exc:
        _log('zoom set failed: {}'.format(exc), xbmc.LOGWARNING)
        return
    while player.isPlaying():
        xbmc.sleep(2000)
    try:
        xbmc.executeJSONRPC(
            '{"jsonrpc":"2.0","method":"Player.SetViewMode",'
            '"params":{"playerid":1,"viewmode":"normal"},"id":1}')
        _log('viewmode restored to normal on stop')
    except Exception:
        pass


def _kodi_subtitle_lang():
    """Limba setata in Kodi la Player > Language > Subtitle language, ca ISO
    639-1; 'en' cand nu e setata o limba anume (none/original/forced/default)."""
    try:
        from resources.lib import translated_source as ts
        return ts.kodi_subtitle_lang()
    except Exception:
        return 'en'


def _prewarm_mpd(video_id):
    """Warm the tmdbm shared-proxy MPD cache so the player's first demux probe
    does not race the handler's first-hit manifest generation.

    Doar daca proxy-ul ruleaza deja (port deschis). Daca nu, playerul isi
    porneste singur proxy-ul si prewarm-ul era doar un 404 zgomotos."""
    if not video_id:
        return
    try:
        import socket
        import urllib.request
        import xbmcvfs
        port_file = xbmcvfs.translatePath(
            'special://profile/addon_data/tmdbm.trailers/proxy_port.txt')
        with open(port_file, 'r') as fh:
            port = int((fh.read() or '').strip())
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=0.3):
                pass
        except OSError:
            return
        req = urllib.request.Request(
            'http://127.0.0.1:{}/mpd/{}.mpd'.format(port, video_id),
            headers={'User-Agent': 'Kodi'})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=3) as resp:
            resp.read()
        _log('mpd prewarmed for {}'.format(video_id))
    except Exception as exc:
        _log('mpd prewarm skipped: {}'.format(exc), xbmc.LOGWARNING)


def _play(target_url, background):
    """Start playback exactly like the skin did with PlayMedia.

    Player().play() opens VideoFullScreen, which hides Home; the skin idle
    timer then stops and its onstop Action(Stop) kills the trailer ~1s in.
    PlayMedia(url,1) from Home plays in the background video window, and
    PlayMedia(url,False) is the fullscreen trailer button behaviour.
    """
    try:
        if background:
            # PlayMedia must run while Home (with its videowindow) is the active
            # window, otherwise Kodi opens VideoFullScreen (start-up race).
            for _ in range(30):
                try:
                    if (xbmc.getCondVisibility('Window.IsVisible(Home.xml)') or
                            xbmc.getCondVisibility('Window.IsVisible(MyVideoNav.xml)')):
                        break
                except Exception:
                    break
                xbmc.sleep(1000)
            xbmc.executebuiltin('PlayMedia({},1)'.format(target_url))
        else:
            xbmc.executebuiltin('PlayMedia({},False)'.format(target_url))
    except Exception as exc:
        _log('PlayMedia failed ({}), falling back to Player().play'.format(exc),
             xbmc.LOGWARNING)
        xbmc.Player().play(target_url)


def _read_tmdb_api_key():
    try:
        import xbmcvfs
        path = xbmcvfs.translatePath(
            'special://home/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/api/api_keys/tmdb.py')
        with open(path, 'r', encoding='utf-8') as fh:
            m = re.search(r"API_KEY\s*=\s*['\"]([^'\"]+)['\"]", fh.read())
        return m.group(1) if m else ''
    except Exception:
        return ''


def _youtube_has_captions(video_id):
    """True daca YouTube are subtitrari (orice limba) pentru video."""
    try:
        import urllib.request
        req = urllib.request.Request(
            'https://www.youtube.com/watch?v=' + video_id,
            headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                                   'AppleWebKit/537.36 (KHTML, like Gecko) '
                                   'Chrome/120 Safari/537.36',
                     'Accept-Language': 'en-US,en;q=0.9'})
        html = urllib.request.urlopen(req, timeout=10).read().decode('utf-8', 'replace')
        return '"captionTracks":[' in html
    except Exception:
        return False


def _tmdb_trailer_video_id(tmdb_id, dbtype):
    """Cauta trailerul cu cea mai buna sursa de autotraducere in limba Kodi."""
    from resources.lib import translated_source as ts
    video, score, reason = ts.best_trailer_video(
        tmdb_id, dbtype, _kodi_subtitle_lang())
    return video


def _setting(name, default=False):
    """Addon setting citit la apelare (nu se bazeaza pe cache-ul invoker-ului)."""
    try:
        raw = (ADDON.getSetting(name) or '').strip().lower()
        if raw in ('', 'default'):
            return default
        return raw == 'true'
    except Exception:
        return default


def _setting_int(name, default):
    try:
        return int(ADDON.getSetting(name) or default)
    except Exception:
        return default


def _adapted_subs_cache_path(video_id, sub_lang):
    """Calea cache-ului de subtitrari folosit de player (doar date, nu cod)."""
    import xbmcvfs
    return xbmcvfs.translatePath('special://temp/yt_subs/{}_{}_v3.vtt'.format(
        video_id, str(sub_lang or 'ro').split('-')[0].lower()))


def _own_subs_dir():
    import xbmcvfs
    path = xbmcvfs.translatePath(
        'special://profile/addon_data/script.beeflix.trailer/subs')
    try:
        if not os.path.isdir(path):
            os.makedirs(path)
    except Exception:
        pass
    return path


def _own_sub_path(video_id, lang, provider):
    """Cache propriu separat pe motor de traducere ('deepl' / 'google').

    Sufixul v3 invalideaza fisierele generate inainte de traducerea contextuala.
    """
    return os.path.join(_own_subs_dir(), '{}_{}_{}_v3.vtt'.format(
        video_id, lang, provider))


def _caption_tracks(video_id):
    """Toate pistele YouTube ale clipului, prin modulul comun de surse."""
    from resources.lib import translated_source as ts
    return ts.caption_tracks(video_id)


def _caption_track_urls(video_id, lang='en'):
    """BaseUrl-urile semnate ale pistelor de subtitrare, din playerul YouTube."""
    lang = (lang or 'en').split('-')[0].lower()
    matched = [t for t in _caption_tracks(video_id) if t.get('code') == lang]
    matched.sort(key=lambda t: 1 if 'asr' in (t.get('kind') or '') else 0)
    return [t.get('base') for t in matched if t.get('base')]


def _fetch_source_vtt(video_id, lang='en', src_urls=None):
    """Ia subtitrarea originala (VTT) de pe YouTube, fara cheie API."""
    import urllib.request
    headers = {'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                              'AppleWebKit/537.36 (KHTML, like Gecko) '
                              'Chrome/131.0.0.0 Safari/537.36')}
    urls = [u + ('&' if '?' in u else '?') + 'fmt=vtt'
            for u in (src_urls if src_urls is not None
                      else _caption_track_urls(video_id, lang))]
    if src_urls is None:
        base = 'https://www.youtube.com/api/timedtext?v={}&fmt=vtt'.format(video_id)
        urls += [base + '&lang=' + lang, base + '&lang=' + lang + '&kind=asr']
    for url in urls:
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = resp.read()
            text = data.decode('utf-8', 'replace').lstrip('\ufeff')
            if 'WEBVTT' in text.upper() and '-->' in text:
                return text
        except Exception:
            continue
    return ''


SUB_CHECK_PROP = 'BeeflixTrailer.SubtitleCheck'


def _publish_sub_check(token, video_id, dst, is_recap, status, reason=''):
    """Starea traducerii pentru service.py (verificare + mesaj daca lipseste)."""
    if not token:
        return
    try:
        import json
        from resources.lib import translated_source as ts
        payload = {
            'token': token, 'video_id': video_id, 'lang': dst,
            'lang_name': ts.lang_name(dst), 'recap': bool(is_recap),
            'started': time.time(), 'status': status, 'reason': reason or '',
        }
        xbmcgui.Window(10000).setProperty(SUB_CHECK_PROP, json.dumps(payload))
    except Exception:
        pass


def _write_adapted_vtt(paths, data):
    for path in paths:
        try:
            tmp = path + '.tmp'
            with open(tmp, 'wb') as fh:
                fh.write(data)
            os.replace(tmp, path)
        except Exception as exc:
            _log('subtitle adapt write failed {}: {}'.format(path, exc),
                 xbmc.LOGWARNING)


def _reassert_adapted_cache(dest, data, token):
    import threading  # modulul e importat local in _prepare_adapted_subtitles
    """Proxy-ul tmdbm isi poate suprascrie cache-ul cu traducerea sa generica.
    Re-scriem adaptarea noastra daca a fost calcata, cat timp ruleaza acelasi
    trailer/recap, ca sa ramana traducerea adaptata in limba aleasa."""
    def _loop():
        for delay in (5.0, 12.0):
            time.sleep(delay)
            try:
                raw = xbmcgui.Window(10000).getProperty(SUB_CHECK_PROP) or ''
                if not raw or '"{}"'.format(token) not in raw:
                    return
                if os.path.isfile(dest) and os.path.getsize(dest) == len(data):
                    try:
                        with open(dest, 'rb') as fh:
                            if fh.read() == data:
                                continue
                    except Exception:
                        pass
                with open(dest + '.tmp', 'wb') as fh:
                    fh.write(data)
                os.replace(dest + '.tmp', dest)
                _log('subtitle adapt: re-affirmed cache {}'.format(os.path.basename(dest)))
            except Exception:
                return

    threading.Thread(target=_loop, name='beeflix-sub-reassert', daemon=True).start()


def _existing_target_track(tracks, dst):
    """Pista deja existenta in limba selectata in Kodi (umana sau ASR).

    REGULA: cele care au deja traducere/subtitrare in limba lui Kodi NU se
    mai traduc o data; le lasam intacte si le selecteaza direct tmdbm.trailers.
    """
    matched = [t for t in (tracks or []) if t.get('code') == dst and t.get('base')]
    if not matched:
        return None
    matched.sort(key=lambda t: 1 if 'asr' in (t.get('kind') or '') else 0)
    return matched[0]


def _prepare_adapted_subtitles(video_id, sub_lang, is_recap=False, token=''):
    """FORTEAZA traducerea in limba Kodi, in cache-ul folosit de player.

    Regula: daca trailerul ARE DEJA subtitrari in limba selectata in Kodi
    (umane sau ASR), nu se mai traduce/adapteaza nimic — pista existenta e
    folositaa asa cum e. Altfel alegem cea mai buna pista sursa (EN umana >
    EN ASR > alta limba), traducem cu DeepL (prin service.subtitles.ai.extractor)
    sau, daca lipseste, cu Google prin subtitle_quality si punem VTT-ul la
    calea exacta pe care tmdbm.trailers o serveste ca pista «ro (auto)».
    Cand nu exista nicio pista YouTube, putem genera una din audio prin Deepgram
    Audio AI (cheia din acelasi addon).
    Publica starea pentru service.py, care afiseaza mesajul cand nu exista
    nicio sursa traducibila.
    """
    import threading
    if not video_id or not sub_lang:
        return
    # Traducerea e fortata atata timp cat macar una dintre optiuni e activa
    # (ambele sunt true in setarile curente); dezactivarea ambelor o opreste.
    if not (_setting('subtitleAdapt') or _setting('recapTranslate')
            or _setting('forceTranslate')):
        return
    from resources.lib import translated_source as ts
    dst = str(sub_lang).split('-')[0].lower()
    cps_max = max(12, min(18, _setting_int('subtitleCps', 16)))
    max_lines = max(1, min(3, _setting_int('subtitleMaxLines', 2)))
    dest = _adapted_subs_cache_path(video_id, dst)
    # Cache-ul propriu e separat pe motor: un VTT vechi tradus cu Google nu se
    # mai refoloseste cand DeepL e disponibil (se re-traduce cu DeepL).
    want_provider = 'deepl' if ts.use_ai_extractor_enabled() else 'google'
    own = _own_sub_path(video_id, dst, want_provider)
    if not dest:
        return
    try:
        if not os.path.isdir(os.path.dirname(dest)):
            os.makedirs(os.path.dirname(dest))
    except Exception:
        pass

    # REGULA: daca exista deja subtitrare in limba lui Kodi, NU traducem.
    if _setting('skipExistingTranslation', True):
        existing = _existing_target_track(_caption_tracks(video_id), dst)
        if existing:
            status = 'native' if 'asr' not in (existing.get('kind') or '') else 'native_asr'
            _log('subtitle adapt {}: exista deja pista {} ({}), nu se traduce'.format(
                video_id, dst, existing.get('kind') or 'uman'))
            _publish_sub_check(token, video_id, dst, is_recap, status,
                               'already_' + dst)
            return

    _publish_sub_check(token, video_id, dst, is_recap, 'pending')

    # Daca avem deja adaptarea in cache-ul nostru (pe motorul dorit), o punem
    # la dispozitie imediat.
    try:
        if (os.path.isfile(own) and os.path.getsize(own) > 0
                and time.time() - os.path.getmtime(own) < 30 * 86400):
            with open(own, 'rb') as fh:
                data = fh.read()
            _write_adapted_vtt((dest,), data)
            _publish_sub_check(token, video_id, dst, is_recap, 'cached',
                               'motor=' + want_provider)
            _reassert_adapted_cache(dest, data, token)
            _log('subtitle adapt {}: reused own cache (motor={})'.format(
                video_id, want_provider))
            return
    except Exception:
        pass

    ready = threading.Event()

    def worker():
        status, reason = 'translation_failed', 'no_vtt'
        try:
            from resources.lib import subtitle_quality
            tracks = _caption_tracks(video_id)
            src, src_lang, rolling, via_asr = '', '', False, ''
            # REGULA: pista deja in limba lui Kodi (umana sau ASR) NU se traduce.
            existing = _existing_target_track(tracks, dst)
            if existing:
                status = 'native' if 'asr' not in (existing.get('kind') or '') else 'native_asr'
                reason = status + '_' + dst
                _log('subtitle adapt {}: exista deja {} ({}), nu se traduce'.format(
                    video_id, dst, existing.get('kind') or 'uman'))
                return
            if not tracks:
                # Trailer oficial fara piste YouTube (ex. Netflix): generam
                # subtitrarea din AUDIO cu Deepgram Audio AI din ai.extractor,
                # apoi o traducem cu DeepL din acelasi addon.
                from resources.lib import audio_asr
                if audio_asr.asr_available():
                    src, src_lang, via_asr = audio_asr.source_vtt(video_id)
                    if not src:
                        status, reason = 'no_source', 'deepgram:' + via_asr
                        _log('subtitle adapt {}: Deepgram Audio AI indisponibil ({})'.format(
                            video_id, via_asr))
                        return
                    _log('subtitle adapt {}: sursa generata din audio ({}, {})'.format(
                        video_id, src_lang, via_asr))
                else:
                    status, reason = 'no_source', 'no_captions_no_deepgram'
                    _log('subtitle adapt {}: no caption tracks; configureaza cheia '
                         'Deepgram in service.subtitles.ai.extractor pentru Audio AI'.format(
                             video_id))
                    return
            else:
                # Alegem sursa: EN non-ASR > EN ASR > orice altă limbă (Google o detecteaza).
                candidates = sorted(
                    tracks,
                    key=lambda t: (0 if (t.get('code') == 'en' and 'asr' not in (t.get('kind') or ''))
                                   else 1 if t.get('code') == 'en'
                                   else 2 if t.get('code') != dst else 3,
                                   1 if 'asr' in (t.get('kind') or '') else 0))
                src_lang = candidates[0].get('code') or 'en'
                src_urls = [t.get('base') for t in candidates if t.get('code') == src_lang
                            and t.get('base')]
                src = _fetch_source_vtt(video_id, src_lang, src_urls=src_urls)
                if not src:
                    status, reason = 'no_source', 'no_source_vtt'
                    _log('subtitle adapt: no source VTT for {} ({})'.format(video_id, src_lang))
                    return
                # Pistele ASR „rolling” au timpi pe cuvinte; le convertim la replici
                # prin parse_vtt, apoi traducem fortat (nu mai lasam la voia
                # fallback-ului playerului, care putea esua cu HTTP 429).
                rolling = subtitle_quality._is_rolling_asr(src)
            vtt, stats = subtitle_quality.build_adapted_vtt(
                src, src_lang, dst, cps_max=cps_max, max_lines=max_lines,
                force=True)
            if not vtt:
                status, reason = 'translation_failed', 'empty_translation'
                _log('subtitle adapt: translation failed for {} ({})'.format(video_id, src_lang))
                return
            prov = str(stats.get('provider') or 'google')
            data = vtt.encode('utf-8')
            _write_adapted_vtt((_own_sub_path(video_id, dst, prov), dest), data)
            status, reason = 'adapted', '{}{}_to_{}{}'.format(
                'audio:' if via_asr else '', src_lang, dst,
                '_rolling' if rolling else '')
            _log('subtitle adapt {} ({}<-{}{}): {} cues, avg {:.1f} CPS, max {:.1f} CPS, over={}{}{}'.format(
                video_id, dst, src_lang, ', audio AI' if via_asr else '',
                stats.get('cues', 0), stats.get('cps_avg', 0),
                stats.get('cps_max', 0), stats.get('over', 0),
                ', rolling ASR' if rolling else '',
                ', motor={}'.format(stats.get('provider')) if stats.get('provider') else ''))
            _reassert_adapted_cache(dest, data, token)
        except Exception as exc:
            status, reason = 'translation_failed', str(exc)[:120]
            _log('subtitle adapt error: {}'.format(exc), xbmc.LOGWARNING)
        finally:
            _publish_sub_check(token, video_id, dst, is_recap, status, reason)
            ready.set()

    threading.Thread(target=worker, name='beeflix-sub-adapt', daemon=True).start()
    # Nu blocam pornirea redarii dupa traducere: workerul scrie VTT-ul
    # adaptat in cache imediat ce e gata, fara spinner / intarziere.
    ready.wait(0.2)


def main():
    _main()


def _main():
    params, positional = _parse_args(sys.argv[1:])
    url = params.get('url') or params.get('src') or (positional[0] if positional else '')
    url = (url or '').strip()
    if url == 'probe' or params.get('probe'):
        _probe(params)
        return
    if params.get('resetplayed') or url == 'resetplayed':
        from resources.lib import played_once
        played_once.reset()
        try:
            xbmcgui.Dialog().notification('BeeFlix Trailer',
                                          'Istoricul redarii unice a fost resetat',
                                          xbmcgui.NOTIFICATION_INFO, 2500)
        except Exception:
            pass
        return
    if params.get('diagrecap') or url == 'diagrecap':
        labels = ('Container.FolderPath', 'Container.Content', 'Container.ListItem.DBType',
                  'Container.ListItem.Title', 'Container.ListItem.Label', 'Container.ListItem.Season',
                  'Container.ListItem.TVShowTitle', 'ListItem.TVShowTitle', 'ListItem.Season',
                  'Container.ListItem.UniqueId(tmdb)', 'Container.ListItem.UniqueId(tvshow.tmdb)',
                  'Container.ListItem.FileNameAndPath', 'Container.FolderName')
        for name in labels:
            _log('[diagrecap] {} = {!r}'.format(name, xbmc.getInfoLabel(name) or ''))
        for cond in ('Window.IsVisible(Home)', 'Window.IsActive(MyVideoNav.xml)',
                     'Container.IsUpdating', 'System.HasActiveModalDialog',
                     'Skin.HasSetting(Disable.AutoTrailerTMDBM)',
                     'Player.HasVideo', 'System.HasActiveModalDialog'):
            _log('[diagrecap] cond {} = {}'.format(cond, xbmc.getCondVisibility(cond)))
        try:
            import service as _svc
            view = _svc._current_view_id()
            _log('[diagrecap] view={} DetailsAutoTrailer={} auto_enabled={} blocked={} movie_tv={} '
                 'is_season={} season_num={}'.format(
                     view,
                     xbmc.getCondVisibility('Skin.HasSetting(View{}_DetailsAutoTrailer)'.format(view)) if view else 'n/a',
                     _svc._auto_trailer_enabled(), _svc._blocked(),
                     _svc._is_movie_or_tv_item(), _svc._is_season_item(), _svc._season_number()))
        except Exception as exc:
            _log('[diagrecap] service check failed: {}'.format(exc))
        return
    if params.get('diagkeys') or url == 'diagkeys':
        from resources.lib import translated_source as ts
        try:
            dg = xbmcaddon.Addon('service.subtitles.ai.extractor').getSetting(
                'deepgram_api_key').strip()
        except Exception:
            dg = ''
        from resources.lib import audio_asr
        _log('diag: deepgram_api_key={} (len={}), deepl_keys={}, '
             'ai_extractor_enabled={}, audio_asr_available={}'.format(
                 'SET' if dg else 'EMPTY', len(dg), len(ts._deepl_keys_live()),
                 ts.use_ai_extractor_enabled(), audio_asr.asr_available()))
        return
    tmdbquery = params.get('tmdbquery') or ''
    dbtype = (params.get('dbtype') or '').strip().lower()
    bg_param = (params.get('bg') or '').strip().lower() in ('1', 'true', 'yes')
    fullscreen = (params.get('full') or '').strip().lower() in ('1', 'true', 'yes')
    # bg=1 doar pentru RunScript (fara busy spinner); redarea ramane
    # in fereastra video a Home cand full=1, ca inainte de bg=0.
    background = bg_param and not fullscreen
    m = re.search(r'tmdb_id=(\d+)', tmdbquery)
    tmdb_id = m.group(1) if m else (params.get('tmdbid') or params.get('tmdb_id') or '').strip()
    tvshow_id = (params.get('tvshowid') or params.get('tvshow_id') or '').strip()
    season = (params.get('season') or '').strip()
    episode = (params.get('episode') or '').strip()
    is_recap = (params.get('recap') or '').strip().lower() in ('1', 'true', 'yes')
    if not tmdb_id:
        m = re.search(r'tmdb_id=(\d+)', url)
        if m:
            tmdb_id = m.group(1)
    if not dbtype:
        m = re.search(r'(?:dbtype|tmdb_type)=(\w+)', url)
        if m:
            dbtype = m.group(1).lower()
    # Pentru episod/sezon, tmdbm vrea id-ul serialului, nu al episodului.
    if dbtype in ('episode', 'season') and tvshow_id.isdigit():
        tmdb_id = tvshow_id
    if not url and not tmdb_id.isdigit():
        # apel din meniul contextual global (orice addon video): citim itemul focusat
        if params.get('ctx'):
            url = (xbmc.getInfoLabel('ListItem.Trailer') or '').strip()
            dbtype = (xbmc.getInfoLabel('ListItem.DBType') or '').strip().lower()
            tmdb_id = (xbmc.getInfoLabel('ListItem.UniqueId(tmdb)') or '').strip()
            tvshow_id = (xbmc.getInfoLabel('ListItem.UniqueId(tvshow.tmdb)') or '').strip()
            season = (xbmc.getInfoLabel('ListItem.Season') or '').strip()
            episode = (xbmc.getInfoLabel('ListItem.Episode') or '').strip()
            if dbtype in ('episode', 'season') and tvshow_id.isdigit():
                tmdb_id = tvshow_id
            _log('ctx: url={!r} tmdb={} dbtype={} s{}e{}'.format(
                url[:80], tmdb_id, dbtype, season, episode))
        if not url and not tmdb_id.isdigit():
            _log('no url received, nothing to play', xbmc.LOGWARNING)
            return

    if url.startswith('plugin://tmdbm.trailers/'):
        _vid = _extract_video_id(url)
        _sub = _kodi_subtitle_lang()
        _set_home_props(url, url, _vid)
        try:
            xbmcgui.Window(10000).clearProperty('BeeflixTrailer.SubtitleWarning')
        except Exception:
            pass
        _publish_sub_check('{}_{}'.format(_vid or 'auto', int(time.time() * 1000)),
                           _vid, _sub, is_recap, 'pending')
        _log('already tmdbm url, playing as-is')
        _prewarm_mpd(_vid)
        _play(url, background)
        return

    if not _has_addon('tmdbm.trailers'):
        _log('tmdbm.trailers missing, playing original url')
        if url:
            _set_home_props(url, url, _extract_video_id(url))
            _play(url, background)
        return

    # Fisier local: subtitrarea vine din fisier, nu are ce traduce tmdbm.
    if url and not url.startswith(('plugin://', 'http://', 'https://')):
        _log('local trailer, playing as-is: {}'.format(url))
        _set_home_props(url, url, '')
        _play(url, background)
        return

    # cat timp se cauta trailerul: art-urile sunt gestionate de serviciu
    sub_lang = _kodi_subtitle_lang()
    token = '{}_{}'.format(int(time.time() * 1000), is_recap and 'recap' or 'trailer')
    try:
        xbmcgui.Window(10000).clearProperty('BeeflixTrailer.SubtitleWarning')
    except Exception:
        pass
    from resources.lib import translated_source as ts
    video_id = _extract_video_id(url)
    if not video_id and tmdb_id:
        video_id, score, reason = ts.best_trailer_video(tmdb_id, dbtype, sub_lang)
        if video_id:
            _log('resolved trailer via TMDB API for tmdb_id={}: {} (sursa {}, {})'.format(
                tmdb_id, video_id, score, reason))
    elif video_id and not is_recap and tmdb_id.isdigit():
        # Forteaza o sursa traducibila: daca trailerul itemului nu are nicio
        # pista de subtitrare, cautam printre celelalte trailere TMDb unul care
        # poate fi tradus in limba aleasa din Kodi.
        score, reason = ts.source_score(video_id, sub_lang)
        if score == 0:
            alt, alt_score, alt_reason = ts.best_trailer_video(
                tmdb_id, dbtype, sub_lang)
            if alt and alt_score > 0:
                _log('trailer {} fara sursa traducibila ({}); inlocuit cu {} ({})'.format(
                    video_id, reason, alt, alt_reason))
                video_id = alt
            else:
                _log('trailer {} fara sursa traducibila ({}); nu exista varianta cu subtitrari'.format(
                    video_id, reason))
    if not video_id:
        _log('could not extract video_id from {!r}'.format(url[:80]), xbmc.LOGWARNING)
        if url.startswith('plugin://'):
            _log('plugin url without video_id and no TMDB resolution, not playing')
            return
        _set_home_props(url, url, '')
        _play(url, background)
        return

    built = 'plugin://tmdbm.trailers/play/?video_id={}'.format(video_id)
    if tmdb_id and tmdb_id.isdigit():
        built += '&tmdb_id={}'.format(tmdb_id)
    if dbtype in ('movie', 'tvshow', 'tv', 'season', 'episode'):
        built += '&dbtype={}'.format(dbtype)
    if season.isdigit():
        built += '&season={}'.format(season)
    if episode.isdigit():
        built += '&episode={}'.format(episode)
    # limba subtitrarii ceruta explicit (Kodi > Player > Subtitles); tmdbm
    # foloseste aceeasi limba si cand isi alege singur pista
    built += '&sub_lang={}'.format(sub_lang)
    _set_home_props(built, url, video_id)
    _prepare_adapted_subtitles(video_id, sub_lang, is_recap, token=token)
    _log('playing via tmdbm.trailers: {}'.format(built))
    _prewarm_mpd(video_id)
    _play(built, background)


if __name__ == '__main__':
    main()
