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
_FORMATS = ('TV', 'TV_SHORT', 'ONA')
_FIELDS = 'id format title { romaji english native } synonyms'
_RELATIONS = 'relations { edges { relationType node { %s } } }' % _FIELDS
_QUERY = 'query($id:Int!) { Media(id:$id,type:ANIME) { %s %s } }' % (_FIELDS, _RELATIONS)
_SEARCH = 'query($title:String!) { Page(perPage:6) { media(type:ANIME,search:$title) { %s %s } } }' % (
    _FIELDS, _RELATIONS)


def catalog_title(value):
    return re.sub(r'[\W_]+', '-', unicodedata.normalize('NFKC', value or '').casefold()).strip('-')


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


def series_titles(tmdb, info, title='', localtitle='', aliases=None):
    seen = []
    for name in (title, localtitle, info.get('name'), info.get('original_name')):
        if name and name not in seen:
            seen.append(name)
    extra = _tmdb('tv/%s/alternative_titles' % tmdb)
    for row in extra.get('results') or []:
        name = row.get('title') if isinstance(row, dict) else ''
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
    known = {catalog_title(title) for title in titles}
    named = installment_titles(tmdb, season, titles, info)
    names = {catalog_title(title) for title in named}
    for title in (*named[:2], *titles[:3]):
        try:
            result = _json(_ANILIST, {'query': _SEARCH, 'variables': {'title': title}})
        except Exception:
            continue
        rows = ((result.get('data') or {}).get('Page') or {}).get('media') or ()
        matches = []
        for row in rows:
            if not isinstance(row, dict) or row.get('format') not in _FORMATS:
                continue
            aliases = {catalog_title(alias) for alias in _aliases(row) if isinstance(alias, str)}
            if aliases & known or any(alias == name or alias.startswith(name + '-')
                                      for alias in aliases for name in names):
                matches.append(row)
        if matches:
            return matches
    return []


def _match(mapping, media, tmdb, season, episode, day, title, related=False):
    ids = mapping.get('mappings') or {}
    linked = ids.get('themoviedb_id')
    if ((linked and str(linked) != str(tmdb)) or (not linked and not related)
            or ids.get('type') not in ('TV', 'ONA')):
        return []
    names = tuple(dict.fromkeys(name for name in (
        *_aliases(media),
        *(mapping.get('titles') or {}).values()) if isinstance(name, str) and name.strip()))
    matches = []
    for key, row in (mapping.get('episodes') or {}).items():
        number = _positive(key)
        if not number or not isinstance(row, dict):
            continue
        aired = _date(row.get('airDate') or row.get('airdate'))
        if not aired:
            continue
        delta = abs((aired - day).days)
        matching_title = bool(title and any(isinstance(value, str) and episode_title(value) == title
                                          for value in (row.get('title') or {}).values()))
        coordinates = (_positive(row.get('seasonNumber')), _positive(row.get('episodeNumber')))
        same_coordinates = coordinates == (int(season), int(episode))
        if delta > 1 or (not matching_title and not same_coordinates):
            continue
        if not linked and (delta or not matching_title):
            continue
        kitsu = _positive(ids.get('kitsu_id'))
        matches.append(((delta, not matching_title, not same_coordinates),
                        (_positive(ids.get('anilist_id')), number, names, kitsu)))
    return matches


def _related_matches(pending, visited, tmdb, season, episode, day, title):
    matches = []
    while pending and len(visited) < 8 and not matches:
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
                if not matches and str((mapping.get('mappings') or {}).get('themoviedb_id')) == str(tmdb):
                    pending.append(_media(related))
            except Exception:
                continue
    return matches


def episode_match(tmdb, season, episode, meta=None, info=None, titles=None):
    """Return AniList ID, installment episode, aliases and Kitsu ID when unique."""
    info = info if isinstance(info, dict) else _tmdb('tv/%s' % tmdb)
    meta = meta if isinstance(meta, dict) else _tmdb('tv/%s/season/%s/episode/%s' % (tmdb, season, episode))
    day = _date(meta.get('air_date'))
    if not day:
        return None
    title = episode_title(meta.get('name'))
    titles = titles if titles is not None else series_titles(tmdb, info)
    matches, pending, visited = [], [], set()
    for media in _title_media(tmdb, info, season, titles):
        identifier = _positive(media.get('id'))
        if not identifier or identifier in visited:
            continue
        try:
            mapping = _anizip('anilist_id', identifier)
        except Exception:
            continue
        if str((mapping.get('mappings') or {}).get('themoviedb_id')) == str(tmdb):
            visited.add(identifier)
            pending.append(media)
            matches.extend(_match(mapping, media, tmdb, season, episode, day, title))
    if not matches:
        matches = _related_matches(pending, visited, tmdb, season, episode, day, title)
    if not matches:
        try:
            seed = _anizip('themoviedb_id', tmdb)
        except Exception:
            return None
        identifier = _positive((seed.get('mappings') or {}).get('anilist_id'))
        if not identifier or identifier in visited:
            return None
        try:
            media = _media(identifier)
        except Exception:
            media = {}
        visited.add(identifier)
        matches = _match(seed, media, tmdb, season, episode, day, title)
        if not matches:
            matches = _related_matches([media], visited, tmdb, season, episode, day, title)
    if matches:
        best = min(rank for rank, _ in matches)
        rows = {row for rank, row in matches if rank == best}
        if len(rows) == 1:
            return rows.pop()
    return None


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
    named = installment_titles(tmdb, season, titles, info)
    installment_names = {catalog_title(title) for title in named}
    name = episode_title(meta.get('name'))
    installments = {}
    headers = {'Accept': 'application/vnd.api+json', 'User-Agent': client.UserAgent}
    for title in dict.fromkeys((*named[:2], *titles[:3])):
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
            if (not re.fullmatch(r'[1-9][0-9]*', identifier) or attrs.get('subtype') != 'TV'
                    or not start or (start - air_date).days > 1 or end and (air_date - end).days > 1):
                continue
            found = tuple(dict.fromkeys(value for value in (*(attrs.get('titles') or {}).values(),
                                                           attrs.get('canonicalTitle')) if isinstance(value, str)))
            title_slugs = {catalog_title(value) for value in found}
            exact_series = bool(title_slugs & names)
            if exact_series or title_slugs & installment_names or any(
                    item.startswith(prefix + '-') for item in title_slugs for prefix in names):
                installments[identifier] = (start, exact_series, found)
    matches = {}
    ordered = sorted(installments.items(), key=lambda item: item[1][0], reverse=True)
    for identifier, (start, exact_series, _) in ordered[:4]:
        week = max(0, (air_date - start).days // 7)
        for offset in dict.fromkeys((max(0, week - 8), max(0, int(episode) - 10), 0)):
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
                title_match = bool(name and any(isinstance(item, str) and catalog_title(item) == name for item in found))
                first_season_match = int(season) == 1 and exact_series and number == int(episode)
                if delta == 0 or (delta == 1 and (title_match or first_season_match)):
                    matches['kitsu:%s:%s' % (identifier, number)] = (delta, not title_match)
            if any(key.startswith('kitsu:%s:' % identifier) for key in matches):
                break
    if matches:
        rank = min(matches.values())
        best = [identity for identity, score in matches.items() if score == rank]
        if len(best) == 1:
            return best[0], installments[best[0].split(':')[1]][2]
    return None
