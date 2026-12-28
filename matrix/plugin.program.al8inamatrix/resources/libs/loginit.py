################################################################################
#      Copyright (C) 2019 drinfernoo                                           #
#                                                                              #
#  This Program is free software; you can redistribute it and/or modify        #
#  it under the terms of the GNU General Public License as published by        #
#  the Free Software Foundation; either version 2, or (at your option)         #
#  any later version.                                                          #
#                                                                              #
#  This Program is distributed in the hope that it will be useful,             #
#  but WITHOUT ANY WARRANTY; without even the implied warranty of              #
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the                #
#  GNU General Public License for more details.                                #
#                                                                              #
#  You should have received a copy of the GNU General Public License           #
#  along with XBMC; see the file COPYING.  If not, write to                    #
#  the Free Software Foundation, 675 Mass Ave, Cambridge, MA 02139, USA.       #
#  http://www.gnu.org/copyleft/gpl.html                                        #
################################################################################

import xbmc
import xbmcgui

import os
import time

from xml.etree import ElementTree

from resources.libs.common.config import CONFIG
from resources.libs.common import logging
from resources.libs.common import tools

ORDER = ['fanart-tmdbhelper', 'omdb-tmdbhelper', 'mdblist-tmdbhelper', 'tvdb-tmdbhelper',
         'tmdbuser-tmdbhelper', 'tmdb-pov', 'tmdb-luckodi', 'fanart-luckodi',
         'tmdb-umbrella', 'fanart-umbrella', 'tmdb-fen', 'omdb-fen',
         'tmdb-tmdbmovies', 'opensub-umbrella', 'login-youtube']

LOGINID = {
    'fanart-tmdbhelper': {
        'name'     : 'Fanart.tv - TheMovieDb Helper',
        'saved'    : 'fanart-tmdbhelper',
        'plugin'   : 'plugin.video.themoviedb.helper',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper', 'icon.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper', 'fanart.jpg'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'tmdbhelper_fanart'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.themoviedb.helper', 'settings.xml'),
        'default'  : 'fanarttv_clientkey',
        'data'     : ['fanarttv_clientkey'],
        'activate' : ''},
    'omdb-tmdbhelper': {
        'name'     : 'OMDb - TheMovieDb Helper',
        'saved'    : 'omdb-tmdbhelper',
        'plugin'   : 'plugin.video.themoviedb.helper',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper', 'icon.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper', 'fanart.jpg'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'tmdbhelper_omdb'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.themoviedb.helper', 'settings.xml'),
        'default'  : 'omdb_apikey',
        'data'     : ['omdb_apikey'],
        'activate' : ''},
    'tmdb-pov': {
        'name'     : 'TMDb - Pov',
        'saved'    : 'tmdb-pov',
        'plugin'   : 'plugin.video.pov',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.pov'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.pov', 'pov.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.pov', 'pov_fanart.png'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'pov_tmdb'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.pov', 'settings.xml'),
        'default'  : 'tmdb_api',
        'data'     : ['tmdb_api', 'tmdb.token', 'tmdb.session_id', 'tmdb.session_account_id',
                      'tmdb.account_id', 'tmdb.username', 'mdblist.token', 'mdblist_user'],
        'activate' : ''},
    'tmdb-luckodi': {
        'name'     : 'TMDb - Luc Kodi',
        'saved'    : 'tmdb-luckodi',
        'plugin'   : 'plugin.video.luc_kodi',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.luc_kodi'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.luc_kodi', 'icon.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.luc_kodi', 'fanart.jpg'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'luckodi_tmdb'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.luc_kodi', 'settings.xml'),
        'default'  : 'tmdb.api.key',
        'data'     : ['tmdb.api.key', 'tmdb.username', 'tmdb.password', 'tvdb.personal_key',
                      'omdb.apikey', 'dmm.api_key', 'orion.api_key', 'tidb.api.key',
                      'newznab.apikey', 'newznab.apikey2', 'gemini.api.key', 'gemini.api.key2'],
        'activate' : ''},
    'fanart-luckodi': {
        'name'     : 'Fanart TV - Luc Kodi',
        'saved'    : 'fanart-luckodi',
        'plugin'   : 'plugin.video.luc_kodi',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.luc_kodi'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.luc_kodi', 'icon.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.luc_kodi', 'fanart.jpg'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'luckodi_fanart'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.luc_kodi', 'settings.xml'),
        'default'  : 'fanart_tv.api_key',
        'data'     : ['fanart_tv.api_key'],
        'activate' : ''},
    'tmdb-umbrella': {
        'name'     : 'TMDb - Umbrella',
        'saved'    : 'tmdb-umbrella',
        'plugin'   : 'plugin.video.umbrella',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.umbrella'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.umbrella', 'icon.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.umbrella', 'fanart.jpg'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'umbrella_tmdb'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.umbrella', 'settings.xml'),
        'default'  : 'tmdb.apikey',
        'data'     : ['tmdb.apikey', 'tmdbusername', 'tmdbpassword', 'tmdb.v4.readtoken',
                      'tmdb.v4.accesstoken', 'opensubsusername', 'opensubspassword', 'opensubstoken'],
        'activate' : ''},
    'fanart-umbrella': {
        'name'     : 'Fanart TV - Umbrella',
        'saved'    : 'fanart-umbrella',
        'plugin'   : 'plugin.video.umbrella',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.umbrella'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.umbrella', 'icon.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.umbrella', 'fanart.jpg'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'umbrella_fanart'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.umbrella', 'settings.xml'),
        'default'  : 'fanart_tv.api_key',
        'data'     : ['fanart_tv.api_key'],
        'activate' : ''},
    'tmdb-fen': {
        'name'     : 'TMDb - Fen',
        'saved'    : 'tmdb-fen',
        'plugin'   : 'plugin.video.fen',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.fen'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.fen', 'resources/media/fen_icon.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.fen', 'resources/media/fen_fanart.png'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'fen_tmdb'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.fen', 'settings.xml'),
        'default'  : 'tmdb_api',
        'data'     : ['tmdb_api'],
        'activate' : ''},
    'omdb-fen': {
        'name'     : 'OMDb - Fen',
        'saved'    : 'omdb-fen',
        'plugin'   : 'plugin.video.fen',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.fen'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.fen', 'resources/media/fen_icon.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.fen', 'resources/media/fen_fanart.png'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'fen_omdb'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.fen', 'settings.xml'),
        'default'  : 'omdb_api',
        'data'     : ['omdb_api'],
        'activate' : ''},
    'mdblist-tmdbhelper': {
        'name'     : 'MDBList - TMDb Helper', 'saved': 'mdblist-tmdbhelper',
        'plugin'   : 'plugin.video.themoviedb.helper',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper', 'icon.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper', 'fanart.jpg'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'tmdbhelper_mdblist'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.themoviedb.helper', 'settings.xml'),
        'default'  : 'mdblist_apikey', 'data': ['mdblist_apikey'], 'activate': ''},
    'tvdb-tmdbhelper': {
        'name'     : 'TVDb - TMDb Helper', 'saved': 'tvdb-tmdbhelper',
        'plugin'   : 'plugin.video.themoviedb.helper',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper', 'icon.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper', 'fanart.jpg'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'tmdbhelper_tvdb'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.themoviedb.helper', 'settings.xml'),
        'default'  : 'tvdb_token', 'data': ['tvdb_token'], 'activate': ''},
    'tmdbuser-tmdbhelper': {
        'name'     : 'TMDb User - TMDb Helper', 'saved': 'tmdbuser-tmdbhelper',
        'plugin'   : 'plugin.video.themoviedb.helper',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper', 'icon.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper', 'fanart.jpg'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'tmdbhelper_tmdbuser'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.themoviedb.helper', 'settings.xml'),
        'default'  : 'tmdb_user_token', 'data': ['tmdb_user_token'], 'activate': ''},
    'tmdb-tmdbmovies': {
        'name'     : 'TMDb - TMDb Movies', 'saved': 'tmdb-tmdbmovies',
        'plugin'   : 'plugin.video.tmdbmovies',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.tmdbmovies'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.tmdbmovies', 'icon.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.tmdbmovies', 'fanart.jpg'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'tmdbmovies_tmdb'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.tmdbmovies', 'settings.xml'),
        'default'  : 'mdblist_api',
        'data'     : ['mdblist_api', 'mdblist_username', 'simkl_access_token',
                      'simkl_username', 'punchplay_username', 'punchplay_access_token'],
        'activate' : ''},
    'opensub-umbrella': {
        'name'     : 'OpenSubtitles - Umbrella', 'saved': 'opensub-umbrella',
        'plugin'   : 'plugin.video.umbrella',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.umbrella'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.umbrella', 'icon.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.umbrella', 'fanart.png'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'umbrella_opensubs'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.umbrella', 'settings.xml'),
        'default'  : 'opensubsusername',
        'data'     : ['opensubsusername', 'opensubspassword', 'opensubstoken'], 'activate': ''},
    'login-youtube': {
        'name'     : 'Personal API - YouTube',
        'saved'    : 'login-youtube',
        'plugin'   : 'plugin.video.youtube',
        'path'     : os.path.join(CONFIG.ADDONS, 'plugin.video.youtube'),
        'icon'     : os.path.join(CONFIG.ADDONS, 'plugin.video.youtube', 'resources/media/icon.png'),
        'fanart'   : os.path.join(CONFIG.ADDONS, 'plugin.video.youtube', 'resources/media/fanart.jpg'),
        'file'     : os.path.join(CONFIG.LOGINFOLD, 'youtube_login'),
        'settings' : os.path.join(CONFIG.ADDON_DATA, 'plugin.video.youtube', 'settings.xml'),
        'default'  : 'youtube.api.key',
        'data'     : ['youtube.api.enable', 'youtube.api.key', 'youtube.api.id', 'youtube.api.secret'],
        'activate' : ''}
}


def _installed(who):
    return (who in LOGINID and
            (os.path.exists(LOGINID[who]['path']) or
             bool(xbmc.getCondVisibility('System.HasAddon({0})'.format(LOGINID[who]['plugin'])))))


def login_user(who):
    user = None
    if who in LOGINID and os.path.exists(LOGINID[who]['path']):
        try:
            add = tools.get_addon_by_id(LOGINID[who]['plugin'])
            if add:
                user = add.getSetting(LOGINID[who]['default'])
        except Exception:
            pass
    return user


def login_it(do, who):
    if not os.path.exists(CONFIG.ADDON_DATA):
        os.makedirs(CONFIG.ADDON_DATA)
    if not os.path.exists(CONFIG.LOGINFOLD):
        os.makedirs(CONFIG.LOGINFOLD)
    if who == 'all':
        for log in LOGINID:
            if _installed(log):
                try:
                    update_login(do, log)
                except Exception as e:
                    logging.log('[Login Info] {0} ({1}) failed: {2}'.format(log, do, e),
                                level=xbmc.LOGERROR)
            else:
                logging.log('[Login Info] {0}({1}) is not installed'.format(
                    LOGINID[log]['name'], LOGINID[log]['plugin']), level=xbmc.LOGDEBUG)
        if do == 'update':
            CONFIG.set_setting('loginnextsave', str(tools.get_date(days=3, formatted=True)))
    elif who in LOGINID:
        update_login(do, who)


def clear_saved(who, over=False):
    if who == 'all':
        for login in LOGINID:
            clear_saved(login, True)
    elif who in LOGINID:
        file = LOGINID[who]['file']
        if os.path.exists(file):
            os.remove(file)
            logging.log_notify('[COLOR {0}]{1}[/COLOR]'.format(CONFIG.COLOR1, LOGINID[who]['name']),
                               '[COLOR {0}]Login Info: Removed![/COLOR]'.format(CONFIG.COLOR2),
                               2000, LOGINID[who]['icon'])
        CONFIG.set_setting(LOGINID[who]['saved'], '')
    if not over:
        xbmc.executebuiltin('Container.Refresh()')


def update_login(do, who):
    if who not in LOGINID:
        return
    info = LOGINID[who]
    file = info['file']
    settings = info['settings']
    data = info['data']
    addonid = tools.get_addon_by_id(info['plugin'])
    saved = info['saved']
    default = info['default']
    name = info['name']
    icon = info['icon']

    if do == 'clearaddon':
        logging.log('{0} SETTINGS: {1}'.format(name, settings), level=xbmc.LOGDEBUG)
        if os.path.exists(settings):
            try:
                tree = ElementTree.parse(settings)
                root = tree.getroot()
                for setting in list(root.findall('setting')):
                    if setting.get('id') in data:
                        root.remove(setting)
                tree.write(settings, encoding='utf-8', xml_declaration=True)
                logging.log_notify('[COLOR {0}]{1}[/COLOR]'.format(CONFIG.COLOR1, name),
                                   '[COLOR {0}]Addon Data: Cleared![/COLOR]'.format(CONFIG.COLOR2),
                                   2000, icon)
            except Exception as e:
                logging.log('[Login Data] Unable to Clear Addon {0} ({1})'.format(who, str(e)),
                            level=xbmc.LOGERROR)
        xbmc.executebuiltin('Container.Refresh()')
        return

    if not addonid:
        logging.log('[Login Info] Addon not available: {0}'.format(info['plugin']),
                    level=xbmc.LOGERROR)
        return

    if do == 'update':
        try:
            if not any(addonid.getSetting(key) for key in data):
                logging.log('[Login Info] No credentials registered for {0}'.format(name),
                            level=xbmc.LOGDEBUG)
                return
            root = ElementTree.Element(saved)
            for setting in data:
                login = ElementTree.SubElement(root, 'login')
                ElementTree.SubElement(login, 'id').text = setting
                ElementTree.SubElement(login, 'value').text = addonid.getSetting(setting) or ''
            ElementTree.ElementTree(root).write(file, encoding='utf-8')
            CONFIG.set_setting(saved, addonid.getSetting(default) or '')
            logging.log('[Login Info] Saved for {0}'.format(name), level=xbmc.LOGINFO)
        except Exception as e:
            logging.log('[Login Info] Unable to Update {0} ({1})'.format(who, str(e)),
                        level=xbmc.LOGERROR)
    elif do == 'restore':
        if os.path.exists(file):
            try:
                tree = ElementTree.parse(file)
                restored = 0
                for setting in tree.getroot().findall('login'):
                    id_node = setting.find('id')
                    val_node = setting.find('value')
                    if id_node is None or val_node is None or not id_node.text or val_node.text is None:
                        continue
                    addonid.setSetting(id_node.text, val_node.text)
                    restored += 1
                CONFIG.set_setting(saved, addonid.getSetting(default) or '')
                logging.log('[Login Info] Restored {0} keys for {1}'.format(restored, name),
                            level=xbmc.LOGINFO)
            except Exception as e:
                logging.log('[Login Info] Unable to Restore {0} ({1})'.format(who, str(e)),
                            level=xbmc.LOGERROR)
        else:
            logging.log('[Login Info] No saved file for {0}'.format(name), level=xbmc.LOGDEBUG)
    xbmc.executebuiltin('Container.Refresh()')


def auto_update(who):
    """Silently save every API key / login present in installed add-ons (pre-wipe)."""
    if who == 'all':
        for log in LOGINID:
            if _installed(log):
                auto_update(log)
        CONFIG.set_setting('loginnextsave', str(tools.get_date(days=3, formatted=True)))
    elif who in LOGINID and _installed(who):
        update_login('update', who)


def import_list(who):
    if who == 'all':
        for log in LOGINID:
            import_list(log)
    elif who in LOGINID and os.path.exists(LOGINID[who]['file']):
        info = LOGINID[who]
        addonid = tools.get_addon_by_id(info['plugin'])
        if not addonid:
            return
        try:
            tree = ElementTree.parse(info['file'])
            for setting in tree.getroot().findall('login'):
                id_node = setting.find('id')
                val_node = setting.find('value')
                if id_node is not None and val_node is not None and id_node.text and val_node.text is not None:
                    addonid.setSetting(id_node.text, val_node.text)
            logging.log_notify('[COLOR {0}]{1}[/COLOR]'.format(CONFIG.COLOR1, info['name']),
                               '[COLOR {0}]Login Info: Imported![/COLOR]'.format(CONFIG.COLOR2))
        except Exception as e:
            logging.log('[Login Info] Import failed for {0}: {1}'.format(who, e),
                        level=xbmc.LOGERROR)


def activate_login(who):
    if who not in LOGINID:
        xbmc.executebuiltin('Container.Refresh()')
        return
    if os.path.exists(LOGINID[who]['path']):
        act = LOGINID[who]['activate']
        if act:
            xbmc.executebuiltin(act)
        else:
            addonid = tools.get_addon_by_id(LOGINID[who]['plugin'])
            if addonid:
                addonid.openSettings()
    else:
        xbmcgui.Dialog().ok(CONFIG.ADDONTITLE,
                            '{0} is not currently installed.'.format(LOGINID[who]['name']))

    check = 0
    while not login_user(who) and check < 30:
        if check == 30:
            break
        check += 1
        time.sleep(10)
    xbmc.executebuiltin('Container.Refresh()')
