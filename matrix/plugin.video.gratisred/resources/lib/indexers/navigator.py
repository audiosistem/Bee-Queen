# -*- coding: utf-8 -*-

import os
import sys

from resources.lib.modules import control
from resources.lib.modules import simkl
from resources.lib.modules import trakt
from resources.lib.modules import tmdb_utils
from resources.lib.modules import log_utils
from six.moves.urllib_parse import quote_plus

try:
    #from infotagger.listitem import ListItemInfoTag
    from resources.lib.modules.listitem import ListItemInfoTag
except:
    pass

sysaddon = sys.argv[0]
syshandle = int(sys.argv[1])
#control.moderator()


def _trakt_credentials():
    return trakt.getTraktCredentialsInfo()


def _trakt_indicators():
    return trakt.getTraktIndicatorsInfo()


def _simkl_credentials():
    return simkl.getSimklCredentialsInfo()


def _wetrakr_credentials():
    try:
        from resources.lib.modules import wetrakr
        return wetrakr.getWeTrakrCredentialsInfo()
    except Exception:
        return False


def _simkl_auth_v2():
    return simkl.getSimklAuthV2()


def _simkl_indicators():
    return simkl.getSimklIndicatorsInfo()


def _tmdb_credentials():
    return tmdb_utils.getTMDbCredentialsInfo()


def _mdblist_credentials():
    try:
        from resources.lib.modules import mdblist
        return mdblist.getMdblistCredentialsInfo()
    except Exception:
        return False


class navigator:
    def root(self):
        # Persistent 'What's New' entry — visible until the user opens/dismisses it.
        try:
            from resources.lib.modules import changelog_notice
            if changelog_notice.has_pending_notice():
                self.addDirectoryItem('[COLOR gold][B]What\'s New[/B] (Click to View Changelog)[/COLOR]',
                                      'show_changelog', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
                self.addDirectoryItem('[COLOR grey][I]Dismiss "What\'s New" banner[/I][/COLOR]',
                                      'dismiss_changelog', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        except Exception:
            pass
        self.addDirectoryItem('Movies', 'movies_menu', 'movies.png', 'DefaultMovies.png')
        self.addDirectoryItem('TV Shows', 'tvshows_menu', 'tvshows.png', 'DefaultTVShows.png')
        #if (_trakt_indicators() == True and not control.setting('episode.widget.alt') == '0') or (_trakt_indicators() == False and not control.setting('episode.widget') == '0'):
            #self.addDirectoryItem(self.episode_widget(), 'episode_widget', 'latest-episodes.png', 'DefaultRecentlyAddedEpisodes.png')
        #if not control.setting('lists.widget') == '0':
        self.addDirectoryItem('My Stuff', 'mylists_menu', 'mymovies.png', 'DefaultSets.png')
        #self.addDirectoryItem('More Stuff', 'moreplugs_menu', 'tools.png', 'DefaultSets.png')
        self.addDirectoryItem('Tools', 'tools_menu', 'tools.png', 'DefaultAddonProgram.png')
        if not control.setting('dev.widget') == 'false':
            self.addDirectoryItem('Developer Tools', 'devtools_menu', 'tools.png', 'DefaultAddonProgram.png')
        self.endDirectory(cached=False)


    #def episode_widget(self):
        #widgetChoice = 'Episodes (Widget) [I]- %s[/I]'
        #if _trakt_indicators() == True:
            #setting = control.setting('episode.widget.alt')
        #else:
            #setting = control.setting('episode.widget')
        #if setting == '1':
            #return widgetChoice % 'TVmaze Calendar'
        #elif setting == '2':
            #return widgetChoice % 'Trakt Progress'
        #elif setting == '3':
            #return widgetChoice % 'Trakt Episodes'
        #else:
            #return 'Disabled'


    #def moreplugs(self):
        #self.addDirectoryItem('Sky Channels', 'sky_channels_menu', 'channels.png', 'DefaultSets.png')
        #self.addDirectoryItem('TVpassport Channels', 'tvpassport_menu', 'channels.png', 'DefaultSets.png')
        #self.addDirectoryItem('Flixed Channels', 'flixed_menu', 'channels.png', 'DefaultSets.png')
        #self.addDirectoryItem('GdrivePlayer', 'gdriveplayer.root', 'channels.png', 'DefaultSets.png')
        #self.addDirectoryItem('WatchOnline (Dedicated Sites)', 'watchonline_menu', 'channels.png', 'DefaultSets.png')
        #if not control.condVisibility('System.HasAddon(plugin.video.json_iptv)'):
        #    self.addDirectoryItem('Install Json IPTV', 'installAddon&id=plugin.video.json_iptv', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        #else:
        #    self.addDirectoryItem('Open Json IPTV', 'plugin://plugin.video.json_iptv/?action=open_root', 'most-popular.png', 'DefaultAddonProgram.png', isAction=False)
        #self.endDirectory()


    def movies(self):
        self.addDirectoryItem('Explore Simkl', 'movies_simkl_menu', 'simkl.png', 'DefaultMovies.png')
        self.addDirectoryItem('Explore TMDb', 'movies_tmdb_menu', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Explore Trakt', 'movies_trakt_menu', 'trakt.png', 'DefaultMovies.png')
        self.addDirectoryItem('Explore WeTrakr', 'movies_wetrakr_menu', 'wetrakr.png', 'DefaultMovies.png')
        self.addDirectoryItem('TV Passport Channels', 'tvpassport_menu', 'channels.png', 'DefaultSets.png')
        self.addDirectoryItem('Search Tools', 'search_movies_menu', 'search.png', 'DefaultFolder.png')
        self.endDirectory()


    def tvshows(self):
        self.addDirectoryItem('Explore Simkl', 'tvshows_simkl_menu', 'simkl.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Explore TMDb', 'tvshows_tmdb_menu', 'tmdb.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Explore Trakt', 'tvshows_trakt_menu', 'trakt.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Explore TVmaze', 'tvshows_tvmaze_menu', 'networks.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Explore WeTrakr', 'tvshows_wetrakr_menu', 'wetrakr.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Search Tools', 'search_tvshows_menu', 'search.png', 'DefaultFolder.png')
        self.endDirectory()


    def movieTMDb(self):
        self.addDirectoryItem('In Theatres', 'movies&url=tmdb_in_theatres', 'latest-movies.png', 'DefaultMovies.png')
        self.addDirectoryItem('Now Playing', 'movies&url=tmdb_now_playing', 'in-theaters.png', 'DefaultMovies.png')
        self.addDirectoryItem('Popular', 'movies&url=tmdb_popular', 'most-popular.png', 'DefaultMovies.png')
        self.addDirectoryItem('Top Rated', 'movies&url=tmdb_toprated', 'highly-rated.png', 'DefaultMovies.png')
        self.addDirectoryItem('Upcoming', 'movies&url=tmdb_upcoming', 'highly-rated.png', 'DefaultMovies.png')
        self.addDirectoryItem('Trending Daily', 'movies&url=tmdb_trending_day', 'highly-rated.png', 'DefaultMovies.png')
        self.addDirectoryItem('Trending Weekly', 'movies&url=tmdb_trending_week', 'highly-rated.png', 'DefaultMovies.png')
        self.addDirectoryItem('Featured', 'movies&url=tmdb_featured', 'featured.png', 'DefaultMovies.png')
        self.addDirectoryItem('Premiere', 'movies&url=tmdb_premiere', 'latest-movies.png', 'DefaultMovies.png')
        self.addDirectoryItem('Views', 'movies&url=tmdb_views', 'most-voted.png', 'DefaultMovies.png')
        self.addDirectoryItem('Years', 'movies_tmdb_years', 'years.png', 'DefaultMovies.png')
        self.addDirectoryItem('Decades', 'movies_tmdb_decades', 'years.png', 'DefaultMovies.png')
        self.addDirectoryItem('Genres', 'movies_tmdb_genres', 'genres.png', 'DefaultMovies.png')
        self.addDirectoryItem('Languages', 'movies_tmdb_languages', 'languages.png', 'DefaultMovies.png')
        self.addDirectoryItem('Certifications', 'movies_tmdb_certifications', 'certificates.png', 'DefaultMovies.png')
        self.addDirectoryItem('Popular Companies', 'movies_tmdb_popular_companies', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Popular Keywords', 'movies_tmdb_popular_keywords', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Popular People', 'movies_tmdb_popular_people', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections', 'movies_tmdb_collections_menu', 'tmdb.png', 'DefaultVideoPlaylists.png')
        self.addDirectoryItem('Movie Lists', 'movies_tmdb_userlists_menu', 'tmdb.png', 'DefaultVideoPlaylists.png')
        self.endDirectory()


    def tvTMDb(self):
        self.addDirectoryItem('Airing Today', 'tvshows&url=tmdb_airing', 'airing-today.png', 'DefaultTVShows.png')
        self.addDirectoryItem('On The Air', 'tvshows&url=tmdb_active', 'returning-tvshows.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Popular', 'tvshows&url=tmdb_popular', 'most-popular.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Top Rated', 'tvshows&url=tmdb_toprated', 'highly-rated.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Trending Daily', 'tvshows&url=tmdb_trending_day', 'highly-rated.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Trending Weekly', 'tvshows&url=tmdb_trending_week', 'highly-rated.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Featured', 'tvshows&url=tmdb_featured', 'featured.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Premiere', 'tvshows&url=tmdb_premiere', 'new-tvshows.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Views', 'tvshows&url=tmdb_views', 'most-voted.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Years', 'tvshows_tmdb_years', 'years.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Decades', 'tvshows_tmdb_decades', 'years.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Networks', 'tvshows_tmdb_networks', 'networks.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Genres', 'tvshows_tmdb_genres', 'genres.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Languages', 'tvshows_tmdb_languages', 'languages.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Popular Companies', 'tvshows_tmdb_popular_companies', 'tmdb.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Popular Keywords', 'tvshows_tmdb_popular_keywords', 'tmdb.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Popular People', 'tvshows_tmdb_popular_people', 'tmdb.png', 'DefaultTVShows.png')
        #self.addDirectoryItem('Collections', 'tvshows_tmdb_collections_menu', 'tmdb.png', 'DefaultVideoPlaylists.png')
        self.addDirectoryItem('TV Show Lists', 'tvshows_tmdb_userlists_menu', 'tmdb.png', 'DefaultVideoPlaylists.png')
        self.endDirectory()


    def movieTrakt(self):
        self.addDirectoryItem('Most Popular', 'movies&url=trakt_popular', 'most-popular.png', 'DefaultMovies.png')
        self.addDirectoryItem('Featured', 'movies&url=trakt_featured', 'featured.png', 'DefaultMovies.png')
        self.addDirectoryItem('Box Office', 'movies&url=trakt_boxoffice', 'box-office.png', 'DefaultMovies.png')
        self.addDirectoryItem('Trending', 'movies&url=trakt_trending', 'people-watching.png', 'DefaultMovies.png')
        self.addDirectoryItem('Anticipated', 'movies&url=trakt_anticipated', 'latest-movies.png', 'DefaultMovies.png')
        self.addDirectoryItem('Movie Mosts', 'movies_trakt_moviemosts', 'trakt.png', 'DefaultMovies.png')
        self.endDirectory()


    def movieSimkl(self):
        # Attribution: Simkl trending CDN requires "Simkl" in the section title.
        self.addDirectoryItem('Simkl Trending Today', 'movies&url=simkl_trending_today', 'simkl.png', 'DefaultMovies.png')
        self.addDirectoryItem('Simkl Trending This Week', 'movies&url=simkl_trending_week', 'simkl.png', 'DefaultMovies.png')
        self.addDirectoryItem('Simkl Trending This Month', 'movies&url=simkl_trending_month', 'simkl.png', 'DefaultMovies.png')
        self.endDirectory()


    def tvTrakt(self):
        self.addDirectoryItem('Most Popular', 'tvshows&url=trakt_popular', 'most-popular.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Featured', 'tvshows&url=trakt_featured', 'featured.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Trending', 'tvshows&url=trakt_trending', 'people-watching.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Anticipated', 'tvshows&url=trakt_anticipated', 'new-tvshows.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Premiere', 'tvshows&url=trakt_premieres', 'new-tvshows.png', 'DefaultTVShows.png')
        self.addDirectoryItem('TV Show Mosts', 'tvshows_trakt_showmosts', 'trakt.png', 'DefaultTVShows.png')
        self.endDirectory()


    def tvSimkl(self):
        self.addDirectoryItem('Simkl Trending Today', 'tvshows&url=simkl_trending_today', 'simkl.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Simkl Trending This Week', 'tvshows&url=simkl_trending_week', 'simkl.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Simkl Trending This Month', 'tvshows&url=simkl_trending_month', 'simkl.png', 'DefaultTVShows.png')
        self.endDirectory()


    def movieWeTrakr(self):
        self.addDirectoryItem('Trending', 'movies&url=wetrakr_trending', 'wetrakr.png', 'DefaultMovies.png')
        self.addDirectoryItem('Popular', 'movies&url=wetrakr_popular', 'wetrakr.png', 'DefaultMovies.png')
        self.addDirectoryItem('Top Rated', 'movies&url=wetrakr_toprated', 'wetrakr.png', 'DefaultMovies.png')
        self.addDirectoryItem('Public Lists', 'wetrakr_public_lists_menu&media=movies', 'wetrakr.png', 'DefaultVideoPlaylists.png')
        self.endDirectory()


    def tvWeTrakr(self):
        self.addDirectoryItem('Trending', 'tvshows&url=wetrakr_trending', 'wetrakr.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Popular', 'tvshows&url=wetrakr_popular', 'wetrakr.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Top Rated', 'tvshows&url=wetrakr_toprated', 'wetrakr.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Public Lists', 'wetrakr_public_lists_menu&media=tvshows', 'wetrakr.png', 'DefaultVideoPlaylists.png')
        self.endDirectory()


    def wetrakrPublicListsMenu(self, media='movies'):
        media = 'tvshows' if str(media or '') == 'tvshows' else 'movies'
        self.addDirectoryItem('Trending', 'wetrakr_public_lists&kind=trending&media=%s' % media, 'wetrakr.png', 'DefaultVideoPlaylists.png')
        self.addDirectoryItem('Latest', 'wetrakr_public_lists&kind=latest&media=%s' % media, 'wetrakr.png', 'DefaultVideoPlaylists.png')
        self.endDirectory()


    def tmdbMovieCollections(self):
        self.addDirectoryItem('Collections List: All', 'movies_tmdb_collections&url=all', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Alphabetical', 'movies_tmdb_collections_alphabetical_menu', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Genres', 'movies_tmdb_collections_genres_menu', 'tmdb.png', 'DefaultMovies.png')
        self.endDirectory()


    def tmdbMovieCollectionsAlphabetical(self):
        self.addDirectoryItem('Collections List: 1 (#-Am)', 'movies_tmdb_collections&url=page1', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 2 (Am-Be)', 'movies_tmdb_collections&url=page2', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 3 (Be-Ch)', 'movies_tmdb_collections&url=page3', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 4 (Ch-De)', 'movies_tmdb_collections&url=page4', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 5 (De-Es)', 'movies_tmdb_collections&url=page5', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 6 (Es-Gi)', 'movies_tmdb_collections&url=page6', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 7 (Gl-Ho)', 'movies_tmdb_collections&url=page7', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 8 (Ho-Ki)', 'movies_tmdb_collections&url=page8', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 9 (Ki-Ma)', 'movies_tmdb_collections&url=page9', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 10 (Mc-Ni)', 'movies_tmdb_collections&url=page10', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 11 (Ni-Ps)', 'movies_tmdb_collections&url=page11', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 12 (Pu-Se)', 'movies_tmdb_collections&url=page12', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 13 (Se-St)', 'movies_tmdb_collections&url=page13', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 14 (St-Th)', 'movies_tmdb_collections&url=page14', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 15 (Th-Th)', 'movies_tmdb_collections&url=page15', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 16 (Th-Th)', 'movies_tmdb_collections&url=page16', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 17 (Th-Un)', 'movies_tmdb_collections&url=page17', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: 18 (Un-Zu)', 'movies_tmdb_collections&url=page18', 'tmdb.png', 'DefaultMovies.png')
        self.endDirectory()


    def tmdbMovieCollectionsGenres(self):
        self.addDirectoryItem('Collections List: Action', 'movies_tmdb_collections_genres&url=Action', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Adventure', 'movies_tmdb_collections_genres&url=Adventure', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Animation', 'movies_tmdb_collections_genres&url=Animation', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Comedy', 'movies_tmdb_collections_genres&url=Comedy', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Crime', 'movies_tmdb_collections_genres&url=Crime', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Documentary', 'movies_tmdb_collections_genres&url=Documentary', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Drama', 'movies_tmdb_collections_genres&url=Drama', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Family', 'movies_tmdb_collections_genres&url=Family', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Fantasy', 'movies_tmdb_collections_genres&url=Fantasy', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: History', 'movies_tmdb_collections_genres&url=History', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Horror', 'movies_tmdb_collections_genres&url=Horror', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Music', 'movies_tmdb_collections_genres&url=Music', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Mystery', 'movies_tmdb_collections_genres&url=Mystery', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Romance', 'movies_tmdb_collections_genres&url=Romance', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Science Fiction', 'movies_tmdb_collections_genres&url=Science Fiction', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: TV Movie', 'movies_tmdb_collections_genres&url=TV Movie', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Thriller', 'movies_tmdb_collections_genres&url=Thriller', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: War', 'movies_tmdb_collections_genres&url=War', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections List: Western', 'movies_tmdb_collections_genres&url=Western', 'tmdb.png', 'DefaultMovies.png')
        self.endDirectory()


    def tmdbMovieLists(self):
        self.addDirectoryItem('Actor Collections', 'movies_tmdb_userlists&url=tmdbActorCollections', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('DC vs Marvel', 'movies_tmdb_userlists&url=tmdbDCvsMarvel', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Holidays', 'movies_tmdb_userlists&url=tmdbHolidays', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Assortment of Lists', 'movies_tmdb_userlists&url=tmdbAssortment', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections', 'movies_tmdb_userlists&url=tmdbCollections', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections Dupes', 'movies_tmdb_userlists&url=tmdbCollectionsDupes', 'tmdb.png', 'DefaultMovies.png')
        self.addDirectoryItem('Jew Movies', 'movies&url=tmdb_jewmovies', 'tmdb.png', 'DefaultMovies.png')
        self.endDirectory()


    def tmdbShowLists(self):
        self.addDirectoryItem('TV Show Lists', 'tvshows_tmdb_userlists', 'tmdb.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Hulu Originals', 'tvshows&url=tmdb_huluorig', 'tmdb.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Netflix Originals', 'tvshows&url=tmdb_netflixorig', 'tmdb.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Amazon Originals', 'tvshows&url=tmdb_amazonorig', 'tmdb.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Jew Top 250 TV Shows', 'tvshows&url=tmdb_jew250tv', 'tmdb.png', 'DefaultTVShows.png')
        self.endDirectory()


    def movieMosts(self):
        self.addDirectoryItem('Most Played This Week', 'movies&url=trakt_played1', 'most-popular.png', 'DefaultMovies.png')
        self.addDirectoryItem('Most Played This Month', 'movies&url=trakt_played2', 'most-popular.png', 'DefaultMovies.png')
        self.addDirectoryItem('Most Played This Year', 'movies&url=trakt_played3', 'most-popular.png', 'DefaultMovies.png')
        self.addDirectoryItem('Most Played All Time', 'movies&url=trakt_played4', 'most-popular.png', 'DefaultMovies.png')
        self.addDirectoryItem('Most Collected This Week', 'movies&url=trakt_collected1', 'most-popular.png', 'DefaultMovies.png')
        self.addDirectoryItem('Most Collected This Month', 'movies&url=trakt_collected2', 'most-popular.png', 'DefaultMovies.png')
        self.addDirectoryItem('Most Collected This Year', 'movies&url=trakt_collected3', 'most-popular.png', 'DefaultMovies.png')
        self.addDirectoryItem('Most Collected All Time', 'movies&url=trakt_collected4', 'most-popular.png', 'DefaultMovies.png')
        self.addDirectoryItem('Most Watched This Week', 'movies&url=trakt_watched1', 'most-popular.png', 'DefaultMovies.png')
        self.addDirectoryItem('Most Watched This Month', 'movies&url=trakt_watched2', 'most-popular.png', 'DefaultMovies.png')
        self.addDirectoryItem('Most Watched This Year', 'movies&url=trakt_watched3', 'most-popular.png', 'DefaultMovies.png')
        self.addDirectoryItem('Most Watched All Time', 'movies&url=trakt_watched4', 'most-popular.png', 'DefaultMovies.png')
        self.endDirectory()


    def showMosts(self):
        self.addDirectoryItem('Most Played This Week', 'tvshows&url=trakt_played1', 'most-popular.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Most Played This Month', 'tvshows&url=trakt_played2', 'most-popular.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Most Played This Year', 'tvshows&url=trakt_played3', 'most-popular.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Most Played All Time', 'tvshows&url=trakt_played4', 'most-popular.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Most Collected This Week', 'tvshows&url=trakt_collected1', 'most-popular.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Most Collected This Month', 'tvshows&url=trakt_collected2', 'most-popular.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Most Collected This Year', 'tvshows&url=trakt_collected3', 'most-popular.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Most Collected All Time', 'tvshows&url=trakt_collected4', 'most-popular.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Most Watched This Week', 'tvshows&url=trakt_watched1', 'most-popular.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Most Watched This Month', 'tvshows&url=trakt_watched2', 'most-popular.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Most Watched This Year', 'tvshows&url=trakt_watched3', 'most-popular.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Most Watched All Time', 'tvshows&url=trakt_watched4', 'most-popular.png', 'DefaultTVShows.png')
        self.endDirectory()


    def tvTVmaze(self):
        # Rebuilt for 1.0.2 - all entries now hit api.tvmaze.com (no
        # more HTML scraping) and most are brand new.
        self.addDirectoryItem('Most Popular Shows',          'tvshows&url=tvmaze_popular',           'most-popular.png',     'DefaultTVShows.png')
        self.addDirectoryItem('Premiering Today (US TV)',    'calendar&url=tvmaze_premieres_today',  'new-tvshows.png',      'DefaultRecentlyAddedEpisodes.png')
        self.addDirectoryItem('Streaming Today',             'calendar&url=tvmaze_streaming_today',  'latest-episodes.png',  'DefaultRecentlyAddedEpisodes.png')
        self.addDirectoryItem('New Episodes (US TV)',        'calendar&url=tvmaze_added',            'latest-episodes.png',  'DefaultRecentlyAddedEpisodes.png')
        self.addDirectoryItem('TV Calendar (last 30 days)',  'calendars',                            'calendar.png',         'DefaultRecentlyAddedEpisodes.png')
        self.addDirectoryItem('Recently Updated Shows',      'tvshows_tvmaze_updates_menu',          'latest-movies.png',    'DefaultTVShows.png')
        self.addDirectoryItem('Networks',                    'tvshows_tvmaze_networks',              'networks.png',         'DefaultTVShows.png')
        self.addDirectoryItem('Web Channels',                'tvshows_tvmaze_webchannels',           'networks.png',         'DefaultTVShows.png')
        self.addDirectoryItem('Genres',                      'tvshows_tvmaze_genres',                'genres.png',           'DefaultTVShows.png')
        self.addDirectoryItem('Countries',                   'tvshows_tvmaze_countries',             'languages.png',        'DefaultTVShows.png')
        self.endDirectory()


    def tvTVmazeUpdates(self):
        self.addDirectoryItem('Updated in the last day',   'tvshows&url=tvmaze_updates_day',   'latest-movies.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Updated in the last week',  'tvshows&url=tvmaze_updates_week',  'latest-movies.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Updated in the last month', 'tvshows&url=tvmaze_updates_month', 'latest-movies.png', 'DefaultTVShows.png')
        self.endDirectory()


    def mylists(self):
        if _mdblist_credentials():
            self.addDirectoryItem('My MDBList', 'my_mdblist_menu', 'mdblist.png', 'DefaultSets.png')
        if _simkl_credentials():
            self.addDirectoryItem('My Simkl', 'my_simkl_menu', 'simkl.png', 'DefaultSets.png')
        if _tmdb_credentials():
            self.addDirectoryItem('My TMDb', 'my_tmdb_menu', 'tmdb.png', 'DefaultSets.png')
        if _trakt_credentials():
            self.addDirectoryItem('My Trakt', 'my_trakt_menu', 'trakt.png', 'DefaultSets.png')
        if _wetrakr_credentials():
            self.addDirectoryItem('My WeTrakr', 'my_wetrakr_menu', 'wetrakr.png', 'DefaultSets.png')
        self.addDirectoryItem('My Favorites', 'favoritesNavigator', 'most-popular.png', 'DefaultFolder.png')
        self.addDirectoryItem('My Library', 'library_menu', 'mymovies.png', 'DefaultAddonProgram.png')
        self.addDirectoryItem('My Downloads', 'download_menu', 'downloads.png', 'DefaultFolder.png')
        self.endDirectory()


    def mymdblist(self):
        if not _mdblist_credentials():
            self.addDirectoryItem('Authorise MDBList (QR Code)', 'auth_mdblist', 'mdblist.png', 'DefaultAddonProgram.png', isFolder=False)
            self.endDirectory()
            return
        self.addDirectoryItem('My MDBList Movies', 'my_mdblist_movies_menu', 'mymovies.png', 'DefaultMovies.png')
        self.addDirectoryItem('My MDBList TV Shows', 'my_mdblist_tvshows_menu', 'mytvshows.png', 'DefaultTVShows.png')
        self.addDirectoryItem('My Lists', 'my_mdblist_lists&kind=user', 'mdblist.png', 'DefaultVideoPlaylists.png')
        self.addDirectoryItem('Liked Lists', 'my_mdblist_lists&kind=liked', 'mdblist.png', 'DefaultVideoPlaylists.png')
        self.addDirectoryItem('Popular MDBLists', 'my_mdblist_lists&kind=top', 'mdblist.png', 'DefaultVideoPlaylists.png')
        self.addDirectoryItem('Curated MDBLists', 'my_mdblist_lists&kind=curated', 'mdblist.png', 'DefaultVideoPlaylists.png')
        self.addDirectoryItem('Official MDBLists', 'my_mdblist_lists&kind=official', 'mdblist.png', 'DefaultVideoPlaylists.png')
        self.addDirectoryItem('Refresh MDBList Cache', 'refresh_mdblist_cache', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.endDirectory()


    def mymdblistmovies(self):
        if not _mdblist_credentials():
            self.addDirectoryItem('Authorise MDBList (QR Code)', 'auth_mdblist', 'mdblist.png', 'DefaultAddonProgram.png', isFolder=False)
        else:
            sort = lambda shelf: ('Set Sort Order', 'mdblist_list_sort&media=movies&status=%s' % shelf)
            lib = lambda url: ('Add to Library', 'movies_to_library&url=%s' % url)
            self.addDirectoryItem('Watchlist', 'movies&url=mdblist_watchlist', 'mymovies.png', 'DefaultMovies.png', context=[
                sort('watchlist'), lib('mdblist_watchlist')])
            self.addDirectoryItem('Library', 'movies&url=mdblist_collection', 'mymovies.png', 'DefaultMovies.png', context=[
                sort('collection'), lib('mdblist_collection')])
            self.addDirectoryItem('In Progress', 'movies&url=mdblist_ondeck', 'people-watching.png', 'DefaultMovies.png', context=[
                lib('mdblist_ondeck')])
            self.addDirectoryItem('Watched', 'movies&url=mdblist_watched', 'mymovies.png', 'DefaultMovies.png', context=[
                sort('watched'), lib('mdblist_watched')])
        self.endDirectory()


    def mymdblisttvshows(self):
        if not _mdblist_credentials():
            self.addDirectoryItem('Authorise MDBList (QR Code)', 'auth_mdblist', 'mdblist.png', 'DefaultAddonProgram.png', isFolder=False)
        else:
            sort = lambda shelf: ('Set Sort Order', 'mdblist_list_sort&media=tvshows&status=%s' % shelf)
            lib = lambda url: ('Add to Library', 'tvshows_to_library&url=%s' % url)
            self.addDirectoryItem('Watchlist', 'tvshows&url=mdblist_watchlist', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('watchlist'), lib('mdblist_watchlist')])
            self.addDirectoryItem('Library', 'tvshows&url=mdblist_collection', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('collection'), lib('mdblist_collection')])
            self.addDirectoryItem('Upcoming Episodes', 'calendar&url=mdblist_mycalendar', 'calendar.png', 'DefaultRecentlyAddedEpisodes.png')
            self.addDirectoryItem('Continue Watching', 'calendar&url=mdblist_progress', 'people-watching.png', 'DefaultRecentlyAddedEpisodes.png')
            self.addDirectoryItem('In Progress Episodes', 'calendar&url=mdblist_ondeck', 'latest-episodes.png', 'DefaultTVShows.png')
            self.addDirectoryItem('Watched', 'tvshows&url=mdblist_watched', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('watched'), lib('mdblist_watched')])
            self.addDirectoryItem('Dropped', 'tvshows&url=mdblist_dropped', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('dropped'), lib('mdblist_dropped')])
        self.endDirectory()


    def mytrakt(self):
        if not _trakt_credentials():
            self.addDirectoryItem('Authorise Trakt (QR Code)', 'auth_trakt', 'trakt.png', 'DefaultAddonProgram.png', isFolder=False)
            self.endDirectory()
            return
        self.addDirectoryItem('My Trakt Movies', 'my_trakt_movies_menu', 'mymovies.png', 'DefaultMovies.png')
        self.addDirectoryItem('My Trakt TV Shows', 'my_trakt_tvshows_menu', 'mytvshows.png', 'DefaultTVShows.png')
        self.addDirectoryItem('My Lists', 'my_trakt_lists&kind=user', 'trakt.png', 'DefaultVideoPlaylists.png')
        self.addDirectoryItem('Liked Lists', 'my_trakt_lists&kind=liked', 'trakt.png', 'DefaultVideoPlaylists.png')
        self.addDirectoryItem('Collaborations', 'my_trakt_lists&kind=collaborations', 'trakt.png', 'DefaultVideoPlaylists.png')
        # "Refresh Trakt Cache" - manual override for the short-TTL cache
        # (see modules/trakt_cache.py). ``isFolder=False`` — action, not navigation.
        self.addDirectoryItem('Refresh Trakt Cache', 'refresh_trakt_cache', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.endDirectory()


    def mysimkl(self):
        if not _simkl_credentials():
            self.addDirectoryItem('Authorise Simkl (QR Code)', 'auth_simkl', 'simkl.png', 'DefaultAddonProgram.png', isFolder=False)
            self.endDirectory()
            return
        self.addDirectoryItem('My Simkl Movies', 'my_simkl_movies_menu', 'mymovies.png', 'DefaultMovies.png')
        self.addDirectoryItem('My Simkl TV Shows', 'my_simkl_tvshows_menu', 'mytvshows.png', 'DefaultTVShows.png')
        if _simkl_auth_v2():
            simkl.refresh_simkl_account_plan()
        if simkl.simkl_custom_lists_allowed():
            self.addDirectoryItem('Lists', 'my_simkl_lists_menu', 'userlists.png', 'DefaultVideoPlaylists.png')
            self.addDirectoryItem('Followed Lists', 'my_simkl_lists_menu&group=followed', 'userlists.png', 'DefaultVideoPlaylists.png')
            self.addDirectoryItem('Collaborations', 'my_simkl_lists_menu&group=collaborator', 'userlists.png', 'DefaultVideoPlaylists.png')
        self.addDirectoryItem('Refresh Simkl Cache', 'refresh_simkl_cache', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.endDirectory()


    def mysimkllists(self, group='owner'):
        if not _simkl_credentials():
            self.addDirectoryItem('Authorise Simkl (QR Code)', 'auth_simkl', 'simkl.png', 'DefaultAddonProgram.png', isFolder=False)
            self.endDirectory()
            return
        if not _simkl_auth_v2():
            control.infoDialog('Simkl custom lists need AUTH V2. Revoke and Authorise again.', sound=True)
            self.endDirectory()
            return
        payload = simkl.simkl_get_custom_lists()
        if payload.get('premium_only'):
            control.infoDialog(
                (payload['premium_only'].get('message') or 'Simkl PRO/VIP required for custom lists.'),
                sound=True)
            self.endDirectory()
            return
        lists = payload.get('lists') or []
        group = str(group or 'owner').lower()
        if group == 'followed':
            lists = [item for item in lists if simkl.simkl_list_group(item) == 'followed']
            empty = 'No followed Simkl lists found.'
        elif group == 'collaborator':
            lists = [item for item in lists if simkl.simkl_list_group(item) == 'collaborator']
            empty = 'No Simkl collaborations found.'
        else:
            lists = [item for item in lists if simkl.simkl_list_group(item) in ('owner', 'collection')]
            empty = 'No Simkl custom lists found.'
        if not lists:
            control.infoDialog(empty, sound=True)
            self.endDirectory()
            return
        for item in lists:
            try:
                list_id = item.get('id')
                if list_id in (None, '', 0, '0'):
                    continue
                name = item.get('name') or 'Untitled'
                counts = item.get('counts') or {}
                item_count = counts.get('items', 0)
                display = '%s [I](x%s)[/I]' % (name, item_count)
                media = simkl.custom_list_media(item)
                url = 'simkl_custom_%s' % list_id
                from resources.lib.modules import shelf_sort
                shelf = shelf_sort.personal_shelf_key(list_id)
                sort_label = quote_plus(str(name))
                sort_movies = ('Set Sort Order', 'simkl_list_sort&media=movies&status=%s&label=%s' % (shelf, sort_label))
                sort_shows = ('Set Sort Order', 'simkl_list_sort&media=tvshows&status=%s&label=%s' % (shelf, sort_label))
                quoted = quote_plus(url)
                movie_lib = ('Add to Library', 'movies_to_library&url=%s' % quoted)
                show_lib = ('Add to Library', 'tvshows_to_library&url=%s' % quoted)
                if media == 'movies':
                    self.addDirectoryItem(display, 'movies&url=%s' % url, 'mymovies.png', 'DefaultMovies.png', context=[sort_movies, movie_lib])
                elif media in ('shows', 'anime'):
                    self.addDirectoryItem(display, 'tvshows&url=%s' % url, 'mytvshows.png', 'DefaultTVShows.png', context=[sort_shows, show_lib])
            except Exception:
                pass
        self.endDirectory()


    def mysimkllist(self, list_id, list_name=None, list_media=None):
        if not _simkl_auth_v2():
            control.infoDialog('Simkl custom lists need AUTH V2. Revoke and Authorise again.', sound=True)
            self.endDirectory()
            return
        url = 'simkl_custom_%s' % list_id
        media = str(list_media or '').lower()
        from resources.lib.modules import shelf_sort
        shelf = shelf_sort.personal_shelf_key(list_id)
        sort_label = quote_plus(str(list_name or 'List'))
        sort_movies = ('Set Sort Order', 'simkl_list_sort&media=movies&status=%s&label=%s' % (shelf, sort_label))
        sort_shows = ('Set Sort Order', 'simkl_list_sort&media=tvshows&status=%s&label=%s' % (shelf, sort_label))
        quoted = quote_plus(url)
        movie_lib = ('Add to Library', 'movies_to_library&url=%s' % quoted)
        show_lib = ('Add to Library', 'tvshows_to_library&url=%s' % quoted)
        if media in ('movie', 'movies'):
            self.addDirectoryItem('Movies', 'movies&url=%s' % url, 'mymovies.png', 'DefaultMovies.png', context=[sort_movies, movie_lib])
            self.endDirectory()
            return
        if media in ('show', 'shows', 'tv', 'anime'):
            label = 'Anime' if media == 'anime' else 'TV Shows'
            self.addDirectoryItem(label, 'tvshows&url=%s' % url, 'mytvshows.png', 'DefaultTVShows.png', context=[sort_shows, show_lib])
            self.endDirectory()
            return
        self.endDirectory()


    def mysimklmovies(self):
        if not _simkl_credentials():
            self.addDirectoryItem('Authorise Simkl (QR Code)', 'auth_simkl', 'simkl.png', 'DefaultAddonProgram.png', isFolder=False)
        else:
            sort = lambda status: ('Set Sort Order', 'simkl_list_sort&media=movies&status=%s' % status)
            lib = lambda url: ('Add to Library', 'movies_to_library&url=%s' % url)
            self.addDirectoryItem('Plan to Watch', 'movies&url=simkl_plantowatch', 'mymovies.png', 'DefaultMovies.png', context=[
                sort('plantowatch'), lib('simkl_plantowatch')])
            self.addDirectoryItem('In Progress', 'movies&url=simkl_ondeck', 'people-watching.png', 'DefaultMovies.png', context=[
                lib('simkl_ondeck')])
            self.addDirectoryItem('Completed', 'movies&url=simkl_completed', 'mymovies.png', 'DefaultMovies.png', context=[
                sort('completed'), lib('simkl_completed')])
            self.addDirectoryItem('Dropped', 'movies&url=simkl_dropped', 'mymovies.png', 'DefaultMovies.png', context=[
                sort('dropped'), lib('simkl_dropped')])
        self.endDirectory()


    def mysimkltvshows(self):
        if not _simkl_credentials():
            self.addDirectoryItem('Authorise Simkl (QR Code)', 'auth_simkl', 'simkl.png', 'DefaultAddonProgram.png', isFolder=False)
        else:
            sort = lambda status: ('Set Sort Order', 'simkl_list_sort&media=tvshows&status=%s' % status)
            lib = lambda url: ('Add to Library', 'tvshows_to_library&url=%s' % url)
            self.addDirectoryItem('Plan to Watch', 'tvshows&url=simkl_plantowatch', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('plantowatch'), lib('simkl_plantowatch')])
            self.addDirectoryItem('Watching', 'tvshows&url=simkl_watching', 'people-watching.png', 'DefaultTVShows.png', context=[
                sort('watching'), lib('simkl_watching')])
            self.addDirectoryItem('Upcoming Episodes', 'calendar&url=simkl_mycalendar', 'calendar.png', 'DefaultRecentlyAddedEpisodes.png')
            self.addDirectoryItem('Continue Watching', 'calendar&url=simkl_progress', 'people-watching.png', 'DefaultRecentlyAddedEpisodes.png')
            self.addDirectoryItem('In Progress Episodes', 'calendar&url=simkl_ondeck', 'latest-episodes.png', 'DefaultTVShows.png')
            self.addDirectoryItem('Completed', 'tvshows&url=simkl_completed', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('completed'), lib('simkl_completed')])
            self.addDirectoryItem('On Hold', 'tvshows&url=simkl_hold', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('hold'), lib('simkl_hold')])
            self.addDirectoryItem('Dropped', 'tvshows&url=simkl_dropped', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('dropped'), lib('simkl_dropped')])
        self.endDirectory()


    def mytraktmovies(self):
        if not _trakt_credentials():
            self.addDirectoryItem('Authorise Trakt (QR Code)', 'auth_trakt', 'trakt.png', 'DefaultAddonProgram.png', isFolder=False)
            self.endDirectory()
            return
        sort = lambda shelf: ('Set Sort Order', 'trakt_list_sort&media=movies&status=%s' % shelf)
        lib = lambda url: ('Add to Library', 'movies_to_library&url=%s' % url)
        self.addDirectoryItem('Library', 'movies&url=trakt_collection', 'mymovies.png', 'DefaultMovies.png', context=[
            sort('collection'), lib('trakt_collection')])
        self.addDirectoryItem('Watchlist', 'movies&url=trakt_watchlist', 'mymovies.png', 'DefaultMovies.png', context=[
            sort('watchlist'), lib('trakt_watchlist')])
        self.addDirectoryItem('Favorites', 'movies&url=trakt_favorites', 'mymovies.png', 'DefaultMovies.png', context=[
            sort('favorites'), lib('trakt_favorites')])
        self.addDirectoryItem('In Progress', 'movies&url=trakt_ondeck', 'people-watching.png', 'DefaultMovies.png', context=[
            lib('trakt_ondeck')])
        self.addDirectoryItem('History', 'movies&url=trakt_history', 'latest-movies.png', 'DefaultMovies.png')
        self.addDirectoryItem('Watched', 'movies&url=trakt_watchedlist', 'mymovies.png', 'DefaultMovies.png', context=[
            lib('trakt_watchedlist')])
        self.endDirectory()


    def mytrakttvshows(self):
        if not _trakt_credentials():
            self.addDirectoryItem('Authorise Trakt (QR Code)', 'auth_trakt', 'trakt.png', 'DefaultAddonProgram.png', isFolder=False)
            self.endDirectory()
            return
        sort = lambda shelf: ('Set Sort Order', 'trakt_list_sort&media=tvshows&status=%s' % shelf)
        lib = lambda url: ('Add to Library', 'tvshows_to_library&url=%s' % url)
        self.addDirectoryItem('Library', 'tvshows&url=trakt_collection', 'mytvshows.png', 'DefaultTVShows.png', context=[
            sort('collection'), lib('trakt_collection')])
        self.addDirectoryItem('Watchlist', 'tvshows&url=trakt_watchlist', 'mytvshows.png', 'DefaultTVShows.png', context=[
            sort('watchlist'), lib('trakt_watchlist')])
        self.addDirectoryItem('Favorites', 'tvshows&url=trakt_favorites', 'mytvshows.png', 'DefaultTVShows.png', context=[
            sort('favorites'), lib('trakt_favorites')])
        self.addDirectoryItem('Upcoming Episodes', 'calendar&url=trakt_mycalendar', 'calendar.png', 'DefaultRecentlyAddedEpisodes.png')
        self.addDirectoryItem('Continue Watching', 'calendar&url=trakt_progress', 'people-watching.png', 'DefaultRecentlyAddedEpisodes.png')
        self.addDirectoryItem('In Progress Episodes', 'calendar&url=trakt_ondeck', 'latest-episodes.png', 'DefaultTVShows.png')
        self.addDirectoryItem('History', 'calendar&url=trakt_history', 'latest-episodes.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Watched', 'tvshows&url=trakt_watchedlist', 'mytvshows.png', 'DefaultTVShows.png', context=[
            lib('trakt_watchedlist')])
        self.endDirectory()


    def mywetrakr(self):
        if not _wetrakr_credentials():
            self.addDirectoryItem('Authorise WeTrakr (QR Code)', 'auth_wetrakr', 'wetrakr.png', 'DefaultAddonProgram.png', isFolder=False)
            self.endDirectory()
            return
        self.addDirectoryItem('My WeTrakr Movies', 'my_wetrakr_movies_menu', 'mymovies.png', 'DefaultMovies.png')
        self.addDirectoryItem('My WeTrakr TV Shows', 'my_wetrakr_tvshows_menu', 'mytvshows.png', 'DefaultTVShows.png')
        self.addDirectoryItem('My Lists', 'my_wetrakr_lists', 'wetrakr.png', 'DefaultVideoPlaylists.png')
        self.addDirectoryItem('Liked Lists', 'my_wetrakr_lists&kind=liked', 'wetrakr.png', 'DefaultVideoPlaylists.png')
        self.addDirectoryItem('Followed Lists', 'my_wetrakr_lists&kind=followed', 'wetrakr.png', 'DefaultVideoPlaylists.png')
        self.addDirectoryItem('Refresh WeTrakr Cache', 'refresh_wetrakr_cache', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.endDirectory()


    def mywetrakrmovies(self):
        if not _wetrakr_credentials():
            self.addDirectoryItem('Authorise WeTrakr (QR Code)', 'auth_wetrakr', 'wetrakr.png', 'DefaultAddonProgram.png', isFolder=False)
        else:
            sort = lambda shelf: ('Set Sort Order', 'wetrakr_list_sort&media=movies&status=%s' % shelf)
            lib = lambda url: ('Add to Library', 'movies_to_library&url=%s' % url)
            self.addDirectoryItem('Plan to Watch', 'movies&url=wetrakr_plantowatch', 'mymovies.png', 'DefaultMovies.png', context=[
                sort('plantowatch'), lib('wetrakr_plantowatch')])
            self.addDirectoryItem('Library', 'movies&url=wetrakr_library', 'mymovies.png', 'DefaultMovies.png', context=[
                sort('library'), lib('wetrakr_library')])
            self.addDirectoryItem('Playing', 'movies&url=wetrakr_playing', 'people-watching.png', 'DefaultMovies.png', context=[
                lib('wetrakr_playing')])
            self.addDirectoryItem('Watched', 'movies&url=wetrakr_watched', 'mymovies.png', 'DefaultMovies.png', context=[
                sort('watched'), lib('wetrakr_watched')])
            self.addDirectoryItem('Dropped', 'movies&url=wetrakr_dropped', 'mymovies.png', 'DefaultMovies.png', context=[
                sort('dropped'), lib('wetrakr_dropped')])
            self.addDirectoryItem('Favorites', 'movies&url=wetrakr_favorites', 'mymovies.png', 'DefaultMovies.png', context=[
                sort('favorites'), lib('wetrakr_favorites')])
            self.addDirectoryItem('Rated', 'movies&url=wetrakr_rated', 'mymovies.png', 'DefaultMovies.png', context=[
                sort('rated'), lib('wetrakr_rated')])
        self.endDirectory()


    def mywetrakrtvshows(self):
        if not _wetrakr_credentials():
            self.addDirectoryItem('Authorise WeTrakr (QR Code)', 'auth_wetrakr', 'wetrakr.png', 'DefaultAddonProgram.png', isFolder=False)
        else:
            sort = lambda shelf: ('Set Sort Order', 'wetrakr_list_sort&media=tvshows&status=%s' % shelf)
            lib = lambda url: ('Add to Library', 'tvshows_to_library&url=%s' % url)
            self.addDirectoryItem('Plan to Watch', 'tvshows&url=wetrakr_plantowatch', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('plantowatch'), lib('wetrakr_plantowatch')])
            self.addDirectoryItem('Library', 'tvshows&url=wetrakr_library', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('library'), lib('wetrakr_library')])
            self.addDirectoryItem('Watching', 'tvshows&url=wetrakr_watching', 'people-watching.png', 'DefaultTVShows.png', context=[
                sort('watching'), lib('wetrakr_watching')])
            self.addDirectoryItem('Waiting', 'tvshows&url=wetrakr_waiting', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('waiting'), lib('wetrakr_waiting')])
            self.addDirectoryItem('Paused', 'tvshows&url=wetrakr_paused', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('paused'), lib('wetrakr_paused')])
            self.addDirectoryItem('Continue Watching', 'calendar&url=wetrakr_progress', 'people-watching.png', 'DefaultRecentlyAddedEpisodes.png')
            self.addDirectoryItem('In Progress Episodes', 'calendar&url=wetrakr_ondeck', 'latest-episodes.png', 'DefaultTVShows.png')
            self.addDirectoryItem('Watched', 'tvshows&url=wetrakr_watched', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('watched'), lib('wetrakr_watched')])
            self.addDirectoryItem('Dropped', 'tvshows&url=wetrakr_dropped', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('dropped'), lib('wetrakr_dropped')])
            self.addDirectoryItem('Favorites', 'tvshows&url=wetrakr_favorites', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('favorites'), lib('wetrakr_favorites')])
            self.addDirectoryItem('Rated', 'tvshows&url=wetrakr_rated', 'mytvshows.png', 'DefaultTVShows.png', context=[
                sort('rated'), lib('wetrakr_rated')])
        self.endDirectory()


    def mywetrakrlists(self, kind='user'):
        from resources.lib.modules import wetrakr
        if not _wetrakr_credentials():
            self.addDirectoryItem('Authorise WeTrakr (QR Code)', 'auth_wetrakr', 'wetrakr.png', 'DefaultAddonProgram.png', isFolder=False)
            self.endDirectory()
            return
        from resources.lib.modules import shelf_sort
        kind = str(kind or 'user').lower()
        if kind == 'liked':
            lists = wetrakr.liked_lists()
            empty = 'No liked WeTrakr lists found.'
        elif kind == 'followed':
            lists = wetrakr.followed_lists()
            empty = 'No followed WeTrakr lists found.'
        else:
            lists = wetrakr.user_lists()
            empty = 'No WeTrakr lists found.'
        if not lists:
            control.infoDialog(empty, sound=True)
            self.endDirectory()
            return
        openable = [item for item in lists if not item.get('locked')]
        prepared = {item.get('id'): item for item in wetrakr.prepare_user_lists(openable)}
        for item in lists:
            try:
                list_id = item.get('id')
                name = item.get('name') or 'List'
                if list_id in (None, '', 0, '0'):
                    continue
                if item.get('locked'):
                    self.addDirectoryItem(name, 'wetrakr_locked_list', 'wetrakr.png', 'DefaultVideoPlaylists.png', isFolder=False)
                    continue
                item = prepared.get(list_id) or item
                action = item.get('action') or 'movies'
                entry = {
                    'name': name,
                    'action': action,
                    'url': 'wetrakr_list_%s' % list_id,
                    'sort_provider': 'wetrakr',
                    'sort_key': shelf_sort.personal_shelf_key(list_id),
                    'library': True,
                }
                if action == 'wetrakr_mixed':
                    entry['sides'] = 'movie,tv'
                self._add_account_list(entry, 'wetrakr.png', 'DefaultVideoPlaylists.png')
            except Exception:
                pass
        self.endDirectory()


    def wetrakrPublicLists(self, kind='trending', page='1', media='movies'):
        from resources.lib.modules import wetrakr
        try:
            page_no = max(1, int(page or 1))
        except Exception:
            page_no = 1
        media = 'tvshows' if str(media or '') == 'tvshows' else 'movies'
        action = 'tvshows' if media == 'tvshows' else 'movies'
        from resources.lib.modules import shelf_sort
        rows, pages = wetrakr.public_lists(kind, page_no, media)
        if not rows:
            control.infoDialog('No WeTrakr public lists found.', sound=True)
        else:
            for item in rows:
                list_id = item.get('id')
                name = item.get('name') or 'List'
                self._add_account_list({
                    'name': name,
                    'action': action,
                    'url': 'wetrakr_public_%s' % list_id,
                    'sort_provider': 'wetrakr',
                    'sort_key': shelf_sort.personal_shelf_key(list_id),
                    'library': False,
                }, 'wetrakr.png', 'DefaultVideoPlaylists.png')
            if page_no < pages:
                self.addDirectoryItem(
                    '[I]Next Page[/I]',
                    'wetrakr_public_lists&kind=%s&page=%s&media=%s' % (kind, page_no + 1, media),
                    'next.png', 'DefaultFolder.png')
        self.endDirectory()


    def mytmdb(self):
        if not _tmdb_credentials():
            self.addDirectoryItem('Authorise TMDb (QR Code)', 'auth_tmdb', 'tmdb.png', 'DefaultAddonProgram.png', isFolder=False)
            self.endDirectory()
            return
        self.addDirectoryItem('My TMDb Movies', 'my_tmdb_movies_menu', 'mymovies.png', 'DefaultMovies.png')
        self.addDirectoryItem('My TMDb TV Shows', 'my_tmdb_tvshows_menu', 'mytvshows.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Lists', 'my_tmdb_lists', 'tmdb.png', 'DefaultVideoPlaylists.png')
        self.endDirectory()


    def mytmdbmovies(self):
        if not _tmdb_credentials():
            self.addDirectoryItem('Authorise TMDb (QR Code)', 'auth_tmdb', 'tmdb.png', 'DefaultAddonProgram.png', isFolder=False)
        else:
            sort = lambda shelf: ('Set Sort Order', 'tmdb_list_sort&media=movies&status=%s' % shelf)
            self.addDirectoryItem('Favorites', 'movies&url=tmdb_favorites', 'mymovies.png', 'DefaultMovies.png', context=sort('favorites'))
            self.addDirectoryItem('Watchlist', 'movies&url=tmdb_watchlist', 'mymovies.png', 'DefaultMovies.png', context=sort('watchlist'))
            self.addDirectoryItem('Rated', 'movies&url=tmdb_rated', 'mymovies.png', 'DefaultMovies.png', context=sort('rated'))
        self.endDirectory()


    def mytmdbtvshows(self):
        if not _tmdb_credentials():
            self.addDirectoryItem('Authorise TMDb (QR Code)', 'auth_tmdb', 'tmdb.png', 'DefaultAddonProgram.png', isFolder=False)
        else:
            sort = lambda shelf: ('Set Sort Order', 'tmdb_list_sort&media=tvshows&status=%s' % shelf)
            self.addDirectoryItem('Favorites', 'tvshows&url=tmdb_favorites', 'mytvshows.png', 'DefaultTVShows.png', context=sort('favorites'))
            self.addDirectoryItem('Watchlist', 'tvshows&url=tmdb_watchlist', 'mytvshows.png', 'DefaultTVShows.png', context=sort('watchlist'))
            self.addDirectoryItem('Rated', 'tvshows&url=tmdb_rated', 'mytvshows.png', 'DefaultTVShows.png', context=sort('rated'))
        self.endDirectory()


    def mytmdblists(self):
        if not _tmdb_credentials():
            self.addDirectoryItem('Authorise TMDb (QR Code)', 'auth_tmdb', 'tmdb.png', 'DefaultAddonProgram.png', isFolder=False)
            self.endDirectory()
            return
        entries = tmdb_utils.account_list_entries()
        if not entries:
            control.infoDialog('No TMDb lists found.', sound=True)
        else:
            entries = sorted(entries, key=lambda row: (row.get('name') or '').lower())
            for entry in entries:
                self._add_account_list(entry, 'tmdb.png', 'DefaultVideoPlaylists.png')
        self.endDirectory()


    def mytraktlists(self, kind='user'):
        if not _trakt_credentials():
            self.addDirectoryItem('Authorise Trakt (QR Code)', 'auth_trakt', 'trakt.png', 'DefaultAddonProgram.png', isFolder=False)
            self.endDirectory()
            return
        base = 'https://api.trakt.tv'
        if kind == 'liked':
            lists_url = base + '/users/likes/lists?limit=1000&page=1'
            empty = 'No Trakt liked lists found.'
        elif kind == 'collaborations':
            lists_url = base + '/users/me/lists/collaborations'
            empty = 'No Trakt collaborations found.'
        else:
            lists_url = base + '/users/me/lists'
            empty = 'No Trakt lists found.'
        entries = trakt.user_list_directory_any(lists_url, base + '/users/%s/lists/%s/items')
        if not entries:
            control.infoDialog(empty, sound=True)
        else:
            entries = sorted(entries, key=lambda row: (row.get('name') or '').lower())
            for entry in entries:
                self._add_account_list(entry, 'trakt.png', 'DefaultVideoPlaylists.png')
        self.endDirectory()


    def _mdblist_row_sides(self, item, list_id, list_type, mdblist_mod):
        """movie / tv / episode. Personal lists often leave mediatype empty, so those are read from the contents."""
        mediatype = str((item or {}).get('mediatype') or (item or {}).get('media_type') or '').lower()
        if mediatype in ('movie', 'movies'):
            return {'movie'}
        if mediatype in ('show', 'shows', 'tv', 'tvshow', 'series'):
            return {'tv'}
        if mediatype in ('episode', 'episodes'):
            return {'episode'}
        return mdblist_mod.list_content_sides(list_id, list_type) or set()


    def _mdblist_list_context(self, sides, sort_key, name, list_url):
        """One sort for the list. A mixed list sorts movies, shows, and episodes together."""
        specs = (
            ('movie', 'movies', 'movies_to_library', 'Add Movies to Library'),
            ('tv', 'tvshows', 'tvshows_to_library', 'Add TV Shows to Library'),
            ('episode', 'episodes', None, None),
        )
        present = [spec for spec in specs if spec[0] in (sides or ())]
        quoted_key = quote_plus(sort_key)
        quoted_name = quote_plus(name)
        context = []
        if len(present) > 1:
            context.append((
                'Set Sort Order',
                'mdblist_list_sort&media=mixed&status=%s&label=%s' % (quoted_key, quoted_name),
            ))
            libs = [spec for spec in present if spec[2]]
            for _side, _media, lib_action, lib_label in libs:
                label = 'Add to Library' if len(libs) == 1 else lib_label
                context.append((label, '%s&url=%s' % (lib_action, list_url)))
            return context
        for _side, media, lib_action, _lib_label in present:
            context.append((
                'Set Sort Order',
                'mdblist_list_sort&media=%s&status=%s&label=%s' % (media, quoted_key, quoted_name),
            ))
            if lib_action:
                context.append(('Add to Library', '%s&url=%s' % (lib_action, list_url)))
        return context


    def mymdblistlists(self, kind='user'):
        from resources.lib.modules import mdblist as mdblist_mod
        if not _mdblist_credentials():
            self.addDirectoryItem('Authorise MDBList (QR Code)', 'auth_mdblist', 'mdblist.png', 'DefaultAddonProgram.png', isFolder=False)
            self.endDirectory()
            return
        if kind == 'liked':
            lists = mdblist_mod.liked_lists()
            empty = 'No liked MDBLists found.'
        elif kind == 'top':
            lists = mdblist_mod.top_lists()
            empty = 'No popular MDBLists found.'
        elif kind == 'curated':
            lists = mdblist_mod.curated_lists()
            empty = 'No curated MDBLists found.'
        elif kind == 'official':
            lists = mdblist_mod.official_lists()
            empty = 'No official MDBLists found.'
        else:
            lists = mdblist_mod.my_lists()
            empty = 'No MDBList lists found.'
        rows = []
        for item in lists or []:
            try:
                list_id = item.get('id')
                name = item.get('name') or item.get('title') or 'MDBList'
                if list_id in (None, '', 0, '0') or not name:
                    continue
                # external/lists is only an imported private list. Liked and Popular are public lists.
                row_type = 'external' if item.get('source') else 'user'
                rows.append((name, list_id, self._mdblist_row_sides(item, list_id, row_type, mdblist_mod), row_type))
            except Exception:
                continue
        if not rows:
            control.infoDialog(empty, sound=True)
            self.endDirectory()
            return
        rows.sort(key=lambda row: row[0].lower())
        for name, list_id, sides, row_type in rows:
            sort_key = 'ulist_%s' % list_id
            query = 'mdblist_list_open&list_type=%s&list_id=%s&name=%s' % (row_type, list_id, quote_plus(name))
            list_url = quote_plus('mdblist_list_%s_%s' % (row_type, list_id))
            context = self._mdblist_list_context(sides, sort_key, name, list_url)
            self.addDirectoryItem(name, query, 'mdblist.png', 'DefaultVideoPlaylists.png', context=context or None)
        self.endDirectory()


    def list_sides(self, url, sides, name=None, sort_key=None, sort_provider=None, library=False):
        wanted = set(part for part in str(sides or '').split(',') if part)
        quoted = quote_plus(url or '')
        label = quote_plus(name or 'List')
        sort_status = quote_plus(sort_key or '')
        folders = (
            ('movie', 'Movies', 'movies', 'mymovies.png', 'movies'),
            ('tv', 'TV Shows', 'tvshows', 'mytvshows.png', 'tvshows'),
            ('episode', 'Episodes', 'calendar', 'mytvshows.png', ''),
        )
        for side, title, action, icon, media in folders:
            if side not in wanted:
                continue
            context = []
            sort_media = 'episodes' if side == 'episode' and sort_provider == 'mdblist' else media
            if sort_media and sort_provider and sort_key:
                context.append(('Set Sort Order', '%s_list_sort&media=%s&status=%s&label=%s' % (
                    sort_provider, sort_media, sort_status, label)))
            if library and media:
                lib_action = 'movies_to_library' if media == 'movies' else 'tvshows_to_library'
                context.append(('Add to Library', '%s&url=%s' % (lib_action, quoted)))
            if side == 'episode' and str(url or '').startswith('mdblist_list_'):
                rest = str(url)[len('mdblist_list_'):]
                list_type, _sep, list_id = rest.partition('_')
                query = 'mdblist_list_open&list_type=%s&list_id=%s&side=episode&name=%s' % (list_type, list_id, label)
            else:
                query = '%s&url=%s' % (action, quoted)
            self.addDirectoryItem(title, query, icon, 'DefaultVideoPlaylists.png', context=context or None)
        self.endDirectory()


    def _add_account_list(self, entry, image, icon):
        name = entry.get('name') or 'List'
        action = entry.get('action') or 'movies'
        raw_url = entry.get('url') or ''
        quoted_url = quote_plus(raw_url)
        provider = entry.get('sort_provider') or ''
        sort_key = entry.get('sort_key') or ''
        library = bool(entry.get('library'))
        context = []
        if action in ('trakt_mixed', 'tmdb_mixed', 'wetrakr_mixed'):
            query = '%s&url=%s' % (action, quoted_url)
            sides = set(part for part in str(entry.get('sides') or '').split(',') if part)
            if provider and sort_key:
                context.append(('Set Sort Order', '%s_list_sort&media=mixed&status=%s&label=%s' % (
                    provider, quote_plus(sort_key), quote_plus(name))))
            libs = [side for side in ('movie', 'tv') if side in sides]
            for side in libs:
                lib_action = 'movies_to_library' if side == 'movie' else 'tvshows_to_library'
                label = 'Add to Library' if len(libs) == 1 else (
                    'Add Movies to Library' if side == 'movie' else 'Add TV Shows to Library')
                context.append((label, '%s&url=%s' % (lib_action, quoted_url)))
        elif action == 'list_sides':
            query = 'list_sides&url=%s&sides=%s&name=%s&sort_provider=%s&sort_key=%s&library=%s' % (
                quoted_url,
                entry.get('sides') or '',
                quote_plus(name),
                quote_plus(provider),
                quote_plus(sort_key),
                '1' if library else '0',
            )
        else:
            query = '%s&url=%s' % (action, quoted_url)
            media = 'movies' if action == 'movies' else ('tvshows' if action == 'tvshows' else '')
            if media and provider and sort_key:
                context.append(('Set Sort Order', '%s_list_sort&media=%s&status=%s&label=%s' % (
                    provider, media, quote_plus(sort_key), quote_plus(name))))
            if library and media:
                lib_action = 'movies_to_library' if media == 'movies' else 'tvshows_to_library'
                context.append(('Add to Library', '%s&url=%s' % (lib_action, quoted_url)))
        self.addDirectoryItem(name, query, image, icon, context=context or None)


    def search_setting_widget(self, the_setting):
        setting = control.setting(the_setting) or '0'
        if setting == '1':
            return 'Trakt'
        else:
            return 'TMDb'


    def search_movies(self):
        movies_setting_label = self.search_setting_widget('search.movies.source')
        self.addDirectoryItem('Movies (%s)' % movies_setting_label, 'movies_search&select=movies', 'search.png', 'DefaultMovies.png')
        self.addDirectoryItem('People (TMDb)', 'movies_search&select=people', 'people-search.png', 'DefaultMovies.png')
        self.addDirectoryItem('Keywords (TMDb)', 'movies_search&select=keywords', 'search.png', 'DefaultMovies.png')
        self.addDirectoryItem('Companies (TMDb)', 'movies_search&select=companies', 'search.png', 'DefaultMovies.png')
        self.addDirectoryItem('Collections (TMDb)', 'movies_search&select=collections', 'search.png', 'DefaultMovies.png')
        self.endDirectory()


    def search_tvshows(self):
        tvshows_setting_label = self.search_setting_widget('search.tvshows.source')
        self.addDirectoryItem('TV Shows (%s)' % tvshows_setting_label, 'tvshows_search&select=tvshow', 'search.png', 'DefaultTVShows.png')
        self.addDirectoryItem('People (TMDb)', 'tvshows_search&select=people', 'people-search.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Keywords (TMDb)', 'tvshows_search&select=keywords', 'search.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Companies (TMDb)', 'tvshows_search&select=companies', 'search.png', 'DefaultTVShows.png')
        self.endDirectory()


    def favorites(self):
        self.addDirectoryItem('Movie Favorites', 'movieFavorites', 'highly-rated.png', 'DefaultMovies.png')
        self.addDirectoryItem('TV Show Favorites', 'tvFavorites', 'highly-rated.png', 'DefaultTVShows.png')
        self.endDirectory()


    def library(self):
        movie_library = control.setting('library.movie')
        if len(control.listDir(movie_library)[0]) > 0:
            self.addDirectoryItem('Library Movies', 'library_movies', 'movies.png', 'DefaultMovies.png')
        tv_library = control.setting('library.tv')
        if len(control.listDir(tv_library)[0]) > 0:
            self.addDirectoryItem('Library TV Shows', 'library_tvshows', 'tvshows.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Update Library', 'update_library&query=tool', 'library_update.png', 'DefaultAddonProgram.png', isFolder=False)
        if _simkl_credentials():
            self.addDirectoryItem('Import Simkl Movie Plan to Watch...', 'movies_to_library&url=simkl_plantowatch', 'simkl.png', 'DefaultMovies.png', isFolder=False)
            self.addDirectoryItem('Import Simkl Movie In Progress...', 'movies_to_library&url=simkl_ondeck', 'simkl.png', 'DefaultMovies.png', isFolder=False)
            self.addDirectoryItem('Import Simkl Movie Completed...', 'movies_to_library&url=simkl_completed', 'simkl.png', 'DefaultMovies.png', isFolder=False)
            self.addDirectoryItem('Import Simkl Movie Dropped...', 'movies_to_library&url=simkl_dropped', 'simkl.png', 'DefaultMovies.png', isFolder=False)
            self.addDirectoryItem('Import Simkl TV Show Plan to Watch...', 'tvshows_to_library&url=simkl_plantowatch', 'simkl.png', 'DefaultTVShows.png', isFolder=False)
            self.addDirectoryItem('Import Simkl TV Show Watching...', 'tvshows_to_library&url=simkl_watching', 'simkl.png', 'DefaultTVShows.png', isFolder=False)
            self.addDirectoryItem('Import Simkl TV Show Completed...', 'tvshows_to_library&url=simkl_completed', 'simkl.png', 'DefaultTVShows.png', isFolder=False)
            self.addDirectoryItem('Import Simkl TV Show On Hold...', 'tvshows_to_library&url=simkl_hold', 'simkl.png', 'DefaultTVShows.png', isFolder=False)
            self.addDirectoryItem('Import Simkl TV Show Dropped...', 'tvshows_to_library&url=simkl_dropped', 'simkl.png', 'DefaultTVShows.png', isFolder=False)
        if _mdblist_credentials():
            self.addDirectoryItem('Import MDBList Movie Watchlist...', 'movies_to_library&url=mdblist_watchlist', 'mdblist.png', 'DefaultMovies.png', isFolder=False)
            self.addDirectoryItem('Import MDBList Movie Library...', 'movies_to_library&url=mdblist_collection', 'mdblist.png', 'DefaultMovies.png', isFolder=False)
            self.addDirectoryItem('Import MDBList TV Show Watchlist...', 'tvshows_to_library&url=mdblist_watchlist', 'mdblist.png', 'DefaultTVShows.png', isFolder=False)
            self.addDirectoryItem('Import MDBList TV Show Library...', 'tvshows_to_library&url=mdblist_collection', 'mdblist.png', 'DefaultTVShows.png', isFolder=False)
            self.addDirectoryItem('Import MDBList TV Show Dropped...', 'tvshows_to_library&url=mdblist_dropped', 'mdblist.png', 'DefaultTVShows.png', isFolder=False)
        if _trakt_credentials() == True:
            self.addDirectoryItem('Import Trakt Movie Collection...', 'movies_to_library&url=trakt_collection', 'trakt.png', 'DefaultMovies.png', isFolder=False)
            self.addDirectoryItem('Import Trakt Movie Watchlist...', 'movies_to_library&url=trakt_watchlist', 'trakt.png', 'DefaultMovies.png', isFolder=False)
            self.addDirectoryItem('Import Trakt TV Show Collection...', 'tvshows_to_library&url=trakt_collection', 'trakt.png', 'DefaultTVShows.png', isFolder=False)
            self.addDirectoryItem('Import Trakt TV Show Watchlist...', 'tvshows_to_library&url=trakt_watchlist', 'trakt.png', 'DefaultTVShows.png', isFolder=False)
        if _wetrakr_credentials():
            self.addDirectoryItem('Import WeTrakr Movie Library...', 'movies_to_library&url=wetrakr_library', 'wetrakr.png', 'DefaultMovies.png', isFolder=False)
            self.addDirectoryItem('Import WeTrakr TV Show Library...', 'tvshows_to_library&url=wetrakr_library', 'wetrakr.png', 'DefaultTVShows.png', isFolder=False)
        self.endDirectory()


    def downloads(self):
        movie_downloads = control.setting('movie.download.path')
        if len(control.listDir(movie_downloads)[0]) > 0:
            self.addDirectoryItem('Downloads Movie Folder', movie_downloads, 'movies.png', 'DefaultMovies.png', isAction=False)
        tv_downloads = control.setting('tv.download.path')
        if len(control.listDir(tv_downloads)[0]) > 0:
            self.addDirectoryItem('Downloads TV Show Folder', tv_downloads, 'tvshows.png', 'DefaultTVShows.png', isAction=False)
        self.endDirectory()


    def tools(self):
        self.addDirectoryItem('Settings', 'open_settings&query=0.0', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('Cleaning Tools', 'cleantools_menu', 'tools.png', 'DefaultAddonProgram.png')
        #self.addDirectoryItem('Provider Settings', 'open_settings&query=4.0', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('ResolveURL Settings', 'open_resolveurl_settings', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('Setup ViewTypes', 'views_menu', 'tools.png', 'DefaultAddonProgram.png')
        if not _mdblist_credentials():
            self.addDirectoryItem('Authorise MDBList (QR Code)', 'auth_mdblist', 'mdblist.png', 'DefaultAddonProgram.png', isFolder=False)
        if not _simkl_credentials():
            self.addDirectoryItem('Authorise Simkl (QR Code)', 'auth_simkl', 'simkl.png', 'DefaultAddonProgram.png', isFolder=False)
        if not _tmdb_credentials():
            self.addDirectoryItem('Authorise TMDb (QR Code)', 'auth_tmdb', 'tmdb.png', 'DefaultAddonProgram.png', isFolder=False)
        if not _trakt_credentials():
            self.addDirectoryItem('Authorise Trakt (QR Code)', 'auth_trakt', 'trakt.png', 'DefaultAddonProgram.png', isFolder=False)
        if not _wetrakr_credentials():
            self.addDirectoryItem('Authorise WeTrakr (QR Code)', 'auth_wetrakr', 'wetrakr.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('[COLOR red]Changelog[/COLOR]', 'changelog', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        #if control.condVisibility('System.HasAddon(plugin.program.lazylinks)'):
        #    self.addDirectoryItem('Open LazyLinks', 'plugin://plugin.program.lazylinks', 'tools.png', 'DefaultAddonProgram.png', isAction=False)
        self.addDirectoryItem('Optional Installs', 'installs_menu', 'tools.png', 'DefaultAddonProgram.png')
        self.endDirectory(cached=False)


    def devtools(self):
        #self.addDirectoryItem('Testing', 'testing', 'tools.png', 'DefaultAddonProgram.png')
        self.addDirectoryItem('In Theatres', 'movies&url=tmdb_in_theatres', 'latest-movies.png', 'DefaultMovies.png')
        self.addDirectoryItem('Test Movies (TMDb)', 'movies&url=tmdb_jewtestmovies', 'movies.png', 'DefaultMovies.png')
        self.addDirectoryItem('Test TV Shows (TMDb)', 'tvshows&url=tmdb_jewtestshows', 'tvshows.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Provider Domains', 'get_provider_domains', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('Settings', 'open_settings&query=4.0', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('View Debug Log', 'view_debuglog', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('Clear Debug Log', 'clear_debuglog', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('Cleaning Tools', 'cleantools_menu', 'tools.png', 'DefaultAddonProgram.png')
        self.endDirectory(cached=False)


    def cleantools(self):
        self.addDirectoryItem('Clear All Cache', 'clear_all_cache', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('Clear Providers', 'clear_sources', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('Clear Meta Cache', 'clear_meta_cache', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('Clear Cache', 'clear_cache', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('Clear ResolveURL Cache', 'clear_resolveurl_cache', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('Clear All Search Cache', 'clear_search_cache&select=all', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('Clean Old Settings', 'clean_settings', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.addDirectoryItem('Clear ViewTypes', 'clear_viewtypes', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.endDirectory()


    def installsmenu(self):
        # Optional installs, alphabetical by add-on id.
        if not control.condVisibility('System.HasAddon(plugin.video.youtube)'):
            self.addDirectoryItem('plugin.video.youtube - Install Addon', 'installAddon&id=plugin.video.youtube&refresh=installs_menu', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        else:
            self.addDirectoryItem('plugin.video.youtube - Open Settings', 'open_settings&id=plugin.video.youtube', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        if not control.condVisibility('System.HasAddon(script.simkl)'):
            self.addDirectoryItem('script.simkl - Install Addon', 'installAddon&id=script.simkl&refresh=installs_menu', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        else:
            self.addDirectoryItem('script.simkl - Open Settings', 'open_settings&id=script.simkl', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        if not control.condVisibility('System.HasAddon(script.trakt)'):
            self.addDirectoryItem('script.trakt - Install Addon', 'installAddon&id=script.trakt&refresh=installs_menu', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        else:
            self.addDirectoryItem('script.trakt - Open Settings', 'open_settings&id=script.trakt', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        if not control.condVisibility('System.HasAddon(script.wetrakr)'):
            self.addDirectoryItem('script.wetrakr - Install Addon', 'installAddon&id=script.wetrakr&refresh=installs_menu', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        else:
            self.addDirectoryItem('script.wetrakr - Open Settings', 'open_settings&id=script.wetrakr', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        if not control.condVisibility('System.HasAddon(service.mdblist-scrobbler)'):
            self.addDirectoryItem('service.mdblist-scrobbler - Install Addon', 'installAddon&id=service.mdblist-scrobbler&refresh=installs_menu', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        else:
            self.addDirectoryItem('service.mdblist-scrobbler - Open Settings', 'open_settings&id=service.mdblist-scrobbler', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        if not control.condVisibility('System.HasAddon(service.subtitles.a4ksubtitles)'):
            self.addDirectoryItem('service.subtitles.a4ksubtitles - Install Addon', 'installAddon&id=service.subtitles.a4ksubtitles&refresh=installs_menu', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        else:
            self.addDirectoryItem('service.subtitles.a4ksubtitles - Open Settings', 'open_settings&id=service.subtitles.a4ksubtitles', 'tools.png', 'DefaultAddonProgram.png', isFolder=False)
        self.endDirectory()


    def views_menu(self):
        self.addDirectoryItem('Menus', 'views_pick&content=menus', 'tools.png', 'DefaultAddonProgram.png')
        self.addDirectoryItem('Movies', 'views_pick&content=movies', 'movies.png', 'DefaultMovies.png')
        self.addDirectoryItem('TV Shows', 'views_pick&content=tvshows', 'tvshows.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Seasons', 'views_pick&content=seasons', 'mytvshows.png', 'DefaultTVShows.png')
        self.addDirectoryItem('Episodes', 'views_pick&content=episodes', 'latest-episodes.png', 'DefaultRecentlyAddedEpisodes.png')
        self.endDirectory()


    def views_pick(self, content):
        try:
            from resources.lib.modules import views
            content = views.normalize_view_content(content)
            title = 'Set view, then click here to save'
            content_param = views.view_content_param(content)
            url = '%s?action=add_view&content=%s' % (sysaddon, content_param)
            poster = control.addonPoster()
            banner = control.addonBanner()
            fanart = control.addonFanart()
            try:
                item = control.item(label=title, offscreen=True)
            except:
                item = control.item(label=title)
            item.setArt({'icon': poster, 'thumb': poster, 'poster': poster, 'banner': banner})
            item.setProperty('Fanart_Image', fanart)
            info_tag = ListItemInfoTag(item, 'video')
            info_tag.set_info({'title': title})
            control.addItem(handle=syshandle, url=url, listitem=item, isFolder=False)
            control.content(syshandle, content)
            control.directory(syshandle, cacheToDisc=False)
            views.setView(content)
        except:
            return


    def views(self):
        self.views_menu()


    def clearCache(self):
        from resources.lib.modules import cache
        yes = control.yesnoDialog('Clear Cache?')
        if not yes:
            return
        cache.cache_clear()
        control.infoDialog('Cache Cleared.', sound=True, icon='INFO')


    def clearCacheMeta(self):
        from resources.lib.modules import cache
        yes = control.yesnoDialog('Clear Meta Cache?')
        if not yes:
            return
        cache.cache_clear_meta()
        control.infoDialog('Meta Cache Cleared.', sound=True, icon='INFO')


    def clearCacheProviders(self):
        from resources.lib.modules import cache
        yes = control.yesnoDialog('Clear Providers Cache?')
        if not yes:
            return
        cache.cache_clear_providers()
        control.infoDialog('Providers Cache Cleared.', sound=True, icon='INFO')


    def clearCacheSearch(self, select):
        from resources.lib.modules import cache
        if select == 'all':
            yes = control.yesnoDialog('Clear All Search Cache?')
            done = 'All Search Cache Cleared.'
        else:
            yes = control.yesnoDialog('Clear Search Cache?')
            done = 'Search Cache Cleared.'
        if not yes:
            return
        cache.cache_clear_search(select)
        control.infoDialog(done, sound=True, icon='INFO')


    def clearCacheAll(self):
        from resources.lib.modules import cache
        yes = control.yesnoDialog('Clear All Cache?')
        if not yes:
            return
        cache.cache_clear_all()
        control.infoDialog('All Cache Cleared.', sound=True, icon='INFO')


    def refreshTraktCache(self):
        # Bound to the "Refresh Trakt Cache" menu entry inside My Trakt.
        # Only drops the dedicated ``trakt_cache`` table (see
        # modules/trakt_cache.py) so the 12h TMDb / meta caches stay
        # intact - fast and non-destructive.  No confirm dialog: this is
        # an everyday convenience, not a dangerous operation.
        from resources.lib.modules import trakt_cache
        if trakt_cache.clear_shelf_caches():
            control.infoDialog('Trakt Cache Refreshed.', sound=True, icon='INFO')
            control.refresh_list()
        else:
            control.infoDialog('Trakt Cache Refresh Failed.', sound=True, icon='ERROR')


    def cleanSettings(self):
        from resources.lib.modules import cache
        yes = control.yesnoDialog('Clean Old Settings?')
        if not yes:
            return
        cache.clean_settings()
        control.infoDialog('Old Settings Cleaned.', sound=True, icon='INFO')


    def clearDebugLog(self):
        yes = control.yesnoDialog('Clear Debug Log?')
        if not yes:
            return
        log_utils.empty_log()
        control.infoDialog('Debug Log Cleared.', sound=True, icon='INFO')


    def clearViewTypes(self):
        from resources.lib.modules import views
        yes = control.yesnoDialog('Clear All ViewTypes?')
        if not yes:
            return
        views.deleteView()
        control.infoDialog('All ViewTypes Cleared.', sound=True, icon='INFO')


    def addDirectoryItem(self, name, query, thumb, icon, context=None, queue=False, isAction=True, isFolder=True):
        url = '%s?action=%s' % (sysaddon, query) if isAction == True else query
        fanart = control.addonFanart()
        thumb_img = control.menu_image(thumb, icon)
        cm = []
        if not context == None:
            contexts = context if isinstance(context, list) else [context]
            for ctx in contexts:
                try:
                    cm.append((ctx[0], 'RunPlugin(%s?action=%s)' % (sysaddon, ctx[1])))
                except Exception:
                    pass
        try:
            item = control.item(label=name, offscreen=True)
        except:
            item = control.item(label=name)
        item.addContextMenuItems(control.context_menu_items(cm))
        control.set_menu_item_art(item, thumb_img, fanart=fanart)
        control.addItem(handle=syshandle, url=url, listitem=item, isFolder=isFolder)


    def addDirectory(self, items, queue=False, isFolder=True):
        if items == None or len(items) == 0:
            control.idle()
            #sys.exit()
        sysfanart = control.addonFanart()
        for i in items:
            try:
                url = '%s?action=%s&url=%s' % (sysaddon, i['action'], i['url'])
                title = i['title']
                image = i['image'] if 'image' in i and not i['image'] == (None or 'None' or '0') else 'DefaultVideo.png'
                fanart = i['fanart'] if 'fanart' in i and not i['fanart'] == (None or 'None' or '0') else sysfanart
                try:
                    item = control.item(label=title, offscreen=True)
                except:
                    item = control.item(label=title)
                item.setProperty('IsPlayable', 'true')
                control.set_menu_item_art(item, image, fanart=fanart)
                control.addItem(handle=syshandle, url=url, listitem=item, isFolder=isFolder)
            except Exception:
                #log_utils.log('addDirectory', 1)
                pass
        self.endDirectory()


    def endDirectory(self, cached=False):
        from resources.lib.modules import views
        views.endMenuDirectory(syshandle)


