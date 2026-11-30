"""First-run prompts (what to keep + 'no build installed') for a clean Kodi.
Used by the start-up service AND when the add-on is opened by hand, so the options window and the build choice
appear on a first install even if the service ran before the interface was usable."""
import xbmc
import xbmcgui

from resources.libs.common import logging
from resources.libs.common.config import CONFIG

PROP = 'al8inamatrix.prompting'


def _home():
    return xbmcgui.Window(10000)


def busy():
    return _home().getProperty(PROP) == '1'


def set_busy(value):
    _home().setProperty(PROP, '1' if value else '')


def needs_build_prompt():
    return not CONFIG.get_setting('buildname') and CONFIG.get_setting('installed') not in ('true', 'ignored')


def run(from_menu=False):
    """Show the first-run windows. Returns True when the user chose 'Build Menu'."""
    from resources.libs.gui import window

    if busy():
        return False
    set_busy(True)
    try:
        if CONFIG.get_setting('first_install') == 'true':
            window.show_save_data_settings()
        if needs_build_prompt():
            # shown even when the server cannot be reached right now: the Builds list then explains what is wrong
            return bool(window.show_build_prompt())
    except Exception as e:
        logging.log("[First Run] failed: {0}".format(e), level=xbmc.LOGERROR)
    finally:
        set_busy(False)
    return False
