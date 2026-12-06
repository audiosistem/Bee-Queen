"""
	gearsscrapers Project
	Cache Money (cache-money.org): a public catalogue of releases grouped by title. The title is found by name and checked against its
	IMDb id; one more request returns every release of it (a show's list holds its episodes and packs). No account is used.
"""

from json import loads as jsloads
import html, re, time, threading, unicodedata
from urllib.parse import urlencode
from gearsscrapers.modules import client
from gearsscrapers.modules import source_utils

BASE = 'https://cache-money.org'
_memo = {}
_lock = threading.Lock()


def _fetch(path, params, timeout):
	results = client.request('%s%s?%s' % (BASE, path, urlencode(params)), headers={'Accept': 'application/json'}, timeout=timeout)
	return jsloads(results) if results else {}


def _plain(text):
	text = unicodedata.normalize('NFKD', html.unescape(str(text or ''))).lower().replace('&', ' and ')
	text = ''.join(c for c in text if not unicodedata.combining(c))
	return ' '.join(re.sub(r'[\W_]+', ' ', re.sub(u"['’`]", '', text)).split())


def _year_of(value):
	found = re.match(r'\s*((?:19|20)\d{2})', str(value or ''))
	return int(found.group(1)) if found else 0


def _key(title, year, kind, timeout):
	"""The catalogue's key of the title of this exact name (and year); '' when it is not listed."""
	wanted = _plain(title)
	if not wanted: return ''
	data = _fetch('/api/items', {'mode': 'combined', 'group': 1, 'indexer': 'all', 'category': 'all', 'q': ' '.join(str(title).split()),
								 'sort': 'title', 'direction': 'asc', 'minSeeds': 0, 'page': 1, 'limit': 100}, timeout)
	want_year = _year_of(year)
	best, best_rank = '', None
	for row in data.get('results') or []:
		if row.get('tmdbKind') != kind or 'xxx' in str(row.get('category') or '').lower(): continue
		if wanted not in (_plain(row.get('title')), _plain(row.get('tmdbTitle'))): continue
		got = _year_of(row.get('year'))
		if want_year and got and abs(got - want_year) > 1 and kind == 'movie': continue
		rank = (0 if got and got == want_year else 1 if got else 2, -int(row.get('variantCount') or 0))
		if best_rank is None or rank < best_rank:
			best, best_rank = str(row.get('groupKey') or row.get('id') or ''), rank
	return best


def _release(row):
	magnet = row.get('magnetUri') or row.get('magnet_uri') or ''
	found = re.search(r'btih:([a-fA-F0-9]{40})', magnet)
	name = html.unescape(row.get('title') or row.get('name') or '').strip()
	if not found or not name: return None
	try: seeds = int(row.get('seeders') or 0)
	except: seeds = 0
	size = str(row.get('sizeText') or '').strip()
	if not size:
		try:
			n = float(row.get('sizeBytes') or 0)
			size = '%.2f GB' % (n / 1024 ** 3) if n >= 1024 ** 3 else ('%d MB' % (n / 1024 ** 2) if n >= 1024 ** 2 else '')
		except: size = ''
	return {'hash': found.group(1).lower(), 'name': name, 'seeds': seeds, 'size': size}


def releases(titles, year, kind, imdb, timeout):
	"""Every release of the film or show, most seeds first; [] when it is not listed, or the title found is another of that name."""
	memo_key = (kind, imdb or '', _plain(titles[0]) if titles else '')
	with _lock:
		hit = _memo.get(memo_key)
	if hit and time.time() - hit[0] < 600: return hit[1]
	out = []
	for title in titles:
		key = _key(title, year, kind, timeout)
		if not key: continue
		data = _fetch('/api/groups', {'key': key}, timeout)
		best, ids = {}, set()
		for row in data.get('results') or []:
			if 'xxx' in str(row.get('category') or '').lower(): continue
			if row.get('imdbId'): ids.add(str(row['imdbId']))
			item = _release(row)
			if item and (item['hash'] not in best or item['seeds'] > best[item['hash']]['seeds']): best[item['hash']] = item
		if imdb and ids and str(imdb) not in ids: continue			# another film or show of the same name
		out = sorted(best.values(), key=lambda r: r['seeds'], reverse=True)
		if out: break
	with _lock:
		if len(_memo) > 20: _memo.clear()
		_memo[memo_key] = (time.time(), out)
	return out


class source:
	timeout = 12
	priority = 2
	pack_capable = True
	hasMovies = True
	hasEpisodes = True
	def __init__(self):
		self.language = ['en']
		self.min_seeders = 0

	def _files(self, data, tv):
		names = [data['tvshowtitle'] if tv else data['title']]
		for a in data.get('aliases') or []:
			t = a.get('title') if isinstance(a, dict) else a
			if t and t not in names and re.fullmatch(r"[A-Za-z0-9 :!?.,'&()\-]+", t): names.append(t)
		return releases(names[:2], data.get('year'), 'tv' if tv else 'movie', data.get('imdb'), self.timeout)

	def sources(self, data, hostDict):
		sources = []
		if not data: return sources
		sources_append = sources.append
		try:
			aliases = data['aliases']
			year = data['year']
			tv = 'tvshowtitle' in data
			if tv:
				title = data['tvshowtitle'].replace('&', 'and').replace('Special Victims Unit', 'SVU').replace('/', ' ').replace('$', 's')
				episode_title = data['title']
				hdlr = 'S%02dE%02d' % (int(data['season']), int(data['episode']))
				years = None
			else:
				title = data['title'].replace('&', 'and').replace('/', ' ').replace('$', 's')
				episode_title = None
				hdlr = year
				years = [str(int(year)-1), str(year), str(int(year)+1)]
			files = self._files(data, tv)
			undesirables = source_utils.get_undesirables()
			check_foreign_audio = source_utils.check_foreign_audio()
		except:
			source_utils.scraper_error('CACHEMONEY')
			return sources

		for file in files:
			try:
				hash = file['hash']
				name = source_utils.clean_name(file['name'])
				if not source_utils.check_title(title, aliases, name, hdlr, year, years): continue
				name_info = source_utils.info_from_name(name, title, year, hdlr, episode_title)
				if source_utils.remove_lang(name_info, check_foreign_audio): continue
				if undesirables and source_utils.remove_undesirables(name_info, undesirables): continue
				url = 'magnet:?xt=urn:btih:%s&dn=%s' % (hash, name)
				seeders = file['seeds']
				if self.min_seeders > seeders: continue
				quality, info = source_utils.get_release_quality(name_info, url)
				try:
					dsize, isize = source_utils._size(file['size'])
					info.insert(0, isize)
				except: dsize = 0
				info = ' | '.join(info)
				sources_append({
					'source': 'torrent', 'language': 'en', 'direct': False, 'debridonly': True,
					'provider': 'cachemoney', 'hash': hash, 'url': url, 'name': name, 'name_info': name_info,
					'quality': quality, 'info': info, 'size': dsize, 'seeders': seeders
				})
			except:
				source_utils.scraper_error('CACHEMONEY')
		return sources

	def sources_packs(self, data, hostDict, search_series=False, total_seasons=None, bypass_filter=False):
		sources = []
		if not data: return sources
		sources_append = sources.append
		try:
			title = data['tvshowtitle'].replace('&', 'and').replace('Special Victims Unit', 'SVU').replace('/', ' ').replace('$', 's')
			aliases = data['aliases']
			imdb = data['imdb']
			year = data['year']
			season = data['season']
			files = self._files(data, True)
			undesirables = source_utils.get_undesirables()
			check_foreign_audio = source_utils.check_foreign_audio()
		except:
			source_utils.scraper_error('CACHEMONEY')
			return sources

		for file in files:
			try:
				hash = file['hash']
				name = source_utils.clean_name(file['name'])
				episode_start, episode_end = 0, 0
				if not search_series:
					if not bypass_filter:
						valid, episode_start, episode_end = source_utils.filter_season_pack(title, aliases, year, season, name)
						if not valid: continue
					package = 'season'
				else:
					if not bypass_filter:
						valid, last_season = source_utils.filter_show_pack(title, aliases, imdb, year, season, name, total_seasons)
						if not valid: continue
					else: last_season = total_seasons
					package = 'show'
				name_info = source_utils.info_from_name(name, title, year, season=season, pack=package)
				if source_utils.remove_lang(name_info, check_foreign_audio): continue
				if undesirables and source_utils.remove_undesirables(name_info, undesirables): continue
				url = 'magnet:?xt=urn:btih:%s&dn=%s' % (hash, name)
				seeders = file['seeds']
				if self.min_seeders > seeders: continue
				quality, info = source_utils.get_release_quality(name_info, url)
				try:
					dsize, isize = source_utils._size(file['size'])
					info.insert(0, isize)
				except: dsize = 0
				info = ' | '.join(info)
				item = {
					'source': 'torrent', 'language': 'en', 'direct': False, 'debridonly': True, 'true_size': True,
					'provider': 'cachemoney', 'hash': hash, 'url': url, 'name': name, 'name_info': name_info,
					'quality': quality, 'info': info, 'size': dsize, 'seeders': seeders, 'package': package
				}
				if search_series: item.update({'last_season': last_season})
				elif episode_start: item.update({'episode_start': episode_start, 'episode_end': episode_end})
				sources_append(item)
			except:
				source_utils.scraper_error('CACHEMONEY')
		return sources
