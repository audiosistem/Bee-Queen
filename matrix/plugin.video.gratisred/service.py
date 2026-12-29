# -*- coding: utf-8 -*-

from resources.lib.modules.ipv6_fallback import install as ipv6_fallback
ipv6_fallback()

import threading

from resources.lib.modules import control
from resources.lib.modules import log_utils


def syncTraktLibrary():
    try:
        control.execute('RunPlugin(plugin://%s)' % 'plugin.video.gratisred/?action=movies_to_library_silent&url=trakt_collection')
        control.execute('RunPlugin(plugin://%s)' % 'plugin.video.gratisred/?action=tvshows_to_library_silent&url=trakt_collection')
        log_utils.log('Trakt Library Sync Successful.')
    except Exception:
        log_utils.log('syncTraktLibrary', 1)
        pass


def syncWeTrakrWatched():
    try:
        from resources.lib.modules import wetrakr
        if wetrakr.syncWeTrakrWatched(silent=True, force_update=False):
            log_utils.log('WeTrakr Watched Sync Successful.')
        else:
            log_utils.log('WeTrakr Watched Sync Skipped.')
    except Exception:
        log_utils.log('WeTrakr Watched Sync Failed.', 1)
        pass


def syncMdblistWatched():
    try:
        from resources.lib.modules import mdblist
        if mdblist.syncMdblistWatched(silent=True, force_update=False):
            log_utils.log('MDBList Watched Sync Successful.')
        else:
            log_utils.log('MDBList Watched Sync Skipped.')
    except Exception:
        log_utils.log('MDBList Watched Sync Failed.', 1)
        pass


def syncSimklWatched():
    try:
        from resources.lib.modules import simkl
        if simkl.syncSimklWatched(silent=True):
            log_utils.log('Simkl Watched Sync Successful.')
        else:
            log_utils.log('Simkl Watched Sync Skipped.')
    except Exception:
        log_utils.log('Simkl Watched Sync Failed.', 1)
        pass


try:
    from resources.lib.modules import simkl
    simkl.ensure_indicators_valid()
    if simkl.getSimklCredentialsInfo():
        threading.Thread(target=simkl.refresh_simkl_account_plan, daemon=True).start()
except Exception:
    pass


# New providers in 1.3.9. Set once so an update turns them on. A later
# untick is left alone. VidLove stays at its default, off.
_NEW_PROVIDERS = (
    'cinetaro', 'vidnest', 'vidrock', 'vidsrc',
)
# Set once so an update turns them off. A later tick is left alone.
_OFF_PROVIDERS = (
    'fzmovies_live', 'tvseries_video', 'tvmovieflix_com',
)
try:
    if control.setting('providers.forced.139') != 'true':
        for _name in _NEW_PROVIDERS:
            control.setSetting('provider.' + _name, 'true')
        control.setSetting('providers.forced.139', 'true')
except Exception:
    log_utils.log('Force new providers failed.', 1)

try:
    if control.setting('providers.forced.off.139') != 'true':
        for _name in _OFF_PROVIDERS:
            control.setSetting('provider.' + _name, 'false')
        control.setSetting('providers.forced.off.139', 'true')
except Exception:
    log_utils.log('Force providers off failed.', 1)

# New providers in 2.0.5. Set once so an update turns them on. A later
# untick is left alone.
_NEW_PROVIDERS_205 = (
    'cinejoy', 'dulo', 'hydrahd', 'twoembed', 'vidbolt', 'vixsrc',
)
try:
    if control.setting('providers.forced.205') != 'true':
        for _name in _NEW_PROVIDERS_205:
            control.setSetting('provider.' + _name, 'true')
        control.setSetting('providers.forced.205', 'true')
except Exception:
    log_utils.log('Force 2.0.5 providers failed.', 1)

# New providers in 2.1.7. Set once so an update turns them on. A later
# untick is left alone.
_NEW_PROVIDERS_217 = (
    'plaviohd', 'rivestream',
)
try:
    if control.setting('providers.forced.217') != 'true':
        for _name in _NEW_PROVIDERS_217:
            control.setSetting('provider.' + _name, 'true')
        control.setSetting('providers.forced.217', 'true')
except Exception:
    log_utils.log('Force 2.1.7 providers failed.', 1)

# VidRift. Set once so an update turns it on. A later untick is left alone.
_NEW_PROVIDERS_VIDRIFT = (
    'vidrift',
)
try:
    if control.setting('providers.forced.vidrift') != 'true':
        for _name in _NEW_PROVIDERS_VIDRIFT:
            control.setSetting('provider.' + _name, 'true')
        control.setSetting('providers.forced.vidrift', 'true')
except Exception:
    log_utils.log('Force VidRift failed.', 1)

# New providers in 2.1.10. Set once so an update turns them on. A later
# untick is left alone.
_NEW_PROVIDERS_2110 = (
    'cineruv',
)
try:
    if control.setting('providers.forced.2110') != 'true':
        for _name in _NEW_PROVIDERS_2110:
            control.setSetting('provider.' + _name, 'true')
        control.setSetting('providers.forced.2110', 'true')
except Exception:
    log_utils.log('Force 2.1.10 providers failed.', 1)

# New providers in 2.1.2. Set once so an update turns them on. A later
# untick is left alone.
_NEW_PROVIDERS_213 = (
    'jupiter', 'movieuniverse',
)
try:
    if control.setting('providers.forced.213') != 'true':
        for _name in _NEW_PROVIDERS_213:
            control.setSetting('provider.' + _name, 'true')
        control.setSetting('providers.forced.213', 'true')
except Exception:
    log_utils.log('Force 2.1.2 providers failed.', 1)


# New providers in 2.2.4. Set once so an update turns them on. A later
# untick is left alone.
_NEW_PROVIDERS_224 = (
    'anihq', 'internet_archive',
)
try:
    if control.setting('providers.forced.224') != 'true':
        for _name in _NEW_PROVIDERS_224:
            control.setSetting('provider.' + _name, 'true')
        control.setSetting('providers.forced.224', 'true')
except Exception:
    log_utils.log('Force 2.2.4 providers failed.', 1)

# New provider in 2.2.6. Set once so an update turns it on. A later
# untick is left alone.
_NEW_PROVIDERS_226 = (
    'acuanime',
)
try:
    if control.setting('providers.forced.226') != 'true':
        for _name in _NEW_PROVIDERS_226:
            control.setSetting('provider.' + _name, 'true')
        control.setSetting('providers.forced.226', 'true')
except Exception:
    log_utils.log('Force 2.2.6 providers failed.', 1)

# Dead providers in 2.2.4. Set once so an update turns them off, including a
# source list saved earlier. A later tick is left alone.
_OFF_PROVIDERS_224 = (
    'cinetaro', 'dulo', 'movieuniverse', 'myvideolinks_net', 'vidlove',
)
try:
    if control.setting('providers.forced.off.224') != 'true':
        for _name in _OFF_PROVIDERS_224:
            control.setSetting('provider.' + _name, 'false')
        control.setSetting('providers.forced.off.224', 'true')
except Exception:
    log_utils.log('Force 2.2.4 providers off failed.', 1)


# Enable Fanart.tv Artwork. Set once so an update turns it on. A later untick is left alone.
try:
    if control.setting('fanart.artwork.forced.200') != 'true':
        control.setSetting('fanart.artwork', 'true')
        control.setSetting('fanart.artwork.forced.200', 'true')
except Exception:
    log_utils.log('Force Fanart.tv artwork failed.', 1)


try:
    from resources.lib.apis import opensubs_api
    opensubs_api.ensure_api_key_migrated()
except Exception:
    pass


try:
    from resources.lib.modules.source_results import remove_playback_keymap
    remove_playback_keymap()
except Exception:
    pass


try:
    control.execute('RunPlugin(plugin://%s)' % 'plugin.video.gratisred/?action=service')
    log_utils.log('Service Process Successful.')
except Exception:
    log_utils.log('Service Process Failed.', 1)
    pass


try:
    from resources.lib.modules import changelog_notice
    changelog_notice.service_check()
except Exception:
    log_utils.log('Changelog Notice Check Failed.', 1)
    pass


try:
    if control.setting('trakt.sync') == 'true':
        synctime = control.setting('trakt.synctime') or '0'
        if int(synctime) > 0:
            timeout = 3600 * int(synctime)
            log_utils.log('Trakt Library Sync Delayed: ' + str(synctime) + ' Hours.')
            schedTrakt = threading.Timer(timeout, syncTraktLibrary)
            schedTrakt.start()
        else:
            syncTraktLibrary()
except Exception:
    log_utils.log('Trakt Library Sync Failed.', 1)
    pass


try:
    if control.setting('simkl.sync') == 'true':
        synctime = control.setting('simkl.synctime') or '0'
        if int(synctime) > 0:
            timeout = 3600 * int(synctime)
            log_utils.log('Simkl Watched Sync Delayed: ' + str(synctime) + ' Hours.')
            schedSimkl = threading.Timer(timeout, syncSimklWatched)
            schedSimkl.start()
        else:
            syncSimklWatched()
except Exception:
    log_utils.log('Simkl Watched Sync Failed.', 1)
    pass


try:
    if control.setting('wetrakr.sync') == 'true':
        synctime = control.setting('wetrakr.synctime') or '0'
        if int(synctime) > 0:
            timeout = 3600 * int(synctime)
            log_utils.log('WeTrakr Watched Sync Delayed: ' + str(synctime) + ' Hours.')
            schedWeTrakr = threading.Timer(timeout, syncWeTrakrWatched)
            schedWeTrakr.start()
        else:
            syncWeTrakrWatched()
except Exception:
    log_utils.log('WeTrakr Watched Sync Failed.', 1)
    pass


try:
    if control.setting('mdblist.sync') == 'true':
        synctime = control.setting('mdblist.synctime') or '0'
        if int(synctime) > 0:
            timeout = 3600 * int(synctime)
            log_utils.log('MDBList Watched Sync Delayed: ' + str(synctime) + ' Hours.')
            schedMdblist = threading.Timer(timeout, syncMdblistWatched)
            schedMdblist.start()
        else:
            syncMdblistWatched()
except Exception:
    log_utils.log('MDBList Watched Sync Failed.', 1)
    pass


