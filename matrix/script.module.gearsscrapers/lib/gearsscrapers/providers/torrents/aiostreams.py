
"""
	gearsscrapers Project
"""

from json import loads as jsloads
import queue
from gearsscrapers.modules import client
from gearsscrapers.modules import source_utils


class source:
	timeout = 15
	priority = 3
	pack_capable = True
	hasMovies = True
	hasEpisodes = True
	_queue = queue.SimpleQueue()
	_good = [None]  # the mirror that last gave results: asked first next time
	def __init__(self):
		self.language = ['en']
		# Community-hosted instances of the same open-source project: the one that last gave results is asked first, the rest are the
		# fallback. 2026-12-04: both midnightignite.me instances refuse every search (403) and are gone; 12312023.xyz answers with no
		# results, so it is last.
		self.base_links = [
			"https://aiostreams.fortheweak.cloud",
			"https://aiostreams.stremio.ru",
			"https://aiostreams.viren070.me",
			"https://aiostreams.12312023.xyz",
		]
		self.base_link = self.base_links[0]
		self.movieSearch_link = '/api/v1/search?type=movie&id=%s'
		self.tvSearch_link = '/api/v1/search?type=series&id=%s:%s:%s'
		self.min_seeders = 0

	def sources(self, data, hostDict):
		sources = []
		if not data: return sources
		sources_append = sources.append
		try:
			title = data['tvshowtitle'] if 'tvshowtitle' in data else data['title']
			title = title.replace('&', 'and').replace('Special Victims Unit', 'SVU').replace('/', ' ')
			aliases = data['aliases']
			episode_title = data['title'] if 'tvshowtitle' in data else None
			year = data['year']
			imdb = data['imdb']
			if 'tvshowtitle' in data:
				season = data['season']
				episode = data['episode']
				hdlr = 'S%02dE%02d' % (int(season), int(episode))
				link_tmpl = self.tvSearch_link % (imdb, season, episode)
			else:
				hdlr = year
				link_tmpl = self.movieSearch_link % imdb
			try:
				files, empties = [], 0
				good = source._good[0]
				for base in ([good] if good else []) + [b for b in self.base_links if b != good]:
					try:
						results = client.request(base + link_tmpl, headers=self._headers(), timeout=self.timeout)
						files = jsloads(results)['data']['results'] or []
					except:
						if base == good: source._good[0] = None
						continue
					if files:
						source._good[0] = self.base_link = base
						break
					empties += 1  # a title can really have none: two empty answers settle it
					if empties >= 2: break
			except:
				files = []
				raise
			finally:
				self._queue.put_nowait(files) # if seasons
				self._queue.put_nowait(files) # if shows
			undesirables = source_utils.get_undesirables()
			check_foreign_audio = source_utils.check_foreign_audio()
		except:
			source_utils.scraper_error('AIOSTREAMS')
			return sources

		for file in files:
			try:
				hash = file['infoHash']
				file_title = file['folderName'] or file['filename']

				name = source_utils.clean_name(file_title)

				if not source_utils.check_title(title, aliases, name.replace('.(Archie.Bunker', ''), hdlr, year): continue
				name_info = source_utils.info_from_name(name, title, year, hdlr, episode_title)
				if source_utils.remove_lang(name_info, check_foreign_audio): continue
				if undesirables and source_utils.remove_undesirables(name_info, undesirables): continue

				url = 'magnet:?xt=urn:btih:%s&dn=%s' % (hash, name)

				try:
					seeders = file['seeders']
					if self.min_seeders > seeders: continue
				except: seeders = 0

				quality, info = source_utils.get_release_quality(name_info, url)
				try:
					size = f"{float(file['size']) / 1073741824:.2f} GB"
					dsize, isize = source_utils._size(size)
					info.insert(0, isize)
				except: dsize = 0
				info = ' | '.join(info)

				sources_append({
					'source': 'torrent', 'language': 'en', 'direct': False, 'debridonly': True,
					'provider': 'aiostreams', 'hash': hash, 'url': url, 'name': name, 'name_info': name_info,
					'quality': quality, 'info': info, 'size': dsize, 'seeders': seeders
				})
			except:
				source_utils.scraper_error('AIOSTREAMS')
		return sources

	def sources_packs(self, data, hostDict, search_series=False, total_seasons=None, bypass_filter=False):
		sources = []
		if not data: return sources
		sources_append = sources.append
		try:
			title = data['tvshowtitle'].replace('&', 'and').replace('Special Victims Unit', 'SVU').replace('/', ' ')
			aliases = data['aliases']
			imdb = data['imdb']
			year = data['year']
			season = data['season']
			# dead code removed: building a per-episode url here always raised
			# KeyError('episode') during season-pack searches (data has no
			# 'episode' key), which silently zeroed sources_packs().
			files = self._queue.get(timeout=self.timeout + 1)
			undesirables = source_utils.get_undesirables()
			check_foreign_audio = source_utils.check_foreign_audio()
		except:
			source_utils.scraper_error('AIOSTREAMS')
			return sources

		for file in files:
			try:
				hash = file['infoHash']
				file_title = file['folderName'] or file['filename']

				name = source_utils.clean_name(file_title)

				episode_start, episode_end = 0, 0
				if not search_series:
					if not bypass_filter:
						valid, episode_start, episode_end = source_utils.filter_season_pack(title, aliases, year, season, name.replace('.(Archie.Bunker', ''))
						if not valid: continue
					package = 'season'

				elif search_series:
					if not bypass_filter:
						valid, last_season = source_utils.filter_show_pack(title, aliases, imdb, year, season, name.replace('.(Archie.Bunker', ''), total_seasons)
						if not valid: continue
					else: last_season = total_seasons
					package = 'show'

				name_info = source_utils.info_from_name(name, title, year, season=season, pack=package)
				if source_utils.remove_lang(name_info, check_foreign_audio): continue
				if undesirables and source_utils.remove_undesirables(name_info, undesirables): continue

				url = 'magnet:?xt=urn:btih:%s&dn=%s' % (hash, name)
				try:
					seeders = file['seeders']
					if self.min_seeders > seeders: continue
				except: seeders = 0

				quality, info = source_utils.get_release_quality(name_info, url)
				try:
					size = f"{float(file['size']) / 1073741824:.2f} GB"
					dsize, isize = source_utils._size(size)
					info.insert(0, isize)
				except: dsize = 0
				info = ' | '.join(info)

				item = {
					'source': 'torrent', 'language': 'en', 'direct': False, 'debridonly': True,
					'provider': 'aiostreams', 'hash': hash, 'url': url, 'name': name, 'name_info': name_info,
					'quality': quality, 'info': info, 'size': dsize, 'seeders': seeders, 'package': package
				}
				if search_series: item.update({'last_season': last_season})
				elif episode_start: item.update({'episode_start': episode_start, 'episode_end': episode_end}) # for partial season packs
				sources_append(item)
			except:
				source_utils.scraper_error('AIOSTREAMS')
		return sources

	def _headers(self):
		# What AIOStreams searches (its "presets"), chosen by measurement on 2026-12-04: Meteor, MediaFusion, Zilean and Bitmagnet (their
		# own direct answers were empty that day; Meteor alone added 93 new releases for Inception), plus SeaDex and nekoBT for anime
		# only. Comet, Torz, Torrentio, TorrentsDB and Peerflix are left out: through AIOStreams they only repeat the direct scrapers.
		# Inception went from 100 results to 1268, The Bear S02E01 from 0 to 201. The AllDebrid "staticDemoApikeyPrem" entry is
		# AIOStreams' own public demo key, needed for its debrid-type results. Kept identical to the Starfleet scrapers module.
		return {'x-aiostreams-user-data': (
			'eyJzZXJ2aWNlcyI6W3siaWQiOiJhbGxkZWJyaWQiLCJlbmFibGVkIjp0cnVlLCJjcmVkZW50aWFscyI6eyJhcGlLZXkiOiJzdGF0aWNEZW1vQXBpa2V5UHJlbSJ9fV0sInByZXNldHMiOlt7InR5cGUiOiJtZXRlb3IiLCJpbnN0YW5jZUlkIjoibTAxIiwiZW5hYmxlZCI6dHJ1ZSwib3B0aW9ucyI6eyJuYW1lIjoiTWV0ZW9yIiwidGltZW91dCI6ODAwMCwibWVkaWFUeXBlcyI6W119fSx7InR5cGUiOiJtZWRpYWZ1c2lvbiIsImluc3RhbmNlSWQiOiJmMDEiLCJlbmFibGVkIjp0cnVlLCJvcHRpb25zIjp7Im5hbWUiOiJNZWRpYUZ1c2lvbiIsInRpbWVvdXQiOjgwMDAsIm1lZGlhVHlwZXMiOltdfX0seyJ0eXBlIjoiemlsZWFuIiwiaW5zdGFuY2VJZCI6InowMSIsImVuYWJsZWQiOnRydWUsIm9wdGlvbnMiOnsibmFtZSI6IlppbGVhbiIsInRpbWVvdXQiOjgwMDAsIm1lZGlhVHlwZXMiOltdfX0seyJ0eXBlIjoiYml0bWFnbmV0IiwiaW5zdGFuY2VJZCI6ImIwMSIsImVuYWJsZWQiOnRydWUsIm9wdGlvbnMiOnsibmFtZSI6IkJpdG1hZ25ldCIsInRpbWVvdXQiOjgwMDAsIm1lZGlhVHlwZXMiOltdfX0seyJ0eXBlIjoic2VhZGV4IiwiaW5zdGFuY2VJZCI6InMwMSIsImVuYWJsZWQiOnRydWUsIm9wdGlvbnMiOnsibmFtZSI6IlNlYURleCIsInRpbWVvdXQiOjcwMDAsIm1lZGlhVHlwZXMiOlsiYW5pbWUiXX19LHsidHlwZSI6Im5la28tYnQiLCJpbnN0YW5jZUlkIjoibjAxIiwiZW5hYmxlZCI6dHJ1ZSwib3B0aW9ucyI6eyJuYW1lIjoibmVrb0JUIiwidGltZW91dCI6NzAwMCwibWVkaWFUeXBlcyI6WyJhbmltZSJdLCJzZWFyY2hNb2RlIjoiYm90aCIsInVzZU11bHRpcGxlSW5zdGFuY2VzIjpmYWxzZSwibGVhdmVBdXRvVGl0bGVUYWdzSW5GaWxlbmFtZSI6ZmFsc2V9fV0sImZvcm1hdHRlciI6eyJpZCI6InRvcnJlbnRpbyIsImRlZmluaXRpb24iOnsibmFtZSI6IiIsImRlc2NyaXB0aW9uIjoiIn19LCJzb3J0Q3JpdGVyaWEiOnsiZ2xvYmFsIjpbXX19'
		)}
