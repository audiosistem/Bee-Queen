# -*- coding: utf-8 -*-

import re
from six.moves.urllib_parse import parse_qs, quote, urlencode, urlparse

from resources.lib.modules import client
from resources.lib.modules import scrape_sources
from resources.lib.modules import source_utils


BASE = 'https://archive-addon.onrender.com'
_TIMEOUT = '16'
_CAP = 8
_FULL = re.compile(r'\bfull\s+movie\b', re.I)
_PREVIEW = re.compile(
    r'(?<![a-z0-9])(?:trailers?|teasers?|samples?|previews?|clips?)(?![a-z0-9])', re.I)
_HOURS = re.compile(r'(?:(\d+)\s*h(?:ours?)?)?\s*(\d+)\s*m(?:in(?:utes?)?)?', re.I)


def _http(url):
    if not isinstance(url, str) or not url.startswith('http'):
        return False
    try:
        parts = urlparse(url)
    except Exception:
        return False
    return parts.scheme in ('http', 'https') and bool(parts.hostname)


def _text(row):
    hints = row.get('behaviorHints') if isinstance(row.get('behaviorHints'), dict) else {}
    parts = [row.get('name') or '', row.get('title') or '', row.get('description') or '',
             hints.get('filename') or '']
    return ' '.join(str(part) for part in parts if part)


def _minutes(text):
    match = _HOURS.search(text or '')
    if not match:
        return None
    hours = int(match.group(1) or 0)
    mins = int(match.group(2) or 0)
    return hours * 60 + mins


def _headers(row):
    found = {}
    hints = row.get('behaviorHints') if isinstance(row.get('behaviorHints'), dict) else {}
    proxy = hints.get('proxyHeaders') if isinstance(hints.get('proxyHeaders'), dict) else {}
    for bundle in (row.get('headers'), proxy.get('request') if isinstance(proxy, dict) else None):
        if not isinstance(bundle, dict):
            continue
        for key, value in bundle.items():
            if isinstance(key, str) and isinstance(value, str) and key and value:
                found[key] = value
    return found


class source:
    def __init__(self):
        self.results = []
        self.domains = ['archive-addon.onrender.com', 'archive.org']
        self.base_link = BASE
        self.probe_link = BASE + '/stream/movie/tt0063350.json'
        self.headers = {
            'User-Agent': client.UserAgent,
            'Accept': 'application/json',
        }
        self.probe_headers = dict(self.headers)


    def movie(self, imdb, tmdb, title, localtitle, aliases, year):
        ident = str(imdb or '').strip()
        if ident and not ident.startswith('tt'):
            ident = 'tt' + re.sub(r'[^0-9]', '', ident)
        if not re.fullmatch(r'tt\d+', ident or ''):
            return
        return urlencode({'imdb': ident, 'media': 'movie'})


    def sources(self, url, hostDict):
        try:
            if not url:
                return self.results
            data = parse_qs(url)
            data = dict([(i, data[i][0]) if data[i] else (i, '') for i in data])
            imdb = str(data.get('imdb') or '')
            if not re.fullmatch(r'tt\d+', imdb):
                return self.results
            link = '%s/stream/movie/%s.json' % (BASE, quote(imdb, safe=''))
            payload = client.request(link, headers=self.headers, timeout=_TIMEOUT, output='json')
            rows = payload.get('streams') if isinstance(payload, dict) else None
            if not isinstance(rows, list):
                return self.results
            added = 0
            for row in rows:
                if added >= _CAP:
                    break
                if not isinstance(row, dict) or row.get('infoHash') or row.get('externalUrl') or row.get('drm'):
                    continue
                play = row.get('url')
                if not _http(play):
                    continue
                text = _text(row)
                if not _FULL.search(text) or _PREVIEW.search(text):
                    continue
                minutes = _minutes(text)
                if minutes is not None and minutes < 40:
                    continue
                extra = _headers(row)
                if extra:
                    play = play + source_utils.append_headers(extra)
                quality = source_utils.advertised_quality(text)
                info = 'Internet Archive'
                shown = ' '.join(text.split())[:180]
                if shown:
                    info = '%s %s' % (info, shown)
                item = scrape_sources.make_direct_item(
                    hostDict, play, host='Direct', info=info, prep=True, quality=quality or None)
                if not item.get('url'):
                    continue
                item['source'] = 'Internet Archive'
                if scrape_sources.check_host_limit(item['source'], self.results):
                    continue
                self.results.append(item)
                added += 1
            return self.results
        except Exception:
            return self.results


    def resolve(self, url):
        return url
