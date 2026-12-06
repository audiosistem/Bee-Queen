import re
import threading
import time
from six.moves.urllib_parse import parse_qs, quote, urlencode, urlparse

from resources.lib.modules import client
from resources.lib.modules import scrape_sources
from resources.lib.modules import source_utils


# Public Stremio stream add-ons. Direct files, not torrents.
_CATALOGUES = (
    ('PlavioHD', 'https://hd.plavio.site'),
    ('CNCVerse', 'https://cncverse.dpdns.org'),
    ('Flix-Streams', 'https://free.flixnest.app'),
)
_TIMEOUT = '12'
_BUDGET = 14
_PER_CATALOGUE = 8
_SUBTITLE = re.compile(r'\b(subs?|subtitles?|subbed)\b', re.I)
_FOREIGN = re.compile(
    r'(?<!\w)(hindi|tamil|telugu|malayalam|kannada|bengali|french|german|spanish|'
    r'italian|russian|portuguese|japanese|korean|vostfr|truefrench)(?!\w)|🇮🇳|🇫🇷|🇩🇪|🇪🇸|🇷🇺',
    re.I)
_ENGLISH = re.compile(r'(?<!\w)(english|eng|en|multi|dual)(?!\w)|🇬🇧|🇺🇸', re.I)
_LANG_ENGLISH = {'en', 'eng', 'english', 'en-us', 'en-gb'}
_LANG_FOREIGN = {
    'hi', 'hin', 'hindi', 'ta', 'tam', 'tamil', 'te', 'tel', 'telugu',
    'ml', 'mal', 'malayalam', 'kn', 'kan', 'kannada', 'bn', 'ben', 'bengali',
    'fr', 'fra', 'fre', 'french', 'de', 'deu', 'ger', 'german',
    'es', 'spa', 'spanish', 'it', 'ita', 'italian', 'ru', 'rus', 'russian',
    'pt', 'por', 'portuguese', 'ja', 'jpn', 'japanese', 'ko', 'kor', 'korean',
    'vostfr', 'truefrench',
}


def _http(url):
    if not isinstance(url, str) or not url.startswith('http'):
        return False
    if url.startswith('magnet:') or url.lower().split('?', 1)[0].endswith('.torrent'):
        return False
    try:
        parts = urlparse(url)
    except Exception:
        return False
    return parts.scheme in ('http', 'https') and bool(parts.hostname)


def _headers(row):
    found = {}
    hints = row.get('behaviorHints') if isinstance(row.get('behaviorHints'), dict) else {}
    proxy = hints.get('proxyHeaders') if isinstance(hints.get('proxyHeaders'), dict) else {}
    bundles = [row.get('headers'), proxy.get('request') if isinstance(proxy, dict) else None]
    for bundle in bundles:
        if not isinstance(bundle, dict):
            continue
        for key, value in bundle.items():
            if isinstance(key, str) and isinstance(value, str) and key and value:
                found[key] = value
    return found


def _label(row):
    parts = [row.get('name') or '', row.get('title') or '', row.get('description') or '']
    hints = row.get('behaviorHints') if isinstance(row.get('behaviorHints'), dict) else {}
    filename = hints.get('filename') or ''
    if filename:
        parts.append(filename)
    return ' '.join(str(part) for part in parts if part)


def _codes(row):
    declared = row.get('languages') if isinstance(row, dict) else None
    if declared is None and isinstance(row, dict):
        declared = row.get('language')
    if isinstance(declared, str):
        declared = re.split(r'[,/;+|\s]+', declared)
    if not isinstance(declared, list):
        return set()
    return set(value.lower() for value in declared if isinstance(value, str) and value.strip())


def _audio_text(row):
    hints = row.get('behaviorHints') if isinstance(row.get('behaviorHints'), dict) else {}
    filename = hints.get('filename') if isinstance(hints.get('filename'), str) else ''
    description = row.get('description') or row.get('title') or ''
    lines = description.splitlines() if isinstance(description, str) else []
    kept = [line for line in lines if not _SUBTITLE.search(line)]
    return ' '.join([str(row.get('name') or ''), filename] + kept)


def _foreign_only(row):
    # The name and filename decide first. A subtitle line does not. A language
    # tag is only used when those lines never say which language it is.
    # English, dual, and multi stay.
    text = _audio_text(row)
    if _ENGLISH.search(text):
        return False
    if _FOREIGN.search(text):
        return True
    codes = _codes(row)
    if codes & _LANG_ENGLISH:
        return False
    if codes and codes <= _LANG_FOREIGN:
        return True
    return False


class source:
    def __init__(self):
        self.results = []
        self._lock = threading.Lock()
        self._accepting = False
        self.domains = ['hd.plavio.site', 'cncverse.dpdns.org', 'free.flixnest.app']
        self.base_link = 'https://hd.plavio.site'
        self.probe_require_all = True
        self.probe_link = [
            'https://hd.plavio.site/stream/movie/tmdb:550.json',
            'https://cncverse.dpdns.org/stream/movie/tmdb:550.json',
            'https://free.flixnest.app/stream/movie/tmdb:550.json',
        ]
        self.headers = {
            'User-Agent': client.UserAgent,
            'Accept': 'application/json',
        }


    def movie(self, imdb, tmdb, title, localtitle, aliases, year):
        if not str(tmdb or '').isdigit() or str(tmdb) in ('0', 'None'):
            if not str(imdb or '').startswith('tt'):
                return
        return urlencode({
            'imdb': imdb or '', 'tmdb': tmdb or '', 'media': 'movie',
            'title': title or localtitle or '', 'year': year or '',
        })


    def tvshow(self, imdb, tmdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year):
        if not str(tmdb or '').isdigit() or str(tmdb) in ('0', 'None'):
            if not str(imdb or '').startswith('tt'):
                return
        return urlencode({
            'imdb': imdb or '', 'tmdb': tmdb or '', 'media': 'series',
            'title': tvshowtitle or localtvshowtitle or '', 'year': year or '',
        })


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
            media_id = self._media_id(data)
            if not media_id:
                return self.results
            kind = 'movie'
            if data.get('media') == 'series':
                if not data.get('season') or not data.get('episode'):
                    return self.results
                kind = 'series'
                media_id = '%s:%s:%s' % (media_id, data['season'], data['episode'])
            self._accepting = True
            try:
                threads = []
                for name, base in _CATALOGUES:
                    # Episode rows from Flix-Streams are HubDrive files named
                    # video.mkv. They sort first on the advertised 4K and the
                    # body is a refusal, a stub, or another show. Movies stay.
                    if kind == 'series' and name == 'Flix-Streams':
                        continue
                    link = '%s/stream/%s/%s.json' % (base, kind, quote(media_id, safe=':'))
                    thread = threading.Thread(target=self._catalogue, args=(hostDict, name, link))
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


    def _media_id(self, data):
        tmdb = str(data.get('tmdb') or '').strip()
        if tmdb.isdigit() and tmdb not in ('0', 'None'):
            return 'tmdb:' + tmdb
        imdb = str(data.get('imdb') or '').strip()
        if imdb.startswith('tt') and imdb[2:].isdigit():
            return imdb
        return ''


    def _catalogue(self, hostDict, name, url):
        try:
            payload = client.request(url, headers=self.headers, timeout=_TIMEOUT, output='json')
            rows = payload.get('streams') if isinstance(payload, dict) else None
            if not isinstance(rows, list):
                return
            chosen = []
            for row in rows:
                if not isinstance(row, dict) or row.get('infoHash') or row.get('externalUrl') or row.get('drm'):
                    continue
                link = row.get('url')
                if not _http(link):
                    continue
                text = _label(row)
                if _foreign_only(row):
                    continue
                quality = source_utils.advertised_quality(text)
                chosen.append((0 if quality else 1, quality or '', row, link, text))
            chosen.sort(key=lambda item: item[0])
            added = 0
            for _rank, quality, row, link, text in chosen:
                if added >= _PER_CATALOGUE:
                    break
                extra = _headers(row)
                play = link + source_utils.append_headers(extra) if extra else link
                info = name
                if text:
                    info = '%s %s' % (name, ' '.join(text.split())[:180])
                item = scrape_sources.make_direct_item(
                    hostDict, play, host='Direct', info=info, prep=True, quality=quality or None)
                if not item.get('url'):
                    continue
                shown = source_utils.display_filename(text)
                if shown and not item.get('name'):
                    item['name'] = shown
                item['source'] = name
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
