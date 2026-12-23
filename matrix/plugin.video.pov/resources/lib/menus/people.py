from indexers.tmdb_api import tmdb_gender_dict, tmdb_image_base, tmdb_people_info
from modules import kodi_utils, settings
# from modules.kodi_utils import logger

KODI_VERSION = kodi_utils.get_kodi_version()
ls, build_url, make_listitem = kodi_utils.local_string, kodi_utils.build_url, kodi_utils.make_listitem
fanart_empty = kodi_utils.get_addoninfo('fanart')
poster_empty = kodi_utils.media_path('people.png')
gender_dict = tmdb_gender_dict()

def popular_people():
	from menus.images import Images
	Images().run({'mode': 'popular_people_image_results', 'page_no': 1})

def person_data_dialog(params):
	from urllib.parse import unquote
	from windows import open_window
	query = unquote(params['query']) if 'query' in params else None
	kwargs = {i: params.get(i) for i in ('actor_id', 'actor_name', 'actor_image')}
	open_window(('windows.people', 'People'), 'people.xml', query=query, **kwargs)

def person_search(query):
	try: results = tmdb_people_info(query)
	except: results = []
	actors = People()
	for i, item in enumerate(results, 1):
		actors.build_person_content(i, item)
	handle = int(kodi_utils.argv1())
	kodi_utils.add_items(handle, actors.items)
	kodi_utils.set_category(handle, query)
	kodi_utils.set_content(handle, 'actors')
	kodi_utils.end_directory(handle)

class People:
	def __init__(self):
		self.items = []
		self.append = self.items.append
		self.image_resolution = settings.get_resolution()

	def build_person_content(self, position, media_obj):
		try:
			name, gender, known_for_list = media_obj['name'], gender_dict[media_obj['gender']], media_obj['known_for']
			if media_obj['name'] != media_obj['original_name']: name += ' - %s' % media_obj['original_name']
			name += ' (%s)' % (gender or 'Person')
			plot = '[CR]'.join(t for i in known_for_list if (t := i.get('title') or i.get('name')))
			fanart = (tmdb_image_base % (self.image_resolution['fanart'], i['backdrop_path']) for i in known_for_list if i['backdrop_path'])
			fanart = next(fanart, fanart_empty)
			poster = (tmdb_image_base % (self.image_resolution['poster'], i['poster_path']) for i in known_for_list if i['poster_path'])
			poster = next(poster, poster_empty)
			icon = tmdb_image_base % (self.image_resolution['poster'], media_obj['profile_path']) if media_obj['profile_path'] else poster
			url_params = build_url({'mode': 'person_data_dialog', 'actor_id': media_obj['id'], 'actor_name': media_obj['name'], 'actor_image': icon})
			listitem = make_listitem()
			listitem.setProperties({'pov_sort_order': str(position)})
			listitem.setLabel(name)
			listitem.setArt({'icon': icon, 'poster': icon, 'thumb': icon, 'fanart': fanart, 'banner': icon})
			listitem.setInfo('video', {'plot': plot}) if KODI_VERSION < 20 else listitem.getVideoInfoTag().setPlot(plot)
			self.append((url_params, listitem, False))
		except: pass

