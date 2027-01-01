# -*- coding: utf-8 -*-

import json
import re
import unicodedata
from datetime import date
from six.moves.urllib_parse import urlencode

from resources.lib.modules import client
from resources.lib.modules import tmdb_utils


_TIMEOUT = '8'
_ANILIST = 'https://graphql.anilist.co'
_ANIZIP = 'https://api.ani.zip/mappings?'
_KITSU = 'https://kitsu.io/api/edge'
_FORMATS = ('TV', 'TV_SHORT', 'ONA', 'OVA', 'SPECIAL', 'TV_SPECIAL')
_KITSU_TYPES = ('TV', 'ONA', 'OVA', 'SPECIAL')
_FIELDS = 'id format title { romaji english native } synonyms'
_RELATIONS = 'relations { edges { relationType node { %s } } }' % _FIELDS
_QUERY = 'query($id:Int!) { Media(id:$id,type:ANIME) { %s %s } }' % (_FIELDS, _RELATIONS)
_SEARCH = 'query($title:String!) { Page(perPage:6) { media(type:ANIME,search:$title) { %s %s } } }' % (
    _FIELDS, _RELATIONS)
_ROMAJI = re.compile(r'r[oō]maji|romani[sz]|pinyin|transliterat', re.I)


def catalog_title(value):
    return re.sub(r'[\W_]+', '-', unicodedata.normalize('NFKC', value or '').casefold()).strip('-')


def catalog_alias_key(value):
    title = catalog_title(value)
    decomposed = unicodedata.normalize('NFKD', title)
    romanized = ''.join(char for char in decomposed if not unicodedata.combining(char))
    return romanized.replace('-', '') if romanized.isascii() else title


def episode_title(value):
    title = catalog_title(value or '')
    return '' if re.fullmatch(r'(episode|chapter|part)-\d+', title) else title


def ordinal(number):
    suffix = 'th' if 11 <= int(number) % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(int(number) % 10, 'th')
    return '%s%s' % (number, suffix)


def installment_route_titles(titles):
    for title in titles:
        yield title
        yield re.sub(r'\bCour\s+(\d+)\b', r'Part \1', title, flags=re.I)
        yield re.sub(r'\bPart\s+(\d+)\b', r'Cour \1', title, flags=re.I)
        yield re.sub(r'\b(\d+)(?:st|nd|rd|th)\s+Season\b', r'Season \1', title, flags=re.I)
        yield re.sub(r'\bSeason\s+(\d+)\b', lambda match: '%s Season' % ordinal(int(match.group(1))), title, flags=re.I)


def _tmdb(path):
    url = 'https://api.themoviedb.org/3/%s?api_key=%s&language=en-US' % (
        path.lstrip('/'), tmdb_utils._tmdb_api_key())
    data = client.request(url, timeout=_TIMEOUT, output='json')
    return data if isinstance(data, dict) else {}


def _json(url, payload=None, accept='application/json'):
    headers = {'Accept': accept, 'User-Agent': client.UserAgent}
    post = None
    if payload is not None:
        headers['Content-Type'] = 'application/json'
        post = json.dumps(payload)
    data = client.request(url, post=post, headers=headers, timeout=_TIMEOUT, output='json')
    return data if isinstance(data, dict) else {}


def _positive(value):
    return int(value) if str(value).isascii() and str(value).isdigit() and int(value) > 0 else 0


def _date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _alias_rows(path):
    extra = _tmdb(path)
    rows = [row for row in (extra.get('results') or extra.get('titles') or [])
            if isinstance(row, dict) and row.get('title')]
    rows.sort(key=lambda row: not bool(_ROMAJI.search(str(row.get('type') or ''))))
    return rows


def series_titles(tmdb, info, title='', localtitle='', aliases=None):
    seen = []
    for name in (title, localtitle, info.get('name'), info.get('original_name')):
        if name and name not in seen:
            seen.append(name)
    for row in _alias_rows('tv/%s/alternative_titles' % tmdb):
        name = row.get('title')
        if name and name not in seen:
            seen.append(name)
    if isinstance(aliases, list):
        for row in aliases:
            name = row.get('title') if isinstance(row, dict) else row
            if name and name not in seen:
                seen.append(name)
    return seen


def movie_search_titles(tmdb, info, title='', localtitle='', aliases=None):
    seen = []
    for name in (title, localtitle, info.get('title'), info.get('original_title')):
        if name and name not in seen:
            seen.append(name)
    if tmdb:
        for row in _alias_rows('movie/%s/alternative_titles' % tmdb):
            name = row.get('title')
            if name and name not in seen:
                seen.append(name)
    if isinstance(aliases, list):
        for row in aliases:
            name = row.get('title') if isinstance(row, dict) else row
            if name and name not in seen:
                seen.append(name)
    return seen


def installment_titles(tmdb, season, titles, info=None):
    if int(season) <= 1:
        return ()
    info = info if isinstance(info, dict) else _tmdb('tv/%s' % tmdb)
    entry = next((row for row in info.get('seasons') or [] if row.get('season_number') == int(season)), {})
    subtitle = (entry.get('name') or '').strip()
    if not subtitle or re.fullmatch(r'season\s+\d+', subtitle, re.I):
        return ()
    if any(catalog_title(subtitle) == catalog_title(title) for title in titles):
        return ()
    aliases = []
    for title in titles:
        prefix = title.casefold()
        name = subtitle.casefold()
        if name.startswith((prefix + ' ', prefix + ':', prefix + '-')):
            aliases.append(subtitle)
        else:
            aliases.append('%s %s' % (title, subtitle))
            if len(subtitle.split()) == 1:
                aliases.append('%s %s' % (subtitle, title))
    return tuple(dict.fromkeys(aliases))


def _aliases(media):
    return (*(media.get('title') or {}).values(), *(media.get('synonyms') or ()))


def _anizip(key, value):
    return _json(_ANIZIP + urlencode({key: value}))


def _media(identifier):
    data = _json(_ANILIST, {'query': _QUERY, 'variables': {'id': identifier}})
    return (data.get('data') or {}).get('Media') or {}


def _title_media(tmdb, info, season, titles):
    known = {catalog_alias_key(title) for title in titles}
    named = installment_titles(tmdb, season, titles, info)
    names = {catalog_title(title) for title in named}
    for title in dict.fromkeys((*named, *titles)):
        try:
            result = _json(_ANILIST, {'query': _SEARCH, 'variables': {'title': title}})
        except Exception:
            continue
        rows = ((result.get('data') or {}).get('Page') or {}).get('media') or ()
        matches = []
        for row in rows:
            if not isinstance(row, dict) or row.get('format') not in _FORMATS:
                continue
            aliases = {alias for alias in _aliases(row) if isinstance(alias, str) and alias.strip()}
            if ({catalog_alias_key(alias) for alias in aliases} & known or
                    any(alias == name or alias.startswith(name + '-')
                        for alias in map(catalog_title, aliases) for name in names)):
                matches.append(row)
        if matches:
            yield matches


def _coordinates(row):
    season = 0 if str(row.get('seasonNumber')) == '0' else _positive(row.get('seasonNumber')) or -1
    return season, _positive(row.get('episodeNumber'))


def _match(mapping, media, tmdb, season, episode, day, title, related=False):
    ids = mapping.get('mappings') or {}
    linked = ids.get('themoviedb_id')
    if ((linked and str(linked) != str(tmdb)) or (not linked and not related)
            or str(ids.get('type') or '').upper() not in _FORMATS):
        return []
    names = tuple(dict.fromkeys(name for name in (
        *_aliases(media),
        *(mapping.get('titles') or {}).values()) if isinstance(name, str) and name.strip()))
    matches = []
    season, episode = int(season), int(episode)
    for key, row in (mapping.get('episodes') or {}).items():
        number = _positive(key)
        if not number or not isinstance(row, dict):
            continue
        coordinates = _coordinates(row)
        same_coordinates = coordinates == (season, episode)
        if day is None:
            identifier = _positive(ids.get('anilist_id'))
            if linked and same_coordinates and identifier:
                matches.append(((0, False, False), (identifier, number, names, _positive(ids.get('kitsu_id')))))
            continue
        aired = _date(row.get('airDate') or row.get('airdate'))
        if not aired:
            continue
        delta = abs((aired - day).days)
        matching_title = bool(title and any(isinstance(value, str) and episode_title(value) == title
                                          for value in (row.get('title') or {}).values()))
        same_first_installment = (linked and not related and season == 1
                                  and delta == 0 and coordinates in ((-1, 0), (0, 0)) and number == episode)
        if delta > 1 or not (matching_title or same_coordinates or same_first_installment):
            continue
        if not linked and (delta or not matching_title):
            continue
        kitsu = _positive(ids.get('kitsu_id'))
        matches.append(((delta, not matching_title, not same_coordinates),
                        (_positive(ids.get('anilist_id')), number, names, kitsu)))
    return matches


def _related_matches(pending, visited, tmdb, season, episode, day, title):
    matches = []
    while pending and len(visited) < 8 and (day is None or not matches):
        current = pending.pop(0)
        for edge in (current.get('relations') or {}).get('edges') or ():
            node = edge.get('node') or {}
            related = _positive(node.get('id'))
            if (not related or related in visited or len(visited) >= 8
                    or edge.get('relationType') not in ('SEQUEL', 'PREQUEL')
                    or node.get('format') not in _FORMATS):
                continue
            visited.add(related)
            try:
                mapping = _anizip('anilist_id', related)
                matches.extend(_match(mapping, node, tmdb, season, episode, day, title, related=True))
                if (day is None or not matches) and str((mapping.get('mappings') or {}).get('themoviedb_id')) == str(tmdb):
                    pending.append(_media(related))
            except Exception:
                continue
    return matches


def _unlinked_first_episode(mapping, media, season, episode, day, premiere, aliases):
    ids = mapping.get('mappings') or {}
    if int(season) != 1 or ids.get('themoviedb_id') or str(ids.get('type') or '').upper() not in ('TV', 'ONA'):
        return None
    names = tuple(dict.fromkeys(name for name in (
        *_aliases(media), *(mapping.get('titles') or {}).values())
        if isinstance(name, str) and name.strip()))
    if len({catalog_alias_key(name) for name in names} & aliases) < 2:
        return None
    episodes = mapping.get('episodes') or {}
    first = episodes.get('1') or {}
    row = episodes.get(str(episode)) or {}
    try:
        first_day = date.fromisoformat(first.get('airDate') or first.get('airdate'))
        row_day = date.fromisoformat(row.get('airDate') or row.get('airdate'))
        premiere_day = date.fromisoformat(premiere)
    except (TypeError, ValueError):
        return None
    coordinates = _coordinates(row)
    if (abs((first_day - premiere_day).days) > 1 or abs((row_day - day).days) > 1
            or coordinates not in ((-1, 0), (0, 0), (1, int(episode)))):
        return None
    identifier = _positive(ids.get('anilist_id'))
    if identifier and identifier == _positive(media.get('id')):
        return identifier, int(episode), names, _positive(ids.get('kitsu_id'))
    return None


def episode_match(tmdb, season, episode, meta=None, info=None, titles=None):
    """Return AniList ID, installment episode, aliases and Kitsu ID when unique."""
    info = info if isinstance(info, dict) else _tmdb('tv/%s' % tmdb)
    meta = meta if isinstance(meta, dict) else _tmdb('tv/%s/season/%s/episode/%s' % (tmdb, season, episode))
    day = _date(meta.get('air_date'))
    title = episode_title(meta.get('name'))
    titles = titles if titles is not None else series_titles(tmdb, info)
    alias_keys = {catalog_alias_key(name) for name in titles}
    matches, pending, visited, searched, unlinked = [], [], set(), set(), set()
    for candidates in _title_media(tmdb, info, season, titles):
        for media in candidates:
            identifier = _positive(media.get('id'))
            if not identifier or identifier in searched:
                continue
            searched.add(identifier)
            try:
                mapping = _anizip('anilist_id', identifier)
            except Exception:
                continue
            if str((mapping.get('mappings') or {}).get('themoviedb_id')) == str(tmdb):
                visited.add(identifier)
                pending.append(media)
                matches.extend(_match(mapping, media, tmdb, season, episode, day, title))
            elif day is not None and not (mapping.get('mappings') or {}).get('themoviedb_id'):
                candidate = _unlinked_first_episode(
                    mapping, media, season, episode, day, info.get('first_air_date'), alias_keys)
                if candidate:
                    unlinked.add(candidate)
        if matches and day is not None:
            break
    if day is None or not matches:
        matches.extend(_related_matches(pending, visited, tmdb, season, episode, day, title))
    if day is None or not matches:
        try:
            seed = _anizip('themoviedb_id', tmdb)
        except Exception:
            seed = {}
        identifier = _positive((seed.get('mappings') or {}).get('anilist_id'))
        if identifier and identifier not in visited:
            try:
                media = _media(identifier)
            except Exception:
                media = {}
            visited.add(identifier)
            matches.extend(_match(seed, media, tmdb, season, episode, day, title))
            if day is None or not matches:
                matches.extend(_related_matches([media], visited, tmdb, season, episode, day, title))
    if not matches and len(unlinked) == 1:
        return unlinked.pop()
    if matches:
        best = min(rank for rank, _ in matches)
        rows = {row for rank, row in matches if rank == best}
        if len(rows) == 1:
            return rows.pop()
    return None


def movie_titles(info):
    """Return one year-verified AniList movie and its known aliases, when unique."""
    titles = tuple(dict.fromkeys(title for title in (info.get('title'), info.get('originaltitle'),
                                                    info.get('original_title')) if title))
    year = _positive(info.get('year'))
    if not year:
        released = str(info.get('release_date') or '')
        year = _positive(released[:4])
    if not titles or not year:
        return titles, 0
    keys = {catalog_alias_key(title) for title in titles}
    matches = {}
    query = ('query($title:String!) { Page(perPage:8) { media(type:ANIME,format:MOVIE,search:$title) { '
             + _FIELDS + ' startDate { year } } } }')
    for title in titles:
        try:
            result = _json(_ANILIST, {'query': query, 'variables': {'title': title}})
        except Exception:
            continue
        rows = ((result.get('data') or {}).get('Page') or {}).get('media') or ()
        for row in rows:
            if not isinstance(row, dict) or row.get('format') != 'MOVIE':
                continue
            if (row.get('startDate') or {}).get('year') != year:
                continue
            identifier = _positive(row.get('id'))
            aliases = tuple(name for name in _aliases(row) if isinstance(name, str) and name.strip())
            if identifier and keys.intersection(catalog_alias_key(name) for name in aliases):
                matches[identifier] = aliases
    if len(matches) != 1:
        return titles, 0
    identifier, aliases = next(iter(matches.items()))
    return tuple(dict.fromkeys((*titles, *aliases))), identifier


def movie_kitsu_id(tmdb, info):
    _, identifier = movie_titles(info)
    routes = [('themoviedb_id', tmdb)]
    if identifier:
        routes.append(('anilist_id', identifier))
    for key, value in routes:
        try:
            data = _anizip(key, value)
        except Exception:
            continue
        ids = data.get('mappings') or {}
        linked = ids.get('themoviedb_id')
        if str(ids.get('type') or '').upper() != 'MOVIE':
            continue
        if (str(linked) == str(tmdb) or
                (not linked and key == 'anilist_id' and _positive(ids.get('anilist_id')) == identifier)):
            return _positive(ids.get('kitsu_id'))
    return 0


def kitsu_episode(tmdb, season, episode, info=None, titles=None):
    """Return a unique Kitsu episode ID and the matched installment titles."""
    info = info if isinstance(info, dict) else _tmdb('tv/%s' % tmdb)
    meta = _tmdb('tv/%s/season/%s/episode/%s' % (tmdb, season, episode))
    air_date = _date(meta.get('air_date'))
    if not air_date:
        return None
    titles = titles if titles is not None else series_titles(tmdb, info)
    aliases = {name: catalog_title(name) for name in titles if name and catalog_title(name)}
    names = set(aliases.values())
    romanized_names = {catalog_alias_key(title) for title in titles}
    named = installment_titles(tmdb, season, titles, info)
    installment_names = {catalog_title(title) for title in named}
    name = episode_title(meta.get('name'))
    installments = {}
    headers = {'Accept': 'application/vnd.api+json', 'User-Agent': client.UserAgent}
    for title in dict.fromkeys((*named, *titles)):
        query = urlencode({'filter[text]': title, 'page[limit]': 15})
        try:
            rows = client.request('%s/anime?%s' % (_KITSU, query), headers=headers,
                                  timeout=_TIMEOUT, output='json')
            rows = rows.get('data') if isinstance(rows, dict) else None
        except Exception:
            continue
        for row in rows or ():
            attrs = row.get('attributes') or {}
            start, end = _date(attrs.get('startDate')), _date(attrs.get('endDate'))
            identifier = str(row.get('id') or '')
            subtype = str(attrs.get('subtype') or '').upper()
            if (not re.fullmatch(r'[1-9][0-9]*', identifier) or subtype not in _KITSU_TYPES
                    or not start or (start - air_date).days > 1 or end and (air_date - end).days > 1):
                continue
            found = tuple(dict.fromkeys(value for value in (*(attrs.get('titles') or {}).values(),
                                                           attrs.get('canonicalTitle')) if isinstance(value, str)))
            title_slugs = {catalog_title(value) for value in found}
            exact_series = bool(title_slugs & names)
            romanized_match = bool({catalog_alias_key(value) for value in found} & romanized_names)
            installment_match = bool(title_slugs & installment_names)
            prefix_match = any(item.startswith(prefix + '-') for item in title_slugs for prefix in names)
            if installment_match or exact_series or romanized_match or prefix_match:
                evidence = 3 if installment_match else 2 if exact_series else 1 if romanized_match else 0
                installments[identifier] = (start, exact_series or romanized_match, found, evidence)
    matches = {}
    ordered = sorted(installments.items(), key=lambda item: (item[1][3], item[1][0]), reverse=True)
    for identifier, (start, exact_series, _, _evidence) in ordered[:8]:
        week = max(0, (air_date - start).days // 7)
        offsets = (int(episode) - 10, week - 8, week * 2 - 8, (air_date - start).days - 8, 0)
        for offset in dict.fromkeys(max(0, value) for value in offsets):
            query = urlencode({'sort': 'number', 'page[limit]': 20, 'page[offset]': offset})
            try:
                rows = client.request('%s/anime/%s/episodes?%s' % (_KITSU, identifier, query),
                                      headers=headers, timeout=_TIMEOUT, output='json')
                rows = rows.get('data') if isinstance(rows, dict) else None
            except Exception:
                continue
            for row in rows or ():
                attrs = row.get('attributes') or {}
                day = _date(attrs.get('airdate'))
                number = attrs.get('number')
                if not day or type(number) is not int or number < 1:
                    continue
                delta = abs((day - air_date).days)
                found = (*(attrs.get('titles') or {}).values(), attrs.get('canonicalTitle'))
                title_match = bool(name and any(isinstance(item, str) and episode_title(item) == name for item in found))
                first_season_match = int(season) == 1 and exact_series and number == int(episode)
                if delta <= 1 and (title_match or first_season_match):
                    matches['kitsu:%s:%s' % (identifier, number)] = (delta, not title_match)
            if any(key.startswith('kitsu:%s:' % identifier) for key in matches):
                break
    if matches:
        rank = min(matches.values())
        best = [identity for identity, score in matches.items() if score == rank]
        if len(best) == 1:
            return best[0], installments[best[0].split(':')[1]][2]
    return None
