# -*- coding: utf-8 -*-

import base64
import re
import unicodedata
from datetime import date, timedelta
from six.moves.urllib_parse import parse_qs, urlencode, urljoin, urlparse

from resources.lib.modules import anime_map
from resources.lib.modules import client
from resources.lib.modules import scrape_sources
from resources.lib.modules import tmdb_utils

try:
    from html import unescape as html_unescape
except ImportError:
    from six.moves.html_parser import HTMLParser
    html_unescape = HTMLParser().unescape


SITE = 'https://anihq.cc'
_WATCH = SITE + '/watch/'
_TIMEOUT = '8'
_DL_ITEM = re.compile(
    r'<a\b([^>]*\bdownload-section-item-link\b[^>]*)>(.*?)</a>', re.I | re.S)
_HREF = re.compile(r'''href=["']([^"']+)["']''', re.I)
_LABEL = re.compile(r'(?:Download-\d+|Pixeldrain)\s*\((Sub|Dub)\)', re.I)
_PIXEL = re.compile(r'https://pixeldrain\.com/u/([A-Za-z0-9]{8})/?', re.I)
_HEADING = re.compile(r'<h1\b[^>]*>(.*?)</h1>', re.I | re.S)
_EMBED = re.compile(r'''data-embed-id=["']([^"']+)["']''', re.I)
_VOE_HOSTS = ('voe.sx', 'voe-unblock.com', 'voe-unblock.net', 'voeunblock.com')
# TMDB season/episode, first air date, optional hiatus, AniHQ installment slug.
_SPLIT_SEASONS = {
    ('209867', 1): ((29, 38, '2026-01-16', (34, 1), 'sousou-no-frieren-2nd-season'),),
    ('94664', 1): ((12, 23, '2021-10-04', None, 'mushoku-tensei-isekai-ittara-honki-dasu-part-2'),),
    ('94664', 2): (
        (1, 12, '2023-07-10', None, 'mushoku-tensei-ii-isekai-ittara-honki-dasu'),
        (13, 24, '2024-04-08', (19, 1), 'mushoku-tensei-ii-isekai-ittara-honki-dasu-part-2'),
    ),
    ('65942', 1): (
        (26, 38, '2020-07-08', None, 'rezero-kara-hajimeru-isekai-seikatsu-2nd-season'),
        (39, 50, '2021-01-06', None, 'rezero-kara-hajimeru-isekai-seikatsu-2nd-season-part-2'),
        (51, 66, '2024-10-02', (59, 10), 'rezero-kara-hajimeru-isekai-seikatsu-3rd-season'),
        (67, 85, '2026-04-08', (78, 7), 'rezero-kara-hajimeru-isekai-seikatsu-4th-season'),
    ),
    ('82684', 2): ((13, 24, '2021-07-06', None, 'tensei-shitara-slime-datta-ken-2nd-season-part-2'),),
    ('102088', 1): ((14, 26, '2022-01-09', None, 'genjitsu-shugi-yuusha-no-oukoku-saikenki-part-2'),),
}


def _slug(title):
    text = unicodedata.normalize('NFKD', title or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', text).strip('-')


def _plain(html):
    text = re.sub(r'<[^>]+>', ' ', html or '')
    return ' '.join(html_unescape(text).split())


def _tmdb(path):
    url = 'https://api.themoviedb.org/3/%s?api_key=%s&language=en-US' % (
        path.lstrip('/'), tmdb_utils._tmdb_api_key())
    data = client.request(url, timeout=_TIMEOUT, output='json')
    return data if isinstance(data, dict) else {}


def _episode_pages(tmdb, titles, season, episode, info):
    if str(tmdb) == '37854' and int(season) > 0:
        page = 'one-piece-episode-%s' % episode
        yield page, {page}
        return
    if str(tmdb) == '46298' and int(season) == 1:
        page = 'hunterxhunter-2011-episode-%s' % episode
        yield page, {page, 'hunterhunter-2011-episode-%s' % episode, 'hunter-x-hunter-2011-episode-%s' % episode}
    for first, last, premiere, hiatus, slug in _SPLIT_SEASONS.get((str(tmdb), int(season)), ()):
        if first <= int(episode) <= last:
            offset = int(episode) - first
            weeks = offset
            if hiatus and int(episode) >= hiatus[0]:
                weeks += hiatus[1]
            expected = date.fromisoformat(premiere) + timedelta(weeks=weeks)
            meta = _tmdb('tv/%s/season/%s/episode/%s' % (tmdb, season, episode))
            if meta.get('episode_number') == int(episode) and meta.get('air_date') == expected.isoformat():
                page = '%s-episode-%s' % (slug, offset + 1)
                heading = page.replace('rezero-', 're-zero-', 1) if str(tmdb) == '65942' else page
                yield page, {page, heading}
            return
    suffix = 'th' if 11 <= int(season) % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(int(season) % 10, 'th')
    seen = set()
    for name in anime_map.installment_titles(tmdb, season, titles, info):
        title = _slug(name)
        if title and title not in seen:
            seen.add(title)
            page = '%s-episode-%s' % (title, episode)
            yield page, {page}
    for name in titles:
        title = _slug(name)
        if not title or title in seen:
            continue
        seen.add(title)
        season_slugs = ['%s-%s%s-season' % (title, season, suffix), '%s-season-%s' % (title, season)]
        if int(season) == 1:
            season_slugs.insert(0, title)
        valid = {'%s-episode-%s' % (slug, episode) for slug in season_slugs}
        for slug in season_slugs:
            yield '%s-episode-%s' % (slug, episode), valid
    meta = _tmdb('tv/%s/season/%s/episode/%s' % (tmdb, season, episode))
    match = anime_map.episode_match(tmdb, season, episode, meta, info, titles)
    if match:
        number, names = str(match[1]), match[2]
    else:
        fallback = anime_map.kitsu_episode(tmdb, season, episode, info, titles)
        if not fallback:
            return
        identity, names = fallback
        number = identity.rsplit(':', 1)[1]
    series = {_slug(title) for title in titles}
    tried = set()
    for name in names:
        slugs = dict.fromkeys(_slug(alias) for alias in anime_map.installment_route_titles((name,)))
        pages = {title: '%s-episode-%s' % (title, number) for title in slugs if title and title not in series}
        headings = set(pages.values())
        for title, page in pages.items():
            if page not in tried and not (title in seen and number == str(episode)):
                tried.add(page)
                yield page, headings


def _movie_pages(tmdb, title, localtitle, aliases, year):
    info = _tmdb('movie/%s' % tmdb)
    titles = anime_map.movie_search_titles(tmdb, info, title, localtitle, aliases)
    mapped, _anilist = anime_map.movie_titles({
        'title': info.get('title') or title,
        'original_title': info.get('original_title') or localtitle,
        'originaltitle': info.get('original_title') or localtitle,
        'year': (info.get('release_date') or '')[:4] or year,
        'release_date': info.get('release_date') or '',
    })
    names = tuple(dict.fromkeys((*mapped, *titles)))
    film_year = str((info.get('release_date') or year or ''))[:4]
    seen = set()
    headers = {'User-Agent': client.UserAgent, 'Referer': SITE + '/'}
    for name in names:
        slug = _slug(name)
        if not slug or slug in seen:
            continue
        seen.add(slug)
        show = SITE + '/anime-show/' + slug + '/'
        opened = client.request(show, headers=headers, timeout=_TIMEOUT, output='extended')
        if not opened:
            continue
        html, _hdrs, _resp, _cookie, final = opened
        if (urlparse(final or '').path or '').rstrip('/') != urlparse(show).path.rstrip('/'):
            continue
        if film_year and film_year not in (html or ''):
            continue
        if not re.search(r'>\s*Movie\s*<', html or '', re.I):
            continue
        watch = []
        for href in re.findall(r'https://anihq\.cc/watch/([a-z0-9-]+)/', html or '', re.I):
            if href not in watch:
                watch.append(href)
        if len(watch) == 1:
            page = watch[0]
        else:
            first = [href for href in watch if href.endswith('-episode-1')]
            if len(first) != 1:
                continue
            page = first[0]
        valid = {page, slug, *(_slug(alias) for alias in names),
                 *('%s-episode-1' % _slug(alias) for alias in names if _slug(alias))}
        yield page, valid


def _files(html):
    found = []
    for attrs, inner in _DL_ITEM.findall(html or ''):
        label = _LABEL.search(_plain(inner))
        href = _HREF.search(attrs)
        if not label or not href:
            continue
        found.append((label.group(1).lower(), html_unescape(href.group(1)).strip()))
    return found


def _embeds(html):
    found = []
    for raw in _EMBED.findall(html or ''):
        try:
            label, url = (base64.b64decode(part).decode('utf-8') for part in raw.split(':', 1))
        except Exception:
            continue
        match = re.fullmatch(r'Stream-\d+(sub|dub)', label)
        if not match or not url.startswith('https://'):
            continue
        host = (urlparse(url).hostname or '').lower()
        if host.startswith('www.'):
            host = host[4:]
        if host in _VOE_HOSTS or host.endswith('.voe.sx'):
            found.append((match.group(1), url))
    return found


def _pixel_id(href):
    match = _PIXEL.search(href or '')
    if match:
        return match.group(1)
    link = href if href.startswith('http') else urljoin(SITE + '/', href)
    host = (urlparse(link).hostname or '').lower()
    if host not in ('anihq.cc', 'www.anihq.cc'):
        return ''
    go = link if 'go=1' in link else (link + ('&' if '?' in link else '?') + 'go=1')
    landed = client.request(go, headers={'User-Agent': client.UserAgent, 'Referer': SITE + '/'},
                            timeout=_TIMEOUT, output='geturl') or ''
    match = _PIXEL.search(landed)
    return match.group(1) if match else ''


class source:
    def __init__(self):
        self.results = []
        self.genre_filter = ['animation']
        self.domains = ['anihq.cc']
        self.base_link = SITE
        self.probe_link = _WATCH + 'sousou-no-frieren-episode-1/'
        self.headers = {
            'User-Agent': client.UserAgent,
            'Referer': SITE + '/',
        }
        self.probe_headers = dict(self.headers)


    def movie(self, imdb, tmdb, title, localtitle, aliases, year):
        if not str(tmdb or '').isdigit() or str(tmdb) in ('0', 'None'):
            return
        packed = aliases if isinstance(aliases, str) else repr(aliases or [])
        return urlencode({
            'tmdb': tmdb, 'imdb': imdb or '', 'title': title or '', 'localtitle': localtitle or '',
            'aliases': packed, 'year': year or '', 'media': 'movie',
        })


    def tvshow(self, imdb, tmdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year):
        if not str(tmdb or '').isdigit() or str(tmdb) in ('0', 'None'):
            return
        packed = aliases if isinstance(aliases, str) else repr(aliases or [])
        return urlencode({
            'tmdb': tmdb, 'title': tvshowtitle or '', 'localtitle': localtvshowtitle or '',
            'aliases': packed, 'year': year or '',
        })


    def episode(self, url, imdb, tmdb, tvdb, title, premiered, season, episode):
        if not url:
            return
        data = parse_qs(url)
        data = dict([(i, data[i][0]) if data[i] else (i, '') for i in data])
        data['season'], data['episode'] = season, episode
        return urlencode(data)


    def sources(self, url, hostDict):
        try:
            if not url:
                return self.results
            data = parse_qs(url)
            data = dict([(i, data[i][0]) if data[i] else (i, '') for i in data])
            tmdb = str(data.get('tmdb') or '')
            if not tmdb.isdigit():
                return self.results
            try:
                aliases = eval(data.get('aliases') or '[]')
            except Exception:
                aliases = []
            labels = {'sub': 'AniHQ Subbed', 'dub': 'AniHQ Dubbed'}
            if data.get('media') == 'movie':
                pages = _movie_pages(tmdb, data.get('title'), data.get('localtitle'), aliases, data.get('year'))
            else:
                season, episode = data.get('season'), data.get('episode')
                if not str(season).isdigit() or not str(episode).isdigit():
                    return self.results
                if int(season) < 0 or int(episode) < 1:
                    return self.results
                info = _tmdb('tv/%s' % tmdb)
                titles = anime_map.series_titles(tmdb, info, data.get('title'), data.get('localtitle'), aliases)
                pages = _episode_pages(tmdb, titles, season, episode, info)
            for slug, valid in pages:
                if self._collect_page(hostDict, slug, valid, labels):
                    return self.results
            return self.results
        except Exception:
            return self.results


    def _collect_page(self, hostDict, slug, valid, labels):
        page = _WATCH + slug + '/'
        opened = client.request(page, headers=self.headers, timeout=_TIMEOUT, output='extended')
        if not opened:
            return False
        html, _hdrs, _resp, _cookie, final = opened
        if (urlparse(final or '').path or '').rstrip('/') != urlparse(page).path.rstrip('/'):
            return False
        found = _HEADING.search(html or '')
        heading = _slug(_plain(found.group(1) if found else ''))
        if heading not in valid:
            return False
        seen = set()
        for language, href in _files(html):
            file_id = _pixel_id(href)
            if not file_id or (language, file_id) in seen:
                continue
            seen.add((language, file_id))
            play = 'https://pixeldrain.com/api/file/' + file_id
            item = scrape_sources.make_direct_item(
                hostDict, play, host='Direct', info=labels.get(language, 'AniHQ'),
                quality='1080p')
            if not item.get('url'):
                continue
            item['source'] = 'AniHQ'
            if scrape_sources.check_host_limit(item['source'], self.results):
                continue
            self.results.append(item)
        for language, embed in _embeds(html):
            if (language, embed) in seen:
                continue
            seen.add((language, embed))
            item = scrape_sources.make_item(
                hostDict, embed, info=labels.get(language, 'AniHQ'), quality='1080p')
            if not item.get('url'):
                continue
            item['source'] = 'AniHQ'
            if scrape_sources.check_host_limit(item['source'], self.results):
                continue
            self.results.append(item)
        return bool(self.results)


    def resolve(self, url):
        return url
