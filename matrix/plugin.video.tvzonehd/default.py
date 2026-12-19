# -*- coding: utf-8 -*-
import sys
import re
import html
import json
import os
import time
import gzip
import xml.etree.ElementTree as ET
from datetime import datetime
from urllib.parse import urljoin, urlparse, parse_qsl, urlencode
from urllib.request import Request, build_opener, HTTPCookieProcessor
from urllib.error import HTTPError
from urllib.request import urlopen
from http.cookiejar import CookieJar

from resources.lib.tvz_cloak import unmask_url

import xbmc
import xbmcgui
import xbmcplugin
import xbmcaddon
import xbmcvfs

BASE = "https://www.tvzonehd.com/"
PROGRAM_URL = "https://www.tvzonehd.com/program-tv"
STREAM_API = "https://www.tvzonehd.com/api/epg-state"

HANDLE = int(sys.argv[1])
PLUGIN_URL = sys.argv[0]
ADDON = xbmcaddon.Addon()
PROFILE = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
FAV_FILE = os.path.join(PROFILE, "favorites.json")

EPG_URL = "https://epgshare01.online/epgshare01/epg_ripper_RO1.xml.gz"
EPG_GZ_FILE = os.path.join(PROFILE, "epg_ripper_RO1.xml.gz")
EPG_INDEX_FILE = os.path.join(PROFILE, "epg_ro1_index_v3.json")
EPG_DOWNLOAD_MAX_AGE = 6 * 60 * 60
EPG_INDEX_MAX_AGE = 30 * 60
EPG_FUTURE_HOURS = 30

_EPG_MEMORY = None
_EPG_MEMORY_AT = 0.0

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/151.0.0.0 Safari/537.36"
)

COOKIEJAR = CookieJar()
OPENER = build_opener(HTTPCookieProcessor(COOKIEJAR))

RESERVED = {
    "", "blog", "despre", "contact", "confidentialitate", "dmca",
    "program-tv", "meciuri-live", "multi-tv", "acum-la-tv",
    "embed.php", "embed", "stream.php", "chat-api.php",
    "login", "register", "search", "sitemap.xml", "robots.txt",
    "terms", "termeni", "cookies", "privacy", "api"
}

FALLBACK = [
    ("Acasa Gold", "https://www.tvzonehd.com/acasa-gold", ""),
    ("Acasa TV", "https://www.tvzonehd.com/acasa-tv", ""),
    ("AMC", "https://www.tvzonehd.com/amc", ""),
    ("Antena 1", "https://www.tvzonehd.com/antena-1", ""),
    ("Antena Sport", "https://www.tvzonehd.com/antenasport", ""),
    ("AXN", "https://www.tvzonehd.com/axn-hd", ""),
    ("Digi 24", "https://www.tvzonehd.com/digi24", ""),
    ("Digi Sport 1", "https://www.tvzonehd.com/dsp1", ""),
    ("Digi Sport 2", "https://www.tvzonehd.com/digisp2", ""),
    ("Digi Sport 3", "https://www.tvzonehd.com/digi-sport-3", ""),
    ("Digi Sport 4", "https://www.tvzonehd.com/digi-sport-4", ""),
    ("Discovery", "https://www.tvzonehd.com/discovery", ""),
    ("Disney Channel", "https://www.tvzonehd.com/disney-channel", ""),
    ("Etno TV", "https://www.tvzonehd.com/etno-tv", ""),
    ("Eurosport 1", "https://www.tvzonehd.com/eurosport-1", ""),
    ("Favorit TV", "https://www.tvzonehd.com/favorit-tv", ""),
    ("Favorit 2", "https://www.tvzonehd.com/favorit-2", ""),
    ("HBO", "https://www.tvzonehd.com/hbo", ""),
    ("Kanal D", "https://www.tvzonehd.com/kanal-d", ""),
    ("National Geographic", "https://www.tvzonehd.com/national-geographic", ""),
    ("Prima History", "https://www.tvzonehd.com/primahistory", ""),
    ("Prima Sport 1", "https://www.tvzonehd.com/primasp1", ""),
    ("Prima Sport 2", "https://www.tvzonehd.com/primasp2", ""),
    ("Prima Sport 3", "https://www.tvzonehd.com/primasp3", ""),
    ("PRO Arena", "https://www.tvzonehd.com/pro-arena", ""),
    ("PRO Cinema", "https://www.tvzonehd.com/procinema", ""),
    ("PRO TV", "https://www.tvzonehd.com/protv", ""),
    ("TVR 1", "https://www.tvzonehd.com/tvr1", ""),
]

BAD_NAMES = {
    "instalează", "instaleaza", "program", "pagina", "live", "vezi", "detalii",
    "home", "acasă", "acasa", "citeste", "citește", "mai mult", "mai multe"
}

ROOT_ORDER = [
    "Favorite",
    "Căutare canale",
    "Toate canalele",
    "Generaliste",
    "Filme & Seriale",
    "Știri",
    "Sport",
    "Documentare",
    "Copii",
    "Muzică",
    "Religioase",
    "Internaționale",
    "Diverse",
]

CATEGORY_ICONS = {
    "Favorite": "DefaultFavourites.png",
    "Căutare canale": "DefaultAddonsSearch.png",
    "Toate canalele": "DefaultFolder.png",
    "Generaliste": "DefaultTVShows.png",
    "Filme & Seriale": "DefaultMovies.png",
    "Știri": "DefaultAddonNews.png",
    "Sport": "DefaultGenre.png",
    "Documentare": "DefaultAddonVideo.png",
    "Copii": "DefaultFolder.png",
    "Muzică": "DefaultMusicSongs.png",
    "Religioase": "DefaultFolder.png",
    "Internaționale": "DefaultFolder.png",
    "Diverse": "DefaultFolder.png",
}

def log(msg, level=xbmc.LOGINFO):
    # Keep useful diagnostics in Kodi's log without exposing temporary stream
    # tokens that may appear in request URLs or upstream exception messages.
    def redact_url(match):
        try:
            parsed = urlparse(match.group(0).rstrip(".,);]"))
            safe = "{}://{}{}".format(parsed.scheme, parsed.netloc, parsed.path)
            return safe + (match.group(0)[len(match.group(0).rstrip(".,);]")):])
        except Exception:
            return "<url redacted>"

    try:
        safe_msg = re.sub(r"https?://[^\s]+", redact_url, str(msg))
        xbmc.log("[TVZoneHD] {}".format(safe_msg), level)
    except Exception:
        pass

def ensure_profile():
    try:
        if not xbmcvfs.exists(PROFILE):
            xbmcvfs.mkdirs(PROFILE)
    except Exception as e:
        log("ensure_profile error: {}".format(e), xbmc.LOGWARNING)

def browser_get_headers(referer=None):
    h = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "ro-RO,ro;q=0.9,en-US;q=0.8,en;q=0.7",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "same-origin" if referer else "none",
    }
    if referer:
        h["Referer"] = referer
    return h

def stream_post_headers(page_url):
    return {
        "User-Agent": UA,
        "Accept": "*/*",
        "Accept-Language": "ro-RO,ro;q=0.9,en-US;q=0.8,en;q=0.7",
        "Content-Type": "application/x-www-form-urlencoded",
        "Origin": "https://www.tvzonehd.com",
        "Referer": page_url,
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
        "Sec-Fetch-Site": "same-origin",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Dest": "empty",
    }

def http_get(url, referer=None, timeout=20):
    req = Request(url, headers=browser_get_headers(referer))
    log("GET {}".format(url))
    with OPENER.open(req, timeout=timeout) as r:
        data = r.read()
        charset = r.headers.get_content_charset() or "utf-8"
        text = data.decode(charset, errors="replace")
        final_url = r.geturl()
        log("GET OK {} bytes {}".format(len(data), final_url))
        return text, final_url

def http_post_stream(page_url, slug, page_token, timeout=20):
    body = urlencode({"s": slug, "pt": page_token}).encode("utf-8")
    req = Request(
        STREAM_API,
        data=body,
        headers=stream_post_headers(page_url),
        method="POST"
    )
    log("POST /api/epg-state for slug={}".format(slug))
    try:
        with OPENER.open(req, timeout=timeout) as response:
            raw = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
            return raw.decode(charset, errors="replace")
    except HTTPError as exc:
        log("TVZoneHD API HTTP error {}".format(exc.code), xbmc.LOGWARNING)
        raise RuntimeError("Site-ul TVZoneHD a refuzat cererea playerului (HTTP {}).".format(exc.code))


def strip_tags(s):
    s = re.sub(r"<script\b.*?</script>", " ", s, flags=re.I | re.S)
    s = re.sub(r"<style\b.*?</style>", " ", s, flags=re.I | re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()

def slug_to_name(slug):
    s = slug.strip("/").replace("-", " ").replace("_", " ")
    words = []
    for w in s.split():
        lw = w.lower()
        if lw in ("tvr", "hbo", "axn", "bbc", "mtv", "tlc", "amc", "ppv", "id", "tv", "cnn", "dw"):
            words.append(lw.upper())
        elif lw == "protv":
            words.extend(["PRO", "TV"])
        elif lw == "procinema":
            words.extend(["PRO", "Cinema"])
        elif lw == "proarena":
            words.extend(["PRO", "Arena"])
        elif lw.startswith("digisport") and lw[9:].isdigit():
            words.extend(["Digi", "Sport", lw[9:]])
        elif lw.startswith("eurosport") and lw[10:].isdigit():
            words.extend(["Eurosport", lw[10:]])
        elif lw.startswith("primasport") and lw[10:].isdigit():
            words.extend(["Prima", "Sport", lw[10:]])
        elif lw == "primahistory":
            words.extend(["Prima", "History"])
        elif lw == "acasa":
            words.append("Acasa")
        else:
            words.append(w.capitalize())
    return " ".join(words).strip()

def normalize_name(name):
    name = html.unescape(name or "")
    name = re.sub(r"\s+", " ", name).strip()
    name = re.sub(r"^\s*Vizioneaz[ăa]\s+", "", name, flags=re.I)
    name = re.sub(r"^\s*pagina\s+", "", name, flags=re.I)
    name = re.sub(r"\s+live(?:\s+online)?\s*$", "", name, flags=re.I)
    name = re.sub(r"\s+fhd(?:\s+online)?\s*$", "", name, flags=re.I)
    name = re.sub(r"\s+program\s+tv(?:\s+online)?\s*$", "", name, flags=re.I)
    name = re.sub(r"\s+online\s*$", "", name, flags=re.I)
    name = re.sub(r"\s*[-–—|•]+\s*$", "", name).strip()

    low = name.lower()
    fix = {
        "pro tv": "PRO TV",
        "pro arena": "PRO Arena",
        "pro cinema": "PRO Cinema",
        "acasa tv": "Acasa TV",
        "acasa gold": "Acasa Gold",
        "prima tv": "Prima TV",
        "kanal d": "Kanal D",
        "tvr 1": "TVR 1",
        "tvr 2": "TVR 2",
        "hbo": "HBO",
        "hbo 2": "HBO 2",
        "hbo 3": "HBO 3",
        "tlc": "TLC",
        "amc": "AMC",
        "axn": "AXN",
        "digi 24": "Digi 24",
        "digi24": "Digi 24",
        "tvr info": "TVR Info",
        "tvrinfo": "TVR Info",
        "tvr folclor": "TVR Folclor",
        "tvrfolclor": "TVR Folclor",
        "tvrfolclorr": "TVR Folclor",
        "digi world": "Digi World",
        "digi life": "Digi Life",
        "tvr 3": "TVR 3",
        "tvr info": "TVR Info",
        "etno tv": "Etno TV",
        "favorit tv": "Favorit TV",
        "favorit 2": "Favorit 2",
    }
    if low in fix:
        name = fix[low]
    return name.strip()

def is_bad_name(name):
    if not name:
        return True
    low = name.strip().lower()
    if low in BAD_NAMES:
        return True
    if len(low) <= 2:
        return True
    if low.startswith(("instalează", "instaleaza", "program ", "pagina ")):
        return True
    return False

def is_channel_url(href):
    try:
        u = urljoin(BASE, html.unescape(href))
        p = urlparse(u)
    except Exception:
        return None
    if p.scheme not in ("http", "https"):
        return None
    if p.netloc.lower() not in ("www.tvzonehd.com", "tvzonehd.com"):
        return None
    path = p.path.strip("/")
    if not path or "/" in path:
        return None
    low = path.lower()
    if low in RESERVED:
        return None
    if low.startswith(("blog", "embed", "api-", "api_", "admin")):
        return None
    if re.search(r"\.(?:css|js|png|jpg|jpeg|gif|webp|svg|ico|xml|json|txt|php)$", low, re.I):
        return None
    return "https://www.tvzonehd.com/" + path

def extract_icon_url(open_tag, inner, page_url):
    blob = open_tag + " " + inner
    patterns = [
        r'<img\b[^>]*\bdata-src\s*=\s*["\']([^"\']+)["\']',
        r'<img\b[^>]*\bsrc\s*=\s*["\']([^"\']+)["\']',
        r'background-image\s*:\s*url\((["\']?)([^)"\']+)\1\)',
    ]
    for pat in patterns:
        m = re.search(pat, blob, re.I | re.S)
        if not m:
            continue
        val = m.group(1 if "background-image" not in pat else 2)
        val = html.unescape(val).strip()
        if not val:
            continue
        icon = urljoin(page_url, val)
        low = icon.lower()
        if any(x in low for x in ("favicon", "logo-tvzone", "placeholder", "loader")):
            continue
        return icon
    return ""

def name_from_anchor(open_tag, inner, url):
    for key in ("data-name", "data-title", "aria-label", "title"):
        m = re.search(r'\b' + re.escape(key) + r'\s*=\s*["\']([^"\']+)["\']', open_tag, re.I)
        if m:
            val = normalize_name(strip_tags(m.group(1)))
            if not is_bad_name(val):
                return val

    m = re.search(r'<img\b[^>]*\balt\s*=\s*["\']([^"\']+)["\']', inner, re.I | re.S)
    if m:
        val = normalize_name(strip_tags(m.group(1)))
        if not is_bad_name(val):
            return val

    for tag in ("h1", "h2", "h3", "h4", "strong", "b", "span"):
        m = re.search(r'<' + tag + r'\b[^>]*>(.*?)</' + tag + r'>', inner, re.I | re.S)
        if m:
            val = normalize_name(strip_tags(m.group(1)))
            if not is_bad_name(val):
                return val

    text = normalize_name(strip_tags(inner))
    if not is_bad_name(text) and len(text) <= 80:
        return text

    return slug_to_name(urlparse(url).path.strip("/"))

def parse_channel_links(src):
    found = {}
    for m in re.finditer(
        r'(<a\b[^>]*\bhref\s*=\s*["\']([^"\']+)["\'][^>]*>)(.*?)</a>',
        src, re.I | re.S
    ):
        open_tag = m.group(1)
        href = m.group(2)
        inner = m.group(3)
        url = is_channel_url(href)
        if not url:
            continue

        name = normalize_name(name_from_anchor(open_tag, inner, url))
        if is_bad_name(name):
            continue
        icon = extract_icon_url(open_tag, inner, url)

        existing = found.get(url)
        if not existing:
            found[url] = {"name": name, "icon": icon}
        else:
            if len(name) < len(existing["name"]) and not is_bad_name(name):
                existing["name"] = name
            if not existing.get("icon") and icon:
                existing["icon"] = icon
    return found

def scrape_all_channels():
    src_program, _ = http_get(PROGRAM_URL, BASE)
    found = parse_channel_links(src_program)

    try:
        src_home, _ = http_get(BASE)
        extra = parse_channel_links(src_home)
        for url, info in extra.items():
            if url not in found:
                found[url] = info
            else:
                if not found[url].get("icon") and info.get("icon"):
                    found[url]["icon"] = info["icon"]
    except Exception as e:
        log("Homepage supplement failed: {}".format(e), xbmc.LOGWARNING)

    for name, url, icon in FALLBACK:
        found.setdefault(url, {"name": name, "icon": icon})

    # Canale importante forțate explicit.
    # TVZoneHD folosește aceste URL-uri/slugs exacte; nu depindem de textul
    # extras automat din cardurile Program TV.
    forced_channels = [
        ("Digi 24", "https://www.tvzonehd.com/digi24"),
        ("Antena Sport", "https://www.tvzonehd.com/antenasport"),
        ("Digi Sport 1", "https://www.tvzonehd.com/dsp1"),
        ("Digi Sport 2", "https://www.tvzonehd.com/digisp2"),
        ("Prima Sport 1", "https://www.tvzonehd.com/primasp1"),
        ("Prima Sport 2", "https://www.tvzonehd.com/primasp2"),
        ("Prima Sport 3", "https://www.tvzonehd.com/primasp3"),
        ("TVR Info", "https://www.tvzonehd.com/tvrinfo"),
        ("TVR Folclor", "https://www.tvzonehd.com/tvrfolclorr"),
        ("TVR 3", "https://www.tvzonehd.com/tvr-3"),
    ]
    for forced_name, forced_url in forced_channels:
        forced_key = re.sub(r"[^a-z0-9]+", "", forced_name.lower())
        for old_url, old_info in list(found.items()):
            old_key = re.sub(
                r"[^a-z0-9]+", "",
                normalize_name(old_info.get("name", "")).lower()
            )
            if old_url != forced_url and old_key == forced_key:
                found.pop(old_url, None)
        old_icon = found.get(forced_url, {}).get("icon", "")
        found[forced_url] = {"name": forced_name, "icon": old_icon}

    items = []
    seen_names = set()

    for url, info in found.items():
        name = normalize_name(info.get("name", ""))
        if name.lower().startswith("pagina "):
            name = normalize_name(name[7:])
        if is_bad_name(name):
            continue

        key = name.lower()
        if key in seen_names:
            continue
        seen_names.add(key)
        items.append((name, url, info.get("icon", "")))

    items.sort(key=lambda x: x[0].lower())
    log("CHANNELS FOUND {}".format(len(items)))
    return items

def classify_channel(name, url=""):
    n = (name or "").lower()
    u = (url or "").lower()

    # fixuri explicite cerute. Verificăm și URL-ul pentru ca încadrarea
    # să funcționeze chiar dacă TVZoneHD schimbă forma numelui afișat.
    if any(x in n for x in ("etno tv", "favorit tv", "favorit 2")):
        return "Muzică"
    if "tvr folclor" in n or "/tvrfolclorr" in u or "/tvrfolclor" in u:
        return "Muzică"
    if "pro arena" in n or "/pro-arena" in u:
        return "Sport"
    if "digi 24" in n or "/digi24" in u:
        return "Știri"
    if "tvr info" in n or "/tvrinfo" in u:
        return "Știri"
    if "tvr 3" in n or "/tvr-3" in u:
        return "Generaliste"

    generaliste_explicit = [
        "antena 1", "antena1",
        "antena stars", "antenastars",
        "moldova 1", "moldova1",
        "moldova 2", "moldova2",
        "national 24 plus", "national24plus",
        "national tv 2", "nationaltv2",
        "tele7abc", "tele 7 abc",
        "tvr cultural", "tvrcultural",
        "tvr international", "tvrinternational"
    ]
    if any(k in n or k in u for k in generaliste_explicit):
        return "Generaliste"

    # Încadrări explicite
    music_explicit = [
        "atomic", "balcan tv", "balcantv", "emi tv", "emitv",
        "hora tv", "horatv", "impact dance", "impactdance",
        "impact manele", "impactmanele", "lira tv", "liratv",
        "mezzo", "moozdance", "mooz dance",
        "muzicchannel", "muzic channel", "musicchannel", "music channel",
        "parti mix", "party mix", "partymix",
        "rapsodia", "rocktv", "rock tv",
        "traditional tv", "traditionaltv"
    ]
    if any(k in n or k in u for k in music_explicit):
        return "Muzică"

    movies_explicit = [
        "bollywood tv", "bollywoodtv", "cinewow",
        "commando tv", "commandotv",
        "viasat kino", "viasatkino",
        "western", "nostalgia"
    ]
    if any(k in n or k in u for k in movies_explicit):
        return "Filme & Seriale"

    doc_explicit = [
        "davinci", "da vinci", "descopera", "descoperă",
        "digilife", "digi life", "digiworld", "digi world",
        "exploris",
        "fishing hunting", "fishing & hunting", "fishingandhunting",
        "lovenature", "love nature",
        "medikatv", "medika tv",
        "natgeopeople", "nat geo people", "national geographic people",
        "natgeopple", "/natgeopple",
        "hgtv", "hg tv",
        "paprika", "tlc"
    ]
    if any(k in n or k in u for k in doc_explicit):
        return "Documentare"

    if "prima 4k" in n or "prima4k" in n or "/prima4k" in u or "/prima-4k" in u:
        return "Sport"

    sport_keys = [
        "sport", "eurosport", "look sport", "fight", "digi sport", "prima sport",
        "telekom sport", "orange sport", "sport extra", "arena sport", "match",
        "motorvision", "meci", "tennis", "pro arena"
    ]
    movies_keys = [
        "hbo", "cinema", "film", "movie", "comedy", "amc", "axn", "diva",
        "pro cinema", "cinemax", "filmcafe", "paramount", "showtime", "sky showtime",
        "warner", "fox", "star channel", "thriller", "epic drama", "romance", "seriale"
    ]
    news_keys = [
        "news", "digi 24", "realitatea", "antena 3", "romania tv", "b1", "euronews",
        "cnn", "france 24", "dw", "bbc news", "al jazeera", "tvr info", "kanal d news"
    ]
    doc_keys = [
        "discovery", "national geographic", "nat geo", "history", "viasat explore",
        "viasat history", "viasat nature", "travel", "animal", "science", "crime",
        "investigation", "digi world", "digi life", "docu", "documentar"
    ]
    kids_keys = [
        "cartoon", "disney", "nick", "nickelodeon", "boomerang", "minimax", "duck tv",
        "jimjam", "tralala", "tom and jerry", "junior", "kids", "desene", "cartoonito"
    ]
    music_keys = [
        "music", "mtv", "kiss tv", "zu tv", "music channel", "tequila", "taraf", "party",
        "folk", "folclor", "utv", "magic tv", "hit", "etno", "favorit"
    ]
    religion_keys = [
        "trinitas", "cred", "speranta", "hope", "alfa omega", "relig", "orthodox",
        "angelus", "catholica"
    ]
    international_keys = [
        "bbc", "cnn", "france 24", "dw", "rai", "tv5", "cctv", "cgtn", "bloomberg",
        "sky news", "al jazeera", "rtl", "arte", "nhk"
    ]

    if any(k in n or k in u for k in news_keys):
        return "Știri"
    if any(k in n or k in u for k in sport_keys):
        return "Sport"
    if any(k in n or k in u for k in movies_keys):
        return "Filme & Seriale"
    if any(k in n or k in u for k in doc_keys):
        return "Documentare"
    if any(k in n or k in u for k in kids_keys):
        return "Copii"
    if any(k in n or k in u for k in music_keys):
        return "Muzică"
    if any(k in n or k in u for k in religion_keys):
        return "Religioase"
    if any(k in n or k in u for k in international_keys):
        return "Internaționale"

    generaliste_keys = [
        "pro tv", "antena 1", "kanal d", "prima tv", "acasa", "tvr 1", "tvr 2", "tvr 3",
        "national tv", "happy channel", "etno", "favorit", "metropola",
        "neptun", "tele 7", "aleph", "prima", "nașul", "nasul"
    ]
    if any(k in n or k in u for k in generaliste_keys):
        return "Generaliste"

    return "Diverse"

def build_categories(channels):
    cats = {
        "Generaliste": [],
        "Filme & Seriale": [],
        "Știri": [],
        "Sport": [],
        "Documentare": [],
        "Copii": [],
        "Muzică": [],
        "Religioase": [],
        "Internaționale": [],
        "Diverse": [],
    }
    for item in channels:
        name, url, icon = item
        cats[classify_channel(name, url)].append(item)
    for cat in cats:
        cats[cat].sort(key=lambda x: x[0].lower())
    return cats

def extract_player_data(page_html):
    slug = None
    token = None
    for pat in (
        r"\bvar\s+_slug\s*=\s*['\"]([^'\"]+)['\"]",
        r"\b_slug\s*=\s*['\"]([^'\"]+)['\"]",
    ):
        m = re.search(pat, page_html, re.I)
        if m:
            slug = html.unescape(m.group(1)).strip()
            break
    for pat in (
        r"\b_pageToken\s*=\s*['\"]([^'\"]+)['\"]",
        r"\bpageToken\s*[:=]\s*['\"]([^'\"]+)['\"]",
    ):
        m = re.search(pat, page_html, re.I)
        if m:
            token = html.unescape(m.group(1)).strip()
            break
    return slug, token

def resolve_from_api(page_url):
    page_html, final_page = http_get(page_url, BASE)
    slug, token = extract_player_data(page_html)
    if not slug or not token:
        raise RuntimeError(
            "Pagina canalului nu a furnizat datele playerului (_slug/_pageToken)."
        )

    try:
        data = json.loads(http_post_stream(final_page, slug, token))
    except RuntimeError:
        raise
    except Exception:
        raise RuntimeError("Răspunsul playerului TVZoneHD nu este JSON valid.")

    stream_url = unmask_url(data)
    if not stream_url:
        message = data.get("error") or data.get("message") or data.get("msg") or ""
        if message:
            raise RuntimeError("TVZoneHD nu a pornit playerul: {}".format(str(message)[:240]))
        raise RuntimeError("TVZoneHD a trimis un răspuns pe care pluginul nu îl poate decoda.")
    log("Player API returned a decodable stream URL")

    parsed = urlparse(stream_url)
    if parsed.scheme != "https" or parsed.hostname != "akamaisqli.app":
        raise RuntimeError("Playerul a trimis o adresă de streaming neașteptată.")
    return stream_url, final_page


def kodi_stream_url(stream_url, page_url):
    proxy = "http://127.0.0.1:17893/playlist"
    return proxy + "?" + urlencode({"u": stream_url, "r": page_url})


def plugin_url(**kwargs):
    return PLUGIN_URL + "?" + urlencode(kwargs)

def load_favorites():
    ensure_profile()
    try:
        if not xbmcvfs.exists(FAV_FILE):
            return []
        f = xbmcvfs.File(FAV_FILE)
        data = f.read()
        f.close()
        if not data:
            return []
        return json.loads(data)
    except Exception as e:
        log("load_favorites error: {}".format(e), xbmc.LOGWARNING)
        return []

def save_favorites(favs):
    ensure_profile()
    try:
        f = xbmcvfs.File(FAV_FILE, "w")
        f.write(json.dumps(favs, ensure_ascii=False))
        f.close()
        return True
    except Exception as e:
        log("save_favorites error: {}".format(e), xbmc.LOGWARNING)
        return False

def is_favorite(url):
    favs = load_favorites()
    return url in favs

def toggle_favorite(url, name):
    favs = load_favorites()
    added = False
    removed = False
    if url in favs:
        favs = [x for x in favs if x != url]
        removed = True
    else:
        favs.append(url)
        added = True
    save_favorites(favs)

    if added:
        xbmcgui.Dialog().notification("TVZoneHD", "Adăugat la Favorite: {}".format(name), xbmcgui.NOTIFICATION_INFO, 2500)
    elif removed:
        xbmcgui.Dialog().notification("TVZoneHD", "Scos din Favorite: {}".format(name), xbmcgui.NOTIFICATION_INFO, 2500)


def _file_age(path):
    try:
        if not os.path.exists(path):
            return None
        return max(0.0, time.time() - os.path.getmtime(path))
    except Exception:
        return None

def _atomic_write_bytes(path, data):
    ensure_profile()
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)

def _atomic_write_text(path, text):
    ensure_profile()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)

def _download_epg_if_needed():
    age = _file_age(EPG_GZ_FILE)
    if age is not None and age < EPG_DOWNLOAD_MAX_AGE:
        return True

    try:
        req = Request(
            EPG_URL,
            headers={
                "User-Agent": UA,
                "Accept": "application/octet-stream,*/*;q=0.8",
                "Referer": "https://epgshare01.online/",
                "Cache-Control": "no-cache",
            }
        )
        with OPENER.open(req, timeout=25) as r:
            data = r.read()
        if not data or len(data) < 1000:
            raise RuntimeError("EPG gol")
        _atomic_write_bytes(EPG_GZ_FILE, data)
        return True
    except Exception as e:
        log("EPG download error: {}".format(e), xbmc.LOGWARNING)
        return os.path.exists(EPG_GZ_FILE)

def _xmltv_timestamp(value):
    if not value:
        return None
    raw = value.strip()
    parts = raw.split()
    stamp = parts[0]
    zone = parts[1] if len(parts) > 1 else ""

    try:
        if len(stamp) >= 14:
            base = stamp[:14]
            if zone and re.match(r"^[+-]\d{4}$", zone):
                dt = datetime.strptime(base + zone, "%Y%m%d%H%M%S%z")
                return int(dt.timestamp())
            dt = datetime.strptime(base, "%Y%m%d%H%M%S")
            return int(time.mktime(dt.timetuple()))

        if len(stamp) >= 12:
            base = stamp[:12]
            if zone and re.match(r"^[+-]\d{4}$", zone):
                dt = datetime.strptime(base + zone, "%Y%m%d%H%M%z")
                return int(dt.timestamp())
            dt = datetime.strptime(base, "%Y%m%d%H%M")
            return int(time.mktime(dt.timetuple()))
    except Exception:
        return None
    return None

def _epg_key(value):
    s = html.unescape(value or "").lower().strip()
    s = re.sub(r"\.ro$", "", s, flags=re.I)
    s = re.sub(r"\.(?:hd|fhd|uhd)$", "", s, flags=re.I)
    s = re.sub(r"\b(?:hd|fhd|uhd)\b", "", s, flags=re.I)
    s = re.sub(r"[^a-z0-9]+", "", s)
    return s

EPG_NAME_ALIASES = {
    "acasatv": "acasa",
    "favorittv": "favorit",
    "discovery": "discoverychannel",
    "discoverychannel": "discoverychannel",
    "nationalgeographicwild": "nationalgeographicwild",
    "natgeowild": "nationalgeographicwild",
    "natgeopeople": "natgeopeople",
    "nationalgeographicpeople": "natgeopeople",
    "digi24": "digi24",
    "protv": "protv",
    "procinema": "procinema",
    "proarena": "proarena",
    "antena1": "antena1",
    "antena3cnn": "antena3cnn",
    "antenastars": "antenastars",
    "tvrinternational": "tvrinternational",
    "tvrcultural": "tvrcultural",
    "tvrfolclor": "tvrfolclor",
    "tvrinfo": "tvrinfo",
    "prima4k": "prima4k",
    "cinewow": "cinewow",
    "viasatkino": "viasatkino",
    "davinci": "davinci",
    "lovenature": "lovenature",
    "medikatv": "medikatv",
    "moozdance": "moozdance",
    "partimix": "partymix",
    "partymix": "partymix",
    "rocktv": "rocktv",
    "rapsodia": "rapsodiatv",
    "emitv": "emitv",
    "muzicchannel": "musicchannel",
    "musicchannel": "musicchannel",
    "national24plus": "national24plus",
    "hgtv": "hgtv",
    "tlc": "tlc",
}

def _channel_epg_key(channel_name):
    key = _epg_key(channel_name)
    return EPG_NAME_ALIASES.get(key, key)

def _child_text(elem, wanted):
    for child in list(elem):
        tag = child.tag
        if "}" in tag:
            tag = tag.rsplit("}", 1)[-1]
        if tag == wanted:
            return (child.text or "").strip()
    return ""

def _build_epg_index():
    if not _download_epg_if_needed():
        return {}

    now = int(time.time())
    minimum = now - 2 * 60 * 60
    maximum = now + EPG_FUTURE_HOURS * 60 * 60
    channels = {}
    source_ids = {}

    try:
        with gzip.open(EPG_GZ_FILE, "rb") as f:
            for event, elem in ET.iterparse(f, events=("end",)):
                tag = elem.tag
                if "}" in tag:
                    tag = tag.rsplit("}", 1)[-1]

                # Important: child elements such as <title> and <desc>
                # must remain intact until their parent <programme> is processed.
                if tag != "programme":
                    continue

                start = _xmltv_timestamp(elem.attrib.get("start", ""))
                stop = _xmltv_timestamp(elem.attrib.get("stop", ""))
                if start is None or stop is None or stop < minimum or start > maximum:
                    elem.clear()
                    continue

                channel_id = elem.attrib.get("channel", "")
                key = _epg_key(channel_id)
                if not key:
                    elem.clear()
                    continue

                source_ids.setdefault(key, channel_id)

                title = _child_text(elem, "title") or "Program TV"
                desc = _child_text(elem, "desc")
                item = [start, stop, title, desc]

                bucket = channels.setdefault(key, [])
                # HD + SD versions frequently contain identical listings.
                sig = (start, stop, title)
                duplicate = False
                for old in bucket[-4:]:
                    if (old[0], old[1], old[2]) == sig:
                        duplicate = True
                        break
                if not duplicate:
                    bucket.append(item)

                elem.clear()

        for key, items in channels.items():
            items.sort(key=lambda x: (x[0], x[1], x[2]))

        data = {
            "built": int(time.time()),
            "source_mtime": int(os.path.getmtime(EPG_GZ_FILE)),
            "channels": channels,
            "source_ids": source_ids,
        }
        _atomic_write_text(
            EPG_INDEX_FILE,
            json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        )
        return data
    except Exception as e:
        log("EPG parse error: {}".format(e), xbmc.LOGWARNING)
        return {}

def _load_epg_index():
    global _EPG_MEMORY, _EPG_MEMORY_AT

    now = time.time()
    if _EPG_MEMORY is not None and now - _EPG_MEMORY_AT < 5 * 60:
        return _EPG_MEMORY

    try:
        index_age = _file_age(EPG_INDEX_FILE)
        source_age = _file_age(EPG_GZ_FILE)

        rebuild = (
            index_age is None or
            index_age > EPG_INDEX_MAX_AGE or
            source_age is None
        )

        if not rebuild:
            try:
                with open(EPG_INDEX_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                source_mtime = int(os.path.getmtime(EPG_GZ_FILE))
                if int(data.get("source_mtime", 0)) != source_mtime:
                    rebuild = True
                else:
                    _EPG_MEMORY = data
                    _EPG_MEMORY_AT = now
                    return data
            except Exception:
                rebuild = True

        if rebuild:
            data = _build_epg_index()
            if data:
                _EPG_MEMORY = data
                _EPG_MEMORY_AT = now
                return data

        # If refresh failed, use any previous index.
        if os.path.exists(EPG_INDEX_FILE):
            with open(EPG_INDEX_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            _EPG_MEMORY = data
            _EPG_MEMORY_AT = now
            return data
    except Exception as e:
        log("EPG cache error: {}".format(e), xbmc.LOGWARNING)

    _EPG_MEMORY = {}
    _EPG_MEMORY_AT = now
    return {}

def _schedule_for_channel(channel_name):
    data = _load_epg_index()
    channels = data.get("channels", {}) if isinstance(data, dict) else {}
    wanted = _channel_epg_key(channel_name)

    items = channels.get(wanted, [])
    if items:
        return items

    # Conservative fallback for common naming differences.
    candidates = []
    for key, programs in channels.items():
        if len(wanted) >= 5 and (wanted == key or wanted.startswith(key) or key.startswith(wanted)):
            difference = abs(len(wanted) - len(key))
            candidates.append((difference, key, programs))
    if candidates:
        candidates.sort(key=lambda x: x[0])
        return candidates[0][2]
    return []

def epg_now_next(channel_name):
    now = int(time.time())
    items = _schedule_for_channel(channel_name)

    current = None
    nxt = None
    for item in items:
        start, stop = int(item[0]), int(item[1])
        if start <= now < stop:
            current = item
        elif start > now:
            nxt = item
            break

    if current is None:
        for item in items:
            if int(item[0]) > now:
                nxt = item
                break
    return current, nxt

def _fmt_epg_time(timestamp):
    try:
        return datetime.fromtimestamp(int(timestamp)).strftime("%H:%M")
    except Exception:
        return ""

def epg_label_and_plot(channel_name):
    current, nxt = epg_now_next(channel_name)
    label2 = ""
    lines = []

    if current:
        label2 = "Acum: {}".format(current[2])
        lines.append(
            "Acum: {}–{}  {}".format(
                _fmt_epg_time(current[0]),
                _fmt_epg_time(current[1]),
                current[2]
            )
        )

    if nxt:
        lines.append(
            "Urmează: {}–{}  {}".format(
                _fmt_epg_time(nxt[0]),
                _fmt_epg_time(nxt[1]),
                nxt[2]
            )
        )

    return label2, "\n".join(lines)

def show_epg(channel_name):
    items = _schedule_for_channel(channel_name)
    now = int(time.time())
    rows = []

    for item in items:
        start, stop, title, desc = item
        if int(stop) < now:
            continue
        prefix = "ACUM  " if int(start) <= now < int(stop) else ""
        rows.append(
            "{}{}–{}  {}".format(
                prefix,
                _fmt_epg_time(start),
                _fmt_epg_time(stop),
                title
            )
        )
        if len(rows) >= 18:
            break

    if not rows:
        xbmcgui.Dialog().notification(
            "TVZoneHD",
            "Nu există EPG disponibil pentru {}".format(channel_name),
            xbmcgui.NOTIFICATION_INFO,
            3000
        )
        return

    xbmcgui.Dialog().select(
        "Program TV — {}".format(channel_name),
        rows
    )



TV_CATEGORY_ORDER = {
    "Generaliste": 0,
    "Știri": 1,
    "Filme & Seriale": 2,
    "Sport": 3,
    "Muzică": 4,
    "Documentare": 5,
    "Copii": 6,
    "Religioase": 7,
    "Internaționale": 8,
    "Diverse": 9,
}

TV_CHANNEL_PRIORITY = [
    "TVR 1",
    "TVR 2",
    "TVR 3",
    "PRO TV",
    "Antena 1",
    "Prima TV",
    "Kanal D",
    "Antena Stars",
    "TVR Cultural",
    "TVR International",
    "Moldova 1",
    "Moldova 2",
    "National TV",
    "National 24 Plus",
    "Nationaltv2",
    "Tele7abc",

    "Digi 24",
    "TVR Info",
    "Antena 3 CNN",
    "B1 TV",
    "Romania TV",
    "Realitatea Plus",
]

def _order_key_name(value):
    s = html.unescape(value or "").lower().strip()
    s = s.replace("ș", "s").replace("ş", "s")
    s = s.replace("ț", "t").replace("ţ", "t")
    s = s.replace("ă", "a").replace("â", "a").replace("î", "i")
    s = re.sub(r"[^a-z0-9]+", "", s)
    return s

_TV_CHANNEL_PRIORITY_MAP = {
    _order_key_name(name): idx
    for idx, name in enumerate(TV_CHANNEL_PRIORITY)
}

def tv_channel_sort_key(name, page_url=""):
    category = classify_channel(name, page_url)
    category_rank = TV_CATEGORY_ORDER.get(category, 99)
    name_key = _order_key_name(name)
    preferred_rank = _TV_CHANNEL_PRIORITY_MAP.get(name_key, 9999)
    return (category_rank, preferred_rank, name_key)

def ordered_tv_channels(channels):
    normalized = []
    for channel in channels:
        if isinstance(channel, dict):
            name = str(channel.get("name", "") or "").strip()
            page = str(channel.get("url", "") or "").strip()
            icon = str(channel.get("icon", "") or "").strip()
            normalized.append((name, page, icon))
        else:
            try:
                name, page, icon = channel[:3]
            except Exception:
                continue
            normalized.append((
                str(name or "").strip(),
                str(page or "").strip(),
                str(icon or "").strip()
            ))

    normalized.sort(key=lambda ch: tv_channel_sort_key(ch[0], ch[1]))
    return normalized

IPTV_MERGE_PLAYLIST_SPECIAL = "special://profile/playlists/video/TVZoneHD.m3u"

def _epg_source_id_for_channel(channel_name):
    data = _load_epg_index()
    ids = data.get("source_ids", {}) if isinstance(data, dict) else {}
    wanted = _channel_epg_key(channel_name)

    if wanted in ids:
        return ids[wanted]

    candidates = []
    for key, source_id in ids.items():
        if len(wanted) >= 5 and (wanted == key or wanted.startswith(key) or key.startswith(wanted)):
            candidates.append((abs(len(wanted) - len(key)), source_id))

    if candidates:
        candidates.sort(key=lambda x: x[0])
        return candidates[0][1]
    return ""

def _m3u_attr(value):
    return (value or "").replace('"', "'").replace("\r", " ").replace("\n", " ").strip()

def export_iptv_merge_playlist(show_message=True):
    ensure_profile()

    try:
        channels = ordered_tv_channels(get_channels())
        # Forces the current EPG index to be present, so exact XMLTV IDs
        # can be written into tvg-id wherever EPGShare has that channel.
        _load_epg_index()

        playlist_path = xbmcvfs.translatePath(IPTV_MERGE_PLAYLIST_SPECIAL)
        playlist_dir = os.path.dirname(playlist_path)
        if playlist_dir and not os.path.exists(playlist_dir):
            os.makedirs(playlist_dir, exist_ok=True)

        lines = [
            '#EXTM3U x-tvg-url="{}"'.format(_m3u_attr(EPG_URL))
        ]

        matched_epg = 0
        exported_count = 0
        for channel in channels:
            # Lista internă TVZoneHD este (nume, url, icon).
            # Păstrăm și compatibilitate cu dict, dacă schimbăm formatul ulterior.
            if isinstance(channel, dict):
                name = str(channel.get("name", "") or "").strip()
                page = str(channel.get("url", "") or "").strip()
                icon = str(channel.get("icon", "") or "").strip()
                group = str(
                    channel.get("category", "") or classify_channel(name, page) or "TVZoneHD"
                ).strip()
            else:
                try:
                    name, page, icon = channel[:3]
                except Exception:
                    continue
                name = str(name or "").strip()
                page = str(page or "").strip()
                icon = str(icon or "").strip()
                group = classify_channel(name, page) or "TVZoneHD"

            if not name or not page:
                continue

            exported_count += 1

            tvg_id = _epg_source_id_for_channel(name)
            if tvg_id:
                matched_epg += 1

            # IPTV Simple cannot resolve plugin:// playback URLs. Give it a
            # local HTTP entry point; the add-on service resolves the page.
            play_url = "http://127.0.0.1:17893/channel?" + urlencode({"page": page})

            extinf = (
                '#EXTINF:-1 tvg-id="{tvg_id}" tvg-name="{name}" '
                'tvg-logo="{logo}" group-title="{group}",{name}'
            ).format(
                tvg_id=_m3u_attr(tvg_id),
                name=_m3u_attr(name),
                logo=_m3u_attr(icon),
                group=_m3u_attr(group),
            )

            lines.append(extinf)
            lines.append(play_url)

        data = "\n".join(lines) + "\n"
        with open(playlist_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(data)

        if show_message:
            xbmcgui.Dialog().ok(
                "TVZoneHD — IPTV Merge",
                "Playlist creat cu {} canale.\n"
                "EPG asociat pentru {} canale.\n\n"
                "Fișier:\n{}\n\n"
                "În IPTV Merge adaugă acest fișier ca playlist LOCAL.\n"
                "La EPG adaugă:\n{}".format(
                    exported_count,
                    matched_epg,
                    playlist_path,
                    EPG_URL
                )
            )
        return playlist_path

    except Exception as e:
        log("IPTV Merge export error: {}".format(e), xbmc.LOGWARNING)
        if show_message:
            xbmcgui.Dialog().ok(
                "TVZoneHD — IPTV Merge",
                "Nu am putut crea playlistul.\n\n{}".format(str(e)[:500])
            )
        return ""

def set_title(li, title):
    try:
        tag = li.getVideoInfoTag()
        tag.setTitle(title)
    except Exception:
        li.setInfo("video", {"title": title})

def set_art(li, icon_url):
    if not icon_url:
        return
    try:
        li.setArt({"thumb": icon_url, "icon": icon_url, "poster": icon_url})
    except Exception:
        pass

def add_context_menu(li, name, page_url, icon_url=""):
    if is_favorite(page_url):
        fav_label = "Scoate din Favorite"
    else:
        fav_label = "Adaugă la Favorite"

    fav_cmd = "RunPlugin({})".format(
        plugin_url(mode="toggle_favorite", page=page_url, name=name, icon=icon_url)
    )
    epg_cmd = "RunPlugin({})".format(
        plugin_url(mode="show_epg", name=name)
    )

    li.addContextMenuItems([
        (fav_label, fav_cmd),
        ("Program TV", epg_cmd),
    ])

def add_playable(label, page_url, icon_url=""):
    li = xbmcgui.ListItem(label=label)
    li.setProperty("IsPlayable", "true")
    set_title(li, label)
    set_art(li, icon_url)

    try:
        label2, plot = epg_label_and_plot(label)
        if label2:
            li.setLabel2(label2)
        if plot:
            try:
                tag = li.getVideoInfoTag()
                tag.setPlot(plot)
            except Exception:
                li.setInfo("video", {"title": label, "plot": plot})
    except Exception as e:
        log("EPG item error: {}".format(e), xbmc.LOGWARNING)

    add_context_menu(li, label, page_url, icon_url)

    xbmcplugin.addDirectoryItem(
        HANDLE,
        plugin_url(mode="play", page=page_url, name=label),
        li,
        False
    )

def add_folder(label, mode, category="", icon=""):
    li = xbmcgui.ListItem(label=label)
    try:
        li.setArt({"thumb": icon, "icon": icon, "poster": icon})
    except Exception:
        pass
    xbmcplugin.addDirectoryItem(
        HANDLE,
        plugin_url(mode=mode, category=category),
        li,
        True
    )

def add_action(label, mode, icon=""):
    li = xbmcgui.ListItem(label=label)
    try:
        li.setArt({"thumb": icon, "icon": icon, "poster": icon})
    except Exception:
        pass
    xbmcplugin.addDirectoryItem(
        HANDLE,
        plugin_url(mode=mode),
        li,
        False
    )

def get_channels():
    try:
        return scrape_all_channels()
    except Exception as e:
        log("LIST ERROR {}".format(e), xbmc.LOGWARNING)
        xbmcgui.Dialog().notification(
            "TVZoneHD",
            "Nu am putut citi lista completă; folosesc lista de rezervă.",
            xbmcgui.NOTIFICATION_WARNING,
            4000
        )
        return [(n, u, i) for (n, u, i) in FALLBACK]

def get_favorite_channels(channels):
    fav_urls = load_favorites()
    fav_set = set(fav_urls)
    selected = [item for item in channels if item[1] in fav_set]
    selected.sort(key=lambda x: x[0].lower())
    return selected

def show_root():
    xbmcplugin.setPluginCategory(HANDLE, "Categorii")
    channels = get_channels()
    cats = build_categories(channels)
    favs = get_favorite_channels(channels)

    add_folder(
        "Favorite ({})".format(len(favs)),
        mode="list_category",
        category="Favorite",
        icon=CATEGORY_ICONS.get("Favorite", "")
    )
    add_folder(
        "Căutare canale",
        mode="search_prompt",
        category="",
        icon=CATEGORY_ICONS.get("Căutare canale", "")
    )
    add_folder(
        "Toate canalele ({})".format(len(channels)),
        mode="list_category",
        category="Toate canalele",
        icon=CATEGORY_ICONS.get("Toate canalele", "")
    )

    ordered_cats = [
        "Generaliste", "Filme & Seriale", "Știri", "Sport",
        "Documentare", "Copii", "Muzică", "Religioase",
        "Internaționale", "Diverse"
    ]
    for cat in ordered_cats:
        count = len(cats.get(cat, []))
        if count <= 0:
            continue
        add_folder(
            "{} ({})".format(cat, count),
            mode="list_category",
            category=cat,
            icon=CATEGORY_ICONS.get(cat, "")
        )

    add_action(
        "IPTV Merge — Creează / actualizează playlist",
        mode="export_iptv_merge",
        icon=ADDON.getAddonInfo("icon")
    )

    xbmcplugin.endOfDirectory(HANDLE)

def show_category(category):
    channels = get_channels()
    xbmcplugin.setContent(HANDLE, "videos")
    xbmcplugin.setPluginCategory(HANDLE, category)

    if category == "Toate canalele":
        selected = channels
    elif category == "Favorite":
        selected = get_favorite_channels(channels)
    else:
        selected = build_categories(channels).get(category, [])

    for name, url, icon in selected:
        add_playable(name, url, icon)

    xbmcplugin.endOfDirectory(HANDLE)

def run_search():
    channels = get_channels()
    kb = xbmc.Keyboard("", "Caută canal")
    kb.doModal()
    if not kb.isConfirmed():
        xbmcplugin.endOfDirectory(HANDLE, succeeded=False)
        return
    query = kb.getText().strip().lower()
    if not query:
        xbmcplugin.endOfDirectory(HANDLE, succeeded=False)
        return

    results = []
    for item in channels:
        name, url, icon = item
        if query in name.lower():
            results.append(item)

    results.sort(key=lambda x: x[0].lower())
    xbmcplugin.setContent(HANDLE, "videos")
    xbmcplugin.setPluginCategory(HANDLE, "Căutare: {}".format(query))

    for name, url, icon in results:
        add_playable(name, url, icon)

    xbmcplugin.endOfDirectory(HANDLE)
    xbmcgui.Dialog().notification("TVZoneHD", "{} rezultate".format(len(results)), xbmcgui.NOTIFICATION_INFO, 2000)

def play(page_url, name):
    log("=" * 72)
    log("START PLAY {} {}".format(name, page_url))
    try:
        stream_url, referer = resolve_from_api(page_url)
        try:
            with urlopen("http://127.0.0.1:17893/health", timeout=2) as response:
                if response.read(8) != b"ok":
                    raise RuntimeError("Proxy-ul local Kodi nu răspunde corect.")
            log("Local proxy health check passed")
        except Exception:
            raise RuntimeError(
                "Proxy-ul local nu este pornit. Închide și redeschide Kodi, apoi încearcă din nou."
            )
    except Exception as e:
        log("PLAY ERROR {}".format(e), xbmc.LOGWARNING)
        xbmcgui.Dialog().ok(
            "TVZoneHD",
            "Canalul nu a pornit.\n\n{}".format(str(e)[:600])
        )
        xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
        return

    li = xbmcgui.ListItem(path=kodi_stream_url(stream_url, referer))
    li.setProperty("IsPlayable", "true")
    li.setMimeType("application/vnd.apple.mpegurl")
    li.setContentLookup(False)
    set_title(li, name or "TVZoneHD")
    xbmcplugin.setResolvedUrl(HANDLE, True, li)

def router():
    params = (
        dict(parse_qsl(sys.argv[2][1:]))
        if len(sys.argv) > 2 and sys.argv[2]
        else {}
    )

    mode = params.get("mode", "")
    if mode == "play":
        play(params.get("page", ""), params.get("name", ""))
    elif mode == "list_category":
        show_category(params.get("category", "Toate canalele"))
    elif mode == "search_prompt":
        run_search()
    elif mode == "toggle_favorite":
        toggle_favorite(params.get("page", ""), params.get("name", ""))
        xbmc.executebuiltin("Container.Refresh")
    elif mode == "show_epg":
        show_epg(params.get("name", ""))
    elif mode == "export_iptv_merge":
        export_iptv_merge_playlist(True)
    else:
        show_root()

if __name__ == "__main__":
    router()
