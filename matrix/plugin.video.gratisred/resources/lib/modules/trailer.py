# -*- coding: utf-8 -*-

import six
from six.moves.urllib_parse import quote_plus

from resources.lib.modules import client
from resources.lib.modules import control
#from resources.lib.modules import log_utils
from resources.lib.modules import tmdb_utils
from resources.lib.modules import trakt


try:
    #from infotagger.listitem import ListItemInfoTag
    from resources.lib.modules.listitem import ListItemInfoTag
except:
    pass


class source:
    def __init__(self):
        self.content = control.infoLabel('Container.Content')
        self.trailer_mode = control.setting('trailer.select') or '1'
        self.trailer_source = control.setting('trailer.source') or '5'
        self.trailer_autofallback = control.setting('trailer.autofallback') or 'true'
        self.trailer_specials = control.setting('trailer.specials') or 'false'
        self.trailers_tmdb = control.setting('trailers.tmdb') or 'true'
        self.trailers_youtube = control.setting('trailers.youtube') or 'true'
        self.trailers_imdb = control.setting('trailers.imdb') or 'true'
        self.trailers_trakt = control.setting('trailers.trakt') or 'true'
        self.youtube_lang = control.apiLanguage().get('youtube', 'en') or 'en'
        self.tmdb_lang = control.apiLanguage().get('tmdb', 'en') or 'en'
        # YouTube trailers use plugin.video.youtube when installed (no separate API key here).
        if control.condVisibility('System.HasAddon(plugin.video.youtube)'):
            self.youtube_key = control.addon('plugin.video.youtube').getSetting('youtube.api.key') or ''
        else:
            self.youtube_key = ''
        self.imdb_link = 'https://www.imdb.com/_json/video/'
        self.youtube_link = 'https://youtube.com'
        self.youtube_watch_link = self.youtube_link + '/watch?v='
        #self.youtube_plugin_url = 'plugin://plugin.video.youtube/?action=play_video&videoid=%s'
        self.youtube_plugin_url = 'plugin://plugin.video.youtube/play/?video_id='
        self.youtube_lang_link = '' if self.youtube_lang == 'en' else '&relevanceLanguage=%s' % self.youtube_lang
        if self.trailer_mode == '0':
            self.youtube_search_link = 'https://www.googleapis.com/youtube/search?part=id&type=video&maxResults=10&q=%s&key=%s%s' % ('%s', '%s', self.youtube_lang_link)
        else:
            self.youtube_search_link = 'https://www.googleapis.com/youtube/search?part=snippet&type=video&maxResults=10&q=%s&key=%s%s' % ('%s', '%s', self.youtube_lang_link)


    def youtube_trailers(self, name='', url='', tmdb='', imdb='', season='', episode=''):
        trailer_list = []
        try:
            # Requires plugin.video.youtube with a configured API key.
            if not self.youtube_key:
                return trailer_list
            if self.content not in ['tvshows', 'seasons', 'episodes']:
                name += ' %s' % control.infoLabel('ListItem.Year')
            elif self.content in ['seasons', 'episodes']:
                if season and episode:
                    name += ' %sx%02d' % (season, int(episode))
                elif season:
                    name += ' season %01d' % int(season)
            if self.content != 'episodes':
                name += ' trailer'
            query = quote_plus(name)
            url = self.youtube_search_link % (query, self.youtube_key)
            result = client.scrapePage(url, timeout='30').json()
            if (not result) or ('error' in result):
                return trailer_list
            results = result['items']
            if not results:
                return trailer_list
            for i in results:
                trailer_list.append({'source': 'YouTube', 'title': i.get('snippet', {}).get('title', ''), 'url': i.get('id', {}).get('videoId', ''), 'type': 'Trailer'})
            return trailer_list
        except:
            #log_utils.log('youtube_trailers', 1)
            return trailer_list


    def trakt_trailers(self, name='', url='', tmdb='', imdb='', season='', episode=''):
        trailer_list = []
        try:
            if not imdb or imdb == '0':
                return trailer_list
            if self.content not in ['tvshows', 'seasons', 'episodes']:
                results = trakt.getMovieSummary(imdb, full=True)
                if not results:
                    year = control.infoLabel('ListItem.Year')
                    try:
                        results = trakt.SearchMovie(name, year, full=True)
                        if results[0]['movie']['title'].lower() != name.lower() or int(results[0]['movie']['year']) != int(year):
                            raise Exception()
                        results = results[0].get('movie', {})
                    except:
                        results = {}
            else:
                results = trakt.getTVShowSummary(imdb, full=True)
                if not results:
                    year = control.infoLabel('ListItem.Year')
                    try:
                        results = trakt.SearchTVShow(name, year, full=True)
                        if results[0]['show']['title'].lower() != name.lower() or int(results[0]['show']['year']) != int(year):
                            raise Exception()
                        results = results[0].get('show', {})
                    except:
                        results = {}
            if not results:
                return trailer_list
            else:
                trailer_list.append({'source': 'Trakt', 'title': name, 'url': results.get('trailer', ''), 'type': 'Trailer'})
            return trailer_list
        except:
            #log_utils.log('trakt_trailers', 1)
            return trailer_list


    def imdb_trailers(self, name='', url='', tmdb='', imdb='', season='', episode=''):
        trailer_list = []
        try:
            if not imdb or imdb == '0':
                return trailer_list
            link = self.imdb_link + imdb
            items = client.scrapePage(link, timeout='30').json()
            listItems = items['playlists'][imdb]['listItems']
            videoMetadata = items['videoMetadata']
            for item in listItems:
                try:
                    videoId = item['videoId']
                    metadata = videoMetadata[videoId]
                    title = metadata['title']
                    related_to = metadata.get('primaryConst') or imdb
                    if not related_to == imdb:
                        continue
                    videoUrl = [i['videoUrl'] for i in metadata['encodings'] if i['definition'] in ['1080p', '720p', '480p', '360p', 'SD']]
                    if not videoUrl:
                        continue
                    videoType = 'Trailer' if 'trailer' in title.lower() else 'N/A'
                    trailer_list.append({'source': 'IMDb', 'title': title, 'url': videoUrl[0], 'type': videoType})
                except:
                    pass
            return trailer_list
        except:
            #log_utils.log('imdb_trailers', 1)
            return trailer_list


    def tmdb_trailers(self, name='', url='', tmdb='', imdb='', season='', episode=''):
        trailer_list = []
        try:
            if not tmdb or tmdb == '0':
                return trailer_list
            if self.content == 'tvshows':
                items = tmdb_utils.get_tvshow_trailers(tmdb)
            elif self.content == 'seasons':
                items = tmdb_utils.get_season_trailers(tmdb, season)
            elif self.content == 'episodes':
                items = tmdb_utils.get_episode_trailers(tmdb, season, episode)
            else:
                items = tmdb_utils.get_movie_trailers(tmdb)
            if not items:
                if episode != '':
                    items = tmdb_utils.get_season_trailers(tmdb, season)
            if not items:
                if season != '':
                    items = tmdb_utils.get_tvshow_trailers(tmdb)
            if not items:
                return trailer_list
            items = [r for r in items if r.get('site') == 'YouTube']
            results = [x for x in items if x.get('iso_639_1') == self.tmdb_lang]
            if not self.tmdb_lang == 'en':
                results += [x for x in items if x.get('iso_639_1') == 'en']
            results += [x for x in items if x.get('iso_639_1') not in set([self.tmdb_lang, 'en'])]
            if not results:
                return trailer_list
            for i in results:
                trailer_list.append({'source': 'TMDb', 'title': i.get('name', ''), 'url': i.get('key', ''), 'type': i.get('type', 'N/A')})
            return trailer_list
        except:
            #log_utils.log('tmdb_trailers', 1)
            return trailer_list


    def _anthology_lookup(self, tmdb, imdb, season, episode):
        """A later Simkl season is its own TMDb show. Season 1 and any other title stay as they are."""
        try:
            if season in (None, '', 'None'):
                return tmdb, imdb, season, episode
            from resources.lib.modules import simkl as simkl_mod
            show = simkl_mod.anthology_season_show(tmdb, season)
            if not show:
                return tmdb, imdb, season, episode
            tmdb = show.get('tmdb') or tmdb
            case_imdb = str(show.get('imdb') or '')
            if case_imdb.startswith('tt') and case_imdb != 'tt0000000':
                imdb = case_imdb
            # These split shows are season 1 on TMDb.
            return tmdb, imdb, '1', episode
        except Exception:
            return tmdb, imdb, season, episode

    def get(self, name='', url='', tmdb='', imdb='', season='', episode='', windowedtrailer=0):
        try:
            trailers_list = []
            lookup_tmdb, lookup_imdb, lookup_season, lookup_episode = self._anthology_lookup(tmdb, imdb, season, episode)
            # Mapping of single-source selections to their fetcher method.
            single_source_map = {
                '0': self.tmdb_trailers,
                '1': self.youtube_trailers,
                '2': self.imdb_trailers,
                '3': self.trakt_trailers,
            }
            # Smart cascade order: TMDb -> IMDb -> Trakt -> YouTube.
            # YouTube is intentionally last since it requires a user-supplied API key.
            smart_cascade = [
                self.tmdb_trailers,
                self.imdb_trailers,
                self.trakt_trailers,
                self.youtube_trailers,
            ]

            def _fetch(fetcher):
                if fetcher is self.youtube_trailers:
                    return fetcher(name, url, tmdb, imdb, season, episode) or []
                return fetcher(name, url, lookup_tmdb, lookup_imdb, lookup_season, lookup_episode) or []

            if self.trailer_source == '5':
                # Smart (Auto-Cascade): try each source until one returns results.
                for fetcher in smart_cascade:
                    trailers_list = _fetch(fetcher)
                    if trailers_list:
                        break
            elif self.trailer_source in single_source_map:
                fetcher = single_source_map[self.trailer_source]
                trailers_list = _fetch(fetcher)
                # Auto-fallback: if the chosen source yields nothing, walk the Smart cascade
                # skipping the already-tried source.
                if not trailers_list and self.trailer_autofallback == 'true':
                    for fetcher in smart_cascade:
                        if fetcher is single_source_map[self.trailer_source]:
                            continue
                        trailers_list = _fetch(fetcher)
                        if trailers_list:
                            break
            else:
                # Multi: aggregate results from every enabled source.
                if self.trailers_tmdb == 'true':
                    trailers_list += _fetch(self.tmdb_trailers)
                if self.trailers_youtube == 'true':
                    trailers_list += _fetch(self.youtube_trailers)
                if self.trailers_imdb == 'true':
                    trailers_list += _fetch(self.imdb_trailers)
                if self.trailers_trakt == 'true':
                    trailers_list += _fetch(self.trakt_trailers)
            control.idle()
            item = self.select_items(trailers_list)
            control.idle()
            return self.item_play(item, windowedtrailer)
        except:
            #log_utils.log('get', 1)
            return


    def select_items(self, results):
        try:
            if not results:
                return
            if self.trailer_specials == 'true':
                results = [i for i in results if i.get('type') == 'Trailer'] + [i for i in results if i.get('type') != 'Trailer']
            else:
                results = [i for i in results if i.get('type') == 'Trailer']
            if self.trailer_mode == '1':
                items = ['%s | %s (%s)' % (i.get('source', ''), i.get('title', ''), i.get('type', 'N/A')) for i in results]
                select = control.selectDialog(items, 'Trailers')
                if select == -1:
                    return 'canceled'
                return results[select]
            # Auto Play: first result that resolves to a playable URL.
            for i in results:
                resolved = self.worker(i.get('url'))
                if resolved:
                    item = dict(i)
                    item['url'] = resolved
                    return item
            return
        except:
            #log_utils.log('select_items', 1)
            return


    def item_play(self, result, windowedtrailer):
        try:
            control.idle()
            if not result:
                control.abort_plugin_resolve()
                return control.infoDialog('No trailer available')
            elif result == 'canceled':
                control.abort_plugin_resolve()
                return
            if isinstance(result, six.string_types):
                result = {'title': '', 'url': result}
            title = result.get('title', '')
            if not title:
                title = control.infoLabel('ListItem.Title')
            url = result.get('url', '')
            if not url:
                control.abort_plugin_resolve()
                return control.infoDialog('No trailer available')
            if not url.startswith(self.youtube_plugin_url):
                url = self.worker(url)
            if not url:
                control.abort_plugin_resolve()
                return control.infoDialog('No trailer available')
            item = control.item(label=title, path=url)
            item.setProperty('IsPlayable', 'true')
            info_tag = ListItemInfoTag(item, 'video')
            info_tag.set_info({'title': title})
            handle = control.plugin_handle()
            # Context-menu RunPlugin is invoked with handle -1. setResolvedUrl
            # is a no-op there, so start playback ourselves. PlayMedia of the
            # listitem trailer property still has a real handle.
            if handle > 0:
                control.resolve(handle, True, item)
                control.mark_resolve_sent()
            elif windowedtrailer == 1:
                control.player.play(url, item, True)
            else:
                control.execute('PlayMedia("%s")' % url.replace('"', ''))
            if windowedtrailer == 1:
                control.sleep(1000)
                while control.player.isPlayingVideo():
                    control.sleep(1000)
                control.execute('Dialog.Close(%s, true)' % control.getCurrentDialogId)
        except:
            #log_utils.log('item_play', 1)
            return


    def worker(self, url):
        try:
            if not url:
                return
            url = url.replace('http://', 'https://')
            url = url.replace('www.youtube.com', 'youtube.com')
            url = url.replace('youtu.be/', 'youtube.com/watch?v=')
            if url.startswith(self.youtube_plugin_url):
                return url
            if url.startswith(self.youtube_link) or not url.startswith('http'):
                url = self.resolve(url)
                if not url:
                    return
            return url
        except:
            #log_utils.log('worker', 1)
            return


    def resolve(self, url):
        try:
            if url.startswith(self.youtube_plugin_url):
                return url
            if 'v=' in url:
                video_id = url.split('v=')[-1].split('&')[0].split('/')[0]
            else:
                video_id = url.split('/')[-1].split('?')[0].split('&')[0]
            if not video_id:
                return
            return self.youtube_plugin_url + video_id
        except:
            #log_utils.log('resolve', 1)
            return


