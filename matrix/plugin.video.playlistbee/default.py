import calendar
import concurrent.futures
import contextlib
import glob
import gzip
import hashlib
import json
import os
import re
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid as random
import webbrowser
import xml.etree.ElementTree as ET
import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs
import requests
import resources.lib.common as common
from datetime import datetime
from dateutil import parser
from dateutil import tz

AddonID = 'plugin.video.playlistbee'
Addon = xbmcaddon.Addon(AddonID)
AddonName = Addon.getAddonInfo("name")
icon = Addon.getAddonInfo('icon') or ''
addonDir = Addon.getAddonInfo('path')
iconsDir = os.path.join(addonDir, "resources", "images")


# ---------------------------------------------------------------------------
# All addon files (lists, cache, EPG, reports) are stored in:
# Kodi/addons/temp/plugin.video.playlistbee
# (settings.xml stays in userdata/addon_data, where Kodi keeps it;
# favorites and recently watched also stay there, see below)
# ---------------------------------------------------------------------------
old_data_dir = xbmcvfs.translatePath(Addon.getAddonInfo("profile"))
addon_data_dir = xbmcvfs.translatePath("special://home/addons/temp/{0}".format(AddonID))
cacheDir = os.path.join(addon_data_dir, "cache")
if not os.path.exists(cacheDir):
    os.makedirs(cacheDir)


def _migrate_old_data():
    # one time only: copy the old lists from addon_data into the new folder
    marker = os.path.join(addon_data_dir, ".migrated")
    if os.path.isfile(marker):
        return
    import shutil
    for fname in ("playLists.txt", "virtual_directoriesLists.txt",
                  "tempList.txt", "epg_nepotrivite.json", "epg_nepotrivite.txt"):
        src = os.path.join(old_data_dir, fname)
        dst = os.path.join(addon_data_dir, fname)
        try:
            if os.path.isfile(src) and not os.path.isfile(dst):
                shutil.copy2(src, dst)
        except Exception as ex:
            xbmc.log("[{0}] Migrare {1}: {2}".format(AddonID, fname, ex), 2)
    try:
        with open(marker, 'w') as f:
            f.write(str(time.time()))
    except Exception:
        pass


_migrate_old_data()

playlistsFile = os.path.join(addon_data_dir, "playLists.txt")
if not os.path.isfile(playlistsFile):
    try:
        with open(playlistsFile, 'w') as _f:
            _f.write("[]")
    except Exception:
        pass
vDirectoriesFile = os.path.join(addon_data_dir, "virtual_directoriesLists.txt")
tmpListFile = os.path.join(addon_data_dir, 'tempList.txt')
# Favorites and Recently watched stay in userdata/addon_data (not removed by cleanups),
# saved encoded (not as plain text), with a .bak backup copy
favoritesFile = os.path.join(old_data_dir, 'favorites.dat')
recentFile = os.path.join(old_data_dir, 'recently_watched.dat')
SECURE_FILES = (favoritesFile, recentFile)
_SECURE_HEADER = b'PBEE1:'
_SECURE_KEY = hashlib.sha256((AddonID + '|playlistbee|v1').encode()).digest()


def _xor(data):
    k = _SECURE_KEY
    return bytes(b ^ k[i % len(k)] for i, b in enumerate(data))


def _secure_encode(obj):
    import base64
    import zlib
    raw = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    body = _xor(zlib.compress(raw, 9))
    check = hashlib.sha1(body).hexdigest()[:8].encode()   # verificare integritate
    return _SECURE_HEADER + check + b':' + base64.b64encode(body)


def _secure_decode(blob):
    import base64
    import zlib
    if not blob.startswith(_SECURE_HEADER):
        raise ValueError("format necunoscut")
    check, b64 = blob[len(_SECURE_HEADER):].split(b':', 1)
    body = base64.b64decode(b64)
    if hashlib.sha1(body).hexdigest()[:8].encode() != check:
        raise ValueError("corrupted file")
    return json.loads(zlib.decompress(_xor(body)).decode('utf-8'))


def _secure_read(path):
    for candidate in (path, path + '.bak'):
        try:
            with open(candidate, 'rb') as f:
                return _secure_decode(f.read())
        except Exception:
            continue
    return []


def _secure_write(path, data):
    try:
        folder = os.path.dirname(path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        blob = _secure_encode(data)
        tmp = '{0}.{1}.tmp'.format(path, int(time.time() * 1000) % 10000000)   # unique name: two scripts may save at once
        with open(tmp, 'wb') as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(6):   # the file can be locked for a moment by another script
            try:
                if os.path.isfile(path):
                    try:
                        os.replace(path, path + '.bak')   # keep the previous version
                    except Exception:
                        pass
                os.replace(tmp, path)
                return True
            except Exception:
                if attempt == 5:
                    raise
                xbmc.sleep(150)
        return True
    except Exception as ex:
        xbmc.log("[{0}] Saving {1} failed: {2}".format(AddonID, os.path.basename(path), ex), 3)
        return False


def ReadList(path):
    if path in SECURE_FILES:
        return _secure_read(path)
    return common.ReadList(path)


def SaveList(path, data):
    if path in SECURE_FILES:
        return _secure_write(path, data)
    return common.SaveList(path, data)


def _migrate_secure_files():
    # old favorites/recently watched (plain text, from addon_data or temp) -> encoded format
    for new_path, old_name in ((favoritesFile, 'favorites.txt'), (recentFile, 'recently_watched.txt')):
        if os.path.isfile(new_path):
            continue
        sources = [os.path.join(addon_data_dir, old_name), os.path.join(old_data_dir, old_name)]
        sources = [x for x in sources if os.path.isfile(x)]
        if not sources:
            continue
        newest = max(sources, key=os.path.getmtime)   # newest version
        try:
            data = common.ReadList(newest) or []
            if _secure_write(new_path, data):
                for x in sources:
                    try:
                        os.replace(x, x + '.migrated')
                    except Exception:
                        pass
        except Exception as ex:
            xbmc.log("[{0}] Migrare {1}: {2}".format(AddonID, old_name, ex), 2)


_migrate_secure_files()

RECENT_ICON = os.path.join(iconsDir, "watch.png")
RECENT_MAX = 30            # how many entries the list keeps
RECENT_SAVE_EVERY = 30     # save the position every N seconds (in case of a crash)
RECENT_DONE_RATIO = 0.92   # over 92% watched = finished, removed from the list
RECENT_DONE_TAIL = 180     # or less than 3 minutes left = finished

if not os.path.isfile(favoritesFile):
    SaveList(favoritesFile, [])

if not os.path.isfile(recentFile):
    SaveList(recentFile, [])

if not os.path.isfile(vDirectoriesFile):
    SaveList(vDirectoriesFile, [])

makeGroups = Addon.getSetting("makeGroups") == "true"


# ---------------------------------------------------------------------------
# Speed: cached remote data with stale fallback
# - the pastebin index and parsed m3u lists are kept on disk for a while
# - if the network fails, the last good copy is used (no empty menu)
# ---------------------------------------------------------------------------
INDEX_URL = "https://pastebin.com/raw/nUnKYALT"
INDEX_CACHE_MIN = 10        # minutes the pastebin index is reused
LIST_CACHE_MIN = 60         # minutes a remote m3u is reused when the list has no cache set
FETCH_TIMEOUT = (5, 15)     # (connect, read) seconds, fails fast instead of hanging


def _fresh(path, minutes):
    try:
        return os.path.isfile(path) and time.time() - os.path.getmtime(path) < minutes * 60
    except Exception:
        return False


def GetIndexEntries():
    path = os.path.join(cacheDir, "index_cache.json")
    if _fresh(path, INDEX_CACHE_MIN):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    try:
        data = requests.get(INDEX_URL, timeout=FETCH_TIMEOUT, headers=EPG_HEADERS).json()
        if isinstance(data, list):
            tmp = path + ".tmp"
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, path)
            return data
    except Exception as ex:
        xbmc.log("[{0}] Index download failed, using the saved copy: {1}".format(AddonID, ex), 2)
    try:
        with open(path, 'r', encoding='utf-8') as f:   # stale copy
            return json.load(f)
    except Exception:
        return []


def LoadM3u(url, cache):
    """Parsed m3u with a local JSON cache; falls back to the last good copy if the download fails."""
    if not url.startswith('http'):
        return common.m3u2list(url, cache)
    minutes = cache if cache and cache > 0 else LIST_CACHE_MIN
    path = os.path.join(cacheDir, "m3u_{0}.json".format(hashlib.md5(url.encode()).hexdigest()))
    if _fresh(path, minutes):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    try:
        chList = common.m3u2list(url, 0)
        if chList:
            tmp = path + ".tmp"
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(chList, f, ensure_ascii=False, separators=(',', ':'))
            os.replace(tmp, path)
            return chList
    except Exception as ex:
        xbmc.log("[{0}] List download failed, using the saved copy: {1}".format(AddonID, ex), 2)
    try:
        with open(path, 'r', encoding='utf-8') as f:   # stale copy
            return json.load(f)
    except Exception:
        return []


def getLocaleString(string_id):
    return Addon.getLocalizedString(string_id)


def AddListItems(chList, addToVdir=True):
    cacheList = []
    i = 0

    for item in chList:
        mode = 1 if '.plx' in item["url"] else 2
        name = common.GetEncodeString(item["name"])

        image = item.get('image', '')
        uuid4 = item["uuid"]

        if image == "" or image is None:
            image = os.path.join(iconsDir, "default-list-image.png")

        logos = item.get('logos', '')
        epg = item.get('epg', '')
        cacheMin = item.get('cache', '0')
        if item["url"].startswith('http'):
            cacheList.append(hashlib.md5(item["url"].encode()).hexdigest())
        AddDir("[{0}]".format(name), item["url"], mode, image, logos, epg, index=i, uuid=uuid4, cacheMin=cacheMin, addToVdir=addToVdir)
        i += 1

    for the_file in os.listdir(cacheDir):
        file_path = os.path.join(cacheDir, the_file)
        try:
            if os.path.isfile(file_path) and re.match(r'^[0-9a-f]{32}$', the_file) and the_file not in cacheList:
                os.unlink(file_path)
        except Exception as ex:
            xbmc.log("{0}".format(ex), 3)


def Categories():
    AddDir("[B]{0}: {1}[/B] - {2} ".format(getLocaleString(30036), getLocaleString(30037) if makeGroups else getLocaleString(30038), getLocaleString(30039)), "setting", 50, os.path.join(iconsDir, "setting.png"), isFolder=False)

    # Meniu Favorite
    AddDir("[COLOR orange][B]{0}[/B][/COLOR]".format(getLocaleString(30003)), "favorites", 30, os.path.join(iconsDir, "bright_yellow_star.png"))

    # Meniu Recently watched
    AddDir("[COLOR deepskyblue][B]Recently watched[/B][/COLOR]", "recent", 80, RECENT_ICON)


    # Search menu
    AddDir("[COLOR red][B]Search[/B][/COLOR]", "search", 60, os.path.join(iconsDir, "search.png"))

    AddDir("[COLOR yellow][B]{0}[/B][/COLOR]".format(getLocaleString(30001)), "newList", 20, os.path.join(iconsDir, "NewList.ico"), isFolder=False)
    AddDir("[COLOR yellow][B]{0}[/B][/COLOR]".format(getLocaleString(30040)), "newDirectory", 43, os.path.join(iconsDir, "New-folder.png"), isFolder=False)
    AddDir("[COLOR lime][B]Refresh VOD (filme / seriale)[/B][/COLOR]", "refreshvod", 95, os.path.join(iconsDir, "setting.png"), isFolder=False)

    vDirs = ReadList(vDirectoriesFile)

    ignored = []
    for vdir in vDirs:
        if len(vdir["data"]) > 0:
            ignored += vdir["data"]

    i = 0
    chList = ReadList(playlistsFile)
    addList = []
    try:
        for uitem in chList:
            if "uuid" in uitem and uitem["uuid"] not in ignored:
                addList.append(chList[i])
            i += 1
    except Exception:
        addList = chList

    AddListItems(addList)

    def AddEntriesFromDict(entries):
        for entry in entries:
            AddDir("[{0}]".format(entry["name"]), entry["url"], 2, entry.get("image", ""), entry.get("logos", ""), entry.get("epg", ""), index=1, uuid=entry.get("uuid", "0"), cacheMin="0", addToVdir='')

    # AICI LISTELE
    try:
        entries_dict = GetIndexEntries()
        AddEntriesFromDict(entries_dict)
    except Exception:
        pass


def Search():
    search_string = GetKeyboardText("Search channel or list...").strip()
    if len(search_string) < 1:
        return

    chList = ReadList(playlistsFile)

    try:
        entries_dict = GetIndexEntries()
        chList.extend(entries_dict)
    except Exception:
        pass

    found_items = 0

    for item in chList:
        url = item.get("url", "")
        cache = int(item.get("cache", "0"))
        logos = item.get("logos", "")
        epg = item.get("epg", "")

        if search_string.lower() in item.get("name", "").lower():
            mode = 1 if '.plx' in url else 2
            AddDir("[List] {0}".format(item["name"]), url, mode, item.get("image", ""), logos, epg, uuid=item.get("uuid", "0"))
            found_items += 1

        if url != "":
            try:
                if '.plx' in url:
                    subList = common.plx2list(url, cache)
                    for channel in subList[1:]:
                        ch_name = channel.get("name", "")
                        if search_string.lower() in ch_name.lower():
                            iconimage = common.GetEncodeString(channel.get("thumb", ""))
                            if channel.get("type") == 'playlist':
                                AddDir("[Sub-list] {0}".format(ch_name), channel["url"], 1, iconimage)
                            else:
                                AddDir(ch_name, channel["url"], 3, iconimage, isFolder=False, IsPlayable=True)
                            found_items += 1
                else:
                    subList = LoadM3u(url, cache)
                    for channel in _dedupe_channels(subList):
                        ch_name = channel.get("display_name", "")
                        if search_string.lower() in ch_name.lower():
                            chUrl = common.GetEncodeString(channel["url"])
                            image = channel.get("tvg_logo", channel.get("logo", ""))
                            if logos != '' and image != "" and not image.startswith('http'):
                                image = logos + image
                            AddDir(ch_name, chUrl, 3, image, epg=epg, isFolder=False, IsPlayable=True)
                            found_items += 1
            except Exception as e:
                xbmc.log("Error while scanning the list during search: {0}".format(str(e)), 3)

    if found_items == 0:
        xbmcgui.Dialog().ok(AddonName, "No results found for: [COLOR yellow]{0}[/COLOR]".format(search_string))


def AddNewList():
    listName = GetKeyboardText(getLocaleString(30004)).strip()
    if len(listName) < 1:
        return
    listUrl = GetChoice(30002, 30005, 30006, 30016, 30017, fileType=1, fileMask='.plx|.m3u|.m3u8')
    if len(listUrl) < 1:
        return
    image = GetChoice(30022, 30022, 30022, 30024, 30025, 30021, fileType=2)
    logosUrl = '' if listUrl.endswith('.plx') else GetChoice(30018, 30019, 30020, 30019, 30020, 30021, fileType=0)
    if logosUrl.startswith('http') and not logosUrl.endswith('/'):
        logosUrl += '/'
    epgUrl = '' if listUrl.endswith('.plx') else GetChoice(30046, 30047, 30048, 30047, 30048, 30021, fileType=1, fileMask='.xml')
    cacheInMinutes = GetNumFromUser(getLocaleString(30034), '0') if listUrl.startswith('http') else 0
    if cacheInMinutes is None:
        cacheInMinutes = 0
    chList = ReadList(playlistsFile)
    for item in chList:
        if item["url"].lower() == listUrl.lower():
            xbmc.executebuiltin('Notification({0}, "{1}" {2}, 5000, {3})'.format(AddonName, item["name"], getLocaleString(30007), icon))
            return
    chList.append({"name": listName, "url": listUrl, "image": image, "logos": logosUrl, "epg": epgUrl, "cache": cacheInMinutes, "uuid": str(random.uuid4())})
    if SaveList(playlistsFile, chList):
        xbmc.executebuiltin("Container.Refresh()")


def GetChoice(choiceTitle, fileTitle, urlTitle, choiceFile, choiceUrl, choiceNone=None, fileType=1, fileMask=None, defaultText=""):
    choiceList = [getLocaleString(choiceFile), getLocaleString(choiceUrl)]
    if choiceNone is not None:
        choiceList = [getLocaleString(choiceNone)] + choiceList
    method = GetSourceLocation(getLocaleString(choiceTitle), choiceList)
    if choiceNone is None and method == 0 or choiceNone is not None and method == 1:
        if not defaultText.startswith('http'):
            defaultText = ""
        choice = GetKeyboardText(getLocaleString(fileTitle), defaultText).strip()
    elif choiceNone is None and method == 1 or choiceNone is not None and method == 2:
        if defaultText.startswith('http'):
            defaultText = ""
        choice = xbmcgui.Dialog().browse(fileType, getLocaleString(urlTitle), 'files', fileMask, False, False, defaultText)
    else:
        choice = ""
    return choice


def RemoveFromLists(iuuid, listFile):
    chList = ReadList(listFile)
    vDirsList = ReadList(vDirectoriesFile)

    i = 0
    for playlist in chList:
        if playlist["uuid"] == iuuid:
            del chList[i]
        i += 1

    for vDir in vDirsList:
        i = 0
        for uuid4 in vDir["data"]:
            if iuuid in uuid4:
                del vDir["data"][i]
            i += 1

    SaveList(listFile, chList)
    SaveList(vDirectoriesFile, vDirsList)

    xbmc.executebuiltin("Container.Refresh()")


def RemoveFromFavourites(index):
    favList = ReadList(favoritesFile)
    if index < 0 or index >= len(favList):
        return
    del favList[index]
    SaveList(favoritesFile, favList)
    xbmc.executebuiltin("Container.Refresh()")


def PlxCategory(url, cache):
    chList = common.plx2list(url, cache)
    background = chList[0]["background"]
    for channel in chList[1:]:
        iconimage = "" if "thumb" not in channel else common.GetEncodeString(channel["thumb"])
        name = common.GetEncodeString(channel["name"])
        if channel["type"] == 'playlist':
            AddDir("[{0}]".format(name), channel["url"], 1, iconimage, background=background)
        else:
            AddDir(name, channel["url"], 3, iconimage, isFolder=False, IsPlayable=True, background=background)
            tmpList.append({"url": channel["url"], "image": iconimage, "name": name})


# ---------------------------------------------------------------------------
# EPG rapid
# - the .xml.gz file is not saved to disk: it is read as a stream,
#   decompressed on the fly and parsed element by element
# - only the programmes of the next hours are kept, split by country
#   (by the ID suffix: "Pro.TV.ro" -> "ro"), in small JSON files
# - when a list is opened, only the countries that list needs are loaded
# - the first build runs in the background: the list shows immediately and
#   the EPG appears by itself when ready; later it refreshes in the background
# ---------------------------------------------------------------------------
# EPG fed by the countries checked in Settings (epg_cc_<cc>):
# none checked = EPG off; a country checked = only that country's
# EPG file is downloaded (epg_ripper_<CC>1.xml.gz on epgshare01).
_EPG_CC = ['ro', 'al', 'at', 'ba', 'be', 'bg', 'ca', 'ch', 'cz', 'de', 'dk', 'es', 'fi', 'fr', 'gr', 'hr', 'hu', 'it', 'nl', 'no', 'pl', 'pt', 'rs', 'se', 'tr', 'ua', 'uk', 'us']
_EPG_BASE = "https://epgshare01.online/epgshare01/epg_ripper_{0}1.xml.gz"
# Tari cu alta denumire de fisier pe epgshare01: BE2/CA2; US are doua fisiere (US2 + US_SPORTS1)
_EPG_URLS = {
    'be': ["https://epgshare01.online/epgshare01/epg_ripper_BE2.xml.gz"],
    'ca': ["https://epgshare01.online/epgshare01/epg_ripper_CA2.xml.gz"],
    'us': ["https://epgshare01.online/epgshare01/epg_ripper_US2.xml.gz",
           "https://epgshare01.online/epgshare01/epg_ripper_US_SPORTS1.xml.gz"],
}
_EPG_SCHEDULE_MAX = 5   # programmes shown in the info panel (current + following)


def _epg_countries():
    out = []
    for cc in _EPG_CC:
        try:
            if Addon.getSetting('epg_cc_' + cc).strip().lower() == 'true':
                out.append(cc)
        except Exception:
            pass
    return out


def _epg_enabled():
    return len(_epg_countries()) > 0


# ---------------------------------------------------------------------------
# EPG country of a playlist. The EPG is matched ONLY against the playlist's
# own country (e.g. Bulgaria -> epg_ripper_BG1), so a list always shows that
# country's programmes and language. Without this, a channel name that exists
# in several countries ("NOVA", "HBO", "MAX SPORT 1", "Eurosport 1", ...) took
# the EPG of the first selected country whose source happened to contain it
# (Romanian/Albanian/Czech programmes in the Bulgarian list).
# Lists not tied to one country (Ex-Yu = several countries, ChristMas, custom
# lists) keep using all selected countries, the majority country winning.
# ---------------------------------------------------------------------------
_LIST_COUNTRY_WORDS = {
    'albania': 'al', 'austria': 'at',
    'belgia': 'be', 'belgium': 'be',
    'bosnia': 'ba', 'bosniaihercegovina': 'ba', 'bosniaherzegovina': 'ba',
    'bulgaria': 'bg',
    'canada': 'ca',
    'cehia': 'cz', 'czech': 'cz', 'czechia': 'cz', 'czechrepublic': 'cz',
    'croatia': 'hr', 'hrvatska': 'hr',
    'danemarca': 'dk', 'denmark': 'dk',
    'finlanda': 'fi', 'finland': 'fi',
    'france': 'fr', 'franta': 'fr',
    'germania': 'de', 'germany': 'de', 'deutschland': 'de',
    'grecia': 'gr', 'greece': 'gr',
    'ungaria': 'hu', 'ungary': 'hu', 'hungary': 'hu',
    'italia': 'it', 'italy': 'it',
    'macedonia': 'mk',
    'olanda': 'nl', 'netherlands': 'nl', 'netherland': 'nl', 'holland': 'nl',
    'norvegia': 'no', 'norway': 'no',
    'polonia': 'pl', 'poland': 'pl', 'polska': 'pl',
    'portugal': 'pt', 'portugalia': 'pt',
    'romania': 'ro',
    'rusia': 'ru', 'russia': 'ru',
    'serbia': 'rs', 'srbija': 'rs',
    'slovenia': 'si', 'slovenija': 'si',
    'spania': 'es', 'spain': 'es', 'espana': 'es',
    'suedia': 'se', 'sweden': 'se', 'sverige': 'se',
    'elvetia': 'ch', 'switzerland': 'ch', 'schweiz': 'ch',
    'turcia': 'tr', 'turkey': 'tr', 'turkiye': 'tr',
    'ucraina': 'ua', 'ukraine': 'ua', 'ukraina': 'ua',
    'uk': 'uk', 'unitedkingdom': 'uk', 'greatbritain': 'uk',
    'usa': 'us', 'us': 'us', 'unitedstates': 'us',
}
# multi-country playlists: EPG is taken from the selected countries among these
_LIST_COUNTRY_GROUPS = {
    'exyu': ('ba', 'hr', 'rs', 'si', 'me', 'mk'),
}


def _list_country_key(text):
    s = unicodedata.normalize('NFKD', (text or '').lower())
    s = ''.join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r'[^a-z]+', '', s)
    return re.sub(r'\d+$', '', s)


def _list_country(label, url=''):
    """EPG country of a playlist ('bg', or a tuple for multi-country lists
    like Ex-Yu), or None when the list is not tied to a country.
    The URL file name is checked first (Bulgaria.m3u8, BULGARIA2.m3u8,
    Danemarca.m3u8 ...), then the list label."""
    cands = []
    if url:
        try:
            path = urllib.parse.urlsplit(url).path
            stem = urllib.parse.unquote(path.rstrip('/').rsplit('/', 1)[-1])
            stem = re.sub(r'\.(m3u8?|txt|plx)$', '', stem, flags=re.IGNORECASE)
            cands.append(stem)
        except Exception:
            pass
    if label:
        cands.append(label)
    for raw in cands:
        key = _list_country_key(raw)
        if key in _LIST_COUNTRY_WORDS:
            return _LIST_COUNTRY_WORDS[key]
        if key in _LIST_COUNTRY_GROUPS:
            return _LIST_COUNTRY_GROUPS[key]
    return None


# ---------------------------------------------------------------------------
# Live TV channel logo -> 2:3 poster (resources/lib/logos.py).
# A channel logo is a wide image, but TriPanel/info panels show it in a tall
# (~2:3) frame with aspectratio "scale", so the logo gets stretched and
# cropped. The plugin composites the logo, centred and fitted, onto a
# transparent 2:3 canvas and exposes that PNG as ListItem.Art(poster).
# The list row keeps the original logo (icon/thumb); VOD items are untouched.
# ---------------------------------------------------------------------------
_LOGO_CACHE_DIR = os.path.join(addon_data_dir, 'logos')
_LOGO_PREFETCH_BUDGET = 3.5   # max seconds spent preparing posters before listing
_LOGO_PREFETCH_WORKERS = 16


def _live_logo_poster(image):
    """
    Returns the path of a local 2:3 PNG with the channel logo centred, or ''
    if it could not be prepared (the caller then keeps the original art).
    """
    if not image or not image.lower().startswith('http'):
        return ''
    try:
        import resources.lib.logos as logos
        out = logos.pad_logo(image, _LOGO_CACHE_DIR)
        if out:
            return out
        if logos.LAST_ERROR:
            xbmc.log('[{0}] logo poster skipped ({1}): {2}'.format(
                AddonID, logos.LAST_ERROR, image[:90]), 2)
    except Exception as ex:
        xbmc.log('[{0}] logo padding failed: {1}'.format(AddonID, str(ex)), 2)
    return ''


def _prefetch_live_logos(channels):
    """
    Prepares the 2:3 poster PNGs for the live channels about to be listed,
    in parallel and within a short time budget; whatever is not ready in
    time keeps the original logo and is built on the next open (the PNGs
    are cached in addon_data/logos).
    """
    if not channels:
        return
    try:
        import resources.lib.logos as logos
    except Exception:
        return
    if not logos._HAS_PIL:
        return
    urls = []
    seen = set()
    for c in channels:
        if IsVodChannel(c):
            continue
        u = (c.get('tvg_logo') or c.get('logo') or '').strip()
        if not u.lower().startswith('http') or u in seen:
            continue
        seen.add(u)
        urls.append(u)
    if not urls:
        return
    start = time.time()
    deadline = start + _LOGO_PREFETCH_BUDGET

    def _one(u):
        if time.time() > deadline:
            return
        try:
            logos.pad_logo(u, _LOGO_CACHE_DIR, timeout=5)
        except Exception:
            pass

    ex = None
    try:
        ex = concurrent.futures.ThreadPoolExecutor(max_workers=_LOGO_PREFETCH_WORKERS)
        futs = []
        for u in urls:
            if time.time() > deadline:
                break
            futs.append(ex.submit(_one, u))
        # wait() intoarce controlul la expirarea bugetului; sarcinile inca in
        # zbor nu mai blocheaza afisarea listei (nu folosim 'with', care ar
        # astepta terminarea lor la iesire).
        concurrent.futures.wait(futs, timeout=max(0.1, deadline - time.time()))
        try:
            ex.shutdown(wait=False, cancel_futures=True)
        except TypeError:   # Python 3.8 (Kodi 19)
            ex.shutdown(wait=False)
    except Exception as err:
        xbmc.log('[{0}] logo prefetch failed: {1}'.format(AddonID, str(err)), 2)
        if ex is not None:
            try:
                ex.shutdown(wait=False)
            except Exception:
                pass


def _epg_country_urls(cc):
    if cc in _EPG_URLS:
        return list(_EPG_URLS[cc])
    return [_EPG_BASE.format(cc.upper())]


def _epg_for_countries(epg_urls, channels, list_key='', list_label=''):
    if not epg_urls:
        return None
    if len(epg_urls) == 1:
        return FastEpg(epg_urls[0], channels, list_key, list_label)
    parts = [FastEpg(_u, channels, list_key, list_label) for _u in epg_urls]
    # majority country of the list first: for a channel present in several
    # sources, the programme of the country that matched most channels of
    # this list wins (not simply the first country selected in Settings)
    parts.sort(key=lambda p: -len(p.match))
    merged = parts[0]
    for _other in parts[1:]:
        for _k, _v in _other.match.items():
            merged.match.setdefault(_k, _v)
        merged.progs.update(_other.progs)
        merged.ok = merged.ok or _other.ok
    return merged


# Default EPG: used automatically for any list that has no other EPG set
DEFAULT_EPG_URL = "https://epgshare01.online/epgshare01/epg_ripper_ALL_SOURCES1.xml.gz"

EPG_DIR = os.path.join(cacheDir, "epg_fast")
EPG_REFRESH_HOURS = 6      # refresh interval in hours (background)
EPG_WINDOW_HOURS = 14      # how many hours of programmes are kept
EPG_MAX_PER_CHANNEL = 60   # programmes kept per channel (covers the window even for 15-min shows)
EPG_INDEX_VERSION = 6     # bump when channel matching/index content changes -> automatic rebuild
EPG_MATCH_KEEP = 12       # match caches kept per EPG source (one per opened list)
EPG_LOCK_MINUTES = 2       # the lock expires if the download shows no activity
EPG_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36',
    'Accept': '*/*'
}

# tags ignored when matching with the EPG: Fibra, 8K, 4K, FHD, UHD, HEVC (and HD, SD etc.),
# alone or in any combination: "4KFHD", "FHD HEVC", "UHD/8K", "FIBRA 4K-UHD"...
_Q_PART = r'(?:fibra|8k|4k|fhd|uhd|hevc|h265|h264|hd|sd|1080p?|720p?|2160p?|50fps|60fps|25fps|backup|bk)'
_QUALITY_RE = re.compile(r'(?<!\w)' + _Q_PART + r'(?:[\s/\-_+|.]*' + _Q_PART + r')*[\W_]*$')  # only at the end
_PREFIX_RE = re.compile(r'^\s*[a-z]{2,3}\s*[:|\-]\s*')
# country tags at the end: "(FR)", "[NL]", "(DE)" -> used as a country hint, not as a name
_CC_TAG_RE = re.compile(r'[\s\-|]*[\(\[]\s*([a-z]{2,3})\s*[\)\]]\s*$')
_LOOSE_WORDS = set(['tv', 'channel', 'kanal', 'canal', 'television', 'televizija', 'televizioni', 'the', 'and'])
# Brand names spelled differently in the country's EPG (international/abbreviated
# name -> the EPG's own normalized name, in the local script). Only used when
# the normal matching found nothing, so it cannot override an exact match.
_EPG_ALIASES = {
    'bulgariaonair': ('българияонеър',),
    'nova': ('нователевизия',),
    'diemafamily': ('диемафемили',),
    'ngc': ('nationalgeographicchannel',),
    'ngcwild': ('natgeowild',),
    'natgeowild': ('natgeowild',),
    'natgeo': ('nationalgeographicchannel',),
}
_TRANSLIT = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'e', 'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y',
    'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u', 'ф': 'f',
    'х': 'h', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'sch', 'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya',
    'і': 'i', 'ї': 'yi', 'є': 'ye', 'ґ': 'g', 'ђ': 'dj', 'ј': 'j', 'љ': 'lj', 'њ': 'nj', 'ћ': 'c', 'џ': 'dz', 'ѓ': 'g', 'ќ': 'k', 'ѕ': 'dz',
    'α': 'a', 'β': 'v', 'γ': 'g', 'δ': 'd', 'ε': 'e', 'ζ': 'z', 'η': 'i', 'θ': 'th', 'ι': 'i', 'κ': 'k', 'λ': 'l',
    'μ': 'm', 'ν': 'n', 'ξ': 'x', 'ο': 'o', 'π': 'p', 'ρ': 'r', 'σ': 's', 'ς': 's', 'τ': 't', 'υ': 'y', 'φ': 'f',
    'χ': 'ch', 'ψ': 'ps', 'ω': 'o'
}
_TRANSLIT.update({'ł': 'l', 'đ': 'd', 'ø': 'o', 'ß': 'ss', 'ı': 'i', 'æ': 'ae', 'œ': 'oe', 'þ': 'th', 'ð': 'd', 'ŋ': 'n'})
_NUMWORDS = {'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5', 'six': '6', 'seven': '7', 'eight': '8', 'nine': '9', 'ten': '10'}


def _epg_base(name):
    # cleaned text (lower case, no diacritics, no "RO:" prefix, no quality tags) + country hint
    # keep Cyrillic 'й' as 'j' (otherwise it loses its mark and becomes 'и')
    n = unicodedata.normalize('NFKD', CleanName(name).lower().replace('й', 'j'))
    n = ''.join(ch for ch in n if not unicodedata.combining(ch))
    n = re.sub(r'^\s*(?:\[[^\]]*\]\s*)+', '', n)  # leading [CODE] tags in EPG ids/names, e.g. "[SVT1HD] SVT1 HD"
    n = _PREFIX_RE.sub('', n)
    cc = ''
    for _ in range(2):  # e.g. "DAZN 2 FHD (FR)" -> country tag, then quality
        m = _CC_TAG_RE.search(n)
        if m:
            cc = cc or m.group(1)
            n = n[:m.start()]
        n = _QUALITY_RE.sub('', n.strip()) or n
    while True:  # trailing region/language tags: "(GB,EN)", "[UA-UA]", "(US,en-US)"
        m = re.search(r'\s*[\[\(][^\[\]()]*[\]\)]\s*$', n)
        if not m:
            break
        n = n[:m.start()].rstrip()
    n = _QUALITY_RE.sub('', n.strip()) or n
    n = re.sub(r'\b(one|two|three|four|five|six|seven|eight|nine|ten)\b', lambda m: _NUMWORDS[m.group(1)], n)
    return n, cc


def _epg_norm(name):
    # exact key: works for any alphabet (Latin with diacritics, Cyrillic, Greek, Arabic etc.)
    n, _ = _epg_base(name)
    return re.sub(r'[\W_]+', '', n)


def _epg_loose(name):
    # loose key: Cyrillic/Greek -> Latin transliteration, without words like TV/Channel/Kanal,
    # unified spelling variants (j/y, kh/h) - e.g. "PERVYJ KANAL" = "Первый канал"
    n, _ = _epg_base(name)
    n = ''.join(_TRANSLIT.get(ch, ch) for ch in n)
    words = [w for w in re.split(r'[\W_]+', n) if w and w not in _LOOSE_WORDS]
    n = ''.join(words)
    n = n.replace('kh', 'h').replace('j', 'y').replace('yy', 'y').replace('iy', 'y')
    # too short (1 char) = risky, not used; 2-char keys ("M1", "78") are needed for short channel names
    return n if len(n) >= 2 else ''


def _epg_cc_hint(name):
    return _epg_base(name)[1]


def _epg_paths(epg_url):
    key = hashlib.md5(epg_url.encode()).hexdigest()[:12]
    base = os.path.join(EPG_DIR, key)
    return base, os.path.join(base, "names.json"), os.path.join(base, "meta.json"), os.path.join(base, "building.lock")


def _epg_country(chid):
    if '.' in chid:
        cc = chid.rsplit('.', 1)[1].lower()
        if 1 < len(cc) <= 4 and cc.isalnum():
            return cc
    return "xx"


def _xmltv_ts(value):
    # "20261210140000 +0200" -> epoch UTC
    try:
        v = value.strip()
        ts = calendar.timegm((int(v[0:4]), int(v[4:6]), int(v[6:8]), int(v[8:10]), int(v[10:12]), int(v[12:14] or 0), 0, 0, 0))
        off = v[14:].strip()
        if off and off[0] in '+-' and len(off) >= 5:
            secs = int(off[1:3]) * 3600 + int(off[3:5]) * 60
            ts = ts - secs if off[0] == '+' else ts + secs
        return ts
    except Exception:
        return None


def _epg_meta(epg_url):
    _, _, meta_file, _ = _epg_paths(epg_url)
    try:
        with open(meta_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None


def _epg_is_building(epg_url):
    _, _, _, lock = _epg_paths(epg_url)
    return os.path.isfile(lock) and time.time() - os.path.getmtime(lock) < EPG_LOCK_MINUTES * 60


class _GzAuto(object):
    """Reads a stream and decompresses it on the fly only if it really is .gz (by the 1f 8b signature)."""
    def __init__(self, raw):
        self._raw = raw
        self.bytes_in = 0
        head = raw.read(2)
        if head == b'\x1f\x8b':
            import zlib
            self._z = zlib.decompressobj(16 + zlib.MAX_WBITS)
            self._buf = self._z.decompress(head)
        else:
            self._z = None
            self._buf = head
        self._eof = False

    def read(self, size=65536):
        if size is None or size < 0:
            size = 65536
        while len(self._buf) < size and not self._eof:
            chunk = self._raw.read(65536)
            self.bytes_in += len(chunk or b'')
            if not chunk:
                self._eof = True
                if self._z is not None:
                    self._buf += self._z.flush()
                break
            if self._z is not None:
                data = self._z.decompress(chunk)
                # .gz archives made of several members
                while self._z.unused_data:
                    rest = self._z.unused_data
                    import zlib
                    self._z = zlib.decompressobj(16 + zlib.MAX_WBITS)
                    data += self._z.decompress(rest)
                self._buf += data
            else:
                self._buf += chunk
        out, self._buf = self._buf[:size], self._buf[size:]
        return out


def M3uHeaderEpg(m3u_url):
    """EPG address from the list header: #EXTM3U url-tvg="..." / x-tvg-url="..." (cached 24h)."""
    if not m3u_url:
        return ''
    cache_file = os.path.join(cacheDir, "m3uepg_{0}.txt".format(hashlib.md5(m3u_url.encode()).hexdigest()[:12]))
    try:
        if os.path.isfile(cache_file) and time.time() - os.path.getmtime(cache_file) < 24 * 3600:
            with open(cache_file, 'r', encoding='utf-8') as f:
                return f.read().strip()
    except Exception:
        pass
    head = b''
    try:
        if m3u_url.startswith('http'):
            r = requests.get(m3u_url, stream=True, timeout=8, headers=EPG_HEADERS)
            for chunk in r.iter_content(4096):
                head += chunk
                if b'\n' in head or len(head) >= 8192:
                    break
            r.close()
        else:
            with open(xbmcvfs.translatePath(m3u_url), 'rb') as f:
                head = f.read(8192)
    except Exception:
        return ''
    first = head.decode('utf-8', 'ignore').lstrip('\ufeff').split('\n')[0]
    m = re.search(r'(?:url-tvg|x-tvg-url|tvg-url)\s*=\s*"([^"]+)"', first, re.IGNORECASE)
    epg_url = m.group(1).split(',')[0].strip() if m else ''
    try:
        with open(cache_file, 'w', encoding='utf-8') as f:
            f.write(epg_url)
    except Exception:
        pass
    return epg_url


def BuildFastEpg(epg_url, force=False):
    if not _epg_enabled():
        xbmc.log("[{0}] Fast EPG: disabled in settings, skipping".format(AddonID), 2)
        return
    base, names_file, meta_file, lock = _epg_paths(epg_url)
    if not force:
        # index proaspat: nu are rost sa descarcam din nou 200+ MB
        try:
            with open(meta_file, 'r', encoding='utf-8') as f:
                _m = json.load(f)
            if (_m.get('v', 1) == EPG_INDEX_VERSION
                    and time.time() - _m.get('built', 0) < EPG_REFRESH_HOURS * 3600):
                xbmc.log("[{0}] Fast EPG: index is fresh, skipping the download".format(AddonID), 2)
                return
        except Exception:
            pass
    if _epg_is_building(epg_url) and not force:
        xbmc.log("[{0}] Fast EPG: already downloading, not starting another download".format(AddonID), 2)
        return
    if not os.path.isdir(base):
        os.makedirs(base)
    with open(lock, 'w') as f:
        f.write(str(time.time()))

    t0 = time.time()
    now = time.time()
    t_min = now - 3 * 3600
    t_max = now + EPG_WINDOW_HOURS * 3600
    names = {}
    shards = {}
    all_channels = []
    resp = None
    progress = xbmcgui.DialogProgressBG()
    progress.create(AddonName, "EPG: conectare...")
    kodiMonitor = xbmc.Monitor()
    ok = False
    try:
        xbmc.log("[{0}] Fast EPG: starting download {1}".format(AddonID, epg_url), 2)
        if epg_url.startswith('http'):
            # download only if the upstream file changed (ETag / Last-Modified);
            # the conditional headers are used only when the existing index was
            # built by this same EPG_INDEX_VERSION - after a version bump the
            # file must be parsed again (e.g. more programmes kept per channel)
            hdrs = dict(EPG_HEADERS)
            try:
                with open(meta_file, 'r', encoding='utf-8') as f:
                    _old = json.load(f)
                if _old.get('v', 1) == EPG_INDEX_VERSION:
                    if _old.get('etag'):
                        hdrs['If-None-Match'] = _old['etag']
                    if _old.get('lastmod'):
                        hdrs['If-Modified-Since'] = _old['lastmod']
            except Exception:
                pass
            resp = requests.get(epg_url, stream=True, timeout=(15, 60), headers=hdrs)
            if resp.status_code == 304:
                xbmc.log("[{0}] Fast EPG: unchanged upstream (304), keeping the existing index".format(AddonID), 2)
                with open(meta_file, 'w', encoding='utf-8') as f:
                    json.dump({"built": now, "url": epg_url, "v": EPG_INDEX_VERSION,
                               "etag": hdrs.get('If-None-Match', ''),
                               "lastmod": hdrs.get('If-Modified-Since', '')}, f)
                return
            xbmc.log("[{0}] Fast EPG: HTTP {1}, {2}, {3} bytes".format(
                AddonID, resp.status_code, resp.headers.get('Content-Type', '?'), resp.headers.get('Content-Length', '?')), 2)
            resp.raise_for_status()
            total = int(resp.headers.get('Content-Length') or 0)
            resp.raw.decode_content = True  # if the server sends compressed data (Content-Encoding), it is decompressed here
            src = _GzAuto(resp.raw)
        else:
            path = xbmcvfs.translatePath(epg_url)
            total = os.path.getsize(path)
            src = _GzAuto(open(path, 'rb'))

        n_prog = 0
        last_ui = 0
        context = ET.iterparse(src, events=('start', 'end'))
        _, root = next(context)
        for event, elem in context:
            if event != 'end':
                continue
            tag = elem.tag
            if tag == 'programme':
                chid = elem.get('channel')
                start = _xmltv_ts(elem.get('start', ''))
                stop = _xmltv_ts(elem.get('stop', ''))
                if chid and start is not None and stop is not None and stop > t_min and start < t_max:
                    shard = shards.setdefault(_epg_country(chid), {})
                    progs = shard.setdefault(chid, [])
                    if len(progs) < EPG_MAX_PER_CHANNEL:
                        title = elem.findtext('title') or ''
                        progs.append([start, stop, title.strip()])
                n_prog += 1
                root.clear()
            elif tag == 'channel':
                chid = elem.get('id')
                if chid:
                    icon_el = elem.find('icon')
                    ch_icon = icon_el.get('src', '') if icon_el is not None else ''
                    base_id = chid.rsplit('.', 1)[0]
                    keys = set([_epg_norm(base_id)])
                    loose = _epg_loose(base_id)
                    if loose:
                        keys.add('~' + loose)
                    for dn in elem.findall('display-name'):
                        if dn.text:
                            keys.add(_epg_norm(dn.text))
                            loose = _epg_loose(dn.text)
                            if loose:
                                keys.add('~' + loose)
                    all_channels.append(chid + "\t" + " | ".join(dn.text.strip() for dn in elem.findall('display-name') if dn.text))
                    for k in keys:
                        if k:
                            lst = names.setdefault(k, [])
                            if len(lst) < 12 and not any(x[0] == chid for x in lst):
                                lst.append([chid, ch_icon])
                root.clear()
            else:
                continue

            t = time.time()
            if t - last_ui >= 2:
                last_ui = t
                mb = src.bytes_in / 1048576.0
                pct = int(100 * src.bytes_in / total) if total else 0
                msg = "EPG: {0:.1f} MB{1} · {2} programe".format(mb, " / {0:.0f} MB".format(total / 1048576.0) if total else "", n_prog)
                progress.update(min(pct, 99), AddonName, msg)
                try:
                    os.utime(lock, None)  # sign that the download is still active
                except Exception:
                    pass
                if kodiMonitor.abortRequested():
                    raise Exception("Kodi is shutting down")

        progress.update(99, AddonName, "EPG: saving...")
        for cc, data in shards.items():
            for progs in data.values():
                progs.sort(key=lambda x: x[0])
            tmp = os.path.join(base, "shard_{0}.json.tmp".format(cc))
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
            os.replace(tmp, os.path.join(base, "shard_{0}.json".format(cc)))

        tmp = names_file + ".tmp"
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(names, f, ensure_ascii=False, separators=(',', ':'))
        os.replace(tmp, names_file)

        with open(meta_file, 'w', encoding='utf-8') as f:
            json.dump({"built": now, "url": epg_url, "v": EPG_INDEX_VERSION,
                       "etag": (resp.headers.get('ETag', '') if resp is not None else ''),
                       "lastmod": (resp.headers.get('Last-Modified', '') if resp is not None else '')}, f)

        # list of all channels in the EPG (ID + name), for checking / tvg-id
        try:
            with open(os.path.join(addon_data_dir, "epg_canale_disponibile.txt"), 'w', encoding='utf-8') as f:
                f.write("\n".join(sorted(all_channels, key=lambda x: x.lower())))
        except Exception:
            pass

        n_ch = sum(len(d) for d in shards.values())
        xbmc.log("[{0}] Fast EPG built in {1:.0f}s ({2} channels with programmes, {3} programmes read)".format(
            AddonID, time.time() - t0, n_ch, n_prog), 2)
        ok = True
        if n_ch == 0:
            xbmcgui.Dialog().notification(AddonName, "EPG downloaded, but no programmes for the next hours", xbmcgui.NOTIFICATION_WARNING, 6000)
        else:
            xbmcgui.Dialog().notification(AddonName, "EPG updated: {0} channels".format(n_ch), icon, 4000, False)
    except Exception as ex:
        xbmc.log("[{0}] Fast EPG: build error: {1}".format(AddonID, repr(ex)), 3)
        xbmcgui.Dialog().notification(AddonName, "EPG error: {0}".format(str(ex)[:80]), xbmcgui.NOTIFICATION_ERROR, 8000)
    finally:
        try:
            progress.close()
        except Exception:
            pass
        try:
            if resp is not None:
                resp.close()
        except Exception:
            pass
        try:
            os.remove(lock)
        except Exception:
            pass

    if ok:
        folder = xbmc.getInfoLabel('Container.FolderPath')
        if folder.startswith('plugin://{0}'.format(AddonID)) and ('mode=2' in folder or 'mode=10' in folder):
            xbmc.executebuiltin("Container.Refresh()")


def _epg_start_background(epg_url):
    if not _epg_enabled():
        return
    if _epg_is_building(epg_url):
        return
    xbmc.executebuiltin('RunPlugin({0}?mode=90&epg={1})'.format(sys.argv[0], urllib.parse.quote_plus(epg_url)))


def SaveUnmatchedReport(list_key, list_label, missing, matched, total):
    """Keeps the channels without EPG for EVERY opened list (not only the last one)."""
    json_file = os.path.join(addon_data_dir, "epg_nepotrivite.json")
    try:
        with open(json_file, 'r', encoding='utf-8') as f:
            report = json.load(f)
    except Exception:
        report = {}
    key = list_key or list_label or "list"
    old = report.get(key, {})
    if not list_label and list_key:
        # "https://.../Romania.m3u8" -> "Romania"
        list_label = urllib.parse.unquote(list_key.split('?')[0].rstrip('/').rsplit('/', 1)[-1])
        list_label = re.sub(r'\.(m3u8?|txt)$', '', list_label, flags=re.IGNORECASE)
    entry = {
        "label": list_label or old.get("label") or key,
        "url": list_key,
        "matched": matched,
        "total": total,
        "time": datetime.now().strftime('%Y-%m-%d %H:%M'),
        "missing": missing
    }
    # throttle: identical result written <1h ago -> skip both file writes on every listing
    try:
        if (old.get("matched") == matched and old.get("total") == total
                and old.get("missing") == missing
                and time.time() - os.path.getmtime(json_file) < 3600):
            return
    except Exception:
        pass
    report[key] = entry
    with open(json_file, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=1)

    lines = []
    tot_m = sum(v.get("matched", 0) for v in report.values())
    tot_t = sum(v.get("total", 0) for v in report.values())
    lines.append("Total: {0}/{1} channels with EPG in {2} lists".format(tot_m, tot_t, len(report)))
    for v in sorted(report.values(), key=lambda x: x.get("label", "").lower()):
        lines.append("")
        lines.append("=== {0} - {1}/{2} with EPG - {3} without EPG - checked {4} ===".format(
            v.get("label", ""), v.get("matched", 0), v.get("total", 0), len(v.get("missing", [])), v.get("time", "")))
        lines.extend(v.get("missing", []))
    with open(os.path.join(addon_data_dir, "epg_nepotrivite.txt"), 'w', encoding='utf-8') as f:
        f.write("\n".join(lines))


class FastEpg(object):
    def __init__(self, epg_url, channels, list_key='', list_label=''):
        self.ok = False
        self.match = {}
        self.progs = {}
        if not _epg_enabled() or not epg_url:
            return

        meta = _epg_meta(epg_url)
        if meta is None:
            # does not exist yet: the list shows immediately, the EPG comes in the background
            if not _epg_is_building(epg_url):
                xbmcgui.Dialog().notification(AddonName, "EPG is loading in the background...", icon, 3000, False)
            _epg_start_background(epg_url)
            return
        if time.time() - meta.get("built", 0) > EPG_REFRESH_HOURS * 3600 or meta.get("v", 1) < EPG_INDEX_VERSION:
            _epg_start_background(epg_url)  # use what exists and refresh in the background

        base, names_file, _, _ = _epg_paths(epg_url)
        _t0 = time.time()
        # Persistent match cache: matching depends only on the channel signatures
        # below + the built index (meta.built / EPG_INDEX_VERSION). On a hit we skip
        # loading names.json (several MB) and all normalization on every list opening.
        def _ch_sig(ch):
            return '{0}\t{1}\t{2}'.format(
                ch.get("display_name", ""),
                (ch.get("tvg_id") or ch.get("tvg-id") or ch.get("tvgid") or ch.get("id") or "").strip(),
                (ch.get("tvg_name") or ch.get("tvg-name") or "").strip())
        _sig = hashlib.md5('\n'.join(sorted(_ch_sig(c) for c in channels)).encode('utf-8')).hexdigest()
        _mkey = hashlib.md5('{0}|{1}|{2}|{3}'.format(epg_url, meta.get("built", 0), EPG_INDEX_VERSION, _sig).encode('utf-8')).hexdigest()[:16]
        _match_file = os.path.join(base, "match_{0}.json".format(_mkey))
        _cached = None
        try:
            with open(_match_file, 'r', encoding='utf-8') as f:
                _cached = json.load(f)
            if not isinstance(_cached, dict):
                _cached = None
        except Exception:
            _cached = None
        if _cached is not None:
            self.match = _cached
            xbmc.log("[{0}] Fast EPG match cache HIT in {1:.0f}ms".format(AddonID, (time.time() - _t0) * 1000), 2)
        else:
            try:
                with open(names_file, 'r', encoding='utf-8') as f:
                    names = json.load(f)
            except Exception:
                return

            # channel -> EPG ID matching (first tvg-id, then the name)
            candidates = {}
            cc_votes = {}
            for ch in channels:
                dname = ch.get("display_name", "")
                tvg_id = (ch.get("tvg_id") or ch.get("tvg-id") or ch.get("tvgid") or ch.get("id") or "").strip()
                tvg_name = (ch.get("tvg_name") or ch.get("tvg-name") or "").strip()
                if tvg_id:
                    candidates[dname] = [[tvg_id, ""]] + names.get(_epg_norm(tvg_id.rsplit('.', 1)[0]), [])
                    cc_votes[_epg_country(tvg_id)] = cc_votes.get(_epg_country(tvg_id), 0) + 3
                    continue
                # try exact normalized match first
                lst = names.get(_epg_norm(dname)) or (names.get(_epg_norm(tvg_name)) if tvg_name else None)
                if not lst:
                    # try loose match on display name
                    lk = _epg_loose(dname)
                    lst = names.get('~' + lk) if lk else None
                if not lst and tvg_name:
                    lk = _epg_loose(tvg_name)
                    lst = names.get('~' + lk) if lk else None
                if not lst:
                    # fallback: try matching by first word(s) after normalization
                    dname_words = _epg_norm(dname).split()
                    tvg_words = _epg_norm(tvg_name).split() if tvg_name else []
                    for dw in dname_words:
                        for tw in tvg_words:
                            if dw == tw:
                                lst = names.get(_epg_norm(dname))
                                break
                        if lst: break
                    if not lst and tvg_name:
                        # try reverse: EPG name word in channel name
                        for tw in tvg_words:
                            for dw in dname_words:
                                if tw == dw:
                                    lst = names.get(_epg_norm(tvg_name))
                                    break
                            if lst: break
                if not lst:
                    # fallback: try contains match (channel name contains EPG name word or vice versa)
                    dname_norm = _epg_norm(dname)
                    tvg_norm = _epg_norm(tvg_name) if tvg_name else ''
                    if dname_norm and tvg_norm:
                        if tvg_norm in dname_norm or dname_norm in tvg_norm:
                            # use the longer normalized name as key
                            lst = names.get(_epg_norm(dname if len(dname_norm) > len(tvg_norm) else tvg_name))
                    if not lst:
                        # last resort: try loose match on both
                        lk_d = _epg_loose(dname)
                        lk_t = _epg_loose(tvg_name) if tvg_name else ''
                        lst = names.get('~' + lk_d) if lk_d else (names.get('~' + lk_t) if lk_t and tvg_name else None)
                    if not lst:
                        # unique loose-prefix/suffix match: channel "BTV 1 HD" -> "~btv",
                        # "RING HD" -> "~ringbg", "KIEV STB" -> "~stb" (only when unambiguous)
                        for _lk in (lk_d, lk_t):
                            if len(_lk) < 2:
                                continue
                            _pref = []
                            _suff = []
                            for _k, _v in names.items():
                                if not _k.startswith('~') or len(_k) < 4:
                                    continue
                                _ek = _k[1:]
                                if _lk.startswith(_ek):
                                    _extra = _lk[len(_ek):]
                                    if _extra == '1' or (len(_extra) <= 2 and not _extra.isdigit()):
                                        _pref.append(_v)
                                elif _ek.startswith(_lk):
                                    _pref.append(_v)
                                elif _lk.endswith(_ek) or _ek.endswith(_lk):
                                    _suff.append(_v)
                            if len(_pref) == 1:
                                lst = _pref[0]
                                break
                            if not _pref and len(_suff) == 1:
                                lst = _suff[0]
                                break
                    if not lst:
                        # brand names written differently in the local EPG
                        # ("BULGARIA ON AIR" vs "България он еър", "NGC" vs
                        # "National Geographic Channel")
                        for _lk in (lk_d, lk_t):
                            for _alias in _EPG_ALIASES.get(_lk, ()):
                                _hit = names.get(_alias) or names.get('~' + _alias)
                                if _hit:
                                    lst = _hit
                                    break
                            if lst:
                                break
                if lst:
                    hint = _epg_cc_hint(dname)
                    if hint:
                        hinted = [x for x in lst if _epg_country(x[0]) == hint or (hint == 'uk' and _epg_country(x[0]) == 'gb')]
                        if hinted:
                            lst = hinted
                    candidates[dname] = lst
                    if len(lst) == 1:
                        cc = _epg_country(lst[0][0])
                        cc_votes[cc] = cc_votes.get(cc, 0) + 1

            # for ambiguous names (e.g. "Pro TV" in several countries) pick the list's majority country
            cc_rank = sorted(cc_votes, key=lambda c: -cc_votes[c])
            for dname, lst in candidates.items():
                best = lst[0]
                for cc in cc_rank:
                    hit = next((x for x in lst if _epg_country(x[0]) == cc), None)
                    if hit:
                        best = hit
                        break
                self.match[dname] = best

            try:
                _tmp = _match_file + ".tmp"
                with open(_tmp, 'w', encoding='utf-8') as f:
                    json.dump(self.match, f, ensure_ascii=False, separators=(',', ':'))
                os.replace(_tmp, _match_file)
                # Pastram mai multe fisiere de potrivire (unul per lista): la
                # revenirea pe o lista deja deschisa potrivirea e instant (HIT),
                # nu se mai recitesc names.json-urile tuturor tarilor EPG.
                _matches = [_f for _f in os.listdir(base)
                            if _f.startswith("match_") and _f.endswith(".json")]
                if len(_matches) > _EPG_MATCH_KEEP:
                    try:
                        _matches.sort(key=lambda _f: os.path.getmtime(os.path.join(base, _f)))
                    except Exception:
                        pass
                    for _old in _matches[:-_EPG_MATCH_KEEP]:
                        try:
                            os.remove(os.path.join(base, _old))
                        except Exception:
                            pass
            except Exception:
                pass
            xbmc.log("[{0}] Fast EPG match computed in {1:.0f}ms".format(AddonID, (time.time() - _t0) * 1000), 2)
        for cc in set(_epg_country(v[0]) for v in self.match.values()):
            shard_file = os.path.join(base, "shard_{0}.json".format(cc))
            try:
                with open(shard_file, 'r', encoding='utf-8') as f:
                    self.progs.update(json.load(f))
            except Exception:
                pass
        self.ok = True
        xbmc.log("[{0}] Fast EPG: {1}/{2} channel names matched with EPG".format(AddonID, len(self.match), len(set(c.get("display_name", "") for c in channels))), 2)
        # channels without EPG are written to epg_nepotrivite.txt (for checking)
        try:
            missing = []
            for ch in channels:
                dn = ch.get("display_name", "")
                if dn and dn not in self.match and dn not in missing:
                    missing.append(dn)
            unique = set(ch.get("display_name", "") for ch in channels if ch.get("display_name", ""))
            SaveUnmatchedReport(list_key, list_label, missing, len(unique) - len(missing), len(unique))
        except Exception:
            pass

    def get(self, display_name):
        # returns (icon, [(start, stop, title) current programme + next one])
        m = self.match.get(display_name)
        if not m:
            return "", []
        progs = self.progs.get(m[0]) or []
        now = time.time()
        for i, p in enumerate(progs):
            if p[0] <= now < p[1]:
                return m[1], progs[i:i + 2]
            if p[0] > now:
                return m[1], progs[i:i + 1]
        return m[1], []

    def get_schedule(self, display_name, limit=8):
        # returns (icon, [(start, stop, title)] from the current programme on)
        m = self.match.get(display_name)
        if not m:
            return "", []
        progs = self.progs.get(m[0]) or []
        now = time.time()
        out = []
        for p in progs:
            if p[1] <= now:
                continue
            out.append(p)
            if len(out) >= limit:
                break
        return m[1], out


# ---------------------------------------------------------------------------
# Movie / series (VOD) detection - VOD items are excluded from EPG matching
# ---------------------------------------------------------------------------
_VOD_EXT = ('.mkv', '.mp4', '.avi', '.m4v', '.mov', '.wmv', '.webm', '.mpg', '.mpeg', '.flv')
_VOD_GROUP_RE = re.compile(r'(?i)\b(vod|films?|filme|movies?|pel[ií]culas?|serie[sn]?|s[ée]ries|seriale|serien|tv ?shows?)\b')
_SE_RE = re.compile(r'(?i)\b(?:s(\d{1,2})\s*[\.\-_ ]?\s*e(\d{1,3})|(\d{1,2})x(\d{1,3}))\b')

# --- TMDbHelper pairing: TMDB synopsis for Movies / TV-Shows items ---
# Sources in order: 1) our persistent cache (tmdb_cache.json in
# addon_data_dir), 2) TMDbHelper's own ItemDetails.db (instant, no network),
# 3) TMDB API from a background RunPlugin (mode=92); the API key is taken
# from the installed TMDbHelper addon at runtime, never stored in this file.

_TMDB_CACHE_FILE = os.path.join(addon_data_dir, "tmdb_cache.json")
_TMDB_FLAG_FILE = os.path.join(addon_data_dir, "tmdb_building.flag")
_TMDB_API = 'https://api.themoviedb.org/3'
_tmdb_cache_mem = None
_tmdb_helper_mem = None
_TMDB_KEY_MEM = None


def _tmdb_norm(s):
    s = unicodedata.normalize('NFKD', s or '')
    s = ''.join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r'[^a-z0-9]+', ' ', s.lower())
    return re.sub(r'\s+', ' ', s).strip()


def _tmdb_core_name(label):
    return CleanName(label or '').strip('[]').strip().lower()


def _tmdb_list_kind(url, list_name=''):
    """'movie' for the Movies/Movies 2/Movies3/Movies DE|ES|FR|IT lists,
    'tv' for TV Shows/ShowTV2/ShowTV3, else None. Matched by the index
    entry name for this URL, falling back to URL heuristics."""
    label = ''
    try:
        for e in (GetIndexEntries() or []) + (ReadList(playlistsFile) or []):
            if e.get('url') == url:
                label = e.get('name', '')
                break
    except Exception:
        pass
    core = _tmdb_core_name(label or list_name)
    ul = (url or '').lower()
    if core.startswith(('movies', 'filme', 'film')) or '/movies' in ul or 'movies_' in ul \
            or '/filme' in ul or 'movies' in core:
        return 'movie'
    if core.startswith(('showtv', 'tv shows', 'seriale', 'seriestv', 'series')) \
            or 'showtv' in ul or 'seriestv' in ul or '/series' in ul \
            or 'seriale' in core:
        return 'tv'
    return None


def _tmdb_vod_signal(c, dn):
    """Semnal VOD pe continutul canalului (fara group_title, ca un grup live
    numit 'MOVIES' sa nu fie luat drept lista de filme)."""
    tid = (c.get('tvg_tmdbid') or '').strip()
    if tid.isdigit():
        return True
    if (c.get('tvg_type') or '').lower() in ('movie', 'series'):
        return True
    u = (c.get('url') or '').lower()
    path = u.split('?')[0]
    if '/movie/' in u or '/series/' in u or '/vod/' in path or '/movie.' in path \
            or re.search(r'/play/(movie|series)\.php', u) \
            or re.search(r'[?&]type=(movie|series)\b', u) \
            or path.endswith(_VOD_EXT):
        return True
    return bool(_SE_RE.search(dn) or re.search(r'[\s\-\(\.](?:19|20)\d{2}\)?(?:[\s\.\-].*)?$', dn))


def _tmdb_kind_from_channels(chList):
    """'movie' / 'tv' pentru o lista VOD cu nume/URL necunoscut, dupa continut.
    None pentru listele live (canale TV)."""
    if not chList:
        return None
    step = max(1, len(chList) // 1200)
    sample = chList[::step][:1200]
    if not sample:
        return None
    vod = 0
    eps = 0
    for c in sample:
        dn = CleanName(c.get('display_name') or '')
        if _tmdb_vod_signal(c, dn):
            vod += 1
            if _SE_RE.search(dn) or c.get('tvg_season') or c.get('tvg_episode'):
                eps += 1
    if vod < max(3, int(len(sample) * 0.6)):
        return None
    if eps >= max(2, int(vod * 0.25)):
        return 'tv'
    return 'movie'


def _view_mode_saved(path):
    """View-ul salvat de Kodi (ViewModes*.db) pentru folderul curent, sau None."""
    try:
        import sqlite3
        if not path:
            return None
        base = xbmcvfs.translatePath('special://userdata/Database')
        for db in sorted(glob.glob(os.path.join(base, 'ViewModes*.db')), reverse=True):
            con = None
            try:
                try:
                    con = sqlite3.connect('file:%s?mode=ro' % db.replace('\\', '/'), uri=True, timeout=1)
                except Exception:
                    con = sqlite3.connect(db, timeout=1)
                row = con.execute('SELECT viewMode FROM view WHERE path = ? ORDER BY idView DESC LIMIT 1', (path,)).fetchone()
                if row is None:
                    row = con.execute('SELECT viewMode FROM view WHERE path = ? COLLATE NOCASE ORDER BY idView DESC LIMIT 1', (path,)).fetchone()
                if row is not None:
                    return row[0]
            except Exception:
                pass
            finally:
                if con is not None:
                    try:
                        con.close()
                    except Exception:
                        pass
        return None
    except Exception:
        return None


_TMDB_HELPER_LANGS_MEM = None
_TMDB_HELPER_LANGS_FALLBACK = (
    'ar-AE', 'ar-SA', 'be-BY', 'bg-BG', 'bn-BD', 'ca-ES', 'ch-GU', 'cs-CZ', 'da-DK', 'de-AT', 'de-CH',
    'de-DE', 'el-GR', 'en-AU', 'en-CA', 'en-GB', 'en-IE', 'en-NZ', 'en-US', 'eo-EO', 'es-ES', 'es-MX',
    'et-EE', 'eu-ES', 'fa-IR', 'fi-FI', 'fr-CA', 'fr-FR', 'gl-ES', 'he-IL', 'hi-IN', 'hu-HU', 'id-ID',
    'it-IT', 'ja-JP', 'ka-GE', 'kk-KZ', 'kn-IN', 'ko-KR', 'lt-LT', 'lv-LV', 'ml-IN', 'ms-MY', 'ms-SG',
    'nb-NO', 'nl-NL', 'no-NO', 'pl-PL', 'pt-BR', 'pt-PT', 'ro-RO', 'ru-RU', 'si-LK', 'sk-SK', 'sl-SI',
    'sr-RS', 'sv-SE', 'ta-IN', 'te-IN', 'th-TH', 'tl-PH', 'tr-TR', 'uk-UA', 'vi-VN', 'zh-CN', 'zh-HK',
    'zh-TW', 'zu-ZA', 'hr-HR')


def _tmdb_languages():
    """Lista de limbi TMDbHelper (indicele din setarea 'language' -> cod TMDB)."""
    global _TMDB_HELPER_LANGS_MEM
    if _TMDB_HELPER_LANGS_MEM is not None:
        return _TMDB_HELPER_LANGS_MEM
    langs = None
    try:
        helper_path = xbmcaddon.Addon('plugin.video.themoviedb.helper').getAddonInfo('path')
        p = os.path.join(helper_path, 'resources', 'tmdbhelper', 'lib', 'addon', 'consts.py')
        with open(p, 'r', encoding='utf-8', errors='replace') as f:
            m = re.search(r'LANGUAGES\s*=\s*\(([^)]*)\)', f.read(), re.S)
        if m:
            langs = tuple(re.findall(r"['\"]([a-z]{2,3}-[A-Za-z]{2})['\"]", m.group(1)))
    except Exception:
        langs = None
    _TMDB_HELPER_LANGS_MEM = langs or _TMDB_HELPER_LANGS_FALLBACK
    return _TMDB_HELPER_LANGS_MEM


def _tmdb_helper_lang():
    """Limba setata in TMDbHelper (Settings > Language): 18 -> en-US, 50 -> ro-RO."""
    try:
        x = int(xbmcaddon.Addon('plugin.video.themoviedb.helper').getSetting('language') or 0)
    except Exception:
        return 'en-US'
    langs = _tmdb_languages()
    if x <= 0:
        return 'en-US'
    if x < len(langs):
        return langs[x]
    return 'en-US'


def _tmdb_fallback_langs(lang):
    """Limbi de rezerva cand lipseste descrierea in limba ceruta:
    limba implicita din TMDbHelper, apoi en-US."""
    out = []
    for lg in (_tmdb_helper_lang(), 'en-US'):
        if lg and lg != lang and lg not in out:
            out.append(lg)
    return out


def _tmdb_list_lang(list_name='', url='', kind=''):
    """Limba sinopsisului: doar listele Movies cu prefix de limba (DE/ES/FR/IT)
    ramin in limba prefixului (ex. Movies DE -> de-DE). Toate celelalte listi
    (Movies fara prefix, TV Shows etc.) folosesc limba setata in TMDbHelper.

    La deschiderea unui grup, numele primit e grupul (ex. 'ES-ACTION'), nu
    lista - de aceea se verifica si adresa (Movies_ES.m3u) si prefixul.
    """
    if kind and kind != 'movie':
        return _tmdb_helper_lang()
    core = _tmdb_core_name(list_name)
    m = re.search(r'\b(de|es|fr|it)\b\s*$', core)
    if not m:
        m = re.match(r'(de|es|fr|it)[\s\-_\.]', core)
    if not m:
        base = os.path.basename((url or '').split('?')[0]).lower()
        m = re.search(r'(?:^|[_\-\s\.])(de|es|fr|it)(?:[_\-\s\.]|$)', base)
    if m:
        return {'de': 'de-DE', 'es': 'es-ES', 'fr': 'fr-FR', 'it': 'it-IT'}[m.group(1)]
    return _tmdb_helper_lang()


_TMDB_QUALITY_TOKENS = (
    '2160p', '1080p', '1080i', '720p', '480p', '4k', 'uhd', 'hdcam', 'camrip', 'hdrip',
    'webrip', 'web-dl', 'webdl', 'bluray', 'blu-ray', 'bdrip', 'brrip', 'dvdrip', 'dvdscr',
    'hdtv', 'remux', 'x264', 'x265', 'h264', 'h265', 'hevc', 'xvid', 'divx', 'hdr10', 'hdr')
_TMDB_TAIL_QUALITY_RE = re.compile(
    r'[\s\-_\.]+(?:%s)(?=$|[\s\-_\.\(\[])' % '|'.join(
        sorted((re.escape(t) for t in _TMDB_QUALITY_TOKENS), key=len, reverse=True)), re.I)
_TMDB_TAIL_QUALITY_START_RE = re.compile(
    r'^(?:%s)(?=$|[\s\-_\.\(\[])' % '|'.join(
        sorted((re.escape(t) for t in _TMDB_QUALITY_TOKENS), key=len, reverse=True)), re.I)
_TMDB_JUNK_PHRASES = (
    'multi-audio', 'multi audio', 'dual-audio', 'dual audio', 'ger sub', 'german sub',
    'eng sub', 'english sub', 'ro sub', 'ro dub', 'dublado pt-br', 'pt-br', 'truefrench',
    'web-dl', 'blu-ray', 'uncut version', 'extended cut', 'extended edition',
    'director\'s cut', 'directors cut', 'theatrical cut', 'collector\'s edition',
    'special edition', 'dolby vision', 'dolby atmos', '10bit', '8bit',
    '4k', 'uhd', '2160p', '1080p', '1080i', '720p', '480p', 'hdcam', 'camrip', 'hdrip',
    'webrip', 'webdl', 'bluray', 'bdrip', 'brrip', 'dvdrip', 'dvdscr', 'hdtv', 'remux',
    'x264', 'x265', 'h264', 'h265', 'hevc', 'xvid', 'divx', 'hdr10', 'hdr', 'atmos', 'dts',
    'aac', 'ac3', 'multi', 'multiaudio', 'dual', 'vostfr', 'vff', 'vfq', 'vf2', 'vf', 'vfi',
    'dolby', 'dv', 'hq', 'lq', 'fixed',
    'sd', 'hd', 'dub', 'dubs', 'vost', 'vo', 'v.o.', 'v.o', 'vose', 'vstfr', 'vsfr', 'subfr',
    'en', 'de', 'fr', 'es', 'pt', 'nl', 'pl', 'ru', 'ar', 'ja', 'ko', 'zh', 'ro', 'fre', 'spa', 'ita',
    'high-quality', 'high quality', 'v.extendida', 'version extendida', 'versión extendida',
    'extendida', 'corregida', 'corregido', 'doblada', 'doblado', 'cam version',
    'colour', 'color', 'b&w', 'silent', 'upscale',
    'french', 'german', 'deutsch', 'ger', 'eng', 'english', 'italian', 'spanish', 'espanol',
    'español', 'latino', 'castellano', 'portuguese', 'dublado', 'dublat', 'legendado',
    'subtitrat', 'subbed', 'dubbed', 'sub', 'subs', 'romana', 'hindi', 'tamil', 'telugu',
    'turkish', 'russian', 'polish', 'japanese', 'korean', 'chinese', 'uncut', 'extended',
    'unrated', 'theatrical', 'remastered', 'imax', 'edition', 'hallmark', 'proper',
    'repack', 'internal', 'limited', 'complete',
    'dutch', 'arabic', 'hebrew', 'persian', 'afrikaans', 'indonesian', 'malay', 'swedish',
    'norwegian', 'danish', 'finnish', 'greek', 'czech', 'hungarian', 'romanian', 'bulgarian',
    'serbian', 'croatian', 'ukrainian', 'vietnamese', 'thai', 'filipino', 'tagalog',
    'bengali', 'urdu', 'punjabi')
_TMDB_JUNK_PHRASES_SORTED = sorted(_TMDB_JUNK_PHRASES, key=len, reverse=True)
_TMDB_BRACKET_RE = re.compile(r'[\(\[]([^\(\)\[\]]*)[\)\]]')
_TMDB_TRAILING_JUNK = set((
    '4k', 'uhd', '2160p', '1080p', '1080i', '720p', '480p', 'hdcam', 'camrip', 'hdrip',
    'webrip', 'web-dl', 'webdl', 'bluray', 'blu-ray', 'bdrip', 'brrip', 'dvdrip', 'dvdscr',
    'hdtv', 'remux', 'x264', 'x265', 'h264', 'h265', 'hevc', 'xvid', 'divx', 'hdr',
    'hdr10', 'multi', 'multi-audio', 'multi audio', 'multiaudio', 'vostfr', 'vff', 'vfq',
    'vf2', 'vf', 'vfi', 'truefrench', 'dubbed', 'dublado', 'dublat', 'legendado', 'subtitrat',
    'subbed', 'proper', 'repack', 'ger sub', 'german sub', 'eng sub', 'ro sub', 'uncut',
    'extended', 'unrated', 'remastered', 'imax', 'hallmark', 'atmos', 'dolby', 'dv',
    'hq', 'lq', 'fixed'))
_TMDB_STRONG_JUNK_RE = re.compile(
    r'(?i)(?<![a-z0-9])(?:4k|uhd|2160p|1080p|1080i|720p|480p|hdcam|camrip|hdrip|webrip|'
    r'web-dl|webdl|bluray|blu-ray|bdrip|brrip|dvdrip|dvdscr|hdtv|remux|x264|x265|h264|'
    r'h265|hevc|xvid|divx|hdr10|hdr|atmos|dolby|multi(?:-audio)?|vostfr|vff|vfq|vf2|vf|vfi|'
    r'truefrench|dubbed|dublado|dublat|legendado|subtitrat|subbed|proper|repack|'
    r'uncut|extended|unrated|remastered|imax|edition|director\'s cut|directors cut|'
    r'theatrical cut|hallmark|hq|lq|fixed)(?![a-z0-9])')
_TMDB_LEAD_JUNK_RE = re.compile(
    r'^(?:%s)(?:[\-_ ](?:de|es|fr|it|en|ger|eng|multi|sub|dub|audio|vostfr|hdr|dv|atmos|vision))*'
    r'\s*(?:[-–—:]\s*|\s+)' % '|'.join(
        sorted((re.escape(t) for t in _TMDB_QUALITY_TOKENS + (
            'multi', 'multi-audio', 'multi audio', 'vostfr', 'vff', 'truefrench',
            'dv', 'dolby', 'hdr10', 'lat', 'dublado', 'dublat', 'legendado',
            'subtitrat', 'dubbed', 'subbed')), key=len, reverse=True)), re.I)


def _tmdb_is_junk_text(text):
    """True when a bracket/tail contains only release/quality/language junk.
    A single small leftover word next to two junk markers is tolerated
    (e.g. 'ENG DUAL DUDIO' typos)."""
    t = (text or '').strip().lower()
    if not t:
        return True
    if re.search(r'(?<!\d)(?:19|20)\d{2}(?!\d)', t):
        return False
    hits = 0
    for ph in _TMDB_JUNK_PHRASES_SORTED:
        t, n = re.subn(r'(?<![a-z0-9])%s(?![a-z0-9])' % re.escape(ph), ' ', t)
        hits += n
    rest = re.sub(r'[^a-z0-9]+', '', t)
    if rest == '':
        return True
    return hits >= 2 and len(rest) <= 6


def _tmdb_is_junk_token(tok):
    t = re.sub(r'^[^a-z0-9]+|[^a-z0-9]+$', '', (tok or '').strip().lower())
    return bool(t) and (t in _TMDB_TRAILING_JUNK)


def _tmdb_is_junk_tail(tail):
    t = (tail or '').strip()
    if not t:
        return True
    if _tmdb_is_junk_text(t):
        return True
    if _TMDB_TAIL_QUALITY_START_RE.match(t):
        return True
    m = re.match(r'^(?:%s)(?![a-z0-9])' % '|'.join(
        sorted((re.escape(p) for p in _TMDB_JUNK_PHRASES), key=len, reverse=True)), t, re.I)
    return bool(m and _TMDB_STRONG_JUNK_RE.search(t))


def _tmdb_tail_starts_junk(tail):
    """True when a tail begins with release/quality/language junk, e.g.
    'MULTi.1080p.WEB.x264-Group' or 'Hallmark'."""
    t = (tail or '').strip()
    m = re.match(r'^([^\s\-_\.\(\[]+)', t)
    if m and _tmdb_is_junk_token(m.group(1)):
        return True
    return bool(_TMDB_STRONG_JUNK_RE.match(t))


def _tmdb_strip_lead_junk(dn):
    for _ in range(5):
        m = _TMDB_LEAD_JUNK_RE.match(dn or '')
        if not m:
            break
        rest = dn[m.end():].strip()
        if not rest:
            break
        dn = rest
    return dn


_TMDB_LANG_CODES = set((
    'en', 'de', 'fr', 'es', 'it', 'pt', 'nl', 'pl', 'ru', 'tr', 'ar', 'ja', 'ko', 'zh', 'ro',
    'du', 'ger', 'eng', 'fre', 'spa', 'ita'))


def _tmdb_strip_unclosed_bracket(dn):
    """Drop a trailing unclosed bracket that only carries a tag, e.g.
    '57 Seconds (2023) (DUAL IT' -> '57 Seconds (2023)'."""
    dn = (dn or '').strip()
    pos = max(dn.rfind('('), dn.rfind('['))
    if pos < 0:
        return dn
    close = ')' if dn[pos] == '(' else ']'
    if close in dn[pos:]:
        return dn
    inner = dn[pos + 1:].strip()
    if not inner:
        return dn[:pos].strip()
    first = re.split(r'[\s\-_\.]+', inner, 1)[0].lower()
    if _tmdb_is_junk_text(inner) or _tmdb_is_junk_token(first) or first in _TMDB_LANG_CODES \
            or _tmdb_is_junk_text(first):
        return dn[:pos].strip()
    return dn


def _tmdb_strip_junk_brackets(dn):
    dn = _tmdb_strip_unclosed_bracket(dn)
    for _ in range(8):
        new = _TMDB_BRACKET_RE.sub(
            lambda m: ' ' if _tmdb_is_junk_text(m.group(1)) else m.group(0), dn)
        new = re.sub(r'\s+', ' ', new).strip()
        if new == dn:
            break
        dn = new
    return dn


def _tmdb_strip_tail_junk(dn):
    dn = (dn or '').strip()
    for _ in range(12):
        prev = dn
        dn = re.sub(r'[\s\-_\.]*[\(\[]\s*[\)\]]\s*$', '', dn).strip()
        m = re.search(r'[\s\-_\.]+([^\s\-_\.]+)\s*$', dn)
        if m and _tmdb_is_junk_token(m.group(1)):
            dn = dn[:m.start()].strip()
        if dn == prev:
            cut_done = False
            for sm in reversed(list(re.finditer(r'[\s\-_\.]+', dn))):
                tail = dn[sm.start():].strip()
                if tail and _TMDB_STRONG_JUNK_RE.search(tail) and _tmdb_is_junk_text(tail):
                    dn = dn[:sm.start()].strip()
                    cut_done = True
                    break
            if not cut_done:
                break
        if dn == prev:
            break
    m = _TMDB_TAIL_QUALITY_RE.search(dn)
    if m and m.start() > 0:
        dn = dn[:m.start()].strip()
    dn = re.sub(r'[\(\[\-\s_]+$', '', dn).strip()
    dn = re.sub(r'^[\)\]\-\s_]+', '', dn).strip()
    return dn


def _tmdb_clean_title_text(text):
    dn = CleanName(text or '').strip()
    dn = _tmdb_strip_junk_brackets(dn)
    dn = _tmdb_strip_lead_junk(dn)
    dn = _tmdb_strip_tail_junk(dn)
    return re.sub(r'\s+', ' ', dn).strip()


def _tmdb_parse_movie(name):
    """Clean a movie name and split the year:
    'Batman: Hush (2019) (4K)' -> ('Batman: Hush', 2019);
    'Title (2021) MULTI' -> ('Title', 2021); 'Title.2021.WEBRip.x264' -> ('Title', 2021);
    release/language junk tags are removed; no valid year -> (title, None)."""
    orig = CleanName(name or '').strip()
    dn = _tmdb_strip_lead_junk(_tmdb_strip_junk_brackets(orig))
    year = None
    max_year = time.localtime().tm_year + 2
    for m in reversed(list(re.finditer(r'(?<!\d)((?:19|20)\d{2})(?!\d)', dn))):
        y = int(m.group(1))
        if y < 1900 or y > max_year:
            continue
        before, after = dn[:m.start()], dn[m.end():]
        left_ok = (m.start() == 0) or bool(re.search(r'[\s\-_\.\(\[]$', before))
        right_ok = (m.end() == len(dn)) or bool(re.match(r'^[\s\)\]\-_\.]', after))
        if not (left_ok and right_ok):
            continue
        raw_before = before
        if raw_before.rstrip().endswith(('(', '[')):
            # 'Death Inc. (2024)': keep abbreviation dots, drop only the bracket
            b = re.sub(r'[\(\[\s]+$', '', raw_before).strip()
        else:
            b = re.sub(r'[\(\[\-\s_\.]+$', '', raw_before.rstrip()).strip()
        if not b:
            continue
        tail = _tmdb_strip_junk_brackets(after)
        tail = re.sub(r'^[\s\)\]\-_\.]+', '', tail).strip()
        is_paren = (m.start() > 0 and dn[m.start() - 1] in '(['
                    and m.end() < len(dn) and dn[m.end()] in ')]')
        # 'Title (Year) ACTOR / TAG': the year is authoritative and the rest is
        # dropped; without brackets only accept when the tail is release junk
        if is_paren or _tmdb_is_junk_tail(tail) or _tmdb_tail_starts_junk(tail):
            dn, year = b, y
            break
    dn = _tmdb_strip_lead_junk(_tmdb_strip_junk_brackets(dn))
    dn = _tmdb_strip_tail_junk(dn)
    if '.' in dn and ' ' not in dn and not re.search(r'\d\.\d', dn):
        dn = dn.replace('.', ' ')
        dn = re.sub(r'\s+', ' ', dn).strip()
    dn = re.sub(r'\s*[\[\(](?:19|20)\d{2}[\]\)]\s*$', '', dn).strip()
    dn = dn.strip(' -–—:_')
    if not dn:
        fallback = _tmdb_strip_lead_junk(_tmdb_strip_junk_brackets(orig))
        fallback = re.sub(r'[\s\-_\.]*[\(\[]?(?:19|20)\d{2}[\)\]]?\s*$', '', fallback).strip(' -–—:_')
        dn = fallback or orig
    return dn, year


def _tmdb_parse_episode_parts(name):
    """Split an episode name into cleaned show / season / episode / episode title."""
    dn = CleanName(name or '').strip()
    m = _SE_RE.search(dn)
    if not m:
        show_title, show_year = _tmdb_parse_movie(dn)
        show_disp = '%s (%s)' % (show_title, show_year) if show_year else show_title
        return {'show': show_title, 'show_display': show_disp, 'season': None,
                'episode': None, 'ep_title': '', 'token': '', 'sep': ' '}
    pre = dn[:m.start()]
    sep_m = re.search(r'(\s*[\-–—:]\s*|\s+)$', pre)
    sep = ' - ' if sep_m and re.search(r'[\-–—:]', sep_m.group(1)) else ' '
    raw_show = pre.strip(' -–—:')
    show_title, show_year = _tmdb_parse_movie(raw_show)
    show_disp = '%s (%s)' % (show_title, show_year) if show_year else show_title
    rest = re.sub(r'^\s*[\-–—:\.]+\s*', '', dn[m.end():]).strip()
    for _ in range(3):
        m2 = re.match(r'^(.+?)\s*[\-–—]\s*S\d{1,2}[\.\-_ ]?E\d{1,3}\s*[\-–—]\s*(.*)$', rest, re.I)
        if m2 and _tmdb_norm(m2.group(1)) == _tmdb_norm(show_title):
            rest = m2.group(2).strip()
            continue
        break
    rest = _tmdb_strip_junk_brackets(rest)
    rest = _tmdb_strip_lead_junk(rest)
    rest = _tmdb_strip_tail_junk(rest)
    rest = re.sub(r'\s+', ' ', rest).strip(' -–—:_')
    season = int(m.group(1) or m.group(3))
    episode = int(m.group(2) or m.group(4))
    token = m.group(0).strip()
    if re.match(r'^\d', token):
        token = 'S%02dE%02d' % (season, episode)
    return {'show': show_title, 'show_display': show_disp, 'season': season,
            'episode': episode, 'ep_title': rest, 'token': token, 'sep': sep}


def _tmdb_parse_episode(name):
    """\"Tyler Perry's Sistas - S01E01 - The Pilot\" -> (show, 1, 1)."""
    p = _tmdb_parse_episode_parts(name)
    return p['show'], p['season'], p['episode']


def _tmdb_display_name(name, kind):
    """Clean VOD label: strip release/quality/language junk that is not part
    of the movie/show name, keep 'Title (Year)' and 'Show (Year) - SxxEyy - EpTitle'."""
    orig = CleanName(name or '').strip()
    if kind == 'movie':
        return _tmdb_movie_display(orig)
    p = _tmdb_parse_episode_parts(orig)
    if p['season'] is None or p['episode'] is None:
        return _tmdb_movie_display(orig)
    out = '%s%s%s' % (p['show_display'], p.get('sep') or ' ', p['token'])
    if p['ep_title']:
        out += ' - ' + p['ep_title']
    return out.strip()


def _tmdb_movie_display(name):
    title, year = _tmdb_parse_movie(name)
    if not title:
        return CleanName(name or '').strip()
    return '%s (%s)' % (title, year) if year else title


def _tmdb_show_display_name(name):
    p = _tmdb_parse_episode_parts(name)
    return p['show_display'] or _tmdb_movie_display(name)


def _show_key(channel):
    """Cheia de grupare a unui serial: numele normalizat (fara an, fara S/E)."""
    show, _season, _episode = _tmdb_parse_episode(channel.get('display_name') or '')
    if not show:
        show = channel.get('display_name') or ''
    return _tmdb_norm(_tmdb_parse_movie(show)[0])


def _episode_season(channel):
    """Numarul sezonului: din eticheta (SxxEyy) sau din atributul tvg-season."""
    _show, _season, _episode = _tmdb_parse_episode(channel.get('display_name') or '')
    if _season is None:
        _season = channel.get('tvg_season') or None
    try:
        return int(_season)
    except (TypeError, ValueError):
        return None


def _tmdb_year(date_str):
    try:
        y = int((date_str or '')[:4])
        return y if y > 0 else None
    except Exception:
        return None


_tmdb_cache_mtime = None


@contextlib.contextmanager
def _tmdb_lock(name, timeout=5.0):
    """Small cross-process lock (O_CREAT|O_EXCL lock file, stale after 15s)."""
    path = os.path.join(addon_data_dir, name)
    start = time.time()
    fd = None
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, str(os.getpid()).encode())
            except Exception:
                pass
            break
        except Exception:
            try:
                if time.time() - os.path.getmtime(path) > 15:
                    os.unlink(path)
                    continue
            except Exception:
                pass
            if time.time() - start > timeout:
                break
            time.sleep(0.03)
    try:
        yield
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except Exception:
                pass
            try:
                os.unlink(path)
            except Exception:
                pass


def _tmdb_rec_ts(v):
    if not isinstance(v, dict):
        return 0
    try:
        return int(v.get('_ts') or v.get('err') or 0)
    except Exception:
        return 0


def _tmdb_rec_better(v, cur):
    if cur is None:
        return True
    tv, tc = _tmdb_rec_ts(v), _tmdb_rec_ts(cur)
    if tv != tc:
        return tv > tc
    vp = isinstance(v, dict) and bool(v.get('plot'))
    cp = isinstance(cur, dict) and bool(cur.get('plot'))
    return vp and not cp


def _tmdb_cache_load():
    global _tmdb_cache_mem, _tmdb_cache_mtime
    try:
        mt = os.path.getmtime(_TMDB_CACHE_FILE)
    except Exception:
        mt = None
    if _tmdb_cache_mem is None or (mt is not None and mt != _tmdb_cache_mtime):
        try:
            with open(_TMDB_CACHE_FILE, 'r', encoding='utf-8') as f:
                disk = json.load(f)
            if not isinstance(disk, dict):
                disk = {}
        except Exception:
            disk = {}
        if _tmdb_cache_mem is None:
            _tmdb_cache_mem = disk
        else:
            for k, v in disk.items():
                cur = _tmdb_cache_mem.get(k)
                if _tmdb_rec_better(v, cur):
                    _tmdb_cache_mem[k] = v
        if mt is not None:
            _tmdb_cache_mtime = mt
    return _tmdb_cache_mem


def _tmdb_cache_save(cache, merge=True):
    """Merge-save the cache under a lock (multiple processes can update it
    concurrently), then prune to _TMDB_CACHE_MAX entries."""
    global _tmdb_cache_mem, _tmdb_cache_mtime
    if cache is None:
        return
    try:
        with _tmdb_lock('tmdb_cache.lock', timeout=5.0):
            merged = {}
            if merge:
                try:
                    with open(_TMDB_CACHE_FILE, 'r', encoding='utf-8') as f:
                        disk = json.load(f)
                    if isinstance(disk, dict):
                        merged.update(disk)
                except Exception:
                    pass
            for k, v in list(cache.items()):
                cur = merged.get(k)
                if (not merge) or _tmdb_rec_better(v, cur):
                    merged[k] = v
            _tmdb_cache_prune(merged)
            tmp = _TMDB_CACHE_FILE + '.tmp.%s' % os.getpid()
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(merged, f, ensure_ascii=False, separators=(',', ':'))
            os.replace(tmp, _TMDB_CACHE_FILE)
            try:
                cache.clear()
                cache.update(merged)
            except Exception:
                pass
            if _tmdb_cache_mem is not None and _tmdb_cache_mem is not cache:
                _tmdb_cache_mem.clear()
                _tmdb_cache_mem.update(merged)
            else:
                _tmdb_cache_mem = cache
            try:
                _tmdb_cache_mtime = os.path.getmtime(_TMDB_CACHE_FILE)
            except Exception:
                _tmdb_cache_mtime = None
    except Exception:
        pass


def _tmdb_helper_index():
    """TMDbHelper's ItemDetails.db preloaded by normalized title:
    {'movie': {normtitle: rec}, 'tv': {...}, 'episode': {(normshow, s, e): rec}}."""
    global _tmdb_helper_mem
    if _tmdb_helper_mem is not None:
        return _tmdb_helper_mem
    _tmdb_helper_mem = {'movie': {}, 'tv': {}, 'episode': {}, 'movie_by_id': {}, 'tv_by_id': {}}
    try:
        import glob as _glob
        import sqlite3
        base = xbmcvfs.translatePath('special://profile/addon_data/plugin.video.themoviedb.helper/')
        dbs = sorted(_glob.glob(os.path.join(base, 'database_*', 'ItemDetails.db')), key=os.path.getmtime)
        if not dbs:
            return _tmdb_helper_mem
        con = sqlite3.connect('file:%s?mode=ro' % dbs[-1].replace('\\', '/'), uri=True)
        try:
            genre_map = {}
            for gname, pid in con.execute("SELECT name, parent_id FROM genre"):
                if gname and pid:
                    genre_map.setdefault(pid, []).append(gname)
            for table, kind in (('movie', 'movie'), ('tvshow', 'tv')):
                for _id, _tid, title, ot, plot, rating, year, premiered, duration, tagline, _lang in con.execute(
                        "SELECT m.id, m.tmdb_id, m.title, m.originaltitle, m.plot, m.rating, m.year, m.premiered, m.duration, m.tagline, b.language"
                        " FROM %s m LEFT JOIN baseitem b ON b.id = m.id" % table):
                    if not plot:
                        continue
                    rec = {'plot': plot, 'rating': rating, 'year': year, 'tmdb_id': _id, 'lang': _lang or ''}
                    try:
                        rec['tmdb_id'] = int(_tid)
                    except (TypeError, ValueError):
                        try:
                            rec['tmdb_id'] = int(str(_id).split('.')[-1])
                        except ValueError:
                            pass
                    if kind == 'movie' and isinstance(rec['tmdb_id'], int):
                        _tmdb_helper_mem['movie_by_id'][rec['tmdb_id']] = rec
                    if kind == 'tv' and isinstance(rec['tmdb_id'], int):
                        _tmdb_helper_mem['tv_by_id'][rec['tmdb_id']] = rec
                    if premiered:
                        rec['premiered'] = premiered
                    if duration:
                        rec['duration'] = int(duration)
                    if tagline:
                        rec['tagline'] = tagline
                    if _id in genre_map:
                        rec['genre'] = ', '.join(genre_map[_id])
                    for t in (title, ot):
                        if t and _tmdb_norm(t) not in _tmdb_helper_mem[kind]:
                            _tmdb_helper_mem[kind][_tmdb_norm(t)] = rec
            shows = {r[0]: r[1] for r in con.execute("SELECT id, title FROM tvshow")}
            seasons = {r[0]: r[1] for r in con.execute("SELECT id, season FROM season")}
            for ep, plot, rating, year, premiered, duration, sid, tid, _lang in con.execute(
                    "SELECT e.episode, e.plot, e.rating, e.year, e.premiered, e.duration, e.season_id, e.tvshow_id, b.language"
                    " FROM episode e LEFT JOIN baseitem b ON b.id = e.id"):
                show_t = shows.get(tid)
                snum = seasons.get(sid)
                if show_t and snum is not None and ep is not None and plot:
                    rec = {'plot': plot, 'rating': rating, 'year': year, 'tmdb_id': tid, 'lang': _lang or ''}
                    try:
                        rec['tmdb_id'] = int(str(tid).split('.')[-1])
                    except (TypeError, ValueError):
                        pass
                    if premiered:
                        rec['premiered'] = premiered
                    if duration:
                        rec['duration'] = int(duration)
                    if tid in genre_map:
                        rec['genre'] = ', '.join(genre_map[tid])
                    _tmdb_helper_mem['episode'][(_tmdb_norm(show_t), int(snum), int(ep))] = rec
        finally:
            con.close()
    except Exception:
        pass
    return _tmdb_helper_mem


def _tmdb_api_key():
    """TMDB key from the installed TMDbHelper addon (its bundled default),
    extracted at runtime; '' when unavailable."""
    global _TMDB_KEY_MEM
    if _TMDB_KEY_MEM is not None:
        return _TMDB_KEY_MEM or None
    _TMDB_KEY_MEM = ''
    try:
        helper_path = xbmcaddon.Addon('plugin.video.themoviedb.helper').getAddonInfo('path')
        p = os.path.join(helper_path, 'resources', 'tmdbhelper', 'lib', 'api', 'api_keys', 'tmdb.py')
        with open(p, 'r', encoding='utf-8', errors='replace') as f:
            m = re.search(r"['\"]([0-9a-f]{32})['\"]", f.read())
        if m:
            _TMDB_KEY_MEM = m.group(1)
    except Exception:
        pass
    return _TMDB_KEY_MEM or None


def _tmdb_tvg_id(channel):
    return (channel.get('tvg_id') or channel.get('tvg-id') or channel.get('tvgid') or '').strip()


def _tmdb_keys(channel, kind, lang='en-US'):
    """Cache keys for a channel, best first: the provider tvg-id (stable
    per panel regardless of localized/year/quality name variants - NOT a
    TMDB id), then the title-based key. Limba face parte din cheie: aceeasi
    lista poate afisa sinopsisul in limbi diferite."""
    keys = []
    lang = lang or 'en-US'
    tid = _tmdb_tvg_id(channel)
    if tid:
        keys.append('id|%s|%s' % (tid, lang))
    name = channel.get('display_name') or ''
    if kind == 'movie':
        title, year = _tmdb_parse_movie(name)
        keys.append('m|%s|%s|%s' % (_tmdb_norm(title), year or '', lang))
    else:
        show, season, episode = _tmdb_parse_episode(name)
        keys.append('e|%s|%s|%s|%s' % (_tmdb_norm(show), season, episode, lang))
    return keys


def _tmdb_lookup(channel, kind, lang='en-US'):
    """Cached (by tvg-id first, then title) or TMDbHelper-local TMDB info,
    doar in limba ceruta: o inregistrare din TMDbHelper e acceptata doar
    daca limba ei (baseitem.language) coincide cu limba ceruta."""
    lang = lang or 'en-US'
    tid = (channel.get('tvg_tmdbid') or '').strip()
    helper = _tmdb_helper_index()
    if kind in ('movie', 'tv') and tid.isdigit():
        # ID explicit in lista: singura sursa de incredere
        cache = _tmdb_cache_load()
        keys = []
        if kind == 'movie':
            rec = helper['movie_by_id'].get(int(tid))
            if rec and rec.get('plot') and rec.get('lang') == lang:
                return rec
            keys.append('tmdb|%s|%s' % (tid, lang))
        else:
            show, season, episode = _tmdb_parse_episode(channel.get('display_name') or '')
            season = season if season is not None else (channel.get('tvg_season') or None)
            episode = episode if episode is not None else (channel.get('tvg_episode') or None)
            if show and season is not None and episode is not None:
                try:
                    season, episode = int(season), int(episode)
                    ep_rec = helper['episode'].get((_tmdb_norm(_tmdb_parse_movie(show)[0]), season, episode))
                    if ep_rec and ep_rec.get('plot') and ep_rec.get('lang') == lang:
                        return ep_rec
                    keys.append('ep|%s|%s|%s|%s' % (tid, season, episode, lang))
                except (TypeError, ValueError):
                    pass
            keys.append('tmdb|%s|%s' % (tid, lang))
        _tvgid = _tmdb_tvg_id(channel)
        if _tvgid:
            keys.append('id|%s|%s' % (_tvgid, lang))
        for key in keys:
            rec = cache.get(key)
            if rec and rec.get('plot') and str(rec.get('tmdb_id') or '') == tid:
                return rec
        if kind == 'tv':
            rec = helper['tv_by_id'].get(int(tid))
            if rec and rec.get('plot') and rec.get('lang') == lang:
                return rec
        return None
    cache = _tmdb_cache_load()
    for key in _tmdb_keys(channel, kind, lang):
        rec = cache.get(key)
        if rec and rec.get('plot'):
            return rec
    name = channel.get('display_name') or ''
    if kind == 'movie':
        title, year = _tmdb_parse_movie(name)
        rec = helper['movie'].get(_tmdb_norm(title))
        if rec and rec.get('lang') == lang and (not year or not rec.get('year') or int(rec['year']) == year):
            return rec
        return None
    show, season, episode = _tmdb_parse_episode(name)
    if season is not None and episode is not None:
        rec = helper['episode'].get((_tmdb_norm(show), season, episode))
        if rec and rec.get('lang') == lang:
            return rec
    rec = helper['tv'].get(_tmdb_norm(show))
    if rec and rec.get('lang') == lang:
        out = dict(rec)
        out['tvshowtitle'] = show
        if season is not None:
            out['season'] = season
        if episode is not None:
            out['episode'] = episode
        return out
    return None


def _tmdb_info_labels(rec, kind, channel):
    labels = {}
    if not rec:
        return labels
    if rec.get('plot'):
        labels['plot'] = rec['plot']
    if rec.get('rating'):
        try:
            labels['rating'] = round(float(rec['rating']), 1)
        except Exception:
            pass
    if rec.get('year'):
        try:
            labels['year'] = int(rec['year'])
        except Exception:
            pass
    if rec.get('genre'):
        labels['genre'] = rec['genre']
    if rec.get('premiered'):
        labels['premiered'] = rec['premiered']
    if rec.get('duration'):
        try:
            labels['duration'] = int(rec['duration'])
        except Exception:
            pass
    if rec.get('director'):
        labels['director'] = rec['director']
    if rec.get('studio'):
        labels['studio'] = rec['studio']
    if rec.get('tagline'):
        labels['tagline'] = rec['tagline']
    if kind == 'movie':
        labels['mediatype'] = 'movie'
    else:
        labels['mediatype'] = 'episode'
        show, season, episode = _tmdb_parse_episode(channel.get('display_name') or '')
        if rec.get('tvshowtitle'):
            labels['tvshowtitle'] = rec['tvshowtitle']
        elif show:
            labels['tvshowtitle'] = show
        if season is not None:
            labels['season'] = season
        if episode is not None:
            labels['episode'] = episode
    return labels


_tmdb_tls = threading.local()


def _tmdb_session():
    s = getattr(_tmdb_tls, 'session', None)
    if s is None:
        s = _tmdb_tls.session = requests.Session()
        s.headers.update({'User-Agent': 'Mozilla/5.0'})
    return s


def _tmdb_get(path, params, timeout=(2.5, 8)):
    key = _tmdb_api_key()
    if not key:
        return None
    params = {k: v for k, v in params.items() if v is not None}
    params['api_key'] = key
    try:
        r = _tmdb_session().get(_TMDB_API + path, params=params, timeout=timeout)
        if r.status_code == 429:
            time.sleep(2)
            r = _tmdb_session().get(_TMDB_API + path, params=params, timeout=timeout)
        if r.status_code != 200:
            return None
        return r.json()
    except Exception:
        return None


def _tmdb_best(results, title, year):
    want = _tmdb_norm(title)
    best, best_score = None, -1
    for r in results or []:
        cands = [_tmdb_norm(r.get('title') or r.get('name') or ''),
                 _tmdb_norm(r.get('original_title') or r.get('original_name') or '')]
        score = 0
        if want and want in cands:
            score += 10
        elif want and cands and cands[0] and (cands[0].startswith(want) or want.startswith(cands[0])):
            score += 4
        ryear = (r.get('release_date') or r.get('first_air_date') or '')[:4]
        if year and ryear == str(year):
            score += 5
        try:
            score += min(float(r.get('popularity') or 0), 10) / 10.0
        except Exception:
            pass
        if score > best_score:
            best, best_score = r, score
    return best if best_score >= 4 else None


def _tmdb_fetch_movie_details(tid, lang):
    """Movie details (+credits in the same call) for the TriPanel fields:
    genre, duration (seconds), premiered, studio, tagline, director."""
    d = _tmdb_get('/movie/%s' % tid, {'language': lang, 'append_to_response': 'credits'})
    if not d:
        return None
    out = {}
    genres = [g.get('name') for g in (d.get('genres') or []) if g.get('name')]
    if genres:
        out['genre'] = ', '.join(genres)
    if d.get('runtime'):
        out['duration'] = int(d['runtime']) * 60
    if d.get('release_date'):
        out['premiered'] = d['release_date']
    comp = d.get('production_companies') or []
    if comp and comp[0].get('name'):
        out['studio'] = comp[0]['name']
    if (d.get('tagline') or '').strip():
        out['tagline'] = d['tagline'].strip()
    crew = ((d.get('credits') or {}).get('crew') or [])
    dirs = [c.get('name') for c in crew if c.get('job') == 'Director' and c.get('name')]
    if dirs:
        out['director'] = ', '.join(dirs[:3])
    return out


def _tmdb_fetch_movie_by_id(tid, lang):
    """Detalii complete pentru un ID TMDB cunoscut (din lista): un singur apel."""
    d = _tmdb_get('/movie/%s' % tid, {'language': lang, 'append_to_response': 'credits'})
    if not d:
        return None
    plot = (d.get('overview') or '').strip()
    if not plot:
        for lg in _tmdb_fallback_langs(lang):
            e = _tmdb_get('/movie/%s' % tid, {'language': lg})
            if e and (e.get('overview') or '').strip():
                plot = e['overview'].strip()
                break
    crew = ((d.get('credits') or {}).get('crew') or [])
    dirs = [c.get('name') for c in crew if c.get('job') == 'Director' and c.get('name')]
    comp = d.get('production_companies') or []
    genres = [g.get('name') for g in (d.get('genres') or []) if g.get('name')]
    rec = {'plot': plot, 'rating': d.get('vote_average'),
           'year': _tmdb_year(d.get('release_date')),
           'tmdb_id': d.get('id') or tid, 'premiered': d.get('release_date') or None}
    if genres:
        rec['genre'] = ', '.join(genres)
    if d.get('runtime'):
        rec['duration'] = int(d['runtime']) * 60
    if dirs:
        rec['director'] = ', '.join(dirs[:3])
    if comp and comp[0].get('name'):
        rec['studio'] = comp[0]['name']
    if (d.get('tagline') or '').strip():
        rec['tagline'] = d['tagline'].strip()
    if d.get('backdrop_path'):
        rec['backdrop'] = 'https://image.tmdb.org/t/p/w1280' + d['backdrop_path']
    return rec if plot else None


_TMDB_CACHE_MAX = 20000


def _tmdb_apply_updates(cache, updates):
    """Insert fetch results into the cache dict; returns number of new plots."""
    n = 0
    if not updates:
        return 0
    now = int(time.time())
    for k, rec in updates.items():
        if not isinstance(rec, dict):
            continue
        if rec.get('plot') and not rec.get('_ts'):
            rec['_ts'] = now
        cache[k] = rec
        if rec.get('plot'):
            n += 1
    return n


def _tmdb_season_updates(tid, season, lang, show=None):
    """One /tv/{id}/season/{n} call (plus fallback language when episodes lack
    an overview) -> {ep cache key: record} for every episode of the season."""
    lang = lang or 'en-US'
    try:
        d = _tmdb_get('/tv/%s/season/%s' % (tid, int(season)), {'language': lang})
    except (TypeError, ValueError):
        return {}
    if not d:
        return {}
    now = int(time.time())
    show = show or {}
    show_plot = (show.get('plot') or '').strip()
    show_title = show.get('tvshowtitle') or d.get('name') or ''
    by_num = {}
    order = []
    for ep in d.get('episodes') or []:
        num = ep.get('episode_number')
        if num is None:
            continue
        try:
            num = int(num)
        except (TypeError, ValueError):
            continue
        order.append(num)
        by_num[num] = (ep.get('overview') or '').strip()
    if any(not by_num[n] for n in order):
        for lg in _tmdb_fallback_langs(lang):
            try:
                d2 = _tmdb_get('/tv/%s/season/%s' % (tid, int(season)), {'language': lg})
            except (TypeError, ValueError):
                d2 = None
            if not d2:
                continue
            for ep2 in d2.get('episodes') or []:
                try:
                    n2 = int(ep2.get('episode_number'))
                except (TypeError, ValueError):
                    continue
                if n2 in by_num and not by_num[n2] and (ep2.get('overview') or '').strip():
                    by_num[n2] = ep2['overview'].strip()
            if all(by_num[n] for n in order):
                break
    updates = {}
    for ep in d.get('episodes') or []:
        try:
            num = int(ep.get('episode_number'))
        except (TypeError, ValueError):
            continue
        plot = by_num.get(num) or show_plot
        if not plot:
            continue
        rec = {'plot': plot, 'rating': ep.get('vote_average'),
               'year': _tmdb_year(ep.get('air_date')),
               'tmdb_id': int(tid), 'premiered': ep.get('air_date') or None,
               'tvshowtitle': show_title, 'season': int(season), 'episode': num,
               '_ts': now}
        if ep.get('name'):
            rec['episode_title'] = ep['name']
        if ep.get('runtime'):
            rec['duration'] = int(ep['runtime']) * 60
        if ep.get('still_path'):
            rec['backdrop'] = 'https://image.tmdb.org/t/p/w1280' + ep['still_path']
        updates['ep|%s|%s|%s|%s' % (tid, int(season), num, lang)] = rec
    return updates


def _tmdb_prefetch_season(cache, tid, season, lang):
    """Un singur apel /tv/{id}/season/{n}: descrierile tuturor episoadelor sezonului."""
    if not tid or not str(tid).isdigit() or season is None:
        return
    lang = lang or 'en-US'
    try:
        skey = 'tmdb|%s|%s' % (tid, lang)
        show = cache.get(skey) or {}
        if not show.get('plot'):
            fresh = _tmdb_fetch_tv_by_id(tid, lang)
            if fresh and fresh.get('plot'):
                fresh['_ts'] = int(time.time())
                cache[skey] = fresh
                show = fresh
        updates = _tmdb_season_updates(tid, season, lang, show)
        if updates:
            _tmdb_apply_updates(cache, updates)
            _tmdb_cache_save(cache)
    except Exception:
        pass


def _tmdb_season_detail(tid, season, lang='en-US', show=None):
    """Season-level TMDB info (overview, air date, rating, year) for the
    season folders shown inside a series. Cached as s|<id>|<season>|<lang>."""
    lang = lang or 'en-US'
    tid = str(tid or '').strip()
    try:
        season = int(season)
    except (TypeError, ValueError):
        return None
    if not tid.isdigit():
        return None
    key = 's|%s|%s|%s' % (tid, season, lang)
    cache = _tmdb_cache_load()
    rec = cache.get(key)
    if isinstance(rec, dict):
        if rec.get('plot') or rec.get('premiered') or rec.get('name'):
            return rec
        try:
            if rec.get('err') and time.time() - float(rec.get('err') or 0) < _TMDB_ERR_TTL:
                return rec
        except Exception:
            pass
    try:
        d = _tmdb_get('/tv/%s/season/%s' % (tid, season), {'language': lang})
    except Exception:
        d = None
    if not d:
        return None
    plot = (d.get('overview') or '').strip()
    if not plot:
        for lg in _tmdb_fallback_langs(lang):
            try:
                d2 = _tmdb_get('/tv/%s/season/%s' % (tid, season), {'language': lg})
            except Exception:
                d2 = None
            if d2 and (d2.get('overview') or '').strip():
                d = d2
                plot = d2['overview'].strip()
                break
    rec = {'tmdb_id': int(tid), 'season': season, '_ts': int(time.time())}
    if plot:
        rec['plot'] = plot
    if d.get('air_date'):
        rec['premiered'] = d['air_date']
        rec['year'] = _tmdb_year(d['air_date'])
    if d.get('name'):
        rec['name'] = d['name']
    if d.get('vote_average'):
        rec['rating'] = d['vote_average']
    if d.get('poster_path'):
        rec['poster'] = 'https://image.tmdb.org/t/p/w500' + d['poster_path']
    if not rec.get('plot') and not rec.get('premiered'):
        rec['err'] = int(time.time())
    try:
        cache[key] = rec
        _tmdb_cache_save(cache)
    except Exception:
        pass
    return rec


def _tmdb_season_info_labels(srec, sdetail, show, season, n_eps=None):
    """ListItem info labels for a season folder (TriPanel info panel)."""
    labels = {'mediatype': 'season', 'season': season}
    srec = srec or {}
    sdetail = sdetail or {}
    if show:
        labels['tvshowtitle'] = show
    elif srec.get('tvshowtitle'):
        labels['tvshowtitle'] = srec['tvshowtitle']
    plot = sdetail.get('plot') or ''
    if not plot:
        plot = srec.get('plot') or ''
    if plot:
        labels['plot'] = plot
    premiered = sdetail.get('premiered') or srec.get('premiered') or ''
    if premiered:
        labels['premiered'] = premiered
    year = sdetail.get('year') or srec.get('year')
    if year:
        try:
            labels['year'] = int(year)
        except Exception:
            pass
    rating = sdetail.get('rating') or srec.get('rating')
    if rating:
        try:
            labels['rating'] = round(float(rating), 1)
        except Exception:
            pass
    for k in ('studio', 'genre', 'duration', 'tagline'):
        if srec.get(k):
            labels[k] = srec[k]
    return labels


def _tmdb_fetch_tv_by_id(tid, lang, season=None, episode=None):
    """Detalii serial (si episod, daca e dat) pentru un ID TMDB cunoscut."""
    lang = lang or 'en-US'
    d = _tmdb_get('/tv/%s' % tid, {'language': lang})
    if not d:
        return None
    plot = (d.get('overview') or '').strip()
    if not plot:
        for lg in _tmdb_fallback_langs(lang):
            e = _tmdb_get('/tv/%s' % tid, {'language': lg})
            if e and (e.get('overview') or '').strip():
                plot = e['overview'].strip()
                break
    genres = [g.get('name') for g in (d.get('genres') or []) if g.get('name')]
    nets = d.get('networks') or []
    rec = {'plot': plot, 'rating': d.get('vote_average'),
           'year': _tmdb_year(d.get('first_air_date')),
           'tmdb_id': d.get('id') or tid, 'premiered': d.get('first_air_date') or None,
           'tvshowtitle': d.get('name') or ''}
    if genres:
        rec['genre'] = ', '.join(genres)
    runtimes = d.get('episode_run_time') or []
    if runtimes and runtimes[0]:
        rec['duration'] = int(runtimes[0]) * 60
    if nets and nets[0].get('name'):
        rec['studio'] = nets[0]['name']
    if (d.get('tagline') or '').strip():
        rec['tagline'] = d['tagline'].strip()
    if d.get('backdrop_path'):
        rec['backdrop'] = 'https://image.tmdb.org/t/p/w1280' + d['backdrop_path']
    if season is not None and episode is not None:
        try:
            ed = _tmdb_get('/tv/%s/season/%s/episode/%s' % (tid, int(season), int(episode)), {'language': lang}) or {}
        except (TypeError, ValueError):
            ed = {}
        if not (ed.get('overview') or '').strip():
            for lg in _tmdb_fallback_langs(lang):
                try:
                    e2 = _tmdb_get('/tv/%s/season/%s/episode/%s' % (tid, int(season), int(episode)), {'language': lg}) or {}
                except (TypeError, ValueError):
                    e2 = {}
                if (e2.get('overview') or '').strip():
                    ed = e2
                    break
        if (ed.get('overview') or '').strip():
            rec['plot'] = ed['overview'].strip()
        if ed.get('name'):
            rec['episode_title'] = ed['name']
        if ed.get('air_date'):
            rec['premiered'] = ed['air_date']
        if ed.get('runtime'):
            rec['duration'] = int(ed['runtime']) * 60
        if ed.get('still_path'):
            rec['backdrop'] = 'https://image.tmdb.org/t/p/w1280' + ed['still_path']
        rec['season'] = int(season)
        rec['episode'] = int(episode)
    return rec if rec.get('plot') else None


def _tmdb_cache_prune(cache):
    """Pastreaza doar cele mai recente _TMDB_CACHE_MAX inregistrari
    tmdb|<id>|<limba> / ep|<id>|<sezon>|<ep>|<limba> si scoate cheile vechi
    (fara limba), care nu mai sunt folosite."""
    for k in list(cache):
        try:
            if not isinstance(k, str):
                continue
            if k.startswith('tmdb|') and k.count('|') != 2:
                del cache[k]
            elif k.startswith('ep|') and k.count('|') != 4:
                del cache[k]
            elif k.startswith('t|') and k.count('|') != 2:
                del cache[k]
            elif k.startswith('id|') and k.count('|') != 2:
                del cache[k]
            elif k.startswith('m|') and k.count('|') != 3:
                del cache[k]
            elif k.startswith('e|') and k.count('|') != 4:
                del cache[k]
            elif k.startswith('s|') and k.count('|') != 3:
                del cache[k]
        except Exception:
            pass
    if len(cache) <= _TMDB_CACHE_MAX:
        return
    keys = list(cache)
    keys.sort(key=lambda k: _tmdb_rec_ts(cache.get(k)))
    for k in keys[:len(keys) - _TMDB_CACHE_MAX]:
        del cache[k]


def _tmdb_imdb_suggest(query):
    try:
        q = urllib.parse.quote((query or '').lower(), safe='')
        if not q:
            return []
        r = _tmdb_session().get(
            'https://v3.sg.media-imdb.com/suggestion/x/%s.json' % q,
            params={'includeVideos': '0'}, timeout=(2.5, 6))
        if r.status_code == 200 and r.text.lstrip().startswith('{'):
            return r.json().get('d') or []
    except Exception:
        pass
    return []


def _tmdb_imdb_pick(title, year, kind):
    """IMDb suggestion lookup for localized/alias titles TMDB search misses.
    Only accepts strong matches (exact/prefix label, top IMDb suggestion with
    matching year, or high token overlap) to avoid wrong synopses."""
    queries = []
    parts = [title]
    if ':' in title:
        parts += [p.strip() for p in title.split(':')]
    if ' - ' in title:
        parts += [p.strip() for p in title.split(' - ')]
    for q in parts:
        if q and q not in queries:
            queries.append(q)
    if kind == 'tv':
        allowed = ('tvSeries', 'tvMiniSeries', 'tvSpecial', 'tvMovie', 'tvShort')
    else:
        allowed = ('feature', 'movie', 'tvMovie', 'video', 'short', 'tvSpecial')
    for q in queries:
        items = _tmdb_imdb_suggest(q)
        if not items:
            continue
        cands = []
        for x in items:
            if not str(x.get('id') or '').startswith('tt'):
                continue
            qt = x.get('q') or ''
            if qt and qt not in allowed:
                continue
            cands.append(x)
        if not cands:
            continue
        wq = _tmdb_norm(q)
        wq_tokens = set(t for t in wq.split() if len(t) > 1)
        for idx, x in enumerate(cands):
            label = _tmdb_norm(x.get('l') or '')
            exact = bool(label and wq and (
                label == wq or label.startswith(wq + ' ') or wq.startswith(label + ' ')))
            ov = 0.0
            if label and wq_tokens:
                lt = set(t for t in label.split() if len(t) > 1)
                if lt:
                    ov = len(wq_tokens & lt) / float(len(wq_tokens))
            try:
                xy = int(x.get('y')) if x.get('y') else None
            except Exception:
                xy = None
            y_ok = bool(year and xy and abs(xy - int(year)) <= 1)
            if year:
                if exact and (y_ok or not xy):
                    return x
                if idx == 0 and y_ok:
                    return x
                if ov >= 0.6 and y_ok:
                    return x
            else:
                if exact or ov >= 0.4 or idx == 0:
                    return x
    return None


def _tmdb_imdb_find(title, year, kind, lang):
    try:
        pick = _tmdb_imdb_pick(title, year, kind)
        if not pick:
            return None
        f = _tmdb_get('/find/%s' % pick.get('id'), {'external_source': 'imdb_id', 'language': lang})
        if not isinstance(f, dict):
            return None
        if kind == 'tv':
            return (f.get('tv_results') or [None])[0]
        return (f.get('movie_results') or [None])[0]
    except Exception:
        return None


def _tmdb_resolve_show(show, search_lang):
    """Resolve a show name to a TMDB show record (id, overview, genre, ...)."""
    lang = search_lang or 'en-US'
    now = int(time.time())
    hit = None
    langs = [lang] + _tmdb_fallback_langs(lang)
    for lg in langs:
        data = _tmdb_get('/search/tv', {'query': show, 'language': lg})
        if data:
            hit = _tmdb_best(data.get('results'), show, None)
        if hit is not None:
            break
    if hit is None:
        res = _tmdb_imdb_find(show, None, 'tv', lang)
        if res and res.get('id'):
            hit = res
    if hit is None or not hit.get('id'):
        return {'err': now, '_ts': now}
    tid = hit.get('id')
    rec = {'tmdb_id': tid, 'plot': (hit.get('overview') or '').strip(),
           'rating': hit.get('vote_average'), 'tvshowtitle': hit.get('name') or show,
           'year': _tmdb_year(hit.get('first_air_date')),
           'premiered': hit.get('first_air_date') or None,
           'backdrop': ('https://image.tmdb.org/t/p/w1280' + hit['backdrop_path']) if hit.get('backdrop_path') else '',
           '_ts': now}
    det = _tmdb_get('/tv/%s' % tid, {'language': lang}) or {}
    if det:
        rec['_det'] = 1
        genres = [g.get('name') for g in (det.get('genres') or []) if g.get('name')]
        if genres:
            rec['genre'] = ', '.join(genres)
        nets = det.get('networks') or []
        if nets and nets[0].get('name'):
            rec['studio'] = nets[0]['name']
        if det.get('backdrop_path'):
            rec['backdrop'] = 'https://image.tmdb.org/t/p/w1280' + det['backdrop_path']
        if (det.get('overview') or '').strip():
            rec['plot'] = det['overview'].strip()
        if det.get('name'):
            rec['tvshowtitle'] = det['name']
        runtimes = det.get('episode_run_time') or []
        if runtimes and runtimes[0]:
            rec['duration'] = int(runtimes[0]) * 60
    if not rec.get('plot'):
        for lg in _tmdb_fallback_langs(lang):
            e = _tmdb_get('/tv/%s' % tid, {'language': lg}) or {}
            if (e.get('overview') or '').strip():
                rec['plot'] = e['overview'].strip()
                break
    return rec


def _tmdb_fetch_movie(title, year, search_lang):
    # 'Original - Localized' / 'Part: Subtitle' names may need the search
    # retried with each part on its own; also try fallback languages and,
    # when TMDB text search still misses, IMDb suggestion + TMDB /find.
    lang = search_lang or 'en-US'
    now = int(time.time())
    queries = [title]
    if ':' in title:
        for part in title.split(':'):
            part = part.strip()
            if part and part not in queries:
                queries.append(part)
    if ' - ' in title:
        for part in title.split(' - '):
            part = part.strip()
            if part and part not in queries:
                queries.append(part)
    hit = None
    langs = [lang] + _tmdb_fallback_langs(lang)
    for use_year in ([year, None] if year else [None]):
        if hit is not None:
            break
        qlist = queries
        if use_year is None and year:
            # titles containing a year, e.g. "Wonder Woman 1984"
            combo = '%s %s' % (title, year)
            if combo not in qlist:
                qlist = [combo] + list(queries)
        for q in qlist:
            for lg in langs:
                data = _tmdb_get('/search/movie', {'query': q, 'year': use_year,
                                                   'language': lg, 'include_adult': 'false'})
                if data:
                    hit = _tmdb_best(data.get('results'), q, use_year)
                if hit is not None:
                    break
            if hit is not None:
                break
    if hit is not None and hit.get('id'):
        rec = _tmdb_fetch_movie_by_id(hit['id'], lang)
        if rec and rec.get('plot'):
            if not rec.get('year') and year:
                rec['year'] = year
            rec['_ts'] = now
            return rec
    try:
        res = _tmdb_imdb_find(title, year, 'movie', lang)
        if res and res.get('id'):
            rec = _tmdb_fetch_movie_by_id(res['id'], lang)
            if rec and rec.get('plot'):
                if not rec.get('year') and year:
                    rec['year'] = year
                rec['_ts'] = now
                return rec
    except Exception:
        pass
    return {'err': now, '_ts': now}


def _tmdb_fetch_episode(show, season, episode, search_lang, cache):
    lang = search_lang or 'en-US'
    now = int(time.time())
    skey = 't|%s|%s' % (_tmdb_norm(show), lang)
    srec = cache.get(skey) or {}
    tid = srec.get('tmdb_id') if isinstance(srec, dict) else None
    if not tid:
        srec = _tmdb_resolve_show(show, lang)
        cache[skey] = srec
        tid = srec.get('tmdb_id')
    if not tid:
        return {'err': now, '_ts': now}
    if not srec.get('genre') and not srec.get('_det'):
        det = _tmdb_get('/tv/%s' % tid, {'language': lang})
        if det:
            srec['_det'] = 1
            genres = [g.get('name') for g in (det.get('genres') or []) if g.get('name')]
            if genres:
                srec['genre'] = ', '.join(genres)
            nets = det.get('networks') or []
            if nets and nets[0].get('name'):
                srec['studio'] = nets[0]['name']
            if det.get('backdrop_path') and not srec.get('backdrop'):
                srec['backdrop'] = 'https://image.tmdb.org/t/p/w1280' + det['backdrop_path']
            cache[skey] = srec
    rec = {'tvshowtitle': srec.get('tvshowtitle') or show, 'rating': srec.get('rating'),
           'year': srec.get('year'), 'backdrop': srec.get('backdrop'),
           'genre': srec.get('genre'), 'studio': srec.get('studio'), 'tmdb_id': tid,
           '_ts': now}
    if season is not None and episode is not None:
        plot = ''
        epd = None
        for lg in [lang] + _tmdb_fallback_langs(lang):
            try:
                d = _tmdb_get('/tv/%s/season/%s/episode/%s' % (tid, int(season), int(episode)), {'language': lg})
            except (TypeError, ValueError):
                d = None
            if d and (d.get('overview') or '').strip():
                plot = d['overview'].strip()
                epd = d
                if d.get('vote_average'):
                    rec['rating'] = d['vote_average']
                break
            if d and epd is None:
                epd = d
        rec['plot'] = plot or srec.get('plot', '')
        if epd:
            if epd.get('name'):
                rec['episode_title'] = epd['name']
            if epd.get('air_date'):
                rec['premiered'] = epd['air_date']
            if epd.get('runtime'):
                rec['duration'] = int(epd['runtime']) * 60
            if epd.get('still_path'):
                rec['backdrop'] = 'https://image.tmdb.org/t/p/w1280' + epd['still_path']
            rec['season'] = int(season)
            rec['episode'] = int(episode)
    else:
        rec['plot'] = srec.get('plot', '')
        if srec.get('premiered'):
            rec['premiered'] = srec['premiered']
    return rec if rec.get('plot') else {'err': now, '_ts': now}


_TMDB_JOBS_FILE = os.path.join(addon_data_dir, "tmdb_jobs.json")
_TMDB_WORKER_LOCK = os.path.join(addon_data_dir, "tmdb_worker.lock")
_TMDB_WORKER_HB = os.path.join(addon_data_dir, "tmdb_worker.hb")
_TMDB_ERR_TTL = 21600          # retry failed lookups after 6h
_TMDB_PREFETCH_BUDGET = 5.0    # seconds of synchronous prefetch per directory open
_TMDB_WORKERS = 10
_TMDB_BATCH = 20


def _tmdb_jobs_read():
    try:
        with open(_TMDB_JOBS_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _tmdb_jobs_update(fn):
    with _tmdb_lock('tmdb_jobs.lock', timeout=4.0):
        jobs = _tmdb_jobs_read()
        res = fn(jobs)
        try:
            tmp = _TMDB_JOBS_FILE + '.tmp.%s' % os.getpid()
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(jobs, f, ensure_ascii=False)
            os.replace(tmp, _TMDB_JOBS_FILE)
        except Exception:
            pass
        return res


def _tmdb_worker_alive():
    try:
        return (os.path.exists(_TMDB_WORKER_LOCK) and os.path.exists(_TMDB_WORKER_HB)
                and time.time() - os.path.getmtime(_TMDB_WORKER_HB) < 30)
    except Exception:
        return False


def _tmdb_worker_hb():
    try:
        with open(_TMDB_WORKER_HB, 'w') as f:
            f.write('%s %s' % (os.getpid(), int(time.time())))
    except Exception:
        pass


def _tmdb_worker_claim():
    try:
        if os.path.exists(_TMDB_WORKER_LOCK):
            fresh = (os.path.exists(_TMDB_WORKER_HB)
                     and time.time() - os.path.getmtime(_TMDB_WORKER_HB) < 30)
            if fresh:
                return False
            try:
                os.unlink(_TMDB_WORKER_LOCK)
            except Exception:
                pass
        fd = os.open(_TMDB_WORKER_LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        try:
            os.write(fd, str(os.getpid()).encode())
        except Exception:
            pass
        os.close(fd)
        _tmdb_worker_hb()
        return True
    except Exception:
        return False


def _tmdb_pick_job():
    jobs = _tmdb_jobs_read()
    if not jobs:
        return None
    try:
        job = max(jobs.values(), key=lambda j: float(j.get('requested') or 0))
        return dict(job)
    except Exception:
        return None


def _tmdb_job_superseded(job):
    jobs = _tmdb_jobs_read()
    key = job.get('key')
    cur = jobs.get(key)
    if not cur:
        return True
    try:
        if abs(float(cur.get('requested') or 0) - float(job.get('requested') or 0)) > 1e-6:
            return True
        for k, j in jobs.items():
            if k != key and float(j.get('requested') or 0) > float(job.get('requested') or 0):
                return True
    except Exception:
        return True
    return False


def _tmdb_job_remove(job):
    def _rm(jobs):
        cur = jobs.get(job.get('key'))
        try:
            if cur and abs(float(cur.get('requested') or 0) - float(job.get('requested') or 0)) <= 1e-6:
                jobs.pop(job.get('key'), None)
        except Exception:
            pass
    try:
        _tmdb_jobs_update(_rm)
    except Exception:
        pass


def _tmdb_start_background(kind, url, lang, group=-1, soft=False, show=None, sgroup='', shows_only=False):
    """Register a background fill job for this list (latest job has priority,
    replaces older jobs for the same list). No global 30-minute flag.
    show/sgroup: only that series' episodes (show view); shows_only: only the
    show-level records (series folders list)."""
    lang = lang or 'en-US'
    show = show or ''
    sgroup = sgroup or ''
    key = hashlib.md5(('%s|%s|%s|%s|%s' % (kind, url, lang, show, sgroup)).encode('utf-8')).hexdigest()[:16]

    def _upd(jobs):
        if soft and key in jobs:
            return False
        jobs[key] = {'key': key, 'kind': kind, 'url': url, 'lang': lang,
                     'group': group if group is not None else -1,
                     'show': show, 'sgroup': sgroup, 'shows_only': bool(shows_only),
                     'requested': time.time()}
        return True

    try:
        _tmdb_jobs_update(_upd)
    except Exception:
        pass
    if soft and _tmdb_worker_alive():
        return
    if not _tmdb_worker_alive():
        try:
            xbmc.executebuiltin('RunPlugin({0}?mode=92)'.format(sys.argv[0]))
        except Exception:
            pass


def _tmdb_fresh_err(cache, keys):
    now = time.time()
    for k in keys:
        rec = cache.get(k)
        if isinstance(rec, dict) and rec.get('err') and not rec.get('plot'):
            try:
                if now - float(rec.get('err') or 0) < _TMDB_ERR_TTL:
                    return True
            except Exception:
                pass
    return False


def _tmdb_exec_updates(task, lang, cache):
    """Run one fetch task (thread worker) and return {cache key: record}."""
    t = task.get('t')
    lg = task.get('lang') or lang or 'en-US'
    now = int(time.time())
    keys = task.get('keys') or ([task['key']] if task.get('key') else [])
    try:
        if t == 'mid':
            rec = _tmdb_fetch_movie_by_id(int(task['tid']), lg)
            if rec and rec.get('plot'):
                rec['_ts'] = now
                return {k: rec for k in keys}
            err = {'err': now, '_ts': now}
            return {k: err for k in keys}
        if t == 'm':
            rec = _tmdb_fetch_movie(task['title'], task.get('year'), lg)
            if not rec:
                rec = {'err': now, '_ts': now}
            elif rec.get('plot') and not rec.get('_ts'):
                rec['_ts'] = now
            return {k: rec for k in keys}
        if t == 'tid_ep':
            rec = _tmdb_fetch_tv_by_id(int(task['tid']), lg, task.get('season'), task.get('episode'))
            if rec and rec.get('plot'):
                rec['_ts'] = now
                return {task['key']: rec}
            err = {'err': now, '_ts': now}
            return {task['key']: err}
        if t == 'tv_show':
            rec = _tmdb_fetch_tv_by_id(int(task['tid']), lg)
            if rec and rec.get('plot'):
                rec['_ts'] = now
                return {task['key']: rec}
            err = {'err': now, '_ts': now}
            return {task['key']: err}
        if t == 'tep':
            rec = _tmdb_fetch_episode(task['show'], task.get('season'), task.get('episode'), lg, cache)
            if not rec:
                rec = {'err': now, '_ts': now}
            elif rec.get('plot') and not rec.get('_ts'):
                rec['_ts'] = now
            return {k: rec for k in keys}
        if t == 'resolve_show':
            rec = _tmdb_resolve_show(task['show'], lg)
            return {task['key']: rec}
        if t == 'season':
            return _tmdb_season_updates(int(task['tid']), int(task['season']), lg, task.get('show'))
    except Exception:
        pass
    if t == 'season':
        return {}
    err = {'err': now, '_ts': now}
    return {k: err for k in keys}


def _tmdb_run_tasks(tasks, lang, cache, budget=None, max_workers=None, batch_size=None,
                    stop_check=None, on_batch=None):
    """Run fetch tasks in parallel batches, merging/saving the cache after each
    batch. Stops between batches when the budget is spent or stop_check fires.
    Returns (completed, new_plot_count)."""
    if not tasks:
        return True, 0
    if max_workers is None:
        max_workers = _TMDB_WORKERS
    if batch_size is None:
        batch_size = _TMDB_BATCH
    start = time.time()
    total_new = 0
    completed = True
    ex = concurrent.futures.ThreadPoolExecutor(max_workers=max_workers)
    try:
        idx = 0
        first = True
        while idx < len(tasks):
            if stop_check and stop_check():
                completed = False
                break
            if not first and budget is not None and time.time() - start >= budget:
                completed = False
                break
            batch = tasks[idx:idx + batch_size]
            idx += len(batch)
            futs = [ex.submit(_tmdb_exec_updates, t, lang, cache) for t in batch]
            updates = {}
            for f in concurrent.futures.as_completed(futs):
                try:
                    u = f.result()
                except Exception:
                    u = None
                if not u:
                    continue
                for k, v in u.items():
                    cur = updates.get(k)
                    v_plot = isinstance(v, dict) and bool(v.get('plot'))
                    c_plot = isinstance(cur, dict) and bool(cur.get('plot'))
                    if cur is None or (v_plot and not c_plot) or \
                            (v_plot == c_plot and _tmdb_rec_ts(v) >= _tmdb_rec_ts(cur)):
                        updates[k] = v
            if updates:
                total_new += _tmdb_apply_updates(cache, updates)
                _tmdb_cache_save(cache)
            first = False
            if on_batch:
                try:
                    on_batch()
                except Exception:
                    pass
    finally:
        ex.shutdown(wait=True)
    return completed, total_new


def _tmdb_channel_task(channel, kind, lang, cache, helper):
    """Plan a fetch task for one channel, or None when already satisfied."""
    tid = (channel.get('tvg_tmdbid') or '').strip()
    name = channel.get('display_name') or ''
    if kind == 'movie':
        if tid.isdigit():
            keys = ['tmdb|%s|%s' % (tid, lang)]
            tg = _tmdb_tvg_id(channel)
            if tg:
                keys.append('id|%s|%s' % (tg, lang))
            if any(isinstance(cache.get(k), dict) and cache[k].get('plot') for k in keys):
                return None
            rec = helper['movie_by_id'].get(int(tid))
            if rec and rec.get('plot') and rec.get('lang') == lang:
                return None
            if _tmdb_fresh_err(cache, keys):
                return None
            return {'t': 'mid', 'tid': int(tid), 'keys': keys, 'lang': lang}
        title, year = _tmdb_parse_movie(name)
        if not title:
            return None
        keys = _tmdb_keys(channel, 'movie', lang)
        if any(isinstance(cache.get(k), dict) and cache[k].get('plot') for k in keys):
            return None
        rec = helper['movie'].get(_tmdb_norm(title))
        if rec and rec.get('plot') and rec.get('lang') == lang and \
                (not year or not rec.get('year') or int(rec['year']) == year):
            return None
        if _tmdb_fresh_err(cache, keys):
            return None
        return {'t': 'm', 'title': title, 'year': year, 'keys': keys, 'lang': lang}
    # tv
    p = _tmdb_parse_episode_parts(name)
    show = p['show']
    season = p['season'] if p['season'] is not None else (channel.get('tvg_season') or None)
    episode = p['episode'] if p['episode'] is not None else (channel.get('tvg_episode') or None)
    try:
        season = int(season) if season is not None and str(season).strip() != '' else None
        episode = int(episode) if episode is not None and str(episode).strip() != '' else None
    except (TypeError, ValueError):
        season = episode = None
    if tid.isdigit():
        if season is not None and episode is not None:
            key = 'ep|%s|%s|%s|%s' % (tid, season, episode, lang)
            if isinstance(cache.get(key), dict) and cache[key].get('plot'):
                return None
            if show:
                ep_rec = helper['episode'].get((_tmdb_norm(show), season, episode))
                if ep_rec and ep_rec.get('plot') and ep_rec.get('lang') == lang:
                    return None
            if _tmdb_fresh_err(cache, [key]):
                return None
            return {'t': 'tid_ep', 'tid': int(tid), 'season': season, 'episode': episode,
                    'key': key, 'keys': [key], 'lang': lang}
        key = 'tmdb|%s|%s' % (tid, lang)
        if isinstance(cache.get(key), dict) and cache[key].get('plot'):
            return None
        rec = helper['tv_by_id'].get(int(tid))
        if rec and rec.get('plot') and rec.get('lang') == lang:
            return None
        if _tmdb_fresh_err(cache, [key]):
            return None
        return {'t': 'tv_show', 'tid': int(tid), 'key': key, 'keys': [key], 'lang': lang}
    if not show:
        return None
    keys = _tmdb_keys(channel, 'tv', lang)
    if any(isinstance(cache.get(k), dict) and cache[k].get('plot') for k in keys):
        return None
    skey = 't|%s|%s' % (_tmdb_norm(show), lang)
    srec = cache.get(skey)
    if isinstance(srec, dict):
        if srec.get('tmdb_id'):
            pass
        elif srec.get('err'):
            try:
                if time.time() - float(srec.get('err') or 0) < _TMDB_ERR_TTL:
                    return None
            except Exception:
                pass
    if season is not None and episode is not None:
        ep_rec = helper['episode'].get((_tmdb_norm(show), season, episode))
        if ep_rec and ep_rec.get('plot') and ep_rec.get('lang') == lang:
            return None
    else:
        rec = helper['tv'].get(_tmdb_norm(show))
        if rec and rec.get('plot') and rec.get('lang') == lang:
            return None
    if _tmdb_fresh_err(cache, keys):
        return None
    return {'t': 'tep', 'show': show, 'season': season, 'episode': episode,
            'keys': keys, 'lang': lang}


def _tmdb_show_resolve_tasks(channels, lang, cache):
    tasks = {}
    for ch in channels:
        if (ch.get('tvg_tmdbid') or '').strip().isdigit():
            continue
        p = _tmdb_parse_episode_parts(ch.get('display_name') or '')
        show = p['show']
        if not show:
            continue
        skey = 't|%s|%s' % (_tmdb_norm(show), lang)
        if skey in tasks:
            continue
        srec = cache.get(skey)
        if isinstance(srec, dict):
            if srec.get('tmdb_id'):
                continue
            try:
                if srec.get('err') and time.time() - float(srec.get('err') or 0) < _TMDB_ERR_TTL:
                    tasks[skey] = None
                    continue
            except Exception:
                pass
        tasks[skey] = {'t': 'resolve_show', 'show': show, 'key': skey, 'keys': [skey], 'lang': lang}
    return [t for t in tasks.values() if t]


def _tmdb_season_tasks(channels, lang, cache):
    pairs = {}
    for ch in channels:
        p = _tmdb_parse_episode_parts(ch.get('display_name') or '')
        s = p['season'] if p['season'] is not None else (ch.get('tvg_season') or None)
        e = p['episode'] if p['episode'] is not None else (ch.get('tvg_episode') or None)
        try:
            s = int(s) if s is not None and str(s).strip() != '' else None
            e = int(e) if e is not None and str(e).strip() != '' else None
        except (TypeError, ValueError):
            continue
        if s is None or e is None:
            continue
        tid = (ch.get('tvg_tmdbid') or '').strip()
        if not tid.isdigit():
            srec = cache.get('t|%s|%s' % (_tmdb_norm(p['show']), lang))
            tid = str(srec.get('tmdb_id') or '') if isinstance(srec, dict) else ''
        if not tid.isdigit():
            continue
        ikey = 'ep|%s|%s|%s|%s' % (tid, s, e, lang)
        if isinstance(cache.get(ikey), dict) and cache[ikey].get('plot'):
            continue
        if _tmdb_fresh_err(cache, [ikey]):
            continue
        pair = (str(tid), s)
        if pair in pairs:
            continue
        pairs[pair] = {'t': 'season', 'tid': int(tid), 'season': s, 'lang': lang,
                       'show': cache.get('tmdb|%s|%s' % (tid, lang)) or {},
                       'keys': ['__season__%s_%s' % (tid, s)]}
    return list(pairs.values())


def _tmdb_copy_resolved_episodes(channels, lang, cache):
    """For list items without tvg-tmdbid, copy season-prefetched episode records
    (under ep|<tid>|...) to the title-based cache keys used by _tmdb_lookup."""
    n = 0
    for ch in channels:
        if (ch.get('tvg_tmdbid') or '').strip().isdigit():
            continue
        p = _tmdb_parse_episode_parts(ch.get('display_name') or '')
        show = p['show']
        s = p['season'] if p['season'] is not None else (ch.get('tvg_season') or None)
        e = p['episode'] if p['episode'] is not None else (ch.get('tvg_episode') or None)
        try:
            s = int(s) if s is not None and str(s).strip() != '' else None
            e = int(e) if e is not None and str(e).strip() != '' else None
        except (TypeError, ValueError):
            continue
        if s is None or e is None or not show:
            continue
        srec = cache.get('t|%s|%s' % (_tmdb_norm(show), lang))
        tid = srec.get('tmdb_id') if isinstance(srec, dict) else None
        if not tid:
            continue
        ep_rec = cache.get('ep|%s|%s|%s|%s' % (tid, s, e, lang))
        if not (isinstance(ep_rec, dict) and ep_rec.get('plot')):
            continue
        keys = _tmdb_keys(ch, 'tv', lang)
        if any(isinstance(cache.get(k), dict) and cache[k].get('plot') for k in keys):
            continue
        n += _tmdb_apply_updates(cache, {k: ep_rec for k in keys})
    if n:
        _tmdb_cache_save(cache)
    return n


def _tmdb_prefetch_channels(channels, kind, lang, budget=None):
    """Synchronous parallel prefetch for the items about to be displayed in
    the current directory (bounded time budget); the rest is done in the
    background worker."""
    if not channels or kind not in ('movie', 'tv'):
        return 0
    if budget is None:
        budget = _TMDB_PREFETCH_BUDGET
    start = time.time()
    lang = lang or 'en-US'
    cache = _tmdb_cache_load()
    helper = _tmdb_helper_index()
    total_new = 0
    if kind == 'tv':
        tasks = _tmdb_show_resolve_tasks(channels, lang, cache)
        if tasks:
            _ok, n_new = _tmdb_run_tasks(tasks, lang, cache,
                                         budget=max(0.0, budget - (time.time() - start)),
                                         batch_size=12)
            total_new += n_new
        tasks = _tmdb_season_tasks(channels, lang, cache)
        if tasks:
            _ok, n_new = _tmdb_run_tasks(tasks, lang, cache,
                                         budget=max(0.0, budget - (time.time() - start)),
                                         batch_size=8)
            total_new += n_new
        total_new += _tmdb_copy_resolved_episodes(channels, lang, cache)
    cache = _tmdb_cache_load()
    helper = _tmdb_helper_index()
    tasks = []
    seen = set()
    for ch in channels:
        if not IsVodChannel(ch):
            continue
        task = _tmdb_channel_task(ch, kind, lang, cache, helper)
        if not task:
            continue
        sig = task.get('key') or (
            task.get('t'), task.get('tid'), task.get('title'),
            task.get('show'), task.get('season'), task.get('episode'))
        if sig in seen:
            continue
        seen.add(sig)
        task['lang'] = lang
        tasks.append(task)
    if tasks:
        remaining = max(0.0, budget - (time.time() - start))
        _ok, n_new = _tmdb_run_tasks(tasks, lang, cache, budget=remaining, batch_size=16)
        total_new += n_new
    return total_new


def _tmdb_show_record(show, sid, lang='en-US'):
    """Show-level TMDB record (plot, genre, first aired, network, runtime,
    rating, year) from the cache / TMDbHelper local DB; None if not fetched yet."""
    lang = lang or 'en-US'
    sid = str(sid or '').strip()
    cache = _tmdb_cache_load()
    helper = _tmdb_helper_index()
    cands = []
    if sid.isdigit():
        cands.append(cache.get('tmdb|%s|%s' % (sid, lang)))
        cands.append(helper['tv_by_id'].get(int(sid)))
    norm = _tmdb_norm(show)
    cands.append(cache.get('t|%s|%s' % (norm, lang)))
    cands.append(helper['tv'].get(norm))
    for rec in cands:
        if isinstance(rec, dict) and rec.get('plot'):
            return rec
    return None


def _tmdb_show_info_labels(rec, show):
    """ListItem info labels for a series folder (same fields as movie items)."""
    labels = {}
    if not show:
        return labels
    labels['mediatype'] = 'tvshow'
    labels['tvshowtitle'] = show
    if not rec:
        return labels
    if rec.get('plot'):
        labels['plot'] = rec['plot']
    if rec.get('rating'):
        try:
            labels['rating'] = round(float(rec['rating']), 1)
        except Exception:
            pass
    if rec.get('year'):
        try:
            labels['year'] = int(rec['year'])
        except Exception:
            pass
    if rec.get('premiered'):
        labels['premiered'] = rec['premiered']
    if rec.get('genre'):
        labels['genre'] = rec['genre']
    if rec.get('studio'):
        labels['studio'] = rec['studio']
    if rec.get('duration'):
        try:
            labels['duration'] = int(rec['duration'])
        except Exception:
            pass
    if rec.get('tagline'):
        labels['tagline'] = rec['tagline']
    return labels


def _tmdb_prefetch_shows(show_items, lang, budget=None):
    """Synchronous prefetch of show-level TMDB info for the series folders
    about to be displayed (bounded time budget). show_items: [(key, name,
    image, sid)]; the rest is filled by the background worker."""
    if not show_items:
        return 0
    if budget is None:
        budget = _TMDB_PREFETCH_BUDGET
    lang = lang or 'en-US'
    cache = _tmdb_cache_load()
    helper = _tmdb_helper_index()
    tasks = []
    seen = set()
    for item in show_items:
        try:
            _key, _sname, _image, _sid = item
        except Exception:
            continue
        sid = str(_sid or '').strip()
        if sid.isdigit():
            key = 'tmdb|%s|%s' % (sid, lang)
            if key in seen:
                continue
            seen.add(key)
            if isinstance(cache.get(key), dict) and cache[key].get('plot'):
                continue
            rec = helper['tv_by_id'].get(int(sid))
            if rec and rec.get('plot') and rec.get('lang') == lang:
                continue
            if _tmdb_fresh_err(cache, [key]):
                continue
            tasks.append({'t': 'tv_show', 'tid': int(sid), 'key': key, 'keys': [key], 'lang': lang})
        else:
            key = 't|%s|%s' % (_tmdb_norm(_sname), lang)
            if key in seen:
                continue
            seen.add(key)
            if isinstance(cache.get(key), dict):
                if cache[key].get('tmdb_id'):
                    continue
                try:
                    if cache[key].get('err') and time.time() - float(cache[key].get('err') or 0) < _TMDB_ERR_TTL:
                        continue
                except Exception:
                    pass
            if helper['tv'].get(_tmdb_norm(_sname)):
                continue
            tasks.append({'t': 'resolve_show', 'show': _sname, 'key': key, 'keys': [key], 'lang': lang})
    if not tasks:
        return 0
    _ok, n_new = _tmdb_run_tasks(tasks, lang, cache, budget=budget, batch_size=16)
    return n_new


def _tmdb_job_channels(job):
    try:
        chList = _dedupe_channels(LoadM3u(job.get('url') or '', 0) or [])
    except Exception:
        chList = []
    group = job.get('group', -1)
    try:
        group = int(group)
    except Exception:
        group = -1
    if group >= 0 and chList:
        grouped = []
        gpos = {}
        try:
            mg = makeGroups
        except Exception:
            mg = True
        if mg:
            for ch in chList:
                gk = ch.get('group_title', ch.get('display_name', ''))
                p = gpos.get(gk)
                if p is not None:
                    grouped[p].append(ch)
                    continue
                gpos[gk] = len(grouped)
                grouped.append([ch])
        else:
            grouped = [[c] for c in chList]
        if 0 <= group < len(grouped):
            rest = []
            for i, g in enumerate(grouped):
                if i != group:
                    rest.extend(g)
            chList = grouped[group] + rest
    show = job.get('show') or ''
    if show:
        # series view (mode 11/12): only this series' episodes
        sgroup = job.get('sgroup') or ''
        chList = [c for c in chList if _show_key(c) == show
                  and (not sgroup or (c.get('group_title') or c.get('display_name') or '') == sgroup)]
    return [c for c in chList if IsVodChannel(c)]


def _tmdb_run_job(job):
    kind = job.get('kind') or 'movie'
    lang = job.get('lang') or 'en-US'
    if kind not in ('movie', 'tv'):
        return True, 0
    channels = _tmdb_job_channels(job)
    cache = _tmdb_cache_load()
    helper = _tmdb_helper_index()
    stop = lambda: _tmdb_job_superseded(job)
    n_total = 0
    _tmdb_worker_hb()
    if stop():
        return False, n_total
    if kind == 'tv' and job.get('shows_only'):
        # Series folders list: only the show-level records (plot, genre,
        # first aired, network, runtime, rating, year) - no episode fetching.
        tasks = []
        seen = set()
        plain = []
        for ch in channels:
            sid = (ch.get('tvg_tmdbid') or '').strip()
            if not sid.isdigit():
                plain.append(ch)
                continue
            key = 'tmdb|%s|%s' % (sid, lang)
            if key in seen:
                continue
            seen.add(key)
            if isinstance(cache.get(key), dict) and cache[key].get('plot'):
                continue
            if _tmdb_fresh_err(cache, [key]):
                continue
            tasks.append({'t': 'tv_show', 'tid': int(sid), 'key': key, 'keys': [key], 'lang': lang})
        if plain:
            tasks += _tmdb_show_resolve_tasks(plain, lang, cache)
        if tasks:
            ok, n_new = _tmdb_run_tasks(tasks, lang, cache, stop_check=stop,
                                        on_batch=_tmdb_worker_hb, batch_size=20)
            n_total += n_new
            if not ok:
                return False, n_total
        if n_total:
            xbmc.log('[{0}] TMDB pairing: {1} new entries cached (kind=tv, shows only, lang={2})'.format(
                AddonID, n_total, lang), 2)
        return True, n_total
    if kind == 'tv':
        tasks = _tmdb_show_resolve_tasks(channels, lang, cache)
        if tasks:
            ok, n_new = _tmdb_run_tasks(tasks, lang, cache, stop_check=stop,
                                        on_batch=_tmdb_worker_hb, batch_size=20)
            n_total += n_new
            if not ok:
                return False, n_total
        tasks = _tmdb_season_tasks(channels, lang, cache)
        if tasks:
            ok, n_new = _tmdb_run_tasks(tasks, lang, cache, stop_check=stop,
                                        on_batch=_tmdb_worker_hb, batch_size=12)
            n_total += n_new
            if not ok:
                return False, n_total
        n_total += _tmdb_copy_resolved_episodes(channels, lang, cache)
        _tmdb_worker_hb()
        if stop():
            return False, n_total
    tasks = []
    seen = set()
    cache = _tmdb_cache_load()
    helper = _tmdb_helper_index()
    for i, ch in enumerate(channels):
        if i % 50 == 0:
            _tmdb_worker_hb()
            if stop():
                return False, n_total
        task = _tmdb_channel_task(ch, kind, lang, cache, helper)
        if not task:
            continue
        sig = task.get('key') or (
            task.get('t'), task.get('tid'), task.get('title'),
            task.get('show'), task.get('season'), task.get('episode'))
        if sig in seen:
            continue
        seen.add(sig)
        task['lang'] = lang
        tasks.append(task)
    if tasks:
        ok, n_new = _tmdb_run_tasks(tasks, lang, cache, stop_check=stop,
                                    on_batch=_tmdb_worker_hb, batch_size=20)
        n_total += n_new
        if not ok:
            return False, n_total
    if n_total:
        xbmc.log('[{0}] TMDB pairing: {1} new entries cached (kind={2}, lang={3})'.format(
            AddonID, n_total, kind, lang), 2)
    return True, n_total


def _tmdb_autorefresh():
    try:
        folder = xbmc.getInfoLabel('Container.FolderPath') or ''
        if folder.startswith('plugin://{0}'.format(AddonID)) and xbmc.getCondVisibility('System.IdleTime(5)'):
            home = xbmcgui.Window(10000)
            key = 'playlistbee.autorefresh.{0}'.format(
                hashlib.md5(folder.encode('utf-8')).hexdigest()[:12])
            last = home.getProperty(key) or ''
            if not last or time.time() - float(last) > 60:
                home.setProperty(key, str(time.time()))
                xbmc.executebuiltin('Container.Refresh()')
    except Exception:
        pass


def _tmdb_worker():
    """Background worker (mode=92): one process handles jobs sequentially,
    picks the newest request first and preempts the current job when a newer
    list/group request arrives. Each job scans the whole list, with the
    currently opened group's items first."""
    if not _tmdb_worker_claim():
        return
    xbmc.log('[{0}] TMDB worker started'.format(AddonID), 1)
    try:
        while True:
            job = _tmdb_pick_job()
            if not job:
                break
            _tmdb_worker_hb()
            try:
                done, n_total = _tmdb_run_job(job)
            except Exception as ex:
                xbmc.log('[{0}] TMDB job failed: {1}'.format(AddonID, ex), 3)
                done, n_total = True, 0
            if done:
                _tmdb_job_remove(job)
                if n_total:
                    _tmdb_autorefresh()
            elif not _tmdb_job_superseded(job):
                break
        try:
            cache = _tmdb_cache_load()
            _tmdb_cache_prune(cache)
            _tmdb_cache_save(cache)
        except Exception:
            pass
    except Exception as ex:
        xbmc.log('[{0}] TMDB worker failed: {1}'.format(AddonID, ex), 3)
    finally:
        try:
            os.unlink(_TMDB_WORKER_LOCK)
        except Exception:
            pass
        try:
            os.unlink(_TMDB_WORKER_HB)
        except Exception:
            pass
        try:
            if _tmdb_jobs_read():
                xbmc.executebuiltin('RunPlugin({0}?mode=92)'.format(sys.argv[0]))
        except Exception:
            pass


def _list_has_groups(chList):
    """True if at least one channel has a non-empty group-title.

    Some country playlists (e.g. Bulgaria, Hungary, Denmark, Finland,
    Macedonia, Norway) carry no group-title at all; their channels must be
    listed directly, with EPG and the TriPanel layout, exactly like a group
    that is already opened.
    """
    for c in chList or []:
        if (c.get('group_title') or '').strip():
            return True
    return False


def IsVodChannel(channel):
    u = (channel.get("url") or "").lower()
    path = u.split('?')[0]
    if (channel.get("tvg_type") or "").lower() in ('movie', 'series'):
        return True
    if '/movie/' in u or '/series/' in u or '/vod/' in path or '/movie.' in path \
            or re.search(r'/play/(movie|series)\.php', u) \
            or re.search(r'[?&]type=(movie|series)\b', u) \
            or re.search(r'stream=\d+\.(mkv|mp4|avi|m4v|mov|wmv|webm|mpg|mpeg|flv)\b', u) \
            or path.endswith(_VOD_EXT):
        return True
    if '/live/' in path:
        return False
    if _VOD_GROUP_RE.search(channel.get("group_title") or ""):
        return True
    # by name: episode (S01E02, 2x03) or a year at the end, e.g.
    # "The Matrix (1999)", "Causeway - 2022", "Title.2021.WEBRip.x264"
    dn = CleanName(channel.get("display_name") or "")
    return bool(_SE_RE.search(dn) or re.search(r'[\s\-\(\.](?:19|20)\d{2}\)?(?:[\s\.\-].*)?$', dn))


def _dedupe_channels(chList):
    """Un singur rand per post TV.

    Lista IPTV are mai multe locatii pentru acelasi canal (acelasi nume, grup
    diferit doar prin URL). Pastram prima intrare pentru afisare; failover-ul
    le gaseste in continuare pe toate in lista bruta (LoadM3u).
    """
    seen = set()
    out = []
    for channel in chList or []:
        if IsVodChannel(channel):
            out.append(channel)
            continue
        key = (_norm_channel_name(channel.get("display_name", "")),
               (channel.get("group_title") or "").strip().lower())
        if key[0] and key in seen:
            continue
        seen.add(key)
        out.append(channel)
    return out


def m3uCategory(url, logos, epg, cache, mode, gListIndex=-1, show_filter=None, show_group='', season_filter=None):
    meta = None

    chList = _dedupe_channels(LoadM3u(url, cache))
    tmdb_kind = _tmdb_list_kind(url, globals().get('name') or '') if mode in (2, 10, 11, 12) else None
    if tmdb_kind is None and mode in (2, 10):
        # lista noua (nume/URL necunoscut): tipul se recunoaste dupa continut,
        # ca setContent sa dea toate view-urile de video si sinopsisul TMDB
        tmdb_kind = _tmdb_kind_from_channels(chList)
    elif tmdb_kind is None and mode in (11, 12):
        tmdb_kind = 'tv'
    tmdb_lang = _tmdb_list_lang(globals().get('name') or '', url, tmdb_kind) if tmdb_kind else ''
    if season_filter not in (None, ''):
        try:
            season_filter = int(season_filter)
        except (TypeError, ValueError):
            season_filter = None
    else:
        season_filter = None
    if show_filter:
        chList = [c for c in chList if _show_key(c) == show_filter
                  and (not show_group or c.get('group_title', c.get('display_name')) == show_group)]
        if season_filter is not None:
            chList = [c for c in chList if _episode_season(c) == season_filter]
    _flat = bool(show_filter)
    _set_type = 'episodes' if show_filter else None
    if show_filter and season_filter is None and mode == 11:
        # serialul: un folder per sezon, episoadele se deschid inauntru (mode 12)
        _seasons = {}
        _plain_eps = []
        for _c in chList:
            _ss = _episode_season(_c)
            if _ss is None:
                _plain_eps.append(_c)
            else:
                _seasons.setdefault(_ss, []).append(_c)
        if len(_seasons) > 1:
            # mai multe sezoane: foldere; un singur sezon: direct episoadele
            _image = next((c.get('tvg_logo') for c in chList if c.get('tvg_logo')), '')
            _sid = next(((c.get('tvg_tmdbid') or '').strip() for c in chList if (c.get('tvg_tmdbid') or '').strip()), '')
            _srec = _tmdb_show_record(show_filter, _sid, tmdb_lang or 'en-US')
            _slang = tmdb_lang or 'en-US'
            for _ss in sorted(_seasons):
                # season info (overview, air date, network, genre) so the
                # TriPanel info panel is filled for season folders too
                try:
                    _sdet = _tmdb_season_detail(_sid, _ss, _slang, _srec) if _sid.isdigit() else None
                except Exception:
                    _sdet = None
                _sinfo = _tmdb_season_info_labels(_srec, _sdet, show_filter, _ss)
                AddDir('Sezonul {0}'.format(_ss), url, 12, iconimage=_image or '', cacheMin=cache,
                       show=show_filter, sgroup=show_group, season=str(_ss),
                       label2='{0} episoade'.format(len(_seasons[_ss])), isFolder=True,
                       plot=_sinfo.get('plot', ''),
                       fanart=((_srec or {}).get('backdrop') or ''),
                       info=_sinfo, props={'TotalEpisodes': str(len(_seasons[_ss]))},
                       tmdbid=_sid, dbtype='season' if _sid else '')
            chList = _plain_eps
            _set_type = 'seasons'
    if show_filter and (season_filter is not None or mode == 11):
        # o singura cerere pentru tot sezonul: fiecare episod primeste descrierea lui
        _tid = next(((c.get('tvg_tmdbid') or '').strip() for c in chList if (c.get('tvg_tmdbid') or '').strip()), '')
        _ss = season_filter
        if _ss is None:
            _all = {_episode_season(c) for c in chList} - {None}
            _ss = _all.pop() if len(_all) == 1 else None
        if _tid and _ss is not None:
            try:
                _tmdb_prefetch_season(_tmdb_cache_load(), _tid, _ss, tmdb_lang or 'en-US')
            except Exception:
                pass
            # Auto-trigger series recap trailer (one time only)
            # La sezonul 1: nimic se întâmplă
            # La sezonul > 1: trailerul recap se pornește o singură dată la primul acces la sezonul 2+
            if tmdb_kind == 'tv' and _ss is not None:
                if _ss == 1:
                    # Sezonul 1: niciun trailer automată
                    pass
                else:
                    # Sezonul N > 1: trailer recap, o singură dată la primul acces la sezonul 2+
                    prop_key = 'plugin.video.playlistbee.trailer_shown.{0}'.format(_tid)
                    try:
                        prop_val = xbmc.getInfoLabel('Window.Property({0})'.format(prop_key))
                    except Exception:
                        prop_val = ''
                    if not prop_val or prop_val == '':
                        try:
                            xbmc.executebuiltin('RunPlugin({0}?mode=93&tmdbid={1}&dbtype=tv&season=&episode=)'.format(sys.argv[0], _tid))
                            xbmc.setInfoLabel('Window.Property({0})'.format(prop_key), 'true')
                        except Exception:
                            pass
    if tmdb_kind == 'tv' and not show_filter and (not makeGroups or gListIndex > -1):
        # seriale: un folder per serial, episoadele se deschid inauntru (mode 11)
        if makeGroups and gListIndex > -1:
            _titles = []
            for _c in chList:
                _g = _c.get('group_title', _c.get('display_name'))
                if _g not in _titles:
                    _titles.append(_g)
            _gctx = _titles[gListIndex] if 0 <= gListIndex < len(_titles) else ''
            _view = [c for c in chList if c.get('group_title', c.get('display_name')) == _gctx]
        else:
            _gctx = ''
            _view = chList
        _shows = {}
        _plain = []
        for _c in _view:
            _sname, _ss, _ee = _tmdb_parse_episode(_c.get('display_name') or '')
            if IsVodChannel(_c) and _ss is not None and _ee is not None:
                _shows.setdefault(_show_key(_c), []).append(_c)
            else:
                _plain.append(_c)
        _show_items = []
        for _key in sorted(_shows):
            _eps = _shows[_key]
            _sname = _tmdb_show_display_name(_eps[0].get('display_name') or '') or _tmdb_parse_episode(_eps[0].get('display_name') or '')[0] or _key
            _image = next((c.get('tvg_logo') for c in _eps if c.get('tvg_logo')), '')
            _id_counts = {}
            for _c in _eps:
                _v = (_c.get('tvg_tmdbid') or '').strip()
                if _v:
                    _id_counts[_v] = _id_counts.get(_v, 0) + 1
            _sid = max(_id_counts, key=_id_counts.get) if _id_counts else ''
            _show_items.append((_key, _sname, _image, _sid))
        # Show-level TMDB info (plot, genre, first aired, network, runtime,
        # rating, year) for the series folders about to be shown - the same
        # TriPanel info panel as for movies.
        try:
            _tmdb_prefetch_shows(_show_items, tmdb_lang or 'en-US')
        except Exception as ex:
            xbmc.log('[{0}] TMDB show prefetch failed: {1}'.format(AddonID, ex), 3)
        for _key, _sname, _image, _sid in _show_items:
            _srec = _tmdb_show_record(_sname, _sid, tmdb_lang or 'en-US')
            _sinfo = _tmdb_show_info_labels(_srec, _sname)
            _sid = _sid or str((_srec or {}).get('tmdb_id') or '')
            AddDir(_sname, url, 11, iconimage=_image or '', cacheMin=cache, show=_key, sgroup=_gctx,
                   label2='{0} episoade'.format(len(_shows[_key])), isFolder=True,
                   plot=_sinfo.get('plot', ''), fanart=((_srec or {}).get('backdrop') or ''),
                   info=_sinfo, tmdbid=_sid, dbtype='tvshow' if _sid else '')
        chList = _plain
        _flat = True
        _set_type = 'tvshows'
    if tmdb_kind:
        # Movies/TV containers unlock the content-gated views (e.g. the
        # TriPanel, view 55, whose list is only visible for
        # movies/tvshows/episodes content).
        try:
            if tmdb_kind == 'movie':
                xbmcplugin.setContent(int(sys.argv[1]), 'movies')
            elif _set_type:
                xbmcplugin.setContent(int(sys.argv[1]), _set_type)
            elif gListIndex > -1 or not makeGroups:
                xbmcplugin.setContent(int(sys.argv[1]), 'episodes')
            else:
                xbmcplugin.setContent(int(sys.argv[1]), 'tvshows')
        except Exception:
            pass
    fastEpg = None
    # EPG doar pentru canalele TV si doar pentru tarile bifate in Setari:
    # nicio tara bifata = fara EPG; una/mai multe bifate = se descarca doar acelea.
    # Listele pur VOD (filme/seriale) nu il ating deloc.
    _live_only = [c for c in chList if not IsVodChannel(c)] if (mode == 2 or mode == 10) else []
    # Lista fara niciun group-title (ex. Bulgaria, Hungary): se afiseaza direct
    # canalele, deci se comporta ca o lista "fara grupuri" - EPG + TriPanel.
    _no_groups = bool(_live_only) and not _list_has_groups(_live_only)
    if _no_groups:
        _flat = True
    if _epg_enabled() and (mode == 2 or mode == 10) and _live_only:
        # the EPG is not needed at group level; it is loaded only when channels are shown
        if not makeGroups or _flat or mode == 10:
            list_name = globals().get('name') or ''  # list name from the plugin parameters
            list_label = CleanName(list_name).strip('[]') if mode == 2 else ''
            _epg_ccs = _epg_countries()
            _list_cc = _list_country(list_label or list_name, url)
            if _list_cc:
                # only the list's own country: right programmes, right language
                _wanted = _list_cc if isinstance(_list_cc, (tuple, list, set)) else (_list_cc,)
                _epg_ccs = [cc for cc in _epg_ccs if cc in _wanted]
                if not _epg_ccs:
                    xbmc.log("[{0}] Fast EPG: list '{1}' is '{2}', not enabled in Settings -> no EPG".format(
                        AddonID, list_label or list_name, _list_cc), 2)
            _epg_urls = [u for cc in _epg_ccs for u in _epg_country_urls(cc)]
            if _epg_urls:
                fastEpg = _epg_for_countries(_epg_urls, _live_only, list_key=url, list_label=list_label)


    groupChannels = []
    group_pos = {}   # group title -> position in groupChannels (O(1) lookup)

    for channel in chList:
        if makeGroups and not _flat:
            gkey = channel.get("group_title", channel["display_name"])
            pos = group_pos.get(gkey)
            if pos is not None:
                groupChannels[pos].append(channel)
                continue
            group_pos[gkey] = len(groupChannels)
        groupChannels.append([channel])

    # Synchronous parallel prefetch for the VOD items about to be shown in
    # this directory, so synopses appear on the first open (bounded budget;
    # the rest of the list is filled by the background worker).
    try:
        if tmdb_kind == 'movie' and mode in (2, 10) and (not makeGroups or gListIndex > -1):
            if makeGroups and gListIndex > -1:
                _disp = groupChannels[gListIndex] if 0 <= gListIndex < len(groupChannels) else []
            else:
                _disp = chList
            _tmdb_prefetch_channels(_disp, 'movie', tmdb_lang or 'en-US')
        elif tmdb_kind == 'tv' and show_filter and _set_type != 'seasons' and chList:
            _tmdb_prefetch_channels(chList, 'tv', tmdb_lang or 'en-US')
    except Exception as ex:
        xbmc.log('[{0}] TMDB prefetch failed: {1}'.format(AddonID, ex), 3)

    for idx, channels in enumerate(groupChannels):
        if gListIndex > -1 and gListIndex != idx:
            continue
        isGroupChannel = gListIndex < 0 and len(channels) > 1
        chs = [channels[0]] if isGroupChannel else channels
        if tmdb_kind is None and not isGroupChannel:
            # Live channels: build the 2:3 logo posters in parallel first, so
            # the loop below only picks up cached files.
            _prefetch_live_logos(chs)

        for channel in chs:
            _raw_name = common.GetEncodeString(channel["display_name"]) if not isGroupChannel else common.GetEncodeString(channel.get("group_title", channel["display_name"]))
            if tmdb_kind and not isGroupChannel and IsVodChannel(channel):
                try:
                    name = _tmdb_display_name(_raw_name, tmdb_kind)
                except Exception:
                    name = _raw_name
            else:
                name = _raw_name
            plot = "" if meta is None else meta[channel["group_title"]]["overview"] if channel["group_title"] in meta else ""
            fanart = "" if meta is None else meta[channel["group_title"]]["fanarts"][0] if (channel["group_title"] in meta and len(meta[channel["group_title"]]["fanarts"]) > 0) else ""

            if isGroupChannel:
                name = '{0}'.format(name)
                try:
                    image = channel['tvg_logo'] if meta is None else meta[channel["group_title"]]["poster"] if channel["group_title"] in meta else channel['tvg_logo']
                except KeyError:
                    image = "DefaultTVShows.png"
                AddDir(name, url, 10, epg=epg, index=idx, iconimage=image, cacheMin=cache, plot=plot, fanart=fanart)
            else:
                chUrl = common.GetEncodeString(channel["url"])
                image = channel.get("tvg_logo", channel.get("logo", ""))

                epg_label2 = ''
                now_next = None
                if fastEpg is not None and fastEpg.ok:
                    epg_icon, now_next = fastEpg.get_schedule(channel["display_name"], _EPG_SCHEDULE_MAX)
                    if image == "" and epg_icon:
                        image = epg_icon
                    if now_next:
                        # EPG in the info panel (ListItem.Plot): the current
                        # programme and the next one (2 lines each: time,
                        # title), then the rest of the day's schedule (grey
                        # time + title). A compact "Now" also goes to Label2
                        # for the list views that show it. The channel name
                        # itself stays clean.
                        _lines = []
                        for n, (start, stop, title) in enumerate(now_next):
                            title = title.replace('&quot;', '`').replace('&amp;', ' & ').strip()
                            ebgn = time.strftime('%H:%M', time.localtime(start))
                            eend = time.strftime('%H:%M', time.localtime(stop))
                            stmp = '%s–%s' % (ebgn, eend)
                            # Same colours as the Bee TV widget EPG
                            # (StreamsPro): Acum darkorange, Urmeaza gold.
                            if n == 0:
                                _lines.append('[COLOR darkorange]Now  %s[/COLOR]\n%s' % (stmp, title))
                            elif n == 1:
                                _lines.append('[COLOR gold]Next  %s[/COLOR]\n%s' % (stmp, title))
                            else:
                                _lines.append('[COLOR grey]%s[/COLOR]  %s' % (stmp, title))
                        plot = '\n'.join(_lines) + ('\n' + plot if plot else '')
                        _s0, _e0, _t0 = now_next[0]
                        _t0 = _t0.replace('&quot;', '`').replace('&amp;', ' & ')
                        epg_label2 = 'Now: %s  %s' % (time.strftime('%H:%M', time.localtime(_s0)), _t0[:42].rstrip())

                if logos is not None and logos != '' and image != "" and not image.startswith('http'):
                    image = logos + image
                tmdb_info = None
                tmdb_id = ''
                tmdb_dbtype = ''
                tmdb_season = ''
                tmdb_episode = ''
                tmdb_attr = (channel.get('tvg_tmdbid') or '').strip()
                if tmdb_attr.isdigit() and tmdb_kind in ('movie', 'tv') and IsVodChannel(channel):
                    # ID TMDB explicit in lista: se foloseste direct (UniqueID),
                    # fara cautare - TMDbHelper il citeste ca UniqueId(tmdb)
                    tmdb_id = tmdb_attr
                    tmdb_info = {}
                    if tmdb_kind == 'movie':
                        tmdb_dbtype = 'movie'
                        tmdb_info['mediatype'] = 'movie'
                        _tmdb_title, _tmdb_year = _tmdb_parse_movie(channel.get('display_name') or '')
                        if _tmdb_year:
                            tmdb_info['year'] = _tmdb_year
                    else:
                        _show, _season, _episode = _tmdb_parse_episode(channel.get('display_name') or '')
                        _season = _season if _season is not None else (channel.get('tvg_season') or None)
                        _episode = _episode if _episode is not None else (channel.get('tvg_episode') or None)
                        if _season is not None and _episode is not None:
                            tmdb_dbtype = 'episode'
                            tmdb_season = str(_season)
                            tmdb_episode = str(_episode)
                            tmdb_info['mediatype'] = 'episode'
                            tmdb_info['season'] = int(_season)
                            tmdb_info['episode'] = int(_episode)
                        else:
                            tmdb_dbtype = 'tvshow'
                            tmdb_info['mediatype'] = 'tvshow'
                        if _show:
                            tmdb_info['tvshowtitle'] = _tmdb_parse_movie(_show)[0]
                    _rec = _tmdb_lookup(channel, tmdb_kind, tmdb_lang) or {}
                    if str(_rec.get('tmdb_id') or '') == tmdb_id:
                        tmdb_info.update(_tmdb_info_labels(_rec, tmdb_kind, channel))
                        if not fanart and _rec.get('backdrop'):
                            fanart = _rec['backdrop']
                if tmdb_kind and IsVodChannel(channel) and not tmdb_id:
                    rec = _tmdb_lookup(channel, tmdb_kind, tmdb_lang)
                    if rec:
                        tmdb_info = _tmdb_info_labels(rec, tmdb_kind, channel)
                        tmdb_id = str(rec.get('tmdb_id') or '')
                        if tmdb_kind == 'movie':
                            tmdb_dbtype = 'movie'
                        else:
                            _show, _season, _episode = _tmdb_parse_episode(channel.get('display_name') or '')
                            if _season is not None and _episode is not None:
                                tmdb_dbtype = 'episode'
                                tmdb_season = str(_season)
                                tmdb_episode = str(_episode)
                            else:
                                tmdb_dbtype = 'tvshow'
                        if tmdb_info.get('plot') and not now_next:
                            plot = tmdb_info['plot']
                        if not fanart and rec.get('backdrop'):
                            fanart = rec['backdrop']
                        if tmdb_info.get('rating') and not epg_label2:
                            epg_label2 = 'TMDB %.1f' % tmdb_info['rating']
                if tmdb_kind is None and not tmdb_info:
                    # Live channel: the list group is shown as "Network" in
                    # the TriPanel info panel (above the EPG schedule).
                    _grp = (channel.get('group_title') or '').strip()
                    if _grp and _grp.lower() != (channel.get('display_name') or '').strip().lower():
                        tmdb_info = {'studio': _grp}
                # Live channel only: 2:3 poster made from the channel logo, so
                # the whole logo fits the tall frame of any skin. Row icons and
                # thumbs keep the original logo; movie/series lists untouched.
                _poster_fit = _live_logo_poster(image) if (tmdb_kind is None and not IsVodChannel(channel)) else ''
                AddDir(name, chUrl, 3, image, epg=epg, index=-1, isFolder=False, IsPlayable=True, plot=plot, fanart=fanart, listurl=url, label2=epg_label2, info=tmdb_info,
                       tmdbid=tmdb_id, tmdbquery=(channel.get('display_name') or '') if tmdb_kind else '',
                       dbtype=tmdb_dbtype, season=tmdb_season, episode=tmdb_episode, poster=_poster_fit)


    _live_view = (mode == 10 or (mode == 2 and (not makeGroups or _flat))) and tmdb_kind is None and bool(_live_only)
    if _live_view:
        # Live TV (IPTV) gets the same TriPanel layout as movies: channels
        # list on the left, channel logo in the middle, EPG on the right.
        # 'episodes' content is what makes the skin's TriPanel show the
        # label-only rows and read the EPG from ListItem.Plot.
        try:
            xbmcplugin.setContent(int(sys.argv[1]), 'episodes')
        except Exception:
            pass
    if tmdb_kind or _live_view:
        # Default view for Movies/ShowTV/live channels: TriPanel (55). The
        # skin onload in MyVideoNav guarantees it after a skin reload;
        # this makes it apply on the very next directory open. Daca folderul
        # are deja un view salvat in Kodi (inclusiv cel ales de utilizator),
        # nu fortam nimic - altfel alegerea s-ar pierde la fiecare redeschidere.
        try:
            _folder = (sys.argv[0] or '') + (sys.argv[2] if len(sys.argv) > 2 else '')
            if _view_mode_saved(_folder) is None:
                xbmc.executebuiltin('Container.SetViewMode(55)')
        except Exception:
            pass
    if tmdb_kind:
        if mode in (2, 10):
            if tmdb_kind == 'tv' and not show_filter:
                # series folders list: only show-level info (plot, genre, ...)
                _tmdb_start_background(tmdb_kind, url, tmdb_lang, gListIndex if mode == 10 else -1, shows_only=True)
            else:
                _tmdb_start_background(tmdb_kind, url, tmdb_lang, gListIndex if mode == 10 else -1)
        elif mode in (11, 12):
            # inside a series: only this series' seasons/episodes
            _tmdb_start_background(tmdb_kind, url, tmdb_lang, -1, soft=True,
                                   show=show_filter or '', sgroup=show_group or '')


def DismissPlaybackError(seconds=12):
    """Burst-close Kodi's "Playback failed" box around a drop/error episode, so the
    user never has to press OK. Short-lived thread tied to failure callbacks only:
    polling GUI APIs for a whole playback risks hanging Kodi shutdown, bursts do not."""
    def _run():
        mon = xbmc.Monitor()
        logged = False
        end = time.time() + seconds
        while time.time() < end and not mon.abortRequested():
            try:
                if mon.abortRequested():
                    break
                if xbmc.getCondVisibility('System.HasModalDialog') or xbmc.getCondVisibility('Window.IsVisible(10140)'):
                    if not logged:
                        xbmc.log("[{0}] Inchid automat dialogul de eroare Kodi (fara OK manual).".format(AddonID), 2)
                        logged = True
                    if mon.abortRequested():
                        break
                    xbmc.executebuiltin('Dialog.Close(all,true)')
                    xbmc.sleep(50)
                    if not mon.abortRequested() and xbmc.getCondVisibility('System.HasModalDialog'):
                        xbmc.executebuiltin('Action(Select)')   # press the focused OK button ourselves
                else:
                    logged = False
            except Exception:
                pass
            if mon.waitForAbort(0.25):
                break
    threading.Thread(target=_run, daemon=True).start()


def _stream_watcher_active():
    """Intotdeauna False: playlistbee isi gestioneaza SINGUR reconectarea si
    failoverul pe cele 3 surse ale aceluiasi canal (StreamMonitor).
    StreamWatcher exclude explicit plugin.video.playlistbee, deci nu mai exista
    doi reconectori care sa se calce peste picioare."""
    return False


def _stream_watcher_active_legacy():
    """Pastra doar ca referinta: conduita veche de predare catre StreamWatcher."""
    try:
        if not xbmc.getCondVisibility('System.AddonIsEnabled(script.stream.watcher)'):
            return False
        if not xbmc.getCondVisibility('System.AddonIsEnabled(plugin.video.themoviedb.helper)'):
            return False
        watcher = xbmcaddon.Addon('script.stream.watcher')
        if (watcher.getSetting('enabled') or 'true').strip().lower() != 'true':
            return False
        mode = (watcher.getSetting('monitor_mode') or '0').strip()
        listed = []
        for i in range(0, 11):
            raw = watcher.getSetting(
                'monitored_plugins' if i == 0 else 'monitored_plugin_{0}'.format(i)) or ''
            listed += [t.strip('"\' ').lower() for t in re.split(r'[\s,;|]+', raw) if t.strip()]
        matched = any(entry in ('plugin.video.playlistbee', 'playlistbee') for entry in listed)
        if mode == '0':
            return True
        if mode == '1':
            return matched
        if mode == '2':
            return not matched
        if mode in ('3', '4'):
            return False   # doar fluxuri directe / doar PVR
        low = mode.lower()  # valoarea poate veni ca text, nu ca indice
        if 'pvr' in low or 'direct' in low:
            return False
        if 'mai pu' in low or 'except' in low:
            return not matched
        if 'numai plugin' in low or 'doar plugin' in low or 'din lista' in low:
            return matched
        return True
    except Exception:
        return True


def _plugin_replay_url(plugin_url, skipurl='', addr_try=0, moves=0):
    """URL-ul pluginului cu starea reconectarii in parametri (persista intre procese)."""
    try:
        parts = urllib.parse.urlsplit(plugin_url)
        query = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
        query.pop('skipurl', None)
        if skipurl:
            query['skipurl'] = skipurl
        query['addr_try'] = str(int(addr_try))
        query['moves'] = str(int(moves))
        query['reconn'] = '1'
        return urllib.parse.urlunsplit(
            (parts.scheme, parts.netloc, parts.path,
             urllib.parse.urlencode(query), parts.fragment))
    except Exception:
        return ''


def _self_plugin_url():
    """URL-ul cu care a fost pornit pluginul acum (pentru replay)."""
    try:
        return sys.argv[0] + (sys.argv[2] or '')
    except Exception:
        return ''


class StreamMonitor(xbmc.Player):
    """Restarts the stream when it drops (error / unexpected end).
    A manual Stop never triggers a reconnect, and a finished movie is not replayed."""

    STABLE_SECONDS = 60      # after this much stable playback the retry counter is reset
    FAILOVER_MOVES = 2       # cate mutari pe alta locatie se fac (lista are de obicei 3 locatii)

    def __init__(self, url, name, iconimage, candidates=None, plugin_url='',
                 origin_url='', addr_try=0, moves=0):
        super(StreamMonitor, self).__init__()
        self.stream_url = url
        self.stream_name = name
        self.stream_icon = iconimage
        # In lista acelasi canal TV are mai multe locatii: dupa maxim 3
        # incercari pe aceeasi adresa trecem la urmatoarea.
        self.candidates = [u for u in (candidates or []) if u and u != url]
        self.tried = set([url])
        self.plugin_url = plugin_url      # invocarea pluginului, pentru replay
        self.origin_url = origin_url or url  # adresa din lista (fara redirect)
        self.addr_try = addr_try          # incercari pe adresa curenta (din URL)
        self.moves = moves               # mutari pe alta locatie (din URL)
        self.is_running = True
        self.retry_count = 0
        self.max_retries = 3
        self.vod_done = False     # set when a movie/episode was watched to the end
        self.last_pos = 0         # last known position (VOD), used to resume after a drop
        self.last_total = 0       # last known duration (VOD)
        self.is_vod = False
        self.started_at = time.time()
        self.dropped = False         # the stream dropped (set by the Kodi callbacks)
        self.user_stopped = False    # the user pressed Stop
        self.reconnecting = False    # a reconnect attempt is in progress
        self.last_attempt = 0
        self.token = ''              # identifies the playback this monitor belongs to
        self.av_started = 0          # when the picture really started (0 = not yet)
        self.attempt_started = 0

    def is_current(self):
        # Only the newest playback may reconnect. An older monitor (previous channel) must never
        # restart its old stream: two monitors fighting each other made the server refuse both.
        try:
            cur = xbmcgui.Window(10000).getProperty('playlistbee.monitor')
        except Exception:
            return True
        if self.token and cur and cur != self.token:
            self.is_running = False
            return False
        return True

    def onAVStarted(self):
        self.av_started = time.time()
        self.started_at = time.time()
        self.dropped = False
        self.user_stopped = False

    def onPlayBackEnded(self):
        self.handle_reconnect()

    def onPlayBackError(self):
        self.handle_reconnect()

    def onPlayBackStopped(self):
        if not self.is_current():
            return
        # Kodi also reports "stopped" when the server kicks the client out. A real manual Stop
        # always comes with remote/keyboard/mouse activity a moment before it.
        # (movies/series use the same rule as live TV, so a server kick is reconnected and resumed)
        if xbmc.getGlobalIdleTime() < 3:
            self.user_stopped = True
            return
        self.handle_reconnect()

    def _next_address(self):
        """Urmatoarea locatie a aceluiasi canal care raspunde, sau '' daca nu mai e niciuna."""
        for candidate in self.candidates:
            if candidate in self.tried:
                continue
            self.tried.add(candidate)
            if _probe_stream(candidate):
                return candidate
        return ''

    def _connection_lost(self):
        try:
            xbmcgui.Dialog().notification(AddonName, "Connection lost: {0}".format(self.stream_name),
                                           xbmcgui.NOTIFICATION_ERROR, 6000)
        except Exception:
            pass
        self.is_running = False

    def _reconnect_via_plugin(self):
        """Reia redarea prin URL-ul pluginului: re-rezolvare si token proaspat.

        Dupa 3 incercari pe aceeasi adresa se trece la urmatoarea locatie din
        lista. Starea se transmite prin URL, deci continua si in procesul nou
        pornit de Kodi la replay.
        """
        if not self.plugin_url or self.is_vod:
            return False
        if self.av_started > 0 and time.time() - self.av_started > self.STABLE_SECONDS:
            self.addr_try = 0   # a mers bine o vreme: o noua cadere incepe de la zero
            self.moves = 0
        addr_try = self.addr_try + 1
        moves = self.moves
        skip = ''
        if addr_try > self.max_retries:
            if moves >= self.FAILOVER_MOVES:
                self._connection_lost()
                return True
            moves += 1
            addr_try = 1
            skip = self.origin_url
        # Pastram toate sursele deja incercate (skipurl = 's1||s2...'), altfel
        # la trecerea pe a 3-a sursa s-ar pierde prima sursa exclusa si am
        # putea reveni la ea in loc sa epuizam cele 3 locatii ale canalului.
        try:
            _pq = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.plugin_url).query))
            _skips = [s for s in (_pq.get('skipurl') or '').split('||') if s]
        except Exception:
            _skips = []
        if skip and skip not in _skips:
            _skips.append(skip)
        replay = _plugin_replay_url(self.plugin_url, skipurl='||'.join(_skips),
                                    addr_try=addr_try, moves=moves)
        if not replay:
            return False
        xbmc.log("[{0}] Reconectare prin plugin (incercare {1}, mutare {2}): {3}".format(
            AddonID, addr_try, moves, replay), 2)
        xbmc.Monitor().waitForAbort(2)
        if self.user_stopped or not self.is_running or not self.is_current() or self.isPlaying():
            return True
        self.dropped = True
        self.is_running = False   # procesul nou pornit de Kodi preia controlul
        xbmc.executebuiltin('PlayMedia("{0}")'.format(replay.replace('"', '\\"')))
        return True

    def handle_reconnect(self):
        if not self.is_running or self.user_stopped or not self.is_current():
            return
        if self.reconnecting:
            return
        # A drop/error just happened: Kodi may pop "Playback failed" - close it
        # automatically (short burst) so the user never has to press OK, whichever
        # side (this monitor or Stream Watcher) performs the reconnect.
        DismissPlaybackError(seconds=15)
        # Stream Watcher (global service) owns reconnects when it is installed
        # together with TMDbHelper and monitors playlistbee: it re-resolves the
        # plugin URL (fresh token) and two reconnectors racing made the server
        # refuse both. Otherwise this monitor is independent and does the job.
        if _stream_watcher_active():
            self.dropped = True
            self.is_running = False
            return
        # Something else (e.g. the StreamWatcher service) already restarted playback: do not fight it.
        xbmc.Monitor().waitForAbort(1)
        if self.isPlaying():
            return
        # Independent reconnect through the plugin URL (fresh resolve, next
        # location after 3 tries) - state is carried in the URL between processes.
        if self._reconnect_via_plugin():
            return
        self.dropped = True
        # reset the counter only if the picture really started after the last attempt and played a while
        if self.av_started > self.attempt_started and time.time() - self.av_started > self.STABLE_SECONDS:
            self.retry_count = 0   # it played fine for a while, so this is a new drop
        if self.retry_count >= self.max_retries:
            # adresa nu mai raspunde dupa 3 incercari: trec la alta locatie
            # identica din lista pentru acelasi canal TV
            next_url = self._next_address()
            if not next_url:
                try:
                    xbmcgui.Dialog().notification(AddonName, "Connection lost: {0}".format(self.stream_name),
                                                   xbmcgui.NOTIFICATION_ERROR, 6000)
                except Exception:
                    pass
                return
            xbmc.log("[{0}] Alta adresa pentru {1} dupa {2} incercari: {3}".format(
                AddonID, self.stream_name, self.max_retries, next_url), 2)
            self.stream_url = next_url
            self.retry_count = 0
        self.retry_count += 1
        self.reconnecting = True
        self.last_attempt = time.time()
        self.attempt_started = time.time()
        xbmc.log("Stream stopped unexpectedly. Reconnect attempt ({0}/{1}) for: {2}".format(self.retry_count, self.max_retries, self.stream_name), 2)
        try:
            self._reconnect()
        finally:
            self.reconnecting = False
            self.last_attempt = time.time()

    def _reconnect(self):
        # growing delay between attempts: 2s, 4s, 6s ...
        xbmc.Monitor().waitForAbort(min(3 * self.retry_count, 25))
        if self.vod_done or not self.is_running or self.user_stopped or self.isPlaying() or not self.is_current():
            return
        if self.is_vod and self.last_total > 0 and (self.last_pos >= self.last_total * RECENT_DONE_RATIO or self.last_total - self.last_pos < RECENT_DONE_TAIL):
            self.vod_done = True   # the movie reached its end: nothing to reconnect
            return
        liz = xbmcgui.ListItem(path=self.stream_url)
        liz.setInfo(type='Video', infoLabels={'Title': self.stream_name, 'mediatype': 'video'})
        liz.setContentLookup(False)
        if self.stream_icon:
            try:
                liz.setArt({'thumb': self.stream_icon})
            except Exception:
                liz.setThumbnailImage(self.stream_icon)
        liz.setProperty("IsPlayable", "true")
        self.play(self.stream_url, liz)
        if self.is_vod and self.last_pos > 30:
            # resume a movie/episode from where it dropped
            for _ in range(20):
                if self.isPlaying() and self.getTotalTime() > 0:
                    self.seekTime(float(self.last_pos))
                    break
                xbmc.Monitor().waitForAbort(0.5)


def CleanName(name):
    name = (name or '').split('\n')[0]
    name = re.sub(r'\[/?(B|I|UPPERCASE|LOWERCASE|COLOR[^\]]*)\]', '', name, flags=re.IGNORECASE)
    return name.strip()


def FormatTime(seconds):
    seconds = int(seconds or 0)
    return '{0:02d}:{1:02d}:{2:02d}'.format(seconds // 3600, (seconds % 3600) // 60, seconds % 60)


def IsVod(url, total):
    # live channels (e.g. Xtream /live/) or without duration = live; the rest longer than 5 min = movie/episode
    if '/live/' in (url or '').lower():
        return False
    return total > 300


def SaveRecent(name, url, image, position=0, total=0, kind='live', move_to_top=True):
    recList = ReadList(recentFile) or []
    entry = {
        "name": name,
        "url": url,
        "image": image or "",
        "position": int(position or 0),
        "total": int(total or 0),
        "kind": kind,
        "time": datetime.now().strftime('%Y-%m-%d %H:%M')
    }
    existing = [i for i, r in enumerate(recList) if r.get("url", "").lower() == url.lower()]
    if existing and not move_to_top:
        recList[existing[0]] = entry
    else:
        recList = [r for r in recList if r.get("url", "").lower() != url.lower()]
        recList.insert(0, entry)
    SaveList(recentFile, recList[:RECENT_MAX])


def RemoveRecent(url, refresh=False):
    recList = ReadList(recentFile) or []
    newList = [r for r in recList if r.get("url", "").lower() != (url or "").lower()]
    if len(newList) != len(recList):
        SaveList(recentFile, newList)
    if refresh:
        xbmc.executebuiltin("Container.Refresh()")


def ClearRecent():
    if xbmcgui.Dialog().yesno(AddonName, "Clear the whole Recently watched list?"):
        SaveList(recentFile, [])
        xbmc.executebuiltin("Container.Refresh()")


def ListRecent():
    recList = ReadList(recentFile) or []
    if not recList:
        xbmcgui.Dialog().notification(AddonName, "The Recently watched list is empty", icon, 3000)
    i = 0
    for item in recList:
        if item.get("kind") == "vod" and item.get("total", 0) > 0:
            pct = int(100 * item.get("position", 0) / item["total"])
            info = "{0}% · {1}".format(pct, FormatTime(item.get("position", 0)))
        else:
            info = "Live"
        label = "{0} [COLOR grey]({1})[/COLOR]".format(item.get("name", ""), info)
        plot = "Last watched: {0}".format(item.get("time", ""))
        AddDir(label, item["url"], 81, item.get("image", ""), index=i, isFolder=False, IsPlayable=True, plot=plot)
        i += 1


def PlayRecent(url):
    recList = ReadList(recentFile) or []
    entry = next((r for r in recList if r.get("url", "").lower() == (url or "").lower()), None)
    if entry is None:
        xbmcplugin.setResolvedUrl(int(sys.argv[1]), False, xbmcgui.ListItem())
        return

    resume = 0
    position = entry.get("position", 0)
    if entry.get("kind") == "vod" and position > 30:
        choice = xbmcgui.Dialog().select(entry.get("name", AddonName), ["Resume from {0}".format(FormatTime(position)), "From the beginning"])
        if choice == -1:
            xbmcplugin.setResolvedUrl(int(sys.argv[1]), False, xbmcgui.ListItem())
            return
        resume = position if choice == 0 else 0

    PlayUrl(entry.get("name", ""), entry["url"], entry.get("image") or None, resume=resume)


def TrackPlayback(name, url, iconimage, resume=0, stream_monitor=None):
    player = xbmc.Player()
    kodiMonitor = xbmc.Monitor()

    # wait for playback to start (max ~30 sec)
    for _ in range(60):
        if player.isPlaying():
            break
        if kodiMonitor.waitForAbort(0.5):
            return
    else:
        return

    try:
        playing_file = player.getPlayingFile()
    except Exception:
        return

    clean_name = CleanName(name)

    if resume > 0:
        for _ in range(20):
            try:
                if player.getTotalTime() > 0:
                    player.seekTime(float(resume))
                    break
            except Exception:
                pass
            if kodiMonitor.waitForAbort(0.5):
                break

    position = resume
    total = 0
    try:
        total = player.getTotalTime()
    except Exception:
        pass
    kind = 'vod' if IsVod(url, total) else 'live'
    SaveRecent(clean_name, url, iconimage, position if kind == 'vod' else 0, total, kind)

    seconds = 0
    while not kodiMonitor.abortRequested():
        try:
            if not player.isPlaying() or player.getPlayingFile() != playing_file:
                break
            position = player.getTime()
            t = player.getTotalTime()
            if t > 0:
                total = t
            if stream_monitor is not None:
                stream_monitor.is_vod = IsVod(url, total)
                stream_monitor.last_pos = position
                stream_monitor.last_total = total
        except Exception:
            break

        seconds += 1
        if seconds % RECENT_SAVE_EVERY == 0:
            kind = 'vod' if IsVod(url, total) else 'live'
            SaveRecent(clean_name, url, iconimage, position if kind == 'vod' else 0, total, kind, move_to_top=False)

        if kodiMonitor.waitForAbort(1):
            break

    kind = 'vod' if IsVod(url, total) else 'live'
    if kind == 'vod' and total > 0 and (position >= total * RECENT_DONE_RATIO or total - position < RECENT_DONE_TAIL):
        RemoveRecent(url)  # finished -> removed from the list
        if stream_monitor is not None:
            stream_monitor.vod_done = True   # do not "reconnect" a finished movie
    else:
        SaveRecent(clean_name, url, iconimage, position if kind == 'vod' else 0, total, kind, move_to_top=False)


def _norm_channel_name(s):
    try:
        return CleanName(s or '').lower().strip()
    except Exception:
        return (s or '').lower().strip()


def _probe_stream(u):
    """True when the server actually serves this address (range GET).
    Non-http addresses are left for Kodi to try as before."""
    if not u or not str(u).startswith('http'):
        return True
    try:
        r = requests.get(u, headers={'User-Agent': 'Kodi/21.3', 'Range': 'bytes=0-1023'},
                         timeout=(3, 6), stream=True, allow_redirects=True)
        try:
            ok = r.status_code in (200, 206)
            if ok:
                r.raw.read(1024, decode_content=True)
            return ok
        finally:
            r.close()
    except Exception:
        return False


def _list_base_name(nm):
    """Country base name of a sibling list entry. Index names carry colour
    markup and an optional number ('COLORgold]Romania2[/COLOR' -> 'romania',
    '[COLOR orangered]Romania[/COLOR]' -> 'romania', plain 'Romania3' ->
    'romania'), so the markup must come off before stripping digits -
    otherwise Romania/Romania2/Romania3 never compare equal."""
    s = nm or ''
    if ']' in s:
        s = s.split(']', 1)[1]      # drop the colour tag prefix
    s = s.split('[', 1)[0]          # drop trailing [/COLOR...] markup
    s = re.sub(r'\d+$', '', s.strip()).strip()
    return s.lower()


def _failover_candidates(name, url, listurl=''):
    """Same-channel addresses to try, in order: the selected one first,
    then the other addresses for the same channel in the opened list,
    then the same channel in the sibling lists (same country, identical
    channels, different MACs: Romania -> Romania2/Romania3)."""
    cands = [url]
    if not listurl or not name:
        return cands
    want = _norm_channel_name(name)
    if not want:
        return cands

    def _collect(chlist, max_add):
        added = 0
        for ch in chlist or []:
            if added >= max_add:
                break
            try:
                u = ch.get('url', '')
                if u and u not in cands and _norm_channel_name(ch.get('display_name', '')) == want:
                    cands.append(u)
                    added += 1
            except Exception:
                pass

    try:
        _collect(LoadM3u(listurl, 0), 5)   # selected + up to 5 variants from the opened list
    except Exception:
        pass
    try:
        entries = []
        try:
            entries += GetIndexEntries() or []
        except Exception:
            pass
        try:
            entries += ReadList(playlistsFile) or []
        except Exception:
            pass
        cur = next((e for e in entries if e.get('url') == listurl), None)
        if cur:
            cbase = _list_base_name(cur.get('name', ''))
            if cbase:
                for e in entries:
                    if e is cur:
                        continue
                    if _list_base_name(e.get('name', '')) != cbase:
                        continue
                    try:
                        _collect(LoadM3u(e.get('url', ''), 0), 3)  # up to 3 MACs per sibling list
                    except Exception:
                        continue
    except Exception:
        pass
    return cands[:12]


_VOD_LISTS_MEM = {}
_VOD_KIND_MEM = {}
_VOD_INDEX_TTL_MIN = 60     # cache VOD; dupa upload foloseste Refresh VOD (mode 95)
_VOD_HINT_RE = re.compile(r'(?i)movie|film|serie|serial|show|vod|cinema|4k')
_VOD_DB_PATH = os.path.join(cacheDir, 'vod_index.db')


def _tmdb_vod_cache_path(url):
    return os.path.join(cacheDir, 'm3u_{0}.json'.format(hashlib.md5(url.encode()).hexdigest()))


def _tmdb_vod_index_entries(refresh=False):
    """Indexul listelor: cache-ul local e preferat (instant); refresh=1 forteaza
    descarcarea indexului curent (util imediat dupa ce au fost urcate liste noi)."""
    path = os.path.join(cacheDir, 'index_cache.json')
    if refresh:
        try:
            data = requests.get(INDEX_URL, timeout=FETCH_TIMEOUT, headers=EPG_HEADERS).json()
            if isinstance(data, list) and data:
                tmp = path + '.tmp'
                with open(tmp, 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False)
                os.replace(tmp, path)
                return data
        except Exception as ex:
            xbmc.log('[{0}] TMDb VOD: refresh index esuat, folosesc cache-ul: {1}'.format(AddonID, ex), 2)
    try:
        if os.path.isfile(path):
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, list) and data:
                return data
    except Exception:
        pass
    try:
        return GetIndexEntries() or []
    except Exception:
        return []


def _tmdb_vod_lists(kind, refresh=False):
    """Toate listele din index + cele adaugate manual, in ordinea din index.
    Listele cu nume/URL cunoscute sunt marcate 'sigur'; cele cu nume nou vor fi
    recunoscute dupa continutul canalelor (tvg-tmdbid, tvg-type, SxxEyy, URL)."""
    entries = []
    try:
        entries += _tmdb_vod_index_entries(refresh=refresh)
    except Exception:
        pass
    try:
        entries += ReadList(playlistsFile) or []
    except Exception:
        pass
    out = []
    seen = set()
    for e in entries:
        if not isinstance(e, dict):
            continue
        u = (e.get('url') or '').strip()
        if not u or '.plx' in u or u in seen:
            continue
        seen.add(u)
        k = _tmdb_list_kind(u, e.get('name', ''))
        if k == kind:
            out.append((u, e.get('name', ''), True))
        elif k is None:
            out.append((u, e.get('name', ''), False))
    return out


def _tmdb_vod_load(url, refresh=False):
    """Incarcarea listei VOD cu memoizare pe mtime-ul cache-ului local.
    Cache TTL scurt (15 min) ca noile titluri urcate sa apara rapid."""
    path = _tmdb_vod_cache_path(url)
    try:
        mt = os.path.getmtime(path) if os.path.isfile(path) else 0
        hit = _VOD_LISTS_MEM.get(url)
        if hit and hit[0] == mt and not refresh:
            return hit[1]
    except Exception:
        mt = 0
    ch = None
    if refresh:
        try:
            ch = common.m3u2list(url, 0)
            if ch:
                tmp = path + '.tmp'
                with open(tmp, 'w', encoding='utf-8') as f:
                    json.dump(ch, f, ensure_ascii=False, separators=(',', ':'))
                os.replace(tmp, path)
        except Exception as ex:
            xbmc.log('[{0}] TMDb VOD: refresh lista {1} esuat: {2}'.format(AddonID, url, ex), 2)
    if not ch:
        ch = LoadM3u(url, _VOD_INDEX_TTL_MIN)
    try:
        mt = os.path.getmtime(path) if os.path.isfile(path) else 0
    except Exception:
        pass
    _VOD_LISTS_MEM[url] = (mt, ch)
    return ch


def _tmdb_vod_kind_of(url, chList):
    """Clasificare dupa continut, memorata pe mtime: recunoaste orice lista VOD
    nou-urcata, indiferent de numele sau URL-ul ei."""
    try:
        path = _tmdb_vod_cache_path(url)
        mt = os.path.getmtime(path) if os.path.isfile(path) else 0
        hit = _VOD_KIND_MEM.get(url)
        if hit and hit[0] == mt:
            return hit[1]
    except Exception:
        mt = 0
    kind = _tmdb_kind_from_channels(chList) or ''
    _VOD_KIND_MEM[url] = (mt, kind)
    return kind


def _tmdb_vod_score(channel, kind, tmdb, title_n, year, season, episode):
    """Scor de potrivire: ID-ul TMDB din lista e decisiv, altfel titlu + an / S+E."""
    ctid = str(channel.get('tvg_tmdbid') or '').strip()
    id_ok = bool(tmdb and ctid == str(tmdb))
    if kind == 'movie':
        score = 0
        ctitle, cyear = _tmdb_parse_movie(channel.get('display_name') or '')
        cn = _tmdb_norm(ctitle)
        if title_n and cn:
            if cn == title_n:
                score += 400
            elif cn.startswith(title_n + ' ') or title_n.startswith(cn + ' '):
                score += 250
            elif title_n in cn or cn in title_n:
                score += 150
        if year and (str(year) in (channel.get('display_name') or '') or str(cyear) == str(year)):
            score += 100
        if id_ok:
            score += 1000
        if score >= 1000 or (score >= 400 and (not year or score >= 500)):
            return score
        return 0
    # episod: sezonul si episodul trebuie sa coincida exact
    cseason = _episode_season(channel)
    try:
        cepisode = int(channel.get('tvg_episode'))
    except (TypeError, ValueError):
        cepisode = None
    if season is None or episode is None or cseason != season or cepisode != episode:
        return 0
    score = 800
    if id_ok:
        score += 1000
    cshow = _tmdb_norm(channel.get('serie_title') or '') or _show_key(channel)
    if title_n and cshow:
        if cshow == title_n:
            score += 400
        elif title_n in cshow or cshow in title_n:
            score += 250
    if id_ok or (score >= 1200 and cshow == title_n):
        return score
    return 0


def _tmdb_vod_db_urls():
    """Listele care intra in indexul VOD (acelasi set pentru filme si seriale,
    ca semnatura sa nu se schimbe intre cele doua tipuri)."""
    entries = []
    try:
        entries += _tmdb_vod_index_entries()
    except Exception:
        pass
    try:
        entries += ReadList(playlistsFile) or []
    except Exception:
        pass
    urls = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        u = (e.get('url') or '').strip()
        nm = e.get('name') or ''
        if not u or '.plx' in u:
            continue
        if _tmdb_list_kind(u, nm) in ('movie', 'tv') or _VOD_HINT_RE.search(nm) \
                or _VOD_HINT_RE.search(u) or os.path.isfile(_tmdb_vod_cache_path(u)):
            if u not in urls:
                urls.append(u)
    return urls


def _tmdb_vod_db_sig(urls):
    """Semnatura fisierelor cache VOD: se schimba doar cand listele sunt actualizate."""
    h = hashlib.md5()
    for u in sorted(urls):
        try:
            st = os.stat(_tmdb_vod_cache_path(u))
            h.update(('%s|%s|%s;' % (u, int(st.st_mtime), st.st_size)).encode('utf-8'))
        except Exception:
            h.update((u + '|missing;').encode('utf-8'))
    return h.hexdigest()


def _tmdb_vod_db_open(urls, sig):
    """Index SQLite tmdb(/S/E) -> canal, reconstruit doar la schimbarea listelor.
    Cautarea devine O(1), fara a parsa zeci de mii de canale la fiecare clic."""
    import sqlite3
    con = None
    try:
        con = sqlite3.connect(_VOD_DB_PATH, timeout=3)
        con.execute('CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)')
        row = con.execute('SELECT v FROM meta WHERE k = ?', ('sig',)).fetchone()
        if row and row[0] == sig:
            return con
        con.execute('DROP TABLE IF EXISTS vod')
        con.execute('CREATE TABLE vod (key TEXT PRIMARY KEY, list_url TEXT, name TEXT, url TEXT, logo TEXT)')
        total = 0
        for u in urls:
            p = _tmdb_vod_cache_path(u)
            if not os.path.isfile(p):
                continue
            try:
                with open(p, 'r', encoding='utf-8') as f:
                    chList = json.load(f)
            except Exception:
                continue
            rows = []
            for c in chList:
                tid = str(c.get('tvg_tmdbid') or '').strip()
                if not tid.isdigit():
                    continue
                dn = c.get('display_name') or ''
                cu = c.get('url') or ''
                if not cu:
                    continue
                lg = c.get('tvg_logo') or ''
                if _SE_RE.search(dn) or c.get('tvg_season') or c.get('tvg_episode'):
                    s = _episode_season(c)
                    try:
                        e = int(c.get('tvg_episode'))
                    except (TypeError, ValueError):
                        e = None
                    if s is None or e is None:
                        continue
                    key = 'e|%s|%s|%s' % (tid, s, e)
                else:
                    key = 'm|%s' % tid
                rows.append((key, u, dn, cu, lg))
            if rows:
                # INSERT OR IGNORE: prima lista din index (MOVIES / ShowTV) are prioritate
                con.executemany('INSERT OR IGNORE INTO vod VALUES (?,?,?,?,?)', rows)
                total += len(rows)
        con.execute('INSERT OR REPLACE INTO meta VALUES (?,?)', ('sig', sig))
        con.commit()
        xbmc.log('[{0}] VOD index rebuild: {1} liste, {2} titluri'.format(AddonID, len(urls), total), 2)
        return con
    except Exception as ex:
        xbmc.log('[{0}] VOD index error: {1}'.format(AddonID, ex), 2)
        if con is not None:
            try:
                con.close()
            except Exception:
                pass
        return None


def RefreshVodCaches():
    """Reimprospateaza indexul + cache-ul listelor de filme/seriale dupa ce au
    fost urcate liste noi; nu e nevoie de modificari de cod."""
    entries = _tmdb_vod_index_entries(refresh=True)
    urls = []
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        u = (e.get('url') or '').strip()
        nm = e.get('name') or ''
        if not u or '.plx' in u:
            continue
        if _tmdb_list_kind(u, nm) or _VOD_HINT_RE.search(nm) or _VOD_HINT_RE.search(u):
            if u not in urls:
                urls.append(u)

    def _one(u):
        path = _tmdb_vod_cache_path(u)
        raw_tmp = path + '.raw.tmp'
        try:
            r = requests.get(u, timeout=(5, 30), headers=EPG_HEADERS)
            r.raise_for_status()
            with open(raw_tmp, 'wb') as f:
                f.write(r.content)
            ch = common.m3u2list(raw_tmp, 0)
            if not ch:
                return False
            tmp = path + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(ch, f, ensure_ascii=False, separators=(',', ':'))
            os.replace(tmp, path)
            _VOD_LISTS_MEM[u] = (os.path.getmtime(path), ch)
            _VOD_KIND_MEM.pop(u, None)
            return True
        except Exception as ex:
            xbmc.log('[{0}] Refresh VOD {1}: {2}'.format(AddonID, u, ex), 2)
            return False
        finally:
            try:
                os.remove(raw_tmp)
            except Exception:
                pass

    ok = 0
    ex_pool = concurrent.futures.ThreadPoolExecutor(max_workers=6)
    try:
        futs = [ex_pool.submit(_one, u) for u in urls]
        for fut in concurrent.futures.as_completed(futs, timeout=120):
            try:
                ok += bool(fut.result())
            except Exception:
                pass
    finally:
        try:
            ex_pool.shutdown(wait=False, cancel_futures=True)
        except TypeError:   # Python 3.8 (Kodi 19)
            ex_pool.shutdown(wait=False)
    try:
        if os.path.isfile(_VOD_DB_PATH):
            os.remove(_VOD_DB_PATH)
    except Exception:
        pass
    xbmc.log('[{0}] Refresh VOD: {1}/{2} liste actualizate'.format(AddonID, ok, len(urls)), 2)
    try:
        xbmcgui.Dialog().notification(AddonName, 'VOD refresh: {0}/{1} liste'.format(ok, len(urls)), icon, 4000)
    except Exception:
        pass
    try:
        xbmc.executebuiltin('Container.Refresh()')
    except Exception:
        pass


def PlayTmdbVod(params):
    """Redare VOD ceruta de TMDb Helper (players/playlistbee.json, mode=94).
    Gaseste filmul / episodul in listele VOD configurate si il trimite catre
    PlayUrl, ca sa aiba probe, failover pe cele 3 surse si reconectare."""
    kind = (params.get('kind') or '').strip().lower()
    tmdb = (params.get('tmdb') or '').strip()
    imdb = (params.get('imdb') or '').strip()
    title = CleanName(params.get('title') or '')
    year = (params.get('year') or '').strip()
    try:
        season = int(params.get('season'))
    except (TypeError, ValueError):
        season = None
    try:
        episode = int(params.get('episode'))
    except (TypeError, ValueError):
        episode = None
    if kind not in ('movie', 'episode', 'tv'):
        kind = 'episode' if (season is not None and episode is not None) else 'movie'
    want = 'tv' if kind in ('episode', 'tv') else 'movie'
    title_n = _tmdb_norm(title)
    refresh = (params.get('refresh') or '').strip().lower() in ('1', 'true', 'yes')
    lists = _tmdb_vod_lists(want, refresh=refresh)
    # Pasul 1: listele VOD cunoscute (rapid, fara descarcari de liste live).
    # Pasul 2: liste cu nume nou, recunoscute dupa continut; le verificam doar
    # pe cele cu indiciu VOD in nume/URL sau deja in cache, ca sa nu descarcam
    # cele ~95 de liste live de fiecare data.
    ordered = [i for i in lists if i[2]]
    unknowns = [i for i in lists if not i[2]
                and (_VOD_HINT_RE.search(i[1] or '') or _VOD_HINT_RE.search(i[0] or '')
                     or os.path.isfile(_tmdb_vod_cache_path(i[0])))]
    # Cale rapida: indexul SQLite local (O(1)), reconstruit automat cand se
    # schimba vreun fisier cache VOD (deci si dupa upload de liste noi).
    if tmdb.isdigit():
        db_urls = _tmdb_vod_db_urls()
        db_con = None
        try:
            db_con = _tmdb_vod_db_open(db_urls, _tmdb_vod_db_sig(db_urls))
        except Exception:
            db_con = None
        if db_con is not None:
            try:
                key = ('e|%s|%s|%s' % (tmdb, season, episode)) if want == 'tv' else ('m|%s' % tmdb)
                row = db_con.execute('SELECT list_url, name, url, logo FROM vod WHERE key = ?', (key,)).fetchone()
            except Exception:
                row = None
            finally:
                try:
                    db_con.close()
                except Exception:
                    pass
            if row:
                lurl, cname, curl, clogo = row
                xbmc.log('[{0}] TMDb Helper (VOD index) -> {1} ({2}): {3}'.format(AddonID, cname, lurl, curl), 2)
                PlayUrl(cname, curl, clogo or '', listurl=lurl)
                return
    best = None
    for lurl, lname, confident in ordered + unknowns:
        try:
            chList = _tmdb_vod_load(lurl, refresh=refresh)
        except Exception as ex:
            xbmc.log('[{0}] TMDb VOD: lista {1} indisponibila: {2}'.format(AddonID, lname, ex), 2)
            continue
        if not confident and _tmdb_vod_kind_of(lurl, chList) != want:
            continue
        for ch in chList or []:
            sc = _tmdb_vod_score(ch, want, tmdb, title_n, year, season, episode)
            if sc > 0 and (best is None or sc > best[0]):
                best = (sc, ch, lurl)
        if best and best[0] >= 1000:
            break
    if not best:
        msg = 'TMDb Helper: {0} nu se afla in listele Playlistbee'.format(title or tmdb)
        xbmc.log('[{0}] {1} (tmdb={2}, s={3}, e={4})'.format(AddonID, msg, tmdb, season, episode), 2)
        try:
            xbmcgui.Dialog().notification(AddonName, msg, xbmcgui.NOTIFICATION_ERROR, 5000)
        except Exception:
            pass
        xbmcplugin.setResolvedUrl(int(sys.argv[1]), False, xbmcgui.ListItem())
        return
    _sc, ch, lurl = best
    cname = ch.get('display_name') or title
    curl = ch.get('url') or ''
    xbmc.log('[{0}] TMDb Helper -> {1} ({2}, scor {3}): {4}'.format(AddonID, cname, lurl, _sc, curl), 2)
    PlayUrl(cname, curl, ch.get('tvg_logo') or '', listurl=lurl)


def PlayTrailer(params):
    """Trailer prin bridge: script.beeflix.trailer -> tmdbm.trailers (subtitrari traduse)."""
    tmdbid = (params.get('tmdbid') or '').strip()
    dbtype = (params.get('dbtype') or 'movie').strip() or 'movie'
    season = (params.get('season') or '').strip()
    episode = (params.get('episode') or '').strip()
    query = (params.get('tmdbquery') or '').strip()
    if not tmdbid.isdigit() and query:
        # fara id in cache: cauta in TMDb dupa numele din lista
        if dbtype == 'movie':
            title, year = _tmdb_parse_movie(query)
            data = _tmdb_get('/search/movie', {'query': title, 'year': year, 'language': 'en-US'})
            hit = _tmdb_best((data or {}).get('results'), title, year)
        else:
            show, s, e = _tmdb_parse_episode(query)
            data = _tmdb_get('/search/tv', {'query': show, 'language': 'en-US'})
            hit = _tmdb_best((data or {}).get('results'), show, None)
            if hit and not season and s is not None:
                season = str(s)
                episode = '' if e is None else str(e)
        if hit:
            tmdbid = str(hit.get('id') or '')
            xbmc.log("[{0}] trailer: TMDb {1} -> {2} ({3})".format(AddonID, query, tmdbid, dbtype), xbmc.LOGINFO)
    if not tmdbid.isdigit():
        xbmcgui.Dialog().notification(AddonName, "Trailer: nu am gasit id-ul TMDb", xbmcgui.NOTIFICATION_WARNING, 4000)
        return
    if not xbmc.getCondVisibility('System.HasAddon(script.beeflix.trailer)'):
        xbmcgui.Dialog().notification(AddonName, "Lipseste script.beeflix.trailer", xbmcgui.NOTIFICATION_WARNING, 4000)
        return
    cmd = ('RunScript(script.beeflix.trailer,url=,tmdbid={0},dbtype={1},season={2},episode={3},bg=0)'
           .format(tmdbid, dbtype, season, episode))
    xbmc.log("[{0}] trailer: {1}".format(AddonID, cmd), xbmc.LOGINFO)
    xbmc.executebuiltin(cmd)


def PlayUrl(name, url, iconimage=None, resume=0, listurl='', skipurl='', addr_try=0, moves=0):
    # Kodi poate pune in coada TOATE canalele listei cand se apasa un item
    # (daca "Play next video automatically" include Episodes, iar listele live
    # folosesc setContent('episodes') pentru TriPanel). La o cadere a conexiunii
    # Kodi trece automat la canalul urmator din coada inainte ca StreamWatcher /
    # StreamMonitor sa apuce sa reconecteze acelasi canal. Golim coada video;
    # ramane doar canalul curent, deci o cadere il reia pe el, nu pe urmatorul.
    try:
        _pl = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
        if _pl.size() > 1:
            _pl.clear()
    except Exception:
        pass
    # Failover: probe this address and same-channel alternatives before
    # resolving, so a dead address never reaches Kodi's player (which
    # would show its "Playback failed" dialog). skipurl is the address
    # StreamWatcher gave up on after its retries: try the next location.
    try:
        _cands = _failover_candidates(name, url, listurl)
    except Exception:
        _cands = [url]
    # skipurl poate contine mai multe adrese ale aceluiasi canal, separate prin
    # '||' (transmise de StreamWatcher la fiecare cadere: 3 surse / canal).
    _skips = [s for s in (skipurl or '').split('||') if s] if skipurl else []
    if _skips:
        _cands = [c for c in _cands if c not in _skips] or [url]
    _winner = None
    _t0 = time.time()
    for _cand in _cands:
        if _probe_stream(_cand):
            _winner = _cand
            break
        if time.time() - _t0 > 25:
            break
    if _winner is None:
        xbmc.log("[{0}] No playable address for {1} (tried {2}): {3}".format(
            AddonID, name, len(_cands), _cands), 2)
        try:
            xbmcgui.Dialog().notification(AddonName, "No playable address for {0} (tried {1})".format(name, len(_cands)), xbmcgui.NOTIFICATION_ERROR, 5000)
        except Exception:
            pass
        xbmcplugin.setResolvedUrl(int(sys.argv[1]), False, xbmcgui.ListItem())
        return
    if _winner != url:
        xbmc.log("[{0}] Failover: playing {1} instead of the selected address".format(AddonID, _winner), 2)
    url = _winner
    origUrl = url
    try:
        url = common.getFinalUrl(url) or origUrl
    except Exception as ex:
        xbmc.log("[{0}] getFinalUrl failed, playing the original address: {1}".format(AddonID, ex), 2)
        url = origUrl
    xbmc.log('--- Playing "{0}". {1}'.format(name, url), 2)
    listitem = xbmcgui.ListItem(path=url)
    listitem.setInfo(type="Video", infoLabels={"mediatype": "movie", "Title": name})
    listitem.setContentLookup(False)   # do not probe the stream first: starts faster, avoids extra requests

    if iconimage is not None:
        try:
            listitem.setArt({'thumb': iconimage})
        except Exception:
            listitem.setThumbnailImage(iconimage)
    DismissPlaybackError(seconds=12)  # safety net if the winner dies between probe and open
    xbmcplugin.setResolvedUrl(int(sys.argv[1]), True, listitem)
    # Kodi may re-queue the directory items while resolving: make sure no
    # "next channel" is left in the playlist after playback starts.
    try:
        _pl = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
        if _pl.size() > 1:
            _pl.clear()
    except Exception:
        pass

    # The reconnect monitor is created BEFORE tracking, so it stays active during the whole playback
    # Alternative addresses of the same channel (the list has several locations per channel)
    # are handed over: after 3 retries on one address the monitor switches to the next.
    monitor = StreamMonitor(url, name, iconimage,
                            candidates=[c for c in _cands if c != _winner],
                            plugin_url=_self_plugin_url(),
                            origin_url=_winner,
                            addr_try=addr_try, moves=moves)
    monitor.token = '{0}'.format(time.time())
    try:
        xbmcgui.Window(10000).setProperty('playlistbee.monitor', monitor.token)   # older monitors retire themselves
    except Exception:
        pass

    # Recently watched: track playback (start, position, stop); tracking continues after a reconnect
    kodiMonitor = xbmc.Monitor()
    first = True
    while not kodiMonitor.abortRequested():
        try:
            TrackPlayback(name, origUrl, iconimage, resume if first else 0, stream_monitor=monitor)
        except Exception as ex:
            xbmc.log("[{0}] Recently watched: {1}".format(AddonID, str(ex)), 2)
        first = False

        # Playback ended. Kodi delivers the stop/end/error callbacks a moment later, so give them
        # time to arrive before deciding (this was the reason reconnects never started)
        for _ in range(24):
            if monitor.dropped or monitor.user_stopped or monitor.isPlaying():
                break
            if kodiMonitor.waitForAbort(0.25):
                break

        # a drop was detected: wait while reconnect attempts are running
        while (monitor.dropped and not monitor.isPlaying() and not monitor.user_stopped and monitor.is_running
               and not monitor.vod_done and not kodiMonitor.abortRequested()
               and (monitor.retry_count < monitor.max_retries or monitor.reconnecting or time.time() - monitor.last_attempt < 60)):
            if kodiMonitor.waitForAbort(1):
                break

        if not (monitor.isPlaying() and monitor.is_running):
            break
    monitor.is_running = False


def AddDir(name, url, mode, iconimage='', logos='', epg='', index=-1, move=0, uuid='0', isFolder=True, IsPlayable=False,
           background=None, cacheMin='0', plot="", fanart="", addToVdir=True, listurl='', label2='', info=None,
           tmdbid='', tmdbquery='', dbtype='', season='', episode='', show='', sgroup='', props=None, poster=''):
    urlParams = {'name': name, 'url': url, 'mode': mode, 'iconimage': iconimage, 'logos': logos, 'epg': epg, 'cache': cacheMin, 'uuid': uuid}
    if listurl:
        urlParams['listurl'] = listurl
    if show:
        urlParams['show'] = show
    if sgroup:
        urlParams['sgroup'] = sgroup
    if season and mode in (11, 12):
        urlParams['season'] = season

    liz = xbmcgui.ListItem(name, iconimage, iconimage)
    if label2:
        liz.setLabel2(label2)
    art = {'icon': iconimage, 'thumb': iconimage}
    if poster:
        art['poster'] = poster
    liz.setArt(art)
    labels = {"Title": name, "plot": plot, "plotoutline": '', "tagline": ''}
    if info:
        for k, v in info.items():
            if v not in (None, ''):
                labels[k] = v
        if labels.get('plot'):
            labels['plotoutline'] = labels['plot'][:140]
    liz.setInfo(type="Video", infoLabels=labels)
    if tmdbid:
        try:
            liz.setUniqueIDs({'tmdb': tmdbid}, 'tmdb')
        except Exception:
            pass
    if props:
        for _pk, _pv in props.items():
            if _pv not in (None, ''):
                try:
                    liz.setProperty(str(_pk), str(_pv))
                except Exception:
                    pass
    liz.setProperty("fanart_image", fanart)
    items = []

    listMode = 21  # Lists
    if IsPlayable:
        liz.setProperty('IsPlayable', 'true')
    if background is not None:
        liz.setProperty('fanart_image', background)

    if mode == 1 or mode == 2:
        items = [
            (getLocaleString(30008), 'RunPlugin({0}?index={1}&mode=22&uuid={2})'.format(sys.argv[0], index, uuid)),
            (getLocaleString(30026), 'RunPlugin({0}?index={1}&mode=23&uuid={2})'.format(sys.argv[0], index, uuid)),
            (getLocaleString(30027), 'RunPlugin({0}?index={1}&mode=24&uuid={2})'.format(sys.argv[0], index, uuid)),
            (getLocaleString(30028), 'RunPlugin({0}?index={1}&mode=25&uuid={2})'.format(sys.argv[0], index, uuid))
        ]

        if mode == 2 and not url.endswith('.plx'):
            items.append((getLocaleString(30029), 'RunPlugin({0}?index={1}&mode=26&uuid={2})'.format(sys.argv[0], index, uuid)))
            items.append((getLocaleString(30045), 'RunPlugin({0}?index={1}&mode=29&uuid={2})'.format(sys.argv[0], index, uuid)))
        if url.startswith('http'):
            items.append((getLocaleString(30035), 'RunPlugin({0}?index={1}&mode=28&uuid={2})'.format(sys.argv[0], index, uuid)))

    elif mode == 3:
        items = [
            (getLocaleString(30009), 'RunPlugin({0}?url={1}&mode=31&iconimage={2}&name={3}&uuid={4})'.format(sys.argv[0], urllib.parse.quote_plus(url), iconimage, name, uuid))
        ]
        if tmdbid or tmdbquery:
            items.append(("Trailer", 'RunPlugin({0}?mode=93&tmdbid={1}&tmdbquery={2}&dbtype={3}&season={4}&episode={5})'.format(
                sys.argv[0], tmdbid, urllib.parse.quote_plus(tmdbquery), dbtype or 'movie', season, episode)))

    elif mode == 32:
        items = [
            (getLocaleString(30010), 'RunPlugin({0}?index={1}&mode=33)'.format(sys.argv[0], index)),
            (getLocaleString(30026), 'RunPlugin({0}?index={1}&mode=35)'.format(sys.argv[0], index)),
            (getLocaleString(30027), 'RunPlugin({0}?index={1}&mode=36)'.format(sys.argv[0], index)),
            (getLocaleString(30028), 'RunPlugin({0}?index={1}&mode=37)'.format(sys.argv[0], index))
        ]
        listMode = 38  # Favourits

    elif mode == 81:
        items = [
            ("Remove from Recently watched", 'RunPlugin({0}?url={1}&mode=82)'.format(sys.argv[0], urllib.parse.quote_plus(url))),
            ("Clear Recently watched", 'RunPlugin({0}?mode=83)'.format(sys.argv[0]))
        ]

    elif mode == 44:
        items = [
            (getLocaleString(30043), 'RunPlugin({0}?index={1}&mode=46&uuid={2})'.format(sys.argv[0], index, uuid)),
            (getLocaleString(30044), 'RunPlugin({0}?index={1}&mode=47&uuid={2})'.format(sys.argv[0], index, uuid))
        ]

    if mode == 1 or mode == 2 or mode == 32:
        items += [
            (getLocaleString(30030), 'RunPlugin({0}?index={1}&mode={2}&move=-1&uuid={3})'.format(sys.argv[0], index, listMode, uuid)),
            (getLocaleString(30031), 'RunPlugin({0}?index={1}&mode={2}&move=1&uuid={3})'.format(sys.argv[0], index, listMode, uuid))
        ]

        if addToVdir:
            items += [
                (getLocaleString(30041), 'RunPlugin({0}?index={1}&mode=45&move=-1&uuid={2})'.format(sys.argv[0], index, uuid)),
            ]

    if mode == 10:
        urlParams['index'] = index

    liz.addContextMenuItems(items)

    u = '{0}?{1}'.format(sys.argv[0], urllib.parse.urlencode(urlParams))
    _pending_items.append((u, liz, isFolder))   # added in one batch at the end (much faster)
    if len(_pending_items) >= 500:
        FlushItems()


_pending_items = []


def FlushItems():
    if _pending_items:
        xbmcplugin.addDirectoryItems(int(sys.argv[1]), _pending_items, len(_pending_items))
        del _pending_items[:]


def GetKeyboardText(title="", defaultText=""):
    keyboard = xbmc.Keyboard(defaultText, title)
    keyboard.doModal()
    text = "" if not keyboard.isConfirmed() else keyboard.getText()
    return text


def GetSourceLocation(title, chList):
    dialog = xbmcgui.Dialog()
    answer = dialog.select(title, chList)
    return answer


def AddFavorites(url, iconimage, name):
    favList = ReadList(favoritesFile)
    for item in favList:
        if item["url"].lower() == url.lower():
            xbmc.executebuiltin("Notification({0}, '{1}' {2}, 5000, {3})".format(AddonName, name, getLocaleString(30011), icon))
            return

    chList = ReadList(tmpListFile)
    for channel in chList:
        if channel["name"].lower() == name.lower():
            url = channel["url"]
            iconimage = channel["image"]
            break
    if not iconimage:
        iconimage = ""

    data = {"url": url, "image": iconimage, "name": name}
    favList.append(data)
    SaveList(favoritesFile, favList)
    xbmc.executebuiltin("Notification({0}, '{1}' {2}, 5000, {3})".format(AddonName, name, getLocaleString(30012), icon))


def AddNewDirectory():
    dir_name = GetKeyboardText(getLocaleString(30040), "My new directory name")
    dir_icon = xbmcgui.Dialog().browse(1, getLocaleString(30042), 'files')

    if dir_name != "":
        vDirs = ReadList(vDirectoriesFile)
        vDirs.append({"name": dir_name, "data": [], "icon": dir_icon, "uuid": str(random.uuid4())})

        SaveList(vDirectoriesFile, vDirs)
        xbmc.executebuiltin("Container.Refresh()")


def AddToDirectory(playlist_uuid):
    vdirs = ReadList(vDirectoriesFile)

    dialog = xbmcgui.Dialog()
    svdir = dialog.select("Choose the directory were to attach this playlist", [item["name"] for item in vdirs])
    vdirs[svdir]["data"].append(playlist_uuid)
    SaveList(vDirectoriesFile, vdirs)
    xbmc.executebuiltin("Container.Refresh()")


def DeleteDirectory(iuuid, with_contents=False):
    vDirs = ReadList(vDirectoriesFile)
    y = 0
    for vdir in vDirs:
        if vdir["uuid"] == iuuid:
            if with_contents:
                contents = ReadList(playlistsFile)
                i = 0
                uuids = vdir["data"]
                uuids = [uuid4 for uuid4 in uuids]
                for content in contents:
                    if content["uuid"] in uuids:
                        del contents[i]
                    i += 1
                SaveList(playlistsFile, contents)
            del vDirs[y]
            SaveList(vDirectoriesFile, vDirs)
            xbmc.executebuiltin("Container.Refresh()")
        y += 1


def ShowDirectoryContents(directory_uuid):
    dirFiles = lsDir(directory_uuid)

    if dirFiles is None:
        return

    chList = ReadList(playlistsFile)
    lPlaylists = []

    for pUuid in dirFiles:
        for playlist in chList:
            if pUuid == playlist["uuid"]:
                lPlaylists.append(playlist)

    AddListItems(lPlaylists, addToVdir=False)


def ListFavorites():
    AddDir("[COLOR gold][B]{0}[/B][/COLOR]".format(getLocaleString(30013)), "favorites", 34, os.path.join(iconsDir, "bright_yellow_star.png"), isFolder=False)
    chList = ReadList(favoritesFile)
    i = 0
    for channel in chList:
        AddDir(channel["name"], channel["url"], 32, channel["image"], index=i, isFolder=False, IsPlayable=True)
        i += 1


def AddNewFavorite():
    chName = GetKeyboardText(getLocaleString(30014))
    if len(chName) < 1:
        return
    chUrl = GetKeyboardText(getLocaleString(30015))
    if len(chUrl) < 1:
        return
    image = GetChoice(30023, 30023, 30023, 30024, 30025, 30021, fileType=2)

    favList = ReadList(favoritesFile)
    for item in favList:
        if item["url"].lower() == chUrl.lower():
            xbmc.executebuiltin("Notification({0}, '{1}' {2}, 5000, {3})".format(AddonName, chName, getLocaleString(30011), icon))
            return

    data = {"url": chUrl, "image": image, "name": chName}

    favList.append(data)
    if SaveList(favoritesFile, favList):
        xbmc.executebuiltin("Container.Refresh()")


def GetPlaylistIndex(iuuid, listFile):
    chList = ReadList(listFile)
    i = 0
    for playlist in chList:
        if playlist["uuid"] == iuuid:
            return i
        i += 1


def lsDir(iuuid):
    chDirs = ReadList(vDirectoriesFile)
    for vdir in chDirs:
        if vdir["uuid"] == iuuid:
            return vdir["data"]
    return None


def ChangeKey(iuuid, listFile, key, title, favourites=False):
    chList = ReadList(listFile)
    index = GetPlaylistIndex(iuuid, listFile) if not favourites else iuuid

    new_val = GetKeyboardText(getLocaleString(title), chList[index][key])
    if len(new_val) < 1:
        return

    chList[index][key] = new_val
    if SaveList(listFile, chList):
        xbmc.executebuiltin("Container.Refresh()")


def ChangeChoice(iuuid, listFile, key, choiceTitle, fileTitle, urlTitle, choiceFile, choiceUrl, choiceNone=None, fileType=1, fileMask=None, favourites=False):
    index = GetPlaylistIndex(iuuid, listFile) if not favourites else iuuid
    chList = ReadList(listFile)
    defaultText = chList[index].get(key, "")
    new_val = GetChoice(choiceTitle, fileTitle, urlTitle, choiceFile, choiceUrl, choiceNone, fileType, fileMask, defaultText)
    if key == "url" and len(new_val) < 1:
        return
    elif key == "logos" and new_val.startswith('http') and not new_val.endswith('/'):
        new_val += '/'
    chList[index][key] = new_val
    if SaveList(listFile, chList):
        xbmc.executebuiltin("Container.Refresh()")


def MoveInFavourites(index, step):
    theList = ReadList(favoritesFile)

    if index + step >= len(theList) or index + step < 0:
        return
    if step == 0:
        step = GetIndexFromUser(len(theList), index)

    if step < 0:
        tempList = theList[0:index + step] + [theList[index]] + theList[index + step:index] + theList[index + 1:]
    elif step > 0:
        tempList = theList[0:index] + theList[index + 1:index + 1 + step] + [theList[index]] + theList[index + 1 + step:]
    else:
        return
    SaveList(favoritesFile, tempList)
    xbmc.executebuiltin("Container.Refresh()")


def MoveInList(iuuid, step, listFile):
    def moveOnPlaylist(index, step, tList):
        if index + step >= len(tList) or index + step < 0:
            return None

        if step == 0:
            step = GetIndexFromUser(len(tList), index)

        if step < 0:
            tempList = tList[0:index + step] + [tList[index]] + tList[index + step:index] + tList[index + 1:]
        elif step > 0:
            tempList = tList[0:index] + tList[index + 1:index + 1 + step] + [tList[index]] + tList[index + 1 + step:]
        else:
            return None
        return tempList

    theList = ReadList(listFile)

    target_dir = False
    vdirs = ReadList(vDirectoriesFile)
    for vdir in vdirs:
        uuids4 = [uuid4 for uuid4 in vdir["data"]]
        if iuuid in uuids4:
            target_dir = vdir

    if target_dir is not False:
        dirFiles = lsDir(target_dir["uuid"])
        ffiles = [tfile for tfile in theList if tfile["uuid"] in dirFiles]
        rfiles = [tfile for tfile in theList if tfile["uuid"] not in dirFiles]
        ffiles = moveOnPlaylist(dirFiles.index(iuuid), step, ffiles)

        if ffiles is not None:
            SaveList(listFile, rfiles + ffiles)

        idx = vdirs.index(target_dir)
        target_dir["data"] = [item["uuid"] for item in ffiles]
        vdirs[idx] = target_dir
        SaveList(vDirectoriesFile, vdirs)
    else:
        dirFiles = [item for data in vdirs for item in lsDir(data["uuid"])]
        dirItems = [playlist for playlist in ReadList(listFile) if playlist["uuid"] in dirFiles]
        notDirFiles = [playlist for playlist in ReadList(listFile) if not playlist["uuid"] in dirFiles]

        idx = 0
        for playlist in notDirFiles:
            if playlist["uuid"] == iuuid:
                break
            idx += 1

        ffiles = moveOnPlaylist(idx, step, notDirFiles)
        if ffiles is not None:
            SaveList(listFile, dirItems + ffiles)

    xbmc.executebuiltin("Container.Refresh()")


def GetNumFromUser(title, defaultt=''):
    dialog = xbmcgui.Dialog()
    choice = dialog.input(title, defaultt=defaultt, type=xbmcgui.INPUT_NUMERIC)
    return None if choice == '' else int(choice)


def GetIndexFromUser(listLen, index):
    location = GetNumFromUser('{0} (1-{1})'.format(getLocaleString(30033), listLen))
    return 0 if location is None or location > listLen or location <= 0 else location - 1 - index


def ChangeCache(iuuid, listFile):
    index = GetPlaylistIndex(iuuid, listFile)
    chList = ReadList(listFile)
    defaultText = chList[index].get('cache', 0)
    cacheInMinutes = GetNumFromUser(getLocaleString(30034), str(defaultText)) if chList[index].get('url', '0').startswith('http') else 0
    if cacheInMinutes is None:
        return
    chList[index]['cache'] = cacheInMinutes
    if SaveList(listFile, chList):
        xbmc.executebuiltin("Container.Refresh()")


def ToggleGroups():
    notMakeGroups = "false" if makeGroups else "true"
    Addon.setSetting("makeGroups", notMakeGroups)
    xbmc.executebuiltin("Container.Refresh()")


params = dict(urllib.parse.parse_qsl(sys.argv[2].replace('?', '')))
url = params.get('url')
logos = params.get('logos', '')
epg = params.get('epg', '')
name = params.get('name')
iconimage = params.get('iconimage')
cache = int(params.get('cache', '0'))
index = int(params.get('index', '-1'))
move = int(params.get('move', '0'))
mode = int(params.get('mode', '0'))
uuid = params.get('uuid', '0')

try:
    if mode == 0:
        Categories()

    elif mode == 1:
        PlxCategory(url, cache)

    elif mode == 2 or mode == 10:
        m3uCategory(url, logos, epg, cache, mode, index)

    elif mode == 11:
        m3uCategory(url, logos, epg, cache, 11, index,
                    show_filter=params.get('show'), show_group=params.get('sgroup') or '')

    elif mode == 12:
        m3uCategory(url, logos, epg, cache, 12, index,
                    show_filter=params.get('show'), show_group=params.get('sgroup') or '',
                    season_filter=params.get('season'))

    elif mode == 3 or mode == 32:
        try:
            _addr_try = int(params.get('addr_try') or 0)
        except (TypeError, ValueError):
            _addr_try = 0
        try:
            _moves = int(params.get('moves') or 0)
        except (TypeError, ValueError):
            _moves = 0
        PlayUrl(name, url, iconimage, listurl=params.get('listurl', ''),
                skipurl=params.get('skipurl', ''), addr_try=_addr_try, moves=_moves)

    elif mode == 20:
        AddNewList()

    elif mode == 21:
        MoveInList(uuid, move, playlistsFile)

    elif mode == 22:
        RemoveFromLists(uuid, playlistsFile)

    elif mode == 23:
        ChangeKey(uuid, playlistsFile, "name", 30004)

    elif mode == 24:
        ChangeChoice(uuid, playlistsFile, "url", 30002, 30005, 30006, 30016, 30017, None, 1, '.plx|.m3u|.m3u8')

    elif mode == 25:
        ChangeChoice(uuid, playlistsFile, "image", 30022, 30022, 30022, 30024, 30025, 30021, 2)

    elif mode == 26:
        ChangeChoice(uuid, playlistsFile, "logos", 30018, 30019, 30020, 30019, 30020, 30021, 0)

    elif mode == 27:
        common.DelFile(playlistsFile)
        sys.exit()

    elif mode == 28:
        ChangeCache(uuid, playlistsFile)

    elif mode == 29:
        ChangeChoice(uuid, playlistsFile, "epg", 30046, 30047, 30048, 30047, 30048, 30021, 0)

    elif mode == 30:
        ListFavorites()

    elif mode == 31:
        AddFavorites(url, iconimage, name)

    elif mode == 33:
        RemoveFromFavourites(index)

    elif mode == 34:
        AddNewFavorite()

    elif mode == 35:
        ChangeKey(index, favoritesFile, "name", 30014, favourites=True)

    elif mode == 36:
        ChangeKey(index, favoritesFile, "url", 30015, favourites=True)

    elif mode == 37:
        ChangeChoice(index, favoritesFile, "image", 30023, 30023, 30023, 30024, 30025, 30021, 2, favourites=True)

    elif mode == 38:
        MoveInFavourites(index, move)

    elif mode == 39:
        for f_del in (favoritesFile, favoritesFile + '.bak'):
            try:
                os.remove(f_del)
            except Exception:
                pass
        sys.exit()

    elif mode == 43:
        AddNewDirectory()

    elif mode == 44:
        ShowDirectoryContents(uuid)

    elif mode == 45:
        AddToDirectory(uuid)

    elif mode == 46:
        DeleteDirectory(uuid, with_contents=True)

    elif mode == 47:
        DeleteDirectory(uuid)

    elif mode == 50:
        ToggleGroups()

    elif mode == 60:
        Search()


    elif mode == 80:
        ListRecent()

    elif mode == 81:
        PlayRecent(url)

    elif mode == 82:
        RemoveRecent(url, refresh=True)

    elif mode == 83:
        ClearRecent()

    elif mode == 90:
        if _epg_enabled():
            BuildFastEpg(epg or DEFAULT_EPG_URL)

    elif mode == 92:
        _tmdb_worker()

    elif mode == 93:
        PlayTrailer(params)

    elif mode == 94:
        PlayTmdbVod(params)

    elif mode == 95:
        RefreshVodCaches()

except Exception as e:
    xbmc.log("[{0}] Fatal error in default.py: {1}".format(AddonID, str(e)), 4)
    xbmcgui.Dialog().notification(AddonName, "Execution error (see kodi.log)", xbmcgui.NOTIFICATION_ERROR, 5000)

finally:
    try:
        FlushItems()
    except Exception as ex:
        xbmc.log("[{0}] Flush items: {1}".format(AddonID, ex), 3)
    if int(sys.argv[1]) >= 0:
        xbmcplugin.endOfDirectory(int(sys.argv[1]))