from concurrent.futures import ThreadPoolExecutor
from threading import Thread
from caches import mdbl_cache
from caches.main_cache import cache_object
from modules import kodi_utils, settings
from modules.cache import check_databases
from modules.utils import get_datetime, jsondate_to_datetime, paginate_list, sort_for_article
from modules.session import session, HTTPAdapter, Retry

get_setting, set_setting, logger = kodi_utils.get_setting, kodi_utils.set_setting, kodi_utils.logger
EXPIRES_1_HOURS, EXPIRES_2_DAYS, MAX_LIST_ITEMS = 1, 48, 250_000
official_url = 'https://mdblist.com'
base_url = 'https://api.mdblist.com'
timeout = 10
retry = Retry(total=None, status=1, status_forcelist=(502, 503, 504), backoff_factor=1)
session.mount(base_url, HTTPAdapter(max_retries=retry))

def call_mdblist(path, params=None, json=None, method=None):
	if isinstance(path, dict): return call_mdblist(str(path.pop('path')), **path)
	params = params or {}
	headers = {}
	if not bool(get_setting('mdblist.refresh')): params.setdefault('apikey', get_setting('mdblist.token'))
	else: headers['Authorization'] = 'Bearer %s' % get_setting('mdblist.token')
	try:
		response = session.request(
			method or 'get',
			base_url + path,
			params=params,
			json=json,
			headers=headers,
			timeout=timeout
		)
		if 'json' in response.headers.get('Content-Type', ''):
			result = response.json()
		else: result = response.text
		if not response.ok: raise Exception(f"{response.reason}, {response.url}")
		if isinstance(result, list):
			result = {'items': result, 'pagination': {'has_more': response.headers.get('X-Has-More') == 'true'}}
			if (next := response.headers.get('X-Next-Cursor')): result['pagination']['next_cursor'] = next
		return result
	except Exception as e:
		logger('mdblist error', str(e))

def _get_mdbl_paginated_list(url):
	if isinstance(url, dict): url, params = url['path'], url.get('params')
	else: params = None
	params = params or {}
	params.setdefault('limit', 1000)
	items = {'movies': [], 'shows': [], 'episodes': [], 'items': []}
	for _ in range(MAX_LIST_ITEMS // params['limit']):
		try: result = call_mdblist(url, params=params)
		except: result = None
		if not isinstance(result, dict): break
		for key in items:
			if key in result and isinstance(result[key], list):
				items[key].extend(result[key])
		if not result['pagination']['has_more']: break
		params['cursor'] = result['pagination']['next_cursor']
	return items

def mdbl_refresh():
	try:
		created_at = __import__('time').time()
		data = {'grant_type': 'refresh_token'}
		data['refresh_token'] = get_setting('mdblist.refresh')
		data['client_id'] = get_setting('mdblist.client_id')
		url = 'https://api.mdblist.com/oauth/token/'
		response = session.request('post', url, data=data, timeout=timeout).json()
		expires = int(created_at) + int(response['expires_in'])
		token, refresh = response['access_token'], response['refresh_token']
		set_setting('mdblist.token', token)
		set_setting('mdblist.refresh', refresh)
		set_setting('mdblist.expires', str(expires))
		kodi_utils.sleep(500)
	except Exception as e: logger('mdbl_refresh error', str(e))

def mdbl_expires():
	if not get_setting('mdblist.refresh', ''): return
	from datetime import datetime, timezone
	interval = settings.trakt_sync_interval()[1]
	current = int(datetime.now(timezone.utc).timestamp())
	expires = int(get_setting('mdblist.expires', '0'))
	if interval + current >= expires: mdbl_refresh()

def mdbl_calendar_days(recently_aired, current_date):
	from datetime import timedelta
	if recently_aired: return (current_date - timedelta(days=7)).strftime('%Y-%m-%d'), '7'
	previous_days = int(get_setting('trakt.calendar_previous_days', '3'))
	future_days = int(get_setting('trakt.calendar_future_days', '7'))
	start = (current_date - timedelta(days=previous_days)).strftime('%Y-%m-%d')
	finish = (current_date + timedelta(days=future_days)).strftime('%Y-%m-%d')
	return start, finish

def mdblist_trending(mediatype, page_no):
	from modules.utils import chunks
	string = 'mdblist_trending_%s' % mediatype
	url = '%s/lists/official/%s/trending/json' % (official_url, mediatype)
	results = cache_object(session.request, string, ['get', url], EXPIRES_2_DAYS, json=True)
	results = list(chunks(results, 20))
	return results[page_no - 1], len(results)

def mdblist_streaming(mediatype, page_no):
	from modules.utils import chunks
	string = 'mdblist_streaming_%s' % mediatype
	url = '%s/lists/official/%s/streaming-charts/json' % (official_url, mediatype)
	results = cache_object(session.request, string, ['get', url], EXPIRES_2_DAYS, json=True)
	results = list(chunks(results, 20))
	return results[page_no - 1], len(results)

def mdbl_top_lists():
	string = 'mdbl_top_lists'
	url = '/lists/top'
	return cache_object(call_mdblist, string, url)['items']

def mdbl_search_lists(search_title):
	params = {'query': search_title}
	return call_mdblist('/lists/search', params=params)['items']

def mdblist_droplist(mediatype, page_no):
	def _process(dummy):
		hidden_data = _get_mdbl_paginated_list(url)
		if not hidden_data or not hidden_data.get('shows'): return []
		results = []
		for i in hidden_data['shows']:
			show_ids = i['show']['ids']
			tmdb_id = show_ids.get('tmdb')
			if not tmdb_id: continue
			results.append({'title': i['show']['title'], 'id': tmdb_id})
		return results
	string = 'mdbl_hidden_items_dropped'
	url = '/sync/dropped'
	data = mdbl_cache.cache_mdbl_object(_process, string, url)
	if page_no == 'all': return data
	original_list = sort_for_article(data, 'title', settings.ignore_articles())
	return original_list, 1

def mdbl_calendar_data(url):
	calendar_data = call_mdblist(url)
	if not calendar_data or not calendar_data.get('events'): return []
	seen = set()
	results = []
	for i in calendar_data['events']:
		try:
			if i['type'] != 'episode' or i['season_number'] <= 0: continue
			tmdb_id = i.get('show_tmdb') or i.get('show_id') or ''
			sort_title = '%s s%02d e%02d' % (i['title'], i['season_number'], i['episode_number'])
			if sort_title not in seen and not seen.add(sort_title): results.append({
				'first_aired': i['start'],
				'season': i['season_number'],
				'episode': i['episode_number'],
				'sort_title': sort_title,
				'id': tmdb_id
			})
		except: pass
	return results

def mdbl_get_my_calendar(recently_aired, current_date):
	start, finish = mdbl_calendar_days(recently_aired, current_date)
	string = 'mdbl_get_my_calendar_%s_%s' % (start, finish)
	url = {'path': '/calendar/events', 'params': {'limit': 1000, 'start': start, 'end': finish}}
	return mdbl_cache.cache_mdbl_object(mdbl_calendar_data, string, url)

def mdblist_collection(mediatype, page_no):
	original_list = mdbl_collection_watchlist_items('collection', mediatype)
	sort_key = settings.lists_sort_order('collection')
	if   sort_key == 2: original_list.sort(key=lambda k: k.get('year') or '', reverse=True)
	elif sort_key == 1: original_list.sort(key=lambda k: k['collected_at'], reverse=True)
	else: original_list = sort_for_article(original_list, 'title', settings.ignore_articles())
	if settings.paginate(): return paginate_list(original_list, page_no, settings.page_limit())
	return original_list, 1

def mdblist_watchlist(mediatype, page_no):
	def first_aired(item):
		if not item.get('release_date'): return False
		return jsondate_to_datetime(item['release_date']).astimezone().date() <= current_date
	original_list = mdbl_collection_watchlist_items('watchlist', mediatype)
	if not settings.show_unaired_watchlist():
		current_date = get_datetime()
		original_list = [i for i in original_list if first_aired(i)]
	sort_key = settings.lists_sort_order('watchlist', mediatype)
	if   sort_key == 2: original_list.sort(key=lambda k: k.get('release_date') or '', reverse=True)
	elif sort_key == 1: original_list.sort(key=lambda k: k['watchlist_at'], reverse=True)
	else: original_list = sort_for_article(original_list, 'title', settings.ignore_articles())
	if settings.paginate(): return paginate_list(original_list, page_no, settings.page_limit())
	return original_list, 1

def mdbl_collection_watchlist_items(list_type, mediatype):
	if list_type == 'collection': string, url = 'mdbl_collection', '/sync/collection'
	else: string, url = 'mdbl_watchlist', '/watchlist/items'
	results = mdbl_cache.cache_mdbl_object(_get_mdbl_paginated_list, string, url)
	results = results['movies' if mediatype in ('movie', 'movies') else 'shows']
	if list_type == 'collection':
		def _year(item):
			if isinstance(item.get('year'), int): return str(item['year'])
			return item.get('year')
		key = 'movie' if mediatype in ('movie', 'movies') else 'show'
		results = [
			{'collected_at': i['collected_at'],
			 'year': _year(i[key]),
			 'title': i[key]['title'],
			 'id': i[key]['ids']['tmdb'],
			 'imdb_id': i[key]['ids']['imdb']}
			for i in results
		] # only endpoint with nested media. no response to feature req to flatten.
	return results

def get_mdbl_list_contents(list_type, list_id):
	string = 'mdbl_list_contents_%s_%s' % (list_type, list_id)
	if list_type == 'external': path = '/external/lists/%s/items'
	else: path = '/lists/%s/items'
	url = {'path': path % list_id, 'params': {'unified': 'true'}}
	return mdbl_cache.cache_mdbl_object(_get_mdbl_paginated_list, string, url)['items']

def mdbl_get_lists(list_type):
	if list_type == 'external': key, string, url = 'items', 'mdbl_external', '/external/lists/user'
	elif list_type == 'liked_lists': key, string, url = 'lists', 'mdbl_liked_lists', '/lists/liked'
	else: key, string, url = 'items', 'mdbl_my_lists', '/lists/user'
	return mdbl_cache.cache_mdbl_object(call_mdblist, string, url)[key]

def add_to_collection(data):
	result = call_mdblist('/sync/collection', json=data, method='post')
	if result['updated']['movies'] + result['updated']['shows'] == 0: return kodi_utils.notify_failed()
	kodi_utils.notify_success()
	mdbl_sync_activities()
	return result

def remove_from_collection(data):
	result = call_mdblist('/sync/collection/remove', json=data, method='post')
	if result['removed']['movies'] + result['removed']['shows'] == 0: return kodi_utils.notify_failed()
	kodi_utils.notify_success()
	mdbl_sync_activities()
	kodi_utils.container_refresh()
	return result

def add_to_list(list_id, data):
	url = '/watchlist/items/add' if list_id == 'watchlist' else '/lists/%s/items/add' % list_id
	result = call_mdblist(url, json=data, method='post')
	if result['added']['movies'] + result['added']['shows'] == 0: return kodi_utils.notify_failed()
	kodi_utils.notify_success()
	mdbl_sync_activities()
	return result

def remove_from_list(list_id, data):
	url = '/watchlist/items/remove' if list_id == 'watchlist' else '/lists/%s/items/remove' % list_id
	result = call_mdblist(url, json=data, method='post')
	if result['removed']['movies'] + result['removed']['shows'] == 0: return kodi_utils.notify_failed()
	kodi_utils.notify_success()
	mdbl_sync_activities()
	kodi_utils.container_refresh()
	return result

def make_new_mdbl_list(params):
	from urllib.parse import unquote
	list_title = kodi_utils.dialog().input('POV')
	if not list_title: return
	list_name = unquote(list_title)
	data = {'name': list_name, 'private': False}
	result = call_mdblist('/lists/user/add', json=data, method='post')
	if result is None: return kodi_utils.notify_failed()
	mdbl_cache.clear_mdbl_list_data('my_lists')
	kodi_utils.notify_success()
	kodi_utils.container_refresh()

def delete_mdbl_list(params):
	if not kodi_utils.confirm_dialog(): return
	list_id = params['list_id']
	url = '/lists/%s' % list_id
	result = call_mdblist(url, method='delete')
	if result is None: return kodi_utils.notify_failed()
	mdbl_cache.clear_mdbl_list_data('my_lists')
	kodi_utils.notify_success()
	kodi_utils.container_refresh()

def mdbl_watched_unwatched(action, media, media_id, tvdb_id=0, season=None, episode=None, key='tmdb'):
	if action == 'mark_as_watched':
		url, result_key = '/sync/watched', 'updated'
		from datetime import datetime, timezone
		watched_at = datetime.now(timezone.utc).isoformat()
	else:
		url, result_key = '/sync/watched/remove', 'removed'
		watched_at = None
	try: media_id = int(media_id)
	except: pass
	if media == 'movies':
		success_key = 'movies'
		item = {'ids': {key: media_id}}
		if watched_at: item['watched_at'] = watched_at
		data = {'movies': [item]}
	else:
		success_key = 'episodes'
		if media == 'episode':
			seasons = [{'number': int(season), 'episodes': [{'number': int(episode)}]}]
			item = {'ids': {key: media_id}, 'seasons': seasons}
			if watched_at: item['watched_at'] = watched_at
		elif media == 'shows': item = {'ids': {key: media_id}}
		else: item = {'ids': {key: media_id}, 'seasons': [{'number': int(season)}]}#season
		data = {'shows': [item]}
	result = call_mdblist(url, json=data, method='post')
	success = result[result_key][success_key] > 0
	if not success:
		if media != 'movies' and tvdb_id != 0:
			return mdbl_watched_unwatched(action, media, tvdb_id, 0, season, episode, 'tvdb')
	return success

def mdbl_progress(action, media, media_id, percent, season=None, episode=None, resume_id=None, refresh=False):
	if action == 'clear_progress':
		data = {'id': resume_id}
		url = '/scrobble/clear'
	else:
		try: media_id = int(media_id)
		except: pass
		if media in ('movie', 'movies'): data = {'movie': {'ids': {'tmdb': media_id}}, 'progress': float(percent)}
		else: data = {'show': {'ids': {'tmdb': media_id}, 'season': {'number': int(season), 'episode': {'number': int(episode)}}}, 'progress': float(percent)}
		url = '/scrobble/pause'
	call_mdblist(url, json=data, method='post')
	if refresh: mdbl_sync_activities()

def hide_unhide_mdbl_items(action, mediatype, media_id, list_type):
	if action not in ('hide', 'unhide'):
		try:
			hidden_data = mdbl_get_hidden_items('dropped')
			action = 'unhide' if int(action) in hidden_data else 'hide'
		except: return kodi_utils.notify_error()
	mediatype = 'movies' if mediatype in ('movie', 'movies') else 'shows'
	key = 'tmdb' if mediatype == 'movies' else 'imdb'
	url = '/sync/dropped' if action == 'hide' else '/sync/dropped/remove'
	data = {mediatype: [{'ids': {key: media_id}}]}
	call_mdblist(url, json=data, method='post')
	mdbl_sync_activities()
	kodi_utils.container_refresh()

def mdbl_get_hidden_items(list_type):
	results = mdblist_droplist('shows', 'all')
	return [i['id'] for i in results]

def get_mdbl_movie_id(item, movie_external_id):
	if item.get('tmdb'): return item['tmdb']
	for k, v in (('imdb_id', 'imdb'),):
		try: return movie_external_id(k, item[v])['id']
		except: pass

def get_mdbl_tvshow_id(item, tvshow_external_id):
	if item.get('tmdb'): return item['tmdb']
	for k, v in (('imdb_id', 'imdb'), ('tvdb_id', 'tvdb')):
		try: return tvshow_external_id(k, item[v])['id']
		except: pass

def mdbl_indicators_movies(watched_info):
	items = watched_info['movies']
	if not items: return mdbl_cache.MDBLCache().set_bulk_movie_watched([])
	def _build_movie_row(item, tmdb_id):
		movie = item['movie']
		return ('movie', str(tmdb_id), '', '', item['last_watched_at'], movie['title'])
	insert_list, lookup_list = [], []
	for item in items:
		tmdb_id = item['movie']['ids'].get('tmdb')
		if tmdb_id: insert_list.append(_build_movie_row(item, tmdb_id))
		else: lookup_list.append(item)
	if lookup_list:
		from indexers.tmdb_api import movie_external_id
		def _process_lookup(item):
			tmdb_id = get_mdbl_movie_id(item['movie']['ids'], movie_external_id)
			return _build_movie_row(item, tmdb_id) if tmdb_id else None
		with ThreadPoolExecutor() as tpe: results = tpe.map(_process_lookup, lookup_list)
		insert_list.extend([i for i in results if i is not None])
	mdbl_cache.MDBLCache().set_bulk_movie_watched(insert_list)

def mdbl_indicators_tv(watched_info):
	items = watched_info['episodes']
	if not items: return mdbl_cache.MDBLCache().set_bulk_tvshow_watched([])
	def _build_episode_row(item, tmdb_id):
		episode_data = item['episode']
		show_data = episode_data['show']
		season, episode = episode_data['season'], episode_data['number']
		return ('episode', str(tmdb_id), season, episode, item['last_watched_at'], show_data['title'])
	insert_list, lookup_list = [], []
	for item in items:
		tmdb_id = item['episode']['show']['ids'].get('tmdb')
		if tmdb_id: insert_list.append(_build_episode_row(item, tmdb_id))
		else: lookup_list.append(item)
	if lookup_list:
		from indexers.tmdb_api import tvshow_external_id
		def _process_lookup(item):
			tmdb_id = get_mdbl_tvshow_id(item['episode']['show']['ids'], tvshow_external_id)
			return _build_episode_row(item, tmdb_id) if tmdb_id else None
		with ThreadPoolExecutor() as tpe: results = tpe.map(_process_lookup, lookup_list)
		insert_list.extend([i for i in results if i is not None])
	mdbl_cache.MDBLCache().set_bulk_tvshow_watched(insert_list)

def mdbl_progress_movies(progress_info):
	def _build_progress_row(item, tmdb_id):
		movie = item['movie']
		p_str = str(round(float(item['progress']), 1))
		return ('movie', str(tmdb_id), '', '', p_str, 0, item['paused_at'], item['id'], movie['title'])
	insert_list, lookup_list = [], []
	for item in progress_info:
		if item['type'] != 'movie' or float(item['progress']) <= 1: continue
		tmdb_id = item['movie']['ids'].get('tmdb')
		if tmdb_id: insert_list.append(_build_progress_row(item, tmdb_id))
		else: lookup_list.append(item)
	if lookup_list:
		from indexers.tmdb_api import movie_external_id
		def _process_lookup(item):
			tmdb_id = get_mdbl_movie_id(item['movie']['ids'], movie_external_id)
			return _build_progress_row(item, tmdb_id) if tmdb_id else None
		with ThreadPoolExecutor() as tpe: results = tpe.map(_process_lookup, lookup_list)
		insert_list.extend([i for i in results if i is not None])
	mdbl_cache.MDBLCache().set_bulk_movie_progress(insert_list)

def mdbl_progress_tv(progress_info):
	id_lookup_map, lookup_list = {}, {}
	progress_items, insert_list = [], []
	for item in progress_info:
		if item['type'] != 'episode' or float(item['progress']) <= 1: continue
		progress_items.append(item)
		show, slug = item['show'], item['show']['ids']['mdblist']
		if slug in id_lookup_map: continue
		tmdb_id = show['ids'].get('tmdb')
		if tmdb_id: id_lookup_map[slug] = tmdb_id
		else: lookup_list[slug] = show
	if lookup_list:
		from indexers.tmdb_api import tvshow_external_id
		def _process_lookup(show):
			tmdb_id = get_mdbl_tvshow_id(show['ids'], tvshow_external_id)
			return (show['ids']['mdblist'], tmdb_id) if tmdb_id else None
		with ThreadPoolExecutor() as tpe: results = tpe.map(_process_lookup, lookup_list.values())
		for res in results:
			if not res: continue
			slug, tmdb_id = res
			id_lookup_map[slug] = tmdb_id
	for item in progress_items:
		show = item['show']
		tmdb_id = id_lookup_map.get(show['ids']['mdblist'])
		if not tmdb_id: continue
		season, episode = item['episode']['season'], item['episode']['number']
		if season < 1: continue
		p_str = str(round(float(item['progress']), 1))
		insert_list.append(('episode', str(tmdb_id), season, episode, p_str, 0, item['paused_at'], item['id'], show['title']))
	mdbl_cache.MDBLCache().set_bulk_tvshow_progress(insert_list)

def mdbl_playback_progress():
	url = '/sync/playback'
	return call_mdblist(url)

def mdbl_get_activity():
	params = {'append_to_response': 'liked_lists'}
	url = '/sync/last_activities'
	return call_mdblist(url, params=params)

def mdbl_sync_activities_thread(*args, **kwargs):
	Thread(target=mdbl_sync_activities, args=args, kwargs=kwargs).start()

def mdbl_sync_activities(force_update=False, init_callback=None):
	def _compare(latest, cached):
		try: return (latest or '') > (cached or '')
		except: return True
	if not get_setting('mdblist_user', ''): return 'no account'
	if callable(init_callback): init_callback()
	elif init_callback is True: mdbl_expires()
	else: pass
	if force_update:
		check_databases()
		mdbl_cache.clear_all_mdbl_cache_data(refresh=False)
	mdbl_cache.clear_mdbl_calendar()
	latest = mdbl_get_activity()
	if not (isinstance(latest, dict) and 'journal_at' in latest):
		logger('mdblist error', str(latest))
		mdbl_cache.clear_all_mdbl_cache_data(refresh=False)
		return 'failed'
	cached = mdbl_cache.reset_activity(latest)
	success = 'not needed'
	# format: (timestamp_key, callback_args, callback_func)
	for key, args, func in (
		('collected_at',   ('collection',), mdbl_cache.clear_mdbl_collection_watchlist_data),
		('watchlisted_at', ('watchlist',),  mdbl_cache.clear_mdbl_collection_watchlist_data),
		('dropped_at',     ('dropped',),    mdbl_cache.clear_mdbl_hidden_data)
	):
		if _compare(latest[key], cached[key]):
			success = 'success'
			func(*args)
	for key, timestamp in {
		'my_lists': 'list_updated_at',
		'external': 'external_lists_updated_at',
		'liked_lists': 'liked_lists_updated_at'
	}.items():
		if _compare(latest[timestamp], cached[timestamp]):
			success = 'success'
			mdbl_cache.clear_mdbl_list_data(key)
			mdbl_cache.clear_mdbl_list_contents_data(key)
	refresh_movies_watched = _compare(latest['watched_at'], cached['watched_at'])
	refresh_episodes_watched = _compare(latest['episode_watched_at'], cached['episode_watched_at'])
	if refresh_movies_watched or refresh_episodes_watched:
		success = 'success'
		watched_info = _get_mdbl_paginated_list('/sync/watched')
		if refresh_movies_watched: mdbl_indicators_movies(watched_info)
		if refresh_episodes_watched: mdbl_indicators_tv(watched_info)
	refresh_movies_progress = _compare(latest['paused_at'], cached['paused_at'])
	refresh_episodes_progress = _compare(latest['episode_paused_at'], cached['episode_paused_at'])
	if refresh_movies_progress or refresh_episodes_progress:
		success = 'success'
		progress_info = mdbl_playback_progress()['items']
		if refresh_movies_progress: mdbl_progress_movies(progress_info)
		if refresh_episodes_progress: mdbl_progress_tv(progress_info)
	return success

