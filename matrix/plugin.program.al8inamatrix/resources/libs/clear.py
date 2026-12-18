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

import glob
import os
import shutil
import time

from datetime import datetime
from datetime import timedelta

import sqlite3 as database

from resources.libs.common.config import CONFIG
from resources.libs.common import logging
from resources.libs.common import tools


# Per-plugin data in userdata/addon_data/<add-on id>/ that the wizard may clean.
#   cache : regenerated automatically -> removed by "Clear Cache" and by the startup clean-up
#   data  : bookmarks, sync/history databases, session files... -> removed ONLY by the startup clean-up
#           (Settings > Maintenance > Clear Plugin Data on Startup), which is off by default
# Databases (.db) are emptied but keep their structure; every other file is deleted; a folder is emptied.
# Settings: includeXXX = Clear Cache toggle, clear_XXX = startup clean-up toggle (XXX = the key below).
PLUGINS = {
    'romanianpack': {'label': 'Romanian Pack', 'id': 'plugin.video.romanianpack',
                     'cache': ['cache.db', '.s_cache_db.json']},
    'gratisred': {'label': 'GratisRed', 'id': 'plugin.video.gratisred',
                  'cache': ['providers.db'],
                  'data': ['bookmarks.db']},
    'tmdbmovies': {'label': 'TMDb Movies', 'id': 'plugin.video.tmdbmovies',
                   'cache': ['maincache.db', 'usenet_cache.json'],
                   'data': ['local_sync.db', 'mdblist_sync.db', 'trakt_sync.db', 'netmirror_cookie.json',
                            'usenet', 'usenet-vfs']},
    'tvzonehd': {'label': 'TVZoneHD', 'id': 'plugin.video.tvzonehd',
                 'cache': ['epg_ripper_RO1.xml.gz', 'epg_ro1_index_v2.json']},
    'blacklodge': {'label': 'BlackLodge', 'id': 'plugin.video.blacklodge',
                   'cache': ['cache.db', 'cache.v', 'providers.13.db'],
                   'data': ['bookmarks.3.db', 'views.db']},
    'cinebox': {'label': 'Cinebox', 'id': 'plugin.video.cinebox',
                'cache': ['cinebox_debug.log'],
                'data': ['cinebox.db']},
}

# Never touched, whatever the lists above say (compared case-insensitively, by file/folder name):
# settings.xml (add-on configuration and logins), RomyLive password, downloaded media, Elementum binaries/config.
PROTECTED = ('settings.xml', 'password.txt', 'downloads', 'bin', 'libtorrent.config', '.lockfile')

# Known disposable files seen in many video add-ons' addon_data folders.
GENERIC_JUNK_FILES = ('cache.db', 'providers.db', 'providers.13.db',
                      'maincache.db', 'bookmarks.db', 'bookmarks.3.db', 'views.db')
GENERIC_JUNK_DIRS = {'plugin.video.themoviedb.helper': ('database_07', 'pickle')}
GENERIC_FULL_ADDONS = ('service.subtitles.subsro',)


def _addon_data_dir(addon_id):
    """Folder of an add-on in addon_data (matched case-insensitively), or None."""
    path = os.path.join(CONFIG.ADDON_DATA, addon_id)
    if os.path.isdir(path):
        return path
    try:
        for folder in os.listdir(CONFIG.ADDON_DATA):
            if folder.lower() == addon_id.lower() and os.path.isdir(os.path.join(CONFIG.ADDON_DATA, folder)):
                return os.path.join(CONFIG.ADDON_DATA, folder)
    except OSError:
        pass
    return None


def _wipe_db(path):
    """Delete every row of every table but keep the schema, so the add-on can keep using the file."""
    conn = database.connect(path, timeout=5)
    try:
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
        for (table,) in cur.fetchall():
            cur.execute('DELETE FROM "{0}"'.format(table.replace('"', '""')))
        conn.commit()
        cur.execute("VACUUM")
    finally:
        conn.close()


def _remove(path):
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    else:
        os.remove(path)


def _clean_entry(base, name):
    """Clean one file/folder (name relative to base). Returns 1 if something was cleaned, else 0."""
    if name.lower() in PROTECTED or os.path.basename(name) != name:
        return 0
    path = os.path.join(base, name)
    if not os.path.exists(path):
        logging.log("[Clean] not found: {0}".format(path), level=xbmc.LOGDEBUG)
        return 0
    try:
        if os.path.isdir(path):
            for child in os.listdir(path):
                _remove(os.path.join(path, child))
        elif name.lower().endswith('.db'):
            try:
                _wipe_db(path)
            except database.DatabaseError:
                _remove(path)  # not an SQLite file (e.g. Elementum's storm.db is a BoltDB): delete it instead
        else:
            _remove(path)
        logging.log("[Clean] {0}".format(path))
        return 1
    except Exception as e:
        logging.log("[Clean] failed for {0}: {1}".format(path, e), level=xbmc.LOGWARNING)
        return 0


def _cache_entries():
    """(folder, name) pairs that 'Clear Cache' removes, according to the Include... settings."""
    if CONFIG.INCLUDEVIDEO != 'true':
        return []
    everything = CONFIG.INCLUDEALL == 'true'
    entries = []
    for key, spec in PLUGINS.items():
        if everything or CONFIG.get_setting('include' + key) == 'true':
            base = _addon_data_dir(spec['id'])
            if base:
                entries += [(base, name) for name in spec.get('cache', [])]
    if everything:
        base = _addon_data_dir('script.module.simplecache')
        if base:
            entries.append((base, 'simplecache.db'))
    return entries


def clear_plugin_caches():
    """Remove the per-plugin cache files listed in PLUGINS.

    Used by 'Clear Cache', 'Total Clean Up' and the start-up clean, so the EPG
    index (TVZoneHD) and the video add-ons' caches are refreshed regularly.
    The 'Include Video Cache' setting and the per-plugin 'Include ...' toggles
    decide what is touched; settings, logins and databases of removed add-ons
    are never part of these lists.
    """
    entries = _cache_entries()
    if not entries:
        logging.log("Clear Cache: Clear Video Cache Not Enabled")
        return 0

    delfiles = 0
    for base, name in entries:
        delfiles += _clean_entry(base, name)
    logging.log("[Clear Cache] plugin caches: {0} removed".format(delfiles))
    return delfiles


def clear_known_plugin_junk():
    """Remove the known disposable files from every addon_data folder.

    The names are caches/bookmarks databases recreated by their add-ons
    (bookmarks, views, providers, main cache), plus TMDbHelper's database_07 /
    pickle folders and service.subtitles.subsro. Settings and logins are
    protected. Runs with every cache clean (manual and start-up).
    """
    if not os.path.isdir(CONFIG.ADDON_DATA):
        return 0
    excludes = [item.lower() for item in CONFIG.EXCLUDES]
    cleaned = 0
    for folder in sorted(os.listdir(CONFIG.ADDON_DATA)):
        base = os.path.join(CONFIG.ADDON_DATA, folder)
        if not os.path.isdir(base):
            continue
        low = folder.lower()
        if low == CONFIG.ADDON_ID.lower() or low in excludes:
            continue
        for name in GENERIC_JUNK_FILES:
            cleaned += _clean_entry(base, name)
        for name in GENERIC_JUNK_DIRS.get(low, ()):
            cleaned += _clean_entry(base, name)
        if low in GENERIC_FULL_ADDONS:
            for name in os.listdir(base):
                if name.lower() in PROTECTED:
                    continue
                cleaned += _clean_entry(base, name)
    logging.log("[Clean] known plugin junk: {0} removed".format(cleaned))
    return cleaned


def startup_plugin_cleanup():
    """Settings > Maintenance > Clear Plugin Data on Startup: cache + data of every ticked plugin.
    settings.xml (and the other PROTECTED items) are never touched."""
    for key, spec in PLUGINS.items():
        if CONFIG.get_setting('clear_' + key) != 'true':
            continue
        base = _addon_data_dir(spec['id'])
        if not base:
            logging.log("[Plugin Cleanup] {0}: folder {1} not found in addon_data".format(spec['label'], spec['id']), level=xbmc.LOGINFO)
            continue
        cleaned = sum(_clean_entry(base, name) for name in spec.get('cache', []) + spec.get('data', []))
        logging.log("[Plugin Cleanup] {0}: {1} item(s) cleaned".format(spec['label'], cleaned), level=xbmc.LOGINFO)


# --- Residual add-on data clean-up -------------------------------------------------
# userdata/addon_data collects one folder per add-on. When an add-on is uninstalled its
# folder is left behind and keeps growing (caches, logs, databases, temp files).
# The clean-up below removes what is not needed, but it is deliberately conservative:
#   * settings.xml and every configuration file (XML/JSON/INI/CFG/CONF/YAML/YML) are kept;
#   * anything whose name looks like a login/credential (Trakt, debrid, token, account,
#     password, cookie, session...) is kept;
#   * the wizard's own folder and the add-ons listed in EXCLUDES are never touched;
#   * for add-ons that are still installed only obvious junk is removed
#     (caches, logs, .old/.bak/.tmp files, __pycache__, crash dumps...).
RESIDUAL_PROTECTED_NAMES = ('settings.xml', 'password.txt', 'passwords.txt',
                            'advancedsettings.xml', 'sources.xml', 'favourites.xml')
RESIDUAL_PROTECTED_EXT = ('.xml', '.json', '.ini', '.cfg', '.conf', '.yaml', '.yml', '.properties')
RESIDUAL_PROTECTED_TOKENS = ('token', 'auth', 'cred', 'account', 'password', 'passwd',
                             'login', 'cookie', 'trakt', 'debrid', 'apikey', 'api_key',
                             'secret', 'session', 'download')
RESIDUAL_JUNK_EXT = ('.log', '.old', '.bak', '.tmp', '.temp', '.pyc', '.pyo', '.dmp',
                     '.cache', '.db-journal', '.db-wal', '.db-shm')
RESIDUAL_JUNK_NAMES = ('thumbs.db', '.ds_store', 'desktop.ini', 'kodi.log', 'debug.log')
RESIDUAL_JUNK_DIRS = ('__pycache__', 'cache', 'caches', '.cache', 'temp', 'tmp', 'logs', 'log')


def _residual_protected(path):
    """True if the file (or any of its parent folders) must survive the clean-up."""
    parts = path.replace('\\', '/').lower().split('/')
    for part in parts:
        if not part:
            continue
        if part in RESIDUAL_PROTECTED_NAMES:
            return True
        if part.endswith(RESIDUAL_PROTECTED_EXT):
            return True
        if any(token in part for token in RESIDUAL_PROTECTED_TOKENS):
            return True
    return False


def _residual_junk(path):
    name = os.path.basename(path).lower()
    return name in RESIDUAL_JUNK_NAMES or name.endswith(RESIDUAL_JUNK_EXT)


def _clean_residual_tree(base, orphan=False):
    """Clean one addon_data folder. Returns (files_removed, bytes_freed).

    orphan=True  -> the add-on is not installed: delete every file except protected ones.
    orphan=False -> the add-on is installed: delete only junk files and the contents of
                    cache/log/temp folders; keep databases and unknown data files.
    Empty folders are pruned at the end."""
    removed = 0
    freed = 0

    for root, dirs, files in os.walk(base, topdown=False):
        rel = os.path.relpath(root, base).replace('\\', '/')
        rel_parts = [] if rel == '.' else rel.split('/')
        in_junk_dir = any(part.lower() in RESIDUAL_JUNK_DIRS for part in rel_parts)

        for name in files:
            path = os.path.join(root, name)
            rel_path = os.path.join(os.path.basename(base), os.path.relpath(path, base))
            if _residual_protected(rel_path):
                continue
            if not (orphan or in_junk_dir or _residual_junk(path)):
                continue
            try:
                size = os.path.getsize(path)
                os.remove(path)
                removed += 1
                freed += size
            except OSError as e:
                logging.log("[Residual Clean] could not remove {0}: {1}".format(path, e), level=xbmc.LOGWARNING)

        if root != base:
            try:
                if not os.listdir(root):
                    os.rmdir(root)
            except OSError:
                pass

    return removed, freed


def _addon_installed(addon_id):
    try:
        if xbmc.getCondVisibility('System.HasAddon({0})'.format(addon_id)):
            return True
    except Exception:
        pass
    try:
        for folder in os.listdir(CONFIG.ADDONS):
            if folder.lower() == addon_id.lower() and os.path.isdir(os.path.join(CONFIG.ADDONS, folder)):
                return True
    except OSError:
        pass
    return False


def clean_addon_data_residuals(over=False, notify=True):
    """Remove residual files from userdata/addon_data, always keeping settings and logins."""
    if not os.path.isdir(CONFIG.ADDON_DATA):
        return 0, 0

    if not over:
        dialog = xbmcgui.Dialog()
        if not dialog.yesno(CONFIG.ADDONTITLE,
                            '[COLOR {0}]Remove residual add-on data from your userdata folder?[/COLOR]'.format(CONFIG.COLOR2),
                            '[COLOR {0}]Settings, Trakt/debrid logins, accounts and passwords are kept.[/COLOR]'.format(CONFIG.COLOR1),
                            yeslabel='[B][COLOR springgreen]Clean Data[/COLOR][/B]',
                            nolabel='[B][COLOR red]Don\'t Clean[/COLOR][/B]'):
            logging.log_notify('[COLOR {0}]Residual Clean[/COLOR]'.format(CONFIG.COLOR1),
                               '[COLOR {0}]Cancelled![/COLOR]'.format(CONFIG.COLOR2))
            return 0, 0

    total_files = 0
    total_bytes = 0
    total_folders = 0
    excludes = [item.lower() for item in CONFIG.EXCLUDES]

    for folder in sorted(os.listdir(CONFIG.ADDON_DATA)):
        path = os.path.join(CONFIG.ADDON_DATA, folder)
        if not os.path.isdir(path):
            continue
        if folder.lower() == CONFIG.ADDON_ID.lower() or folder.lower() in excludes:
            continue

        orphan = not _addon_installed(folder)
        files, freed = _clean_residual_tree(path, orphan=orphan)
        if files:
            total_files += files
            total_bytes += freed
            logging.log("[Residual Clean] {0} ({1}): {2} file(s), {3}".format(
                folder, 'uninstalled' if orphan else 'installed', files, tools.convert_size(freed)),
                level=xbmc.LOGINFO)

        # The folder is removed only when everything inside it was disposable.
        try:
            if not os.listdir(path):
                os.rmdir(path)
                total_folders += 1
        except OSError:
            pass

    if notify:
        if total_files:
            logging.log_notify(CONFIG.ADDONTITLE,
                               '[COLOR {0}]Residual Clean: {1} files / {2} freed ({3} folders removed)[/COLOR]'.format(
                                   CONFIG.COLOR2, total_files, tools.convert_size(total_bytes), total_folders))
        else:
            logging.log_notify(CONFIG.ADDONTITLE,
                               '[COLOR {0}]Residual Clean: Nothing to remove[/COLOR]'.format(CONFIG.COLOR2))

    return total_files, total_bytes


def deep_clean_selector():
    """Per-add-on deep clean on demand (Maintenance -> Cleaning Tools -> Deep Clean Selected Add-ons).

    Pick the add-ons that hinder you right now; only residual junk is removed, using the same
    protected rules as Clean Residual Add-on Data: settings, config files (xml/json/ini/cfg/yaml)
    and anything login/token-like are never touched. Also removes stale __pycache__ inside the
    selected add-ons' install folders, then the shared packages pool and addons/temp. Nothing
    here runs at start-up; thumbnail DB+files are left to the monthly due clean (paired safely).
    """
    dialog = xbmcgui.Dialog()
    excludes = [item.lower() for item in CONFIG.EXCLUDES]
    folders = []
    display = []
    if os.path.isdir(CONFIG.ADDON_DATA):
        for folder in sorted(os.listdir(CONFIG.ADDON_DATA)):
            path = os.path.join(CONFIG.ADDON_DATA, folder)
            if not os.path.isdir(path):
                continue
            if folder.lower() == CONFIG.ADDON_ID.lower() or folder.lower() in excludes:
                continue
            try:
                size = tools.convert_size(tools.get_size(path))
            except Exception:
                size = '?'
            mark = '' if _addon_installed(folder) else ' [COLOR red](uninstalled)[/COLOR]'
            folders.append(folder)
            display.append('{0} - {1}{2}'.format(folder, size, mark))
    if not folders:
        logging.log_notify(CONFIG.ADDONTITLE,
                           '[COLOR {0}]Deep Clean: Nothing to remove[/COLOR]'.format(CONFIG.COLOR2))
        return 0, 0
    choice = dialog.multiselect('[COLOR {0}]Select Add-ons to Deep Clean (settings kept)[/COLOR]'.format(CONFIG.COLOR2), display)
    if not choice:
        logging.log_notify('[COLOR {0}]Deep Clean[/COLOR]'.format(CONFIG.COLOR1),
                           '[COLOR {0}]Cancelled![/COLOR]'.format(CONFIG.COLOR2))
        return 0, 0
    total_files = 0
    total_bytes = 0
    for idx in choice:
        folder = folders[idx]
        path = os.path.join(CONFIG.ADDON_DATA, folder)
        orphan = not _addon_installed(folder)
        files, freed = _clean_residual_tree(path, orphan=orphan)
        addon_dir = os.path.join(CONFIG.ADDONS, folder)
        if os.path.isdir(addon_dir):
            for root, dirs, _files in os.walk(addon_dir):
                if '__pycache__' in dirs:
                    shutil.rmtree(os.path.join(root, '__pycache__'), ignore_errors=True)
                    dirs.remove('__pycache__')
        total_files += files
        total_bytes += freed
        logging.log("[Deep Clean] {0} ({1}): {2} file(s), {3}".format(
            folder, 'uninstalled' if orphan else 'installed', files, tools.convert_size(freed)),
            level=xbmc.LOGINFO)
    clear_packages(over=True)
    clear_addons_temp()
    logging.log_notify(CONFIG.ADDONTITLE,
                       '[COLOR {0}]Deep Clean: {1} files / {2} freed (settings kept)[/COLOR]'.format(
                           CONFIG.COLOR2, total_files, tools.convert_size(total_bytes)))
    return total_files, total_bytes

def clear_addons_temp(max_age=7200):
    """Remove stale leftovers from addons/temp, never an install in progress.

    Kodi extracts add-on updates to addons/temp/<uuid> and moves the old
    add-on folder there before swapping them. Deleting a fresh folder would
    break that update and can leave an add-on half-installed, so only entries
    older than ``max_age`` seconds (default: 2 hours) are removed.
    """
    temp = os.path.join(CONFIG.ADDONS, 'temp')
    if not os.path.isdir(temp):
        return 0
    cutoff = time.time() - max_age
    # PlaylistBee keeps ALL its data (user lists + EPG fast cache, ~19 MB built
    # from a large download) in addons/temp/<id>/ by design. The stale wipe used
    # to delete it whenever Kodi had been closed for >2 hours, forcing a full
    # re-download/rebuild on the next Live TV open. Protect it like a setting.
    protected_temp = ('plugin.video.playlistbee',)
    files = 0
    for name in os.listdir(temp):
        if name in protected_temp:
            logging.log("[Startup Clean] addons/temp: {0} protected (lists + EPG cache kept)".format(name), level=xbmc.LOGDEBUG)
            continue
        path = os.path.join(temp, name)
        try:
            if os.path.getmtime(path) > cutoff:
                continue  # possibly an install that is still running
        except OSError:
            continue
        try:
            if os.path.isdir(path):
                files += sum(len(f) for _, _, f in os.walk(path))
                shutil.rmtree(path)
            else:
                os.unlink(path)
                files += 1
        except Exception as e:
            logging.log("[Startup Clean] addons/temp: could not remove {0}: {1}".format(name, e),
                        level=xbmc.LOGWARNING)
    if files:
        logging.log("[Startup Clean] addons/temp: {0} file(s) removed".format(files), level=xbmc.LOGINFO)
    else:
        logging.log("[Startup Clean] addons/temp: nothing stale to remove", level=xbmc.LOGDEBUG)
    return files


def get_cache_size():
    from resources.libs.common import tools

    PROFILEADDONDATA = os.path.join(CONFIG.PROFILE, 'addon_data')

    cachelist = [
        CONFIG.ADDON_DATA,
        (os.path.join(CONFIG.HOME, 'cache')),
        (os.path.join(CONFIG.HOME, 'temp')),
        (os.path.join('/private/var/mobile/Library/Caches/AppleTV/Video/', 'Other')),
        (os.path.join('/private/var/mobile/Library/Caches/AppleTV/Video/', 'LocalAndRental')),
        (os.path.join(CONFIG.ADDON_DATA,'script.module.simple.downloader')),
        (os.path.join(CONFIG.ADDON_DATA,'plugin.video.itv','Images')),
        (os.path.join(CONFIG.ADDON_DATA, 'script.extendedinfo', 'images')),
        (os.path.join(CONFIG.ADDON_DATA, 'script.extendedinfo', 'TheMovieDB')),
        (os.path.join(CONFIG.ADDON_DATA, 'script.extendedinfo', 'YouTube')),
        (os.path.join(CONFIG.ADDON_DATA, 'plugin.program.autocompletion', 'Google')),
        (os.path.join(CONFIG.ADDON_DATA, 'plugin.program.autocompletion', 'Bing')),
        (os.path.join(CONFIG.ADDON_DATA, 'plugin.video.openmeta', '.storage'))]
    if not PROFILEADDONDATA == CONFIG.ADDON_DATA:
        cachelist.append(os.path.join(PROFILEADDONDATA, 'script.module.simple.downloader'))
        cachelist.append(os.path.join(PROFILEADDONDATA, 'plugin.video.itv','Images'))
        cachelist.append(os.path.join(CONFIG.ADDON_DATA, 'script.extendedinfo', 'images'))
        cachelist.append(os.path.join(CONFIG.ADDON_DATA, 'script.extendedinfo', 'TheMovieDB')),
        cachelist.append(os.path.join(CONFIG.ADDON_DATA, 'script.extendedinfo', 'YouTube')),
        cachelist.append(os.path.join(CONFIG.ADDON_DATA, 'plugin.program.autocompletion', 'Google')),
        cachelist.append(os.path.join(CONFIG.ADDON_DATA, 'plugin.program.autocompletion', 'Bing')),
        cachelist.append(os.path.join(CONFIG.ADDON_DATA, 'plugin.video.openmeta', '.storage')),
        cachelist.append(PROFILEADDONDATA)

    totalsize = 0

    for item in cachelist:
        if not os.path.exists(item):
            continue
        if item not in [CONFIG.ADDON_DATA, PROFILEADDONDATA]:
            totalsize = tools.get_size(item, totalsize)
        else:
            for root, dirs, files in os.walk(item):
                for d in dirs:
                    if 'cache' in d.lower() and d.lower() not in ['meta_cache']:
                        totalsize = tools.get_size(os.path.join(root, d), totalsize)

    for base, name in _cache_entries():
        item = os.path.join(base, name)
        if os.path.isdir(item):
            totalsize = tools.get_size(item, totalsize)
        elif os.path.exists(item):
            totalsize += os.path.getsize(item)

    return totalsize


def clear_packages(over=None):
    from resources.libs.common import tools

    if not os.path.exists(CONFIG.PACKAGES):
        logging.log_notify(CONFIG.ADDONTITLE,
                  '[COLOR {0}]Clear Packages: None Found![/COLOR]'.format(CONFIG.COLOR2))
        return

    # Count everything first: one confirmation for the whole folder.
    # (The old version asked once per top-level folder and kept asking after "No".)
    file_count = 0
    for _root, _dirs, _files in os.walk(CONFIG.PACKAGES):
        file_count += len(_files)

    if file_count == 0:
        logging.log_notify(CONFIG.ADDONTITLE,
                  '[COLOR {0}]Clear Packages: None Found![/COLOR]'.format(CONFIG.COLOR2))
        return

    size = tools.convert_size(tools.get_size(CONFIG.PACKAGES))
    if over:
        yes = True
    else:
        dialog = xbmcgui.Dialog()
        yes = dialog.yesno("[COLOR {0}]Delete Package Files[/COLOR]".format(CONFIG.COLOR2), "[COLOR {0}]{1}[/COLOR] files found / [COLOR {2}]{3}[/COLOR] in size.".format(CONFIG.COLOR1, str(file_count), CONFIG.COLOR1, size) + '\n' + "Do you want to delete them?", nolabel='[B][COLOR red]Don\'t Clear[/COLOR][/B]', yeslabel='[B][COLOR springgreen]Clear Packages[/COLOR][/B]')

    if not yes:
        logging.log("[Clear Packages] cancelled by user")
        return

    try:
        for root, dirs, files in os.walk(CONFIG.PACKAGES, topdown=False):
            for f in files:
                os.unlink(os.path.join(root, f))
            for d in dirs:
                shutil.rmtree(os.path.join(root, d))
        logging.log_notify(CONFIG.ADDONTITLE,
                  '[COLOR {0}]Clear Packages: Success![/COLOR]'.format(CONFIG.COLOR2))
    except Exception as e:
        logging.log_notify(CONFIG.ADDONTITLE,
                  '[COLOR {0}]Clear Packages: Error![/COLOR]'.format(CONFIG.COLOR2))
        logging.log("Clear Packages Error: {0}".format(str(e)), level=xbmc.LOGERROR)


def clear_packages_startup():
    from resources.libs.common import tools

    _notify = (CONFIG.NOTIFY == 'true')
    start = datetime.utcnow() - timedelta(minutes=3)
    file_count = 0
    cleanupsize = 0
    if os.path.exists(CONFIG.PACKAGES):
        pack = os.listdir(CONFIG.PACKAGES)
        pack.sort(key=lambda f: os.path.getmtime(os.path.join(CONFIG.PACKAGES, f)))
        try:
            for item in pack:
                file = os.path.join(CONFIG.PACKAGES, item)
                lastedit = datetime.utcfromtimestamp(os.path.getmtime(file))
                if lastedit <= start:
                    if os.path.isfile(file):
                        file_count += 1
                        cleanupsize += os.path.getsize(file)
                        os.unlink(file)
                    elif os.path.isdir(file):
                        cleanupsize += tools.get_size(file)
                        cleanfiles, cleanfold = tools.clean_house(file)
                        file_count += cleanfiles + cleanfold
                        try:
                            shutil.rmtree(file)
                        except Exception as e:
                            logging.log("Failed to remove {0}: {1}".format(file, str(e)), level=xbmc.LOGERROR)
            if file_count > 0:
                if _notify:
                    logging.log_notify(CONFIG.ADDONTITLE,
                              '[COLOR {0}]Clear Packages: Success: {1}[/COLOR]'.format(CONFIG.COLOR2, tools.convert_size(cleanupsize)))
            elif _notify:
                logging.log_notify(CONFIG.ADDONTITLE,
                          '[COLOR {0}]Clear Packages: None Found![/COLOR]'.format(CONFIG.COLOR2))
        except Exception as e:
            if _notify:
                logging.log_notify(CONFIG.ADDONTITLE,
                          '[COLOR {0}]Clear Packages: Error![/COLOR]'.format(CONFIG.COLOR2))
            logging.log("Clear Packages Error: {0}".format(str(e)), level=xbmc.LOGERROR)
    elif _notify:
        logging.log_notify(CONFIG.ADDONTITLE,
                  '[COLOR {0}]Clear Packages: None Found![/COLOR]'.format(CONFIG.COLOR2))


def clear_archive(over=False):
    # over=True (Total Clean Up already confirmed) skips the second dialog;
    # the manual menu entry passes over=False and still asks first.
    if over:
        do_clear = True
    else:
        dialog = xbmcgui.Dialog()
        do_clear = dialog.yesno(CONFIG.ADDONTITLE,
                        '[COLOR {0}]Would you like to clear the \'Archive_Cache\' folder?[/COLOR]'.format(CONFIG.COLOR2),
                        nolabel='[B][COLOR red]No, Cancel[/COLOR][/B]',
                        yeslabel='[B][COLOR springgreen]Yes Clear[/COLOR][/B]')
    if do_clear:
        if os.path.exists(CONFIG.ARCHIVE_CACHE):
            from resources.libs.common import tools
            tools.clean_house(CONFIG.ARCHIVE_CACHE)


def clear_function_cache(over=False):
    dialog = xbmcgui.Dialog()

    if not over:
        if dialog.yesno(CONFIG.ADDONTITLE,
                            '[COLOR {0}]Would you like to clear resolver function caches?[/COLOR]'.format(CONFIG.COLOR2),
                            nolabel='[B][COLOR red]No, Cancel[/COLOR][/B]',
                            yeslabel='[B][COLOR springgreen]Clear Cache[/COLOR][/B]'):
            clear = True
    else:
        clear = True
        
    if clear:
        if xbmc.getCondVisibility('System.HasAddon(script.module.resolveurl)'):
                xbmc.executebuiltin('RunPlugin(plugin://script.module.resolveurl/?mode=reset_cache)')
        if xbmc.getCondVisibility('System.HasAddon(script.module.urlresolver)'):
            xbmc.executebuiltin('RunPlugin(plugin://script.module.urlresolver/?mode=reset_cache)')


def clear_cache(over=None, startup=False):
    PROFILEADDONDATA = os.path.join(CONFIG.PROFILE, 'addon_data')
    cachelist = [
        PROFILEADDONDATA,
        CONFIG.ADDON_DATA,
        (os.path.join(CONFIG.HOME, 'cache')),
        (os.path.join(CONFIG.HOME, 'temp')),
        (os.path.join('/private/var/mobile/Library/Caches/AppleTV/Video/', 'Other')),
        (os.path.join('/private/var/mobile/Library/Caches/AppleTV/Video/', 'LocalAndRental')),
        (os.path.join(CONFIG.ADDON_DATA, 'script.module.simple.downloader')),
        (os.path.join(CONFIG.ADDON_DATA, 'plugin.video.itv', 'Images')),
        (os.path.join(PROFILEADDONDATA, 'script.module.simple.downloader')),
        (os.path.join(PROFILEADDONDATA, 'plugin.video.itv', 'Images')),
        (os.path.join(CONFIG.ADDON_DATA, 'script.extendedinfo', 'images')),
        (os.path.join(CONFIG.ADDON_DATA, 'script.extendedinfo', 'TheMovieDB')),
        (os.path.join(CONFIG.ADDON_DATA, 'script.extendedinfo', 'YouTube')),
        (os.path.join(CONFIG.ADDON_DATA, 'plugin.program.autocompletion', 'Google')),
        (os.path.join(CONFIG.ADDON_DATA, 'plugin.program.autocompletion', 'Bing')),
        (os.path.join(CONFIG.ADDON_DATA, 'plugin.video.openmeta', '.storage'))]

    # At startup special://temp (= Kodi\cache) holds TMDb Helper's SQLite lock
    # databases. Deleting them while TMDb Helper is starting makes its widget
    # queries fail with "database is locked" and slows the home screen down.
    # TMDb Helper's folder is therefore left untouched by the automatic startup
    # clean; the manual Clean Cache / Total Cleanup actions only remove its
    # disposable caches and still keep the locks.
    delfiles = 0
    failed = 0
    excludes = ['meta_cache', 'archive_cache']
    seen = set()
    for item in cachelist:
        item = os.path.normpath(item)
        # PROFILE/addon_data and CONFIG.ADDON_DATA are the same folder:
        # the list used to walk it twice on every start-up
        if item in seen or not os.path.exists(item):
            continue
        seen.add(item)

        if item not in (os.path.normpath(CONFIG.ADDON_DATA), os.path.normpath(PROFILEADDONDATA)):
            for root, dirs, files in os.walk(item):
                dirs[:] = [d for d in dirs if d not in excludes]
                if root == item and item == os.path.join(CONFIG.HOME, 'cache') and 'tmdbhelper' in dirs:
                    # TMDb Helper keeps its SQLite lock databases in special://temp.
                    # At startup only stale locks (older than one hour) are
                    # removed: deleting the active ones causes "database is
                    # locked" errors and slow widgets. A manual Clean Cache
                    # clears them all.
                    dirs.remove('tmdbhelper')
                    tmdb = os.path.join(root, 'tmdbhelper')
                    if startup:
                        locks = os.path.join(tmdb, 'locks')
                        if os.path.isdir(locks):
                            now = time.time()
                            for name in os.listdir(locks):
                                path = os.path.join(locks, name)
                                try:
                                    if os.path.isfile(path) and now - os.path.getmtime(path) > 3600:
                                        os.unlink(path)
                                        delfiles += 1
                                except Exception:
                                    failed += 1
                    else:
                        keep = set()
                        if CONFIG.KEEPTMDBIMG == 'true':
                            keep.add('images')  # keep blur images (old behaviour)
                        for name in os.listdir(tmdb):
                            if name.lower() in keep:
                                continue
                            path = os.path.join(tmdb, name)
                            try:
                                if os.path.isdir(path):
                                    shutil.rmtree(path)
                                else:
                                    os.unlink(path)
                                delfiles += 1
                            except Exception:
                                failed += 1
                for f in files:
                    if f not in CONFIG.LOGFILES:
                        try:
                            os.unlink(os.path.join(root, f))
                            delfiles += 1
                        except:
                            failed += 1
                # remove folders even when there are no files directly in the root (e.g. cache/images, cache/locks)
                for d in list(dirs):
                    try:
                        shutil.rmtree(os.path.join(root, d))
                        delfiles += 1
                    except:
                        failed += 1
                dirs[:] = []
        else:
            for root, dirs, files in os.walk(item):
                dirs[:] = [d for d in dirs if d not in excludes]
                for d in dirs:
                    if 'cache' in str(d).lower():
                        try:
                            shutil.rmtree(os.path.join(root, d))
                            delfiles += 1
                        except:
                            failed += 1

        logging.log("[Clear Cache] {0}: {1} removed, {2} failed".format(item, delfiles, failed))

    # Per-plugin cache files (EPG index, video add-on caches). This block used
    # to run only for the manual "Clear Cache" (over is None), so "Total Clean
    # Up" and the start-up clean left TVZoneHD's ~4 MB EPG behind. It now runs
    # every time, respecting the Include... settings, so the caches are really
    # removed both on start-up and from Cleaning Tools.
    delfiles += clear_plugin_caches()
    delfiles += clear_known_plugin_junk()
    if not startup:
        logging.log_notify(CONFIG.ADDONTITLE,
                           '[COLOR {0}]Clear Cache: Removed {1} Files[/COLOR]'.format(CONFIG.COLOR2, delfiles))


def old_thumbs():
    from resources.libs import db
    from resources.libs.common import tools

    dbfile = os.path.join(CONFIG.DATABASE, db.latest_db('Textures'))
    use = 30
    week = tools.get_date(days=-7)
    ids = []
    images = []
    size = 0
    if os.path.exists(dbfile):
        try:
            textdb = database.connect(dbfile, isolation_level=None)
            textexe = textdb.cursor()
        except Exception as e:
            logging.log("DB Connection Error: {0}".format(str(e)), level=xbmc.LOGERROR)
            return False
    else:
        logging.log('{0} not found.'.format(dbfile), level=xbmc.LOGERROR)
        return False
    textexe.execute("SELECT idtexture FROM sizes WHERE usecount < ? AND lastusetime < ?", (use, str(week)))
    found = textexe.fetchall()
    for rows in found:
        idfound = rows[0]
        ids.append(idfound)
        textexe.execute("SELECT cachedurl FROM texture WHERE id = ?", (idfound, ))
        found2 = textexe.fetchall()
        for rows2 in found2:
            images.append(rows2[0])
    logging.log("{0} total thumbs cleaned up.".format(str(len(images))))
    for id in ids:
        textexe.execute("DELETE FROM sizes WHERE idtexture = ?", (id, ))
        textexe.execute("DELETE FROM texture WHERE id = ?", (id, ))
    textexe.execute("VACUUM")
    textdb.commit()
    textexe.close()
    for image in images:
        path = os.path.join(CONFIG.THUMBNAILS, image)
        try:
            imagesize = os.path.getsize(path)
            os.remove(path)
            size += imagesize
        except:
            pass
    removed = tools.convert_size(size)
    if len(images) > 0:
        logging.log_notify(CONFIG.ADDONTITLE,
                           '[COLOR {0}]Clear Thumbs: {1} Files / {2} MB[/COLOR]!'.format(CONFIG.COLOR2, str(len(images)), removed))
    else:
        logging.log_notify(CONFIG.ADDONTITLE,
                           '[COLOR {0}]Clear Thumbs: None Found![/COLOR]'.format(CONFIG.COLOR2))


def clear_all_thumbs_startup(db_too=True, notify=True):
    """Total thumbnails clean-up: Textures DB rows (optional) + Thumbnails folder(s), with logging of leftovers."""
    from resources.libs import db
    from resources.libs.common import tools

    removed = 0
    # 1) Textures DB (emptied instead of deleted, because Kodi keeps it open at startup)
    try:
        if not db_too:
            raise StopIteration
        dbfile = os.path.join(CONFIG.DATABASE, db.latest_db('Textures'))
        if os.path.exists(dbfile):
            textdb = database.connect(dbfile, isolation_level=None)
            textexe = textdb.cursor()
            textexe.execute("DELETE FROM sizes")
            textexe.execute("DELETE FROM texture")
            textexe.execute("VACUUM")
            textdb.commit()
            textexe.close()
            textdb.close()
    except StopIteration:
        pass
    except Exception as e:
        logging.log("Clear All Thumbs DB error: {0}".format(str(e)), level=xbmc.LOGERROR)

    # 2) Thumbnails folders (special://thumbnails and any 'Thumbnails' in addon_data)
    locations = [CONFIG.THUMBNAILS]
    if os.path.exists(CONFIG.ADDON_DATA):
        for name in os.listdir(CONFIG.ADDON_DATA):
            if name.lower() == 'thumbnails':
                locations.append(os.path.join(CONFIG.ADDON_DATA, name))
    failed = 0
    for attempt in range(3):
        failed = 0
        for loc in locations:
            if not os.path.isdir(loc):
                continue
            for root, dirs, files in os.walk(loc, topdown=False):
                for f in files:
                    fp = os.path.join(root, f)
                    try:
                        os.chmod(fp, 0o666)
                        os.unlink(fp)
                        removed += 1
                    except Exception as e:
                        failed += 1
                        logging.log("Clear All Thumbs failed on {0}: {1}".format(fp, str(e)), level=xbmc.LOGERROR)
                for d in dirs:
                    try:
                        os.rmdir(os.path.join(root, d))
                    except Exception:
                        pass
        if failed == 0:
            break
        xbmc.sleep(1000)
    tools.redo_thumbs()
    logging.log("[Clear Thumbs] removed: {0}, remaining (locked): {1}".format(removed, failed))
    if notify:
        logging.log_notify(CONFIG.ADDONTITLE,
                           '[COLOR {0}]Clear Thumbnails: Total ({1} files, {2} locked)[/COLOR]'.format(CONFIG.COLOR2, removed, failed))


def clear_crash():
    files = []
    for file in glob.glob(os.path.join(CONFIG.LOGPATH, '*crashlog*.*')):
        files.append(file)
    if len(files) > 0:
        dialog = xbmcgui.Dialog()

        if dialog.yesno(CONFIG.ADDONTITLE,
                            '[COLOR {0}]Would you like to delete the Crash logs?'.format(CONFIG.COLOR2),
                            '[COLOR {0}]{1}[/COLOR] Files Found[/COLOR]'.format(CONFIG.COLOR1, len(files)),
                            yeslabel="[B][COLOR springgreen]Remove Logs[/COLOR][/B]",
                            nolabel="[B][COLOR red]Keep Logs[/COLOR][/B]"):
            for f in files:
                os.remove(f)
            logging.log_notify('[COLOR {0}]Clear Crash Logs[/COLOR]'.format(CONFIG.COLOR1),
                               '[COLOR {0}]{1} Crash Logs Removed[/COLOR]'.format(CONFIG.COLOR2, len(files)))
        else:
            logging.log_notify(CONFIG.ADDONTITLE,
                               '[COLOR {0}]Clear Crash Logs Cancelled[/COLOR]'.format(CONFIG.COLOR2))
    else:
        logging.log_notify('[COLOR {0}]Clear Crash Logs[/COLOR]'.format(CONFIG.COLOR1),
                           '[COLOR {0}]No Crash Logs Found[/COLOR]'.format(CONFIG.COLOR2))


def force_text():
    tools.clean_house(CONFIG.TEXTCACHE)
    logging.log_notify(CONFIG.ADDONTITLE,
                       '[COLOR {0}]Text Files Flushed![/COLOR]'.format(CONFIG.COLOR2))


def toggle_cache(state):
    cachelist = ['includevideo', 'includeall'] + ['include' + key for key in PLUGINS]
    titlelist = ['Include Video Addons', 'Include All Addons'] + ['Include {0}'.format(spec['label']) for spec in PLUGINS.values()]
    if state in ['true', 'false']:
        for item in cachelist:
            CONFIG.set_setting(item, state)
    else:
        if state not in ['includevideo', 'includeall'] and CONFIG.get_setting('includeall') == 'true':
            try:
                dialog = xbmcgui.Dialog()

                item = titlelist[cachelist.index(state)]
                dialog.ok(CONFIG.ADDONTITLE,
                              "[COLOR {0}]You will need to turn off [COLOR {1}]Include All Addons[/COLOR] to disable[/COLOR] [COLOR {2}]{3}[/COLOR]".format(CONFIG.COLOR2, CONFIG.COLOR1, CONFIG.COLOR1, item))
            except:
                logging.log_notify("[COLOR {0}]Toggle Cache[/COLOR]".format(CONFIG.COLOR1),
                                   "[COLOR {0}]Invalid Add-on ID: {1}[/COLOR]".format(CONFIG.COLOR2, state))
        else:
            new = 'true' if CONFIG.get_setting(state) == 'false' else 'false'
            CONFIG.set_setting(state, new)


def total_clean():
    dialog = xbmcgui.Dialog()

    if dialog.yesno(CONFIG.ADDONTITLE,
                        '[COLOR {0}]Would you like to clear cache, packages and thumbnails?[/COLOR]'.format(CONFIG.COLOR2),
                        nolabel='[B][COLOR red]Cancel Process[/COLOR][/B]',
                        yeslabel='[B][COLOR springgreen]Clean All[/COLOR][/B]'):
        clear_archive(over=True)
        clear_cache(over=True)
        clear_function_cache(over=True)
        clear_packages('total')
        clear_thumbs('total')


def clear_thumbs(type=None):
    from resources.libs import db
    
    dialog = xbmcgui.Dialog()

    thumb_locations = {CONFIG.THUMBNAILS,
                       os.path.join(CONFIG.ADDON_DATA, 'script.module.metadatautils', 'animatedgifs'),
                       os.path.join(CONFIG.ADDON_DATA, 'script.extendedinfo', 'images')}

    latest = db.latest_db('Textures')
    if type is not None:
        choice = 1
    else:
        choice = dialog.yesno(CONFIG.ADDONTITLE, '[COLOR {0}]Would you like to delete the {1} and related thumbnail folders?'.format(CONFIG.COLOR2, latest) + '\n' + "They will repopulate on the next startup[/COLOR]", nolabel='[B][COLOR red]Don\'t Delete[/COLOR][/B]', yeslabel='[B][COLOR springgreen]Delete Thumbs[/COLOR][/B]')
    if choice == 1:
        try:
            tools.remove_file(os.path.join(CONFIG.DATABASE, latest))
        except:
            logging.log('Failed to delete, Purging DB.')
            db.purge_db_file(latest)
        for i in thumb_locations:
            tools.remove_folder(i)
    else:
        logging.log('Clear thumbnames cancelled')

    tools.redo_thumbs()


def remove_addon(addon, name, over=False, data=True):
    import sqlite3
    from resources.libs import db
    
    if over:
        yes = 1
    else:
        dialog = xbmcgui.Dialog()
        
        yes = dialog.yesno(CONFIG.ADDONTITLE,
                               '[COLOR {0}]Are you sure you want to delete the add-on:'.format(CONFIG.COLOR2),
                               'Name: [COLOR {0}]{1}[/COLOR]'.format(CONFIG.COLOR1, name),
                               'ID: [COLOR {0}]{1}[/COLOR][/COLOR]'.format(CONFIG.COLOR1, addon),
                               yeslabel='[B][COLOR springgreen]Remove Add-on[/COLOR][/B]',
                               nolabel='[B][COLOR red]Don\'t Remove[/COLOR][/B]')
    if yes == 1:
        folder = os.path.join(CONFIG.ADDONS, addon)
        logging.log("Removing Add-on: {0}".format(addon))

        from resources.libs.common import tools
        tools.clean_house(folder)
        xbmc.sleep(200)
        
        xbmc.executebuiltin('StopScript({0})'.format(addon))
        
        sqldb = sqlite3.connect(os.path.join(CONFIG.DATABASE, db.latest_db('Addons')))
        sqlexe = sqldb.cursor()
        query = "DELETE FROM {0} WHERE addonID = '{1}'"
        
        for table in ['addons', 'installed', 'package']:
            sqlexe.execute(query.format(table, addon))
        
        try:
            shutil.rmtree(folder)
        except Exception as e:
            logging.log("Error removing {0}: {1}".format(addon, str(e)))
        
        if data:
            remove_addon_data(addon)
            
        return True
            
    if not over:
        logging.log_notify(CONFIG.ADDONTITLE,
                           "[COLOR {0}]{1} Removed[/COLOR]".format(CONFIG.COLOR2, name))


def remove_addon_data(addon):
    dialog = xbmcgui.Dialog()

    if addon == 'all':  # clear ALL addon data (settings and logins are kept)
        if dialog.yesno(CONFIG.ADDONTITLE,
                            '[COLOR {0}]Would you like to remove [COLOR {1}]ALL[/COLOR] addon data stored in your userdata folder?[/COLOR]'.format(CONFIG.COLOR2, CONFIG.COLOR1),
                            '[COLOR {0}]Settings, logins and passwords are kept.[/COLOR]'.format(CONFIG.COLOR1),
                            yeslabel='[B][COLOR springgreen]Remove Data[/COLOR][/B]',
                            nolabel='[B][COLOR red]Don\'t Remove[/COLOR][/B]'):
            total = 0
            excludes = [item.lower() for item in CONFIG.EXCLUDES]
            for folder in sorted(os.listdir(CONFIG.ADDON_DATA)):
                path = os.path.join(CONFIG.ADDON_DATA, folder)
                if not os.path.isdir(path) or folder.lower() == CONFIG.ADDON_ID.lower():
                    continue
                if folder.lower() in excludes:
                    continue
                files, _ = _clean_residual_tree(path, orphan=True)
                total += files
                try:
                    if not os.listdir(path):
                        os.rmdir(path)
                except OSError:
                    pass
            logging.log_notify('[COLOR {0}]Remove Addon Data[/COLOR]'.format(CONFIG.COLOR1),
                               '[COLOR {0}]{1} File(s) Removed[/COLOR]'.format(CONFIG.COLOR2, total))
        else:
            logging.log_notify('[COLOR {0}]Remove Addon Data[/COLOR]'.format(CONFIG.COLOR1),
                               '[COLOR {0}]Cancelled![/COLOR]'.format(CONFIG.COLOR2))
    elif addon == 'uninstalled':  # clear addon data for uninstalled addons
        if dialog.yesno(CONFIG.ADDONTITLE,
                            '[COLOR {0}]Would you like to remove [COLOR {1}]ALL[/COLOR] addon data stored in your userdata folder for uninstalled addons?[/COLOR]'.format(CONFIG.COLOR2, CONFIG.COLOR1),
                            '[COLOR {0}]Settings, logins and passwords are kept.[/COLOR]'.format(CONFIG.COLOR1),
                            yeslabel='[B][COLOR springgreen]Remove Data[/COLOR][/B]',
                            nolabel='[B][COLOR red]Don\'t Remove[/COLOR][/B]'):
                            
            total = 0
            excludes = [item.lower() for item in CONFIG.EXCLUDES]
            
            for folder in glob.glob(os.path.join(CONFIG.ADDON_DATA, '*')):
                foldername = os.path.basename(folder)
                if foldername.lower() in excludes:
                    continue
                if not os.path.isdir(folder) or _addon_installed(foldername):
                    continue
                _clean_residual_tree(folder, orphan=True)
                total += 1
                logging.log(folder)
                try:
                    if not os.listdir(folder):
                        os.rmdir(folder)
                except OSError:
                    pass
            logging.log_notify('[COLOR {0}]Clean up Uninstalled[/COLOR]'.format(CONFIG.COLOR1),
                               '[COLOR {0}]{1} Folders(s) Cleaned[/COLOR]'.format(CONFIG.COLOR2, total))
        else:
            logging.log_notify('[COLOR {0}]Remove Add-on Data[/COLOR]'.format(CONFIG.COLOR1),
                               '[COLOR {0}]Cancelled![/COLOR]'.format(CONFIG.COLOR2))
    elif addon == 'empty':  # clear empty folders from addon_data
        if dialog.yesno(CONFIG.ADDONTITLE,
                            '[COLOR {0}]Would you like to remove [COLOR {1}]ALL[/COLOR] empty addon data folders in your userdata folder?[/COLOR]'.format(CONFIG.COLOR2, CONFIG.COLOR1),
                            yeslabel='[B][COLOR springgreen]Remove Data[/COLOR][/B]',
                            nolabel='[B][COLOR red]Don\'t Remove[/COLOR][/B]'):
            total = tools.empty_folder(CONFIG.ADDON_DATA)
            logging.log_notify('[COLOR {0}]Remove Empty Folders[/COLOR]'.format(CONFIG.COLOR1),
                               '[COLOR {0}]{1} Folders(s) Removed[/COLOR]'.format(CONFIG.COLOR2, total))
        else:
            logging.log_notify('[COLOR {0}]Remove Empty Folders[/COLOR]'.format(CONFIG.COLOR1),
                               '[COLOR {0}]Cancelled![/COLOR]'.format(CONFIG.COLOR2))
    else:  # clear addon data for a specific addon (settings and logins are kept)
        addon_data = os.path.join(CONFIG.ADDON_DATA, addon)
        if addon.lower() in [item.lower() for item in CONFIG.EXCLUDES]:
            logging.log_notify("[COLOR {0}]Protected Plugin[/COLOR]".format(CONFIG.COLOR1),
                               "[COLOR {0}]Not allowed to remove add-on data[/COLOR]".format(CONFIG.COLOR2))
        elif os.path.exists(addon_data):
            if dialog.yesno(CONFIG.ADDONTITLE, '[COLOR {0}]Would you also like to remove the add-on data for:[/COLOR]'.format(CONFIG.COLOR2) + '\n' + '[COLOR {0}]{1}[/COLOR]'.format(CONFIG.COLOR1, addon), yeslabel='[B][COLOR springgreen]Remove Data[/COLOR][/B]', nolabel='[B][COLOR red]Don\'t Remove[/COLOR][/B]'):
                _clean_residual_tree(addon_data, orphan=True)
                try:
                    if not os.listdir(addon_data):
                        os.rmdir(addon_data)
                except OSError:
                    logging.log("Error deleting: {0}".format(addon_data))
            else:
                logging.log('Add-on data for {0} was not removed'.format(addon))
    xbmc.executebuiltin('Container.Refresh()')

    
def remove_addon_menu():
    from resources.libs.common import logging
    from resources.libs.common import tools
    from resources.libs import update
    
    from xml.etree import ElementTree
    
    dialog = xbmcgui.Dialog()

    addonfolders = glob.iglob(os.path.join(CONFIG.ADDONS, '*/'))
    addonnames = []
    addonids = []
    
    for folder in addonfolders:
        foldername = os.path.split(folder[:-1])[1]
        
        if foldername in CONFIG.EXCLUDES:
            continue
        elif foldername in CONFIG.DEFAULTPLUGINS:
            continue
        elif foldername == 'packages':
            continue    
        
        xml = os.path.join(folder, 'addon.xml')
        
        if os.path.exists(xml):
            root = ElementTree.parse(xml).getroot()
            addonid = root.get('id')
            addonname = root.get('name')
            
            try:
                addonnames.append(addonname)
                addonids.append(addonid)
            except:
                pass
                
    if len(addonnames) == 0:
        logging.log_notify(CONFIG.ADDONTITLE,
                           "[COLOR {0}]No Addons To Remove[/COLOR]".format(CONFIG.COLOR2))
        return
    selected = dialog.multiselect("{0}: Select the addons you wish to remove.".format(CONFIG.ADDONTITLE), addonnames)
    if not selected:
        return
    if len(selected) > 0:
        update.addon_updates('set')
        for addon in selected:
            remove_addon(addon=addonids[addon], name=addonnames[addon], over=True)

        xbmc.sleep(500)

        dialog.ok(CONFIG.ADDONTITLE, "[COLOR {0}]To save changes you now need to force close Kodi, Press OK to force close Kodi[/COLOR]".format(CONFIG.COLOR2))
        
        update.addon_updates('reset')
        tools.kill_kodi(over=True)


def _auto_due(freq, key):
    """True if a clean-up is due now; if so, store the next run date."""
    days = [0, 1, 3, 7, 30]
    if not (0 <= freq < len(days)):
        freq = 3
    if freq != 0 and str(CONFIG.get_setting(key)) > tools.get_date(formatted=True):
        return False
    CONFIG.set_setting(key, tools.get_date(days=days[freq], formatted=True))
    return True


def thumbs_due():
    """True if the thumbnails clean-up is due (honours 'thumbsfreq')."""
    due = _auto_due(CONFIG.THUMBSFREQ, 'nextthumbscleanup')
    if due:
        logging.log("[Thumbs Clean] due (frequency: {0}) - cleaning thumbnails".format(CONFIG.CLEANFREQ[CONFIG.THUMBSFREQ]), level=xbmc.LOGINFO)
    else:
        logging.log("[Thumbs Clean] not due (next: {0})".format(CONFIG.get_setting('nextthumbscleanup')), level=xbmc.LOGINFO)
    return due


def auto_clean():
    """Start-up clean-up of cache and packages according to 'autocleanfreq'.
    Thumbnails are handled separately by clear_all_thumbs_startup() (see startup.py)."""
    if CONFIG.AUTOCLEANUP != 'true':
        logging.log("[Auto Clean] disabled in wizard settings", level=xbmc.LOGDEBUG)
        return

    if _auto_due(CONFIG.AUTOFREQ, 'nextautocleanup'):
        logging.log("[Auto Clean] Running (frequency: {0})".format(CONFIG.CLEANFREQ[CONFIG.AUTOFREQ]))
        if CONFIG.NOTIFY == 'true':
            logging.log_notify(CONFIG.ADDONTITLE,
                               '[COLOR {0}]Auto Clean: Started ({1})[/COLOR]'.format(CONFIG.COLOR2, CONFIG.CLEANFREQ[CONFIG.AUTOFREQ]),
                               times=3000)
        if CONFIG.AUTOCACHE == 'true':
            clear_cache(over=True, startup=True)
            xbmc.sleep(1500)
        if CONFIG.AUTOPACKAGES == 'true':
            clear_packages_startup()
            xbmc.sleep(1500)
        if CONFIG.NOTIFY == 'true':
            logging.log_notify(CONFIG.ADDONTITLE,
                               '[COLOR {0}]Auto Clean: Finished[/COLOR]'.format(CONFIG.COLOR2), times=3000)
    else:
        logging.log("[Auto Clean] not due (next: {0})".format(CONFIG.get_setting('nextautocleanup')), level=xbmc.LOGINFO)
