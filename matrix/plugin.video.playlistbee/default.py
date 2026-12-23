import calendar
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

    # Manual EPG update / EPG on-off (Yes/No)
    AddDir("[COLOR deepskyblue][B]Update EPG now: {0}[/B][/COLOR]".format("Yes" if _epg_enabled() else "No"), "epg", 91, os.path.join(iconsDir, "setting.png"), isFolder=False)


    # Search menu
    AddDir("[COLOR red][B]Search[/B][/COLOR]", "search", 60, os.path.join(iconsDir, "search.png"))

    AddDir("[COLOR yellow][B]{0}[/B][/COLOR]".format(getLocaleString(30001)), "newList", 20, os.path.join(iconsDir, "NewList.ico"), isFolder=False)
    AddDir("[COLOR yellow][B]{0}[/B][/COLOR]".format(getLocaleString(30040)), "newDirectory", 43, os.path.join(iconsDir, "New-folder.png"), isFolder=False)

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
# EPG on/off setting ("Update EPG now" -> Yes/No). Missing value = Yes (old behavior).
def _epg_enabled():
    try:
        return Addon.getSetting("epgEnabled").strip().lower() != "false"
    except Exception:
        return True


# Default EPG: used automatically for any list that has no other EPG set
DEFAULT_EPG_URL = "https://epgshare01.online/epgshare01/epg_ripper_ALL_SOURCES1.xml.gz"

EPG_DIR = os.path.join(cacheDir, "epg_fast")
EPG_REFRESH_HOURS = 6      # refresh interval in hours (background)
EPG_WINDOW_HOURS = 14      # how many hours of programmes are kept
EPG_MAX_PER_CHANNEL = 10   # how many programmes are kept per channel
EPG_INDEX_VERSION = 2     # bump when channel matching changes -> automatic rebuild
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
_LOOSE_WORDS = set(['tv', 'channel', 'kanal', 'canal', 'television', 'televizija', 'televizioni', 'the'])
_TRANSLIT = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'e', 'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y',
    'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u', 'ф': 'f',
    'х': 'h', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'sch', 'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya',
    'і': 'i', 'ї': 'yi', 'є': 'ye', 'ґ': 'g', 'ђ': 'dj', 'ј': 'j', 'љ': 'lj', 'њ': 'nj', 'ћ': 'c', 'џ': 'dz', 'ѓ': 'g', 'ќ': 'k', 'ѕ': 'dz',
    'α': 'a', 'β': 'v', 'γ': 'g', 'δ': 'd', 'ε': 'e', 'ζ': 'z', 'η': 'i', 'θ': 'th', 'ι': 'i', 'κ': 'k', 'λ': 'l',
    'μ': 'm', 'ν': 'n', 'ξ': 'x', 'ο': 'o', 'π': 'p', 'ρ': 'r', 'σ': 's', 'ς': 's', 'τ': 't', 'υ': 'y', 'φ': 'f',
    'χ': 'ch', 'ψ': 'ps', 'ω': 'o'
}


def _epg_base(name):
    # cleaned text (lower case, no diacritics, no "RO:" prefix, no quality tags) + country hint
    # keep Cyrillic 'й' as 'j' (otherwise it loses its mark and becomes 'и')
    n = unicodedata.normalize('NFKD', CleanName(name).lower().replace('й', 'j'))
    n = ''.join(ch for ch in n if not unicodedata.combining(ch))
    n = _PREFIX_RE.sub('', n)
    cc = ''
    for _ in range(2):  # e.g. "DAZN 2 FHD (FR)" -> country tag, then quality
        m = _CC_TAG_RE.search(n)
        if m:
            cc = cc or m.group(1)
            n = n[:m.start()]
        n = _QUALITY_RE.sub('', n.strip()) or n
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
    # too short or digits only (e.g. "TV 24" -> "24") = risky, not used
    return n if len(n) >= 3 and re.search(r'[^\W\d_]', n) else ''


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
            # download only if the upstream file changed (ETag / Last-Modified)
            hdrs = dict(EPG_HEADERS)
            try:
                with open(meta_file, 'r', encoding='utf-8') as f:
                    _old = json.load(f)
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
                lst = names.get(_epg_norm(dname)) or (names.get(_epg_norm(tvg_name)) if tvg_name else None)
                if not lst:
                    lk = _epg_loose(dname)
                    lst = names.get('~' + lk) if lk else None
                if not lst and tvg_name:
                    lk = _epg_loose(tvg_name)
                    lst = names.get('~' + lk) if lk else None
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
                for _old in os.listdir(base):
                    if _old.startswith("match_") and _old.endswith(".json") and _old != os.path.basename(_match_file):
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
    if core.startswith('movies') or '/movies' in ul or 'movies_' in ul:
        return 'movie'
    if core.startswith('showtv') or core.startswith('tv shows') or 'showtv' in ul or 'seriestv' in ul:
        return 'tv'
    return None


def _tmdb_list_lang(list_name='', url=''):
    """Search language from the list suffix (Movies DE -> de-DE ...) or the URL.

    La deschiderea unui grup, numele primit e grupul (ex. 'ES-ACTION'), nu
    lista - de aceea se verifica si adresa (Movies_ES.m3u) si prefixul.
    """
    core = _tmdb_core_name(list_name)
    m = re.search(r'\b(de|es|fr|it)\b\s*$', core)
    if not m:
        m = re.match(r'(de|es|fr|it)[\s\-_\.]', core)
    if not m:
        base = os.path.basename((url or '').split('?')[0]).lower()
        m = re.search(r'(?:^|[_\-\s\.])(de|es|fr|it)(?:[_\-\s\.]|$)', base)
    if m:
        return {'de': 'de-DE', 'es': 'es-ES', 'fr': 'fr-FR', 'it': 'it-IT'}[m.group(1)]
    return 'en-US'


def _tmdb_parse_movie(name):
    """'Causeway - 2022' -> ('Causeway', 2022); 'Title (1999)' -> ('Title', 1999);
    'Title.2021.WEBRip.x264' -> ('Title', 2021); 'Title (2021) MULTI' -> ('Title', 2021);
    no year anywhere -> (title, None) and the search runs by title alone."""
    dn = CleanName(name or '').strip()
    year = None
    m = re.search(r'[\s\-\(\.]+((?:19|20)\d{2})\)?[\s\.]*$', dn)
    if m:
        year = int(m.group(1))
        dn = dn[:m.start()].strip()
    else:
        # year followed by a quality/edition suffix
        m = re.search(r'[\s\-\(\.]+((?:19|20)\d{2})\)?'
                      r'(?:[\s\-\.]+(?:2160p|1080p|720p|480p|webrip|web|bluray|blu-ray|x264|x265|h\.?264|h\.?265|hevc|hdr|dolby|vision|multi|dub|subbed|vf|vff|vostfr|vost|remux|hdrip|bdrip|dvdrip|proper|repack)[\w\-\.]*(?:\s+[\w\-\.]+)*)?\s*$',
                      dn, flags=re.I)
        if m:
            year = int(m.group(1))
            dn = dn[:m.start()].strip()
    # dot-separated release names: 'Beast.Boy.Lone.Wolf' -> 'Beast Boy Lone Wolf'
    if '.' in dn and ' ' not in dn:
        dn = dn.replace('.', ' ').strip()
        dn = re.sub(r'[\s\-]+(?:2160p|1080p|720p|480p|webrip|web|bluray|blu-ray|x264|x265|h264|h265|hevc|hdr|remux|hdrip|bdrip|dvdrip)(?:[\s\-].*)?$',
                    '', dn, flags=re.I).strip()
    dn = re.sub(r'\s*[\[\(](?:19|20)\d{2}[\]\)]\s*$', '', dn).strip()
    return dn.strip(' -'), year


def _tmdb_parse_episode(name):
    """\"Tyler Perry's Sistas - S01E01 - The Pilot\" -> (show, 1, 1)."""
    dn = CleanName(name or '').strip()
    m = _SE_RE.search(dn)
    if not m:
        return dn, None, None
    show = dn[:m.start()].strip(' -')
    season = int(m.group(1) or m.group(3))
    episode = int(m.group(2) or m.group(4))
    return show, season, episode


def _tmdb_year(date_str):
    try:
        y = int((date_str or '')[:4])
        return y if y > 0 else None
    except Exception:
        return None


def _tmdb_cache_load():
    global _tmdb_cache_mem
    if _tmdb_cache_mem is None:
        try:
            with open(_TMDB_CACHE_FILE, 'r', encoding='utf-8') as f:
                _tmdb_cache_mem = json.load(f)
        except Exception:
            _tmdb_cache_mem = {}
    return _tmdb_cache_mem


def _tmdb_cache_save(cache):
    try:
        tmp = _TMDB_CACHE_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(cache, f, ensure_ascii=False)
        os.replace(tmp, _TMDB_CACHE_FILE)
    except Exception:
        pass


def _tmdb_helper_index():
    """TMDbHelper's ItemDetails.db preloaded by normalized title:
    {'movie': {normtitle: rec}, 'tv': {...}, 'episode': {(normshow, s, e): rec}}."""
    global _tmdb_helper_mem
    if _tmdb_helper_mem is not None:
        return _tmdb_helper_mem
    _tmdb_helper_mem = {'movie': {}, 'tv': {}, 'episode': {}}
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
                for _id, title, ot, plot, rating, year, premiered, duration, tagline in con.execute(
                        "SELECT id, title, originaltitle, plot, rating, year, premiered, duration, tagline FROM %s" % table):
                    if not plot:
                        continue
                    rec = {'plot': plot, 'rating': rating, 'year': year, 'tmdb_id': _id}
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
            for ep, plot, rating, year, premiered, duration, sid, tid in con.execute(
                    "SELECT episode, plot, rating, year, premiered, duration, season_id, tvshow_id FROM episode"):
                show_t = shows.get(tid)
                snum = seasons.get(sid)
                if show_t and snum is not None and ep is not None and plot:
                    rec = {'plot': plot, 'rating': rating, 'year': year, 'tmdb_id': tid}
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


def _tmdb_keys(channel, kind):
    """Cache keys for a channel, best first: the provider tvg-id (stable
    per panel regardless of localized/year/quality name variants - NOT a
    TMDB id), then the title-based key."""
    keys = []
    tid = _tmdb_tvg_id(channel)
    if tid:
        keys.append('id|%s' % tid)
    name = channel.get('display_name') or ''
    if kind == 'movie':
        title, year = _tmdb_parse_movie(name)
        keys.append('m|%s|%s' % (_tmdb_norm(title), year or ''))
    else:
        show, season, episode = _tmdb_parse_episode(name)
        keys.append('e|%s|%s|%s' % (_tmdb_norm(show), season, episode))
    return keys


def _tmdb_lookup(channel, kind):
    """Cached (by tvg-id first, then title) or TMDbHelper-local TMDB info."""
    cache = _tmdb_cache_load()
    for key in _tmdb_keys(channel, kind):
        rec = cache.get(key)
        if rec and rec.get('plot'):
            return rec
    helper = _tmdb_helper_index()
    name = channel.get('display_name') or ''
    if kind == 'movie':
        title, year = _tmdb_parse_movie(name)
        rec = helper['movie'].get(_tmdb_norm(title))
        if rec and (not year or not rec.get('year') or int(rec['year']) == year):
            return rec
        return None
    show, season, episode = _tmdb_parse_episode(name)
    if season is not None and episode is not None:
        rec = helper['episode'].get((_tmdb_norm(show), season, episode))
        if rec:
            return rec
    rec = helper['tv'].get(_tmdb_norm(show))
    if rec:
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


def _tmdb_get(path, params):
    key = _tmdb_api_key()
    if not key:
        return None
    params = {k: v for k, v in params.items() if v is not None}
    params['api_key'] = key
    try:
        r = requests.get(_TMDB_API + path, params=params, timeout=(3, 10))
        if r.status_code == 429:
            time.sleep(2)
            r = requests.get(_TMDB_API + path, params=params, timeout=(3, 10))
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


def _tmdb_fetch_movie(title, year, search_lang):
    # 'Original - Localized' names (e.g. Movies DE) may need the search
    # retried with each side of the dash on its own.
    queries = [title]
    if ' - ' in title:
        parts = [p.strip() for p in title.split(' - ') if p.strip()]
        if len(parts) > 1:
            queries += [parts[0], parts[-1]]
    hit = None
    for use_year in ([year, None] if year else [None]):
        if hit is not None:
            break
        for q in queries:
            data = _tmdb_get('/search/movie', {'query': q, 'year': use_year,
                                               'language': search_lang, 'include_adult': 'false'})
            if data:
                hit = _tmdb_best(data.get('results'), q, use_year)
            if hit is not None:
                break
    if hit is None:
        return {'err': int(time.time())}
    plot = (hit.get('overview') or '').strip()
    if not plot and hit.get('id'):
        for lg in ('ro-RO', 'en-US'):
            d = _tmdb_get('/movie/%s' % hit['id'], {'language': lg})
            if d and (d.get('overview') or '').strip():
                plot = d['overview'].strip()
                break
    rec = {'plot': plot, 'rating': hit.get('vote_average'),
           'year': _tmdb_year(hit.get('release_date')) or year, 'tmdb_id': hit.get('id'),
           'premiered': hit.get('release_date') or None}
    if hit.get('backdrop_path'):
        rec['backdrop'] = 'https://image.tmdb.org/t/p/w1280' + hit['backdrop_path']
    if hit.get('id'):
        det = _tmdb_fetch_movie_details(hit['id'], search_lang)
        if det:
            rec.update(det)
    return rec if plot else {'err': int(time.time())}


def _tmdb_fetch_episode(show, season, episode, search_lang, cache):
    skey = 't|%s' % _tmdb_norm(show)
    srec = cache.get(skey) or {}
    tid = srec.get('tmdb_id')
    if not tid:
        data = _tmdb_get('/search/tv', {'query': show, 'language': search_lang})
        if not data:
            return None
        hit = _tmdb_best(data.get('results'), show, None)
        if hit is None:
            return {'err': int(time.time())}
        tid = hit.get('id')
        srec = {'tmdb_id': tid, 'plot': (hit.get('overview') or '').strip(),
                'rating': hit.get('vote_average'), 'tvshowtitle': hit.get('name') or show,
                'year': _tmdb_year(hit.get('first_air_date')),
                'premiered': hit.get('first_air_date') or None,
                'backdrop': ('https://image.tmdb.org/t/p/w1280' + hit['backdrop_path']) if hit.get('backdrop_path') else ''}
        cache[skey] = srec
    if tid and not srec.get('genre'):
        det = _tmdb_get('/tv/%s' % tid, {'language': search_lang})
        if det:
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
           'genre': srec.get('genre'), 'studio': srec.get('studio'), 'tmdb_id': tid}
    if season is not None and episode is not None and tid:
        plot = ''
        epd = None
        for lg in ('ro-RO', 'en-US'):
            d = _tmdb_get('/tv/%s/season/%s/episode/%s' % (tid, season, episode), {'language': lg})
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
            if epd.get('air_date'):
                rec['premiered'] = epd['air_date']
            if epd.get('runtime'):
                rec['duration'] = int(epd['runtime']) * 60
    else:
        rec['plot'] = srec.get('plot', '')
        if srec.get('premiered'):
            rec['premiered'] = srec['premiered']
    return rec if rec.get('plot') else {'err': int(time.time())}


def _tmdb_start_background(kind, url, lang, group=-1):
    try:
        if os.path.exists(_TMDB_FLAG_FILE) and time.time() - os.path.getmtime(_TMDB_FLAG_FILE) < 1800:
            return
        with open(_TMDB_FLAG_FILE, 'w') as f:
            f.write(str(int(time.time())))
    except Exception:
        pass
    xbmc.executebuiltin('RunPlugin({0}?mode=92&kind={1}&url={2}&lang={3}&group={4})'.format(
        sys.argv[0], kind, urllib.parse.quote_plus(url), lang, group))


def _tmdb_background(kind, url, lang, group=-1):
    """Background fill (mode=92): fetch TMDB data for every VOD item of the
    opened list that neither the cache nor TMDbHelper's DB already has.
    When a group was opened (mode=10), that group's items go first so the
    synopses appear where the user is actually browsing."""
    cache = _tmdb_cache_load()
    helper = _tmdb_helper_index()
    n = 0
    try:
        chList = LoadM3u(url, 0) or []
        if group is not None and group >= 0:
            # doar grupul deschis: se termina repede si sinopsesele apar exact
            # acolo unde se uita utilizatorul (restul grupurilor se completeaza
            # cand sunt deschise)
            grouped = []
            gpos = {}
            if makeGroups:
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
            chList = grouped[group] if 0 <= group < len(grouped) else []
        for channel in chList:
            if not IsVodChannel(channel):
                continue
            name = channel.get('display_name') or ''
            keys = []
            try:
                if kind == 'movie':
                    title, year = _tmdb_parse_movie(name)
                    if not title:
                        continue
                    keys = _tmdb_keys(channel, 'movie')
                    key = keys[0]
                    curr = None
                    curr_key = None
                    for k in keys:
                        if cache.get(k) and cache[k].get('plot'):
                            curr = cache[k]
                            curr_key = k
                            break
                    if curr:
                        # backfill TriPanel fields into pre-existing cache entries
                        if curr.get('tmdb_id') and not curr.get('genre'):
                            det = _tmdb_fetch_movie_details(curr['tmdb_id'], lang)
                            if det:
                                curr.update(det)
                                cache[curr_key] = curr
                                rec = curr
                                key = curr_key
                            else:
                                continue
                        else:
                            continue
                    elif any(k in cache for k in keys) or _tmdb_norm(title) in helper['movie']:
                        continue
                    else:
                        rec = _tmdb_fetch_movie(title, year, lang)
                else:
                    show, season, episode = _tmdb_parse_episode(name)
                    if not show:
                        continue
                    keys = _tmdb_keys(channel, 'tv')
                    key = keys[0]
                    curr = None
                    curr_key = None
                    for k in keys:
                        if cache.get(k) and cache[k].get('plot'):
                            curr = cache[k]
                            curr_key = k
                            break
                    if curr and not curr.get('genre'):
                        fresh = _tmdb_fetch_episode(show, season, episode, lang, cache)
                        if fresh and fresh.get('plot'):
                            for k2, v2 in fresh.items():
                                if v2 not in (None, ''):
                                    curr[k2] = v2
                            cache[curr_key] = curr
                            rec = curr
                            key = curr_key
                        else:
                            continue
                    elif curr:
                        continue
                    elif any(k in cache for k in keys):
                        continue
                    elif season is not None and episode is not None and \
                            (_tmdb_norm(show), season, episode) in helper['episode'] and \
                            (helper['episode'][(_tmdb_norm(show), season, episode)] or {}).get('genre'):
                        continue
                    else:
                        rec = _tmdb_fetch_episode(show, season, episode, lang, cache)
            except Exception:
                rec = {'err': int(time.time())}
            cache[key] = rec if rec is not None else {'err': int(time.time())}
            if isinstance(cache.get(key), dict) and cache[key].get('plot'):
                for k in keys:
                    if k != key:
                        cache[k] = cache[key]
            n += 1
            if n % 20 == 0:
                _tmdb_cache_save(cache)
                time.sleep(0.3)
        _tmdb_cache_save(cache)
        xbmc.log('[{0}] TMDB pairing: {1} new entries cached (kind={2})'.format(AddonID, n, kind), 2)
        # daca utilizatorul e tot in lista, reincarca sa apara sinopsesele -
        # doar cand s-a adaugat ceva nou si nu am reincarcat recent aceeasi lista
        # (altfel reincarcarea reporneste completarea la infinit)
        try:
            folder = xbmc.getInfoLabel('Container.FolderPath') or ''
            if n and folder.startswith('plugin://{0}'.format(AddonID)) \
                    and xbmc.getCondVisibility('System.IdleTime(5)'):
                home = xbmcgui.Window(10000)
                key = 'playlistbee.autorefresh.{0}'.format(
                    hashlib.md5(folder.encode('utf-8')).hexdigest()[:12])
                last = home.getProperty(key) or ''
                if not last or time.time() - float(last) > 60:
                    home.setProperty(key, str(time.time()))
                    xbmc.executebuiltin('Container.Refresh()')
        except Exception:
            pass
    except Exception as ex:
        xbmc.log('[{0}] TMDB pairing background failed: {1}'.format(AddonID, ex), 3)
    finally:
        try:
            os.unlink(_TMDB_FLAG_FILE)
        except Exception:
            pass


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


def m3uCategory(url, logos, epg, cache, mode, gListIndex=-1):
    meta = None

    chList = _dedupe_channels(LoadM3u(url, cache))
    tmdb_kind = _tmdb_list_kind(url, globals().get('name') or '') if (mode == 2 or mode == 10) else None
    tmdb_lang = _tmdb_list_lang(globals().get('name') or '', url) if tmdb_kind else ''
    if tmdb_kind:
        # Movies/TV containers unlock the content-gated views (e.g. the
        # TriPanel, view 55, whose list is only visible for
        # movies/tvshows/episodes content).
        try:
            if tmdb_kind == 'movie':
                xbmcplugin.setContent(int(sys.argv[1]), 'movies')
            elif gListIndex > -1 or not makeGroups:
                xbmcplugin.setContent(int(sys.argv[1]), 'episodes')
            else:
                xbmcplugin.setContent(int(sys.argv[1]), 'tvshows')
        except Exception:
            pass
    fastEpg = None
    _use_epg = _epg_enabled()
    if not _use_epg:
        epg = ''
    # EPG doar pentru canale IPTV: listele pur VOD (filme/seriale) nu il ating deloc
    _live_only = [c for c in chList if not IsVodChannel(c)] if (mode == 2 or mode == 10) else []
    if _use_epg and (mode == 2 or mode == 10) and not epg and _live_only:
        # order: the list's EPG -> #EXTM3U url-tvg="..." -> default EPG (epgshare01 ALL_SOURCES1)
        epg = M3uHeaderEpg(url) or DEFAULT_EPG_URL
    if _use_epg and (mode == 2 or mode == 10) and epg is not None and epg != '':
        # the EPG is not needed at group level; it is loaded only when channels are shown
        if not makeGroups or mode == 10:
            list_name = globals().get('name') or ''  # list name from the plugin parameters
            list_label = CleanName(list_name).strip('[]') if mode == 2 else ''
            if _live_only:
                fastEpg = FastEpg(epg, _live_only, list_key=url, list_label=list_label)


    groupChannels = []
    group_pos = {}   # group title -> position in groupChannels (O(1) lookup)

    for channel in chList:
        if makeGroups:
            gkey = channel.get("group_title", channel["display_name"])
            pos = group_pos.get(gkey)
            if pos is not None:
                groupChannels[pos].append(channel)
                continue
            group_pos[gkey] = len(groupChannels)
        groupChannels.append([channel])

    for idx, channels in enumerate(groupChannels):
        if gListIndex > -1 and gListIndex != idx:
            continue
        isGroupChannel = gListIndex < 0 and len(channels) > 1
        chs = [channels[0]] if isGroupChannel else channels

        for channel in chs:
            name = common.GetEncodeString(channel["display_name"]) if not isGroupChannel else common.GetEncodeString(channel.get("group_title", channel["display_name"]))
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
                    epg_icon, now_next = fastEpg.get(channel["display_name"])
                    if image == "" and epg_icon:
                        image = epg_icon
                    if now_next:
                        title2nd = ''
                        t2len = 0
                        for n, (start, stop, title) in enumerate(now_next):
                            title = title.replace('&quot;', '`').replace('&amp;', ' & ')
                            ebgn = time.strftime('%H:%M', time.localtime(start))
                            eend = time.strftime('%H:%M', time.localtime(stop))
                            stmp = '%s–%s' % (ebgn, eend)
                            t2len += len(stmp) + len(title) + 10
                            # Same colours/format as the Bee TV widget EPG
                            # (StreamsPro): Acum darkorange, Urmeaza gold.
                            # EPG shown as the name's second line (initial
                            # location, visible in the list layouts) and also
                            # in Label2/Plot for templates that render them.
                            if n == 0:
                                title2nd += ' [COLOR darkorange]Now: %s[/COLOR]' % title
                                plot += '[COLOR darkorange]Now: %s  %s[/COLOR]' % (stmp, title)
                                epg_label2 = '[COLOR darkorange]Now: %s[/COLOR]' % title
                            else:
                                title2nd += ' [COLOR gold]Next: %s[/COLOR]' % title
                                plot += '\n[COLOR gold]Next: %s  %s[/COLOR]' % (stmp, title)
                        name = '[B]%s[/B]\n%s' % (name.ljust(int(t2len * 1.65)), title2nd)

                if logos is not None and logos != '' and image != "" and not image.startswith('http'):
                    image = logos + image
                tmdb_info = None
                tmdb_id = ''
                tmdb_dbtype = ''
                tmdb_season = ''
                tmdb_episode = ''
                if tmdb_kind and IsVodChannel(channel):
                    rec = _tmdb_lookup(channel, tmdb_kind)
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
                AddDir(name, chUrl, 3, image, epg=epg, index=-1, isFolder=False, IsPlayable=True, plot=plot, fanart=fanart, listurl=url, label2=epg_label2, info=tmdb_info,
                       tmdbid=tmdb_id, tmdbquery=(channel.get('display_name') or '') if tmdb_kind else '',
                       dbtype=tmdb_dbtype, season=tmdb_season, episode=tmdb_episode)


    if tmdb_kind:
        # Default view for Movies/ShowTV selections: TriPanel (55). The
        # skin onload in MyVideoNav guarantees it after a skin reload;
        # this makes it apply on the very next directory open.
        try:
            xbmc.executebuiltin('Container.SetViewMode(55)')
        except Exception:
            pass
    if tmdb_kind and (mode == 10 or not makeGroups):
        _tmdb_start_background(tmdb_kind, url, tmdb_lang, gListIndex if mode == 10 else -1)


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
    """StreamWatcher preia reconectarea doar daca merita: e instalat impreuna cu
    TMDbHelper (cerinta build-ului) si e configurat sa monitorizeze playlistbee."""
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
        replay = _plugin_replay_url(self.plugin_url, skipurl=skip,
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
    # Failover: probe this address and same-channel alternatives before
    # resolving, so a dead address never reaches Kodi's player (which
    # would show its "Playback failed" dialog). skipurl is the address
    # StreamWatcher gave up on after its retries: try the next location.
    try:
        _cands = _failover_candidates(name, url, listurl)
    except Exception:
        _cands = [url]
    if skipurl:
        _cands = [c for c in _cands if c != skipurl] or [url]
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
           tmdbid='', tmdbquery='', dbtype='', season='', episode=''):
    urlParams = {'name': name, 'url': url, 'mode': mode, 'iconimage': iconimage, 'logos': logos, 'epg': epg, 'cache': cacheMin, 'uuid': uuid}
    if listurl:
        urlParams['listurl'] = listurl

    liz = xbmcgui.ListItem(name, iconimage, iconimage)
    if label2:
        liz.setLabel2(label2)
    liz.setArt({'icon': iconimage, 'thumb': iconimage})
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

    elif mode == 91:
        # "Update EPG now" -> Yes/No: Yes = install/update EPG, No = work without EPG
        _epg_now = _epg_enabled()
        _choice = xbmcgui.Dialog().yesno(
            "Update EPG now",
            "EPG is currently: {0}\n\nYes = install and use EPG (update now)\nNo = work without EPG".format("Yes" if _epg_now else "No"),
            nolabel="No", yeslabel="Yes")
        if _choice:
            Addon.setSetting("epgEnabled", "true")
            BuildFastEpg(DEFAULT_EPG_URL, force=True)
        else:
            Addon.setSetting("epgEnabled", "false")
            xbmcgui.Dialog().notification(AddonName, "EPG disabled. The addon works without EPG.", icon, 4000, False)
        xbmc.executebuiltin("Container.Refresh()")

    elif mode == 92:
        _tmdb_background(params.get('kind', 'movie'), params.get('url', ''), params.get('lang', 'en-US'), int(params.get('group') or -1))

    elif mode == 93:
        PlayTrailer(params)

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