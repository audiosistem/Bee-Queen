"""
	gearsscrapers Project
	HazMat Cloud: the HazMat catalogue of releases, matched to the film or show by its IMDb id. One quick request per title, to the
	catalogue's PC (DIRECT, no daily limits) or, when that cannot be reached, its Cloudflare address.
"""

from json import loads as jsloads
import os, re, uuid
from urllib.parse import urlencode
from gearsscrapers.modules import client
from gearsscrapers.modules import source_utils

DIRECT = 'https://hazmat-cloud.tail99f364.ts.net'
BASE = 'https://hazmat-catalog.hazmat-tv-aad5.workers.dev'
_direct_down = [0.0]


def _device():
	"""A random device number kept in this add-on's data folder (the catalogue tells its owner about each new device; nothing personal)."""
	try:
		import xbmcvfs
		folder = xbmcvfs.translatePath('special://profile/addon_data/script.module.gearsscrapers/')
	except Exception:
		folder = ''
	path = os.path.join(folder, 'hazmat_cloud_device.txt') if folder else ''
	did = ''
	try:
		if path and os.path.exists(path):
			with open(path, encoding='utf-8') as f: did = f.read().strip()
		if not re.fullmatch(r'[A-F0-9]{4}-[A-F0-9]{4}-[A-F0-9]{4}', did):
			h = uuid.uuid4().hex.upper()
			did = '%s-%s-%s' % (h[:4], h[4:8], h[8:12])
			if path:
				os.makedirs(folder, exist_ok=True)
				with open(path, 'w', encoding='utf-8') as f: f.write(did)
	except Exception: pass
	return did


def _headers():
	ver = plat = ''
	try:
		import xbmc, xbmcaddon
		ver = xbmcaddon.Addon('script.module.gearsscrapers').getAddonInfo('version')
		plat = 'Kodi %s' % (xbmc.getInfoLabel('System.BuildVersion') or '').split(' ')[0]
	except Exception: pass
	return {'X-HazMat-App': 'Gears', 'X-HazMat-Version': ver, 'X-HazMat-Device': _device(), 'X-HazMat-Platform': plat,
			'Accept': 'application/json'}


def _size_text(n):
	try: n = float(n or 0)
	except: return ''
	if n >= 1024 ** 3: return '%.2f GB' % (n / 1024 ** 3)
	return '%d MB' % (n / 1024 ** 2) if n >= 1024 ** 2 else ''


class source:
	timeout = 8
	priority = 1
	pack_capable = True
	hasMovies = True
	hasEpisodes = True
	def __init__(self):
		self.language = ['en']
		self.min_seeders = 0

	def _rows(self, params):
		import time
		results = None
		if time.time() - _direct_down[0] > 300:			# the PC first; one that did not answer is skipped for 5 minutes
			results = client.request('%s/links?%s' % (DIRECT, urlencode(params)), headers=_headers(), timeout=self.timeout)
			if not results: _direct_down[0] = time.time()
		if not results:
			results = client.request('%s/links?%s' % (BASE, urlencode(params)), headers=_headers(), timeout=self.timeout)
		return (jsloads(results) or {}).get('rows') or [] if results else []

	def sources(self, data, hostDict):
		sources = []
		if not data: return sources
		sources_append = sources.append
		try:
			aliases = data['aliases']
			year = data['year']
			imdb = data['imdb']
			if 'tvshowtitle' in data:
				title = data['tvshowtitle'].replace('&', 'and').replace('Special Victims Unit', 'SVU').replace('/', ' ').replace('$', 's')
				episode_title = data['title']
				hdlr = 'S%02dE%02d' % (int(data['season']), int(data['episode']))
				years = None
				params = {'media': 'tv', 'imdb': imdb, 's': int(data['season']), 'e': int(data['episode'])}
			else:
				title = data['title'].replace('&', 'and').replace('/', ' ').replace('$', 's')
				episode_title = None
				hdlr = year
				years = [str(int(year)-1), str(year), str(int(year)+1)]
				params = {'media': 'movie', 'imdb': imdb}
			files = self._rows(params)
			undesirables = source_utils.get_undesirables()
			check_foreign_audio = source_utils.check_foreign_audio()
		except:
			source_utils.scraper_error('HAZMATCLOUD')
			return sources

		for file in files:
			try:
				hash = (file.get('hash') or '').lower()
				if len(hash) != 40: continue
				if 'tvshowtitle' in data and file.get('episode') in (None, ''): continue	# packs are listed by sources_packs
				name = source_utils.clean_name(file.get('name') or '')
				if not source_utils.check_title(title, aliases, name, hdlr, year, years): continue
				name_info = source_utils.info_from_name(name, title, year, hdlr, episode_title)
				if source_utils.remove_lang(name_info, check_foreign_audio): continue
				if undesirables and source_utils.remove_undesirables(name_info, undesirables): continue
				url = 'magnet:?xt=urn:btih:%s&dn=%s' % (hash, name)
				seeders = int(file.get('seeds') or 0)
				if self.min_seeders > seeders: continue
				quality, info = source_utils.get_release_quality(name_info, url)
				try:
					dsize, isize = source_utils._size(_size_text(file.get('size')))
					info.insert(0, isize)
				except: dsize = 0
				info = ' | '.join(info)
				sources_append({
					'source': 'torrent', 'language': 'en', 'direct': False, 'debridonly': True,
					'provider': 'hazmatcloud', 'hash': hash, 'url': url, 'name': name, 'name_info': name_info,
					'quality': quality, 'info': info, 'size': dsize, 'seeders': seeders
				})
			except:
				source_utils.scraper_error('HAZMATCLOUD')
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
			params = {'media': 'tv', 'imdb': imdb} if search_series else {'media': 'tv', 'imdb': imdb, 's': int(season)}
			files = [f for f in self._rows(params) if f.get('episode') in (None, '')]
			undesirables = source_utils.get_undesirables()
			check_foreign_audio = source_utils.check_foreign_audio()
		except:
			source_utils.scraper_error('HAZMATCLOUD')
			return sources

		for file in files:
			try:
				hash = (file.get('hash') or '').lower()
				if len(hash) != 40: continue
				name = source_utils.clean_name(file.get('name') or '')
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
				seeders = int(file.get('seeds') or 0)
				if self.min_seeders > seeders: continue
				quality, info = source_utils.get_release_quality(name_info, url)
				try:
					dsize, isize = source_utils._size(_size_text(file.get('size')))
					info.insert(0, isize)
				except: dsize = 0
				info = ' | '.join(info)
				item = {
					'source': 'torrent', 'language': 'en', 'direct': False, 'debridonly': True, 'true_size': True,
					'provider': 'hazmatcloud', 'hash': hash, 'url': url, 'name': name, 'name_info': name_info,
					'quality': quality, 'info': info, 'size': dsize, 'seeders': seeders, 'package': package
				}
				if search_series: item.update({'last_season': last_season})
				elif episode_start: item.update({'episode_start': episode_start, 'episode_end': episode_end})
				sources_append(item)
			except:
				source_utils.scraper_error('HAZMATCLOUD')
		return sources
