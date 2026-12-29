# -*- coding: utf-8 -*-

import re
import time
import unicodedata
from six.moves.urllib_parse import parse_qs, quote, urlencode

from resources.lib.modules import client
from resources.lib.modules import scrape_sources
from resources.lib.modules import source_utils
from resources.lib.modules import tmdb_utils


SITE = 'https://archive.org'
_TIMEOUT = '16'
_CAP = 8
_ITEM_LIMIT = 8
_FULL_LENGTH = 40 * 60
_COLLECTIONS = {'feature_films', 'silent_films', 'film_noir', 'scifi_horror', 'comedy_films', 'short_films'}
_LICENCE = re.compile(
    r'^https?://(?:www\.)?creativecommons\.org/(licenses/(?:by|by-sa|by-nd|by-nc|by-nc-sa|by-nc-nd)/'
    r'|publicdomain/(?:mark|zero)/|licenses/publicdomain(?:/|$))', re.I)
_EXCLUDED = re.compile(
    r'\b(?:trailers?|teasers?|samples?|previews?|clips?|reviews?|commentary|reaction|excerpts?|'
    r'soundtrack|episodes?|part \d+|reel \d+)\b')
_EXTRA = re.compile(
    r'\b(?:full (?:movie|film)|hd|dvd|blu ?ray|480p|720p|1080p|restored|remastered|colou?rized|'
    r'public domain|silent|classic|movie|film|english|subtitles|subtitled|feature|ipod|widescreen|'
    r'video|quality|upgrade|versions?)\b')
_YEAR = re.compile(r'(?<!\d)(18[89]\d|19\d\d|20\d\d)(?!\d)')


def _tmdb(path):
    path = path.lstrip('/')
    join = '&' if '?' in path else '?'
    url = 'https://api.themoviedb.org/3/%s%sapi_key=%s&language=en-US' % (
        path, join, tmdb_utils._tmdb_api_key())
    data = client.request(url, timeout=_TIMEOUT, output='json')
    return data if isinstance(data, dict) else {}


def _get(path):
    data = client.request(SITE + path, headers={
        'User-Agent': client.UserAgent, 'Accept': 'application/json',
    }, timeout=_TIMEOUT, output='json')
    return data if isinstance(data, dict) else {}


def _values(value):
    return [str(item) for item in (value if isinstance(value, list) else [value]) if item]


def _words(value):
    text = unicodedata.normalize('NFKD', str(value or '')).casefold().replace('&', ' and ')
    text = ''.join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"['’‘]", '', text)
    return ' '.join(re.sub(r'[\W_]+', ' ', text).split())


def _title_matches(item_title, titles, year):
    words = _words(item_title)
    if words in titles:
        return True
    if _EXCLUDED.search(words):
        return False
    patterns = [r'(?<!\w)%s(?!\w)' % re.escape(title) for title in titles]
    if not any(re.search(pattern, words) for pattern in patterns):
        return False
    for pattern in patterns:
        words = re.sub(pattern, ' ', words)
    words = re.sub(r'(?<!\d)%d(?!\d)' % year, ' ', words)
    return not _EXTRA.sub(' ', words).strip()


def _year_matches(item, titles, year):
    title = _words(item.get('title'))
    for name in titles:
        title = re.sub(r'(?<!\w)%s(?!\w)' % re.escape(name), ' ', title)
    stated = [int(value) for value in _YEAR.findall(title)]
    if stated:
        return any(abs(value - year) <= 1 for value in stated)
    for field in ('year', 'date'):
        stated = [int(match.group(1)) for match in map(_YEAR.match, _values(item.get(field))) if match]
        if stated:
            return any(abs(value - year) <= 1 for value in stated)
    return False


def _rights(item, year, directors):
    if year < time.gmtime().tm_year - 95:
        return 'public domain by age'
    collections = {value.casefold() for value in _values(item.get('collection'))}
    if 'prelinger' in collections:
        return 'public domain collection'
    licence = next((match.group(1).casefold() for match in map(_LICENCE.match, _values(item.get('licenseurl')))
                    if match), '')
    if not licence:
        return ''
    if year < 1989:
        if collections & _COLLECTIONS and 'feature_films_unsorted' not in collections:
            return 'licence and film collection'
        return ''
    creators = {_words(value) for value in _values(item.get('creator'))}
    names = {_words(value) for value in directors} - {''}
    if licence.startswith('licenses/') and 'publicdomain' not in licence and creators & names:
        return 'licensed by director'
    return ''


def _seconds(value):
    try:
        total = 0.0
        for part in str(value).split(':'):
            total = total * 60 + float(part)
        return total
    except ValueError:
        return 0.0


def _number(value):
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def _limits(runtime):
    return (runtime * .7, runtime * 1.4) if runtime > 0 else (_FULL_LENGTH, float('inf'))


def _files(details, runtime):
    low, high = _limits(runtime)
    rows = []
    for row in details.get('files') or []:
        if not isinstance(row, dict) or str(row.get('private')).casefold() == 'true':
            continue
        name = row.get('name')
        if (isinstance(name, str) and name.casefold().endswith('.mp4')
                and not _EXCLUDED.search(_words(name.rsplit('.', 1)[0]))
                and low <= _seconds(row.get('length')) <= high):
            rows.append(row)
    rows.sort(key=lambda row: (_number(row.get('height')), _number(row.get('size'))), reverse=True)
    best = {}
    for row in rows:
        best.setdefault(_number(row.get('height')), row)
    return list(best.values())[:2]


def _search(titles):
    clauses = ' OR '.join('title:("%s")' % title for title in titles)
    query = [('q', '(%s) AND mediatype:(movies)' % clauses), ('rows', 100), ('page', 1),
             ('output', 'json'), ('sort[]', 'downloads desc')]
    query += [('fl[]', field) for field in
              ('identifier', 'title', 'year', 'date', 'licenseurl', 'collection', 'creator')]
    response = _get('/advancedsearch.php?' + urlencode(query)).get('response')
    rows = response.get('docs') if isinstance(response, dict) else None
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


class source:
    def __init__(self):
        self.results = []
        self.domains = ['archive.org']
        self.base_link = SITE
        self.probe_link = (
            SITE + '/advancedsearch.php?q=title%3A%28%22Night+of+the+Living+Dead%22%29'
            '+AND+mediatype%3Amovies&fl%5B%5D=identifier&rows=1&output=json')
        self.headers = {
            'User-Agent': client.UserAgent,
            'Accept': 'application/json',
        }
        self.probe_headers = dict(self.headers)


    def movie(self, imdb, tmdb, title, localtitle, aliases, year):
        if not str(tmdb or '').isdigit() and not (title and year):
            return
        return urlencode({
            'tmdb': tmdb or '', 'title': title or '', 'localtitle': localtitle or '',
            'year': year or '',
        })


    def sources(self, url, hostDict):
        try:
            if not url:
                return self.results
            data = parse_qs(url)
            data = dict([(i, data[i][0]) if data[i] else (i, '') for i in data])
            tmdb = str(data.get('tmdb') or '')
            film = _tmdb('movie/%s?append_to_response=credits' % tmdb) if tmdb.isdigit() else {}
            year = _number(film.get('release_date', '')[:4] or data.get('year'))
            runtime = _number(film.get('runtime')) * 60
            directors = [row.get('name') for row in ((film.get('credits') or {}).get('crew') or [])
                         if isinstance(row, dict) and row.get('job') == 'Director']
            titles = tuple(dict.fromkeys(filter(None, (
                _words(film.get('title') or data.get('title')),
                _words(film.get('original_title') or data.get('localtitle')),
            ))))
            if not titles or not year:
                return self.results
            checked = 0
            added = 0
            for item in _search(titles):
                if checked >= _ITEM_LIMIT or added >= _CAP:
                    break
                identifier = item.get('identifier')
                if (not isinstance(identifier, str) or not re.fullmatch(r'[A-Za-z0-9._-]+', identifier)
                        or identifier in ('.', '..') or not _title_matches(item.get('title'), titles, year)
                        or not _year_matches(item, titles, year)):
                    continue
                if not _rights(item, year, directors):
                    continue
                checked += 1
                details = _get('/metadata/' + identifier)
                metadata = details.get('metadata')
                if (details.get('is_dark') or not isinstance(metadata, dict)
                        or metadata.get('access-restricted-item')):
                    continue
                for row in _files(details, runtime):
                    if added >= _CAP:
                        break
                    name, height = row['name'], _number(row.get('height'))
                    play = '%s/download/%s/%s' % (SITE, identifier, quote(name))
                    quality = source_utils.advertised_quality('%sp' % height if height else '', name)
                    info = 'Internet Archive %s' % (item.get('title') or name)
                    item_row = scrape_sources.make_direct_item(
                        hostDict, play, host='Direct', info=info, prep=True, quality=quality or None)
                    if not item_row.get('url'):
                        continue
                    item_row['source'] = 'Internet Archive'
                    if scrape_sources.check_host_limit(item_row['source'], self.results):
                        continue
                    self.results.append(item_row)
                    added += 1
            return self.results
        except Exception:
            return self.results


    def resolve(self, url):
        return url
