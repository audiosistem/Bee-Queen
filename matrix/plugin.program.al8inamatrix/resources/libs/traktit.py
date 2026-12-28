################################################################################
#      Copyright (C) 2019 drinfernoo                                           #
#      Modified for Al8inA Wizard - Trakt credential preservation              #
################################################################################

import xbmc
import xbmcgui
import os
import time
from xml.etree import ElementTree

from resources.libs.common.config import CONFIG
from resources.libs.common import logging
from resources.libs.common import tools

# Processing order for the bundled add-ons
ORDER = ['pov', 'umbrella', 'fen', 'luc_kodi', 'tmdbmovies', 'tmdbhelper', 'tmdbhelper_sync']

TRAKTID = {
    'pov': {
        'name': 'POV', 'plugin': 'plugin.video.pov', 'saved': 'pov',
        'path': os.path.join(CONFIG.ADDONS, 'plugin.video.pov'),
        'icon': os.path.join(CONFIG.ADDONS, 'plugin.video.pov', 'pov.png'),
        'fanart': os.path.join(CONFIG.ADDONS, 'plugin.video.pov', 'pov_fanart.jpg'),
        'file': os.path.join(CONFIG.TRAKTFOLD, 'pov_trakt'),
        'settings': os.path.join(CONFIG.ADDON_DATA, 'plugin.video.pov', 'settings.xml'),
        'default': 'trakt_user',
        'data': ['trakt.token', 'trakt.refresh', 'trakt_user', 'trakt.expires'],
        'activate': 'RunPlugin(plugin://plugin.video.pov/?action=authTrakt)'},
    'umbrella': {
        'name': 'Umbrella', 'plugin': 'plugin.video.umbrella', 'saved': 'umbrella',
        'path': os.path.join(CONFIG.ADDONS, 'plugin.video.umbrella'),
        'icon': os.path.join(CONFIG.ADDONS, 'plugin.video.umbrella', 'icon.png'),
        'fanart': os.path.join(CONFIG.ADDONS, 'plugin.video.umbrella', 'fanart.jpg'),
        'file': os.path.join(CONFIG.TRAKTFOLD, 'umbrella_trakt'),
        'settings': os.path.join(CONFIG.ADDON_DATA, 'plugin.video.umbrella', 'settings.xml'),
        'default': 'trakt.user.name',
        'data': ['trakt.user.token', 'trakt.user.name', 'trakt.token.expires',
                 'trakt.refreshtoken', 'trakt.clientid', 'trakt.clientsecret',
                 'trakt.authed.clientid', 'trakt.isauthed'],
        'activate': 'RunPlugin(plugin://plugin.video.umbrella/?action=authTrakt)'},
    'fen': {
        'name': 'Fen', 'plugin': 'plugin.video.fen', 'saved': 'fen',
        'path': os.path.join(CONFIG.ADDONS, 'plugin.video.fen'),
        'icon': os.path.join(CONFIG.ADDONS, 'plugin.video.fen', 'resources/media/fen_icon.png'),
        'fanart': os.path.join(CONFIG.ADDONS, 'plugin.video.fen', 'resources/media/fen_fanart.png'),
        'file': os.path.join(CONFIG.TRAKTFOLD, 'fen_trakt'),
        'settings': os.path.join(CONFIG.ADDON_DATA, 'plugin.video.fen', 'settings.xml'),
        'default': 'trakt.user',
        'data': ['trakt.user', 'trakt.token', 'trakt.refresh', 'trakt.expires'],
        'activate': 'RunPlugin(plugin://plugin.video.fen/?action=authTrakt)'},
    'luc_kodi': {
        'name': 'Luc Kodi', 'plugin': 'plugin.video.luc_kodi', 'saved': 'luc_kodi',
        'path': os.path.join(CONFIG.ADDONS, 'plugin.video.luc_kodi'),
        'icon': os.path.join(CONFIG.ADDONS, 'plugin.video.luc_kodi', 'icon.png'),
        'fanart': os.path.join(CONFIG.ADDONS, 'plugin.video.luc_kodi', 'fanart.jpg'),
        'file': os.path.join(CONFIG.TRAKTFOLD, 'luc_kodi_trakt'),
        'settings': os.path.join(CONFIG.ADDON_DATA, 'plugin.video.luc_kodi', 'settings.xml'),
        'default': 'trakt.username',
        'data': ['trakt.username', 'trakt.token', 'trakt.refresh', 'trakt.expires',
                 'trakt.client_id', 'trakt.client_secret'],
        'activate': 'RunPlugin(plugin://plugin.video.luc_kodi/?action=authTrakt)'},
    'tmdbmovies': {
        'name': 'TMDb Movies', 'plugin': 'plugin.video.tmdbmovies', 'saved': 'tmdbmovies',
        'path': os.path.join(CONFIG.ADDONS, 'plugin.video.tmdbmovies'),
        'icon': os.path.join(CONFIG.ADDONS, 'plugin.video.tmdbmovies', 'icon.png'),
        'fanart': os.path.join(CONFIG.ADDONS, 'plugin.video.tmdbmovies', 'fanart.jpg'),
        'file': os.path.join(CONFIG.TRAKTFOLD, 'tmdbmovies_trakt'),
        'settings': os.path.join(CONFIG.ADDON_DATA, 'plugin.video.tmdbmovies', 'settings.xml'),
        'default': 'trakt_status',
        'data': ['trakt_status', 'trakt_access_token', 'trakt_refresh_token',
                 'trakt_created_at', 'trakt_expires_in',
                 'trakt_client_id', 'trakt_client_secret', 'mdblist_username'],
        'activate': 'RunPlugin(plugin://plugin.video.tmdbmovies/?action=authTrakt)'},
    'tmdbhelper': {
        'name': 'TMDb Helper', 'plugin': 'plugin.video.themoviedb.helper', 'saved': 'tmdbhelper',
        'path': os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper'),
        'icon': os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper', 'icon.png'),
        'fanart': os.path.join(CONFIG.ADDONS, 'plugin.video.themoviedb.helper', 'fanart.jpg'),
        'file': os.path.join(CONFIG.TRAKTFOLD, 'tmdbhelper_trakt'),
        'settings': os.path.join(CONFIG.ADDON_DATA, 'plugin.video.themoviedb.helper', 'settings.xml'),
        'default': 'trakt_token',
        'data': ['trakt_token', 'trakt.user', 'trakt_watchedindicators', 'trakt_token_access'],
        'activate': 'RunScript(plugin.video.themoviedb.helper, authenticate_trakt)'},
    'tmdbhelper_sync': {
        'name': 'TMDb Helper Trakt Sync', 'plugin': 'script.module.tmdbhelper.sync.trakt',
        'saved': 'tmdbhelper_sync',
        'path': os.path.join(CONFIG.ADDONS, 'script.module.tmdbhelper.sync.trakt'),
        'icon': '', 'fanart': '',
        'file': os.path.join(CONFIG.TRAKTFOLD, 'tmdbhelper_sync_trakt'),
        'settings': os.path.join(CONFIG.ADDON_DATA, 'script.module.tmdbhelper.sync.trakt', 'settings.xml'),
        'default': 'token', 'data': ['token'], 'activate': ''},
}


def trakt_user(who):
    user = None
    if who in TRAKTID:
        if os.path.exists(TRAKTID[who]['path']):
            try:
                add = tools.get_addon_by_id(TRAKTID[who]['plugin'])
                if add:
                    user = add.getSetting(TRAKTID[who]['default'])
            except Exception:
                return None
    return user


def _installed(who):
    return (who in TRAKTID and
            (os.path.exists(TRAKTID[who]['path']) or
             bool(xbmc.getCondVisibility('System.HasAddon({0})'.format(TRAKTID[who]['plugin'])))))


def trakt_it(do, who):
    if not os.path.exists(CONFIG.ADDON_DATA):
        os.makedirs(CONFIG.ADDON_DATA)
    if not os.path.exists(CONFIG.TRAKTFOLD):
        os.makedirs(CONFIG.TRAKTFOLD)
    if who == 'all':
        for log in TRAKTID:
            if _installed(log):
                try:
                    update_trakt(do, log)
                except Exception as e:
                    logging.log('[Trakt Data] {0} ({1}) failed: {2}'.format(log, do, e),
                                level=xbmc.LOGERROR)
            else:
                logging.log('[Trakt Data] {0} is not installed'.format(TRAKTID[log]['name']),
                            level=xbmc.LOGDEBUG)
        if do == 'update':
            CONFIG.set_setting('traktnextsave', str(tools.get_date(days=3, formatted=True)))
    elif who in TRAKTID:
        update_trakt(do, who)


def clear_saved(who, over=False):
    if who == 'all':
        for trakt in TRAKTID:
            clear_saved(trakt, True)
    elif who in TRAKTID:
        file = TRAKTID[who]['file']
        if os.path.exists(file):
            os.remove(file)
            logging.log_notify('[COLOR {0}]{1}[/COLOR]'.format(CONFIG.COLOR1, TRAKTID[who]['name']),
                               '[COLOR {0}]Trakt Data: Removed![/COLOR]'.format(CONFIG.COLOR2),
                               2000, TRAKTID[who]['icon'])
        CONFIG.set_setting(TRAKTID[who]['saved'], '')
    if not over:
        xbmc.executebuiltin('Container.Refresh()')


def update_trakt(do, who):
    if who not in TRAKTID:
        return
    info = TRAKTID[who]
    file = info['file']
    data = info['data']
    addonid = tools.get_addon_by_id(info['plugin'])
    saved = info['saved']
    default = info['default']
    name = info['name']
    icon = info['icon']

    if not addonid:
        logging.log('[Trakt Data] Addon not available: {0}'.format(info['plugin']),
                    level=xbmc.LOGERROR)
        return

    if do == 'update':
        try:
            user = addonid.getSetting(default) if default else ''
            has_any = any(addonid.getSetting(setting) for setting in data)
            if not has_any:
                return
            root = ElementTree.Element(saved)
            for setting in data:
                trakt = ElementTree.SubElement(root, 'trakt')
                ElementTree.SubElement(trakt, 'id').text = setting
                ElementTree.SubElement(trakt, 'value').text = addonid.getSetting(setting) or ''
            ElementTree.ElementTree(root).write(file, encoding='utf-8')
            CONFIG.set_setting(saved, user or '')
            logging.log('[Trakt Data] Saved for {0}'.format(name), level=xbmc.LOGINFO)
        except Exception as e:
            logging.log('[Trakt Data] Unable to Update {0} ({1})'.format(who, str(e)),
                        level=xbmc.LOGERROR)
    elif do == 'restore':
        if os.path.exists(file):
            try:
                tree = ElementTree.parse(file)
                root = tree.getroot()
                restored = 0
                for setting in root.findall('trakt'):
                    id_node = setting.find('id')
                    val_node = setting.find('value')
                    if id_node is None or val_node is None or not id_node.text or val_node.text is None:
                        continue
                    addonid.setSetting(id_node.text, val_node.text)
                    restored += 1
                user = addonid.getSetting(default) if default else ''
                CONFIG.set_setting(saved, user or '')
                logging.log('[Trakt Data] Restored {0} keys for {1}'.format(restored, name),
                            level=xbmc.LOGINFO)
            except Exception as e:
                logging.log('[Trakt Data] Unable to Restore {0} ({1})'.format(who, str(e)),
                            level=xbmc.LOGERROR)
        else:
            logging.log('[Trakt Data] No saved file for {0}'.format(name), level=xbmc.LOGDEBUG)
    elif do == 'clearaddon':
        changed = False
        for setting in data:
            try:
                addonid.setSetting(setting, '')
                changed = True
            except Exception:
                pass
        if changed:
            logging.log_notify('[COLOR {0}]{1}[/COLOR]'.format(CONFIG.COLOR1, name),
                               '[COLOR {0}]Trakt Data: Cleared![/COLOR]'.format(CONFIG.COLOR2),
                               2000, icon)
    xbmc.executebuiltin('Container.Refresh()')


def auto_update(who):
    if who == 'all':
        for log in TRAKTID:
            if _installed(log):
                auto_update(log)
        CONFIG.set_setting('traktnextsave', str(tools.get_date(days=3, formatted=True)))
    elif who in TRAKTID and _installed(who):
        update_trakt('update', who)


def import_list(who):
    if who == 'all':
        for log in TRAKTID:
            import_list(log)
    elif who in TRAKTID and os.path.exists(TRAKTID[who]['file']):
        file = TRAKTID[who]['file']
        addonid = tools.get_addon_by_id(TRAKTID[who]['plugin'])
        if not addonid:
            return
        try:
            tree = ElementTree.parse(file)
            for setting in tree.getroot().findall('trakt'):
                id_node = setting.find('id')
                val_node = setting.find('value')
                if id_node is None or val_node is None or not id_node.text or val_node.text is None:
                    continue
                addonid.setSetting(id_node.text, val_node.text)
            logging.log_notify('[COLOR {0}]{1}[/COLOR]'.format(CONFIG.COLOR1, TRAKTID[who]['name']),
                               '[COLOR {0}]Trakt Data: Imported![/COLOR]'.format(CONFIG.COLOR2))
        except Exception as e:
            logging.log('[Trakt Data] Import failed for {0}: {1}'.format(who, e),
                        level=xbmc.LOGERROR)


def activate_trakt(who):
    if who in TRAKTID and _installed(who):
        act = TRAKTID[who]['activate']
        if act:
            xbmc.executebuiltin(act)
        else:
            addon = tools.get_addon_by_id(TRAKTID[who]['plugin'])
            if addon:
                addon.openSettings()

        check = 0
        while not trakt_user(who) and check < 30:
            check += 1
            time.sleep(10)
    xbmc.executebuiltin('Container.Refresh()')
