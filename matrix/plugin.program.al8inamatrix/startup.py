################################################################################
#  Al8inA Matrix Wizard - startup service                                      #
#  Based on OpenWizard (c) 2019 drinfernoo, GPL v2+. See LICENSE.              #
################################################################################

import os
import time

import xbmc
import xbmcgui

from resources.libs.common.config import CONFIG
from resources.libs import check
from resources.libs import clear
from resources.libs import db
from resources.libs import pvr
from resources.libs import startflags
from resources.libs import firstrun
from resources.libs import widgetwarm
from resources.libs.common import logging
from resources.libs.common import tools
from resources.libs.gui import window

DEFER_SECONDS = 45        # heavy clean-up waits this long after the interface is ready
UI_READY_TIMEOUT = 25    # seconds to wait for Kodi's interface (home window) before showing anything

monitor = None  # created in run-time below and released at the end, so Kodi does not warn about classes left in memory


def wait_for_video():
    """Stay out of the way while a video is playing. Returns False if Kodi is shutting down."""
    while xbmc.Player().isPlayingVideo():
        if monitor.waitForAbort(2):
            return False
    return not monitor.abortRequested()


def wait_for_ui():
    """Wait until the interface is really up. Two situations:
    - Kodi is starting (startup animation / skin still loading, e.g. after a Fresh): wait for a quiet Home window,
      anything opened earlier is closed again by Kodi - that is why the menus used to 'hide'.
    - the add-on was just installed while Kodi is running (the user is in the add-on browser, not on Home):
      the interface is already up, so show the first-run window IMMEDIATELY.
    Returns False if Kodi is shutting down."""
    stable = 0
    waited = 0
    while waited < UI_READY_TIMEOUT:
        if monitor.abortRequested():
            return False
        starting = xbmc.getCondVisibility('Window.IsActive(startup)')
        busy = (xbmc.getCondVisibility('Window.IsActive(busydialog)')
                or xbmc.getCondVisibility('Window.IsActive(busydialognocancel)'))
        at_home = xbmc.getCondVisibility('Window.IsVisible(home)')
        if starting or busy:
            ready_after = None
        elif at_home:
            ready_after = 3 if not xbmc.getCondVisibility('System.HasModalDialog') else None
        else:
            ready_after = 1                  # some other window is showing: Kodi is up and running
        stable = stable + 1 if ready_after else 0
        if ready_after and stable >= ready_after:
            break
        if monitor.waitForAbort(1):
            return False
        waited += 1
    return not monitor.abortRequested()


def auto_install_repo():
    if os.path.exists(os.path.join(CONFIG.ADDONS, CONFIG.REPOID)):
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
    if not tools.open_url(url, check=True):
        return

    progress_dialog = xbmcgui.DialogProgress()
    progress_dialog.create(CONFIG.ADDONTITLE, 'Downloading Repo...' + '\n' + 'Please Wait')
    tools.ensure_folders(CONFIG.PACKAGES)
    lib = os.path.join(CONFIG.PACKAGES, installzip)
    tools.remove_file(lib)
    from resources.libs.downloader import Downloader
    from resources.libs import extract
    Downloader().download(url, lib)
    extract.all(lib, CONFIG.ADDONS)
    try:
        repoxml = os.path.join(CONFIG.ADDONS, CONFIG.REPOID, 'addon.xml')
        reponame = ElementTree.parse(repoxml).getroot().get('name')
        logging.log_notify("{0}".format(reponame), "[COLOR {0}]Add-on updated[/COLOR]".format(CONFIG.COLOR2),
                           icon=os.path.join(CONFIG.ADDONS, CONFIG.REPOID, 'icon.png'))
    except Exception as e:
        logging.log(str(e), level=xbmc.LOGERROR)
    db.addon_database(CONFIG.REPOID, 1)
    progress_dialog.close()
    xbmc.sleep(500)


def installed_build_check():
    if CONFIG.get_setting('installed') == 'true':
        if CONFIG.get_setting('keeptrakt') == 'true':
            from resources.libs import traktit
            traktit.trakt_it('restore', 'all')
        CONFIG.clear_setting('install')
        if not CONFIG.get_setting('buildname'):
            # a backup was restored (or a build installed outside the wizard): never offer the online builds
            CONFIG.set_setting('installed', 'ignored')


def build_update_due():
    now = time.time()
    try:
        due = time.mktime(time.strptime(CONFIG.get_setting('nextbuildcheck'), "%Y-%m-%d %H:%M:%S"))
    except (ValueError, TypeError, OverflowError):
        return True
    # a stored date further away than UPDATECHECK days (e.g. left over from an older setting) must not postpone the check
    due = min(due, now + float(CONFIG.UPDATECHECK) * 86400)
    return now >= due


def _safe(label, func, *args):
    """One failing step must never stop the following ones (or leave a half-shown interface)."""
    try:
        return func(*args)
    except Exception as e:
        logging.log("[Startup] {0} failed: {1}".format(label, e), level=xbmc.LOGERROR)


def ui_flow(just_installed):
    # B. Everything below shows windows: wait until Kodi's interface is really ready
    if not wait_for_ui():
        return
    _safe('path check', check.check_paths)

    # 0. Back from a plain Fresh Start: just show the wizard menu and stay there. No PVR / build prompt yet, so a
    #    build or a backup can be chosen from the menu first.
    if startflags.pop('open_menu'):
        if CONFIG.get_setting('first_install') == 'true':
            _safe('save data window', window.show_save_data_settings)
        window.open_builds_menu(monitor, mode=None)
        return

    # 2. PVR IPTV Simple Client: asked on the first display after every build (re)install / Fresh Start
    if pvr.is_pending():
        _safe('PVR prompt', pvr.ask_and_install, monitor)

    # 1+3. Build / backup just installed: only the PVR question above, nothing else (no first-run window, no list of
    #      online builds). Otherwise: first run + 'no build installed' prompt (also reachable from default.py).
    open_builds = False
    buildname = CONFIG.get_setting('buildname')
    if just_installed and not buildname:
        logging.log("[Startup] Backup/build installed outside the wizard: online build prompt skipped", level=xbmc.LOGINFO)
        CONFIG.set_setting('first_install', 'false')
    elif not buildname:
        open_builds = _safe('first run', firstrun.run)
    elif build_update_due():
        logging.log("[Build Update] Checking '{0}' (installed v{1})".format(buildname, CONFIG.get_setting('buildversion')), level=xbmc.LOGINFO)
        _safe('build update check', check.check_build_update)
    else:
        logging.log("[Build Update] Next check: {0}".format(CONFIG.get_setting('nextbuildcheck')), level=xbmc.LOGINFO)

    # 4. The user chose "Build Menu": open it LAST and make sure it stays open
    if open_builds:
        window.open_builds_menu(monitor)



def deferred_maintenance():
    """Heavy clean-up (cache, packages, thumbnails: file deletion + database work) runs only AFTER the home screen and
    its widgets have loaded; at the very start it competes with them for disk and for the thumbnails database."""
    if monitor.waitForAbort(DEFER_SECONDS):
        return
    if not wait_for_video():
        return
    _safe('auto clean', clear.auto_clean)       # Settings > Maintenance > Auto Clean On Startup


def run():
    if not wait_for_video():
        return

    tools.ensure_folders()

    # Home widgets: start loading them in the background at once (see widgetwarm.py)
    _safe('widget warm', widgetwarm.start)

    # A. Silent work first: it needs no interface, so it is done before anything can be shown
    if os.path.exists(os.path.join(CONFIG.USERDATA, 'build_binaries.txt')):
        from resources.libs import restore
        _safe('restore binaries', restore.restore, 'binaries')
    _safe('plugin cleanup', clear.startup_plugin_cleanup)   # Settings > Maintenance > Clear Plugin Data on Startup
    if CONFIG.AUTOINSTALL == 'Yes':
        _safe('repo auto-install', auto_install_repo)
    just_installed = CONFIG.get_setting('installed') == 'true'   # first start after a build / backup install
    if just_installed:
        _safe('post-install restore', installed_build_check)

    ui_flow(just_installed)
    deferred_maintenance()

try:
    monitor = xbmc.Monitor()
    run()
except Exception as e:  # a service must never crash Kodi's startup
    logging.log("[Startup] Unexpected error: {0}".format(e), level=xbmc.LOGERROR)
finally:
    monitor = None
