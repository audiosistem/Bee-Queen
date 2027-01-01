# -*- coding: utf-8 -*-

import re
from six.moves.urllib_parse import parse_qs, quote, urlencode, urlparse

from resources.lib.modules import anime_map
from resources.lib.modules import client
from resources.lib.modules import scrape_sources
from resources.lib.modules import source_utils


BASE = 'https://acu.acuanime.workers.dev/c/dub=1'
_HOSTS = ('acu.acuanime.workers.dev', 'acuanime.pages.dev')
_TIMEOUT = '12'
_TRACK = re.compile(r'\b(H-SUB|S-SUB|DUB|SUB)\s*$', re.I)
_ENGLISH = re.compile(r'(?:en|eng)(?:[-_][a-z0-9]{1,8})*', re.I)


def _http(url):
    if not isinstance(url, str) or not url.startswith('https://'):
        return False
    try:
        parts = urlparse(url)
    except Exception:
        return False
    return bool(parts.hostname)


def _imdb(imdb):
    ident = str(imdb or '').strip()
    if ident and not ident.startswith('tt'):
        ident = 'tt' + re.sub(r'[^0-9]', '', ident)
    return ident if re.fullmatch(r'tt\d+', ident or '') else ''


def _caption(url):
    if not _http(url):
        return False
    host = (urlparse(url).hostname or '').lower()
    return host in _HOSTS


def _english_captions(row):
    found = []
    for track in row.get('subtitles') or []:
        if not isinstance(track, dict):
            continue
        language = track.get('lang') or track.get('language') or ''
        if not isinstance(language, str) or not _ENGLISH.fullmatch(language.strip()):
            continue
        target = track.get('url')
        if _caption(target) and target not in found:
            found.append(target)
    return found


class source:
    def __init__(self):
        self.results = []
        self.genre_filter = ['animation']
        self.domains = list(_HOSTS)
        self.base_link = BASE
        self.probe_link = BASE + '/stream/series/tt2560140:1:1.json'
        self.headers = {
            'User-Agent': client.UserAgent,
            'Accept': 'application/json',
        }
        self.probe_headers = dict(self.headers)


    def movie(self, imdb, tmdb, title, localtitle, aliases, year):
        if not str(tmdb or '').isdigit() or str(tmdb) in ('0', 'None'):
            if not _imdb(imdb):
                return
        packed = aliases if isinstance(aliases, str) else repr(aliases or [])
        return urlencode({
            'imdb': imdb or '', 'tmdb': tmdb or '', 'title': title or '',
            'localtitle': localtitle or '', 'aliases': packed, 'year': year or '',
            'media': 'movie',
        })


    def tvshow(self, imdb, tmdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year):
        if not str(tmdb or '').isdigit() or str(tmdb) in ('0', 'None'):
            if not _imdb(imdb):
                return
        packed = aliases if isinstance(aliases, str) else repr(aliases or [])
        return urlencode({
            'imdb': imdb or '', 'tmdb': tmdb or '', 'title': tvshowtitle or '',
            'localtitle': localtvshowtitle or '', 'aliases': packed, 'year': year or '',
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
            tracks = {}
            imdb = _imdb(data.get('imdb'))
            tmdb = str(data.get('tmdb') or '')
            if data.get('media') == 'movie':
                if imdb:
                    self._collect(tracks, 'movie', imdb)
                if ('sub' not in tracks or 'dub' not in tracks) and tmdb.isdigit() and tmdb not in ('0', 'None'):
                    info = {
                        'title': data.get('title') or '',
                        'original_title': data.get('localtitle') or '',
                        'year': data.get('year') or '',
                    }
                    kitsu_id = anime_map.movie_kitsu_id(tmdb, info)
                    if kitsu_id:
                        self._collect(tracks, 'anime', 'kitsu:%s:1' % kitsu_id)
            else:
                season, episode = data.get('season'), data.get('episode')
                if not str(season).isdigit() or not str(episode).isdigit():
                    return self.results
                if int(season) < 0 or int(episode) < 1:
                    return self.results
                if imdb:
                    self._collect(tracks, 'series', '%s:%s:%s' % (imdb, season, episode))
                if 'sub' not in tracks or 'dub' not in tracks:
                    if tmdb.isdigit() and tmdb not in ('0', 'None'):
                        match = anime_map.episode_match(tmdb, season, episode)
                        media_id = 'kitsu:%s:%s' % (match[3], match[1]) if match and match[3] else ''
                        if not media_id:
                            fallback = anime_map.kitsu_episode(tmdb, season, episode)
                            media_id = fallback[0] if fallback else ''
                        if media_id:
                            self._collect(tracks, 'anime', media_id)
            labels = {'sub': 'AcuAnime Subbed', 'dub': 'AcuAnime Dubbed', 'original': 'AcuAnime Original'}
            for language in ('sub', 'dub', 'original'):
                row = tracks.get(language)
                if not row:
                    continue
                if language == 'original' and tracks.get('sub'):
                    continue
                play = row['url']
                extra = row.get('headers') or {}
                if extra:
                    play = play + source_utils.append_headers(extra)
                item = scrape_sources.make_direct_item(
                    hostDict, play, host='Direct', info=labels[language],
                    prep=True, quality=row.get('quality') or '1080p')
                if not item.get('url'):
                    continue
                item['source'] = 'AcuAnime'
                if scrape_sources.check_host_limit(item['source'], self.results):
                    continue
                self.results.append(item)
            return self.results
        except Exception:
            return self.results


    def _collect(self, tracks, kind, media_id):
        link = '%s/stream/%s/%s.json' % (BASE, kind, quote(media_id, safe=':'))
        payload = client.request(link, headers=self.headers, timeout=_TIMEOUT, output='json')
        rows = payload.get('streams') if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            return
        for row in rows:
            if not isinstance(row, dict) or row.get('infoHash') or row.get('externalUrl') or row.get('drm'):
                continue
            play = row.get('url')
            if not _http(play):
                continue
            host = (urlparse(play).hostname or '').lower()
            if host not in _HOSTS:
                continue
            audio = _TRACK.search(str(row.get('name') or ''))
            if not audio:
                continue
            mode = audio.group(1).casefold()
            language = 'dub' if mode == 'dub' else 'sub'
            if language == 'sub' and mode != 'h-sub' and not _english_captions(row):
                language = 'original'
            if language in tracks:
                continue
            text = ' '.join(str(part) for part in (row.get('name'), row.get('title')) if part)
            tracks[language] = {
                'url': play,
                'quality': source_utils.advertised_quality(text) or '1080p',
                'headers': {},
            }


    def resolve(self, url):
        return url
