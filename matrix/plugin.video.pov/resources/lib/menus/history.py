from datetime import timedelta
from urllib.parse import quote, unquote
from caches.main_cache import MainCache
from modules import kodi_utils, settings
# from modules.kodi_utils import logger

ls, build_url, make_listitem = kodi_utils.local_string, kodi_utils.build_url, kodi_utils.make_listitem
search_icon = kodi_utils.media_path('search_history.png')
default_icon = kodi_utils.media_path('search.png')
remove_str, search_str, hist_str, clear_str = ls(32698), ls(32450), ls(32486), ls(32699)
new_search_str, nextpage_str = '[B]%s %s...[/B]' % ('New'.upper(), search_str.upper()), ls(32799)
mode_dict, query_dict = {
	'multi': ('multi_search', {'mode': 'get_search_term', 'search_type': 'multi'}),
	'movie': ('movie_queries', {'mode': 'get_search_term', 'search_type': 'movie'}),
	'tvshow': ('tvshow_queries', {'mode': 'get_search_term', 'search_type': 'tvshow'}),
	'people': ('people_queries', {'mode': 'get_search_term', 'search_type': 'people'}),
	'tmdb_collections': ('tmdb_collections_queries', {'mode': 'get_search_term', 'search_type': 'tmdb_collections', 'mediatype': 'movie'}),
	'easynews_video': ('easynews_video_queries', {'mode': 'get_search_term', 'search_type': 'easynews_video'})
}, {
	'multi': ('multi_search', {'mode': 'build_multi_search'}),
	'movie': ('movie_queries', {'mode': 'build_movie_list', 'action': 'tmdb_movies_search'}),
	'tvshow': ('tvshow_queries', {'mode': 'build_tvshow_list', 'action': 'tmdb_tv_search'}),
	'people': ('people_queries', {'mode': 'person_search'}),
	'tmdb_collections': ('tmdb_collections_queries', {'mode': 'build_movie_list', 'action': 'tmdb_movies_search_collections'}),
	'easynews_video': ('easynews_video_queries', {'mode': 'easynews.search_easynews'})
}

def search_history(params):
	def _builder():
		for query in contents:
			try:
				cm = []
				url_params['query'] = query
				display = '[B]%s:[/B] [I]%s[/I]' % (hist_str.upper(), query)
				url = build_url(url_params)
				cm.append(('[B]%s[/B]' % remove_str, 'RunPlugin(%s)' % build_url({'mode': 'remove_from_history', 'setting_id': setting_id, 'query': query})))
				cm.append(('[B]%s[/B]' % clear_str, 'RunPlugin(%s)' % build_url({'mode': 'clear_search_history', 'setting_id': setting_id, 'query': query})))
				listitem = make_listitem()
				listitem.setLabel(display)
				listitem.setArt({'icon': search_icon, 'poster': search_icon, 'thumb': search_icon, 'fanart': fanart, 'banner': search_icon})
				listitem.addContextMenuItems(cm)
				yield (url, listitem, False)
			except: pass
	handle, fanart = int(kodi_utils.argv1()), settings.addon_fanart()
	setting_id, action_dict = mode_dict[params['action']]
	url_params = dict(action_dict)
	kodi_utils.add_dir(handle, action_dict, new_search_str, iconImage=default_icon, isFolder=False)
	contents = MainCache().get(setting_id)
	if contents: kodi_utils.add_items(handle, list(_builder()))
	kodi_utils.set_category(handle, params.get('name'))
	kodi_utils.set_content(handle, '')
	kodi_utils.end_directory(handle)
	kodi_utils.set_view_mode('view.main', '')

def get_search_term(params):
	kodi_utils.close_all_dialog()
	params_query = params.get('query', '')
	search_type = params.get('search_type', '')
	if search_type not in query_dict: return kodi_utils.notify_error()
	string, url_params = query_dict[search_type]
	query = params_query or kodi_utils.dialog().input('POV')
	if not query.strip(): return
	query = unquote(query)
	add_to_search_history(query, string)
	url_params['query'] = query
	if kodi_utils.external_browse():
		return kodi_utils.execute_builtin('ActivateWindow(Videos,%s,return)' % kodi_utils.build_url(url_params))
	return kodi_utils.execute_builtin('Container.Update(%s)' % kodi_utils.build_url(url_params))

def add_to_search_history(search_name, search_list):
	try:
		result = []
		maincache = MainCache()
		cache = maincache.get(search_list)
		if cache: result = cache
		if search_name in result: result.remove(search_name)
		result.insert(0, search_name)
		result = result[:50]
		maincache.set(search_list, result, expiration=timedelta(days=365))
	except: pass

def remove_from_search_history(params):
	try:
		maincache = MainCache()
		result = maincache.get(params['setting_id'])
		result.remove(params.get('query'))
		maincache.set(params['setting_id'], result, expiration=timedelta(days=365))
		kodi_utils.notify_success()
		kodi_utils.container_refresh()
	except: pass

def clear_search_history(params):
	try:
		MainCache().delete(params['setting_id'])
		kodi_utils.notify_success()
		kodi_utils.container_refresh()
	except: pass

def build_multi_search(params):
	from concurrent.futures import ThreadPoolExecutor
	from indexers.tmdb_api import tmdb_multi_search
	from menus.movies import Movies
	from menus.tvshows import TVShows
	from menus.people import People
	handle, is_widget = int(kodi_utils.argv1()), kodi_utils.external_browse()
	max_threads = int(kodi_utils.get_setting('max_threads', '10'))
	mode = 'build_multi_search'
	query, page = params['query'], int(params.get('new_page', '1'))
	results = tmdb_multi_search(quote(query), page)
	process_list, total_pages = results['results'], results['total_pages']
	with ThreadPoolExecutor(max_threads) as tpe:
		movies, tvshows, actors = Movies({}), TVShows({}), People()
		media_groups = {'movies': movies, 'tvshows': tvshows, 'actors': actors}
		for idx, media_obj in enumerate(process_list, 1):
			if media_obj['media_type'] == 'movie':
				tpe.submit(movies.build_movie_content, idx, media_obj)
			elif media_obj['media_type'] == 'tv':
				tpe.submit(tvshows.build_tvshow_content, idx, media_obj)
			elif media_obj['media_type'] == 'person':
				actors.build_person_content(idx, media_obj)
	items = [x for i in media_groups.values() for x in i.items]
	items.sort(key=lambda k: int(k[1].getProperty('pov_sort_order')))
	content = max(media_groups.items(), key=lambda k: len(k[1].items))[0] if items else 'files'
	kodi_utils.add_items(handle, items)
	if total_pages > page:
		kodi_utils.add_dir(handle, {'mode': mode, 'query': query, 'new_page': page + 1}, nextpage_str)
	kodi_utils.set_category(handle, query)
	kodi_utils.set_content(handle, content)
	kodi_utils.end_directory(handle, False if is_widget else None)
	kodi_utils.set_view_mode('view.%s' % content, content, is_widget)

