import base64
import json
import re
from six.moves.urllib_parse import parse_qs, unquote, urlencode, urljoin, urlparse

from resources.lib.modules import client
from resources.lib.modules import scrape_sources
from resources.lib.modules import source_utils


BASE = 'https://embed.vidrift.net'
HOST = 'embed.vidrift.net'
# A browser agent is refused. This one is accepted.
_AGENT = 'VidCore'
_AUDIO = ('original', 'english')
_PATH = re.compile(r'/api/orion/[A-Za-z0-9._~%-]+/(?:video\.mp4|master\.m3u8)\Z')


def _num(value):
    text = str(value or '').strip()
    if text.isdigit() and len(text) <= 10:
        return int(text)
    return None


def _quality(row):
    height = 0
    rungs = row.get('rungs') if isinstance(row, dict) else None
    if isinstance(rungs, list):
        for rung in rungs:
            if not isinstance(rung, dict):
                continue
            found = _num(rung.get('height'))
            if found and found > height:
                height = found
    if height >= 2160:
        return '4K'
    if height >= 1080:
        return '1080p'
    if height >= 720:
        return '720p'
    if height:
        return 'SD'
    return ''


def _blob(meta):
    raw = json.dumps(meta, separators=(',', ':')).encode('utf-8')
    return base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')


def _unblob(token):
    if not token or len(token) > 400:
        return None
    padded = token + '=' * ((4 - len(token) % 4) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(padded.encode('ascii')).decode('utf-8'))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    tmdb = _num(data.get('tmdb'))
    kind = data.get('kind')
    audio = str(data.get('audio') or '').lower()
    if not tmdb or kind not in ('movie', 'tv') or audio not in _AUDIO:
        return None
    season = episode = 0
    if kind == 'tv':
        season, episode = _num(data.get('s')), _num(data.get('e'))
        if season is None or not episode:
            return None
    return {'tmdb': tmdb, 'kind': kind, 's': season, 'e': episode, 'audio': audio}


def _split(url):
    play, sep, tail = (url or '').partition('|')
    base, mark, frag = play.partition('#grc=')
    meta = _unblob(frag) if mark else None
    if not mark:
        base = play
    return base, (tail if sep else ''), meta


def _tag(play, meta):
    link, sep, tail = play.partition('|')
    link = link.split('#', 1)[0] + '#grc=' + _blob(meta)
    return link + ('|' + tail if sep else '')


def _headers(route):
    return {
        'User-Agent': _AGENT,
        'Accept': 'application/json',
        'Referer': BASE + '/embed/' + route,
    }


def _boot(route):
    link = BASE + '/api/boot/' + route
    headers = _headers(route)
    opened = client.request(link, headers=headers, timeout='8', output='extended')
    if not isinstance(opened, tuple) or len(opened) < 5:
        return None
    body, _sent, _content, _cookie, final = opened
    asked, got = urlparse(link), urlparse(final or '')
    if (got.scheme != asked.scheme or (got.hostname or '').lower() != HOST
            or unquote(got.path or '').rstrip('/') != unquote(asked.path or '').rstrip('/')):
        return None
    if isinstance(body, bytes):
        body = body.decode('utf-8', 'ignore')
    try:
        data = json.loads(body)
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _streams(tmdb, kind, season, episode):
    route = '%s/%d' % (kind, tmdb)
    if kind == 'tv':
        route += '/%d/%d' % (season, episode)
    body = _boot(route)
    meta = body.get('meta') if isinstance(body, dict) else None
    if not isinstance(meta, dict) or meta.get('type') != kind or _num(meta.get('tmdbId')) != tmdb:
        return []
    if kind == 'tv' and (_num(meta.get('season')), _num(meta.get('episode'))) != (season, episode):
        return []
    rows = meta.get('orionStreams')
    if not isinstance(rows, list):
        return []
    found = []
    seen = set()
    for row in rows[:40]:
        if not isinstance(row, dict) or row.get('provider') != 'Orion':
            continue
        kind_row = str(row.get('type') or '').lower()
        if kind_row not in ('hls', 'mp4'):
            continue
        label = row.get('name')
        link = row.get('url')
        if not isinstance(label, str) or not isinstance(link, str):
            continue
        audio = label.partition('·')[2].strip().lower()
        if audio not in _AUDIO:
            continue
        link = urljoin(BASE + '/', link)
        parts = urlparse(link)
        if parts.scheme != 'https' or (parts.hostname or '').lower() != HOST or not _PATH.match(parts.path or ''):
            continue
        if (audio, link) in seen:
            continue
        seen.add((audio, link))
        found.append({
            'url': link,
            'audio': audio,
            'quality': _quality(row),
            'headers': {
                'User-Agent': _AGENT,
                'Referer': BASE + '/embed/' + route,
            },
        })
    counts = {}
    for row in found:
        counts[row['audio']] = counts.get(row['audio'], 0) + 1
    return [row for row in found if counts[row['audio']] == 1]


class source:
    def __init__(self):
        self.results = []
        self.domains = [HOST]
        self.base_link = BASE
        self.probe_link = BASE + '/embed/movie/550'
        self.headers = _headers('movie/550')
        self.probe_headers = dict(self.headers)


    def movie(self, imdb, tmdb, title, localtitle, aliases, year):
        if not str(tmdb or '').isdigit() or str(tmdb) in ('0', 'None'):
            return
        return urlencode({'tmdb': tmdb, 'media': 'movie'})


    def tvshow(self, imdb, tmdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year):
        if not str(tmdb or '').isdigit() or str(tmdb) in ('0', 'None'):
            return
        return urlencode({'tmdb': tmdb, 'media': 'tv'})


    def episode(self, url, imdb, tmdb, tvdb, title, premiered, season, episode):
        if not url:
            return
        url = parse_qs(url)
        url = dict([(i, url[i][0]) if url[i] else (i, '') for i in url])
        url['season'], url['episode'] = season, episode
        return urlencode(url)


    def sources(self, url, hostDict):
        try:
            if not url:
                return self.results
            data = parse_qs(url)
            data = dict([(i, data[i][0]) if data[i] else (i, '') for i in data])
            tmdb = _num(data.get('tmdb'))
            if not tmdb:
                return self.results
            kind = 'tv' if data.get('media') == 'tv' else 'movie'
            season = episode = 0
            if kind == 'tv':
                season, episode = _num(data.get('season')), _num(data.get('episode'))
                if season is None or not episode:
                    return self.results
            for row in _streams(tmdb, kind, season, episode):
                extra = row['headers']
                play = row['url'] + source_utils.append_headers(extra)
                play = _tag(play, {
                    'tmdb': tmdb, 'kind': kind, 's': season, 'e': episode, 'audio': row['audio'],
                })
                label = 'Orion ' + row['audio'].title()
                item = scrape_sources.make_direct_item(
                    hostDict, play, host='Direct', info='VidRift %s' % label,
                    prep=True, quality=row['quality'] or None)
                if not item.get('url'):
                    continue
                item['source'] = 'VidRift'
                if scrape_sources.check_host_limit(item['source'], self.results):
                    break
                self.results.append(item)
            return self.results
        except Exception:
            return self.results


    def resolve(self, url):
        base, headers, meta = _split(url or '')
        fresh = ''
        if meta:
            try:
                for row in _streams(meta['tmdb'], meta['kind'], meta['s'], meta['e']):
                    if row['audio'] == meta['audio']:
                        fresh = row['url'] + source_utils.append_headers(row['headers'])
                        break
            except Exception:
                fresh = ''
        if fresh:
            return fresh
        if headers:
            return base + '|' + headers
        return base
