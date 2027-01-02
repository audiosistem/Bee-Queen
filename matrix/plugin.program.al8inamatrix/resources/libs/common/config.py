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
import xbmcaddon
import xbmcvfs

import os

import uservar


class Config:
    def __init__(self):
        # one xbmcaddon.Addon() instance + an in-memory settings cache:
        # init_settings() alone used to create a new Addon object for every
        # single getSetting() call (70+ per plugin start).
        self._settings = {}
        self.init_meta()
        self.init_uservars()
        self.init_paths()
        self.init_settings()

    def init_meta(self):
        self.ADDON = xbmcaddon.Addon()
        self.ADDON_ID = self.ADDON.getAddonInfo('id')
        self.ADDON_NAME = self.ADDON.getAddonInfo('name')
        self.ADDON_VERSION = self.ADDON.getAddonInfo('version')
        self.ADDON_PATH = self.ADDON.getAddonInfo('path')
        self.ADDON_ICON = self.ADDON.getAddonInfo('icon')
        self.ADDON_FANART = self.ADDON.getAddonInfo('fanart')
        try:
            self.KODIV = float(xbmc.getInfoLabel("System.BuildVersion")[:4])
        except (TypeError, ValueError):
            self.KODIV = 0
        try:
            self.RAM = int(xbmc.getInfoLabel("System.Memory(total)")[:-2].replace(',', '').replace('.', ''))
        except ValueError:
            self.RAM = 0

    def init_uservars(self):
        # User Edit Variables
        self.ADDONTITLE = uservar.ADDONTITLE
        self.BUILDERNAME = uservar.BUILDERNAME
        self.EXCLUDES = uservar.EXCLUDES
        self.BUILDFILE = uservar.BUILDFILE
        self.UPDATECHECK = uservar.UPDATECHECK
        self.APKFILE = uservar.APKFILE
        self.YOUTUBETITLE = uservar.YOUTUBETITLE
        self.YOUTUBEFILE = uservar.YOUTUBEFILE
        self.ADDONFILE = uservar.ADDONFILE
        self.ADVANCEDFILE = uservar.ADVANCEDFILE

        # Themeing Menu Items
        self.ICONBUILDS = uservar.ICONBUILDS if not uservar.ICONBUILDS.endswith('://') else self.ADDON_ICON
        self.ICONMAINT = uservar.ICONMAINT if not uservar.ICONMAINT.endswith('://') else self.ADDON_ICON
        self.ICONSPEED = uservar.ICONSPEED if not uservar.ICONSPEED.endswith('://') else self.ADDON_ICON
        self.ICONAPK = uservar.ICONAPK if not uservar.ICONAPK.endswith('://') else self.ADDON_ICON
        self.ICONADDONS = uservar.ICONADDONS if not uservar.ICONADDONS.endswith('://') else self.ADDON_ICON
        self.ICONYOUTUBE = uservar.ICONYOUTUBE if not uservar.ICONYOUTUBE.endswith('://') else self.ADDON_ICON
        self.ICONSAVE = uservar.ICONSAVE if not uservar.ICONSAVE.endswith('://') else self.ADDON_ICON
        self.ICONTRAKT = uservar.ICONTRAKT if not uservar.ICONTRAKT.endswith('://') else self.ADDON_ICON
        self.ICONDEBRID = uservar.ICONREAL if not uservar.ICONREAL.endswith('://') else self.ADDON_ICON
        self.ICONLOGIN = uservar.ICONLOGIN if not uservar.ICONLOGIN.endswith('://') else self.ADDON_ICON
        self.ICONCONTACT = uservar.ICONCONTACT if not uservar.ICONCONTACT.endswith('://') else self.ADDON_ICON
        self.ICONSETTINGS = uservar.ICONSETTINGS if not uservar.ICONSETTINGS.endswith('://') else self.ADDON_ICON
        self.HIDESPACERS = uservar.HIDESPACERS
        self.SPACER = uservar.SPACER
        self.COLOR1 = uservar.COLOR1
        self.COLOR2 = uservar.COLOR2
        self.THEME1 = uservar.THEME1
        self.THEME2 = uservar.THEME2
        self.THEME3 = uservar.THEME3
        self.THEME4 = uservar.THEME4
        self.THEME5 = uservar.THEME5
        self.HIDECONTACT = uservar.HIDECONTACT
        self.CONTACT = uservar.CONTACT
        self.CONTACTICON = uservar.CONTACTICON if not uservar.CONTACTICON.endswith('://') else self.ADDON_ICON
        self.CONTACTFANART = uservar.CONTACTFANART if not uservar.CONTACTFANART.endswith('://') else self.ADDON_FANART

        # Auto Update For Those With No Repo
        self.AUTOUPDATE = uservar.AUTOUPDATE

        # Auto Install Repo If Not Installed
        self.AUTOINSTALL = uservar.AUTOINSTALL
        self.REPOID = uservar.REPOID
        self.REPOADDONXML = uservar.REPOADDONXML
        self.REPOZIPURL = uservar.REPOZIPURL

        # Notification Window
        self.ENABLE_NOTIFICATION = uservar.ENABLE
        self.NOTIFICATION = uservar.NOTIFICATION
        self.HEADERTYPE = uservar.HEADERTYPE
        self.FONTHEADER = uservar.FONTHEADER
        self.HEADERMESSAGE = uservar.HEADERMESSAGE
        self.HEADERIMAGE = uservar.HEADERIMAGE
        self.FONTSETTINGS = uservar.FONTSETTINGS
        self.BACKGROUND = uservar.BACKGROUND
        self.BACKGROUND = self.BACKGROUND if not self.BACKGROUND == '' else self.ADDON_FANART

    def init_paths(self):
        # Static variables
        self.CLEANFREQ = ['Every Startup', 'Every Day', 'Every Three Days',
                          'Weekly', 'Monthly']
        self.LOGFILES = ['log', 'xbmc.old.log', 'kodi.log']
        self.DEFAULTPLUGINS = ['metadata.album.universal',
                               'metadata.artists.universal',
                               'metadata.common.fanart.tv',
                               'metadata.common.imdb.com',
                               'metadata.common.musicbrainz.org',
                               'metadata.themoviedb.org',
                               'metadata.tvdb.com',
                               'service.xbmc.versioncheck']
        self.USER_AGENT = ('Mozilla/5.0 (Windows NT 6.1) AppleWebKit/537.36'
                           ' (KHTML, like Gecko) Chrome/35.0.1916.153 Safari'
                           '/537.36 SE 2.X MetaSr 1.0')
        self.DB_FILES = ['Addons', 'ADSP', 'Epg', 'MyMusic', 'MyVideos',
                         'Textures', 'TV', 'ViewModes']
        self.EXCLUDE_FILES = ['onechannelcache.db', 'saltscache.db',
                              'saltscache.db-shm', 'saltscache.db-wal',
                              'saltshd.lite.db', 'saltshd.lite.db-shm',
                              'saltshd.lite.db-wal', 'queue.db',
                              'commoncache.db', 'access.log', 'trakt.db',
                              'video_cache.db', '.gitignore', '.DS_Store',
                              'Textures13.db', 'Thumbs.db']
        self.XMLS = ['advancedsettings.xml', 'sources.xml', 'favourites.xml',
                     'profiles.xml', 'playercorefactory.xml', 'guisettings.xml']
        self.MODURL = 'http://mirrors.kodi.tv/releases/android/arm/'
        self.MODURL2 = 'http://mirrors.kodi.tv/releases/android/arm64-v8a/'
        self.MODURL3 = 'http://mirrors.kodi.tv/releases/android/x86/'
        self.DEPENDENCIES = ['script.module.bottle', 'script.module.certifi',
                             'script.module.chardet', 'script.module.idna',
                             'script.module.requests', 'script.module.six',
                             'script.module.urllib3', 'script.module.web-pdb']

        # Default special paths
        self.XBMC = xbmcvfs.translatePath('special://xbmc/')
        self.HOME = xbmcvfs.translatePath('special://home/')
        self.TEMP = xbmcvfs.translatePath('special://temp/')
        self.MASTERPROFILE = xbmcvfs.translatePath('special://masterprofile/')
        self.PROFILE = xbmcvfs.translatePath('special://profile/')
        self.SUBTITLES = xbmcvfs.translatePath('special://subtitles/')
        self.USERDATA = xbmcvfs.translatePath('special://userdata/')
        self.DATABASE = xbmcvfs.translatePath('special://database/')
        self.THUMBNAILS = xbmcvfs.translatePath('special://thumbnails/')
        self.RECORDINGS = xbmcvfs.translatePath('special://recordings/')
        self.SCREENSHOTS = xbmcvfs.translatePath('special://screenshots/')
        self.MUSICPLAYLISTS = xbmcvfs.translatePath('special://musicplaylists/')
        self.VIDEOPLAYLISTS = xbmcvfs.translatePath('special://videoplaylists/')
        self.CDRIPS = xbmcvfs.translatePath('special://cdrips/')
        self.SKIN = xbmcvfs.translatePath('special://skin/')
        self.LOGPATH = xbmcvfs.translatePath('special://logpath/')

        # Constructed paths
        self.ADDONS = os.path.join(self.HOME, 'addons')
        self.KODIADDONS = os.path.join(self.XBMC, 'addons')
        self.PLUGIN = os.path.join(self.ADDONS, self.ADDON_ID)
        self.PACKAGES = os.path.join(self.ADDONS, 'packages')
        self.ADDON_DATA = os.path.join(self.USERDATA, 'addon_data')
        self.PLUGIN_DATA = os.path.join(self.ADDON_DATA, self.ADDON_ID)
        self.QRCODES = os.path.join(self.PLUGIN_DATA, 'QRCodes')
        self.SPEEDTEST = os.path.join(self.PLUGIN_DATA, 'SpeedTest')
        self.ARCHIVE_CACHE = os.path.join(self.TEMP, 'archive_cache')
        self.ART = os.path.join(self.PLUGIN, 'resources', 'art')
        self.DEBRIDFOLD = os.path.join(self.PLUGIN_DATA, 'debrid')
        self.TRAKTFOLD = os.path.join(self.PLUGIN_DATA, 'trakt')
        self.LOGINFOLD = os.path.join(self.PLUGIN_DATA, 'login')

        # File paths
        self.ADVANCED = os.path.join(self.USERDATA, 'advancedsettings.xml')
        self.SOURCES = os.path.join(self.USERDATA, 'sources.xml')
        self.GUISETTINGS = os.path.join(self.USERDATA, 'guisettings.xml')
        self.FAVOURITES = os.path.join(self.USERDATA, 'favourites.xml')
        self.PROFILES = os.path.join(self.USERDATA, 'profiles.xml')
        self.WIZLOG = os.path.join(self.PLUGIN_DATA, 'al8inamatrix.log')
        self.WHITELIST = os.path.join(self.PLUGIN_DATA, 'whitelist.txt')
        
        self.EXCLUDE_DIRS = [self.ADDON_PATH,
                             os.path.join(self.HOME, 'al8ina_credentials'),
                             os.path.join(self.HOME, 'cache'),
                             os.path.join(self.HOME, 'system'),
                             os.path.join(self.HOME, 'temp'),
                             os.path.join(self.HOME, 'My_Builds'),
                             os.path.join(self.HOME, 'cdm'),
                             os.path.join(self.ADDONS, 'temp'),
                             os.path.join(self.ADDONS, 'packages'),
                             os.path.join(self.ADDONS, 'archive_cache'),
                             os.path.join(self.USERDATA, 'Thumbnails'),
                             os.path.join(self.USERDATA, 'peripheral_data'),
                             os.path.join(self.USERDATA, 'library')]

    def init_settings(self):
        self.FIRSTRUN = self.get_setting('first_install')

        # Build variables
        self.BUILDNAME = self.get_setting('buildname')
        self.BUILDCHECK = self.get_setting('nextbuildcheck')
        self.DEFAULTSKIN = self.get_setting('defaultskin')
        self.DEFAULTNAME = self.get_setting('defaultskinname')
        self.DEFAULTIGNORE = self.get_setting('defaultskinignore')
        self.BUILDVERSION = self.get_setting('buildversion')
        self.BUILDTHEME = self.get_setting('buildtheme')
        self.BUILDLATEST = self.get_setting('latestversion')
        self.DISABLEUPDATE = self.get_setting('disableupdate')
        self.INSTALLED = self.get_setting('installed')
        self.EXTRACT = self.get_setting('extract')
        self.EXTERROR = self.get_setting('errors')
        
        # View variables
        self.SHOW17 = self.get_setting('show17')
        self.SHOW18 = self.get_setting('show18')
        self.SHOW19 = self.get_setting('show19')
        self.SHOW20 = self.get_setting('show20')
        self.SHOW21 = self.get_setting('show21')
        self.SHOWADULT = self.get_setting('adult')
        self.SEPARATE = self.get_setting('separate')
        self.DEVELOPER = self.get_setting('developer')
        
        # Auto-Clean variables
        self.AUTOCLEANUP = self.get_setting('autoclean')
        self.AUTOCACHE = self.get_setting('clearcache')
        self.AUTOPACKAGES = self.get_setting('clearpackages')
        self.AUTOTHUMBS = self.get_setting('clearthumbs')
        self.AUTOFREQ = self.get_setting('autocleanfreq')
        self.AUTOFREQ = int(float(self.AUTOFREQ)) if self.AUTOFREQ.isdigit() else 0
        self.AUTONEXTRUN = self.get_setting('nextautocleanup')
        self.THUMBSFREQ = self.get_setting('thumbsfreq')
        self.THUMBSFREQ = int(float(self.THUMBSFREQ)) if str(self.THUMBSFREQ).isdigit() else 4
        self.KEEPTMDBIMG = self.get_setting('keeptmdbimages') or 'true'
        
        # Video Cache variables
        self.INCLUDEVIDEO = self.get_setting('includevideo')
        self.INCLUDEALL = self.get_setting('includeall')
        self.INCLUDEMRSP = self.get_setting('includeromanianpack')
        
        # Notification variables
        self.NOTIFY = self.get_setting('notify')
        self.NOTEID = self.get_setting('noteid')
        self.NOTEDISMISS = self.get_setting('notedismiss')
        
        # Save Data variables
        self.TRAKTSAVE = self.get_setting('traktnextsave')
        self.DEBRIDSAVE = self.get_setting('debridnextsave')
        self.LOGINSAVE = self.get_setting('loginnextsave')
        self.KEEPFAVS = self.get_setting('keepfavourites')
        self.KEEPSOURCES = self.get_setting('keepsources')
        self.KEEPPROFILES = self.get_setting('keepprofiles')
        self.KEEPPLAYERCORE = self.get_setting('keepplayercore')
        self.KEEPADVANCED = self.get_setting('keepadvanced')
        self.KEEPGUISETTINGS = self.get_setting('keepguisettings')
        self.KEEPREPOS = self.get_setting('keeprepos')
        self.KEEPWHITELIST = self.get_setting('keepwhitelist')
        self.KEEPTRAKT = self.get_setting('keeptrakt')
        self.KEEPDEBRID = self.get_setting('keepdebrid')
        self.KEEPLOGIN = self.get_setting('keeplogin')
        self.KEEPOTHER = self.get_setting('keepother') or 'false'
        self.PRESERVE_CREDENTIALS = self.get_setting('preserve_credentials') or 'false'
        self.CREDENTIAL_VAULT_PATH = self.get_setting('credential_vault_path') or 'special://home/al8ina_credentials'

        # Backup variables (USB stick / internal Download folder / Kodi home / custom)
        self._compute_backup_location()

        # Logging variables
        self.DEBUGLEVEL = self.get_setting('debuglevel')
        self.ENABLEWIZLOG = self.get_setting('wizardlog')
        self.CLEANWIZLOG = self.get_setting('autocleanwiz')
        self.CLEANWIZLOGBY = self.get_setting('wizlogcleanby')
        self.CLEANDAYS = self.get_setting('wizlogcleandays')
        self.CLEANSIZE = self.get_setting('wizlogcleansize')
        self.CLEANLINES = self.get_setting('wizlogcleanlines')
        self.MAXWIZSIZE = [100, 200, 300, 400, 500, 1000]
        self.MAXWIZLINES = [100, 200, 300, 400, 500]
        self.MAXWIZDATES = [1, 2, 3, 7]
        self.KEEPOLDLOG = self.get_setting('oldlog') == 'true'
        self.KEEPWIZLOG = self.get_setting('wizlog') == 'true'
        self.KEEPCRASHLOG = self.get_setting('crashlog') == 'true'
        self.LOGEMAIL = self.get_setting('email')
        self.NEXTCLEANDATE = self.get_setting('nextwizcleandate')

    @staticmethod
    def _writable_folder(path):
        """Return True only if `path` can actually be created and written to."""
        try:
            if not os.path.isdir(path):
                os.makedirs(path)
            probe = os.path.join(path, '.al8ina_rw_test')
            with open(probe, 'w') as f:
                f.write('1')
            os.remove(probe)
            return True
        except Exception:
            return False

    @staticmethod
    def find_removable_storage():
        """Return the first writable removable/USB volume, or None.

        Android exposes USB sticks and SD cards as /storage/<UUID> backed by
        /mnt/media_rw/<UUID>. Internal storage (/storage/emulated, /sdcard)
        and Kodi's own sandbox are deliberately excluded.
        Windows: DRIVE_REMOVABLE volumes (USB sticks / SD cards) via Win32.
        """
        if os.name == 'nt':
            try:
                import ctypes
                get_drive_type = ctypes.windll.kernel32.GetDriveTypeW
                for i in range(26):
                    root = '{0}:\\'.format(chr(65 + i))
                    # DRIVE_REMOVABLE = 2 (sticks/SD); skip A:/B: floppy legacy
                    if i < 2:
                        continue
                    try:
                        if get_drive_type(root) == 2 and os.path.isdir(root) and Config._writable_folder(root):
                            return os.path.normpath(root)
                    except Exception:
                        continue
            except Exception:
                pass
            return None
        skip = {'emulated', 'self', 'sdcard', 'runtime', 'media_rw', 'usb',
                'by-name', 'sd', 'shared', 'internal', 'obb'}
        candidates = []
        for base in ('/storage', '/mnt/media_rw', '/mnt/usb', '/mnt/external_sd', '/media'):
            if not os.path.isdir(base):
                continue
            try:
                entries = sorted(os.listdir(base))
            except OSError:
                continue
            for entry in entries:
                if entry.lower() in skip:
                    continue
                path = os.path.join(base, entry)
                if os.path.isdir(path) and not os.path.islink(path):
                    candidates.append(path)
                # Linux mounts are usually /media/<user>/<label>
                if base == '/media' and os.path.isdir(path) and not os.path.islink(path):
                    try:
                        for sub in sorted(os.listdir(path)):
                            subpath = os.path.join(path, sub)
                            if os.path.isdir(subpath) and not os.path.islink(subpath):
                                candidates.append(subpath)
                    except OSError:
                        pass

        # Rank volumes reported by /proc/mounts as real removable filesystems first
        removable = set()
        try:
            with open('/proc/mounts', 'r') as f:
                for line in f:
                    parts = line.split()
                    if len(parts) < 3:
                        continue
                    src, target, fstype = parts[0], parts[1], parts[2]
                    if fstype in ('vfat', 'exfat', 'sdfat', 'fuse', 'fuseblk', 'ntfs', 'ntfs3') and (
                            '/media_rw/' in src or '/media_rw/' in target or
                            'usb' in src.lower() or
                            target.startswith('/mnt/usb') or target.startswith('/media/')):
                        removable.add(os.path.normpath(target))
                        # Android's user-visible mount point for /mnt/media_rw/<UUID>
                        if '/media_rw/' in target:
                            visible = os.path.join('/storage', os.path.basename(target))
                            if os.path.isdir(visible):
                                removable.add(visible)
        except Exception:
            pass

        ordered = sorted([p for p in candidates if os.path.normpath(p) in removable],
                         key=lambda p: 0 if p.startswith('/storage/') else 1)
        ordered += [p for p in candidates if os.path.normpath(p) not in removable]
        seen = set()
        for path in ordered:
            norm = os.path.normpath(path)
            if norm in seen:
                continue
            seen.add(norm)
            if Config._writable_folder(path):
                return norm
        return None

    def _compute_backup_location(self):
        """Resolve backup storage from the `backup_target` setting.

        0 = Auto (USB stick if mounted, else internal Download folder)
        1 = USB stick (removable storage, falls back to Download)
        2 = Internal Download folder (/storage/emulated/0/Download)
        3 = Kodi home (legacy special://home/My_Builds)
        4 = Custom folder (`path` setting)
        """
        raw = self.get_setting('backup_target')
        try:
            target = int(float(raw)) if raw not in ('', None, False) else 0
        except (TypeError, ValueError):
            target = 0

        android = bool(xbmc.getCondVisibility('System.Platform.Android'))
        # Folderul Download REAL al utilizatorului, indiferent de OS
        # (Windows: %USERPROFILE%\Downloads; Linux/macOS: ~/Downloads).
        # Inainte era rezolvat sub special://home (folderul Kodi), de unde
        # aparea folderul Al8inaBackups in plus sub profilul Kodi.
        download = '/storage/emulated/0/Download' if android else os.path.join(os.path.expanduser('~'), 'Downloads')
        usb = self.find_removable_storage()
        custom = self.get_setting('path') or ''
        if custom:
            custom = os.path.normpath(xbmcvfs.translatePath(custom))

        if target == 4 and custom:
            root, desc = custom, 'Custom'
        elif target == 3:
            root, desc = self.HOME, 'Kodi Home'
        elif target == 2:
            root, desc = download, 'Download'
        elif target == 1:
            root, desc = (usb, 'USB') if usb else (download, 'Download (no USB detected)')
        else:
            root, desc = (usb, 'USB (auto)') if usb else (download, 'Download (auto)')

        root = os.path.normpath(root)
        if desc.startswith('Kodi Home') or desc == 'Custom':
            self.BACKUPLOCATION = root
            self.MYBUILDS = os.path.join(root, 'My_Builds')
        else:
            self.BACKUPLOCATION = os.path.join(root, 'Al8inaBackups')
            self.MYBUILDS = self.BACKUPLOCATION
        self.BACKUPDESC = desc

    def set_backup_target(self, index):
        """Switch backup destination at runtime and create the new folder."""
        self.set_setting('backup_target', str(int(index)))
        self._compute_backup_location()
        from resources.libs.common import tools
        tools.ensure_folders()
        return self.MYBUILDS

    def get_setting(self, key, id=None):
        if id is not None and id != self.ADDON_ID:
            try:
                return xbmcaddon.Addon(id).getSetting(key)
            except Exception:
                return False

        if key not in self._settings:
            try:
                self._settings[key] = self.ADDON.getSetting(key)
            except Exception:
                return False

        return self._settings[key]

    def set_setting(self, key, value, id=None):
        # Kodi's setSetting requires unicode/str: coerce None/bool/int values
        # instead of raising "must be unicode or str" (seen in build installs).
        if value is None:
            value = ''
        elif not isinstance(value, str):
            value = str(value).lower() if isinstance(value, bool) else str(value)
        if id is not None and id != self.ADDON_ID:
            try:
                return xbmcaddon.Addon(id).setSetting(key, value)
            except Exception:
                return False

        try:
            result = self.ADDON.setSetting(key, value)
        except Exception:
            return False

        self._settings[key] = value
        return result

    def reload_settings(self):
        """Drop cached values, e.g. after the settings dialog was used."""
        self._settings.clear()

    def _live_setting(self, key):
        """Read a setting straight from Kodi (bypasses the cache so a checkbox
        changed in another process takes effect immediately)."""
        try:
            value = self.ADDON.getSetting(key)
            self._settings[key] = value
            return value
        except Exception:
            return self.get_setting(key)

    def credentials_enabled(self):
        """Single opt-in gate for EVERY credential / Save Data operation.

        Default is OFF: unless the user explicitly checks
        'Save Credentials to Save Data' (preserve_credentials=true), no Trakt,
        Debrid, Login, API key or vault data may be captured, written, restored
        or exported anywhere.
        """
        return str(self._live_setting('preserve_credentials')).lower() == 'true'

    def keep_credential(self, category):
        """Return True for a credential category only when the master opt-in is
        ON and that category's toggle is enabled.

        If the master was checked directly in the Settings dialog (where all
        category toggles are hidden/default false), treat an all-false set of
        category toggles as 'all enabled' so checking the one master checkbox
        really does save everything.
        """
        if not self.credentials_enabled():
            return False
        mapping = {'trakt': 'keeptrakt', 'debrid': 'keepdebrid',
                   'login': 'keeplogin', 'other': 'keepother'}
        key = mapping.get(category)
        if not key:
            return False
        flags = {k: str(self._live_setting(v)).lower() == 'true'
                 for k, v in mapping.items()}
        if not any(flags.values()):
            return True
        return flags[category]

    def set_credentials_optin(self, enabled, notify=True):
        """Flip the master switch together with all category toggles so one
        checkbox gives predictable, all-or-nothing behaviour."""
        state = 'true' if enabled else 'false'
        for key in ('preserve_credentials', 'keeptrakt', 'keepdebrid',
                    'keeplogin', 'keepother'):
            self.set_setting(key, state)
        self.reload_settings()

    def open_settings(self, id=None, cat=None, set=None, activate=False):
        offset = [(100,  200), (-100, -80)]
        if not id:
            id = self.ADDON_ID

        try:
            xbmcaddon.Addon(id).openSettings()
        except:
            from resources.libs.common import logging
            logging.log('Cannot open settings for {}'.format(id), level=xbmc.LOGERROR)

        # settings may have changed while the dialog was open
        self.reload_settings()
        
        if int(self.KODIV) < 18:
            use = 0
        else:
            use = 1

        if cat is not None:
            category_id = cat + offset[use][0]
            xbmc.executebuiltin('SetFocus({})'.format(category_id))
            if set is not None:
                setting_id = set + offset[use][1]
                xbmc.executebuiltin('SetFocus({})'.format(setting_id))
                
                if activate:
                    xbmc.executebuiltin('SendClick({})'.format(setting_id))
            

    def clear_setting(self, type):
        build = {'buildname': '', 'buildversion': '', 'buildtheme': '',
                 'latestversion': '', 'nextbuildcheck': '2019-01-01 00:00:00'}
        install = {'extract': '', 'errors': '', 'installed': ''}
        default = {'defaultskinignore': 'false', 'defaultskin': '',
                   'defaultskinname': ''}
        lookfeel = ['default.enablerssfeeds', 'default.font', 'default.rssedit',
                    'default.skincolors', 'default.skintheme',
                    'default.skinzoom', 'default.soundskin',
                    'default.startupwindow', 'default.stereostrength']
        if type == 'build':
            for element in build:
                self.set_setting(element, build[element])
            for element in install:
                self.set_setting(element, install[element])
            for element in default:
                self.set_setting(element, default[element])
            for element in lookfeel:
                self.set_setting(element, '')
        elif type == 'default':
            for element in default:
                self.set_setting(element, default[element])
            for element in lookfeel:
                self.set_setting(element, '')
        elif type == 'install':
            for element in install:
                self.set_setting(element, install[element])
        elif type == 'lookfeel':
            for element in lookfeel:
                self.set_setting(element, '')
        else:
            self.set_setting(type, '')


CONFIG = Config()

