# -*- coding: utf-8 -*-
# Auto-trailer pe dwell pentru itemii TMDbHelper focusati (widgeturi Home):
# dupa intarzierea din setarea skinului (implicit 5s, 5-25 selectabil,
# dezactivabil din Skin Settings), porneste trailerul fullscreen prin
# plugin.video.youtube (fara subtitrari afisate). La terminare sau Stop,
# intoarcerea pe Home este lasata Kodi/StreamWatcher (fara reluare in bucla
# prin proprietatea AutoTrailerYouTube verificata de StreamWatcher).
import re
import threading
import time

import xbmc
import xbmcgui

LOG_PREFIX = '[beeflix-trailer-auto]'


def _log(msg, level=xbmc.LOGINFO):
    xbmc.log('{} {}'.format(LOG_PREFIX, msg), level)


def _info(label):
    try:
        return xbmc.getInfoLabel(label) or ''
    except Exception:
        return ''


def _cond(cond):
    try:
        return xbmc.getCondVisibility(cond)
    except Exception:
        return False


def _delay_secs():
    raw = _info('Skin.String(AutoTrailerDelay)').strip()
    try:
        delay = int(raw)
    except (TypeError, ValueError):
        delay = 5
    return max(5, min(25, delay))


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


def _resolve_video_id(tmdb_id, dbtype):
    key = _read_tmdb_api_key()
    if not key or not str(tmdb_id).isdigit():
        return ''
    media = 'tv' if str(dbtype).lower() in ('tvshow', 'tv', 'season', 'episode') else 'movie'
    url = 'https://api.themoviedb.org/3/{}/{}/videos?api_key={}&language=en-US'.format(media, tmdb_id, key)
    try:
        import json
        import urllib.request
        req = urllib.request.Request(url, headers={'User-Agent': 'Kodi'})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode('utf-8', 'replace'))
    except Exception as exc:
        _log('TMDB videos request failed: {}'.format(exc), xbmc.LOGWARNING)
        return ''
    results = [v for v in data.get('results', []) if v.get('site') == 'YouTube' and v.get('key')]
    if not results:
        return ''

    def _rank(v):
        t = (v.get('type') or '').lower()
        return (0 if t == 'trailer' else 1 if t == 'teaser' else 2,
                0 if v.get('official') else 1)

    results.sort(key=_rank)
    return results[0].get('key') or ''


def _preload_home_widgets(monitor):
    """Preload the Home widgets once, right after startup.

    Kodi fills a widget container only when it becomes visible, so the first
    visit to each main menu entry showed an empty row. Focusing each entry at
    startup loads them in advance; the loop is skipped while the user is
    interacting and focus is put back afterwards.
    """
    try:
        for _ in range(120):
            if monitor.abortRequested():
                return
            if xbmc.getCondVisibility('Player.HasVideo'):
                return
            if xbmc.getInfoLabel('Container(9000).NumItems') not in ('', '0'):
                break
            monitor.waitForAbort(1)
        else:
            return
        try:
            count = int(xbmc.getInfoLabel('Container(9000).NumItems') or 0)
        except (TypeError, ValueError):
            count = 0
        if count < 2:
            return
        count = min(count, 5)
        try:
            original = int(xbmc.getInfoLabel('Container(9000).Position') or 0)
        except (TypeError, ValueError):
            original = 0
        busy = xbmc.getCondVisibility('Window.IsVisible(DialogBusy.xml)')
        if not busy:
            for _ in range(10):
                if xbmc.getCondVisibility('System.IdleTime(5)'):
                    break
                if monitor.waitForAbort(1):
                    return
            else:
                return
        _log('preload widgeturi: {} meniuri'.format(count))
        for index in range(count):
            if monitor.abortRequested():
                break
            if not busy and not xbmc.getCondVisibility('System.IdleTime(1)'):
                _log('preload intrerupt de utilizator')
                break
            xbmc.executebuiltin('SetFocus(9000,{},absolute)'.format(index))
            if monitor.waitForAbort(0.9):
                break
        xbmc.executebuiltin('SetFocus(9000,{},absolute)'.format(original))
        _log('preload terminat, focus restaurat la {}'.format(original))
    except Exception as exc:
        _log('preload widgeturi esuat: {}'.format(exc), xbmc.LOGWARNING)


def main():
    try:
        import tmdbm_patch
        # sincron, la start="startup": patch-ul trebuie sa fie pe disc inainte
        # ca serviciul tmdbm.trailers sa isi importe player.py
        tmdbm_patch.ensure_patched()
    except Exception as exc:
        _log('patch tmdbm indisponibil: {}'.format(exc), xbmc.LOGWARNING)
    monitor = xbmc.Monitor()
    try:
        threading.Thread(target=_preload_home_widgets, args=(monitor,),
                         daemon=True).start()
    except Exception as exc:
        _log('preload thread indisponibil: {}'.format(exc), xbmc.LOGWARNING)
    home_win = xbmcgui.Window(10000)
    current_key = ''
    since = 0
    fired_key = ''
    warm_key = ''
    warm_video_id = ''
    auto_pending = False
    prev_has_video = False
    restore_focus_id = 0
    restore_pos = None
    _log('serviciu auto-trailer pornit')
    while not monitor.abortRequested():
        if monitor.waitForAbort(0.5):
            break
        # Daca trailerul auto-pornit tocmai s-a terminat/oprit, restaurez
        # focusul pe posterul de pe care a pornit (utilizatorul poate sta
        # acolo sau schimba manual cu sagetile).
        has_video = _cond('Player.HasVideo')
        if auto_pending and prev_has_video and not has_video:
            try:
                if restore_focus_id:
                    home_win.setFocusId(restore_focus_id)
                if restore_pos is not None and restore_focus_id:
                    xbmc.executebuiltin('SetFocus({},{})'.format(restore_focus_id, restore_pos))
                _log('focus restaurat dupa auto-trailer: control={} pozitia={}'.format(
                    restore_focus_id, restore_pos))
            except Exception as exc:
                _log('restaurare focus esuata: {}'.format(exc), xbmc.LOGWARNING)
            auto_pending = False
        prev_has_video = has_video
        try:
            if _cond('Skin.HasSetting(Disable.AutoTrailerTMDBM)'):
                current_key = ''
                fired_key = ''
                continue
            if not _cond('Window.IsVisible(Home)') or _cond('Player.HasVideo'):
                current_key = ''
                continue
            folder = _info('Container.ListItem.FolderPath')
            if 'plugin.video.themoviedb.helper' not in folder:
                current_key = ''
                continue
            key = _info('Container.ListItem.UniqueId(tmdb)')
            if not key:
                key = _info('Container.ListItem.FileNameAndPath')
            if not key:
                current_key = ''
                continue
            now = time.time()
            if key != current_key:
                current_key = key
                since = now
                # fired_key NU se reseteaza aici: ramane garda anti-repetare
                # si dupa revenirea din playback (altfel trailerul reporneste
                # singur la ~5s dupa Stop). Se schimba doar cand alt poster trage.
                try:
                    home_win.clearProperty('AutoTrailerYouTube')
                except Exception:
                    pass
                # Pre-rezolvare in fundal la focus: doar API-ul TMDB pentru
                # video_id (sigur, fara invocare concurenta in pluginul YouTube
                # — warm-up-ul prin GetDirectory provoca "Multiple busy dialogs
                # active" si bloca pornirea la dwell).
                _tmdb_now = _info('Container.ListItem.UniqueId(tmdb)')
                if _tmdb_now and _tmdb_now.isdigit():
                    _dbt_now = _info('Container.ListItem.DBType')

                    def _warm(_key=key, _tmdb=_tmdb_now, _dbt=_dbt_now):
                        nonlocal warm_video_id, warm_key
                        _vid = _resolve_video_id(_tmdb, _dbt)
                        if _vid:
                            warm_video_id = _vid
                            warm_key = _key

                    threading.Thread(target=_warm, daemon=True).start()
                continue
            if key == fired_key:
                continue
            if now - since < _delay_secs():
                continue
            tmdb_id = _info('Container.ListItem.UniqueId(tmdb)')
            dbtype = _info('Container.ListItem.DBType')
            if warm_key == key and warm_video_id:
                video_id = warm_video_id
                _log('video_id din cache de la focus: {}'.format(video_id))
            else:
                video_id = _resolve_video_id(tmdb_id, dbtype)
            fired_key = key
            if not video_id:
                _log('niciun trailer gasit pentru tmdb_id={}'.format(tmdb_id))
                continue
            _log('dwell atins pentru tmdb_id={} dbtype={}, pornesc trailerul prin TMDbM (bridge) {}'.format(
                tmdb_id, dbtype, video_id))
            try:
                restore_focus_id = home_win.getFocusId()
            except Exception:
                restore_focus_id = 0
            restore_pos = None
            try:
                _ctrl = home_win.getFocus()
                _get_pos = getattr(_ctrl, 'getSelectedPosition', None)
                if callable(_get_pos):
                    restore_pos = int(_get_pos())
                    if restore_pos < 0:
                        restore_pos = None
                if restore_pos is None:
                    for _idx, _item in enumerate(_ctrl.getListItems()):
                        try:
                            if str(_item.getUniqueId('tmdb')) == str(tmdb_id):
                                restore_pos = _idx
                                break
                        except Exception:
                            pass
            except Exception:
                restore_pos = None
            if restore_pos is None:
                for _lbl in ('Container.ListItem.Index', 'ListItem.Index', 'Container.ListItem.Position'):
                    _v = _info(_lbl).strip()
                    if _v.isdigit():
                        restore_pos = int(_v)
                        break
            auto_pending = True
            xbmc.executebuiltin(
                'RunScript(script.beeflix.trailer,url=https://www.youtube.com/watch?v={},tmdbid={},dbtype={},bg=0)'.format(
                    video_id, tmdb_id, dbtype))
        except Exception as exc:
            _log('eroare bucla auto-trailer: {}'.format(exc), xbmc.LOGWARNING)
    _log('serviciu auto-trailer oprit')


if __name__ == '__main__':
    main()
