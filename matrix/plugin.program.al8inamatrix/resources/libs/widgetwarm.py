################################################################################
#  Al8inA Matrix Wizard - widget pre-warm                                      #
#                                                                              #
#  At Kodi start the Home widgets (TMDb Helper: trending, discover, upcoming,  #
#  ...) all ask the TMDb API at once, one after another inside Kodi's GUI      #
#  loading, and after a Fresh the TMDb Helper cache is empty. Here the same    #
#  widget paths are requested in the background, a few in parallel, starting   #
#  with the first service tick - so the answers are already in TMDb Helper's   #
#  cache when Home asks for them.                                              #
################################################################################

import html
import json
import os
import re
import threading
import time

import xbmc
import xbmcvfs

from resources.libs.common import logging
from resources.libs.common.config import CONFIG

TMDB_HELPER = 'plugin.video.themoviedb.helper'
WORKERS = 3             # parallel requests: faster than one by one, gentle on the CPU and the API
MAX_PATHS = 40
MAX_SECONDS = 150       # give up after this long


def _widget_paths():
    """Widget plugin paths of the current skin (skin shortcuts file), without the 'reload' cache-busting parameter."""
    paths, seen = [], set()
    try:
        skin_dir = xbmcvfs.translatePath('special://skin/')
        files = [os.path.join(skin_dir, d, 'script-skinshortcuts-includes.xml')
                 for d in sorted(os.listdir(skin_dir))]
    except Exception:
        return paths

    pattern = re.compile(r'<content[^>]*>\s*(plugin://' + re.escape(TMDB_HELPER) + r'[^<]*?)\s*</content>', re.S)
    for f in files:
        if not os.path.isfile(f):
            continue
        try:
            with open(f, 'r', encoding='utf-8', errors='ignore') as fh:
                text = fh.read()
        except Exception:
            continue
        for m in pattern.finditer(text):
            url = html.unescape(m.group(1))
            base, _, query = url.partition('?')
            query = '&'.join(p for p in query.split('&') if p and not p.startswith('reload='))
            url = base + ('?' + query if query else '')
            if url not in seen:
                seen.add(url)
                paths.append(url)
    return paths[:MAX_PATHS]


def _fetch(url):
    xbmc.executeJSONRPC(json.dumps({
        'jsonrpc': '2.0', 'id': 1, 'method': 'Files.GetDirectory',
        'params': {'directory': url, 'media': 'files', 'properties': ['title']}}))


def _run():
    monitor = xbmc.Monitor()
    started = time.time()
    try:
        if not xbmc.getCondVisibility('System.HasAddon({0})'.format(TMDB_HELPER)):
            return
        paths = _widget_paths()
        if not paths:
            return
        logging.log("[Widget Warm] {0} TMDb Helper widget(s) to pre-load".format(len(paths)), level=xbmc.LOGINFO)

        lock = threading.Lock()
        queue = list(paths)
        done = [0]

        def worker():
            while not monitor.abortRequested() and time.time() - started < MAX_SECONDS:
                with lock:
                    if not queue:
                        return
                    url = queue.pop(0)
                try:
                    _fetch(url)
                except Exception as e:
                    logging.log("[Widget Warm] failed: {0}".format(e), level=xbmc.LOGDEBUG)
                with lock:
                    done[0] += 1

        threads = [threading.Thread(target=worker) for _ in range(WORKERS)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        logging.log("[Widget Warm] {0}/{1} widget(s) pre-loaded in {2:.1f}s".format(done[0], len(paths), time.time() - started),
                    level=xbmc.LOGINFO)
    except Exception as e:
        logging.log("[Widget Warm] error: {0}".format(e), level=xbmc.LOGERROR)


def start():
    """Start the pre-warm in the background (setting 'widgetwarm', on by default)."""
    if CONFIG.get_setting('widgetwarm') == 'false':
        return None
    t = threading.Thread(target=_run)
    t.start()
    return t
