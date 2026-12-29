# -*- coding: utf-8 -*-
"""ok.ru resolver — extrage HLS stream + subtitleTracks din metadata embed"""
import json
import re
import requests
import xbmc

_LABEL = '[OKRU]'
_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
       '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36')
_HEADERS = {
    'User-Agent': _UA,
    'Accept-Language': 'en-US,en;q=0.9',
    'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8',
}

# ok.ru: ultra = 2160p, quad = 1440p, full = 1080p, hd = 720p
_QUALITY_ORDER = ('ultra', 'quad', '1080p', 'full', '720p', 'hd', 'sd', 'low', 'lowest', 'mobile')


def _video_id(url):
    m = re.search(r'ok\.ru/(?:video(?:embed)?|dk\?cmd=VideoPlayer)/(\d+)', url)
    return m.group(1) if m else None


def _best_video_url(videos):
    """Alege cel mai bun URL din lista videos[] by quality name."""
    by_name = {v.get('name', '').lower(): v.get('url', '') for v in videos if v.get('url')}
    for q in _QUALITY_ORDER:
        if q in by_name:
            return by_name[q]
    return next(iter(by_name.values()), None) if by_name else None


def _prin_server(url):
    """Serverul rezolvă prin releul de pe VPS (oct 2026): adresa nu cere antete,
    iar ok.ru nu mai plafonează IP-ul din România la ~2 Mbit/s. Linkurile luate
    direct de aici sunt legate de User-Agent, pe care Kodi nu-l trimite."""
    try:
        from resources.lib.resolvers._common import THRAX_BASE, THRAX_HEADERS
        r = requests.get(f'{THRAX_BASE}/okru/resolve', params={'url': url},
                         headers=THRAX_HEADERS, timeout=20)
        r.raise_for_status()
        d = r.json()
    except Exception as e:
        xbmc.log(f'{_LABEL} server: {e}', xbmc.LOGWARNING)
        return None
    if not d.get('url'):
        return None
    flux = d['url']
    if d.get('referer'):                     # rezolvat local pe server: trimitem și antetele
        flux += f"|Referer={d['referer']}&User-Agent={requests.utils.quote(_UA)}"
    xbmc.log(f"{_LABEL} prin server ({d.get('via', 'local')}): {flux[:80]}", xbmc.LOGINFO)
    return {'url': flux, 'video_id': _video_id(url), 'subtitles': d.get('subtitles') or []}


def resolve(url):
    """Returnează {'url': stream_url, 'subtitles': [sub_url, ...]} sau None."""
    prin_server = _prin_server(url)
    if prin_server:
        return prin_server
    video_id = _video_id(url)
    if not video_id:
        xbmc.log(f'{_LABEL} Nu am putut extrage video_id din {url}', xbmc.LOGWARNING)
        return None

    embed_url = f'https://ok.ru/videoembed/{video_id}'
    try:
        r = requests.get(embed_url, headers=_HEADERS, timeout=15)
        r.raise_for_status()
        html = r.text
    except Exception as e:
        xbmc.log(f'{_LABEL} GET {embed_url}: {e}', xbmc.LOGWARNING)
        return None

    # Extrage data-options (HTML entities decodate de requests/html.parser)
    m = re.search(r'data-options="([^"]+)"', html)
    if not m:
        xbmc.log(f'{_LABEL} data-options negăsit în pagina {embed_url}', xbmc.LOGWARNING)
        return None

    try:
        opts = json.loads(m.group(1).replace('&quot;', '"').replace('&amp;', '&'))
        metadata = opts['flashvars']['metadata']
        if isinstance(metadata, str):          # din oct 2026 vine deja ca obiect
            metadata = json.loads(metadata)
    except Exception as e:
        xbmc.log(f'{_LABEL} Eroare parsare metadata: {e}', xbmc.LOGWARNING)
        return None

    # Stream URL — preferăm HLS; fallback la videos[]
    stream_url = metadata.get('ondemandHls') or _best_video_url(metadata.get('videos', []))
    if not stream_url:
        xbmc.log(f'{_LABEL} Niciun stream găsit pentru {video_id}', xbmc.LOGWARNING)
        return None

    # Subtitrări
    sub_tracks = metadata.get('movie', {}).get('subtitleTracks', [])
    subtitles = []
    for track in sub_tracks:
        sub_url = track.get('url', '')
        if sub_url.startswith('//'):
            sub_url = 'https:' + sub_url
        if sub_url:
            subtitles.append({
                'url':      sub_url,
                'language': track.get('language', 'und'),
            })

    xbmc.log(f'{_LABEL} {video_id}: stream OK, {len(subtitles)} subtitrări', xbmc.LOGINFO)
    stream_url += f'|User-Agent={requests.utils.quote(_UA)}&Referer=https://ok.ru/'
    return {'url': stream_url, 'video_id': video_id, 'subtitles': subtitles}
