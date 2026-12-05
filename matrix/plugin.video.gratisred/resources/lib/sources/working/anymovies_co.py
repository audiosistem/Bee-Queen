# -*- coding: utf-8 -*-

import re

from six.moves.urllib_parse import parse_qs, urlencode, urljoin

from resources.lib.modules import cleantitle
from resources.lib.modules import client
from resources.lib.modules import client_utils
from resources.lib.modules import scrape_sources


class source:
    def __init__(self):
        self.results = []
        self.domains = ['downloads-anymovies.co', 'downloads-anymovies.com']
        self.base_link = 'https://www.downloads-anymovies.co'
        # search.php is 410 Gone. Pages live under /movie/, with a few spellings.
        self.probe_link = self.base_link + '/movie/Fight-club-1999--watch-full-movie-online-free'


    def movie(self, imdb, tmdb, title, localtitle, aliases, year):
        url = {'imdb': imdb, 'title': title, 'aliases': aliases, 'year': year}
        url = urlencode(url)
        return url


    def sources(self, url, hostDict):
        try:
            if not url:
                return self.results
            data = parse_qs(url)
            data = dict([(i, data[i][0]) if data[i] else (i, '') for i in data])
            aliases = eval(data['aliases'])
            title = data['title']
            year = data['year']
            page_url, page_html = self._page(title, year, aliases)
            if not page_html:
                return self.results
            for link in self._links(page_html, page_url):
                try:
                    for item in scrape_sources.process(hostDict, link):
                        if scrape_sources.check_host_limit(item['source'], self.results):
                            continue
                        self.results.append(item)
                except Exception:
                    pass
            return self.results
        except Exception:
            return self.results


    def _names(self, title, aliases):
        names = []
        if title:
            names.append(title)
        for alias in aliases or []:
            if isinstance(alias, (list, tuple)):
                alias = alias[0] if alias else ''
            if isinstance(alias, str) and alias and alias not in names:
                names.append(alias)
            if len(names) >= 3:
                break
        return names


    def _paths(self, title, year):
        slug = cleantitle.geturl(title) or ''
        if not slug or not year:
            return []
        cap = slug[:1].upper() + slug[1:]
        paths = []
        for name in (slug, cap):
            paths.append('/movie/%s-%s' % (name, year))
            paths.append('/movie/%s-%s-watch-full-movie-online-free' % (name, year))
            paths.append('/movie/%s-%s--watch-full-movie-online-free' % (name, year))
        unique = []
        for path in paths:
            if path not in unique:
                unique.append(path)
        return unique


    def _matches(self, html, title, year):
        found = re.search(r'<title>(.*?)</title>', html or '', re.I | re.S)
        if not found:
            return False
        text = cleantitle.get(found.group(1))
        want = cleantitle.get(title)
        return bool(want) and want in text and str(year) in text


    def _page(self, title, year, aliases):
        for name in self._names(title, aliases):
            for path in self._paths(name, year):
                page_url = self.base_link + path
                html = client.request(page_url, timeout='10') or ''
                if 'Just a moment' in html[:2000] or 'challenge-platform' in html[:2000]:
                    page = client.scrapePage(page_url)
                    html = getattr(page, 'text', '') or ''
                if self._matches(html, name, year):
                    return page_url, html
        return None, ''


    def _links(self, html, page_url):
        found = []
        for link in re.findall(r"_loadP\(this,'(https?://[^']+)'\)", html or ''):
            found.append(link)
        for link in client_utils.parseDOM(html, 'a', attrs={'target': '_blank'}, ret='href'):
            found.append(link)
        links = []
        for link in found:
            if not link or link.startswith(('#', 'javascript:')):
                continue
            if not link.startswith('http'):
                link = urljoin(page_url, link)
            if any(skip in link for skip in (
                    'report-error.html', 'statcounter.com', 'youtube.com', 'youtu.be',
                    'image.tmdb.org', 'downloads-anymovies.')):
                continue
            if link not in links:
                links.append(link)
        return links


    def resolve(self, url):
        return url
