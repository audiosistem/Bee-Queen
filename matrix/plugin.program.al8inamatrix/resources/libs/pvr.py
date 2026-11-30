################################################################################
#  Al8inA Matrix Wizard - PVR IPTV Simple Client prompt                        #
#                                                                              #
#  Every time a build is (re)installed or Kodi is reset (Fresh Start) a flag   #
#  file is written. On the next first display of the interface the user is     #
#  asked, ONCE per flag, whether to install / enable pvr.iptvsimple.           #
#  The flag lives in the wizard's own addon_data folder, which a Fresh Start   #
#  never wipes and which does not depend on settings.xml being preserved.      #
################################################################################

import json
import os

import xbmc
import xbmcgui

from resources.libs.common import logging
from resources.libs.common.config import CONFIG

PVR_ADDON = 'pvr.iptvsimple'
PVR_WAIT_SECONDS = 120   # how long to wait for Kodi to finish installing the client


def _flag():
    return os.path.join(CONFIG.PLUGIN_DATA, 'pvr_prompt.flag')


def mark_pending():
    """Call after a build install / Fresh Start: the next start must ask about the PVR client."""
    try:
        if not os.path.isdir(CONFIG.PLUGIN_DATA):
            os.makedirs(CONFIG.PLUGIN_DATA)
        with open(_flag(), 'w') as f:
            f.write('1')
    except Exception as e:
        logging.log("[PVR] Could not write flag: {0}".format(e), level=xbmc.LOGERROR)


def is_pending():
    return os.path.exists(_flag())


def clear_pending():
    try:
        os.remove(_flag())
    except OSError:
        pass


def _is_installed():
    return bool(xbmc.getCondVisibility('System.HasAddon({0})'.format(PVR_ADDON)))


def _is_enabled():
    """True only when the add-on exists AND is enabled."""
    if not _is_installed():
        return False
    try:
        r = json.loads(xbmc.executeJSONRPC(json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.GetAddonDetails',
            'params': {'addonid': PVR_ADDON, 'properties': ['enabled']}})))
        return bool(r.get('result', {}).get('addon', {}).get('enabled'))
    except Exception:
        return False


def _enable():
    xbmc.executeJSONRPC(json.dumps({
        'jsonrpc': '2.0', 'id': 1, 'method': 'Addons.SetAddonEnabled',
        'params': {'addonid': PVR_ADDON, 'enabled': True}}))


def ask_and_install(monitor):
    """The only question the user sees is KODI's own 'ADD-ON REQUIRED - IPTV Simple Client' dialog, raised by
    InstallAddon. The wizard shows no question of its own. Asked once per build / backup install."""
    if not is_pending():
        return True

    clear_pending()                         # asked once per install

    if _is_enabled():
        return True

    if not _is_installed():
        logging.log("[PVR] Requesting {0} (Kodi asks the user)".format(PVR_ADDON), level=xbmc.LOGINFO)
        xbmc.executebuiltin('InstallAddon({0})'.format(PVR_ADDON))
        # wait for the user's Yes + the download; on No nothing is installed and we simply stop after the wait
        for _ in range(PVR_WAIT_SECONDS):
            if _is_installed():
                break
            if monitor.waitForAbort(1):
                return False
        if not _is_installed():
            return True

    for _ in range(10):                     # the add-on may need a moment before it can be enabled
        _enable()
        if monitor.waitForAbort(1):
            return False
        if _is_enabled():
            logging.log("[PVR] {0} enabled".format(PVR_ADDON), level=xbmc.LOGINFO)
            break
    return True
