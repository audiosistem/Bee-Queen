################################################################################
#      Al8inA Wizard - Debrid / resolver credential preservation                #
#                                                                              #
#  Covers Real-Debrid, AllDebrid, Premiumize, TorBox, OffCloud and related      #
#  resolver accounts across the add-ons shipped with current BQ builds.         #
################################################################################

import xbmc
import os
from xml.etree import ElementTree

from resources.libs.common.config import CONFIG
from resources.libs.common import logging
from resources.libs.common import tools

ORDER = ['resolveurl', 'tmdbmoviesrd', 'ad', 'pm']

RESOLVER_DATA = [
    'RealDebridResolver_token', 'RealDebridResolver_refresh',
    'RealDebridResolver_client_id', 'RealDebridResolver_client_secret',
    'RealDebridResolver_enabled',
    'AllDebridResolver_token', 'AllDebridResolver_enabled',
    'PremiumizeMeResolver_token', 'PremiumizeMeResolver_enabled',
    'TorBoxResolver_apikey', 'TorBoxResolver_user', 'TorBoxResolver_enabled',
    'DebridLinkResolver_token', 'DebridLinkResolver_refresh',
    'DebridLinkResolver_client_id',
    'OffCloudResolver_user', 'OffCloudResolver_apikey',
    'BoxbitResolver_token', 'BoxbitResolver_uuid',
    'RPnetResolver_username', 'RPnetResolver_password',
    'SimplyDebridResolver_username', 'SimplyDebridResolver_password',
    'MegaDebridResolver_username', 'MegaDebridResolver_password',
    'LinkSnappyResolver_username', 'LinkSnappyResolver_password',
    'CocoLeechResolver_user', 'CocoLeechResolver_apikey',
    'twocaptcha_key',
]

DEBRIDID = {
    'resolveurl': {
        'name': 'ResolveURL Debrid', 'plugin': 'script.module.resolveurl',
        'saved': 'resolveurl', 'path': os.path.join(CONFIG.ADDONS, 'script.module.resolveurl'),
        'icon': '', 'fanart': '',
        'file': os.path.join(CONFIG.DEBRIDFOLD, 'resolveurl'),
        'default': 'RealDebridResolver_token', 'data': RESOLVER_DATA,
        'activate': ''},
    'ad': {
        # Legacy SaveData.zip entry: now bound to the real AllDebrid key in ResolveURL.
        'name': 'AllDebrid', 'plugin': 'script.module.resolveurl',
        'saved': 'ad', 'path': os.path.join(CONFIG.ADDONS, 'script.module.resolveurl'),
        'icon': '', 'fanart': '',
        'file': os.path.join(CONFIG.DEBRIDFOLD, 'ad'),
        'default': 'AllDebridResolver_token',
        'data': ['AllDebridResolver_token', 'AllDebridResolver_enabled'], 'activate': ''},
    'pm': {
        'name': 'Premiumize', 'plugin': 'script.module.resolveurl',
        'saved': 'pm', 'path': os.path.join(CONFIG.ADDONS, 'script.module.resolveurl'),
        'icon': '', 'fanart': '',
        'file': os.path.join(CONFIG.DEBRIDFOLD, 'pm'),
        'default': 'PremiumizeMeResolver_token',
        'data': ['PremiumizeMeResolver_token', 'PremiumizeMeResolver_enabled'], 'activate': ''},
    'tmdbmoviesrd': {
        'name': 'TMDb Movies Debrid', 'plugin': 'plugin.video.tmdbmovies',
        'saved': 'tmdbmoviesrd',
        'path': os.path.join(CONFIG.ADDONS, 'plugin.video.tmdbmovies'),
        'icon': os.path.join(CONFIG.ADDONS, 'plugin.video.tmdbmovies', 'icon.png'),
        'fanart': os.path.join(CONFIG.ADDONS, 'plugin.video.tmdbmovies', 'fanart.jpg'),
        'file': os.path.join(CONFIG.DEBRIDFOLD, 'tmdbmovies_rd'), 'default': 'rd_api_key',
        'data': ['rd_api_key', 'pm_api_key', 'oc_api_key', 'torbox_api_key',
                 'easynews_direct_user', 'easynews_direct_pass',
                 'torrserver_user', 'torrserver_pass'],
        'activate': ''},
}


def _installed(who):
    info = DEBRIDID.get(who)
    if not info:
        return False
    if not info['plugin']:
        return False
    return (os.path.exists(info['path']) or
            bool(xbmc.getCondVisibility('System.HasAddon({0})'.format(info['plugin']))))


def debrid_user(who):
    if who in DEBRIDID and DEBRIDID[who]['default']:
        addon = tools.get_addon_by_id(DEBRIDID[who]['plugin'])
        if addon:
            try:
                return addon.getSetting(DEBRIDID[who]['default'])
            except Exception:
                return ''
    return ''


def _has_credentials(who, addon):
    for key in DEBRIDID[who]['data']:
        try:
            if addon.getSetting(key):
                return True
        except Exception:
            continue
    return False


def debrid_it(do, who):
    if do in ('update', 'restore') and not CONFIG.keep_credential('debrid'):
        logging.log('[Debrid Data] Save credentials opt-in OFF: {0} skipped'.format(do),
                    level=xbmc.LOGDEBUG)
        return
    if not os.path.exists(CONFIG.DEBRIDFOLD):
        os.makedirs(CONFIG.DEBRIDFOLD)
    if who == 'all':
        for item in DEBRIDID:
            if _installed(item):
                try:
                    update_debrid(do, item)
                except Exception as e:
                    logging.log('[Debrid Data] {0} ({1}) failed: {2}'.format(item, do, e),
                                level=xbmc.LOGERROR)
        if do == 'update':
            CONFIG.set_setting('debridnextsave', str(tools.get_date(days=3, formatted=True)))
    elif who in DEBRIDID:
        update_debrid(do, who)


def update_debrid(do, who):
    if who not in DEBRIDID:
        return
    info = DEBRIDID[who]
    if not info['data'] or not info['plugin']:
        return
    addon = tools.get_addon_by_id(info['plugin'])
    if not addon:
        logging.log('[Debrid Data] Addon not available: {0}'.format(info['plugin']),
                    level=xbmc.LOGERROR)
        return
    try:
        if do == 'update':
            if not _has_credentials(who, addon):
                return
            root = ElementTree.Element(info['saved'])
            for s_id in info['data']:
                item = ElementTree.SubElement(root, 'debrid')
                ElementTree.SubElement(item, 'id').text = s_id
                val = ElementTree.SubElement(item, 'value')
                val.text = addon.getSetting(s_id) or ''
            ElementTree.ElementTree(root).write(info['file'], encoding='utf-8')
            if info['default']:
                CONFIG.set_setting(info['saved'], addon.getSetting(info['default']) or '')
            logging.log('[Debrid Data] Saved for {0}'.format(info['name']), level=xbmc.LOGINFO)
        elif do == 'restore' and os.path.exists(info['file']):
            tree = ElementTree.parse(info['file'])
            restored = 0
            for setting in tree.getroot().findall('debrid'):
                id_node = setting.find('id')
                val_node = setting.find('value')
                if id_node is None or val_node is None or not id_node.text or val_node.text is None:
                    continue
                addon.setSetting(id_node.text, val_node.text)
                restored += 1
            if info['default']:
                CONFIG.set_setting(info['saved'], addon.getSetting(info['default']) or '')
            logging.log('[Debrid Data] Restored {0} keys for {1}'.format(restored, info['name']),
                        level=xbmc.LOGINFO)
        elif do == 'clearaddon':
            changed = False
            for s_id in info['data']:
                try:
                    addon.setSetting(s_id, '')
                    changed = True
                except Exception:
                    pass
            if changed:
                logging.log('[Debrid Data] Cleared addon credentials for {0}'.format(info['name']),
                            level=xbmc.LOGINFO)
    except Exception as e:
        logging.log('[Debrid Data] Unable to {0} {1}: {2}'.format(do, who, e),
                    level=xbmc.LOGERROR)


def auto_update(who):
    """Save all debrid credentials present in installed add-ons (pre-wipe)."""
    if not CONFIG.keep_credential('debrid'):
        return
    if who == 'all':
        for item in DEBRIDID:
            if _installed(item):
                auto_update(item)
        CONFIG.set_setting('debridnextsave', str(tools.get_date(days=3, formatted=True)))
    elif who in DEBRIDID and _installed(who):
        update_debrid('update', who)


def import_list(who):
    """Import saved debrid XML directly into an add-on (without writing saved markers)."""
    if not CONFIG.keep_credential('debrid'):
        return
    if who == 'all':
        for item in DEBRIDID:
            import_list(item)
    elif who in DEBRIDID and os.path.exists(DEBRIDID[who]['file']):
        info = DEBRIDID[who]
        addon = tools.get_addon_by_id(info['plugin'])
        if not addon:
            return
        try:
            tree = ElementTree.parse(info['file'])
            for setting in tree.getroot().findall('debrid'):
                id_node = setting.find('id')
                val_node = setting.find('value')
                if id_node is not None and val_node is not None and id_node.text and val_node.text is not None:
                    addon.setSetting(id_node.text, val_node.text)
            logging.log_notify('[COLOR {0}]{1}[/COLOR]'.format(CONFIG.COLOR1, info['name']),
                               '[COLOR {0}]Debrid Data: Imported![/COLOR]'.format(CONFIG.COLOR2))
        except Exception as e:
            logging.log('[Debrid Data] Import failed for {0}: {1}'.format(who, e),
                        level=xbmc.LOGERROR)


def clear_saved(who, over=False):
    if who == 'all':
        for item in DEBRIDID:
            clear_saved(item, True)
    elif who in DEBRIDID:
        file = DEBRIDID[who]['file']
        if os.path.exists(file):
            os.remove(file)
            logging.log_notify('[COLOR {0}]{1}[/COLOR]'.format(CONFIG.COLOR1, DEBRIDID[who]['name']),
                               '[COLOR {0}]Debrid Data: Removed![/COLOR]'.format(CONFIG.COLOR2))
        CONFIG.set_setting(DEBRIDID[who]['saved'], '')
    if not over:
        xbmc.executebuiltin('Container.Refresh()')


def activate_debrid(who):
    if who in DEBRIDID and DEBRIDID[who]['plugin']:
        act = DEBRIDID[who]['activate']
        if act:
            xbmc.executebuiltin(act)
        else:
            addon = tools.get_addon_by_id(DEBRIDID[who]['plugin'])
            if addon:
                addon.openSettings()
