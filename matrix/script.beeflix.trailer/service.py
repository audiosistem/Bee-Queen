# -*- coding: utf-8 -*-
# Auto-trailer pe dwell pentru itemii TMDbHelper focusati (widgeturi Home):
# dupa intarzierea din setarea skinului (implicit 5s, 5-25 selectabil,
# dezactivabil din Skin Settings), porneste trailerul fullscreen prin
# plugin.video.youtube (fara subtitrari afisate). La terminare sau Stop,
# intoarcerea pe Home este lasata Kodi/StreamWatcher (fara reluare in bucla
# prin proprietatea AutoTrailerYouTube verificata de StreamWatcher).
import os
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
# Pre-incarcarea in fundal a tuturor widgeturilor la pornire (Files.GetDirectory
# pe fiecare widgetPath) e oprita: la pornire concureaza cu widgeturile vizibile
# din Home si le intarzie. Poate fi reactivata punand True.
WARM_WIDGETS = False
# Primul rand de widgeturi din Home are prioritate la pornire: skinul pune
# poarta BingieRowsGate (Startup.xml) si arata doar randul 1510 pana are
# continut; serviciul ridica poarta cand primul rand are elemente, ca sa apara
# primul sub masca de start si sa nu fie inlocuit de randul 2.
FIRST_ROW_PRIORITY = True
FIRST_ROW_WAIT = 6.0            # secunde de la afisarea Home cat il asteptam
FIRST_ROW_RELOAD_AFTER = 9.0    # daca inca e gol, fortez reincarcarea widgeturilor


def _log(msg, level=xbmc.LOGINFO):
    xbmc.log('{} {}'.format(LOG_PREFIX, msg), level)


_ADDON = None


def _addon():
    """Un singur obiect Addon reutilizat (crearea lui la fiecare 0.5s reincarca
    setarile si umple logul Kodi)."""
    global _ADDON
    if _ADDON is None:
        import xbmcaddon
        _ADDON = xbmcaddon.Addon('script.beeflix.trailer')
    return _ADDON


def _setting(name):
    """Every action of this script is opt-in via addon settings (all false by default)."""
    try:
        return (_addon().getSetting(name) or '').strip().lower() == 'true'
    except Exception:
        return False


def _setting_on(name):
    """Setare activa implicit cand lipseste din settings.xml al profilului."""
    try:
        raw = (_addon().getSetting(name) or '').strip().lower()
        return raw != 'false'
    except Exception:
        return True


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


def _user_input_recent():
    """Actiune reala de telecomanda/tastatura/mouse (Kodi reseteaza idle la
    terminarea redarii, deci nu folosim fereastra veche de 15s de aici)."""
    return xbmc.getGlobalIdleTime() < 3


_MOVIE_TV_DBTYPES = ('movie', 'tvshow', 'episode', 'season')
_MOVIE_TV_CONTENT = ('movies', 'tvshows', 'episodes', 'seasons')


def _looks_like_season_path():
    """Sezon intr-un plugin care nu seteaza DBType/Content (ex. playlistbee)."""
    path = _info('Container.ListItem.FileNameAndPath')
    if not re.search(r'[?&]season=(\d{1,2})(?:&|$)', path, re.I):
        return False
    return (_info('Container.ListItem.UniqueId(tvshow.tmdb)').isdigit()
            or _info('Container.ListItem.UniqueId(tmdb)').isdigit())


def _is_movie_or_tv_item():
    """True doar pentru iteme marcate explicit ca film sau serial."""
    if _looks_like_season_path():
        return True
    dbtype = _info('Container.ListItem.DBType').strip().lower()
    if dbtype in _MOVIE_TV_DBTYPES:
        return True
    content = _info('Container.Content').strip().lower()
    return content in _MOVIE_TV_CONTENT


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
    """Cauta trailerul cu sursa cea mai buna pentru autotraducere in limba Kodi."""
    from resources.lib import translated_source as ts
    video, score, reason = ts.best_trailer_video(
        tmdb_id, dbtype, ts.kodi_subtitle_lang())
    return video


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


def _kodi_subtitle_lang():
    """Limba aleasa in Kodi la Player > Language > Subtitle language, ca ISO
    639-1 (ex. 'de'); 'en' cand nu e setata o limba anume (none, original,
    forced_only, default) sau cand limba nu poate fi convertita."""
    import json
    raw = ''
    try:
        reply = json.loads(xbmc.executeJSONRPC(json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'method': 'Settings.GetSettingValue',
            'params': {'setting': 'locale.subtitlelanguage'}})) or '{}')
        raw = str((reply.get('result') or {}).get('value') or '').strip()
    except Exception:
        raw = ''
    if raw and raw.lower() not in ('none', 'original', 'forced_only', 'default',
                                   'forced', 'off'):
        try:
            code = str(xbmc.convertLanguage(raw, xbmc.ISO_639_1) or '').strip()
        except Exception:
            code = ''
        if code and code.isalpha() and len(code) == 2:
            return code.lower()
    return 'en'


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


def _translate(path):
    try:
        import xbmcvfs
        return xbmcvfs.translatePath(path)
    except Exception:
        return path


def _active_skin():
    try:
        return xbmc.getSkinDir() or ''
    except Exception:
        return ''


def _skin_resolution_folders():
    """Folderele de rezolutie ale skinului activ, in ordinea din addon.xml."""
    folders = []
    try:
        import xml.etree.ElementTree as ET
        root = ET.parse(_translate('special://skin/addon.xml')).getroot()
        for res in root.iter('res'):
            folder = (res.get('folder') or '').strip()
            if folder and folder not in folders:
                folders.append(folder)
    except Exception:
        pass
    for fallback in ('1080i', '16x9', '720p'):
        if fallback not in folders:
            folders.append(fallback)
    return folders


def _skin_include_file(filename='script-skinshortcuts-includes.xml'):
    """Fisierul de include al skinului activ, indiferent de rezolutie."""
    try:
        import xbmcvfs
        for folder in _skin_resolution_folders():
            path = xbmcvfs.translatePath(
                'special://skin/{}/{}'.format(folder, filename))
            if xbmcvfs.exists(path):
                return path
    except Exception:
        pass
    return ''


def _skin_marker_file():
    folder = _translate('special://profile/addon_data/script.beeflix.trailer/')
    return folder, os.path.join(folder, 'last_skin.txt')


def _load_skin_marker():
    try:
        _, marker = _skin_marker_file()
        with open(marker, 'r', encoding='utf-8') as fh:
            return fh.read().strip()
    except Exception:
        return ''


def _save_skin_marker(current):
    try:
        folder, marker = _skin_marker_file()
        if not os.path.isdir(folder):
            os.makedirs(folder)
        with open(marker, 'w', encoding='utf-8') as fh:
            fh.write(current)
    except Exception:
        pass


def _signal_skin_change(previous, current):
    """Anunta schimbarea skinului si curata proprietatile skinului vechi (opt-in)."""
    if not _setting('skinChangeNotify'):
        return
    if not previous or not current or previous == current:
        return
    _log('Skin schimbat: {} -> {}'.format(previous, current))
    try:
        xbmcgui.Dialog().notification(
            'Skin schimbat', '{} -> {}'.format(previous, current),
            xbmcgui.NOTIFICATION_INFO, 4000)
    except Exception:
        pass
    try:
        home = xbmcgui.Window(10000)
        for prop in ('BingieRowsGate', 'BingieFirstWidgetId'):
            home.clearProperty(prop)
    except Exception:
        pass


def _first_home_widget():
    """(id, path) pentru primul rand de widgeturi din Home.

    Randurile sunt generate de script.skinshortcuts in
    script-skinshortcuts-includes.xml; primul include widget_base cu
    condition="true" din template-ul Widgets este primul rand din Home.
    """
    try:
        import xml.etree.ElementTree as ET
        includes = _skin_include_file()
        if not includes:
            raise OSError(
                'script-skinshortcuts-includes.xml lipseste in skinul {}'.format(
                    _active_skin()))
        root = ET.parse(includes).getroot()
        for inc in root.iter('include'):
            name = inc.get('name') or ''
            if not name.startswith('skinshortcuts-template-Widgets-'):
                continue
            for child in inc.findall('include'):
                if (child.get('content') != 'widget_base'
                        or child.get('condition') != 'true'):
                    continue
                params = dict((p.get('name'), p.get('value') or '')
                              for p in child.findall('param'))
                wid = params.get('widgetid', '').strip()
                path = params.get('widgetPath', '').strip()
                if wid and path:
                    return wid, path
    except Exception as exc:
        _log('primul rand: nu pot citi include-urile skinului: {}'.format(exc),
             xbmc.LOGWARNING)
    return '', ''


def _warmable_path(path):
    """Path-ul widgetului fara parametrul reload (depinde de o proprietate)."""
    path = path.replace('&amp;', '&')
    return re.sub(r'[&?]reload=\$INFO\[[^\]]*\]', '', path)


def _boost_first_row(monitor):
    """Primul rand de widgeturi apare primul la pornire, sub masca de start.

    1. skinul pune la pornire poarta BingieRowsGate, care arata doar primul
       rand de widgeturi pana are continut (fara concurenta celorlalte
       randuri, deci se incarca primul);
    2. cand primul rand are elemente (sau dupa FIRST_ROW_WAIT) ridic poarta
       (ClearProperty BingieRowsGate), deci apar si celelalte randuri;
    3. daca primul rand a ramas gol, forteaza reincarcarea widgeturilor TMDb.
    """
    try:
        wid, path = _first_home_widget()
        if not wid:
            _log('primul rand: nu am gasit primul widget in skin')
            return
        xbmc.executebuiltin('SetProperty(BingieFirstWidgetId,{},home)'.format(wid))
        _log('primul rand: widget {} ({})'.format(wid, _warmable_path(path)[:90]))
        for _ in range(240):
            if monitor.abortRequested():
                return
            if _cond('Window.IsVisible(Home)'):
                break
            if monitor.waitForAbort(0.25):
                return
        else:
            return
        t_home = time.time()
        released = False
        reloaded = False
        while not monitor.abortRequested():
            try:
                items = int(_info('Container({}).NumItems'.format(wid)) or 0)
            except (TypeError, ValueError):
                items = 0
            elapsed = time.time() - t_home
            if items > 0:
                if not released:
                    xbmc.executebuiltin('ClearProperty(BingieRowsGate,home)')
                    _log('primul rand: {} elemente dupa {:.2f}s, dau drumul la restul'
                         .format(items, elapsed))
                break
            if not released and elapsed >= FIRST_ROW_WAIT:
                xbmc.executebuiltin('ClearProperty(BingieRowsGate,home)')
                released = True
                _log('primul rand: inca gol dupa {:.1f}s, dau drumul la restul'
                     .format(elapsed))
            if released and not reloaded and elapsed >= FIRST_ROW_RELOAD_AFTER:
                try:
                    xbmc.executebuiltin('SetProperty(TMDbHelper.Widgets.Reload,{},home)'
                                        .format(int(time.time())))
                    _log('primul rand: reincarcare fortata (gol dupa {:.1f}s)'
                         .format(elapsed))
                except Exception as exc:
                    _log('primul rand: reincarcare esuata: {}'.format(exc),
                         xbmc.LOGWARNING)
                reloaded = True
            if elapsed >= FIRST_ROW_RELOAD_AFTER + 6.0:
                _log('primul rand: a ramas gol dupa {:.1f}s'.format(elapsed))
                break
            if monitor.waitForAbort(0.25):
                return
    except Exception as exc:
        _log('primul rand: eroare: {}'.format(exc), xbmc.LOGWARNING)
        try:
            xbmc.executebuiltin('ClearProperty(BingieRowsGate,home)')
        except Exception:
            pass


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


def _first_widget_id():
    """Id-ul primului rand de widgeturi din Home (setat de skin la pornire)."""
    wid = ''
    try:
        wid = xbmc.getInfoLabel('Window(Home).Property(BingieFirstWidgetId)').strip()
    except Exception:
        wid = ''
    return wid or '1510'


def _startup_ready(menu):
    """Incarcarea si update-ul s-au terminat: putem retrage meniul.

    Conditii: Home afisat, fara dialoguri/busy, widgeturile nu se mai
    actualizeaza, poarta de pornire e ridicata (primul rand are continut),
    primul rand are elemente si utilizatorul nu a atins comenzile.
    """
    try:
        if not xbmc.getCondVisibility('Window.IsVisible(Home)'):
            return False
        if (xbmc.getCondVisibility('Window.IsVisible(busydialog)')
                or xbmc.getCondVisibility('Window.IsVisible(busydialognocancel)')
                or xbmc.getCondVisibility('Window.IsVisible(DialogProgressBG.xml)')
                or xbmc.getCondVisibility('System.HasActiveModalDialog')
                or xbmc.getCondVisibility('Window.IsVisible(DialogVideoInfo.xml)')
                or xbmc.getCondVisibility('Window.IsVisible(DialogConfirm.xml)')):
            return False
        if xbmc.getCondVisibility('Container(993100).IsUpdating'):
            return False
        if not xbmc.getCondVisibility('String.IsEmpty(Window(Home).Property(BingieRowsGate))'):
            return False
        wid = _first_widget_id()
        if not xbmc.getCondVisibility('Integer.IsGreater(Container({}).NumItems,0)'.format(wid)):
            return False
        if not xbmc.getCondVisibility('System.IdleTime(2)'):
            return False
        return True
    except Exception:
        return False


def _retract_home_menu(monitor, menu):
    """Retrage meniul din stanga: muta focusul in zona de widgeturi.

    Comanda "dreapta" din meniu intra in widgeturi: meniul se retrage si
    widgeturile raman pe tot ecranul, cu primul poster din primul rand
    focusat (onright-ul meniului din skin face SetFocus(1510)).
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
        # primul poster din primul rand trebuie sa ramana focusat
        wid = _first_widget_id()
        if (not xbmc.getCondVisibility('Control.HasFocus({})'.format(wid))
                and not xbmc.getCondVisibility('Control.HasFocus({})'.format(menu))
                and xbmc.getCondVisibility('Window.IsVisible(Home)')):
            # focusul a ajuns in widgeturi dar nu pe primul rand: il asez explicit
            try:
                xbmc.executebuiltin('SetFocus({},0,absolute)'.format(wid))
                monitor.waitForAbort(0.5)
            except Exception:
                pass
        try:
            ctrl = xbmc.getInfoLabel('System.CurrentControlID')
        except Exception:
            ctrl = '?'
        _log('retragere meniu: {} comanda/zi, focus={} (control {})'.format(
            pressed, 'widgeturi' if (
                xbmc.getCondVisibility('ControlGroup(3000).HasFocus()')
                or not xbmc.getCondVisibility(
                    'Control.HasFocus({})'.format(menu))) else 'NEREUSIT', ctrl))
    except Exception as exc:
        _log('retragere meniu esuata: {}'.format(exc), xbmc.LOGWARNING)


def _retract_menu_after_startup(monitor):
    """Dupa incarcare si update, retrage meniul din stanga.

    Ordinea la pornire: se incarca Home si widgeturile (primul rand primul),
    se termina update-urile/dialogurile, meniul primeste focus (dupa 3 s in
    Bingie), apoi comanda "dreapta" il retrage din cadru si primul poster
    ramane focusat; trailerul automat porneste de acolo dupa dwell.
    Meniul reapare doar la comanda "stanga" din zona de widgeturi.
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
        # asteapta incarcarea + update-ul + focusul pe meniu (pana la 60 s)
        deadline = time.time() + 60.0
        focus_waited = 0.0
        while time.time() < deadline:
            if monitor.abortRequested() or xbmc.getCondVisibility('Player.HasVideo'):
                return
            if _startup_ready(menu):
                if xbmc.getCondVisibility('Control.HasFocus({})'.format(menu)):
                    break
                # widgeturile sunt gata, dar meniul inca nu are focus:
                # il asteptam (Bingie il focuseaza la 3 s dupa Home)
                focus_waited += 0.5
                if focus_waited >= 8.0:
                    _log('retragere meniu sarita: meniul nu a primit focus')
                    return
            else:
                focus_waited = 0.0
            if monitor.waitForAbort(0.5):
                return
        else:
            _log('retragere meniu sarita: incarcarea nu s-a terminat la timp')
            return
        _log('retragere meniu: incarcarea s-a terminat, mut focusul in widgeturi')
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


def _fire_trailer(trailer_url, tmdb_id, tvshow_id, dbtype, season, episode, recap=False):
    video_id = _video_id_from(trailer_url)
    url = 'https://www.youtube.com/watch?v={}'.format(video_id) if video_id else ''
    xbmc.executebuiltin(
        'RunScript(script.beeflix.trailer,url={},tmdbid={},tvshowid={},dbtype={},'
        'season={},episode={},recap={},bg=1,full=1)'.format(
            url, tmdb_id, tvshow_id, dbtype, season, episode,
            '1' if recap else '0'))
    _log('pornesc {} din biblioteca: tmdb={} tvshow={} dbtype={} s{}e{} video={}'.format(
        'recap' if recap else 'trailer', tmdb_id, tvshow_id, dbtype,
        season, episode, video_id or 'TMDB'))


# ---------------------------------------------------------------------------
# Recap pentru sezoane (preluat din plugin.video.tmdbmovies):
# - serial (tvshow) -> trailerul serialului (logica existenta)
# - sezonul 1 -> nimic
# - sezonul N (N>=2) -> recap al sezonului N-1 (daca exista)
# - episoade -> nimic
# Valabil pentru ORICE plugin video cu seriale, nu doar TMDbHelper.
# ---------------------------------------------------------------------------
def _dbtype_now():
    return _info('Container.ListItem.DBType').strip().lower()


def _content_now():
    return _info('Container.Content').strip().lower()


def _is_season_item():
    return (_dbtype_now() == 'season' or _content_now() == 'seasons'
            or _looks_like_season_path())


def _dwell_key():
    """Cheie de dwell distincta pentru trailer de serial vs. recap de sezon.

    In listele de sezoane UniqueId(tmdb) e ID-ul serialului (acelasi ca la
    serialul insusi), deci fara sezon in cheie fired_key lasat de trailerul
    serialului blocheaza recap-ul S2/S3 pe toate sezoanele.
    """
    if _is_season_item():
        tid = (_info('Container.ListItem.UniqueId(tvshow.tmdb)')
               or _info('Container.ListItem.UniqueId(tmdb)')).strip()
        snum = _season_number()
        if tid and snum > 0:
            return 'recap:{}:s{}'.format(tid, snum)
    return (_info('Container.ListItem.UniqueId(tmdb)')
            or _info('Container.ListItem.FileNameAndPath')).strip()


def _is_episode_item():
    return _dbtype_now() == 'episode' or _content_now() == 'episodes'


def _season_number():
    for label in ('Container.ListItem.Season', 'ListItem.Season'):
        val = _info(label).strip()
        if val.isdigit():
            return int(val)
    for label in ('Container.ListItem.Title', 'Container.ListItem.Label'):
        val = _info(label) or ''
        m = re.search(r'\b(?:season|sezon(?:ul)?|s)\s*0?(\d{1,2})\b', val, re.I)
        if m:
            return int(m.group(1))
    return 0


def _show_name_for_recap():
    for label in ('Container.ListItem.TVShowTitle', 'ListItem.TVShowTitle',
                  'Container.ListItem.Title', 'Container.FolderName'):
        raw = (_info(label) or '').strip()
        raw = re.sub(r'\s*[-–|]?\s*(?:season|sezon(?:ul)?|s)\s*\d{1,2}\s*$', '', raw, flags=re.I).strip()
        if raw and not raw.isdigit() and raw.lower() not in ('..', 'seasons', 'sezoane'):
            return raw
    return ''


def _tmdb_show_meta(tv_id, season_num):
    """(show_name, air_date, networks) de pe TMDb pentru filtrul anti-spoiler."""
    key = _read_tmdb_api_key()
    if not key or not str(tv_id).isdigit():
        return '', '', []
    import json
    import urllib.request
    name, air_date, networks = '', '', []
    for path, idx in (('/3/tv/{}'.format(tv_id), 0),
                      ('/3/tv/{}/season/{}'.format(tv_id, season_num), 1)):
        try:
            url = 'https://api.themoviedb.org{}?api_key={}&language=en-US'.format(path, key)
            req = urllib.request.Request(url, headers={'User-Agent': 'Kodi'})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode('utf-8', 'replace'))
            if idx == 0:
                name = data.get('name') or ''
                networks = [str(n.get('name') or '') for n in (data.get('networks') or [])
                            if isinstance(n, dict) and n.get('name')]
            else:
                air_date = data.get('air_date') or ''
        except Exception:
            pass
    return name, air_date, networks


def _recap_video_id(tv_id, show_name, season_num):
    """Intoarce YouTube video_id pentru recap-ul sezonului precedent.

    Descoperirea se face direct prin InnerTube (translated_source.find_recaps),
    fara a depinde de plugin.video.tmdbmovies, deci functioneaza in orice build.
    """
    if season_num <= 1:
        return ''
    tv_id = str(tv_id or '').strip()
    show = (show_name or '').strip()
    air_date = ''
    networks = []
    if tv_id.isdigit():
        meta_name, air_date, networks = _tmdb_show_meta(tv_id, season_num)
        show = show or meta_name
    if not show:
        _log('recap sarit: nume serial necunoscut pentru sezonul {}'.format(season_num))
        return ''
    from resources.lib import translated_source as ts
    try:
        items = ts.find_recaps(tv_id, show, season_num, air_date=air_date,
                               max_items=10, networks=networks)
    except Exception as exc:
        _log('recap eroare pentru {} S{}: {}'.format(show, season_num, exc), xbmc.LOGWARNING)
        return ''
    if not items:
        _log('recap: niciun recap gasit pentru {} S{} (S{})'.format(
            show, season_num, season_num - 1))
        return ''
    # Cautam mai intai un recap cu sursa de autotraducere in limba Kodi;
    # vizualizarile si canalul oficial departureaza variantele egale.
    vid, score, reason = ts.best_recap(items, ts.kodi_subtitle_lang(), limit=12,
                                       prev_season=season_num - 1)
    if vid:
        best = next((it for it in items if it.get('key') == vid
                     or _video_id_from(it.get('url', '')) == vid), {})
        _log('recap pentru {} S{} -> S{}: {} | {} | {} ({}) | sursa {} ({})'.format(
            show, season_num, season_num - 1, (best.get('name') or '')[:60],
            best.get('channel') or '', best.get('views_text') or '', vid,
            score, reason))
    return vid


def _kodi_subtitle_streams():
    """Pistele de subtitrare raportate efectiv de Kodi pentru playerul video."""
    import json
    try:
        reply = json.loads(xbmc.executeJSONRPC(json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'method': 'Player.GetActivePlayers'})) or '{}')
        pid = 1
        for entry in reply.get('result') or []:
            if entry.get('type') == 'video':
                pid = int(entry.get('playerid'))
                break
        reply = json.loads(xbmc.executeJSONRPC(json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'method': 'Player.GetProperties',
            'params': {'playerid': pid,
                       'properties': ['subtitles', 'subtitleenabled']}})) or '{}')
        return (reply.get('result') or {}).get('subtitles') or []
    except Exception:
        return []


def _lang_variants(code):
    """ro -> {ro, rum, ron, ...}, cum raporteaza Kodi in Player.GetProperties."""
    out = {str(code or '').lower()}
    for fmt in (getattr(xbmc, 'ISO_639_2', None),
                getattr(xbmc, 'ISO_639_2T', None),
                getattr(xbmc, 'ISO_639_1', None)):
        if fmt is None:
            continue
        try:
            val = str(xbmc.convertLanguage(str(code or 'en'), fmt) or '').lower()
            if val:
                out.add(val)
        except Exception:
            pass
    return {v for v in out if v}


def _has_target_stream(streams, lang):
    wanted = _lang_variants(lang)
    for item in streams or []:
        code = str(item.get('language') or '').lower()
        if code in wanted or code.split('-')[0] in wanted:
            return True
    return False


def _translated_cache_ok(video_id, lang):
    """Exista fisier VTT tradus (adaptarea noastra sau fallback-ul playerului)?"""
    if not video_id or not lang:
        return False
    try:
        import xbmcvfs
        directory = xbmcvfs.translatePath('special://temp/yt_subs')
        dst = str(lang).split('-')[0].lower()
        for suffix in ('{}_{}_v3.vtt', '{}_{}.vtt'):
            path = os.path.join(directory, suffix.format(video_id, dst))
            if (os.path.isfile(path) and os.path.getsize(path) > 100
                    and time.time() - os.path.getmtime(path) < 30 * 86400):
                return True
    except Exception:
        pass
    return False


def _auto_trailer_enabled():
    """Trailerul automat e oprit doar daca e dezactivat explicit.

    Disable.AutoTrailerTMDBM (vechi) sau bifa din skin 'Play trailer in
    background' pusa pe false. Daca skinul nu are bifa (ex. Aeon), ramane
    pornit implicit.
    """
    if not (_setting('autoTrailer') or _setting('autoRecap')):
        return False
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
    if _setting('tmdbmPatch'):
        try:
            import tmdbm_patch
            tmdbm_patch.ensure_patched()
        except Exception as exc:
            _log('patch tmdbm indisponibil: {}'.format(exc), xbmc.LOGWARNING)
    monitor = xbmc.Monitor()
    try:
        if _setting('warmWidgets'):
            threading.Thread(target=_warm_widget_paths, args=(monitor,),
                             daemon=True).start()
        if _setting('preloadWidgets'):
            threading.Thread(target=_preload_home_widgets, args=(monitor,),
                             daemon=True).start()
        elif _setting('menuRetract'):
            threading.Thread(target=_retract_menu_after_startup, args=(monitor,),
                             daemon=True).start()
        if _setting('firstRowPriority'):
            threading.Thread(target=_boost_first_row, args=(monitor,),
                             daemon=True).start()
    except Exception as exc:
        _log('thread de pornire indisponibil: {}'.format(exc), xbmc.LOGWARNING)
    from resources.lib import played_once as _played
    _played.load()
    home_win = xbmcgui.Window(10000)
    _current_skin = _active_skin()
    if _setting('skinChangeNotify'):
        _signal_skin_change(_load_skin_marker(), _current_skin)
    _save_skin_marker(_current_skin)
    home_win.setProperty('BeeflixTrailer.ContextMenu',
                         '1' if _setting('contextTrailer') else '')
    current_key = ''
    since = 0
    fired_key = ''
    fired_tmdb = ''
    warm_key = ''
    warm_video_id = ''
    auto_pending = False
    pending_mark_rid = ''
    prev_has_video = False
    last_blocked = 0.0
    trailer_ended_at = 0.0
    restore_focus_id = 0
    restore_pos = None
    last_container = ''
    sub_check = {}
    sub_check_raw = ''
    sub_last_probe = 0.0
    _log('serviciu pornit (opt-in: trailer={}, recap={}, ctx={})'.format(
        _setting('autoTrailer'), _setting('autoRecap'), _setting('contextTrailer')))
    while not monitor.abortRequested():
        if monitor.waitForAbort(0.5):
            break
        # Verificare traducere: ruleaza la FIECARE tick, inaintea oricarui
        # continue din bucla; daca dupa ~15s Kodi nu are nicio pista in limba
        # selectata (si nici VTT tradus in cache), afisam mesajul clar.
        try:
            raw_check = home_win.getProperty('BeeflixTrailer.SubtitleCheck') or ''
            if raw_check != sub_check_raw:
                sub_check_raw = raw_check
                if raw_check:
                    import json
                    data = json.loads(raw_check)
                    token = str(data.get('token') or '')
                    if token and token != str(sub_check.get('token') or ''):
                        sub_check = dict(data)
                        sub_check['check_started'] = time.time()
                        sub_check['notified'] = False
                        _log('verificare sursa autotraducere: video={} lang={} recap={}'.format(
                            data.get('video_id') or '', data.get('lang') or '',
                            data.get('recap')))
                    elif token and sub_check and token == str(sub_check.get('token') or ''):
                        sub_check['status'] = data.get('status', sub_check.get('status', ''))
                        sub_check['reason'] = data.get('reason', '')
                else:
                    sub_check = {}
            if sub_check:
                chk_now = time.time()
                chk_started = float(sub_check.get('check_started') or chk_now)
                chk_status = str(sub_check.get('status') or '')
                chk_lang = str(sub_check.get('lang') or 'en')
                chk_vid = str(sub_check.get('video_id') or '')
                is_playing = _cond('Player.HasVideo')
                if is_playing and not sub_check.get('play_seen'):
                    sub_check['play_seen'] = True
                    sub_check['play_at'] = chk_now
                play_at = float(sub_check.get('play_at') or 0.0)
                # Activa pana apar pistele in Kodi (extragerea YouTube poate
                # dura 20-30s), apoi 12s de redare pentru confirmare/mesaj.
                if chk_status in ('native', 'native_asr'):
                    _log('subtitrare in limba {} nativa pe {}: nu e nevoie de traducere'.format(
                        chk_lang, chk_vid))
                    home_win.clearProperty('BeeflixTrailer.SubtitleCheck')
                    sub_check = {}
                elif sub_check.get('play_seen') and chk_now - play_at >= 12.0 or (
                        not is_playing and chk_now - chk_started > 45.0):
                    confirmed = False
                    if chk_now - sub_last_probe >= 1.0:
                        sub_last_probe = chk_now
                        streams = _kodi_subtitle_streams()
                        if _has_target_stream(streams, chk_lang) and (
                                chk_status in ('adapted', 'cached', 'rolling_asr', 'pending')
                                or _translated_cache_ok(chk_vid, chk_lang)):
                            confirmed = True
                        elif chk_status in ('adapted', 'cached') and _translated_cache_ok(chk_vid, chk_lang):
                            confirmed = True
                    if confirmed:
                        _log('traducere {} confirmata in Kodi: video={} status={}'.format(
                            chk_lang, chk_vid, chk_status))
                    elif not sub_check.get('notified'):
                        sub_check['notified'] = True
                        if _setting_on('noTranslationNotice'):
                            from resources.lib import translated_source as ts
                            ts.notify_no_translation(
                                chk_vid, chk_lang,
                                '{}:{}'.format(chk_status, sub_check.get('reason') or ''),
                                recap=bool(sub_check.get('recap')))
                    home_win.clearProperty('BeeflixTrailer.SubtitleCheck')
                    sub_check = {}
                elif sub_check.get('play_seen') and chk_now - sub_last_probe >= 1.0:
                    sub_last_probe = chk_now
                    streams = _kodi_subtitle_streams()
                    if (_has_target_stream(streams, chk_lang)
                            and (chk_status in ('adapted', 'cached', 'rolling_asr', 'pending')
                                 or _translated_cache_ok(chk_vid, chk_lang))) or (
                            chk_status in ('adapted', 'cached')
                            and _translated_cache_ok(chk_vid, chk_lang)):
                        _log('traducere {} confirmata in Kodi: video={} status={}'.format(
                            chk_lang, chk_vid, chk_status))
                        home_win.clearProperty('BeeflixTrailer.SubtitleCheck')
                        sub_check = {}
        except Exception as exc:
            _log('verificare traducere esuata: {}'.format(exc), xbmc.LOGWARNING)
        # skinul se poate schimba si fara repornirea Kodi
        _now_skin = _active_skin()
        if _now_skin and _now_skin != _current_skin:
            if _setting('skinChangeNotify'):
                _signal_skin_change(_current_skin, _now_skin)
            _save_skin_marker(_now_skin)
            _current_skin = _now_skin
        _ctx_val = '1' if _setting('contextTrailer') else ''
        if (home_win.getProperty('BeeflixTrailer.ContextMenu') or '') != _ctx_val:
            home_win.setProperty('BeeflixTrailer.ContextMenu', _ctx_val)
        # Schimbarea listei (alt addon, alt folder, revenire dupa playback)
        # NU mai re-armeaza garda: un titlu care a rulat o data nu se mai
        # reporneste la simpla miscare si revenire cu mark. Garda e legata de
        # identitatea TMDb in played_once.py, nu de Container.FolderPath.
        container_now = _info('Container.FolderPath')
        if container_now != last_container:
            last_container = container_now
        # Daca trailerul auto-pornit tocmai s-a terminat/oprit, restaurez
        # focusul pe posterul de pe care a pornit (utilizatorul poate sta
        # acolo sau schimba manual cu sagetile).
        has_video = _cond('Player.HasVideo')
        # Marcajul de redare unica se face DOAR cand redarea a pornit efectiv:
        # daca livrarea esueaza, titlul ramane liber pentru o incercare ulterioara.
        if pending_mark_rid and has_video:
            _played.mark_played(pending_mark_rid)
            _log('redare confirmata, titlu marcat: {}'.format(pending_mark_rid))
            pending_mark_rid = ''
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
            trailer_ended_at = time.time()
            # Redarea nu a mai pornit: eliberam calea pentru acest titlu.
            pending_mark_rid = ''
            # Garda anti-repetare ramane pe itemul care tocmai a rulat: daca
            # utilizatorul nu se misca, trailerul NU se mai repornește.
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
                             or _cond('Skin.HasSetting(View{}_DetailsAutoTrailer)'.format(view)))
                        and _is_movie_or_tv_item()):
                    lib_key = _dwell_key()
                    now = time.time()
                    if not lib_key:
                        current_key = ''
                    elif lib_key != current_key:
                        current_key = lib_key
                        since = now
                        # Fara re-armare la revenire: played_once decide daca
                        # acest titlu a avut deja redarea sa unica.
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
                        # Reguli Recap: episoadele nu pornesc nimic; sezonul 1
                        # nimic; sezonul N>=2 -> recap al sezonului N-1.
                        if _is_episode_item():
                            _log('episod la marcare: nimic (s{}e{})'.format(season, episode))
                            continue
                        if _is_season_item():
                            if not _setting('autoRecap'):
                                continue
                            _snum = _season_number()
                            if _snum <= 1:
                                _log('sezonul 1 la marcare: nimic')
                                continue
                            _rid = _played.identity_key(
                                tvshow_id or tmdb_id, 'tvshow', tvshow_id,
                                _snum - 1, '', recap=True)
                            if _played.already_played(_rid):
                                _log('recap S{} deja redat o data ({}), sarit'.format(
                                    _snum - 1, _rid))
                                continue
                            _vid = _recap_video_id(
                                tvshow_id or tmdb_id, _show_name_for_recap(), _snum)
                            if _vid:
                                pending_mark_rid = _rid
                                _fire_trailer(
                                    'https://www.youtube.com/watch?v={}'.format(_vid),
                                    tvshow_id or tmdb_id, tvshow_id, 'tvshow',
                                    _snum - 1, '', recap=True)
                            continue
                        if not _setting('autoTrailer'):
                            continue
                        ident = tmdb_id or tvshow_id
                        if ident.isdigit():
                            # acelasi titlu nu mai reporneste trailerul automat
                            # (lista are mai multe intrari pentru acelasi film)
                            _rid = _played.identity_key(ident, dbtype, tvshow_id)
                            if ident != fired_tmdb and not _played.already_played(_rid):
                                fired_tmdb = ident
                                pending_mark_rid = _rid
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
                            _rid = _played.identity_key(found_id, dbtype)
                            if (video_id and found_id != fired_tmdb
                                    and not _played.already_played(_rid)):
                                fired_tmdb = found_id
                                pending_mark_rid = _rid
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
            if not _is_movie_or_tv_item():
                current_key = ''
                continue
            key = _dwell_key()
            if not key:
                current_key = ''
                continue
            now = time.time()
            if key != current_key:
                current_key = key
                since = now
                # Nu mai re-armam la miscare/revenire: redarea unica e data de
                # played_once pe identitatea TMDb, indiferent de addon/lista.
                try:
                    home_win.clearProperty('AutoTrailerYouTube')
                except Exception:
                    pass
                # Pre-rezolvare in fundal la focus: doar API-ul TMDB pentru
                # video_id (sigur, fara invocare concurenta in pluginul YouTube
                # — warm-up-ul prin GetDirectory provoca "Multiple busy dialogs
                # active" si bloca pornirea la dwell).
                _tmdb_now = _info('Container.ListItem.UniqueId(tmdb)')
                if (_tmdb_now and _tmdb_now.isdigit()
                        and not _is_season_item() and not _is_episode_item()):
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
            # dupa ce trailerul auto-pornit s-a terminat/oprit si focusul a
            # fost restaurat pe acelasi poster, nu repornim imediat (lista se
            # poate reincarca putin; un al doilea RunScript ar porni in paralel)
            if trailer_ended_at and time.time() - trailer_ended_at < 8.0:
                continue
            tmdb_id = _info('Container.ListItem.UniqueId(tmdb)')
            dbtype = _info('Container.ListItem.DBType')
            tvshow_id = _info('Container.ListItem.UniqueId(tvshow.tmdb)')
            fired_key = key
            season_num = 0
            if _is_episode_item():
                _log('episod la marcare: nimic')
                continue
            if _is_season_item():
                if not _setting('autoRecap'):
                    continue
                season_num = _season_number()
                if season_num <= 1:
                    _log('sezonul 1 la marcare: nimic')
                    continue
                video_id = _recap_video_id(
                    tvshow_id or tmdb_id, _show_name_for_recap(), season_num)
                if video_id:
                    _log('dwell atins pentru sezonul {}, recap S{}: {}'.format(
                        season_num, season_num - 1, video_id))
            elif not _setting('autoTrailer'):
                continue
            elif warm_key == key and warm_video_id:
                video_id = warm_video_id
                _log('video_id din cache de la focus: {}'.format(video_id))
            else:
                video_id = _resolve_video_id(tmdb_id, dbtype)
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
            _rid = _played.identity_key(
                (tvshow_id or tmdb_id) if season_num else tmdb_id,
                'tvshow' if season_num else dbtype, tvshow_id,
                season_num - 1 if season_num else '', '', recap=bool(season_num))
            if _played.already_played(_rid):
                _log('dwell atins dar {} a fost deja redat o data, sarit'.format(_rid))
                continue
            pending_mark_rid = _rid
            auto_pending = True
            _cmd = 'RunScript(script.beeflix.trailer,url=https://www.youtube.com/watch?v={},tmdbid={},dbtype={}'.format(
                video_id, (tvshow_id or tmdb_id) if season_num else tmdb_id,
                'tvshow' if season_num else dbtype)
            if season_num:
                _cmd += ',tvshowid={},season={},recap=1'.format(tvshow_id, season_num - 1)
            _cmd += ',bg=1,full=1)'
            xbmc.executebuiltin(_cmd)
        except Exception as exc:
            _log('eroare bucla auto-trailer: {}'.format(exc), xbmc.LOGWARNING)
    _log('serviciu auto-trailer oprit')


if __name__ == '__main__':
    main()
