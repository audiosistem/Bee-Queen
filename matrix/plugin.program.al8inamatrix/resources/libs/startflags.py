"""One-shot flag files in the wizard's own addon_data (a Fresh Start never wipes it)."""
import os

from resources.libs.common.config import CONFIG


def _path(name):
    return os.path.join(CONFIG.PLUGIN_DATA, name + '.flag')


def set(name):
    try:
        if not os.path.isdir(CONFIG.PLUGIN_DATA):
            os.makedirs(CONFIG.PLUGIN_DATA)
        with open(_path(name), 'w') as f:
            f.write('1')
    except Exception:
        pass


def pop(name):
    """True if the flag was set; it is cleared by this call."""
    p = _path(name)
    if os.path.exists(p):
        try:
            os.remove(p)
        except OSError:
            pass
        return True
    return False
