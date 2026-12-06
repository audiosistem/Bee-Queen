import base64
import json
import re
from six.moves.urllib_parse import parse_qs, urlencode, urljoin, urlparse

from resources.lib.modules import client
from resources.lib.modules import scrape_sources
from resources.lib.modules import source_utils


BASE = 'https://api.cineruv.website'
SITE = 'https://cineruv.website'
_API_HOST = 'api.cineruv.website'
_TIMEOUT = '8'
_CAP = 12
_SKIP_HEADERS = {
    'host', 'connection', 'content-length', 'transfer-encoding', 'upgrade',
    'range', 'accept-encoding',
}
_RANK = {'4K': 0, '1080p': 1, '720p': 2, 'SD': 3}
_FOREIGN = re.compile(
    r'(?<!\w)(hindi|tamil|telugu|malayalam|kannada|bengali|french|german|spanish|'
    r'italian|russian|portuguese|japanese|korean|vostfr|truefrench)(?!\w)',
    re.I)
_ENGLISH = re.compile(r'(?<!\w)(english|eng|en|multi|dual)(?!\w)', re.I)


def _num(value):
    if isinstance(value, bool) or value is None:
        return None
    text = str(value).strip()
    if text.isdigit() and len(text) <= 10:
        return int(text)
    return None


def _words(value):
    if not isinstance(value, str):
        return ''
    return ' '.join(re.findall(r'\w+', value.lower()))


def _http(url):
    try:
        parts = urlparse(url)
    except Exception:
        return False
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        return False
    if parts.username or parts.password:
        return False
    path = (parts.path or '').lower()
    if path.endswith(('.jpg', '.jpeg', '.png', '.webp', '.gif', '.vtt', '.srt', '.torrent', '.zip', '.rar')):
        return False
    return True


def _site_headers():
    return {
        'User-Agent': client.UserAgent,
        'Accept': '*/*',
        'Origin': SITE,
        'Referer': SITE + '/',
    }


def _row_headers(row):
    found = {'User-Agent': client.UserAgent}
    bundles = []
    own = row.get('headers')
    if own is not None:
        bundles.append(own)
    hints = row.get('behaviorHints') if isinstance(row.get('behaviorHints'), dict) else {}
    proxy = hints.get('proxyHeaders') if isinstance(hints.get('proxyHeaders'), dict) else {}
    request = proxy.get('request') if isinstance(proxy, dict) else None
    if request is not None:
        bundles.append(request)
    for bundle in bundles:
        if not isinstance(bundle, dict):
            return None
        for key, value in bundle.items():
            if not isinstance(key, str) or not isinstance(value, str) or not key.strip():
                return None
            if any(ord(char) < 32 for char in key + value):
                return None
            if key.strip().lower() in _SKIP_HEADERS:
                continue
            found[key.strip()] = value.strip()
    return found


def _blob(meta):
    raw = json.dumps(meta, separators=(',', ':')).encode('utf-8')
    return base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')


def _unblob(token):
    if not token or len(token) > 800:
        return None
    padded = token + '=' * ((4 - len(token) % 4) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(padded.encode('ascii')).decode('utf-8'))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    tmdb = str(data.get('tmdb') or '')
    kind = data.get('kind')
    ident = data.get('id')
    if not tmdb.isdigit() or tmdb == '0' or kind not in ('movie', 'tv'):
        return None
    if not isinstance(ident, str) or not ident.strip() or len(ident) > 200:
        return None
    season = episode = 0
    if kind == 'tv':
        season, episode = _num(data.get('s')), _num(data.get('e'))
        if season is None or episode is None or season < 0 or episode < 1:
            return None
    return {'tmdb': tmdb, 'kind': kind, 's': season, 'e': episode, 'id': ident.strip()}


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


def _foreign(text):
    if _ENGLISH.search(text or ''):
        return False
    return bool(_FOREIGN.search(text or ''))


def _label(row):
    name = ' '.join(str(row.get('name') or '').split())
    quality = ' '.join(str(row.get('quality') or '').split())
    if quality and quality.lower() not in name.lower():
        name = ('%s %s' % (name, quality)).strip()
    return name[:180]


def _spread(rows):
    buckets = {}
    order = []
    for row in rows:
        key = row['quality'] or ''
        if key not in buckets:
            order.append(key)
            buckets[key] = []
        buckets[key].append(row)
    order.sort(key=lambda key: _RANK.get(key, 9))
    chosen = []
    while len(chosen) < _CAP and any(buckets[key] for key in order):
        for key in order:
            if not buckets[key]:
                continue
            chosen.append(buckets[key].pop(0))
            if len(chosen) >= _CAP:
                break
    return chosen


class source:
    def __init__(self):
        self.results = []
        self.domains = ['cineruv.website', 'api.cineruv.website']
        self.base_link = SITE
        self.probe_link = BASE + '/api/media/movie/550'
        self.headers = {
            'User-Agent': client.UserAgent,
            'Accept': 'application/json',
            'Origin': SITE,
            'Referer': SITE + '/',
        }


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
        data = parse_qs(url)
        data = dict([(key, data[key][0]) if data[key] else (key, '') for key in data])
        data['season'], data['episode'] = season, episode
        return urlencode(data)


    def sources(self, url, hostDict):
        try:
            if not url:
                return self.results
            data = parse_qs(url)
            data = dict([(key, data[key][0]) if data[key] else (key, '') for key in data])
            tmdb = str(data.get('tmdb') or '')
            if not tmdb.isdigit():
                return self.results
            kind = 'tv' if data.get('media') == 'tv' else 'movie'
            season = episode = 0
            if kind == 'tv':
                season, episode = _num(data.get('season')), _num(data.get('episode'))
                if season is None or episode is None or season < 0 or episode < 1:
                    return self.results
            for row in self._collect(tmdb, kind, season, episode, refresh=False):
                extra = row['headers']
                play = row['url'] + source_utils.append_headers(extra) if extra else row['url']
                if row.get('id'):
                    play = _tag(play, {
                        'tmdb': tmdb, 'kind': kind, 'id': row['id'],
                        's': season, 'e': episode,
                    })
                item = scrape_sources.make_direct_item(
                    hostDict, play, host='Direct', info='Cineruv %s' % row['label'],
                    prep=True, quality=row['quality'] or None)
                if not item.get('url'):
                    continue
                shown = source_utils.display_filename(row['label'])
                if shown and not item.get('name'):
                    item['name'] = shown
                item['source'] = 'Cineruv'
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
                for row in self._collect(meta['tmdb'], meta['kind'], meta['s'], meta['e'], refresh=True):
                    if row.get('id') == meta['id']:
                        extra = row['headers']
                        fresh = row['url'] + source_utils.append_headers(extra) if extra else row['url']
                        break
            except Exception:
                fresh = ''
        if fresh:
            return fresh
        if headers:
            return base + '|' + headers
        return base


    def _get(self, path, params=None):
        link = BASE + path
        if params:
            link += '?' + urlencode(params)
        data = client.request(link, headers=self.headers, timeout=_TIMEOUT, output='json')
        if not isinstance(data, dict):
            return None
        return data


    def _collect(self, tmdb, kind, season, episode, refresh=False):
        catalogue = self._get('/api/media/%s/%s' % (kind, tmdb))
        if not catalogue:
            return []
        title = catalogue.get('title')
        if _num(catalogue.get('id')) != int(tmdb) or catalogue.get('type') != kind or not _words(title):
            return []
        year = _num(catalogue.get('year'))
        if kind == 'movie' and (year is None or not 1800 <= year <= 2200):
            return []
        if kind == 'tv':
            seasons = catalogue.get('seasons')
            if not isinstance(seasons, list) or not any(
                    isinstance(row, dict) and _num(row.get('seasonNumber')) == season for row in seasons):
                return []
            details = self._get('/api/media/tv/%s/season/%s' % (tmdb, season))
            episodes = details.get('episodes') if isinstance(details, dict) else None
            if not isinstance(details, dict) or _num(details.get('seasonNumber')) != season:
                return []
            if not isinstance(episodes, list) or not any(
                    isinstance(row, dict) and _num(row.get('episodeNumber')) == episode for row in episodes):
                return []
        params = {'tmdbId': tmdb, 'type': kind, 'title': title, 'language': 'en'}
        if year is not None:
            params['year'] = year
        if kind == 'tv':
            params['season'] = season
            params['episode'] = episode
        if refresh:
            params['refresh'] = '1'
        payload = self._get('/api/stream', params)
        if not payload or payload.get('success') is not True or _words(payload.get('title')) != _words(title):
            return []
        if kind == 'movie':
            if _num(payload.get('year')) != year:
                return []
        elif _num(payload.get('season')) != season or _num(payload.get('episode')) != episode:
            return []
        return _spread(self._candidates(payload))


    def _candidates(self, payload):
        rows = payload.get('primarySources')
        if not isinstance(rows, list):
            return []
        providers = payload.get('allProviders')
        if isinstance(providers, dict):
            more = []
            for group in list(providers.values())[:12]:
                if isinstance(group, list):
                    more.extend(group[:40])
            rows = list(rows[:80]) + more
        found = []
        seen = set()
        identities = set()
        for row in rows[:240]:
            if not isinstance(row, dict):
                continue
            kind = str(row.get('type') or '').lower()
            if kind and kind not in ('hls', 'mp4', 'mkv'):
                continue
            link = row.get('url')
            if not isinstance(link, str):
                continue
            link = urljoin(BASE + '/', link)
            if not _http(link):
                continue
            # A link on the catalogue host is already signed. The site headers
            # belong on that request. Anywhere else, keep the headers the row declares.
            if (urlparse(link).hostname or '').lower() == _API_HOST:
                headers = _site_headers()
            else:
                headers = _row_headers(row)
                if headers is None:
                    continue
            label = _label(row)
            if _foreign(label):
                continue
            ident = row.get('id')
            if not isinstance(ident, str) or not ident.strip() or len(ident) > 200:
                ident = ''
            else:
                ident = ident.strip()
            signature = (link, tuple(sorted(headers.items())))
            if signature in seen or (ident and ident in identities):
                continue
            seen.add(signature)
            if ident:
                identities.add(ident)
            found.append({
                'url': link,
                'headers': headers,
                'label': label or 'Cineruv',
                'quality': source_utils.advertised_quality(label),
                'id': ident,
            })
        return found
