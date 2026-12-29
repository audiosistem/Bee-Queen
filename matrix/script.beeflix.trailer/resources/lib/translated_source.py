# -*- coding: utf-8 -*-
"""Cautare de surse (trailer / recap) cu traducere automata in limba Kodi.

Folosit de service.py (la alegerea clipului) si de default.py (la redare):
  * verifica pistele de subtitrare YouTube (naturale / ASR / traducibile);
  * alege dintre trailerele TMDb, respectiv dintre recap-uri, clipul care
    poate fi tradus in limba selectata in Kodi la Player > Subtitles;
  * nu sacrifica un trailer/recap excelent daca niciuna dintre variante nu are
    subtitrari: intoarce tot cel mai bun clip, iar default.py/service.py
    afiseaza mesajul "fara sursa cu autotraducere".
"""
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

LOG_PREFIX = '[beeflix-trailer-source]'
_IOS_CLIENT = {
    'clientName': 'IOS', 'clientVersion': '20.20.7',
    'deviceMake': 'Apple', 'deviceModel': 'iPhone16,2',
    'osName': 'iOS', 'osVersion': '18.5.0.22F76',
    'platform': 'MOBILE', 'hl': 'en', 'gl': 'US',
}
_IOS_HEADERS = {
    'Origin': 'https://m.youtube.com',
    'User-Agent': ('com.google.ios.youtube/20.20.7 (iPhone16,2; U; '
                   'CPU iOS 18.5.0.22F76 like Mac OS X)'),
    'X-YouTube-Client-Name': '5',
    'X-YouTube-Client-Version': '20.20.7',
    'Content-Type': 'application/json',
}
_CACHE = {}
_CACHE_TTL = 6 * 3600


def log(msg, level=None):
    try:
        import xbmc
        xbmc.log('{} {}'.format(LOG_PREFIX, msg), level if level is not None else xbmc.LOGINFO)
    except Exception:
        pass


def _cached(key, producer):
    now = time.time()
    entry = _CACHE.get(key)
    if entry and now - entry[0] < _CACHE_TTL:
        return entry[1]
    value = producer()
    if value is not None:
        _CACHE[key] = (now, value)
    return value


def tmdb_api_key():
    try:
        import xbmcvfs
        path = xbmcvfs.translatePath(
            'special://home/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/api/api_keys/tmdb.py')
        with open(path, 'r', encoding='utf-8') as fh:
            m = re.search(r"API_KEY\s*=\s*['\"]([^'\"]+)['\"]", fh.read())
        return m.group(1) if m else ''
    except Exception:
        return ''


def kodi_subtitle_lang():
    """ISO 639-1 din Kodi > Player > Language > Subtitle language; 'en' fallback."""
    try:
        import xbmc
        reply = json.loads(xbmc.executeJSONRPC(json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'method': 'Settings.GetSettingValue',
            'params': {'setting': 'locale.subtitlelanguage'}})) or '{}')
        raw = str((reply.get('result') or {}).get('value') or '').strip()
        if raw and raw.lower() not in ('none', 'original', 'forced_only',
                                       'default', 'forced', 'off'):
            code = str(xbmc.convertLanguage(raw, xbmc.ISO_639_1) or '').strip()
            if code and code.isalpha() and len(code) == 2:
                return code.lower()
    except Exception:
        pass
    return 'en'


def lang_name(code):
    try:
        import xbmc
        name = str(xbmc.convertLanguage(str(code or 'en'), xbmc.ENGLISH_NAME) or '').strip()
        if name:
            return name
    except Exception:
        pass
    return str(code or 'en')


def caption_tracks(video_id):
    """Pistele YouTube ale clipului: [{code, kind, translatable, base}]."""
    video_id = str(video_id or '').strip()
    if not video_id:
        return []
    data = _cached('player:' + video_id, lambda: _fetch_player(video_id))
    return list((data or {}).get('tracks') or [])


def video_info(video_id):
    """Metadate YouTube pentru alegerea „celui mai bun” clip:
    {title, author, views, seconds, playable, status} (acelasi raspuns ca piste)."""
    video_id = str(video_id or '').strip()
    if not video_id:
        return {}
    data = _cached('player:' + video_id, lambda: _fetch_player(video_id))
    return dict((data or {}).get('meta') or {})


def _fetch_player(video_id):
    """Un singur apel InnerTube: piste de subtitrare + metadate de calitate."""
    payload = {
        'context': {'client': _IOS_CLIENT},
        'videoId': video_id,
        'contentCheckOk': True,
        'racyCheckOk': True,
    }
    try:
        req = urllib.request.Request(
            'https://www.youtube.com/youtubei/v1/player?prettyPrint=false',
            data=json.dumps(payload).encode('utf-8'), headers=_IOS_HEADERS)
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = json.loads(resp.read().decode('utf-8', 'replace'))
    except Exception as exc:
        log('player {} esuat: {}'.format(video_id, str(exc)[:100]))
        return None  # nu memoram esecurile temporare de retea
    tracks = (((body.get('captions') or {}).get('playerCaptionsTracklistRenderer') or {})
              .get('captionTracks') or [])
    out = []
    for tr in tracks:
        base = str(tr.get('baseUrl') or '').replace('&amp;', '&')
        if not base:
            continue
        out.append({
            'code': str(tr.get('languageCode') or '').split('-')[0].lower(),
            'kind': str(tr.get('kind') or '').lower(),
            'translatable': bool(tr.get('isTranslatable')),
            'base': '&'.join(p for p in base.split('&') if not p.startswith('xosf=')),
        })
    details = body.get('videoDetails') or {}
    status = str((body.get('playabilityStatus') or {}).get('status') or '')
    try:
        views = int(details.get('viewCount') or 0)
    except Exception:
        views = 0
    try:
        seconds = int(details.get('lengthSeconds') or 0)
    except Exception:
        seconds = 0
    # Cel mai bun flux audio-only (pt. Deepgram Audio AI cand YouTube nu are
    # nicio pista de subtitrare): itag 140 (m4a 128k) > 251/250/249 (opus).
    audio_url, audio_mime = '', ''
    sdata = body.get('streamingData') or {}
    cands = []
    for fmt in (list(sdata.get('adaptiveFormats') or [])
                + list(sdata.get('formats') or [])):
        mime = str(fmt.get('mimeType') or '')
        if not mime.startswith('audio/') or not fmt.get('url'):
            continue
        try:
            itag = int(fmt.get('itag') or 0)
        except Exception:
            itag = 0
        prio = {140: 0, 251: 1, 250: 2, 249: 3}.get(itag, 4)
        cands.append((prio, -int(fmt.get('bitrate') or 0),
                      fmt['url'], mime.split(';')[0].strip()))
    if cands:
        cands.sort()
        audio_url, audio_mime = cands[0][2], cands[0][3]
    meta = {
        'title': str(details.get('title') or ''),
        'author': str(details.get('author') or ''),
        'views': views,
        'seconds': seconds,
        'status': status,
        'playable': status in ('', 'OK'),
        'audio_url': audio_url,
        'audio_mime': audio_mime,
    }
    return {'tracks': out, 'meta': meta}


def _prefetch(video_ids):
    """Aduce in paralel metadatele YouTube (piste + views/durata) in cache."""
    ids = [v for v in dict.fromkeys(str(x or '').strip() for x in (video_ids or [])) if v]
    if len(ids) < 2:
        return
    try:
        from concurrent.futures import ThreadPoolExecutor

        def _one(vid):
            return _cached('player:' + vid, lambda: _fetch_player(vid))

        with ThreadPoolExecutor(max_workers=min(8, len(ids))) as pool:
            list(pool.map(_one, ids))
    except Exception:
        pass


def _norm_words(text):
    """Text normalizat pentru potrivirea titlurilor (litere mici, fara accente)."""
    s = str(text or '')
    try:
        import unicodedata
        s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode('ascii')
    except Exception:
        pass
    return re.sub(r'[^a-z0-9]+', ' ', s.lower()).strip()


_YT_SORT_PARAMS = {'view_count': 'CAMSAhAB', 'rating': 'CAESAhAB',
                   'upload_date': 'CAISAhAB'}


def search_youtube(query, limit=12, sort=None):
    """Cautare YouTube prin InnerTube (fara cheie API), cache 6 h.

    Intoarce [{id, title, channel, views_text, duration}].
    `sort` (optional): 'view_count' / 'rating' / 'upload_date'.
    """
    query = str(query or '').strip()
    if not query:
        return []

    def produce():
        payload = {'context': {'client': _IOS_CLIENT}, 'query': query}
        sp = _YT_SORT_PARAMS.get(str(sort or ''))
        if sp:
            payload['params'] = sp
        try:
            req = urllib.request.Request(
                'https://www.youtube.com/youtubei/v1/search?prettyPrint=false',
                data=json.dumps(payload).encode('utf-8'), headers=_IOS_HEADERS)
            with urllib.request.urlopen(req, timeout=10) as resp:
                body = json.loads(resp.read().decode('utf-8', 'replace'))
        except Exception as exc:
            log('cautare YouTube esuata ({}): {}'.format(query[:40], str(exc)[:80]))
            return None
        out, seen = [], set()

        def push(vid, title, channel='', views_text='', duration=''):
            vid = str(vid or '').strip()
            if not vid or vid in seen or len(out) >= limit:
                return
            seen.add(vid)
            out.append({'id': vid, 'title': str(title or '').strip(),
                        'channel': str(channel or '').strip(),
                        'views_text': str(views_text or '').strip(),
                        'duration': str(duration or '').strip()})

        def runs_text(node):
            if isinstance(node, dict):
                runs = node.get('runs') or []
                if runs:
                    return ''.join(str(x.get('text') or '') for x in runs)
                return str(node.get('simpleText') or node.get('content') or '')
            return str(node or '')

        def walk(node):
            if len(out) >= limit:
                return
            if isinstance(node, dict):
                cvm = node.get('compactVideoModel')
                if isinstance(cvm, dict):
                    try:
                        vd = (cvm.get('compactVideoData') or {}).get('videoData') or {}
                        md = vd.get('metadata') or {}
                        durl = str(vd.get('dragAndDropUrl') or '')
                        vid = ''
                        if 'watch?v=' in durl:
                            vid = durl.split('watch?v=')[1].split('&')[0].split('#')[0]
                        det = str(md.get('metadataDetails') or '')
                        views_text = det.split('\u00b7', 1)[0].strip() if '\u00b7' in det else det
                        push(vid, md.get('title') or '', md.get('byline') or '', views_text,
                             (vd.get('thumbnail') or {}).get('timestampText') or '')
                    except Exception:
                        pass
                vr = node.get('videoRenderer')
                if isinstance(vr, dict):
                    try:
                        dur = ''
                        for ov in vr.get('thumbnailOverlays') or []:
                            tos = (ov or {}).get('thumbnailOverlayTimeStatusRenderer') or {}
                            if tos:
                                dur = runs_text(tos.get('text'))
                                break
                        push(vr.get('videoId') or '', runs_text(vr.get('title')),
                             runs_text(vr.get('ownerText')), runs_text(vr.get('viewCountText')), dur)
                    except Exception:
                        pass
                for v in node.values():
                    if isinstance(v, (dict, list)):
                        walk(v)
                    if len(out) >= limit:
                        return
            elif isinstance(node, list):
                for v in node:
                    walk(v)
                    if len(out) >= limit:
                        return

        walk(body)
        return out

    ckey = 'ytsearch:' + query.lower() + ('|' + str(sort) if sort else '')
    return _cached(ckey, produce) or []


def _tmdb_details(tmdb_id, media, key):
    """Titlu, an si studiile productiei (pentru cautarea pe YouTube)."""
    def produce():
        url = 'https://api.themoviedb.org/3/{}/{}?api_key={}&language=en-US'.format(
            media, tmdb_id, key)
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Kodi'})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode('utf-8', 'replace'))
        except Exception:
            return None
        if media == 'tv':
            title = data.get('name') or ''
            original = data.get('original_name') or ''
            date = data.get('first_air_date') or ''
        else:
            title = data.get('title') or ''
            original = data.get('original_title') or ''
            date = data.get('release_date') or ''
        m = re.match(r'(\d{4})', str(date or ''))
        return {
            'title': str(title),
            'original': str(original),
            'year': int(m.group(1)) if m else 0,
            'companies': [str(c.get('name') or '')
                          for c in (data.get('production_companies') or [])],
        }
    return _cached('tmdbinfo:{}:{}'.format(media, tmdb_id), produce) or {}


def _channel_official(author, companies):
    """Canalul YouTube e al studioului/distribuitorului filmului?"""
    a = _norm_words(author)
    if not a:
        return False
    if _STUDIO_AUTHOR.search(a):
        return True
    a_tokens = set(a.split())
    for comp in companies or []:
        toks = {w for w in _norm_words(comp).split()
                if len(w) >= 3 and w not in _GENERIC_COMPANY}
        if toks & a_tokens:
            return True
    return False


def _title_ok(cand_title, titles, year, is_tv=False):
    """Titlul YouTube e chiar filmul/serialul cerut (nu sequel / alt film)?"""
    cand = _norm_words(cand_title)
    if not cand:
        return False
    matched = ''
    for t in titles:
        nt = _norm_words(t)
        if nt and (cand == nt or cand.startswith(nt + ' ')) and len(nt) > len(matched):
            matched = nt
    if not matched:
        return False
    rest = cand[len(matched):].strip().split()
    if not rest:
        return False
    years = [int(w) for w in rest if re.fullmatch(r'(?:19|20)\d{2}', w)]
    if year and years and all(abs(y - year) > 1 for y in years):
        return False  # alt film din alt an (ex. Matrix Resurrections 2021)
    first = rest[0]
    if re.fullmatch(r'(?:19|20)\d{2}', first):
        return True
    if first.isdigit() and first != '1':
        return False  # Deadpool 2 / Interstellar 2
    if first in ('ii', 'iii', 'iv', 'v', 'vi', 'and', 'vs', 'versus', 'x'):
        return False
    allowed = {
        'official', 'trailer', 'trailers', 'teaser', 'tv', 'spot', 'spots', 'hd', '4k', 'uhd',
        'hdr', 'imax', 'new', 'final', 'main', 'movie', 'film', 'the', 'a', 'an', 'in', 'of',
        'first', 'look', 'sneak', 'peek', 'extended', 'red', 'band', 'international', 'uk',
        'us', 'global', 'anniversary', 'ultimate', 'edition', 'remastered', 're', 'release',
        'restored', 'full', 'series', 'season', 'seasons', 'pictures', 'studios', '1080p',
        '2160p', 'hq', 'exclusive', 'premiere', 'debut', 'classic', 'throwback', 'original',
        'theatrical', 'green', 'blue',
    }
    if first not in allowed:
        return False
    for w in rest:
        if w in ('resurrections', 'returns', 'begins', 'rises', 'reloaded', 'revolutions',
                 'forever', 'reboot', 'rebirth', 'origins', 'legacy', 'awakening', 'chapter',
                 'wolverine', 'rescue', 'and', 'vs', 'versus'):
            return False
    return True


def source_score(video_id, target_lang):
    """(scor, motiv) pentru capacitatea clipului de a livra subtitrari traduse.

    100 = pistă umană în limba dorită (nu e nevoie de traducere)
     80 = pistă ASR în limba dorită
     70 = subtitrări în altă limbă + marcat traducibil de YouTube (tlang)
     60 = orice pistă de subtitrare (se traduce local prin Google)
      0 = nicio sursă de subtitrare -> nu se poate autotraduce
    """
    dst = str(target_lang or 'en').split('-')[0].lower()
    tracks = caption_tracks(video_id)
    if not tracks:
        try:
            from resources.lib import audio_asr
            if audio_asr.asr_available():
                return 65, 'deepgram_audio'
        except Exception:
            pass
        return 0, 'no_captions'
    native = [t for t in tracks if t['code'] == dst and 'asr' not in t['kind']]
    if native:
        return 100, 'native_' + dst
    asr_same = [t for t in tracks if t['code'] == dst]
    if asr_same:
        return 80, 'asr_' + dst
    translatable = [t for t in tracks if t.get('translatable') or t.get('code')]
    if translatable:
        en = [t for t in tracks if t['code'] == 'en']
        return 70 if (any(t.get('translatable') for t in tracks) or en) else 60, 'translatable'
    return 0, 'no_captions'


def has_translatable_source(video_id, target_lang):
    return source_score(video_id, target_lang)[0] > 0


def _type_rank(v):
    t = str(v.get('type') or '').lower()
    return 0 if t == 'trailer' else 1 if t == 'teaser' else 2 if t == 'clip' else 3


# ---------------------------------------------------------------------------
# „Cel mai bun” trailer / recap: calitate editoriala + popularitate YouTube,
# cu traducerea ca poarta (orice clip cu subtitrari e traductibil prin DeepL).
# ---------------------------------------------------------------------------
_TRAILER_TYPE_BASE = {
    'trailer': 52, 'teaser': 24, 'tv spot': 10, 'clip': -28, 'featurette': -32,
    'behind the scenes': -36, 'bloopers': -36, 'interview': -36,
    'opening credits': -40, 'recap': -20, 'other': -28,
}
_TRAILER_NAME_BAD = re.compile(
    r'\b(?:clip|featurette|behind[- ]the[- ]scenes|bloopers?|interview|making[- ]of|'
    r'tv spot|promo|scene|sneak peek|first look|reaction|breakdown|explained|'
    r'ending|theory|review|parody)\b', re.I)
_TRAILER_NAME_MAIN = re.compile(
    r'\b(?:official|main|final)(?:\s+(?:hd|4k|uhd|hdr|imax|new|full|theatrical|movie|extended))?'
    r'\s+trailer\b', re.I)
_TRAILER_NAME_TEASER = re.compile(r'\b(?:official\s+)?teaser(?:\s+trailer)?\b', re.I)
_TRAILER_NAME_NUMBERED = re.compile(
    r'\btrailer\s*(?:#\s*|no\.?\s*)?[2-9]\b|\btrailer\s+(?:two|three|four)\b', re.I)
_TRAILER_NAME_4K = re.compile(r'\b(?:4k|uhd|hdr|2160p)\b', re.I)
_STUDIO_AUTHOR = re.compile(
    r'\b(?:official|studios?|pictures?|films?|entertainment|netflix|hbo|max|disney|'
    r'marvel|warner|sony|universal|paramount|lionsgate|a24|focus|syncopy|imax|roadshow|'
    r'dreamworks|searchlight|miramax|studiocanal|neon|mubi|eone|momentum|icon)\b', re.I)
_GENERIC_COMPANY = {
    'pictures', 'picture', 'studios', 'studio', 'entertainment', 'productions',
    'production', 'films', 'film', 'company', 'the', 'group', 'television', 'inc',
    'llc', 'ltd', 'corp', 'corporation', 'co', 'international', 'worldwide', 'home',
    'media', 'network', 'networks', 'distribution', 'distributors', 'presents', 'bros',
    'warner', 'sony', 'disney', 'universal', 'paramount', 'fox', 'century', '20th',
}
_YT_TRAILER_REJECT = re.compile(
    r'\b(?:full movie|full film|movie clip|clips?|compilation|best moments|top \d+|scenes?|'
    r'leaked|reaction|reacts?|reacting|review|explained|breakdown|ending|theory|parody|honest trailer|'
    r'behind the scenes|featurette|interview|making of|bloopers?|podcast|watch ?along|'
    r'deleted scene|fan edit|fan trailer|meme|gameplay|walkthrough|reupload|repost|recut|'
    r'first time watching|commentary|spoilers?|summary|recap|dubbed|hindi|tamil|telugu|'
    r'malayalam|kannada|urdu|full series)\b', re.I)
_UNOFFICIAL_CHANNEL = re.compile(
    r'\b(?:react(?:s|ing|ion)?|review|explained|breakdown|insight|recap|tv ?series|'
    r' movies? insight|top \d+|doubleup|fan ?edit|clips?|movieclips|'
    r' film ?select|screen ?junkies|game ?spot|ign|collider|looper|'
    r'cinemablend|screenrant|whatculture|watchmojo)\b', re.I)


def _channel_unofficial(author, companies):
    """Canal clar neoficial (reactii/recenzii/compilatii/reupload).

    Cuvantul generic 'channel' NU mai respinge singur: canalele oficiale ale
    studiourilor se numesc adesea 'X Channel' si erau eliminate din cautare.
    Canalul trece daca e al studioului; un 'channel' generic e respins doar
    daca nu apartine unui studio si are alte indicii neoficiale.
    """
    a = str(author or '')
    if not a:
        return False
    if not _UNOFFICIAL_CHANNEL.search(a):
        return False
    return not _channel_official(a, companies)


_TS_ADDON = None


def _ts_addon():
    """Un singur obiect Addon reutilizat (evita reincarcarea setarilor la fiecare apel)."""
    global _TS_ADDON
    if _TS_ADDON is None:
        import xbmcaddon
        _TS_ADDON = xbmcaddon.Addon('script.beeflix.trailer')
    return _TS_ADDON


def _force_translate():
    """Fortarea traducerii in limba Kodi: daca trailerul oficial ales nu are
    nicio pista, se livreaza in schimb cel mai bun trailer/teaser (TMDB sau
    cautare YouTube) care ARE subtitrari traductibile."""
    try:
        raw = (_ts_addon().getSetting('forceTranslate') or '').strip().lower()
        return raw != 'false'
    except Exception:
        return True


def _official_trailer_policy():
    """Preferinta ptr. trailerul oficial al filmului/serialului (implicit activa)."""
    try:
        raw = (_ts_addon().getSetting('bestTrailerOfficial') or '').strip().lower()
        return raw != 'false'
    except Exception:
        return True
_RECAP_BAD = re.compile(
    r'\b(?:reaction|reacts?|reacting|review|explained|theory|theories|trailer|teaser|'
    r'promo|sneak peek|interview|behind the scenes|bloopers?|parody|ending|breakdown|'
    r'clip|full episode|podcast|watch ?along|ranking|tier list|fan edit|meme)\b', re.I)
# Recap-urile in alte limbi decat engleza: traductibile, dar sursa DeepL e mai slaba.
_RECAP_LANG_BAD = re.compile(
    r'\b(?:in\s+)?(?:hindi|tamil|telugu|malayalam|kannada|urdu|bengali|indonesian|'
    r'filipino|tagalog|spanish|español|português|portugues|french|français|deutsch|'
    r'german|italian|italiano|russian|türkçe|turkce|arabic|polish|polski|'
    r'dutch|nederlands|japanese|korean)\b', re.I)


def _views_count(text):
    """Numar de vizualizari din text YouTube ('1.2M views', '1,234,567')."""
    if isinstance(text, (int, float)):
        return int(text)
    s = str(text or '').lower().replace(',', '').replace('\u00a0', ' ')
    m = re.search(r'(\d+(?:\.\d+)?)\s*([kmb])?', s)
    if not m:
        return 0
    mult = {'k': 1000, 'm': 1000000, 'b': 1000000000}.get(m.group(2) or '', 1)
    return int(float(m.group(1)) * mult)


def _duration_seconds(value):
    if isinstance(value, (int, float)):
        return int(value)
    s = str(value or '').strip()
    if not s:
        return 0
    m = re.search(r'(?:(\d+):)?(\d{1,2}):(\d{2})', s)
    if m:
        return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
    m = re.fullmatch(r'(\d+)\s*(?:s|sec|secunde?)?', s, re.I)
    return int(m.group(1)) if m else 0


def _trailer_editorial(v, info):
    """Scor editorial pentru un video TMDb + metadate YouTube (fara traducere)."""
    kind = str(v.get('type') or '').lower()
    name = str(v.get('name') or '')
    score = float(_TRAILER_TYPE_BASE.get(kind, 0))
    if v.get('official'):
        score += 28
    if _TRAILER_NAME_BAD.search(name):
        score -= 30
    if kind == 'trailer':
        if _TRAILER_NAME_NUMBERED.search(name):
            score += 10
        elif _TRAILER_NAME_MAIN.search(name):
            score += 18
        elif 'trailer' in name.lower():
            score += 4
        if _TRAILER_NAME_TEASER.search(name):
            score += 4
    elif kind == 'teaser' and _TRAILER_NAME_MAIN.search(name):
        score += 6
    if _TRAILER_NAME_4K.search(name):
        score += 6
    if str(v.get('iso_639_1') or '').lower() == 'en':
        score += 6
    try:
        size = int(v.get('size') or 0)
    except Exception:
        size = 0
    if size >= 1080:
        score += 16
    elif size >= 720:
        score += 10
    elif size >= 480:
        score += 5
    if info:
        if not info.get('playable', True):
            score -= 70
        views = int(info.get('views') or 0)
        if views > 0:
            score += min(32.0, math.log10(views + 1) * 5.3)
        secs = int(info.get('seconds') or 0)
        if secs:
            if 20 <= secs <= 240:
                score += 10
            elif secs > 600:
                score -= 15
            elif secs > 240:
                score += 4
            else:
                score -= 15
        if _STUDIO_AUTHOR.search(str(info.get('author') or '')):
            score += 4
    return score


def best_trailer_video(tmdb_id, dbtype, target_lang, limit=14):
    """Alege cel mai bun trailer TMDb care are sursa de autotraducere.

    Calitate editoriala (Trailer/Teaser oficial, nume „Official Trailer”,
    rezolutie, limba EN) + popularitate/durata/redabilitate de pe YouTube
    (InnerTube), plus capacitatea de a livra subtitrari traduse in limba Kodi.
    Daca niciun candidat nu are subtitrari, intoarce cel mai bun editorial
    (scor 0), ca sa se redea oricum si sa apara mesajul de lipsa sursa.
    """
    key = tmdb_api_key()
    if not key or not str(tmdb_id).isdigit():
        return '', 0, 'no_tmdb_key'
    media = 'tv' if str(dbtype).lower() in ('tvshow', 'tv', 'season', 'episode') else 'movie'

    def fetch_videos():
        url = 'https://api.themoviedb.org/3/{}/{}/videos?api_key={}&language=en-US'.format(
            media, tmdb_id, key)
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Kodi'})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode('utf-8', 'replace'))
        except Exception as exc:
            log('TMDB videos esuat {}: {}'.format(tmdb_id, str(exc)[:100]))
            return None
        return [v for v in (data.get('results') or [])
                if v.get('site') == 'YouTube' and v.get('key')]

    results = _cached('tmdbvideos:{}:{}'.format(media, tmdb_id), fetch_videos)
    if results is None:
        return '', 0, 'tmdb_error'
    if not results:
        return '', 0, 'no_trailer'
    details = _tmdb_details(tmdb_id, media, key)
    titles = [t for t in (details.get('title'), details.get('original')) if t]
    year = int(details.get('year') or 0)
    companies = details.get('companies') or []
    # Pre-sortare dupa calitatea editoriala TMDb (fara retea), apoi evaluam
    # primii `limit` candidati (metadatele YouTube in paralel).
    pre = [(_trailer_editorial(v, {}), v) for v in results if v.get('key')]
    pre.sort(key=lambda pair: pair[0], reverse=True)
    candidates = [v for _, v in pre[:max(1, int(limit))]]
    # Plus variantele OFICIALE ale aceluiasi trailer urcate pe YouTube cu
    # subtitrari (ex. uploadul studioului care are captions, desi cel din TMDb
    # nu are). Reuploadurile de pe canale terte (DoubleUp TV, K-Geek, reactii,
    # recenzii, compilatii) sunt respinse complet cand politica oficiala e activa.
    official_policy = _official_trailer_policy()
    search_fallback = []
    if titles:
        q_title = details.get('title') or titles[0]
        query = ('{} {} official trailer'.format(q_title, year) if year
                 else '{} official trailer'.format(q_title))
        known = set(str(v.get('key')) for v in candidates)
        for r in search_youtube(query, limit=15, sort='view_count'):
            title = str(r.get('title') or '')
            channel = str(r.get('channel') or '')
            low = title.lower()
            if _YT_TRAILER_REJECT.search(title) or _channel_unofficial(channel, companies):
                continue
            if 'trailer' not in low and 'teaser' not in low:
                continue
            if not _title_ok(title, titles, year, is_tv=(media == 'tv')):
                continue
            is_official = _channel_official(channel, companies)
            if official_policy and not is_official:
                # In afara clasamentului principal, dar candidat de rezerva:
                # acelasi trailer urcat pe un canal tert cu subtitrari poate
                # livra pista in limba Kodi cand cel oficial nu are captions.
                vid_fb = str(r.get('id') or '')
                if vid_fb and vid_fb not in known:
                    known.add(vid_fb)
                    kind_fb = 'teaser' if ('teaser' in low and 'trailer' not in low) else 'trailer'
                    search_fallback.append({
                        'key': vid_fb, 'type': kind_fb, 'name': title,
                        'official': False,
                        'size': 0, 'iso_639_1': 'en', 'yt': True, 'channel': channel,
                    })
                continue
            vid = str(r.get('id') or '')
            if not vid or vid in known:
                continue
            known.add(vid)
            kind = 'teaser' if ('teaser' in low and 'trailer' not in low) else 'trailer'
            candidates.append({
                'key': vid, 'type': kind, 'name': title,
                'official': is_official,
                'size': 0, 'iso_639_1': 'en', 'yt': True, 'channel': channel,
            })
    _prefetch([v.get('key') for v in candidates])
    _prefetch([v.get('key') for v in search_fallback])

    # Ierarhie: trailerul OFICIAL al filmului/serialului > upload de pe canalul
    # oficial > orice sursa terta. Subtitrarile traducibile sunt doar
    # tie-breaker, NU poarta care exclude trailerul oficial ( Netflix are adesea
    # trailere oficiale fara piste YouTube, iar inlocuirea lor cu un reupload de
    # 6 minute cu ASR era exact problema semnalata).
    def _authority(v, info, caption_score):
        author = str((info or {}).get('author') or v.get('channel') or '')
        if _channel_unofficial(author, companies):
            return -100.0
        chan_official = _channel_official(author, companies)
        if v.get('official') and (chan_official or not v.get('yt')):
            return 60.0
        if chan_official:
            return 45.0
        if v.get('yt'):
            return -70.0 if official_policy else 0.0
        return 10.0

    best = candidates[0]['key']
    best_score, best_reason = 0, 'no_captions'
    best_total = None
    fallback, fallback_total = candidates[0], None
    for v in candidates:
        vid = v['key']
        info = video_info(vid)
        editorial = _trailer_editorial(v, info)
        if fallback_total is None or editorial > fallback_total:
            fallback_total, fallback = editorial, v
        score, reason = source_score(vid, target_lang)
        authority = _authority(v, info, score)
        cap_bonus = (score - 60) * 0.30 if score > 0 else -14.0
        if score >= 70 and authority >= 45:
            cap_bonus += 12.0  # varianta oficiala cu subtitrari e de preferat
        total = editorial + authority + cap_bonus
        if best_total is None or total > best_total:
            best_total, best, best_score, best_reason = total, vid, score, reason
    chosen = next((v for v in candidates if v.get('key') == best), {})
    if best_score == 0 and _force_translate():
        evaluated = set(str(v.get('key')) for v in candidates)
        fb_pool = [v for v in search_fallback
                   if str(v.get('key')) not in evaluated]
        for v in results:
            if str(v.get('key')) in evaluated:
                continue
            if _type_rank(v) > 1:  # doar Trailer/Teaser din TMDb
                continue
            fb_pool.append(v)
        _prefetch([v.get('key') for v in fb_pool])
        fb_best, fb_rank = None, None
        for v in fb_pool:
            vid = str(v.get('key') or '')
            if not vid:
                continue
            fscore, freason = source_score(vid, target_lang)
            if not fscore:
                continue
            rank = (_type_rank(v), -fscore, -_trailer_editorial(v, {}))
            if fb_rank is None or rank < fb_rank:
                fb_rank = rank
                fb_best = (v, vid, fscore, freason)
        if fb_best:
            chosen, best, best_score, best_reason = fb_best
            log('FALLBACK traducibil pentru TMDB {}: {} ({!r}) | traducere {} ({})'.format(
                tmdb_id, best, str(chosen.get('name') or '')[:50], best_score, best_reason))
    log('trailer TMDB {} -> {} ({!r}, total {}{}) | traducere {} ({})'.format(
        tmdb_id, best, str(chosen.get('name') or '')[:50],
        round(best_total, 1) if best_total is not None else 'fallback',
        ', youtube-search' if chosen.get('yt') else '',
        best_score, best_reason))
    if best_score == 0:
        # Trailer oficial fara nicio pista YouTube si fara Deepgram: nu s-ar
        # putea traduce. Semnalam ca sa se incerce o varianta cu subtitrari.
        log('trailer TMDB {} ales {} NU are sursa de traducere ({})'.format(
            tmdb_id, best, best_reason))
    return best, best_score, best_reason


def _recap_editorial(item, index, prev_season, info):
    """Scor editorial pentru un recap (ordinea tmdbmovies = relevanta/anti-spoiler)."""
    name = str(item.get('name') or '')
    score = max(0.0, 40.0 - 4.0 * index)
    if item.get('official'):
        score += 18
    if prev_season:
        hint = item.get('season_hint') or []
        try:
            hint = [int(x) for x in hint]
        except Exception:
            hint = []
        if hint:
            if prev_season in hint or max(hint) == prev_season:
                score += 22
            elif max(hint) > prev_season:
                score -= 80  # acopera sezonul urmator -> spoiler
            else:
                score -= 12
    views = _views_count(item.get('views_text'))
    if info and info.get('views'):
        views = max(views, int(info.get('views') or 0))
    if views > 0:
        score += min(26.0, math.log10(views + 1) * 4.5)
    secs = _duration_seconds(item.get('duration'))
    if not secs and info:
        secs = int(info.get('seconds') or 0)
    if secs:
        if 90 <= secs <= 1800:
            score += 10
        elif 45 <= secs < 90:
            score += 2
        elif secs > 2400:
            score -= 10
        elif secs < 45:
            score -= 12
    if _RECAP_BAD.search(name):
        score -= 35
    if _RECAP_LANG_BAD.search(name):
        score -= 25
    if re.search(r'\bofficial\b', name, re.I):
        score += 6
    if info and not info.get('playable', True):
        score -= 70
    return score


def best_recap(items, target_lang, limit=12, prev_season=0):
    """Alege cel mai bun recap: relevanta (sezonul precedent, canal oficial,
    ordinea tmdbmovies) + popularitate/durata + sursa de traducere."""
    items = list(items or [])
    if not items:
        return '', 0, 'no_recap'
    pre = []
    for idx, it in enumerate(items):
        vid = it.get('key') or _video_id_from(it.get('url', ''))
        if not vid:
            continue
        pre.append((_recap_editorial(it, idx, prev_season, {}), vid, it, idx))
    if not pre:
        return '', 0, 'no_recap'
    pre.sort(key=lambda t: t[0], reverse=True)
    chosen = pre[:max(1, int(limit))]
    _prefetch([t[1] for t in chosen])

    best_vid, best_score, best_reason = chosen[0][1], 0, 'no_captions'
    best_total = None
    best_item = chosen[0][2]
    fallback_vid, fallback_total = chosen[0][1], None
    fallback_item = chosen[0][2]
    for _, vid, it, idx in chosen:
        editorial = _recap_editorial(it, idx, prev_season, video_info(vid))
        if fallback_total is None or editorial > fallback_total:
            fallback_total, fallback_vid, fallback_item = editorial, vid, it
        score, reason = source_score(vid, target_lang)
        # Subtitrarile sunt tie-breaker, nu poarta: un recap Reaction/Review cu
        # ASR nu poate inlocui un recap oficial/bine potrivit sezonului.
        cap_bonus = (score - 60) * 0.25 if score > 0 else -12.0
        total = editorial + cap_bonus
        if best_total is None or total > best_total:
            best_total, best_vid, best_score, best_reason = total, vid, score, reason
            best_item = it
    if best_total is None:
        best_vid, best_score, best_reason = fallback_vid, 0, 'no_captions'
        best_item = fallback_item
    log('recap ales {} ({!r} | {} | {} | scor {}) sursa {} ({})'.format(
        best_vid, str(best_item.get('name') or '')[:60], best_item.get('channel') or '',
        best_item.get('views_text') or '',
        round(best_total if best_total is not None else (fallback_total or 0), 1),
        best_score, best_reason))
    return best_vid, best_score, best_reason


# ---------------------------------------------------------------------------
# Descoperire recap-uri de sezon (InnerTube, fara plugin.video.tmdbmovies)
# ---------------------------------------------------------------------------
_RECAP_POS_RE = re.compile(
    r"\brecap\b|previously on|catch[- ]?up|refresher|story so far"
    r"|everything you need to (?:know|remember)|what happened"
    r"|in \d+ minutes?\b", re.I)
_RECAP_NEG_RE = re.compile(
    r"\breaction\b|\breacts?\b|\breacting\b|\breview\b|\bexplained\b|\btheor(?:y|ies)\b"
    r"|\btrailer\b|\bteaser\b|\bpromo\b|sneak peek|\binterview\b|behind the scenes"
    r"|\bbloopers?\b|deleted scenes|\bparody\b|honest trailer|\bending\b|\bbreakdown\b"
    r"|\btiktok\b|\bshorts?\b|\bclip\b|\bfull episode\b|\blive ?stream\b"
    r"|\bepisode\s*\d+|\bep\.?\s*\d+|\bs\d+\s*e\d+\b|\bcompilation\b|\bfan edit\b"
    r"|\bmeme\b|\bpodcast\b|\bwatch ?along\b|\branking\b|\btier list\b"
    r"|\bsong\b|\bmusical\b|\bsezonul\b|\brezumat\b", re.I)
_RECAP_STOPWORDS = {'the', 'and', 'of', 'a', 'an', 'to', 'in', 'on', 'for', 'with',
                    'at', 'by', 'or', 'de', 'la', 'el'}
_RECAP_NUMWORDS = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5,
                   'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10}
_RECAP_BEFORE_RE = re.compile(
    r"\b(?:before|ahead of|prior to|until|till)\s+(?:you\s+)?(?:watch(?:ing)?\s+)?"
    r"(?:the\s+)?(?:new\s+)?season\s*(\d{1,2})\b", re.I)
_RECAP_SEASON_RE = re.compile(
    r"\bseason\s*(one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2})\b", re.I)
_RECAP_RANGE_RE = re.compile(
    r"\bseasons?\s*(\d{1,2})\s*(?:-|\u2013|\u2014|to|&|and|through)\s*(\d{1,2})\b", re.I)
_RECAP_META_CACHE = {}


def _recap_words(text):
    return [w for w in re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).split() if w]


def _recap_title_has_show(title, show):
    toks = [w for w in _recap_words(show) if len(w) > 1]
    sig = [w for w in toks if w not in _RECAP_STOPWORDS] or toks
    if not sig:
        return True
    tw = set(_recap_words(title))
    hits = sum(1 for w in sig if w in tw)
    if len(sig) <= 2:
        return hits == len(sig)
    return hits >= max(2, int(len(sig) * 0.75 + 0.999))


def _recap_seasons_in_title(title):
    work = _RECAP_BEFORE_RE.sub(" ", str(title or ""))
    nums = set()
    for m in _RECAP_SEASON_RE.finditer(work):
        tok = m.group(1).lower()
        if tok.isdigit():
            nums.add(int(tok))
        elif tok in _RECAP_NUMWORDS:
            nums.add(_RECAP_NUMWORDS[tok])
    for m in _RECAP_RANGE_RE.finditer(work):
        a, b = int(m.group(1)), int(m.group(2))
        if 0 < a <= b <= 30:
            nums.update(range(a, b + 1))
    nums.discard(0)
    return nums


def _recap_title_key(title, channel):
    tw = _recap_words(title)
    cw = set(_recap_words(channel))
    if cw:
        tw = [w for w in tw if w not in cw]
    return " ".join(tw)


def _recap_publish_date(video_id):
    """Data incarcarii (YYYY-MM-DD), din playerul WEB InnerTube."""
    video_id = str(video_id or '')
    if not video_id:
        return ''
    hit = _RECAP_META_CACHE.get(video_id)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]

    def produce():
        payload = {
            'context': {'client': {'clientName': 'WEB', 'clientVersion': '2.20240101.00.00',
                                   'hl': 'en', 'gl': 'US'}},
            'videoId': video_id, 'contentCheckOk': True, 'racyCheckOk': True,
        }
        try:
            req = urllib.request.Request(
                'https://www.youtube.com/youtubei/v1/player?prettyPrint=false',
                data=json.dumps(payload).encode('utf-8'), method='POST',
                headers={'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                                        'AppleWebKit/537.36 (KHTML, like Gecko) '
                                        'Chrome/120.0 Safari/537.36'),
                         'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=6) as resp:
                body = json.loads(resp.read().decode('utf-8', 'replace'))
            mf = (body.get('microformat') or {}).get('playerMicroformatRenderer') or {}
            for k in ('publishDate', 'uploadDate'):
                if mf.get(k):
                    return str(mf[k])[:10]
        except Exception:
            pass
        return ''
    date_str = _cached('ytpub:' + video_id, produce) or ''
    _RECAP_META_CACHE[video_id] = (time.time(), date_str)
    return date_str


def find_recaps(tv_id, show_name, season_num, air_date='', max_items=10, networks=None):
    """Cauta recap-uri YouTube pentru sezonul anterior (S(N-1)).

    Portare fidela a logicii din plugin.video.tmdbmovies.get_season_recaps,
    dar fara importul acelui addon: foloseste InnerTube direct si cache-ul
    propriu. Filtreaza titluri (recap pozitiv / fara reactii-trailere),
    durata 45-3600 s, anti-spoiler (sezoanele din titlu + data premierei).
    """
    try:
        season_num = int(season_num)
    except Exception:
        return []
    if season_num <= 1:
        return []
    show = str(show_name or '').strip()
    if not show:
        return []
    prev = season_num - 1
    nets = [str(n) for n in (networks or []) if n]
    cache_key = 'recaps:{}:{}:{}:{}'.format(tv_id, season_num, air_date or '', show.lower())

    def produce():
        queries = [('{} season {} recap'.format(show, prev), None)]
        if prev >= 2:
            queries.append(('{} seasons 1-{} recap'.format(show, prev), None))
        queries.append(('{} season {} recap'.format(show, prev), 'view_count'))
        candidates, seen = [], set()
        for q, sort in queries:
            for it in search_youtube(q, 25, sort=sort):
                vid = it.get('id') or ''
                if not vid or vid in seen:
                    continue
                seen.add(vid)
                candidates.append(it)
        scored = []
        for it in candidates:
            title = it.get('title') or ''
            if not _RECAP_POS_RE.search(title) or _RECAP_NEG_RE.search(title):
                continue
            if not _recap_title_has_show(title, show):
                continue
            dur = _duration_seconds(it.get('duration'))
            if dur and (dur < 45 or dur > 3600):
                continue
            seasons = _recap_seasons_in_title(title)
            if seasons and max(seasons) > prev:
                continue  # acopera sezonul urmator -> spoiler
            views = _views_count(it.get('views_text'))
            score = math.log10(views + 10)
            if seasons:
                if prev in seasons or max(seasons) == prev:
                    score += 2.0
                else:
                    score -= 2.5
            else:
                score -= 0.5
            tl = title.lower()
            if re.search(r'\b(?:before|ahead of)\s+(?:you\s+)?(?:watch\s+)?(?:the\s+)?'
                         r'(?:new\s+)?season\s*%d\b' % season_num, tl):
                score += 0.8
            if 'official' in tl:
                score += 0.8
            ch = (it.get('channel') or '').lower()
            if ch and any(n.lower() in ch for n in nets):
                score += 1.8
            scored.append({'score': score, 'views_num': views, 'raw': it,
                           'seasons': seasons, 'dur': dur})
        scored.sort(key=lambda x: (-x['score'], -x['views_num']))

        # Verificare anti-spoiler pe scurtlista: data incarcarii vs premiera.
        air = str(air_date or '')[:10]
        shortlist = scored[:12]
        pubs = {}
        if air and shortlist:
            try:
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=4) as ex:
                    futs = {ex.submit(_recap_publish_date, c['raw'].get('id')): c
                            for c in shortlist}
                    for fut in futs:
                        c = futs[fut]
                        try:
                            pubs[id(c)] = fut.result(timeout=8) or ''
                        except Exception:
                            pubs[id(c)] = ''
            except Exception:
                pass
        enriched = []
        for cand in shortlist:
            score = cand['score']
            pub = pubs.get(id(cand), '')
            if pub and air:
                if pub <= air:
                    score += 0.6
                else:
                    if not cand['seasons']:
                        continue
                    score -= 1.5
            cand['score'] = score
            cand['pub'] = pub
            enriched.append(cand)
        enriched.sort(key=lambda x: (-x['score'], -x['views_num']))

        final, seen_keys = [], []
        for cand in enriched:
            it = cand['raw']
            key = _recap_title_key(it.get('title'), it.get('channel'))
            dur = cand['dur']
            dup = False
            for k, d in seen_keys:
                if k == key and (not dur or not d or abs(dur - d) <= 2):
                    dup = True
                    break
            if dup:
                continue
            seen_keys.append((key, dur))
            final.append(cand)
            if len(final) >= max_items:
                break

        items = []
        for cand in final:
            it = cand['raw']
            ch = it.get('channel') or ''
            items.append({
                'name': str(it.get('title') or 'Recap').strip(),
                'key': it.get('id'),
                'type': 'Recap',
                'official': bool(ch and any(n.lower() in ch.lower() for n in nets)),
                'thumb': 'https://i.ytimg.com/vi/{}/hqdefault.jpg'.format(it.get('id')),
                'published_at': cand.get('pub') or '',
                'lang': 'en',
                'source': 'youtube',
                'views_text': it.get('views_text') or '',
                'duration': it.get('duration') or '',
                'channel': ch,
                'season_hint': sorted(cand['seasons']),
            })
        log('recap-uri {} S{}: {} din {} rezultate'.format(show, season_num, len(items), len(candidates)))
        return items

    return _cached(cache_key, produce) or []


def _video_id_from(text):
    m = re.search(r'(?:video_id|videoid|v)=([\w-]{6,20})', text or '')
    if m:
        return m.group(1)
    m = re.search(r'youtu\.be/([\w-]{6,20})', text or '')
    return m.group(1) if m else ''


# ---------------------------------------------------------------------------
# Traducere prin service.subtitles.ai.extractor (robotul DeepL + cheile lui)
# ---------------------------------------------------------------------------
_AI_ADDON_ID = 'service.subtitles.ai.extractor'
_AI_STATE = {'cloud_keys': [], 'cloud_ts': 0.0, 'cloud_tried': 0.0, 'bad_keys': []}
_DEEPL_LANG = {'en': 'EN-US', 'pt': 'PT-PT', 'zh': 'ZH', 'no': 'NB', 'nb': 'NB'}


def use_ai_extractor_enabled():
    try:
        raw = (_ts_addon().getSetting('useAiExtractor') or '').strip().lower()
        return raw != 'false'
    except Exception:
        return True


def _ai_extractor_dirs():
    try:
        import xbmcaddon
        import xbmcvfs
        addon = xbmcaddon.Addon(_AI_ADDON_ID)
        path = xbmcvfs.translatePath(addon.getAddonInfo('path'))
        profile = xbmcvfs.translatePath(addon.getAddonInfo('profile'))
        return path, profile
    except Exception:
        return '', ''


def _ai_extractor_keys():
    keys = []
    try:
        import xbmcaddon
        addon = xbmcaddon.Addon(_AI_ADDON_ID)
        for i in range(1, 6):
            k = (addon.getSetting('api_key_r4_{}'.format(i)) or '').strip()
            if k and k not in keys:
                keys.append(k)
    except Exception:
        pass
    _, profile = _ai_extractor_dirs()
    if profile:
        try:
            kp = os.path.join(profile, 'keys.txt')
            if os.path.isfile(kp):
                with open(kp, 'r', encoding='utf-8', errors='replace') as fh:
                    for line in fh:
                        k = line.strip()
                        if k and k not in keys:
                            keys.append(k)
        except Exception:
            pass
    return keys


def _ai_extractor_cloud_keys():
    """Toate cheile DeepL din cloudul ai.extractor.

    Robot4 alege una aleator (random.choice), iar unele pot fi expirate
    (HTTP 403); le incercam pe rand pana una raspunde.
    """
    now = time.time()
    cached = list(_AI_STATE.get('cloud_keys') or [])
    if cached and now - float(_AI_STATE.get('cloud_ts') or 0) < 3600:
        return cached
    if now - float(_AI_STATE.get('cloud_tried') or 0) < 120:
        return cached
    _AI_STATE['cloud_tried'] = now
    path, _ = _ai_extractor_dirs()
    if not path:
        return []
    try:
        import base64
        import importlib.util
        core = os.path.join(path, 'resources', 'lib', 'system_core.py')
        if not os.path.isfile(core):
            return []
        spec = importlib.util.spec_from_file_location('_aie_system_core', core)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        decode = getattr(mod, '_iI1', None)
        keys = []
        if decode is None:
            key = mod.get_cloud_key()
            keys = [key] if key else []
        else:
            p = os.path.join(os.path.dirname(core), 'chei.txt')
            if not os.path.isfile(p):
                return []
            with open(p, 'r', encoding='utf-8', errors='replace') as fh:
                lines = fh.read().splitlines()
            if len(lines) < 7:
                return []
            u, w, z = decode(lines[2]), decode(lines[4]), decode(lines[6])
            if not (u and w and z):
                return []
            email = '{}.com'.format(u.split('.')[0] + '@' + w.split('.')[0])
            auth = base64.b64encode('{}:{}'.format(email, z.split('.')[0]).encode()).decode()
            req = urllib.request.Request(
                'https://app.koofr.net/dav/Koofr/logare/koofr_config.txt')
            req.add_header('Authorization', 'Basic ' + auth)
            with urllib.request.urlopen(req, timeout=15) as resp:
                cfg = resp.read().decode('utf-8', 'replace').splitlines()
            n9 = decode(cfg[8]) if len(cfg) > 8 else None
            n11 = decode(cfg[10]) if len(cfg) > 10 else None
            if n9 and n11:
                marker = n9[:2] + n11[:2]
                for s in cfg:
                    v = decode(s)
                    if v and '.{}'.format(marker) in v:
                        k = v.split('.')[0]
                        if len(k) > 15 and k not in keys:
                            keys.append(k)
        if keys:
            _AI_STATE['cloud_keys'] = keys
            _AI_STATE['cloud_ts'] = now
            _AI_STATE['bad_keys'] = []
        return keys
    except Exception as exc:
        log('ai.extractor cloud keys indisponibile: {}'.format(str(exc)[:100]))
    return []


def _ai_extractor_cloud_key():
    """Compatibilitate: prima cheie DeepL din cloudul ai.extractor."""
    keys = _ai_extractor_cloud_keys()
    return keys[0] if keys else ''


def _deepl_target(lang):
    code = str(lang or 'en').split('-')[0].lower()
    return _DEEPL_LANG.get(code, code.upper())


_DEEPL_DEFAULT_CONTEXT = ('Movie trailer / TV recap dialogue, informal street talk, '
                          'keep it natural and concise')


def _deepl_call(texts, target_lang, api_key, context=None):
    """Intoarce (traduceri_sau_None, cheie_invalida)."""
    url = ('https://api-free.deepl.com/v2/translate'
           if api_key.endswith(':fx') else 'https://api.deepl.com/v2/translate')
    payload = {
        'text': texts,
        'target_lang': _deepl_target(target_lang),
        'split_sentences': 'nonewlines',
        'preserve_formatting': True,
        'formality': 'prefer_less',
        'context': (str(context).strip() if context else _DEEPL_DEFAULT_CONTEXT),
    }
    try:
        req = urllib.request.Request(
            url, data=json.dumps(payload).encode('utf-8'), method='POST',
            headers={'Authorization': 'DeepL-Auth-Key {}'.format(api_key),
                     'Content-Type': 'application/json',
                     'User-Agent': 'Kodi-beeflix-bridge/1.4.9'})
        with urllib.request.urlopen(req, timeout=18) as resp:
            data = json.loads(resp.read().decode('utf-8', 'replace'))
        out = [str(item.get('text') or '').replace('\r', '').strip()
               for item in (data.get('translations') or [])]
        if len(out) == len(texts):
            return out, False
    except urllib.error.HTTPError as exc:
        bad = exc.code in (401, 403)
        log('DeepL esuat: HTTP {} ({})'.format(exc.code, 'cheie respinsa' if bad else 'temporar'))
        return None, bad
    except Exception as exc:
        log('DeepL esuat: {}'.format(str(exc)[:100]))
    return None, False


def _deepl_keys_live():
    keys = list(_ai_extractor_keys())
    for k in _ai_extractor_cloud_keys():
        if k not in keys:
            keys.append(k)
    bad = _AI_STATE.setdefault('bad_keys', [])
    return [k for k in keys if k not in bad]


def _deepl_request(texts, target_lang, context=None):
    """Un singur apel DeepL, rotind cheile pana una raspunde."""
    keys = _deepl_keys_live()
    if not keys:
        return None
    bad = _AI_STATE.setdefault('bad_keys', [])
    for key in list(keys):
        out, bad_key = _deepl_call(texts, target_lang, key, context=context)
        if out:
            # cheia buna trece prima pentru urmatoarele apeluri
            if keys and keys[0] != key:
                keys.remove(key)
                keys.insert(0, key)
            _AI_STATE['good_key'] = key
            return out
        if bad_key:
            if key not in bad:
                bad.append(key)
            if key in keys:
                keys.remove(key)
    return None


def ai_extractor_translate(texts, target_lang, context=None):
    """Traduce lista de replici cu robotul DeepL al service.subtitles.ai.extractor.

    Foloseste cheile configurate in ai.extractor (api_key_r4_1..5 / keys.txt)
    si cheile cloud pe care acelasi addon le foloseste in robot4; le incearca
    pe rand, sarind peste cele respinse (401/403).
    `context` (optional) inlocuieste contextul implicit trimis catre DeepL.
    """
    texts = [str(t or '') for t in (texts or [])]
    if not texts:
        return []
    chunks, current, size = [], [], 0
    for text in texts:
        if current and (len(current) >= 45 or size + len(text) > 22000):
            chunks.append(current)
            current, size = [], 0
        current.append(text)
        size += len(text) + 2
    if current:
        chunks.append(current)
    result = []
    for chunk in chunks:
        translated = _deepl_request(chunk, target_lang, context=context)
        if not translated:
            return None
        result.extend(translated)
    if len(result) == len(texts):
        log('traducere DeepL via ai.extractor: {} replici -> {}'.format(len(result), target_lang))
        return result
    return None


def ai_extractor_translate_text(text, target_lang, context=None):
    """Traduce un paragraf intreg (contextual) cu DeepL via ai.extractor."""
    text = str(text or '').strip()
    if not text:
        return ''
    out = _deepl_request([text], target_lang, context=context)
    if out and str(out[0] or '').strip():
        log('traducere DeepL contextuala via ai.extractor: {} caractere -> {}'
            .format(len(text), target_lang))
        return str(out[0]).replace('\r', '').strip()
    return None


def notify_no_translation(video_id, target_lang, reason='', recap=False):
    """Mesaj vizibil în Kodi când nu există sursă cu autotraducere."""
    lang = lang_name(target_lang)
    kind = 'recap' if recap else 'trailer'
    dg_hint = ''
    try:
        from resources.lib import audio_asr
        if not audio_asr.deepgram_key():
            dg_hint = (' Adaugă cheia Deepgram în Extractor Audio Text → Audio AI '
                       'ca să se genereze subtitrări din audio.')
    except Exception:
        pass
    message = ('Nu s-a găsit sursă cu autotraducere în {} pentru acest {}.{}'
               .format(lang, kind, dg_hint))
    log('FĂRĂ SURSĂ AUTOTRADUCERE: video={} lang={} ({}) tip={} motiv={}'.format(
        video_id, target_lang, lang, kind, reason or 'unknown'))
    # REGULA: niciun mesaj de avertizare la trailere; doar la recap-uri.
    if not recap:
        log('mesaj de atentionare suprimat pentru trailer (doar in log)')
        return
    try:
        import xbmcgui
        xbmcgui.Dialog().notification(
            'Subtitrare auto indisponibilă', message,
            xbmcgui.NOTIFICATION_INFO, 5000)
    except Exception:
        pass
    try:
        import xbmcgui
        xbmcgui.Window(10000).setProperty(
            'BeeflixTrailer.SubtitleWarning',
            '{}|{}|{}'.format(video_id or '', target_lang, reason or 'no_source'))
    except Exception:
        pass
