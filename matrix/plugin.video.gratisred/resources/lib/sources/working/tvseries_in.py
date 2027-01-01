# -*- coding: utf-8 -*-

import re

from six.moves.urllib_parse import parse_qs, quote_plus, urlencode, urlparse

from resources.lib.modules import cleantitle
from resources.lib.modules import client
from resources.lib.modules import client_utils
from resources.lib.modules import scrape_sources
from resources.lib.modules import log_utils

DOM = client_utils.parseDOM

class source:
    def __init__(self):
        self.results = []
        self.domains = ['tvseries.in', 'mobiletvshows.site']
        self.base_link = 'https://www.tvseries.in'
        self.search_link = '/search.php?search={}&beginsearch=Search&vsearch=&by=series'
        self.headers = client.dnt_headers
        self.notes = 'for TV shows only, not perfect, but works. Still working on the movie site.'


    def movie(self, imdb, tmdb, title, localtitle, aliases, year):
        url = {'imdb': imdb, 'tmdb': tmdb, 'title': title, 'localtitle': localtitle, 'aliases': aliases, 'year': year}
        url = urlencode(url)
        return url


    def tvshow(self, imdb, tmdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year):
        url = {'imdb': imdb, 'tmdb': tmdb, 'tvshowtitle': tvshowtitle, 'aliases': aliases, 'year': year}
        url = urlencode(url)
        return url


    def episode(self, url, imdb, tmdb, tvdb, title, premiered, season, episode):
        if not url:
            return
        url = parse_qs(url)
        url = dict([(i, url[i][0]) if url[i] else (i, '') for i in url])
        url['title'], url['premiered'], url['season'], url['episode'] = title, premiered, season, episode
        url = urlencode(url)
        return url


    def sources(self, url, hostDict):
        try:
            data = parse_qs(url)
            data = dict([(i, data[i][0]) if data[i] else (i, '') for i in data])
            aliases = eval(data['aliases'])
            title = data['tvshowtitle'] if 'tvshowtitle' in data else data['title']
            season, episode = (data['season'], data['episode']) if 'tvshowtitle' in data else ('0', '0')
            year = data['premiered'].split('-')[0] if 'tvshowtitle' in data else data['year']
            check_term = f"{title}" if 'tvshowtitle' in data else title
            search_url = self.base_link + self.search_link.format(quote_plus(title))
            
            # this is a TV series site ONLY
            if not 'tvshowtitle' in data:
                return

            # The homepage can 500. Search still sets the session cookie.
            self.cookie = client.request(search_url, output='cookie', timeout='10') or ''
            page = client.scrapePage(search_url, headers=self.headers, cookie=self.cookie)
            results = page.text if page is not None else ''
            result_url = ''
            want = cleantitle.get(check_term)
            for href, name in re.findall(
                    r'<h3[^>]*series-card-title[^>]*>\s*<a[^>]*href=[\'"]([^\'"]+)[\'"][^>]*>(.*?)</a>',
                    results or '', re.I | re.S):
                if cleantitle.get(client_utils.remove_codes(name)) == want:
                    result_url = href
                    break
            if not result_url:
                return

            if not result_url.startswith(('http', '/')):
                result_url = f'{self.base_link}/{result_url}'

            page2 = client.scrapePage(result_url, headers=self.headers, cookie=self.cookie)
            results2 = page2.text if page2 is not None else ''
            check_season = f'Season {season}'
            result_url_season = ''
            for href, name in re.findall(
                    r'<a[^>]*season-pill[^>]*href=[\'"]([^\'"]+)[\'"][^>]*>\s*<span[^>]*>(.*?)</span>',
                    results2 or '', re.I | re.S):
                if client_utils.remove_codes(name).strip() == check_season:
                    result_url_season = href
                    break
            if not result_url_season:
                for href, name in re.findall(
                        r'<a[^>]*href=[\'"]([^\'"]+)[\'"][^>]*season-pill[^>]*>\s*<span[^>]*>(.*?)</span>',
                        results2 or '', re.I | re.S):
                    if client_utils.remove_codes(name).strip() == check_season:
                        result_url_season = href
                        break

            if not result_url_season:
                return

            if not result_url_season.startswith(('http', '/')):
                result_url_season = f'{self.base_link}/{result_url_season}'

            results3 = client.request(result_url_season, headers=self.headers, cookie=self.cookie) or ''
            results3 = client_utils.clean_html(results3)
            check_episode = f'S{int(season):02}E{int(episode):02}'
            links = []
            infos = []
            pattern4 = r'(\w*link[0-9]?)'   # dlink2 or filelink9 or downloadlink or fileslink3

            for card in re.split(r'<div[^>]*ep-card-body[^>]*>', results3 or '', flags=re.I)[1:]:
                badge = re.search(r'ep-card-badge[^>]*>(S\d+E\d+)<', card, re.I)
                if not badge or badge.group(1).upper() != check_episode.upper():
                    continue
                for href, info in re.findall(
                        r'<a[^>]*href=[\'"]([^\'"]*episode\.php[^\'"]+)[\'"][^>]*>(.*?)</a>',
                        card, re.I | re.S):
                    links.append(href)
                    infos.append(client_utils.remove_codes(info).strip() or check_episode)

            file_pages = list(zip(links, infos))
            links = []
            infos = []
            for link, info in file_pages:
                if not link.startswith(('http', '/')):
                    link = f'{self.base_link}/{link}'

                response8 = client.request(link, headers=self.headers, cookie=self.cookie, timeout=20)
                response8 = client_utils.clean_html(response8)
                file_links = DOM(response8, 'a', attrs={'id': pattern4}, ret='href')
                links.extend(file_links)
                info = client_utils.remove_codes(info)
                infos.extend([info] * len(file_links))

            result_links = list(zip(links, infos))
            result_links = list(dict.fromkeys(result_links))  # remove dups
            links = []
            infos = []

            for link, info in result_links:
                if not link.startswith(('http', '/')):
                    link = f'{self.base_link}/{link}'

                response9 = client.request(link, headers=self.headers, cookie=self.cookie, timeout=30)
                file_links = DOM(response9, 'input', attrs={'name': pattern4}, ret='value')
                links.extend(file_links)
                infos.extend([info] * len(file_links))

            final_links = list(zip(links, infos))
            final_links = list(dict.fromkeys(final_links))  # remove dups   
        
            for link, info in final_links:
                info = '720p' if 'webm' in info.lower() else info
                item = scrape_sources.make_direct_item(hostDict, link, host='Direct', info=info, referer=None, prep=True)
                if item:
                    self.results.append(item)                
            return self.results
            
        except:
            return self.results



    def resolve(self, url):
        # log_utils.log('url =' + repr(url), 1)
        return url


