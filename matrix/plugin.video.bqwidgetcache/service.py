# -*- coding: utf-8 -*-
"""BQ Widget Cache Provider - startup self-heal service.

If script.skinshortcuts regenerated the active skin's includes file (menu edit,
skin/profile change) the widget refs become dynamic again. A few seconds after
Home is visible this service re-applies the existing local cache (no network)
and reloads the skin once. Does nothing when refs are already cached or when
the skin has no widgets_cache.json.
"""
import os

import xbmc


def _log(msg):
    xbmc.log('[BQ Widget Cache] {0}'.format(msg), level=xbmc.LOGINFO)


def run():
    monitor = xbmc.Monitor()
    for _ in range(60):
        if xbmc.getCondVisibility('Window.IsVisible(home) | Window.IsActive(home)'):
            break
        if monitor.waitForAbort(1):
            return
    else:
        _log('Self-heal skipped: Home window not reached within 60s')
        return
    # Let skin-specific Home onload hooks (Reloaded) run first.
    if monitor.waitForAbort(8):
        return
    try:
        import importlib.util
        here = os.path.dirname(os.path.abspath(__file__))
        spec = importlib.util.spec_from_file_location(
            'bqwidgetcache_default', os.path.join(here, 'default.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        healed = mod.selfheal()
        _log('Self-heal check done: {0}'.format('applied' if healed else 'nothing to do'))
    except Exception as exc:
        _log('Self-heal error: {0}'.format(exc))

    # Recapturare periodica in fundal (actualizare automata, doar idle pe Home):
    # cache-ul local se reimprospateaza din sursele dinamice salvate ca backup,
    # widgeturile servite raman instant din cache.
    _log('Periodic widget recapture armed (15 min, idle/Home only)')
    while not monitor.waitForAbort(900):
        try:
            if xbmc.getCondVisibility('Player.HasMedia'):
                continue
            if not xbmc.getCondVisibility('Window.IsVisible(home) | Window.IsActive(home)'):
                continue
            if xbmc.getCondVisibility('System.HasActiveModalDialog'):
                continue
            if xbmc.getGlobalIdleTime() < 5:
                continue
            import importlib.util
            here = os.path.dirname(os.path.abspath(__file__))
            spec = importlib.util.spec_from_file_location(
                'bqwidgetcache_default', os.path.join(here, 'default.py'))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if not os.path.isfile(mod._paths()['cache_json']):
                continue
            if mod.refresh(capture_only=True, do_reload=False):
                _log('Periodic recapture done')
        except Exception as exc:
            _log('Periodic recapture error: {0}'.format(exc))
