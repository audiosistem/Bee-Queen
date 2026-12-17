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
import json
import os
import re
import sys
import time

from urllib.request import urlopen
from urllib.request import Request

from resources.libs.common.config import CONFIG


# ---------------------------------------------------------------------------
# Parsed file cache
#
# Everything below used to re-download CONFIG.BUILDFILE and re-run the same
# mega-regex for every single field it needed (`version`, `icon`, `fanart`,
# `url`...).  A build screen therefore hit the network dozens of times.  The
# list is now downloaded and parsed once, then every lookup is a dict read.
# ---------------------------------------------------------------------------

_BUILD_FIELDS = ('name', 'version', 'url', 'minor', 'gui', 'kodi', 'theme', 'icon',
                 'fanart', 'preview', 'adult', 'info', 'description')
_BUILDS = None          # name -> dict of fields
_WIZARDS = None         # addon id -> (version, zip)
_THEMES = {}            # theme list url -> {theme name: dict}

# The in-memory caches above do not survive between plugin invocations
# (each is a fresh interpreter), so every menu opening re-downloaded the
# build list from a slow host (~4s stall). Persist successful parses on
# disk for _DISK_CACHE_TTL seconds; failures are never cached.
_DISK_CACHE_TTL = 6 * 60 * 60
_DISK_CACHE_NAME = 'build_list_cache.json'


def _disk_cache_path():
    return os.path.join(CONFIG.PLUGIN_DATA, _DISK_CACHE_NAME)


def _disk_cache_load():
    try:
        with open(_disk_cache_path(), 'r', encoding='utf-8') as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _disk_cache_store(section, key, value):
    try:
        cache = _disk_cache_load()
        cache.setdefault(section, {})[key] = [time.time(), value]
        if not os.path.exists(CONFIG.PLUGIN_DATA):
            os.makedirs(CONFIG.PLUGIN_DATA)
        with open(_disk_cache_path(), 'w', encoding='utf-8') as handle:
            json.dump(cache, handle)
    except Exception:
        pass


def _disk_cache_fresh(section, key):
    entry = _disk_cache_load().get(section, {}).get(key)
    if entry and time.time() - entry[0] < _DISK_CACHE_TTL:
        return entry[1]
    return None

_ATTR_RE = re.compile(r'([A-Za-z_]\w*)="([^"]*)"')


def _parse_attrs(text):
    """Every key="value" pair in `text`, first occurrence wins."""
    attrs = {}
    for key, value in _ATTR_RE.findall(text):
        attrs.setdefault(key, value)
    return attrs


def _parse_blocks(link, start_attr='name'):
    """Split a builds/themes file into {start_attr: {other attributes}}.

    The files are plain `key="value"` lists, all on one line after clean_text(),
    so they are parsed as attributes instead of relying on field order.  A
    missing field therefore cannot shift or break the entries around it.
    """
    blocks = []
    for part in link.split(start_attr + '="')[1:]:
        first, _, rest = part.partition('"')
        attrs = {start_attr: first}
        for key, value in _parse_attrs(rest).items():
            attrs.setdefault(key, value)
        blocks.append(attrs)
    return blocks


def _build_list():
    """Return {build name: {...}} parsed from CONFIG.BUILDFILE (cached)."""
    global _BUILDS
    if _BUILDS is not None:
        return _BUILDS

    cached = _disk_cache_fresh('builds', 'list')
    if cached is not None:
        _BUILDS = cached
        return _BUILDS

    from resources.libs.common import tools

    _BUILDS = {}
    response = tools.open_url(CONFIG.BUILDFILE)
    if response:
        for attrs in _parse_blocks(tools.clean_text(response.text)):
            if 'version' in attrs and 'url' in attrs:
                _BUILDS[attrs['name']] = attrs
    if _BUILDS:
        _disk_cache_store('builds', 'list', _BUILDS)
    return _BUILDS


def _theme_list(url):
    """Return {theme name: {...}} for a themes file."""
    if url in _THEMES:
        return _THEMES[url]

    entry = _disk_cache_load().get('themes', {}).get(url)
    if entry:
        age = time.time() - entry[0]
        # positive results live for the full TTL; empty results are only
        # negative-cached for 10 minutes so a transient failure cannot
        # hide real themes for hours (and does not re-download either)
        if entry[1] and age < _DISK_CACHE_TTL:
            _THEMES[url] = entry[1]
            return entry[1]
        if not entry[1] and age < 600:
            _THEMES[url] = {}
            return {}

    from resources.libs.common import tools

    parsed = {}
    response = tools.open_url(url)
    if response:
        for attrs in _parse_blocks(tools.clean_text(response.text)):
            parsed[attrs['name']] = attrs
    _THEMES[url] = parsed
    _disk_cache_store('themes', url, parsed)
    return parsed


def reset_cache():
    """Forget parsed builds/themes (after a build list update, for example)."""
    global _BUILDS, _WIZARDS
    _BUILDS = None
    _WIZARDS = None
    _THEMES.clear()
    try:
        if os.path.exists(_disk_cache_path()):
            os.remove(_disk_cache_path())
    except Exception:
        pass


def check_paths():
    from resources.libs.common import logging

    dialog = xbmcgui.Dialog()
    
    logging.log("[Path Check] Started")
    path = CONFIG.ADDON_PATH
    pathclean = CONFIG.ADDON_PATH.replace('\\','/')
    folderpath = pathclean.split('/')[-2]
    if not CONFIG.ADDON_ID == folderpath:
        dialog.ok(CONFIG.ADDONTITLE,
                      '[COLOR {0}]Please make sure that the plugin folder is the same as the add-on id.[/COLOR]'.format(CONFIG.COLOR2) + '\n' + '[COLOR {0}]Plugin ID:[/COLOR] [COLOR {1}]{2}[/COLOR]'.format(CONFIG.COLOR2, CONFIG.COLOR1, CONFIG.ADDON_ID) + '\n' + '[COLOR {0}]Plugin Folder:[/COLOR] [COLOR {1}]{2}[/COLOR]'.format(CONFIG.COLOR2, CONFIG.COLOR1, path))
        logging.log("[Path Check] ADDON_ID and plugin folder doesnt match. {0} / {1} ".format(CONFIG.ADDON_ID, path))
    else:
        logging.log("[Path Check] Good!")


def check_build(name, ret):
    data = _build_list().get(name)

    if not data:
        return False

    if ret == 'all':
        return tuple(data.get(field, '') for field in _BUILD_FIELDS)

    return data.get(ret, False)


def check_info(name):
    attrs = _parse_attrs(name.replace('\n', '').replace('\r', '').replace('\t', ''))
    if 'name' not in attrs:
        return False

    # same tuple order as before, callers unpack it
    return tuple(attrs.get(field, '') for field in (
        'name', 'extracted', 'zipsize', 'skin', 'created', 'programs',
        'video', 'music', 'picture', 'repos', 'scripts', 'binaries'))


def theme_list(name):
    """{theme name: attrs} for a build's theme file (cached by URL)."""
    url = check_build(name, 'theme')
    if not url:
        return {}
    # Some builds point 'theme' at a preview image instead of a themes
    # file: never download an image as if it were a theme list.
    clean_url = url.lower().split('?')[0]
    if clean_url.endswith(('.jpg', '.jpeg', '.png', '.gif', '.webp')):
        return {}
    return _theme_list(url)


def check_theme(name, theme, ret):
    url = check_build(name, 'theme')
    if not url:
        return False

    match = _theme_list(url).get(theme)
    if not match:
        return False

    theme_name = match.get('name', theme)
    theme_url = match.get('url', '')
    theme_icon = match.get('icon', '')
    theme_fanart = match.get('fanart', '')
    theme_adult = match.get('adult', '')
    theme_description = match.get('description', '')

    if ret == 'url':
        return theme_url
    elif ret == 'icon':
        return theme_icon
    elif ret == 'fanart':
        return theme_fanart
    elif ret == 'adult':
        return theme_adult
    elif ret == 'description':
        return theme_description
    elif ret == 'all':
        return theme_name, theme, theme_url, theme_icon, theme_fanart, theme_adult, theme_description


def check_wizard(ret):
    global _WIZARDS

    if _WIZARDS is None:
        from resources.libs.common import tools

        _WIZARDS = {}
        response = tools.open_url(CONFIG.BUILDFILE)
        if response:
            link = tools.clean_text(response.text)
            marker = 'id="{0}"'.format(CONFIG.ADDON_ID)
            pos = link.find(marker)
            if pos != -1:
                attrs = _parse_attrs(link[pos:pos + 500])
                if 'version' in attrs:
                    _WIZARDS[CONFIG.ADDON_ID] = (attrs['version'], attrs.get('zip', ''))

    match = _WIZARDS.get(CONFIG.ADDON_ID)
    if not match:
        return False

    version, zipfile = match
    if ret == 'version':
        return version
    elif ret == 'zip':
        return zipfile
    elif ret == 'all':
        return CONFIG.ADDON_ID, version, zipfile


def check_build_update():
    from resources.libs.common import logging
    from resources.libs.common import tools
    from resources.libs.gui import window

    data = _build_list().get(CONFIG.BUILDNAME)

    if data:
        version = data.get('version', '')
        icon = data.get('icon', CONFIG.ADDON_ICON)
        fanart = data.get('fanart', CONFIG.ADDON_FANART)
        CONFIG.set_setting('latestversion', version)
        if tools.is_newer(version, CONFIG.BUILDVERSION):
            if CONFIG.DISABLEUPDATE == 'false':
                logging.log("[Check Updates] [Installed Version: {0}] [Current Version: {1}] Opening Update Window".format(CONFIG.BUILDVERSION, version))
                window.show_update_window(CONFIG.BUILDNAME, CONFIG.BUILDVERSION, version, icon, fanart)
            else:
                logging.log("[Check Updates] [Installed Version: {0}] [Current Version: {1}] Update Window Disabled".format(CONFIG.BUILDVERSION, version))
        else:
            logging.log("[Check Updates] [Installed Version: {0}] [Current Version: {1}]".format(CONFIG.BUILDVERSION, version))
    else:
        logging.log("[Check Updates] ERROR: Unable to find build version in build text file", level=xbmc.LOGERROR)


def check_skin():
    from resources.libs.common import logging
    from resources.libs.common import tools

    dialog = xbmcgui.Dialog()
    
    logging.log("[Build Check] Invalid Skin Check Start")
    
    gotoskin = False
    if not CONFIG.DEFAULTSKIN == '':
        if os.path.exists(os.path.join(CONFIG.ADDONS, CONFIG.DEFAULTSKIN)):
            if dialog.yesno(CONFIG.ADDONTITLE,
                                "[COLOR {0}]It seems that the skin has been set back to [COLOR {1}]{2}[/COLOR]".format(CONFIG.COLOR2, CONFIG.COLOR1, CONFIG.SKIN[5:].title()) + '\n' + "Would you like to set the skin back to:[/COLOR]" + '\n' + '[COLOR {0}]{1}[/COLOR]'.format(CONFIG.COLOR1, CONFIG.DEFAULTNAME)):
                gotoskin = CONFIG.DEFAULTSKIN
                gotoname = CONFIG.DEFAULTNAME
            else:
                logging.log("Skin was not reset")
                CONFIG.set_setting('defaultskinignore', 'true')
                gotoskin = False
        else:
            CONFIG.set_setting('defaultskin', '')
            CONFIG.set_setting('defaultskinname', '')
            CONFIG.DEFAULTSKIN = ''
            CONFIG.DEFAULTNAME = ''
    if CONFIG.DEFAULTSKIN == '':
        skinname = []
        skinlist = []
        for folder in glob.glob(os.path.join(CONFIG.ADDONS, 'skin.*/')):
            xml = "{0}/addon.xml".format(folder)
            if os.path.exists(xml):
                g = tools.read_from_file(xml).replace('\n', '').replace('\r', '').replace('\t', '')
                match = tools.parse_dom(g, 'addon', ret='id')
                match2 = tools.parse_dom(g, 'addon', ret='name')
                logging.log("{0}: {1}".format(folder, str(match[0])))
                if len(match) > 0:
                    skinlist.append(str(match[0]))
                    skinname.append(str(match2[0]))
                else:
                    logging.log("ID not found for {0}".format(folder))
            else:
                logging.log("ID not found for {0}".format(folder))
        if len(skinlist) > 0:
            if len(skinlist) > 1:
                if dialog.yesno(CONFIG.ADDONTITLE,
                                    "[COLOR {0}]It seems that the skin has been set back to [COLOR {1}]{2}[/COLOR]".format(CONFIG.COLOR2, CONFIG.COLOR1, CONFIG.SKIN[5:].title()) + '\n' + "Would you like to view a list of avaliable skins?[/COLOR]"):
                    choice = dialog.select("Select skin to switch to!", skinname)
                    if choice == -1:
                        logging.log("Skin was not reset")
                        CONFIG.set_setting('defaultskinignore', 'true')
                    else:
                        gotoskin = skinlist[choice]
                        gotoname = skinname[choice]
                else:
                    logging.log("Skin was not reset")
                    CONFIG.set_setting('defaultskinignore', 'true')
            else:
                if dialog.yesno(CONFIG.ADDONTITLE,
                                    "[COLOR {0}]It seems that the skin has been set back to [COLOR {1}]{2}[/COLOR]".format(CONFIG.COLOR2, CONFIG.COLOR1, CONFIG.SKIN[5:].title()) + '\n' + "Would you like to set the skin back to:[/COLOR]" + '\n' + '[COLOR {0}]{1}[/COLOR]'.format(CONFIG.COLOR1, skinname[0])):
                    gotoskin = skinlist[0]
                    gotoname = skinname[0]
                else:
                    logging.log("Skin was not reset")
                    CONFIG.set_setting('defaultskinignore', 'true')
        else:
            logging.log("No skins found in addons folder.")
            CONFIG.set_setting('defaultskinignore', 'true')
            gotoskin = False
    if gotoskin:
        from resources.libs import skin

        if skin.switch_to_skin(gotoskin):
            skin.look_and_feel_data('restore')
    logging.log("[Build Check] Invalid Skin Check End")


def check_sources():
    from resources.libs.common import logging
    from resources.libs.common import tools

    dialog = xbmcgui.Dialog()
    progress_dialog = xbmcgui.DialogProgress()
    
    if not os.path.exists(CONFIG.SOURCES):
        logging.log_notify(CONFIG.ADDONTITLE,
                           "[COLOR {0}]No sources.xml File Found![/COLOR]".format(CONFIG.COLOR2))
        return False
    x = 0
    bad = []
    remove = []
    a = tools.read_from_file(CONFIG.SOURCES)
    temp = a.replace('\r', '').replace('\n', '').replace('\t', '')
    match = re.compile('<files>.+?</files>').findall(temp)

    if len(match) > 0:
        match2 = re.compile('<source>.+?<name>(.+?)</name>.+?<path pathversion="1">(.+?)</path>.+?<allowsharing>(.+?)</allowsharing>.+?</source>').findall(match[0])
        progress_dialog.create(CONFIG.ADDONTITLE, "[COLOR {0}]Scanning Sources for Broken links[/COLOR]".format(CONFIG.COLOR2))
        for name, path, sharing in match2:
            x += 1
            perc = int(tools.percentage(x, len(match2)))
            progress_dialog.update(perc,
                          '' + '\n' + "[COLOR {0}]Checking [COLOR {1}]{2}[/COLOR]:[/COLOR]".format(CONFIG.COLOR2, CONFIG.COLOR1, name) + '\n' + "[COLOR {0}]{1}[/COLOR]".format(CONFIG.COLOR1, path))
                          
            # Only http(s) sources can be probed.  Local paths and smb/nfs
            # shares used to be reported as "broken" (and offered for deletion)
            # just because requests cannot open them.
            if not path.lower().startswith(('http://', 'https://')):
                logging.log("Source not checkable, kept as-is: {0}".format(path))
                continue

            working = tools.open_url(path, check=True)
            if not working:
                bad.append([name, path, sharing, working])

        logging.log("Bad Sources: {0}".format(len(bad)))
        if len(bad) > 0:
            choice = dialog.yesno(CONFIG.ADDONTITLE, "[COLOR {0}]{1}[/COLOR][COLOR {2}] Source(s) have been found Broken".format(CONFIG.COLOR1, len(bad), CONFIG.COLOR2) + '\n' + "Would you like to Remove all or choose one by one?[/COLOR]",
                                      yeslabel="[B][COLOR springgreen]Remove All[/COLOR][/B]",
                                      nolabel="[B][COLOR red]Choose to Delete[/COLOR][/B]")
            if choice == 1:
                remove = bad
            else:
                for name, path, sharing, working in bad:
                    logging.log("{0} sources: {1}, {2}".format(name, path, working))
                    if dialog.yesno(CONFIG.ADDONTITLE,
                                        "[COLOR {0}]{1}[/COLOR][COLOR {2}] was reported as non working".format(CONFIG.COLOR1, name, CONFIG.COLOR2) + '\n' + "[COLOR {0}]{1}[/COLOR]".format(CONFIG.COLOR1, path) + '\n' + "[COLOR {0}]{1}[/COLOR]".format(CONFIG.COLOR1, working),
                                        yeslabel="[B][COLOR springgreen]Remove Source[/COLOR][/B]",
                                        nolabel="[B][COLOR red]Keep Source[/COLOR][/B]"):
                        remove.append([name, path, sharing, working])
                        logging.log("Removing Source {0}".format(name))
                    else:
                        logging.log("Source {0} was not removed".format(name))
            if len(remove) > 0:
                for name, path, sharing, working in remove:
                    a = a.replace('\n<source>\n<name>{0}</name>\n<path pathversion="1">{1}</path>\n<allowsharing>{2}</allowsharing>\n</source>'.format(name, path, sharing), '')
                    logging.log("Removing Source {0}".format(name))

                tools.write_to_file(CONFIG.SOURCES, str(a))
                alive = len(match2) - len(bad)
                kept = len(bad) - len(remove)
                removed = len(remove)
                dialog.ok(CONFIG.ADDONTITLE,
                              "[COLOR {0}]Checking sources for broken paths has been completed[/COLOR]".format(CONFIG.COLOR2) + '\n' +
                              "Working: [COLOR {0}]{1}[/COLOR] | Kept: [COLOR {2}]{3}[/COLOR] | Removed: [COLOR {4}]{5}[/COLOR]".format(CONFIG.COLOR1, alive, CONFIG.COLOR1, kept, CONFIG.COLOR1, removed))
            else:
                logging.log("No Bad Sources to be removed.")
        else:
            logging.log_notify(CONFIG.ADDONTITLE,
                               "[COLOR {0}]All Sources Are Working[/COLOR]".format(CONFIG.COLOR2))
    else:
        logging.log("No Sources Found")


def check_repos():
    from resources.libs.common import logging
    from resources.libs.common import tools
    from resources.libs.gui import window

    progress_dialog = xbmcgui.DialogProgress()
    
    progress_dialog.create(CONFIG.ADDONTITLE, '[COLOR {0}]Checking Repositories...[/COLOR]'.format(CONFIG.COLOR2))
    badrepos = []
    xbmc.executebuiltin('UpdateAddonRepos')
    repolist = glob.glob(os.path.join(CONFIG.ADDONS, 'repo*'))
    if len(repolist) == 0:
        progress_dialog.close()
        logging.log_notify(CONFIG.ADDONTITLE,
                           "[COLOR {0}]No Repositories Found![/COLOR]".format(CONFIG.COLOR2))
        return
    sleeptime = len(repolist)
    start = 0
    while start < sleeptime:
        start += 1
        if progress_dialog.iscanceled():
            break
        perc = int(tools.percentage(start, sleeptime))
        progress_dialog.update(perc,
                      '\n' + '[COLOR {0}]Checking: [/COLOR][COLOR {1}]{2}[/COLOR]'.format(CONFIG.COLOR2, CONFIG.COLOR1, repolist[start-1].replace(CONFIG.ADDONS, '')[1:]))
        xbmc.sleep(1000)
    if progress_dialog.iscanceled():
        progress_dialog.close()
        logging.log_notify(CONFIG.ADDONTITLE,
                           "[COLOR {0}]Enabling Addons Cancelled[/COLOR]".format(CONFIG.COLOR2))
        sys.exit()
    progress_dialog.close()
    logfile = logging.grab_log()
    fails = re.compile('CRepositoryUpdateJob(.+?)failed').findall(logfile)
    for item in fails:
        logging.log("Bad Repository: {0} ".format(item))
        brokenrepo = item.replace('[', '').replace(']', '').replace(' ', '').replace('/', '').replace('\\', '')
        if brokenrepo not in badrepos:
            badrepos.append(brokenrepo)
    if len(badrepos) > 0:
        msg = "[COLOR {0}]Below is a list of Repositories that did not resolve.  This does not mean that they are Depreciated, sometimes hosts go down for a short period of time.  Please do serveral scans of your repository list before removing a repository just to make sure it is broken.[/COLOR][CR][CR][COLOR {1}]".format(CONFIG.COLOR2, CONFIG.COLOR1)
        msg += '[CR]'.join(badrepos)
        msg += '[/COLOR]'
        window.show_text_box("Viewing Broken Repositories", msg)
    else:
        logging.log_notify(CONFIG.ADDONTITLE,
                           "[COLOR {0}]All Repositories Working![/COLOR]".format(CONFIG.COLOR2))


def build_count():
    """Returns (total, {kodi_major: count}, adultcount, hidden)."""
    from resources.libs import test

    total = 0
    counts = {}
    hidden = 0
    adultcount = 0

    for name, data in _build_list().items():
        kodi = data.get('kodi', '0')
        adult = data.get('adult', 'no')
        if not CONFIG.SHOWADULT == 'true' and adult.lower() == 'yes':
            hidden += 1
            adultcount += 1
            continue
        if not CONFIG.DEVELOPER == 'true' and test.str_test(name):
            hidden += 1
            continue
        try:
            kodi = int(float(kodi))
        except (TypeError, ValueError):
            continue
        total += 1
        counts[kodi] = counts.get(kodi, 0) + 1
    return total, counts, adultcount, hidden


