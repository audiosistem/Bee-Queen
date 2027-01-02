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

from resources.libs import check
from resources.libs import db
from resources.libs import extract
from resources.libs import install
from resources.libs import skin
from resources.libs.common import logging
from resources.libs.common import tools
from resources.libs.common.config import CONFIG
from resources.libs.downloader import Downloader


class Wizard:

    def __init__(self):
        tools.ensure_folders(CONFIG.PACKAGES)
        
        self.dialog = xbmcgui.Dialog()
        self.dialogProgress = xbmcgui.DialogProgress()

    def _progress(self, percent, message=''):
        """Update the progress dialog, creating it if Kodi has not yet done so."""
        try:
            self.dialogProgress.update(percent, message)
        except RuntimeError:
            self.dialogProgress.create(CONFIG.ADDONTITLE, message)
            self.dialogProgress.update(percent, message)

    def _prompt_for_wipe(self):
        # Should we wipe first?
        if self.dialog.yesno(CONFIG.ADDONTITLE,
                           "[COLOR {0}]Do you wish to restore your".format(CONFIG.COLOR2) +'\n' + "Kodi configuration to default settings" + '\n' + "Before installing the build backup?[/COLOR]",
                           nolabel='[B][COLOR red]No[/COLOR][/B]',
                           yeslabel='[B][COLOR springgreen]Yes[/COLOR][/B]'):
            install.wipe()

    def build(self, name, over=False):
        # Credentials are captured by install.wipe() (via credman.capture()) and
        # restored into the freshly extracted build below via credman.restore().
        temp_kodiv = int(CONFIG.KODIV)
        try:
            buildv = int(float(check.check_build(name, 'kodi')))
        except (TypeError, ValueError):
            self.dialog.ok(CONFIG.ADDONTITLE, '[COLOR {0}]Build "{1}" was not found in the builds list (or has an invalid Kodi version).[/COLOR]'.format(CONFIG.COLOR2, name))
            logging.log("Build install aborted: missing/invalid kodi version for {0}".format(name), level=xbmc.LOGERROR)
            return

        if not temp_kodiv == buildv:
            warning = True
        else:
            warning = False

        if warning:
            yes_pressed = self.dialog.yesno("{0} - [COLOR red]WARNING!![/COLOR]".format(CONFIG.ADDONTITLE), '[COLOR {0}]There is a chance that the skin will not appear correctly'.format(CONFIG.COLOR2) + '\n' + 'When installing a {0} build on a Kodi {1} install'.format(check.check_build(name, 'kodi'), CONFIG.KODIV) + '\n' + 'Would you still like to install: [COLOR {0}]{1} v{2}[/COLOR]?[/COLOR]'.format(CONFIG.COLOR1, name, check.check_build(name, 'version')), nolabel='[B][COLOR red]No, Cancel[/COLOR][/B]', yeslabel='[B][COLOR springgreen]Yes, Install[/COLOR][/B]')
        else:
            if over:
                yes_pressed = 1
            else:
                yes_pressed = self.dialog.yesno(CONFIG.ADDONTITLE, '[COLOR {0}]Would you like to Download and Install: '.format(CONFIG.COLOR2) + '[COLOR {0}]{1} v{2}[/COLOR]?[/COLOR]'.format(CONFIG.COLOR1, name, check.check_build(name,'version')), nolabel='[B][COLOR red]No, Cancel[/COLOR][/B]', yeslabel='[B][COLOR springgreen]Yes, Install[/COLOR][/B]')
        if yes_pressed:
            buildzip = check.check_build(name, 'url')
            if not buildzip:
                self.dialog.ok(CONFIG.ADDONTITLE, '[COLOR {0}]No download link found for "{1}". Please check the builds list.[/COLOR]'.format(CONFIG.COLOR2, name))
                logging.log("Build install aborted: no url for {0}".format(name), level=xbmc.LOGERROR)
                return

            zipname = name.replace('\\', '').replace('/', '').replace(':', '').replace('*', '').replace('?', '').replace('"', '').replace('<', '').replace('>', '').replace('|', '')
            version = check.check_build(name, 'version')

            from resources.libs import verify
            expected = verify.expected_for(name, version)
            expected_size = expected.get('size')

            # Make sure there is room to extract the build BEFORE touching Kodi.
            if expected_size:
                try:
                    needed = int(float(expected_size)) * 2
                    free_home = verify.disk_free(CONFIG.HOME)
                    if free_home is not None and free_home < needed:
                        self.dialog.ok(CONFIG.ADDONTITLE,
                                       '[COLOR {0}]Not enough free space to install {1}[/COLOR]\n'
                                       'Required (download + extract): ~{2}\nAvailable: {3}'.format(
                                           CONFIG.COLOR2, name,
                                           tools.convert_size(needed), tools.convert_size(free_home)))
                        return
                except (TypeError, ValueError):
                    pass

            # Download to addons/packages (excluded from wipe), not to the
            # user's USB/Download backup folder.
            lib = os.path.join(CONFIG.PACKAGES, '{0}.zip'.format(zipname))

            try:
                os.remove(lib)
            except:
                pass

            ok = Downloader().download(
                buildzip, lib,
                expected_size=expected.get('size'),
                expected_sha256=expected.get('sha256'),
                expected_md5=expected.get('md5'),
                check_build_structure=True,
            )

            if not ok:
                # Nothing was wiped: the existing Kodi setup stays untouched.
                logging.log('[Integrity] Aborting install of {0}: download failed verification'.format(name),
                            level=xbmc.LOGERROR)
                return

            # only reset the current build once the new zip is safely verified on disk
            CONFIG.clear_setting('build')
            from resources.libs import credman
            credman.capture(force=True)
            install.wipe()

            # Defensive: if any cleanup removed the verified archive during wipe,
            # fetch it again before touching the freshly wiped Kodi home.
            if not os.path.isfile(lib) and Downloader().download(
                    buildzip, lib,
                    expected_size=expected.get('size'),
                    expected_sha256=expected.get('sha256'),
                    expected_md5=expected.get('md5'),
                    check_build_structure=True):
                logging.log('[Integrity] Re-downloaded build archive after wipe: {0}'.format(lib),
                            level=xbmc.LOGINFO)
            if not os.path.isfile(lib):
                CONFIG.set_setting('installed', '')
                logging.log('[Integrity] Build archive missing after wipe; install aborted: {0}'.format(lib),
                            level=xbmc.LOGERROR)
                self.dialog.ok(CONFIG.ADDONTITLE,
                               '[COLOR {0}]Build archive missing after reset.[/COLOR]\n'
                               'Please retry the installation.'.format(CONFIG.COLOR2))
                return

            try:
                skin.look_and_feel_data('save')

                title = '[COLOR {0}][B]Installing:[/B][/COLOR] [COLOR {1}]{2} v{3}[/COLOR]'.format(CONFIG.COLOR2, CONFIG.COLOR1, name, check.check_build(name, 'version'))
                self.dialogProgress.create(CONFIG.ADDONTITLE, title + '\n' + 'Please Wait')
                self._progress(0, title + '\n' + 'Please Wait')
                percent, errors, error = extract.all(lib, CONFIG.HOME, title=title)

                skin.skin_to_default('Build Install')

                if int(float(percent)) > 0:
                    db.fix_metas()
                    CONFIG.set_setting('buildname', name)
                    CONFIG.set_setting('buildversion', check.check_build(name, 'version'))
                    CONFIG.set_setting('buildtheme', '')
                    CONFIG.set_setting('latestversion', check.check_build(name, 'version'))
                    CONFIG.set_setting('nextbuildcheck', tools.get_date(days=CONFIG.UPDATECHECK, formatted=True))
                    CONFIG.set_setting('installed', 'true')
                    CONFIG.set_setting('extract', percent)
                    CONFIG.set_setting('errors', errors)
                    logging.log('INSTALLED {0}: [ERRORS:{1}]'.format(percent, errors))

                    try:
                        os.remove(lib)
                    except:
                        pass

                    if int(float(errors)) > 0:
                        yes_pressed = self.dialog.yesno(CONFIG.ADDONTITLE,
                                           '[COLOR {0}][COLOR {1}]{2} v{3}[/COLOR]'.format(CONFIG.COLOR2, CONFIG.COLOR1, name, check.check_build(name, 'version')) +'\n' + 'Completed: [COLOR {0}]{1}{2}[/COLOR] [Errors:[COLOR {3}]{4}[/COLOR]]'.format(CONFIG.COLOR1, percent, '%', CONFIG.COLOR1, errors) + '\n' + 'Would you like to view the errors?[/COLOR]',
                                           nolabel='[B][COLOR red]No Thanks[/COLOR][/B]',
                                           yeslabel='[B][COLOR springgreen]View Errors[/COLOR][/B]')
                        if yes_pressed:
                            from resources.libs.gui import window
                            window.show_text_box("Viewing Build Install Errors", error)
                    self.dialogProgress.close()

                    from resources.libs.gui.build_menu import BuildMenu
                    themecount = BuildMenu().theme_count(name)

                    if themecount > 0:
                        self.theme(name, 'theme')

                    db.addon_database(CONFIG.ADDON_ID, 1)
                    db.force_check_updates(over=True)

                    # Inject the user's saved credentials into the newly installed
                    # build (which normally ships with no credentials at all).
                    credman.restore()

                    self.dialog.ok(CONFIG.ADDONTITLE, "[COLOR {0}]Build installed successfully![/COLOR]\n[COLOR {1}]To save changes you now need to force close Kodi, Press OK to force close Kodi[/COLOR]".format(CONFIG.COLOR2, CONFIG.COLOR1))
                    tools.kill_kodi(over=True)
                else:
                    from resources.libs.gui import window
                    CONFIG.set_setting('installed', '')
                    self.dialogProgress.close()
                    window.show_text_box("Viewing Build Install Errors", error)
            except Exception as e:
                try:
                    self.dialogProgress.close()
                except Exception:
                    pass
                CONFIG.set_setting('installed', '')
                logging.log('[Install] Build install failed for {0}: {1}'.format(name, e),
                            level=xbmc.LOGERROR)
                self.dialog.ok(CONFIG.ADDONTITLE,
                               '[COLOR {0}]Build install failed:[/COLOR]\n{1}\n'
                               'Your downloaded archive has been kept in {2} so you can retry.'
                               .format(CONFIG.COLOR2, str(e), CONFIG.PACKAGES))
        else:
            logging.log_notify(CONFIG.ADDONTITLE,
                               '[COLOR {0}]Build Install: Cancelled![/COLOR]'.format(CONFIG.COLOR2))

    def gui(self, name, over=False):
        if name == CONFIG.get_setting('buildname'):
            if over:
                yes_pressed = 1
            else:
                yes_pressed = self.dialog.yesno(CONFIG.ADDONTITLE,
                                   '[COLOR {0}]Would you like to apply the guifix for:'.format(CONFIG.COLOR2) + '\n' + '[COLOR {0}]{1}[/COLOR]?[/COLOR]'.format(CONFIG.COLOR1, name),
                                   nolabel='[B][COLOR red]No, Cancel[/COLOR][/B]',
                                   yeslabel='[B][COLOR springgreen]Apply Fix[/COLOR][/B]')
        else:
            yes_pressed = self.dialog.yesno("{0} - [COLOR red]WARNING!![/COLOR]".format(CONFIG.ADDONTITLE),
                               "[COLOR {0}][COLOR {1}]{2}[/COLOR] community build is not currently installed.".format(CONFIG.COLOR2, CONFIG.COLOR1, name) + '\n' + "Would you like to apply the guiFix anyways?.[/COLOR]",
                               nolabel='[B][COLOR red]No, Cancel[/COLOR][/B]',
                               yeslabel='[B][COLOR springgreen]Apply Fix[/COLOR][/B]')
        if yes_pressed:
            guizip = check.check_build(name, 'gui')
            zipname = name.replace('\\', '').replace('/', '').replace(':', '').replace('*', '').replace('?', '').replace('"', '').replace('<', '').replace('>', '').replace('|', '')

            response = tools.open_url(guizip, check=True)
            if not response:
                logging.log_notify(CONFIG.ADDONTITLE,
                                   '[COLOR {0}]GuiFix: Invalid Zip Url![/COLOR]'.format(CONFIG.COLOR2))
                return

            self.dialogProgress.create(CONFIG.ADDONTITLE, '[COLOR {0}][B]Downloading GuiFix:[/B][/COLOR] [COLOR {1}]{2}[/COLOR]'.format(CONFIG.COLOR2, CONFIG.COLOR1, name), '', 'Please Wait')

            lib = os.path.join(CONFIG.PACKAGES, '{0}_guisettings.zip'.format(zipname))
            
            try:
                os.remove(lib)
            except:
                pass

            if not Downloader().download(guizip, lib) or not os.path.exists(lib) or os.path.getsize(lib) == 0:
                try:
                    os.remove(lib)
                except:
                    pass

                self.dialogProgress.close()
                return
            
            title = '[COLOR {0}][B]Installing:[/B][/COLOR] [COLOR {1}]{2}[/COLOR]'.format(CONFIG.COLOR2, CONFIG.COLOR1, name)
            self._progress(0, title + '\n' + 'Please Wait')
            extract.all(lib, CONFIG.USERDATA, title=title)
            self.dialogProgress.close()
            skin.skin_to_default('Build Install')
            skin.look_and_feel_data('save')
            installed = db.grab_addons(lib)
            db.addon_database(installed, 1, True)
            from resources.libs import credman
            credman.restore()

            self.dialog.ok(CONFIG.ADDONTITLE, "[COLOR {0}]To save changes you now need to force close Kodi, Press OK to force close Kodi[/COLOR]".format(CONFIG.COLOR2))
            tools.kill_kodi(over=True)
        else:
            logging.log_notify(CONFIG.ADDONTITLE,
                               '[COLOR {0}]GuiFix: Cancelled![/COLOR]'.format(CONFIG.COLOR2))

    def theme(self, name, theme, over=False):
        installtheme = False

        if not theme:
            themefile = check.check_build(name, 'theme')

            response = tools.open_url(themefile, check=True)
            if response:
                from resources.libs.gui.build_menu import BuildMenu
                themes = BuildMenu().theme_count(name, False)
                if len(themes) > 0:
                    if self.dialog.yesno(CONFIG.ADDONTITLE, "[COLOR {0}]The Build [COLOR {1}]{2}[/COLOR] comes with [COLOR {3}]{4}[/COLOR] different themes".format(CONFIG.COLOR2, CONFIG.COLOR1, name, CONFIG.COLOR1, len(themes)) + '\n' + "Would you like to install one now?[/COLOR]",
                                    yeslabel="[B][COLOR springgreen]Install Theme[/COLOR][/B]",
                                    nolabel="[B][COLOR red]Cancel Themes[/COLOR][/B]"):
                        logging.log("Theme List: {0}".format(str(themes)))
                        ret = self.dialog.select(CONFIG.ADDONTITLE, themes)
                        logging.log("Theme install selected: {0}".format(ret))
                        if not ret == -1:
                            theme = themes[ret]
                            installtheme = True
                        else:
                            logging.log_notify(CONFIG.ADDONTITLE,
                                               '[COLOR {0}]Theme Install: Cancelled![/COLOR]'.format(CONFIG.COLOR2))
                            return
                    else:
                        logging.log_notify(CONFIG.ADDONTITLE,
                                           '[COLOR {0}]Theme Install: Cancelled![/COLOR]'.format(CONFIG.COLOR2))
                        return
            else:
                logging.log_notify(CONFIG.ADDONTITLE,
                                   '[COLOR {0}]Theme Install: None Found![/COLOR]'.format(CONFIG.COLOR2))
        else:
            installtheme = self.dialog.yesno(CONFIG.ADDONTITLE, '[COLOR {0}]Would you like to install the theme:'.format(CONFIG.COLOR2) +' \n' + '[COLOR {0}]{1}[/COLOR]'.format(CONFIG.COLOR1, theme) + '\n' + 'for [COLOR {0}]{1} v{2}[/COLOR]?[/COLOR]'.format(CONFIG.COLOR1, name, check.check_build(name,'version')),yeslabel="[B][COLOR springgreen]Install Theme[/COLOR][/B]", nolabel="[B][COLOR red]Cancel Themes[/COLOR][/B]")
                                        
        if installtheme:
            themezip = check.check_theme(name, theme, 'url')
            zipname = name.replace('\\', '').replace('/', '').replace(':', '').replace('*', '').replace('?', '').replace('"', '').replace('<', '').replace('>', '').replace('|', '')

            response = tools.open_url(themezip, check=True)
            if not response:
                logging.log_notify(CONFIG.ADDONTITLE,
                                   '[COLOR {0}]Theme Install: Invalid Zip Url![/COLOR]'.format(CONFIG.COLOR2))
                return False

            self.dialogProgress.create(CONFIG.ADDONTITLE, '[COLOR {0}][B]Downloading:[/B][/COLOR] [COLOR {1}]{2}[/COLOR]'.format(CONFIG.COLOR2, CONFIG.COLOR1, zipname) +' \n' + 'Please Wait')

            lib = os.path.join(CONFIG.PACKAGES, '{0}.zip'.format(zipname))
            
            try:
                os.remove(lib)
            except:
                pass

            if not Downloader().download(themezip, lib) or not os.path.exists(lib) or os.path.getsize(lib) == 0:
                try:
                    os.remove(lib)
                except:
                    pass
                    
                return
            
            self._progress(0, '\n' + "Installing {0}".format(name))

            test1 = False
            test2 = False
            
            from resources.libs import skin
            from resources.libs import test
            test1 = test.test_theme(lib) if CONFIG.SKIN not in skin.DEFAULT_SKINS else False
            test2 = test.test_gui(lib) if CONFIG.SKIN not in skin.DEFAULT_SKINS else False

            if test1:
                skin.look_and_feel_data('save')
                swap = skin.skin_to_default('Theme Install')

                if not swap:
                    return False

                xbmc.sleep(500)

            title = '[COLOR {0}][B]Installing Theme:[/B][/COLOR] [COLOR {1}]{2}[/COLOR]'.format(CONFIG.COLOR2, CONFIG.COLOR1, theme)
            self._progress(0, title + '\n' + 'Please Wait')
            percent, errors, error = extract.all(lib, CONFIG.HOME, title=title)
            CONFIG.set_setting('buildtheme', theme)
            logging.log('INSTALLED {0}: [ERRORS:{1}]'.format(percent, errors))
            self.dialogProgress.close()

            db.force_check_updates(over=True)
            installed = db.grab_addons(lib)
            db.addon_database(installed, 1, True)

            if test2:
                skin.look_and_feel_data('save')
                skin.skin_to_default("Theme Install")
                gotoskin = CONFIG.get_setting('defaultskin')
                skin.switch_to_skin(gotoskin, "Theme Installer")
                skin.look_and_feel_data('restore')
            elif test1:
                skin.look_and_feel_data('save')
                skin.skin_to_default("Theme Install")
                gotoskin = CONFIG.get_setting('defaultskin')
                skin.switch_to_skin(gotoskin, "Theme Installer")
                skin.look_and_feel_data('restore')
            else:
                xbmc.executebuiltin("ReloadSkin()")
                xbmc.sleep(1000)
                xbmc.executebuiltin("Container.Refresh()")
            from resources.libs import credman
            credman.restore()
        else:
            logging.log_notify(CONFIG.ADDONTITLE,
                               '[COLOR {0}]Theme Install: Cancelled![/COLOR]'.format(CONFIG.COLOR2))


def wizard(action, name, url):
    cls = Wizard()

    if action in ['fresh', 'normal']:
        cls.build(name)
    elif action == 'gui':
        cls.gui(name)
    elif action == 'theme':
        cls.theme(name, url)
