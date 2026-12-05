import json
import threading
import time
from six.moves.urllib_parse import parse_qs, urlencode, urlparse

from resources.lib.modules import client
from resources.lib.modules import scrape_sources
from resources.lib.modules import source_utils


API = 'https://scrapper.rivestream.app/api/provider'
# Abyss is primesrc.me and stops on a browser challenge. These five are JSON.
_SERVERS = ('mirage', 'apogee', 'vanguard', 'pulse', 'citadel')
_TIMEOUT = '8'
_BUDGET = 9


def _media(row):
    if not isinstance(row, dict):
        return None, None
    url = row.get('url')
    headers = row.get('headers') if isinstance(row.get('headers'), dict) else {}
    if not isinstance(url, str) or not url.startswith('http'):
        return None, None
    parts = urlparse(url)
    if parts.hostname == 'proxy.valhallastream.com' and parts.path == '/m3u8':
        query = parse_qs(parts.query)
        inner = (query.get('url') or [''])[0]
        try:
            supplied = json.loads((query.get('headers') or ['{}'])[0])
        except Exception:
            return None, None
        if not isinstance(supplied, dict) or not isinstance(inner, str) or not inner.startswith('http'):
            return None, None
        merged = dict(headers)
        merged.update(supplied)
        headers = merged
        url = inner
    clean = {}
    for key, value in headers.items():
        if isinstance(key, str) and isinstance(value, str) and key and value:
            clean[key] = value
    return url, clean


class source:
    def __init__(self):
        self.results = []
        self._lock = threading.Lock()
        self._accepting = False
        self.domains = ['scrapper.rivestream.app', 'rivestream.app']
        self.base_link = 'https://www.rivestream.app'
        self.probe_link = API + '?provider=pulse&id=550'
        self.headers = {
            'User-Agent': client.UserAgent,
            'Accept': 'application/json',
            'Referer': self.base_link + '/',
            'Origin': self.base_link,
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
            tmdb = data.get('tmdb')
            if not tmdb:
                return self.results
            query = {'id': tmdb}
            if data.get('media') == 'tv':
                if not data.get('season') or not data.get('episode'):
                    return self.results
                query['season'], query['episode'] = data['season'], data['episode']
            self._accepting = True
            try:
                threads = []
                for server in _SERVERS:
                    params = dict(query, provider=server)
                    thread = threading.Thread(target=self._server, args=(hostDict, server, params))
                    thread.daemon = True
                    thread.start()
                    threads.append(thread)
                deadline = time.time() + _BUDGET
                for thread in threads:
                    remaining = deadline - time.time()
                    if remaining <= 0:
                        break
                    thread.join(remaining)
            finally:
                with self._lock:
                    self._accepting = False
            return self.results
        except Exception:
            return self.results


    def _server(self, hostDict, server, params):
        try:
            payload = client.request(API + '?' + urlencode(params), headers=self.headers,
                                     timeout=_TIMEOUT, output='json')
            data = payload.get('data') if isinstance(payload, dict) else None
            rows = data.get('sources') if isinstance(data, dict) else None
            if not isinstance(rows, list):
                return
            label = server.title()
            added = 0
            for row in rows:
                if added >= 4:
                    break
                link, extra = _media(row)
                if not link:
                    continue
                hint = row.get('quality') or ''
                quality = source_utils.advertised_quality(hint)
                info = 'RiveStream %s' % label
                if hint:
                    info = '%s %s' % (info, hint)
                play = link + source_utils.append_headers(extra) if extra else link
                item = scrape_sources.make_direct_item(
                    hostDict, play, host='Direct', info=info, quality=quality)
                if not item.get('url'):
                    continue
                chips = item.get('info') or ''
                item['info'] = ('%s | %s' % (label, chips)).strip(' |')
                item['source'] = 'RiveStream'
                with self._lock:
                    if not self._accepting:
                        return
                    if scrape_sources.check_host_limit(item['source'], self.results):
                        return
                    self.results.append(item)
                added += 1
        except Exception:
            return


    def resolve(self, url):
        return url
