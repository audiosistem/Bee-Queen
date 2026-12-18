# -*- coding: utf-8 -*-
"""Aplica automat patch-ul de subtitrari pe tmdbm.trailers, din script.beeflix.trailer.

tmdbm.trailers ramane stock pe disc. La pornirea Kodi, serviciul acestui addon
verifica player.py din tmdbm:
- daca e deja varianta noastra (hash cunoscut) -> nu face nimic;
- daca e exact versiunea stock 1.0.48 pe care am construit patch-ul -> salveaza
  un backup in profilul addonului si scrie varianta patch-uita (atomic);
- daca e o alta versiune (tmdbm s-a actualizat) -> nu intervine, doar scrie in
  log; se poate actualiza resursa din proiect si se reaplica la urmatoarea pornire.

Fara nicio modificare in timpul redarii: subtitrarea ramane nativa in Kodi.
"""
import hashlib
import os
import shutil
import threading

import xbmc
import xbmcaddon
import xbmcvfs

LOG_PREFIX = '[beeflix-trailer-patch]'

STOCK_SHA256 = '800974aad6678592b3fe988c3145722d973a1bab93e550d71525209a8308d73b'
PATCHED_SHA256 = '4d147790d16404ccc288d1f07838e0c3113af52894271fbe382c2539e7a8f581'
ASSET_NAME = 'tmdbm_1.0.48_patched.py'
TARGET = 'special://home/addons/tmdbm.trailers/resources/lib/player.py'


def _log(message, level=xbmc.LOGINFO):
    xbmc.log('{} {}'.format(LOG_PREFIX, message), level)


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _read(path):
    with open(path, 'rb') as handle:
        return handle.read()


def _write_atomic(path, payload):
    tmp_path = path + '.beeflix.tmp'
    with open(tmp_path, 'wb') as handle:
        handle.write(payload)
    os.replace(tmp_path, path)


def ensure_patched():
    """Patch tmdbm.trailers once; safe to call on every start."""
    try:
        target = xbmcvfs.translatePath(TARGET)
        if not os.path.isfile(target):
            _log('tmdbm.trailers nu este instalat, nimic de facut')
            return False
        addon_path = xbmcaddon.Addon().getAddonInfo('path')
        asset = os.path.join(addon_path, 'resources', ASSET_NAME)
        if not os.path.isfile(asset):
            _log('resursa {} lipseste'.format(ASSET_NAME), xbmc.LOGWARNING)
            return False
        current = _read(target)
        digest = _sha256(current)
        if digest == PATCHED_SHA256:
            _log('tmdbm.trailers player.py este deja patch-uit')
            return False
        if digest != STOCK_SHA256:
            _log('tmdbm.trailers player.py are alta versiune ({}), nu intervin'
                 .format(digest[:12]), xbmc.LOGWARNING)
            return False
        payload = _read(asset)
        if _sha256(payload) != PATCHED_SHA256:
            _log('resursa patch nu corespunde hash-ului asteptat', xbmc.LOGWARNING)
            return False
        backup_dir = xbmcvfs.translatePath(
            'special://profile/addon_data/script.beeflix.trailer/tmdbm_backup')
        try:
            os.makedirs(backup_dir, exist_ok=True)
        except OSError:
            pass
        backup = os.path.join(backup_dir, 'player.py.1.0.48.{}'.format(digest[:12]))
        if not os.path.exists(backup):
            shutil.copy2(target, backup)
        _write_atomic(target, payload)
        _log('tmdbm.trailers player.py patch-uit; backup: {}'.format(backup))
        _log('reporneste Kodi o data pentru ca tmdbm sa incarce varianta noua',
             xbmc.LOGWARNING)
        return True
    except Exception as exc:
        _log('patch tmdbm esuat: {}'.format(exc), xbmc.LOGWARNING)
        return False


def ensure_patched_async():
    threading.Thread(target=ensure_patched, daemon=True).start()
