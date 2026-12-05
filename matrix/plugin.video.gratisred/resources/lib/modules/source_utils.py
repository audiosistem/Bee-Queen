# -*- coding: utf-8 -*-

import datetime
import re

from kodi_six import xbmc
import six
from six.moves import urllib_parse

from resources.lib.modules import client_utils
from resources.lib.modules import control
from resources.lib.modules import trakt


RES_4K = ['hd4k', '4khd', 'uhd', 'ultrahd', 'ultra hd', 'ultra high', '2160p', '2160i', 'hd2160', '2160hd', '1716p', '1716i', 'hd1716', '1716hd', '2664p', '2664i', 'hd2664', '2664hd', '3112p', '3112i', 'hd3112', '3112hd', '2880p', '2880i', 'hd2880', '2880hd']
RES_1080 = ['1080', '1080p', '1080i', 'hd1080', '1080hd', '1200p', '1200i', 'hd1200', '1200hd']
RES_720 = ['720', '720p', '720i', 'hd720', '720hd', 'hd']
RES_SD = ['576p', '576i', 'sd576', '576sd', '480p', '480i', 'sd480', '480sd', '360p', '360i', 'sd360', '360sd', '240p', '240i', 'sd240', '240sd', 'sd']
RES_SCR = ['dvdscr', 'screener', 'scr']
RES_CAM = ['camrip', 'cam rip', 'tsrip', 'ts rip', 'hdcam', 'hd cam', 'hdts', 'hd ts', 'dvdcam', 'dvd cam', 'dvdts', 'dvd ts', 'cam', 'telesync', 'tele sync', 'ts']

CODEC_H265 = ['hevc', 'h265', 'x265']
CODEC_H264 = ['avc', 'h264', 'x264']
CODEC_XVID = ['xvid']
CODEC_DIVX = ['divx', 'div2', 'div3']
CODEC_MPEG = ['mpeg', 'm4v', 'mpg', 'mpg1', 'mpg2', 'mpg3', 'mpg4', 'msmpeg', 'msmpeg4', 'mpegurl']
CODEC_MP4 = ['mp4']
CODEC_M3U = ['m3u8', 'm3u']
CODEC_AVI = ['avi']
CODEC_MKV = ['mkv', 'matroska']

AUDIO_8CH = ['ch8', '8ch', 'ch7', '7ch', '7 1', 'ch7 1', '7 1ch']
AUDIO_6CH = ['ch6', '6ch', 'ch6', '6ch', '6 1', 'ch6 1', '6 1ch', '5 1', 'ch5 1', '5 1ch']
AUDIO_2CH = ['ch2', '2ch', 'stereo', 'dualaudio', 'dual', '2 0', 'ch2 0', '2 0ch']
AUDIO_1CH = ['ch1', '1ch', 'mono', 'monoaudio', 'ch1 0', '1 0ch']

VIDEO_3D = ['3d', 'sbs', 'hsbs', 'sidebyside', 'side by side', 'stereoscopic', 'tab', 'htab', 'topandbottom', 'top and bottom']


host_limit = control.setting('host.limit') or 'true'
host_limit_count = int(control.setting('host.count')) or '3'
def check_host_limit(item, items): # lazy way to use less code and limit the sources a bit. could likely be coded better but oh well.
    try:
        if host_limit == 'true':
            items = [i['source'] for i in items if 'source' in i] or [i for i in items]
            if items.count(item) == host_limit_count:
                return True
            else:
                return False
        else:
            return False
    except:
        return False


websites = set()
def presigned_expired(url):
    """A Cloudflare R2 link signed hours ago is already dead. Leave it off the list."""
    try:
        base = (url or '').split('|', 1)[0]
        query = urllib_parse.parse_qs(urllib_parse.urlparse(base).query)
        signed = (query.get('X-Amz-Date') or query.get('x-amz-date') or [None])[0]
        expires = (query.get('X-Amz-Expires') or query.get('x-amz-expires') or [None])[0]
        if not signed or expires in (None, ''):
            return False
        started = datetime.datetime.strptime(signed, '%Y%m%dT%H%M%SZ').replace(tzinfo=datetime.timezone.utc)
        deadline = started + datetime.timedelta(seconds=int(expires))
        return datetime.datetime.now(datetime.timezone.utc) >= deadline
    except Exception:
        return False


def check_dupes(url):
    parsed = urllib_parse.urlparse(url)
    website = parsed.hostname + parsed.path
    if website in websites:
        return False
    websites.add(website)
    return True


def append_headers(headers):
    return '|%s' % '&'.join(['%s=%s' % (key, urllib_parse.quote_plus(headers[key])) for key in headers])


def supported_video_extensions():
    try:
        supported_video_extensions = xbmc.getSupportedMedia('video').split('|')
        video_formats = [i for i in supported_video_extensions if i != '' and i != '.zip']
        return video_formats
    except:
        return []


def is_anime(content, type, type_id):
    try:
        r = trakt.getGenre(content, type, type_id)
        return 'anime' in r or 'animation' in r
    except:
        return False


def aliases_to_array(aliases, filter=None):
    try:
        if not filter:
            filter = []
        if isinstance(filter, six.string_types):
            filter = [filter]
        return [x.get('title') for x in aliases if not filter or x.get('country') in filter]
    except:
        return []


def strip_domain(url):
    try:
        url = client_utils.replaceHTMLCodes(url)
        if url.lower().startswith('http') or url.startswith('/'):
            url = re.findall(r'(?://.+?|)(/.+)', url)[0]
        return url
    except:
        return url


def __top_domain(url):
    url = url.replace('\/', '/').replace('///', '//')
    if not (url.startswith('//') or url.startswith('http://') or url.startswith('https://')):
        url = '//' + url
    elements = urllib_parse.urlparse(url)
    domain = elements.netloc or elements.path
    domain = domain.split('@')[-1].split(':')[0]
    regex = r"(?:www\.)?([\w\-]*\.[\w\-]{2,3}(?:\.[\w\-]{2,3})?)$"
    res = re.search(regex, domain)
    if res:
        domain = res.group(1)
    domain = domain.lower()
    return domain


def is_host_valid(url, domains):
    try:
        host = __top_domain(url)
        hosts = [domain.lower() for domain in domains if host and host in domain.lower()]
        if hosts and '.' not in host:
            host = hosts[0]
        if hosts and any([h for h in ['google', 'picasa', 'blogspot'] if h in host]):
            host = 'gvideo'
        if hosts and any([h for h in ['akamaized', 'ocloud'] if h in host]):
            host = 'CDN'
        return any(hosts), host
    except:
        return False, ''


def get_host(url):
    try:
        url = url.replace('\/', '/').replace('///', '//')
        elements = urllib_parse.urlparse(url)
        domain = elements.netloc or elements.path
        domain = domain.split('@')[-1].split(':')[0]
        res = re.search(r"(?:www\.)?([\w\-]*\.[\w\-]{2,3}(?:\.[\w\-]{2,3})?)$", domain)
        if res:
            domain = res.group(1)
        domain = domain.lower()
    except:
        elements = urllib_parse.urlparse(url)
        host = elements.netloc
        domain = host.replace('www.', '')
    return domain


def checkHost(url, hostList):
    host = get_host(url)
    validHost = False
    for i in hostList:
        if i.lower() in url.lower():
            host = i
            validHost = True
            return validHost, host
    return validHost, host


def get_codec(txt):
    if any(value in txt for value in CODEC_H265):
        _codec = "HEVC | "
    elif any(value in txt for value in CODEC_H264):
        _codec = "AVC | "
    elif any(value in txt for value in CODEC_MKV):
        _codec = "MKV | "
    elif any(value in txt for value in CODEC_DIVX):
        _codec = "DIVX | "
    elif any(value in txt for value in CODEC_MPEG):
        _codec = "MPEG | "
    elif any(value in txt for value in CODEC_MP4):
        _codec = "MP4 | "
    elif any(value in txt for value in CODEC_M3U):
        _codec = "M3U | "
    elif any(value in txt for value in CODEC_XVID):
        _codec = "XVID | "
    elif any(value in txt for value in CODEC_AVI):
        _codec = "AVI | "
    else:
        _codec = '0'
    return _codec


def get_audio(txt):
    if any(value in txt for value in AUDIO_8CH):
        _audio = "7.1 | "
    elif any(value in txt for value in AUDIO_6CH):
        _audio = "5.1 | "
    elif any(value in txt for value in AUDIO_2CH):
        _audio = "2.0 | "
    elif any(value in txt for value in AUDIO_1CH):
        _audio = "Mono | "
    else:
        _audio = '0'
    return _audio


_SIZE_RE = re.compile(r'(?<![0-9])(\d+(?:[.,]\d+)?)\s*(gb|gib|mb|mib)\b', re.I)


def get_size(txt):
    """A size written in the link text, such as 1.4 GB. Empty when the text has none."""
    try:
        match = _SIZE_RE.search(txt or '')
        if not match:
            return ''
        number = match.group(1).replace(',', '.')
        unit = match.group(2).upper()
        if unit == 'GIB':
            unit = 'GB'
        elif unit == 'MIB':
            unit = 'MB'
        return '%s %s | ' % (number, unit)
    except Exception:
        return ''


def get_3D(txt):
    if any(value in txt for value in VIDEO_3D):
        _3D = "3D | "
    else:
        _3D = '0'
    return _3D


def _has_token(txt, *tokens):
    hay = ' %s ' % (txt or '')
    for token in tokens:
        if (' %s ' % token) in hay:
            return True
    return False


def get_picture(txt):
    dv = _has_token(txt, 'dolby vision', 'dolbyvision', 'dovi', 'dv')
    hdr = _has_token(txt, 'hdr', 'hdr10', 'hdr10plus')
    if dv and hdr:
        return 'DV | HDR | '
    if dv:
        return 'DV | '
    if hdr:
        return 'HDR | '
    return ''


def get_audio_codec(txt):
    if _has_token(txt, 'atmos'):
        return 'Atmos | '
    if _has_token(txt, 'truehd', 'true hd'):
        return 'TrueHD | '
    if _has_token(txt, 'dts x', 'dtsx'):
        return 'DTS-X | '
    if _has_token(txt, 'dts hd', 'dtshd'):
        return 'DTS-HD | '
    if _has_token(txt, 'dts'):
        return 'DTS | '
    if _has_token(txt, 'ddp', 'eac3', 'dd plus'):
        return 'DD+ | '
    if _has_token(txt, 'ac3', 'dd'):
        return 'DD | '
    if _has_token(txt, 'aac'):
        return 'AAC | '
    return ''


def get_origin(txt):
    if _has_token(txt, 'bluray', 'blu ray', 'bdrip', 'bd rip'):
        return 'BluRay | '
    if _has_token(txt, 'webdl', 'webrip', 'web dl', 'web rip'):
        return 'WEB | '
    return ''


def _quality_hit(txt, tokens):
    """Whole-word quality match. 'hd' in hdhub/hdr must not count as 720p."""
    hay = ' %s ' % (txt or '')
    for token in tokens:
        token = (token or '').strip()
        if not token:
            continue
        if ' %s ' % token in hay:
            return True
        if token == '4k' and re.search(r'(?:^| )4k(?: |hd\b|uhd\b)', hay):
            return True
        core = token[:-1] if token[-1:] in 'pi' and token[:-1].isdigit() else token
        if core.isdigit() and re.search(r'(?:^| )%s(?:[pi])?(?: |$)' % core, hay):
            return True
    return False


def get_quality(txt1, txt2=None):
    if not txt2:
        txt = txt1
    else:
        txt = '%s %s' % (txt1, txt2)
    if _quality_hit(txt, RES_4K + ['4k', '2160']):
        return '4K'
    if _quality_hit(txt, RES_1080):
        return '1080p'
    if _quality_hit(txt, [t for t in RES_720 if t != 'hd']) or _has_token(txt, 'hd', 'hdrip', 'hdtv'):
        return '720p'
    if _quality_hit(txt, [t for t in RES_SD if t != 'sd']) or _has_token(txt, 'sd'):
        return 'SD'
    if _quality_hit(txt, RES_SCR):
        return 'SCR'
    if _quality_hit(txt, RES_CAM):
        return 'CAM'
    return 'SD'


def advertised_quality(*parts):
    hint = ' '.join(str(part or '') for part in parts if part)
    if not hint.strip():
        return None
    quality = get_quality(cleanup(hint))
    if quality == 'SD':
        return None
    return quality


def html_advertised_quality(html):
    text = re.sub(r'<script[\s\S]*?</script>', ' ', html or '', flags=re.I)
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'dbneg\([^)]*\)', ' ', text)
    return advertised_quality(text)


def dbneg_embed_window(html, start, end):
    html = html or ''
    left = html.rfind('embed-selector', 0, start)
    if left < 0:
        left = max(0, start - 180)
    else:
        left = max(0, left - 30)
    right = html.find('embed-selector', end)
    if right < 0:
        right = min(len(html), end + 180)
    return html[left:right]


def get_info(txt1, txt2=None, size=''):
    if not txt2:
        txt = txt1
    else:
        txt = txt1
        txt += txt2
    _codec = get_codec(txt)
    if not _codec or _codec == '0':
        _codec = ''
    _picture = get_picture(txt)
    _audio_codec = get_audio_codec(txt)
    _audio = get_audio(txt)
    if not _audio or _audio == '0':
        _audio = ''
    _origin = get_origin(txt)
    _3D = get_3D(txt)
    if not _3D or _3D == '0':
        _3D = ''
    _info = _codec + _picture + _audio_codec + _audio + (size or '') + _origin + _3D
    return _info


def cleanup(txt):
    try:
        _txt = strip_domain(txt)
        _txt = urllib_parse.unquote(_txt)
        _txt = _txt.lower()
        _txt = re.sub(r'[^a-z0-9 ]+', ' ', _txt)
    except:
        _txt = str(txt.lower())
    return _txt


def cleanupALT(txt):
    try:
        _txt = strip_domain(txt)
        _txt = _txt.upper()
        _txt = re.sub(r'(.+)(\.|\(|\[|\s)(\d{4}|S\d*E\d*|S\d*)(\.|\)|\]|\s)', '', _txt)
        _txt = re.split(r'\.|\(|\)|\[|\]|\s|-', _txt)
        _txt = [i.lower() for i in _txt]
    except:
        _txt = str(txt.lower())
    return _txt


def get_release_quality(release_name, release_link=None):
    try:
        if not release_name:
            return 'SD', []
        size = get_size(release_name) or get_size(release_link or '')
        try:
            release_name = cleanup(release_name)
            if release_link:
                release_link = cleanup(release_link)
        except:
            release_name = cleanupALT(release_name)
            if release_link:
                release_link = cleanupALT(release_link)
        if release_link and release_link == release_name:
            release_link = None
        from_url = get_quality(release_name)
        from_info = get_quality(release_link) if release_link else 'SD'
        if from_info != 'SD':
            quality = from_info
        elif from_url != 'SD':
            quality = from_url
        else:
            quality = 'SD'
        info = get_info(release_name, release_link, size)
        return quality, info
    except:
        return 'SD', []


_SXXEXX = re.compile(r'(?:^|[^a-z0-9])s(\d{1,2})e(\d{1,3})(?:[^a-z0-9]|$)', re.I)
_RELEASE_REGION_HEAD = re.compile(r'^(?:us|uk|u\.s|u\.k|au|ca|nz)(?:\.|$)', re.I)
_TITLE_PREFIX = re.compile(
    r'^(?:the|a|an|us|uk|u\.s|u\.k|au|ca|nz|'
    r'bbc|pbs|hbo|amc|fx|abc|nbc|cbs|fox|cw|itv|sky|'
    r'natgeo|discovery|history|netflix|amazon|apple|hulu|disney)(?:\.|$)',
    re.I,
)
_RELEASE_HEAD = re.compile(
    r'^(?:s\d{1,2}(?:e\d{1,3})?|\d{1,2}x\d{1,3}|(?:19|20)\d{2}|'
    r'1080p|720p|2160p|480p|4k|uhd|web|webdl|webrip|bluray|bdrip|hdtv|dvdrip|'
    r'x264|x265|h264|h265|hevc|avc|hdr|hdr10|dv|remux|'
    r'aac|dts|atmos|ac3|eac3|ddp|truehd|'
    r'hindi|english|tamil|telugu|multi|dual|'
    r'esub|sub|complete|season|pack|episode|'
    r'hdhub|hdhub4u|mkv|mp4)$',
    re.I,
)
_FILENAME_PARAM = re.compile(
    r'(?:filename\*|filename)\s*=\s*(?:UTF-8\'\')?["\']?([^"\';&]+)',
    re.I,
)


def _fully_unquote(text):
    prev = six.ensure_str(text or '')
    for _ in range(6):
        nxt = urllib_parse.unquote(prev)
        if nxt == prev:
            break
        prev = nxt
    return prev


_JUNK_FILE = re.compile(
    r'^(?:player|embed|flix|index|video|stream|play|watch|iframe)\.php$',
    re.I,
)
_BARE_HASH = re.compile(r'^[a-f0-9-]{16,}$', re.I)
_VIDEO_EXT = re.compile(r'\.(mkv|mp4|avi|m4v|webm|ts|m3u8)$', re.I)


def display_filename(text):
    """A release-style name from a link. Empty for player pages, embed ids, and bare hashes."""
    text = _fully_unquote(text or '')
    text = text.split('|')[0].strip()
    if not text:
        return ''
    name = filename_from_url(text)
    if not name:
        if '://' in text or text.startswith('//'):
            path = urllib_parse.urlparse(text).path or ''
            name = path.rsplit('/', 1)[-1]
        else:
            name = text
    name = (name or '').strip()
    if not name or _JUNK_FILE.match(name):
        return ''
    stem = _VIDEO_EXT.sub('', name)
    if _BARE_HASH.match(stem):
        return ''
    if len(re.sub(r'[^A-Za-z]', '', name)) < 3:
        return ''
    if '.' not in name and not _VIDEO_EXT.search(name):
        return ''
    return name


def filename_from_url(url):
    text = _fully_unquote(url or '')
    names = []
    for match in _FILENAME_PARAM.finditer(text):
        name = _fully_unquote(match.group(1)).strip().strip('"').strip("'")
        if name:
            names.append(name)
    return ' '.join(names)


def release_hay(text):
    text = _fully_unquote(text or '')
    extra = filename_from_url(text)
    if extra and extra not in text:
        text = '%s %s' % (text, extra)
    return text


def _dotted_name(text):
    return re.sub(r'[^A-Za-z0-9]+', '.', text or '').strip('.').lower()


def _title_token_in_text(text, tvshowtitle):
    want = _dotted_name(tvshowtitle)
    dotted = _dotted_name(text)
    if not want or not dotted:
        return False
    return bool(re.search(r'(?:^|\.)%s(?:\.|$)' % re.escape(want), dotted))


def _strip_release_affix(dotted, year=None):
    """Drop leading year / region / network / quality tokens."""
    dotted = (dotted or '').strip('.')
    if year:
        dotted = re.sub(r'^(?:%s\.)+' % re.escape(str(year)), '', dotted)
    dotted = re.sub(r'^(?:(?:19|20)\d{2}\.)+', '', dotted)
    changed = True
    while dotted and changed:
        changed = False
        nxt = _RELEASE_REGION_HEAD.sub('', dotted, count=1).strip('.')
        if nxt != dotted:
            dotted, changed = nxt, True
            continue
        nxt = _TITLE_PREFIX.sub('', dotted, count=1).strip('.')
        if nxt != dotted:
            dotted, changed = nxt, True
            continue
        first = dotted.split('.')[0]
        if first and _RELEASE_HEAD.match(first):
            dotted = dotted[len(first):].strip('.')
            changed = True
    return dotted


def _no_extra_show_title(text, tvshowtitle, year=None):
    """False when the text names a longer show (Batman.Caped.Crusader vs Batman)."""
    want = _dotted_name(tvshowtitle)
    dotted = _dotted_name(text)
    if not want or not dotted:
        return True
    match = re.search(r'(?:^|\.)%s(?:\.|$)' % re.escape(want), dotted)
    if not match:
        return True
    after = dotted[match.end():].strip('.')
    if year:
        after = re.sub(r'^(?:%s\.)+' % re.escape(str(year)), '', after)
    after = re.sub(r'^(?:(?:19|20)\d{2}\.)+', '', after)
    after = _RELEASE_REGION_HEAD.sub('', after, count=1).strip('.')
    first = after.split('.')[0] if after else ''
    if not first:
        return True
    return bool(_RELEASE_HEAD.match(first))


def _no_extra_show_prefix(text, tvshowtitle, year=None):
    """False when a longer show comes before the title (Being.Human vs Human)."""
    want = _dotted_name(tvshowtitle)
    dotted = _dotted_name(text)
    if not want or not dotted:
        return True
    match = re.search(r'(?:^|\.)%s(?:\.|$)' % re.escape(want), dotted)
    if not match:
        return True
    return not _strip_release_affix(dotted[:match.start()].strip('.'), year)


def release_title_confirmed(text, tvshowtitle, season=None, episode=None, year=None):
    """True when the release names this title, not a longer one.

    Used to rank results. Does not drop links. Nameless embed URLs stay False.
    """
    text = release_hay(text)
    if not text or not _title_token_in_text(text, tvshowtitle):
        return False
    if not _no_extra_show_title(text, tvshowtitle, year):
        return False
    if not _no_extra_show_prefix(text, tvshowtitle, year):
        return False
    matches = list(_SXXEXX.finditer(' %s ' % text))
    if not matches:
        return True
    if season in (None, '') or episode in (None, ''):
        return False
    try:
        want_s, want_e = int(season), int(episode)
    except Exception:
        return True
    return any(int(match.group(1)) == want_s and int(match.group(2)) == want_e for match in matches)


def episode_release_matches(text, tvshowtitle, season, episode, year=None):
    """Keep host streams for this episode/title.

    Drops a different SxxExx, a longer title (Batman.Caped.Crusader vs Batman),
    or a nameless PixelDrain-style URL with no show title and no season tag.
    """
    text = release_hay(text)
    if not text:
        return False
    if not _no_extra_show_title(text, tvshowtitle, year):
        return False
    if season in (None, '') or episode in (None, ''):
        return _title_token_in_text(text, tvshowtitle)
    blob = ' %s ' % text
    matches = list(_SXXEXX.finditer(blob))
    if not matches:
        return _title_token_in_text(text, tvshowtitle)
    try:
        want_s, want_e = int(season), int(episode)
    except Exception:
        return _title_token_in_text(text, tvshowtitle)
    for match in matches:
        if int(match.group(1)) == want_s and int(match.group(2)) == want_e:
            return True
    return False


