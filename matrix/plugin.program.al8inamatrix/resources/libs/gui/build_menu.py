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

try:  # Python 3
    from urllib.parse import quote_plus
except ImportError:  # Python 2
    from urllib import quote_plus

from resources.libs import check
from resources.libs.common import directory
from resources.libs.common import tools
from resources.libs.common.config import CONFIG


class BuildMenu:

    def _visible_builds(self):
        """Parse CONFIG.BUILDFILE once (cached in check.py), honouring filters."""
        from resources.libs import test

        visible = []
        for data in check.build_list():
            name = data.get('name', '')
            adult = data.get('adult', 'no')
            if not CONFIG.SHOWADULT == 'true' and adult.lower() == 'yes':
                continue
            if not CONFIG.DEVELOPER == 'true' and test.str_test(name):
                continue
            visible.append(data)
        return visible

    def _list_all(self, builds, kodiv=None):
        for data in builds:
            name = data.get('name', '')
            version = data.get('version', '')
            kodi = data.get('kodi', '0')
            try:
                major = int(float(kodi))
            except (TypeError, ValueError):
                continue
            if kodiv and kodiv != major:
                continue
            description = data.get('description', '')
            icon = data.get('icon', '') or CONFIG.ADDON_ICON
            fanart = data.get('fanart', '') or CONFIG.ADDON_FANART
            menu = self.create_install_menu(name)
            directory.add_dir('[{0}] {1} (v{2})'.format(kodi, name, version),
                              {'mode': 'viewbuild', 'name': name},
                              description=description, fanart=fanart, icon=icon,
                              menu=menu, themeit=CONFIG.THEME2)

    def theme_count(self, name, count=True):
        # parsed once in check.py and cached: no re-download / re-regex here
        themes = [theme.get('name', '') for theme in check.theme_list(name).values()
                  if theme.get('name')]

        if not themes:
            return False

        if count:
            return len(themes)
        return themes

    def get_listing(self):
        builds = self._visible_builds()

        if not builds:
            directory.add_file('Kodi Version: {0}'.format(CONFIG.KODIV), icon=CONFIG.ICONBUILDS,
                               themeit=CONFIG.THEME3)
            directory.add_dir('Save Data Menu', {'mode': 'savedata'}, icon=CONFIG.ICONSAVE, themeit=CONFIG.THEME3)
            directory.add_separator()
            directory.add_file('No builds available / URL for txt file not valid', icon=CONFIG.ICONBUILDS,
                               themeit=CONFIG.THEME3)
            directory.add_file('{0}'.format(CONFIG.BUILDFILE), icon=CONFIG.ICONBUILDS, themeit=CONFIG.THEME3)
            return

        total, counts, adultcount, hidden = check.build_count()

        directory.add_file('Kodi Version: {0}'.format(CONFIG.KODIV), icon=CONFIG.ICONBUILDS,
                           themeit=CONFIG.THEME3)
        directory.add_dir('Save Data Menu', {'mode': 'savedata'}, icon=CONFIG.ICONSAVE, themeit=CONFIG.THEME3)
        directory.add_separator()

        if total == 1 and len(builds) == 1:
            self.view_build(builds[0].get('name', ''))
            return

        if CONFIG.SEPARATE == 'true':
            self._list_all(builds)
        else:
            names = {21: 'Omega', 20: 'Nexus', 19: 'Matrix', 18: 'Leia', 17: 'Krypton'}
            for major in sorted(counts, reverse=True):
                if counts[major] < 1:
                    continue
                key = 'show{0}'.format(major)
                shown = CONFIG.get_setting(key) == 'true'
                directory.add_file('[B]{0} {1} Builds ({2})[/B]'.format('-' if shown else '+',
                                                                        names.get(major, 'Kodi {0}'.format(major)),
                                                                        counts[major]),
                                   {'mode': 'togglesetting', 'name': key}, themeit=CONFIG.THEME3)
                if shown:
                    self._list_all(builds, kodiv=major)

    def view_build(self, name):
        if not check.check_build(name, 'version'):
            directory.add_file('Error reading the txt file.', themeit=CONFIG.THEME3)
            directory.add_file('{0} was not found in the builds list.'.format(name), themeit=CONFIG.THEME3)
            return

        (name, version, url, minor, gui, kodi, themefile, icon,
         fanart, preview, adult, info, description) = check.check_build(name, 'all')

        icon = icon or CONFIG.ADDON_ICON
        fanart = fanart or CONFIG.ADDON_FANART
        build = '{0} (v{1})'.format(name, version)

        updatecheck = CONFIG.BUILDNAME == name and tools.is_newer(version, CONFIG.BUILDVERSION)
        try:
            versioncheck = True if float(CONFIG.KODIV) == float(kodi) else False
        except (TypeError, ValueError):
            versioncheck = False
        previewcheck = tools.open_url(preview, check=True) if preview else False
        guicheck = tools.open_url(gui, check=True) if gui and len(gui) > 7 else False
        themes = check.theme_list(name)

        if updatecheck:
            build = '{0} [COLOR red][CURRENT v{1}][/COLOR]'.format(build, CONFIG.BUILDVERSION)

        directory.add_file(build, description=description, fanart=fanart, icon=icon, themeit=CONFIG.THEME4)
        directory.add_separator()
        directory.add_dir('Save Data Menu', {'mode': 'savedata'}, icon=CONFIG.ICONSAVE, themeit=CONFIG.THEME3)
        directory.add_file('Build Information', {'mode': 'buildinfo', 'name': name}, description=description,
                           fanart=fanart, icon=icon, themeit=CONFIG.THEME3)

        if previewcheck:
            directory.add_file('View Video Preview', {'mode': 'buildpreview', 'name': name},
                               description=description, fanart=fanart, icon=icon, themeit=CONFIG.THEME3)

        if versioncheck:
            directory.add_file(
                '[I]Build designed for Kodi v{0} (installed: v{1})[/I]'.format(str(kodi), str(CONFIG.KODIV)),
                fanart=fanart, icon=icon, themeit=CONFIG.THEME3)

        directory.add_separator('INSTALL')
        directory.add_file('Install', {'mode': 'install', 'action': 'build', 'name': name},
                           description=description, fanart=fanart, icon=icon, themeit=CONFIG.THEME1)

        if guicheck:
            directory.add_file('Apply guiFix', {'mode': 'install', 'action': 'gui', 'name': name},
                               description=description, fanart=fanart, icon=icon, themeit=CONFIG.THEME1)

        if themes:
            directory.add_separator('THEMES', fanart=fanart, icon=icon)
            for themename, themedata in themes.items():
                themedesc = themedata.get('description', '')
                themeadult = themedata.get('adult', 'no')
                if CONFIG.SHOWADULT != 'true' and themeadult.lower() == 'yes':
                    continue
                themeicon = themedata.get('icon', '') or icon
                themefanart = themedata.get('fanart', '') or fanart
                if themeicon != icon:
                    themeicon = themeicon if tools.open_url(themeicon, check=True) else icon
                if themefanart != fanart:
                    themefanart = themefanart if tools.open_url(themefanart, check=True) else fanart

                themetitle = themename if not themename == CONFIG.BUILDTHEME else "[B]{0} (Installed)[/B]".format(themename)
                directory.add_file(themetitle,
                                   {'mode': 'install', 'action': 'theme', 'name': name, 'url': themename},
                                   description=themedesc, fanart=themefanart, icon=themeicon,
                                   themeit=CONFIG.THEME3)

    def build_info(self, name):
        from resources.libs import check
        from resources.libs.common import logging
        from resources.libs.common import tools
        from resources.libs.gui import window

        if not tools.open_url(CONFIG.BUILDFILE, check=True):
            logging.log("Build text file not working: {0}".format(CONFIG.BUILDFILE))
            return

        if not check.check_build(name, 'url'):
            logging.log("Invalid Build Name!")
            return

        name, version, url, minor, gui_ignore, kodi, theme, icon, fanart, preview, adult, info, description = check.check_build(name, 'all')
        adult = 'Yes' if adult.lower() == 'yes' else 'No'

        info_response = tools.open_url(info) if info and len(info) > 7 else False
        extend = False
        if info_response:
            try:
                tname, extracted, zipsize, skin, created, programs, video, music, picture, repos, scripts, binaries = check.check_info(info_response.text)
                extend = True
            except Exception:
                extend = False

        themes = self.theme_count(name, count=False)

        msg = "[COLOR {0}]Build Name:[/COLOR] [COLOR {1}]{2}[/COLOR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, name)
        msg += "[COLOR {0}]Build Version:[/COLOR] [COLOR {1}]{2}[/COLOR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, version)
        if themes:
            msg += "[COLOR {0}]Build Theme(s):[/COLOR] [COLOR {1}]{2}[/COLOR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, ', '.join(themes))
        msg += "[COLOR {0}]Kodi Version:[/COLOR] [COLOR {1}]{2}[/COLOR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, kodi)
        msg += "[COLOR {0}]Adult Content:[/COLOR] [COLOR {1}]{2}[/COLOR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, adult)
        msg += "[COLOR {0}]Description:[/COLOR] [COLOR {1}]{2}[/COLOR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, description)

        from resources.libs import verify
        expected = verify.expected_for(name, version)
        if expected.get('size'):
            try:
                msg += "[COLOR {0}]Verified Zip Size:[/COLOR] [COLOR {1}]{2}[/COLOR][CR]".format(
                    CONFIG.COLOR2, CONFIG.COLOR1, tools.convert_size(int(float(expected['size']))))
            except (TypeError, ValueError):
                pass
        if expected.get('sha256'):
            msg += "[COLOR {0}]Verified SHA-256:[/COLOR] [COLOR {1}]{2}[/COLOR][CR]".format(
                CONFIG.COLOR2, CONFIG.COLOR1, expected['sha256'])

        if extend:
            msg += "[COLOR {0}]Latest Update:[/COLOR] [COLOR {1}]{2}[/COLOR][CR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, created)
            msg += "[COLOR {0}]Extracted Size:[/COLOR] [COLOR {1}]{2}[/COLOR][CR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, tools.convert_size(int(float(extracted))))
            msg += "[COLOR {0}]Zip Size:[/COLOR] [COLOR {1}]{2}[/COLOR][CR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, tools.convert_size(int(float(zipsize))))
            msg += "[COLOR {0}]Skin Name:[/COLOR] [COLOR {1}]{2}[/COLOR][CR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, skin)
            msg += "[COLOR {0}]Programs:[/COLOR] [COLOR {1}]{2}[/COLOR][CR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, programs)
            msg += "[COLOR {0}]Video:[/COLOR] [COLOR {1}]{2}[/COLOR][CR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, video)
            msg += "[COLOR {0}]Music:[/COLOR] [COLOR {1}]{2}[/COLOR][CR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, music)
            msg += "[COLOR {0}]Pictures:[/COLOR] [COLOR {1}]{2}[/COLOR][CR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, picture)
            msg += "[COLOR {0}]Repositories:[/COLOR] [COLOR {1}]{2}[/COLOR][CR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, repos)
            msg += "[COLOR {0}]Scripts:[/COLOR] [COLOR {1}]{2}[/COLOR][CR][CR]".format(CONFIG.COLOR2, CONFIG.COLOR1, scripts)
            msg += "[COLOR {0}]Binaries:[/COLOR] [COLOR {1}]{2}[/COLOR]".format(CONFIG.COLOR2, CONFIG.COLOR1, binaries)

        window.show_text_box("Viewing Build Info: {0}".format(name), msg)

    def build_video(self, name):
        from resources.libs import check
        from resources.libs.common import logging
        from resources.libs.common import tools

        videofile = check.check_build(name, 'preview')
        if tools.open_url(videofile, check=True):
            if 'rumble.com' in str(videofile):
                tools.play_rumble(videofile)
            else:
                tools.play_youtube(videofile)
        else:
            logging.log("[{0}]Unable to find url for video preview".format(name))

    def create_install_menu(self, name):
        menu_items = []

        buildname = quote_plus(name)
        menu_items.append((CONFIG.THEME2.format(name), 'RunAddon({0}, ?mode=viewbuild&name={1})'.format(CONFIG.ADDON_ID, buildname)))
        menu_items.append((CONFIG.THEME3.format('Fresh Install'), 'RunPlugin(plugin://{0}/?mode=install&action=build&name={1}&url=fresh)'.format(CONFIG.ADDON_ID, buildname)))
        menu_items.append((CONFIG.THEME3.format('Normal Install'), 'RunPlugin(plugin://{0}/?mode=install&action=build&name={1}&url=normal)'.format(CONFIG.ADDON_ID, buildname)))
        menu_items.append((CONFIG.THEME3.format('Apply guiFix'), 'RunPlugin(plugin://{0}/?mode=install&action=gui&name={1})'.format(CONFIG.ADDON_ID, buildname)))
        menu_items.append((CONFIG.THEME3.format('Build Information'), 'RunPlugin(plugin://{0}/?mode=buildinfo&name={1})'.format(CONFIG.ADDON_ID, buildname)))
        menu_items.append((CONFIG.THEME2.format('{0} Settings'.format(CONFIG.ADDONTITLE)), 'RunPlugin(plugin://{0}/?mode=settings)'.format(CONFIG.ADDON_ID)))

        return menu_items
