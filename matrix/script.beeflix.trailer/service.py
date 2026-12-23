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
# Dupa ce un dialog se inchide, las redarea pornita de utilizator sa intre
# inainte de a ma gandi din nou la trailer.
_COOLDOWN = 15
# Preloaderul de pornire (parcurgerea meniurilor + incalzirea cache-ului) e
# dezactivat: Home se incarca singur, iar la final meniul din stanga se retrage.
PRELOAD_WIDGETS = False


def _log(msg, level=xbmc.LOGINFO):
    xbmc.log('{} {}'.format(LOG_PREFIX, msg), level)


def _notify(message, title='Bee Preloader'):
    try:
        xbmcgui.Dialog().notification(title, message, xbmcgui.NOTIFICATION_INFO, 3000)
    except Exception:
        pass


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


def _dialog_open():
    """Un dialog e deschis peste lista (info, meniu contextual, alegere player).

    Progresul din fundal (ex. construirea EPG-ului in playlistbee, 5 minute)
    nu blocheaza trailerul: altfel nimic nu porneste cat timp se incarca EPG.
    """
    background_progress = _cond('Window.IsVisible(DialogProgressBG.xml)')
    return ((not background_progress and _cond('System.HasActiveModalDialog'))
            or _cond('Window.IsVisible(DialogVideoInfo.xml)')
            or _cond('Window.IsVisible(DialogContextMenu.xml)')
            or _cond('Window.IsVisible(DialogSelect.xml)')
            or _cond('Window.IsVisible(busydialog)')
            or _cond('Window.IsVisible(busydialognocancel)'))


def _blocked():
    """Posterul a fost selectat (info, meniu contextual, alegere player) sau
    ruleaza deja ceva: numaratoarea pentru trailer nu mai are sens."""
    return _cond('Player.HasVideo') or _dialog_open()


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
    best = results[0].get('key') or ''
    # regula: prefera un trailer care are subtitrari, ca sa poata fi tradus
    for candidate in results[:3]:
        video = candidate.get('key') or ''
        if video and _youtube_has_captions(video):
            return video
    return best


def _tmdb_search_video(title, year, dbtype, content=''):
    """Cauta pe TMDb dupa titlu (+an) si intoarce (video_id, tmdb_id).

    Folosit pentru pluginurile care nu pun UniqueId(tmdb)/Trailer pe iteme.
    """
    key = _read_tmdb_api_key()
    title = (title or '').strip()
    year = (year or '').strip()
    # numele din lista poate include anul / calitatea: "12 Strong (2018)" nu
    # returneaza nimic pe TMDb, in timp ce "12 Strong" gaseste filmul
    m = re.search(r'[\(\[]\s*((?:19|20)\d{2})\s*[\)\]]\s*$', title)
    if m:
        if not year.isdigit():
            year = m.group(1)
        title = title[:m.start()].strip()
    else:
        m = re.search(r'[\s\-\.]+((?:19|20)\d{2})\s*$', title)
        if m and year.isdigit() and year == m.group(1):
            title = title[:m.start()].strip()
    title = re.sub(r'\s*[\[\(](?:HD|FHD|UHD|4K|SD|RO|EN)\)?\]?\s*$', '', title, flags=re.I).strip()
    if not key or not title:
        return '', ''
    media = 'tv' if (str(dbtype).lower() in ('tvshow', 'tv', 'season', 'episode')
                     or content in ('tvshows', 'seasons', 'episodes')) else 'movie'
    try:
        import json
        import urllib.parse
        import urllib.request
        for with_year in (True, False):
            params = {'api_key': key, 'query': title, 'language': 'en-US'}
            if with_year and year.isdigit():
                params['year' if media == 'movie' else 'first_air_date_year'] = year
            url = 'https://api.themoviedb.org/3/search/{}?{}'.format(
                media, urllib.parse.urlencode(params))
            req = urllib.request.Request(url, headers={'User-Agent': 'Kodi'})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode('utf-8', 'replace'))
            results = data.get('results') or []
            if results:
                tmdb_id = str(results[0].get('id') or '')
                if tmdb_id.isdigit():
                    return _resolve_video_id(tmdb_id, dbtype or media), tmdb_id
    except Exception as exc:
        _log('TMDB search failed: {}'.format(exc), xbmc.LOGWARNING)
    return '', ''


def _resolve_info_tokens(text):
    """Inlocuieste $INFO[...] / $ESCINFO[...] (si variantele URL-encodate)."""
    import urllib.parse
    for pattern in (r'\$INFO\[(.*?)\]', r'\$ESCINFO\[(.*?)\]',
                    r'%24INFO%5B(.*?)%5D', r'%24ESCINFO%5B(.*?)%5D'):
        text = re.sub(
            pattern,
            lambda m: xbmc.getInfoLabel(urllib.parse.unquote(m.group(1))),
            text, flags=re.IGNORECASE)
    return text


def _wait_for_slot(monitor, timeout=300):
    """Asteapta sa nu ruleze video si sa nu fie input recent.

    Intoarce False daca utilizatorul e activ prea mult timp (a preluat
    controlul) sau daca redarea dureaza mai mult decat bugetul.
    """
    waited = 0
    while not monitor.abortRequested():
        if not xbmc.getCondVisibility('Player.HasVideo') \
                and xbmc.getCondVisibility('System.IdleTime(2)'):
            return True
        if waited >= timeout:
            return False
        if monitor.waitForAbort(2):
            return False
        waited += 2
    return False


def _warm_widget_paths(monitor):
    """Pre-incarca in fundal toate widgeturile definite in skin.

    Preloaderul nu mai misca focusul: parcurge adresele din
    script-skinshortcuts-includes.xml (widgetPath, widgetPath.1, ...), le
    rezolva $INFO-urile si le deschide pe rand prin JSON-RPC. Addon-urile isi
    umplu astfel cache-urile inca de la pornire, fara sa deranjeze utilizatorul.
    """
    import json as _json
    try:
        import xml.etree.ElementTree as ET
        import xbmcvfs
        path = ''
        for sub in ('1080i', '16x9', '720p'):
            candidate = xbmcvfs.translatePath(
                'special://skin/{}/script-skinshortcuts-includes.xml'.format(sub))
            if xbmcvfs.exists(candidate):
                path = candidate
                break
        if not path:
            _log('warm: script-skinshortcuts-includes.xml lipseste', xbmc.LOGWARNING)
            return
        root = ET.parse(path).getroot()
    except Exception as exc:
        _log('warm: nu pot citi widgeturile: {}'.format(exc), xbmc.LOGWARNING)
        return
    urls = []
    seen = set()
    for prop in root.iter('property'):
        name = (prop.get('name') or '').lower()
        if not name.startswith('widgetpath'):
            continue
        value = _resolve_info_tokens(
            (prop.text or '').strip().replace('&amp;', '&'))
        if not value or '$' in value or value.lower().startswith(('activatewindow', 'playmedia')):
            continue
        if value in seen:
            continue
        seen.add(value)
        urls.append(value)
    _log('warm widgeturi: {} adrese de preincarcat'.format(len(urls)))
    for index, url in enumerate(urls):
        if monitor.abortRequested():
            return
        # click-ul de lansare a Kodi sau un trailer nu trebuie sa opreasca warm-ul:
        # asteptam pana cand nimic nu mai ruleaza si nu mai e input recent
        if not _wait_for_slot(monitor):
            _log('warm oprit: utilizator activ la {}/{}'.format(index + 1, len(urls)))
            return
        # nu porni un plugin peste un dialog busy (ex. alt addon care incarca)
        for _ in range(20):
            if not xbmc.getCondVisibility(
                    'Window.IsVisible(busydialog) | Window.IsVisible(busydialognocancel)'):
                break
            if monitor.waitForAbort(1):
                return
        try:
            xbmc.executeJSONRPC(_json.dumps({
                'jsonrpc': '2.0', 'method': 'Files.GetDirectory',
                'params': {'directory': url, 'media': 'video'}, 'id': 1}))
            _log('warm {}/{} ok: {}'.format(index + 1, len(urls), url[:90]))
        except Exception as exc:
            _log('warm {}/{} esuat: {}'.format(index + 1, len(urls), exc), xbmc.LOGWARNING)
        if monitor.waitForAbort(1.5):
            return


def _preload_home_widgets(monitor):
    """Preload the Home widgets once, right after startup.

    Kodi fills a widget container only when it becomes visible, so the first
    visit to each main menu entry showed an empty row. Focusing each entry at
    startup loads them in advance; the loop is skipped while the user is
    interacting and focus is put back afterwards.

    Meniul difera de la skin la skin: Beeflix il are in Container(301),
    Bingie in Container(900).
    """
    try:
        menu = '900'
        for _ in range(120):
            if monitor.abortRequested():
                return
            if xbmc.getCondVisibility('Player.HasVideo'):
                return
            best = ''
            for candidate in ('301', '900', '300', '50', '9000'):
                if xbmc.getInfoLabel(
                        'Container({}).ListItem.Property(submenuVisibility)'.format(candidate)):
                    best = candidate
                    break
            if not best:
                for candidate in ('301', '900', '300', '50', '9000'):
                    if xbmc.getInfoLabel('Container({}).NumItems'.format(candidate)) not in ('', '0'):
                        best = candidate
                        break
            if best:
                menu = best
                break
            monitor.waitForAbort(1)
        else:
            _log('preload sarit: meniul nu s-a incarcat')
            return
        try:
            count = int(xbmc.getInfoLabel('Container({}).NumItems'.format(menu)) or 0)
        except (TypeError, ValueError):
            count = 0
        if count < 2:
            _log('preload sarit: doar {} meniuri'.format(count))
            return
        try:
            original = int(xbmc.getInfoLabel('Container({}).Position'.format(menu)) or 0)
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
                _log('preload sarit: utilizator activ')
                return
        # cat timp dialogul de startup e vizibil, preload-ul nu se vede; altfel
        # parcurge toate meniurile, cu timp suficient ca widgeturile sa se incarce.
        limit = 20
        count = min(count, limit)
        dwell = 1.5
        interrupted = False
        _log('preload widgeturi: {} meniuri, {:.1f}s fiecare, busy={}'.format(
            count, dwell, busy))
        for index in range(count):
            if monitor.abortRequested():
                break
            if not busy and not xbmc.getCondVisibility('System.IdleTime(1)'):
                _log('preload intrerupt de utilizator')
                interrupted = True
                break
            xbmc.executebuiltin('SetFocus({},{},absolute)'.format(menu, index))
            if monitor.waitForAbort(dwell):
                break
            _log('preload {}/{}'.format(index + 1, count))
        # a doua trecere, mai lunga, pentru rubricile lente (Live TV / Power - vremea):
        # primul acces porneste addon-urile si descarca datele, al doilea le lasa sa apara.
        slow = []
        for index in range(count):
            label = xbmc.getInfoLabel(
                'Container({}).ListItemAbsolute({}).Label'.format(menu, index)).lower()
            if 'live tv' in label or 'power' in label:
                slow.append(index)
        for index in slow:
            if monitor.abortRequested():
                break
            if not busy and not xbmc.getCondVisibility('System.IdleTime(1)'):
                _log('preload intrerupt de utilizator')
                interrupted = True
                break
            xbmc.executebuiltin('SetFocus({},{},absolute)'.format(menu, index))
            if monitor.waitForAbort(3.0):
                break
            _log('preload lent {}/{}'.format(index + 1, count))
        xbmc.executebuiltin('SetFocus({},{},absolute)'.format(menu, original))
        _log('preload terminat, focus restaurat la {}'.format(original))
        # dupa preload, intra in zona de widgeturi: meniul se retrage si
        # widgeturile raman pe tot ecranul (comanda "dreapta" din telecomanda).
        # Nu facem asta daca utilizatorul a preluat deja controlul.
        if (not interrupted and not monitor.abortRequested()
                and xbmc.getSkinDir() != 'skin.bee.queen.silvo'):
            _retract_home_menu(monitor, menu)
    except Exception as exc:
        _log('preload widgeturi esuat: {}'.format(exc), xbmc.LOGWARNING)


def _retract_home_menu(monitor, menu):
    """Retrage meniul din stanga: muta focusul in zona de widgeturi.

    Comanda "dreapta" din meniu intra in widgeturi: meniul se retrage si
    widgeturile raman pe tot ecranul.
    """
    try:
        # asteapta lista de widgeturi stabilizata, ca o reincarcare sa
        # nu scoata focusul din widgeturi si sa para ca meniul revine
        for _ in range(12):
            if not xbmc.getCondVisibility('Container(993100).IsUpdating'):
                break
            if monitor.waitForAbort(0.5):
                return
        if not xbmc.getCondVisibility('Control.HasFocus({})'.format(menu)):
            _log('retragere meniu sarita: focusul nu e pe meniu')
            return
        pressed = 0
        for _ in range(6):
            if (xbmc.getCondVisibility('ControlGroup(3000).HasFocus()')
                    or not xbmc.getCondVisibility('Control.HasFocus({})'.format(menu))):
                break  # focusul a plecat din meniu - gata
            if not xbmc.getCondVisibility('System.IdleTime(1)'):
                _log('retragere meniu intrerupta: utilizator activ')
                return
            xbmc.executebuiltin('Action(Right)')
            pressed += 1
            if monitor.waitForAbort(2.0):
                return
        if xbmc.getCondVisibility('Control.HasFocus({})'.format(menu)):
            # inca in meniu: reincearca de pe primul item (widget deja incarcat)
            xbmc.executebuiltin('SetFocus({},0,absolute)'.format(menu))
            if monitor.waitForAbort(1.0):
                return
            xbmc.executebuiltin('Action(Right)')
            pressed += 1
            monitor.waitForAbort(2.0)
        _log('retragere meniu: {} comanda/zi, focus={}'.format(
            pressed, 'widgeturi' if (
                xbmc.getCondVisibility('ControlGroup(3000).HasFocus()')
                or not xbmc.getCondVisibility(
                    'Control.HasFocus({})'.format(menu))) else 'NEREUSIT'))
    except Exception as exc:
        _log('retragere meniu esuata: {}'.format(exc), xbmc.LOGWARNING)


def _retract_menu_after_startup(monitor):
    """Dupa update si incarcarea completa, retrage meniul din stanga.

    Preloaderul nu mai parcurge meniurile la pornire: Home se incarca in
    ritmul lui, iar cand totul e gata (dialoguri inchise, widgeturi stabile)
    intram in zona de widgeturi, ca meniul sa se retraga.
    """
    try:
        if xbmc.getSkinDir() == 'skin.bee.queen.silvo':
            return
        menu = ''
        for _ in range(120):
            if monitor.abortRequested() or xbmc.getCondVisibility('Player.HasVideo'):
                return
            if xbmc.getCondVisibility('Window.IsVisible(Home)'):
                for candidate in ('301', '900', '300', '50', '9000'):
                    if xbmc.getInfoLabel(
                            'Container({}).ListItem.Property(submenuVisibility)'.format(candidate)):
                        menu = candidate
                        break
                if not menu:
                    for candidate in ('301', '900', '300', '50', '9000'):
                        if xbmc.getInfoLabel('Container({}).NumItems'.format(candidate)) not in ('', '0'):
                            menu = candidate
                            break
            if menu:
                break
            if monitor.waitForAbort(1):
                return
        if not menu:
            _log('retragere meniu sarita: meniul nu s-a incarcat')
            return
        # update-ul si incarcarea completa: fara dialoguri, widgeturi stabile
        for _ in range(180):
            if monitor.abortRequested() or xbmc.getCondVisibility('Player.HasVideo'):
                return
            busy = (xbmc.getCondVisibility('Window.IsVisible(busydialog)')
                    or xbmc.getCondVisibility('Window.IsVisible(busydialognocancel)')
                    or xbmc.getCondVisibility('Window.IsVisible(DialogProgressBG.xml)')
                    or xbmc.getCondVisibility('System.HasActiveModalDialog'))
            if (not busy
                    and not xbmc.getCondVisibility('Container(993100).IsUpdating')
                    and xbmc.getCondVisibility('System.IdleTime(2)')):
                break
            if monitor.waitForAbort(1):
                return
        else:
            _log('retragere meniu sarita: incarcarea nu s-a terminat la timp')
            return
        _retract_home_menu(monitor, menu)
    except Exception as exc:
        _log('retragere meniu esuata: {}'.format(exc), xbmc.LOGWARNING)


def _current_view_id():
    """Id-ul numeric al view-ului activ (Container.Viewmode da doar numele)."""
    label = _info('Container.Viewmode').strip()
    if not label:
        return ''
    try:
        import xml.etree.ElementTree as ET
        import xbmcvfs
        path = xbmcvfs.translatePath('special://skin/extras/bingieviews.xml')
        if not xbmcvfs.exists(path):
            return ''
        for view in ET.parse(path).getroot().iter('view'):
            if (view.get('id') or '').strip() == label:
                return (view.get('value') or '').strip()
    except Exception as exc:
        _log('mapare view esuata: {}'.format(exc), xbmc.LOGWARNING)
    return ''


def _video_id_from(text):
    m = re.search(r'(?:video_id|videoid|v)=([\w-]{6,20})', text or '')
    if m:
        return m.group(1)
    m = re.search(r'youtu\.be/([\w-]{6,20})', text or '')
    return m.group(1) if m else ''


def _fire_trailer(trailer_url, tmdb_id, tvshow_id, dbtype, season, episode):
    video_id = _video_id_from(trailer_url)
    url = 'https://www.youtube.com/watch?v={}'.format(video_id) if video_id else ''
    xbmc.executebuiltin(
        'RunScript(script.beeflix.trailer,url={},tmdbid={},tvshowid={},dbtype={},'
        'season={},episode={},bg=0)'.format(
            url, tmdb_id, tvshow_id, dbtype, season, episode))
    _log('pornesc trailer din biblioteca: tmdb={} tvshow={} dbtype={} s{}e{} video={}'.format(
        tmdb_id, tvshow_id, dbtype, season, episode, video_id or 'TMDB'))


def _auto_trailer_enabled():
    """Trailerul automat e oprit doar daca e dezactivat explicit.

    Disable.AutoTrailerTMDBM (vechi) sau bifa din skin 'Play trailer in
    background' pusa pe false. Daca skinul nu are bifa (ex. Aeon), ramane
    pornit implicit.
    """
    if _cond('Skin.HasSetting(Disable.AutoTrailerTMDBM)'):
        return False
    try:
        import xbmcaddon
        skin = xbmcaddon.Addon(xbmc.getSkinDir())

        def _val(name):
            return (skin.getSetting(name) or '').strip().lower()

        # Beeflix: bifa "Play trailer in background"
        if _val('global.playtrailerinbg') == 'false':
            return False
        # Bingie: bifele proprii de trailer automat - daca exista cel putin
        # una si niciuna nu e activa, trailerul automat e oprit
        if _val('bingieautotrailer') or _val('spotlighttrailers'):
            if _val('bingieautotrailer') != 'true' and _val('spotlighttrailers') != 'true':
                return False
    except Exception:
        pass
    return True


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
        # preincarcarea widgeturilor in fundal (fara sa miste focusul)
        threading.Thread(target=_warm_widget_paths, args=(monitor,),
                         daemon=True).start()
        if PRELOAD_WIDGETS:
            # preload complet la pornire (widgeturi incarcate in avans)
            threading.Thread(target=_preload_home_widgets, args=(monitor,),
                             daemon=True).start()
        else:
            # preloader dezactivat: dupa incarcarea completa doar retragem meniul
            _log('preloader dezactivat la pornire')
            threading.Thread(target=_retract_menu_after_startup, args=(monitor,),
                             daemon=True).start()
    except Exception as exc:
        _log('thread de pornire indisponibil: {}'.format(exc), xbmc.LOGWARNING)
    home_win = xbmcgui.Window(10000)
    current_key = ''
    since = 0
    fired_key = ''
    fired_tmdb = ''
    warm_key = ''
    warm_video_id = ''
    auto_pending = False
    prev_has_video = False
    last_blocked = 0.0
    restore_focus_id = 0
    restore_pos = None
    last_container = ''
    _log('serviciu auto-trailer pornit')
    while not monitor.abortRequested():
        if monitor.waitForAbort(0.5):
            break
        # La schimbarea listei (alt addon, alt folder) anti-repetarea se reseteaza:
        # acelasi titlu poate primi trailer din nou in alt context.
        # Nu resetam insa din cauza schimbarilor facute de redarea trailerului
        # (containerul se schimba singur la start/stop) - altfel trailerul ar
        # reporni in bucla. Resetam doar cand utilizatorul navigheaza efectiv.
        container_now = _info('Container.FolderPath')
        if container_now != last_container:
            last_container = container_now
            if not auto_pending and xbmc.getGlobalIdleTime() < 15:
                fired_key = ''
                fired_tmdb = ''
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
            if not _auto_trailer_enabled():
                current_key = ''
                fired_key = ''
                continue
            if _blocked():
                last_blocked = time.time()
                current_key = ''
                continue
            if not _cond('Window.IsVisible(Home)'):
                view = _current_view_id()
                if (_cond('Window.IsActive(MyVideoNav.xml)')
                        and (not view
                             or _cond('Skin.HasSetting(View{}_DetailsAutoTrailer)'.format(view)))):
                    lib_key = (_info('Container.ListItem.UniqueId(tmdb)')
                               or _info('Container.ListItem.FileNameAndPath'))
                    now = time.time()
                    if not lib_key:
                        current_key = ''
                    elif lib_key != current_key:
                        current_key = lib_key
                        since = now
                    elif (lib_key != fired_key and now - since >= _delay_secs()
                          and now - last_blocked >= _COOLDOWN
                          and not _cond('Container.IsUpdating')):
                        tmdb_id = _info('Container.ListItem.UniqueId(tmdb)')
                        tvshow_id = _info('Container.ListItem.UniqueId(tvshow.tmdb)')
                        dbtype = _info('Container.ListItem.DBType')
                        season = _info('Container.ListItem.Season')
                        episode = _info('Container.ListItem.Episode')
                        content = _info('Container.Content')
                        fired_key = lib_key
                        ident = tmdb_id or tvshow_id
                        if ident.isdigit():
                            # acelasi titlu nu mai reporneste trailerul automat
                            # (lista are mai multe intrari pentru acelasi film)
                            if ident != fired_tmdb:
                                fired_tmdb = ident
                                _fire_trailer(
                                    _info('Container.ListItem.Trailer'),
                                    tmdb_id, tvshow_id, dbtype, season, episode)
                        elif (content not in ('addons', 'songs', 'albums', 'artists')
                              and _info('Container.ListItem.IsFolder') != 'true'):
                            # plugin fara id-uri pe item: identificam filmul pe TMDb
                            # dupa titlu + an, apoi pornim trailerul
                            title = (_info('Container.ListItem.Title')
                                     or _info('Container.ListItem.Label'))
                            year = _info('Container.ListItem.Year')
                            video_id, found_id = _tmdb_search_video(title, year, dbtype, content)
                            if video_id and found_id != fired_tmdb:
                                fired_tmdb = found_id
                                _log('trailer prin cautare TMDb: {!r} ({}) -> tmdb={} video={}'.format(
                                    title[:60], year, found_id, video_id))
                                _fire_trailer(
                                    'https://www.youtube.com/watch?v={}'.format(video_id),
                                    found_id, '', dbtype, season, episode)
                            elif not video_id:
                                _log('niciun trailer pentru titlul {!r} ({})'.format(
                                    title[:60], year))
                else:
                    current_key = ''
                continue
            # orice plugin video, nu doar TMDbHelper: itemul trebuie insa sa aiba id TMDb
            tmdb_now = _info('Container.ListItem.UniqueId(tmdb)')
            tvshow_now = _info('Container.ListItem.UniqueId(tvshow.tmdb)')
            if not tmdb_now.isdigit() and not tvshow_now.isdigit():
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
            if now - since < _delay_secs() or now - last_blocked < _COOLDOWN:
                continue
            # nu porni trailerul cat timp lista focusata se mai incarca (art lipsa)
            if _cond('Container.IsUpdating'):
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
