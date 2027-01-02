################################################################################
#      Copyright (C) 2019 drinfernoo                                           #
#      Modified for Al8inA matrix Wizard - Auto Install PVR IPTV Simple              #
################################################################################

import xbmc
import xbmcgui
import os
import re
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
PVR_INSTALL_TIMEOUT = 180  # seconds; InstallAddon from a repo took ~80 s in practice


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


def _wait_gui_settled(timeout=120):
    """Asteapta pana interfata e stabila (Home vizibil, fara containere in
    incarcare, fara alt dialog modal) timp de 3 secunde consecutive. Previne
    disparitia prompturilor (PVR/update) cand un skin-reload sau widgeturile
    de pornire inchideau dialogul inainte de alegerea utilizatorului."""
    stable = 0
    waited = 0
    while waited < timeout:
        if _wait(1):
            return False
        waited += 1
        try:
            home_ok = xbmc.getCondVisibility('Window.IsVisible(Home)')
            busy = xbmc.getCondVisibility('Container.IsUpdating')
            modal = xbmc.getCondVisibility('System.HasActiveModalDialog')
        except Exception:
            return False
        if home_ok and not busy and not modal:
            stable += 1
            if stable >= 3:
                logging.log("[Startup] GUI settled after {0}s; dialogs are safe to show".format(waited), level=xbmc.LOGINFO)
                return True
        else:
            stable = 0
    logging.log("[Startup] GUI settle timeout ({0}s); continuing anyway".format(timeout), level=xbmc.LOGWARNING)
    return False


def install_pvr_simple():
    if xbmc.getCondVisibility('System.HasAddon({0})'.format(PVR_ADDON)):
        logging.log("[PVR Auto-Install] Add-on {0} is already installed.".format(PVR_ADDON), level=xbmc.LOGINFO)
        return

    logging.log("[PVR Auto-Install] Add-on {0} was not found. Starting installation...".format(PVR_ADDON), level=xbmc.LOGINFO)
    _wait_gui_settled()
    started = time.time()
    xbmc.executebuiltin('InstallAddon({0})'.format(PVR_ADDON))

    # poll instead of a fixed sleep: enables the add-on as soon as it exists
    enabled = False
    for _ in range(PVR_INSTALL_TIMEOUT):
        if _wait(1):
            return
        if xbmc.getCondVisibility('System.HasAddon({0})'.format(PVR_ADDON)):
            enabled = True
            break

    if not enabled:
        logging.log("[PVR Auto-Install] Installation did not finish within {0}s.".format(PVR_INSTALL_TIMEOUT), level=xbmc.LOGERROR)
        return

    cmd = '{"jsonrpc":"2.0","method":"Addons.SetAddonEnabled","params":{"addonid":"%s","enabled":true},"id":1}' % PVR_ADDON
    xbmc.executeJSONRPC(cmd)
    logging.log("[PVR Auto-Install] Installed in {0:.0f}s; enable command sent.".format(time.time() - started), level=xbmc.LOGINFO)


def clean_pending_wipe():
    """Delete leftovers of a previous fresh install that could not be removed because
    Kodi still had them locked (install.wipe() writes 'path|mtime' lines to
    userdata/al8ina_pending_wipe.txt). A path is only removed when its mtime is still
    the recorded one - a fresh copy extracted afterwards is never touched."""
    import shutil
    pending = os.path.join(CONFIG.USERDATA, 'al8ina_pending_wipe.txt')
    if not os.path.isfile(pending):
        return
    try:
        with open(pending, 'r', encoding='utf-8') as f:
            lines = [l.rstrip('\n') for l in f if l.strip()]
    except OSError as e:
        logging.log("[Pending Wipe] cannot read list: {0}".format(e), level=xbmc.LOGWARNING)
        return
    remaining = []
    removed = 0
    for line in lines:
        path, _, mtime = line.rpartition('|')
        if not path or not os.path.exists(path):
            continue
        try:
            current = '{0:.0f}'.format(os.path.getmtime(path))
        except OSError:
            current = ''
        if mtime and current != mtime:
            continue  # replaced by a fresh copy since the failed delete
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
            removed += 1
        except Exception as e:
            remaining.append(line)
            logging.log("[Pending Wipe] still locked: {0} ({1})".format(path, e), level=xbmc.LOGDEBUG)
    if removed:
        logging.log("[Pending Wipe] removed {0} leftover item(s) from the previous install".format(removed), level=xbmc.LOGINFO)
    try:
        if remaining:
            with open(pending, 'w', encoding='utf-8') as f:
                f.write('\n'.join(remaining) + '\n')
        else:
            os.remove(pending)
    except OSError:
        pass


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
    """Restore all saved user credentials once after a build install/update."""
    if CONFIG.get_setting('installed') == 'true':
        from resources.libs import credman
        credman.restore()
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


def _parse_startup_mode(raw):
    """Selectable start-up scope (same pattern as script.stream.watcher):
    0=Complet (everything, previous behaviour), 1=Rapid (no network checks
    at start-up), 2=Minimal (no cleans/PVR/repo/build checks either).
    Accepts the enum index, a digit string or its label text; unknown -> 0."""
    if raw is None or isinstance(raw, bool):
        return 0
    if isinstance(raw, int):
        return raw if raw in (0, 1, 2) else 0
    s = str(raw).strip().lower()
    if not s:
        return 0
    if s.lstrip('-').isdigit():
        value = int(s)
        return value if value in (0, 1, 2) else 0
    if 'minimal' in s:
        return 2
    if 'rapid' in s or 'fast' in s:
        return 1
    return 0


def _startup_skip_terms():
    """User rubrics: step names to skip at start-up, e.g. 'pvr, buildcheck'."""
    terms = set()
    for i in (1, 2, 3):
        try:
            raw = CONFIG.get_setting('startup_skip_{0}'.format(i)) or ''
        except Exception:
            raw = ''
        for token in re.split(r"[\s,;|]+", str(raw).lower()):
            if token:
                terms.add(token)
    return terms


STARTUP_MODE = _parse_startup_mode(CONFIG.get_setting('startup_mode'))
STARTUP_SKIPS = _startup_skip_terms()
_RAPID_SKIP = ('repo', 'buildprompt', 'buildcheck')
_MINIMAL_EXTRA = ('clean', 'thumbs', 'pvr', 'binaries')


def _should_run(step):
    if step in STARTUP_SKIPS:
        return False
    if step == 'clean' and 'autoclean' in STARTUP_SKIPS:
        return False
    if STARTUP_MODE >= 1 and step in _RAPID_SKIP:
        return False
    if STARTUP_MODE >= 2 and step in _MINIMAL_EXTRA:
        return False
    return True


def _skipped(step):
    logging.log("[Startup Mode] '{0}' skipped (mode={1}, skips={2})".format(
        step, STARTUP_MODE, sorted(STARTUP_SKIPS)), level=xbmc.LOGINFO)


# --- WIZARD STARTUP LOGIC ---

check_for_video()

_safe('folders', tools.ensure_folders)
_safe('paths', check.check_paths)
_safe('pending wipe', clean_pending_wipe)

# 0a. Keep the credential vault up to date on every start-up (change-detected:
#     only writes when a Trakt/debrid/login/API credential was added or changed).
#     Runs before any clean-up or build operation so nothing can erase a new login.
if not CONFIG.credentials_enabled():
    logging.log('[Credentials] Opt-in OFF: startup snapshot/restore disabled', level=xbmc.LOGINFO)
elif _should_run('credentials'):
    from resources.libs import credman
    _safe('credential vault', credman.capture_if_changed)
    _safe('credential incremental restore', credman.restore_missing)
else:
    _skipped('credentials')

# 0. Automatic clean-up (respects the "Auto Clean On Startup" settings)
if _should_run('clean'):
    _safe('auto clean', clear.auto_clean)
else:
    _skipped('clean')

# 0b. Always empty addons/temp; wipe userdata/Thumbnails only when due (thumbsfreq).
# db_too=True so the Textures DB is emptied together with the files: deleting the
# files alone leaves DB rows pointing at missing images (failed texture loads,
# artwork regenerated from scratch on every boot).
if _should_run('temp'):
    _safe('addons temp clean', clear.clear_addons_temp)
else:
    _skipped('temp')
if CONFIG.AUTOTHUMBS == 'true' and clear.thumbs_due():
    if _should_run('thumbs'):
        _safe('thumbnails clean', clear.clear_all_thumbs_startup, db_too=True, notify=False)
    else:
        _skipped('thumbs')

# 1. First install: save data settings (dupa ce GUI-ul s-a stabilizat)
_wait_gui_settled()
if CONFIG.get_setting('first_install') == 'true':
    _safe('first install', window.show_save_data_settings)

# 2. Build prompt - only while no build was installed/ignored
#    (it used to hit the build file over the network on every single boot)
if CONFIG.get_setting('installed') == 'false':
    if not _should_run('buildprompt'):
        _skipped('buildprompt')
    elif _safe('build file check', tools.open_url, CONFIG.BUILDFILE, check=True):
        _safe('build prompt', window.show_build_prompt)

# 3. Auto install repo
if _should_run('repo'):
    _safe('repo install', auto_install_repo)
else:
    _skipped('repo')

# 4. Restore binaries (if the file exists)
binarytxt = os.path.join(CONFIG.USERDATA, 'build_binaries.txt')
if os.path.exists(binarytxt):
    if _should_run('binaries'):
        from resources.libs import restore
        _safe('binaries restore', restore.restore, 'binaries')
    else:
        _skipped('binaries')

# 5. Installed build: save data restore + PVR
if CONFIG.get_setting('installed') == 'true':
    logging.log("[Build Status] Build is active. Checking PVR...", level=xbmc.LOGINFO)
    if _should_run('installedcheck'):
        _safe('installed build check', installed_build_check)
    else:
        _skipped('installedcheck')
    # PVR IPTV obligatoriu la prima deschidere dupa instalare (idempotent:
    # iese imediat daca e deja instalat)
    _safe('pvr install', install_pvr_simple)

# 6. Build update check - delayed so it does not compete with Kodi's startup I/O
if CONFIG.get_setting('buildname') and build_update_due():
    if not _should_run('buildcheck'):
        _skipped('buildcheck')
    elif not _wait(BUILD_DELAY):
        _wait_gui_settled()
        _safe('build update check', check.check_build_update)
elif not CONFIG.get_setting('buildname'):
    logging.log("[Startup] No build configured in wizard settings (buildname empty); build update check skipped.", level=xbmc.LOGINFO)

# NOTE: the previous version also wiped every thumbnail on every Kodi shutdown.
# Thumbnails are now cleaned at startup (when "Clear Old Thumbs on Startup" is enabled)
# and can also be cleared manually from Maintenance > Cleaning Tools.
