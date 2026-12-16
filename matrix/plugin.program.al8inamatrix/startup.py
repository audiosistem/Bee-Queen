################################################################################
#      Copyright (C) 2019 drinfernoo                                           #
#      Modified for Al8inA Matrix Wizard - Auto Install PVR IPTV Simple              #
################################################################################

import xbmc
import xbmcgui
import os
import time

from resources.libs.common.config import CONFIG
from resources.libs import clear
from resources.libs import check
from resources.libs import db
from resources.libs.gui import window
from resources.libs.common import logging
from resources.libs.common import tools

PVR_ADDON = 'pvr.iptvsimple'
BUILD_DELAY = 30  # seconds; let Kodi finish loading widgets before touching the network


def _safe(step, func, *args, **kwargs):
    """Run one startup step; a failure must never stop the remaining steps."""
    try:
        return func(*args, **kwargs)
    except Exception as e:
        logging.log("[Startup] {0} failed: {1}".format(step, e), level=xbmc.LOGERROR)
        return None


def _wait(seconds):
    """Sleep, but abort immediately when Kodi is closing."""
    return xbmc.Monitor().waitForAbort(seconds)


def install_pvr_simple():
    if xbmc.getCondVisibility('System.HasAddon({0})'.format(PVR_ADDON)):
        logging.log("[PVR Auto-Install] Add-on {0} is already installed.".format(PVR_ADDON), level=xbmc.LOGINFO)
        return

    logging.log("[PVR Auto-Install] Add-on {0} was not found. Starting installation...".format(PVR_ADDON), level=xbmc.LOGINFO)
    xbmc.executebuiltin('InstallAddon({0})'.format(PVR_ADDON))

    # poll instead of a fixed sleep: enables the add-on as soon as it exists
    enabled = False
    for _ in range(20):
        if _wait(1):
            return
        if xbmc.getCondVisibility('System.HasAddon({0})'.format(PVR_ADDON)):
            enabled = True
            break

    if not enabled:
        logging.log("[PVR Auto-Install] Installation did not finish in time.", level=xbmc.LOGWARNING)
        return

    cmd = '{"jsonrpc":"2.0","method":"Addons.SetAddonEnabled","params":{"addonid":"%s","enabled":true},"id":1}' % PVR_ADDON
    xbmc.executeJSONRPC(cmd)
    logging.log("[PVR Auto-Install] Enable command sent.", level=xbmc.LOGINFO)


def auto_install_repo():
    if os.path.exists(os.path.join(CONFIG.ADDONS, CONFIG.REPOID)):
        return
    if CONFIG.AUTOINSTALL != 'Yes' or not CONFIG.REPOID:
        return

    response = tools.open_url(CONFIG.REPOADDONXML)
    if not response:
        return

    from xml.etree import ElementTree

    root = ElementTree.fromstring(response.text)
    repoversion = [tag.get('version') for tag in root.findall('addon') if tag.get('id') == CONFIG.REPOID]
    if not repoversion:
        return

    installzip = '{0}-{1}.zip'.format(CONFIG.REPOID, repoversion[0])
    url = CONFIG.REPOZIPURL + installzip
    repo_response = tools.open_url(url, check=True)
    if not repo_response:
        return

    progress_dialog = xbmcgui.DialogProgress()
    progress_dialog.create(CONFIG.ADDONTITLE, 'Downloading Repo...' + '\n' + 'Please Wait')
    tools.ensure_folders(CONFIG.PACKAGES)
    lib = os.path.join(CONFIG.PACKAGES, installzip)
    tools.remove_file(lib)
    from resources.libs.downloader import Downloader
    from resources.libs import extract
    if not Downloader().download(url, lib):
        progress_dialog.close()
        logging.log('Repository download failed, install aborted', level=xbmc.LOGERROR)
        return
    extract.all(lib, CONFIG.ADDONS)
    try:
        repoxml = os.path.join(CONFIG.ADDONS, CONFIG.REPOID, 'addon.xml')
        root = ElementTree.parse(repoxml).getroot()
        reponame = root.get('name')
        logging.log_notify("{0}".format(reponame), "[COLOR {0}]Add-on updated[/COLOR]".format(CONFIG.COLOR2),
                           icon=os.path.join(CONFIG.ADDONS, CONFIG.REPOID, 'icon.png'))
    except Exception as e:
        logging.log(str(e), level=xbmc.LOGERROR)
    db.addon_database(CONFIG.REPOID, 1)
    progress_dialog.close()


def installed_build_check():
    if CONFIG.get_setting('installed') == 'true':
        if CONFIG.get_setting('keeptrakt') == 'true':
            from resources.libs import traktit
            traktit.trakt_it('restore', 'all')
        CONFIG.clear_setting('install')


def check_for_video():
    monitor = xbmc.Monitor()
    player = xbmc.Player()
    while player.isPlayingVideo():
        if monitor.waitForAbort(1):
            return


def build_update_due():
    try:
        nextcheck = CONFIG.get_setting('nextbuildcheck') or '2019-01-01 00:00:00'
        return time.mktime(time.strptime(nextcheck, "%Y-%m-%d %H:%M:%S")) <= time.time()
    except (ValueError, TypeError, OverflowError):
        return True


# --- WIZARD STARTUP LOGIC ---

check_for_video()

_safe('folders', tools.ensure_folders)
_safe('paths', check.check_paths)

# 0. Automatic clean-up (respects the "Auto Clean On Startup" settings)
_safe('auto clean', clear.auto_clean)

# 0b. Always empty addons/temp; wipe userdata/Thumbnails only when due (thumbsfreq).
# db_too=True so the Textures DB is emptied together with the files: deleting the
# files alone leaves DB rows pointing at missing images (failed texture loads,
# artwork regenerated from scratch on every boot).
_safe('addons temp clean', clear.clear_addons_temp)
if CONFIG.AUTOTHUMBS == 'true' and clear.thumbs_due():
    _safe('thumbnails clean', clear.clear_all_thumbs_startup, db_too=True, notify=False)

# 1. First install: save data settings
if CONFIG.get_setting('first_install') == 'true':
    _safe('first install', window.show_save_data_settings)

# 2. Build prompt - only while no build was installed/ignored
#    (it used to hit the build file over the network on every single boot)
if CONFIG.get_setting('installed') == 'false':
    if _safe('build file check', tools.open_url, CONFIG.BUILDFILE, check=True):
        _safe('build prompt', window.show_build_prompt)

# 3. Auto install repo
_safe('repo install', auto_install_repo)

# 4. Restore binaries (if the file exists)
binarytxt = os.path.join(CONFIG.USERDATA, 'build_binaries.txt')
if os.path.exists(binarytxt):
    from resources.libs import restore
    _safe('binaries restore', restore.restore, 'binaries')

# 5. Installed build: save data restore + PVR
if CONFIG.get_setting('installed') == 'true':
    logging.log("[Build Status] Build is active. Checking PVR...", level=xbmc.LOGINFO)
    _safe('installed build check', installed_build_check)
    _safe('pvr install', install_pvr_simple)

# 6. Build update check - delayed so it does not compete with Kodi's startup I/O
if CONFIG.get_setting('buildname') and build_update_due():
    if not _wait(BUILD_DELAY):
        _safe('build update check', check.check_build_update)
elif not CONFIG.get_setting('buildname'):
    logging.log("[Startup] No build configured in wizard settings (buildname empty); build update check skipped.", level=xbmc.LOGINFO)

# NOTE: the previous version also wiped every thumbnail on every Kodi shutdown.
# Thumbnails are now cleaned at startup (when "Clear Old Thumbs on Startup" is enabled)
# and can also be cleared manually from Maintenance > Cleaning Tools.
