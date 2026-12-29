# -*- coding: utf-8 -*-
"""Garda de redare unica la marcare.

Odata ce trailerul/recap-ului unui titlu a rulat automat, navigarea (miscarea
pe poster, intoarcerea la acelasi item, schimbarea folderului sau redarea altui
film) NU il mai reporneste. Garda e legata de identitatea continutului (TMDb ID
+ tip + sezon pentru recap), nu de pozitia din lista si nu de idle-ul Kodi.

Scope configurabil in setari (singlePlayScope):
  0 = doar sesiunea curenta (se reseteaza la repornirea serviciului)
  1 = 24 ore (implicit)
  2 = 7 zile
  3 = permanent (pana la resetare explicita)
"""
import json
import os
import threading
import time

_LOCK = threading.Lock()
_DB = {}
_LOADED = False
_PATH = ''


def _log(msg, level=None):
    try:
        import xbmc
        xbmc.log('[beeflix-trailer-once] {}'.format(msg),
                 level if level is not None else xbmc.LOGINFO)
    except Exception:
        pass


def _path():
    try:
        import xbmcvfs
        return xbmcvfs.translatePath(
            'special://profile/addon_data/script.beeflix.trailer/played_once.json')
    except Exception:
        return ''


_ADDON = None


def _addon():
    global _ADDON
    if _ADDON is None:
        import xbmcaddon
        _ADDON = xbmcaddon.Addon('script.beeflix.trailer')
    return _ADDON


def _scope_hours():
    """(0, 24, 168, -1) pentru sesiune / zi / saptamana / permanent.

    Implicit: doar sesiunea curenta (0). Marcajele vechi de 24h din
    played_once.json nu mai blocheaza trailerele dupa repornire.
    """
    try:
        raw = str(_addon().getSetting('singlePlayScope') or '0').strip()
        idx = int(raw)
    except Exception:
        idx = 0
    return (0, 24, 168, -1)[idx] if 0 <= idx <= 3 else 0


def identity_key(tmdb_id, dbtype, tvshow_id='', season='', episode='', recap=False):
    """Cheie stabila, independenta de lista/addonul in care se afla itemul."""
    tid = str(tvshow_id or tmdb_id or '').strip()
    if recap:
        return 'recap:{}:s{}'.format(tid, str(season or '').strip())
    dbt = str(dbtype or '').strip().lower()
    if dbt in ('tvshow', 'tv', 'season', 'episode'):
        return 'tv:{}'.format(tid)
    return 'movie:{}'.format(str(tmdb_id or '').strip())


def _expired(ts, hours, now=None):
    if hours <= 0:
        return False
    if hours < 0:
        return False
    try:
        return (now or time.time()) - float(ts) > hours * 3600.0
    except Exception:
        return True


def _read(path, hours):
    db = {}
    if not path or not os.path.exists(path):
        return db
    now = time.time()
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            raw = json.load(fh)
        if isinstance(raw, dict):
            for key, ts in raw.items():
                if str(key).strip() and not _expired(ts, hours, now):
                    db[str(key)] = float(ts)
    except Exception as exc:
        _log('citire istoric esuata: {}'.format(exc))
    return db


def _write(path, db):
    if not path:
        return
    try:
        folder = os.path.dirname(path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(db, fh, sort_keys=True)
        os.replace(tmp, path)
    except Exception as exc:
        _log('salvare istoric esuata: {}'.format(exc))


def load():
    """Incarcarea la pornirea serviciului; apelata o singura data."""
    global _LOADED, _DB, _PATH
    with _LOCK:
        _PATH = _path()
        hours = _scope_hours()
        if hours == 0:
            _DB = {}
            _LOADED = True
            _log('garda activa: doar sesiunea curenta')
            return
        _DB = _read(_PATH, hours)
        _LOADED = True
        _write(_PATH, _DB)
        _log('garda activa: {} titluri deja redate (scope={}h)'.format(
            len(_DB), hours))


def already_played(key):
    global _DB
    if not key:
        return False
    with _LOCK:
        if not _LOADED:
            load()
        hours = _scope_hours()
        if hours == 0:
            return str(key) in _DB
        ts = _DB.get(str(key))
        if ts is None:
            return False
        if _expired(ts, hours):
            _DB.pop(str(key), None)
            _write(_PATH, _DB)
            return False
        return True


def mark_played(key):
    global _DB
    if not key:
        return
    with _LOCK:
        if not _LOADED:
            load()
        hours = _scope_hours()
        if hours == 0:
            _DB[str(key)] = time.time()
            return
        now = time.time()
        _DB = {k: v for k, v in _DB.items() if not _expired(v, hours, now)}
        _DB[str(key)] = now
        _write(_PATH, _DB)
        _log('marcat ca redat o singura data: {}'.format(key))


def reset():
    """Sterge istoricul (apel explicit din setari / RunScript(...,resetplayed=1))."""
    global _DB
    with _LOCK:
        _DB = {}
        _PATH = _path()
        _log('istoric redare unica resetat')
        if _scope_hours() != 0 and _PATH:
            _write(_PATH, {})
