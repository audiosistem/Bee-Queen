################################################################################
#   Al8inA Wizard - Universal Credential Manager (v4.5.14, strict opt-in)         #
#                                                                              #
#  Preserves user credentials (Trakt, Real-Debrid / other debrid services,       #
#  TMDb / Fanart.tv / OMDb / YouTube API keys, OAuth tokens, ...) across         #
#  Kodi build installs, wizard updates and fresh installs, even when the new      #
#  build ships with no credentials at all.                                       #
#                                                                              #
#  Primary vault: special://home/al8ina_credentials (outside userdata/addon_data, #
#  so it also survives a wizard uninstall/reinstall or a full userdata wipe).    #
#  Mirror: special://userdata/addon_data/<wizard>/credentials (SaveData.zip).    #
################################################################################

import xbmc
import xbmcaddon
import xbmcvfs

import hashlib
import json
import os
import re
import shutil
import time
import zipfile
from xml.etree import ElementTree

from resources.libs.common.config import CONFIG
from resources.libs.common import logging
from resources.libs.common import tools


def _vault_path():
    """Resolve the vault path through Kodi's special:// paths so the same code
    works on Windows, Android, Linux, macOS, LibreELEC and any other Kodi OS."""
    raw = CONFIG.get_setting('credential_vault_path') or ''
    if raw:
        try:
            resolved = os.path.normpath(xbmcvfs.translatePath(raw))
            if resolved and os.path.isabs(resolved):
                return resolved
        except Exception:
            pass
    return os.path.normpath(os.path.join(CONFIG.HOME, 'al8ina_credentials'))


# Primary vault survives wizard reinstall; mirror keeps SaveData.zip compatibility.
VAULT_FOLD = _vault_path()
VAULT_MANIFEST = os.path.join(VAULT_FOLD, 'manifest.txt')
VAULT_FINGERPRINT = os.path.join(VAULT_FOLD, '.fingerprint')
SNAP_FOLD = os.path.join(CONFIG.PLUGIN_DATA, 'credentials')
MANIFEST = os.path.join(SNAP_FOLD, 'manifest.txt')
SNAP_FINGERPRINT = os.path.join(SNAP_FOLD, '.fingerprint')
VAULT_FORMAT = 2
MAX_AUTH_FILE = 1024 * 1024  # 1 MB cap for auxiliary auth/token files
MAX_AUTH_FILES_PER_ADDON = 80
MAX_SCAN_DEPTH = 1  # scan addon_data/<addon> and one sublevel

# Keys that actually carry credentials / personal API keys / tokens.
CRED_SUB = re.compile(
    r'(token|secret|apikey|api_key|api\.key|api\.id|api_id|client_?id|client_?secret|'
    r'client|access|refresh|password|passkey|passwd|pass$|pwd|oauth|auth|credential|'
    r'session|email|account|cookie|bearer|jwt|device_?code|\bsid$|\bpin$|hash|'
    r'signature|username|_user$|\.user$|user\.|^user$|login|debrid|mdblist|simkl|'
    r'punchplay|wetrakr|rd_|ad_|pm_|oc_|tb\.|rd\.|ad\.|pm\.|tb_|'
    r'pass$|_key$|\.key$|key$|expires|expiry|created_at|api$)', re.I)

# Keys that merely mention "user"/"auth"/"key" in a UI/preference name.
NOT_CRED = re.compile(
    r'(^show_|^navi\.|^cache\.|^context\.|^sources\.|^trakt\.progress|'
    r'^trakt\.calendar|^trakt\.paginate|^trakt\.general|^trakt\.server|'
    r'^trakt\.direct|^trakt\.rating|^trakt\.sync|^trakt\.scrobble|'
    r'^trakt\.watched|^trakt\.sort|autotrakt|^schedtrakt|'
    r'notification|notify|priority|color|sort|language|filter|timeout|'
    r'interval|delay|path|folder|directory|menu|widget|progress|rating|'
    r'enabled$|\.enable$|^enable|savetocloud|expirynotice|autopick|'
    r'cached_only|torrents|hoster|cloud|display|isauthed$|status$|'
    r'check\.|provider\.|use_|^use|selection|duration|limit|quality|'
    r'^tmdb_user_rate_after_watching|detected$|_cache_bust|stall_secs|'
    r'mode$|threshold$|\.url$|_cal_|forced_runs|migrated$|rate_token|'
    r'capacity_token|_access$|\.expires$|_expires$|'
    r'^skin|^theme|^default|^icon|^font|^thumb|^fanart|^poster|^view|^layout)',
    re.I)

AUTH_FILE = re.compile(
    r'(^token|.*token.*\.json$|.*oauth.*|\.key$|^garda\.key$|'
    r'.*credential.*|.*auth.*\.json$|.*login.*\.json$|'
    r'.*api[_-]?keys?\.json$|.*session.*\.json$|.*account.*\.json$|'
    r'.*cookie.*|^passwords?\.txt$)', re.I)
PASSWORD_TXT = re.compile(r'^passwords?\.txt$', re.I)
SKIP_FILE = re.compile(r'\.(db|db-shm|db-wal|log|pyc|pyo|png|jpg|jpeg|gif|zip|mp4|mkv|txt|csv)$', re.I)
SKIP_DIRS = frozenset((
    'cache', 'caches', '.cache', 'temp', 'tmp', 'logs', 'log', '__pycache__',
    'thumbnails', 'thumbs', 'packages', 'backups', 'qrcodes', 'speedtest',
    'images', 'art', 'fonts', 'database', 'databases', '.git'))

# Explicit whitelist for legacy/wizard-specific keys that also carry a username
# even though their names look like UI flags.
EXPLICIT_CRED = re.compile(
    r'^(trakt_status|trakt_user|trakt\.user|trakt\.session_id|trakt_token|'
    r'mdblist_api|rd_api_key|pm_api_key|oc_api_key|torbox_api_key)$', re.I)

TRAKT_KEYS = re.compile(r'(trakt|mdblist|simkl|punchplay|wetrakr|scrob)', re.I)
DEBRID_KEYS = re.compile(
    r'(debrid|realdebrid|alldebrid|premiumize|torbox|offcloud|'
    r'(^|[._\-])(rd|ad|pm|tb|oc)([._\-]|$)|torrents|usenet|easynews|'
    r'newznab|filelist|speedapp|seedpool|torrserver|aio\.|resolveurl)', re.I)


def _setting_value(node):
    val = node.get('value')
    if val is not None:
        return str(val).strip()
    return str(node.text or '').strip()


def _set_setting_value(node, value):
    if 'value' in node.attrib or node.text is None:
        node.set('value', value)
        node.text = None
    else:
        node.text = value


def is_credential(node):
    """True for an XML <setting> node that holds a real user credential."""
    sid = node.get('id', '')
    value = _setting_value(node)
    if not sid or not value:
        return False
    # Ignore obvious booleans / pure UI switches.
    if value.lower() in ('true', 'false', '0', '1', 'yes', 'no', 'none', 'null', 'http://'):
        if not re.search(r'(token|secret|apikey|api_key|password|passkey|client_?secret)', sid, re.I):
            return False
    if EXPLICIT_CRED.match(sid):
        return True
    if NOT_CRED.search(sid):
        return False
    if CRED_SUB.search(sid):
        return True
    return False


def category_of(key):
    """Return 'trakt', 'debrid' or 'other' for a credential setting id."""
    if TRAKT_KEYS.search(key):
        return 'trakt'
    if DEBRID_KEYS.search(key):
        return 'debrid'
    return 'other'


def is_auth_file(filename, path):
    try:
        if PASSWORD_TXT.match(filename):
            return 0 < os.path.getsize(path) <= MAX_AUTH_FILE
        if SKIP_FILE.search(filename):
            return False
        if os.path.getsize(path) > MAX_AUTH_FILE:
            return False
        return bool(AUTH_FILE.search(filename))
    except OSError:
        return False


def _structured(module_name, func_name, action):
    """Call one of traktit / debridit / loginit without aborting the whole flow."""
    try:
        mod = __import__('resources.libs.' + module_name, fromlist=[module_name])
        getattr(mod, func_name)(action, 'all')
        return True
    except Exception as e:
        logging.log('[Credentials] {0}.{1}({2}) failed: {3}'.format(
            module_name, func_name, action, e), level=xbmc.LOGERROR)
        return False


def preserve_all():
    """Master opt-in: nothing credential-related happens unless the user has
    explicitly checked 'Save Credentials to Save Data' (default = OFF)."""
    return CONFIG.credentials_enabled()


def enabled():
    """Alias used by the save/restore modules and router."""
    return preserve_all()


def _keep_flags():
    # Live settings read; no credential activity at all while master is OFF.
    return {
        'trakt': CONFIG.keep_credential('trakt'),
        'debrid': CONFIG.keep_credential('debrid'),
        'login': CONFIG.keep_credential('login'),
        'other': CONFIG.keep_credential('other'),
    }


def _copy_tree_merge(src, dst):
    """Copy src into dst without deleting existing files in dst."""
    if not os.path.isdir(src):
        return
    if not os.path.isdir(dst):
        os.makedirs(dst)
    for root, dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        target = dst if rel == '.' else os.path.join(dst, rel)
        if not os.path.isdir(target):
            os.makedirs(target)
        for name in files:
            s = os.path.join(root, name)
            d = os.path.join(target, name)
            try:
                if not os.path.isfile(d) or os.path.getsize(d) == 0 or os.path.getmtime(s) > os.path.getmtime(d):
                    shutil.copy2(s, d)
            except OSError:
                pass


def _sync_vaults():
    """Keep primary vault and SaveData.zip mirror identical in both directions."""
    if os.path.isdir(VAULT_FOLD):
        _copy_tree_merge(VAULT_FOLD, SNAP_FOLD)
    if os.path.isdir(SNAP_FOLD):
        _copy_tree_merge(SNAP_FOLD, VAULT_FOLD)


def _collect():
    """Read credential-bearing settings and auth files from live addon_data.

    Returns (entries, keys, files) where entries maps addon_id ->
    {'settings': [(id, value), ...], 'files': [(relpath, srcpath), ...]}.
    """
    entries = {}
    keys = 0
    files = 0
    if not os.path.isdir(CONFIG.ADDON_DATA):
        return entries, keys, files

    for addon in sorted(os.listdir(CONFIG.ADDON_DATA)):
        if addon.lower() == CONFIG.ADDON_ID.lower():
            continue
        src_dir = os.path.join(CONFIG.ADDON_DATA, addon)
        if not os.path.isdir(src_dir):
            continue
        record = {'settings': [], 'files': []}
        settings = os.path.join(src_dir, 'settings.xml')
        if os.path.isfile(settings):
            try:
                root = ElementTree.parse(settings).getroot()
                for node in root.findall('setting'):
                    if is_credential(node):
                        record['settings'].append((node.get('id', ''), _setting_value(node)))
            except Exception as e:
                logging.log('[Credentials] Cannot read {0}: {1}'.format(settings, e),
                            level=xbmc.LOGERROR)

        found = 0
        for root, dirs, names in os.walk(src_dir):
            rel_root = os.path.relpath(root, src_dir).replace('\\', '/')
            depth = 0 if rel_root == '.' else len(rel_root.split('/'))
            dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS]
            if depth >= MAX_SCAN_DEPTH:
                dirs[:] = []
            for fname in sorted(names):
                if found >= MAX_AUTH_FILES_PER_ADDON:
                    break
                fpath = os.path.join(root, fname)
                if not is_auth_file(fname, fpath):
                    continue
                rel = fname if rel_root == '.' else os.path.join(rel_root, fname)
                record['files'].append((rel, fpath))
                found += 1
            if found >= MAX_AUTH_FILES_PER_ADDON:
                break

        if record['settings'] or record['files']:
            entries[addon] = record
            keys += len(record['settings'])
            files += len(record['files'])
    return entries, keys, files


def _fingerprint(entries):
    h = hashlib.sha256()
    for addon in sorted(entries):
        rec = entries[addon]
        h.update(addon.encode('utf-8'))
        for sid, value in sorted(rec['settings']):
            h.update(('|{0}={1}'.format(sid, value)).encode('utf-8'))
        for rel, fpath in sorted(rec['files']):
            try:
                stat = os.stat(fpath)
                marker = '{0}:{1}:{2}'.format(rel, stat.st_size, int(stat.st_mtime))
            except OSError:
                marker = rel
            h.update(('|{0}'.format(marker)).encode('utf-8'))
    return h.hexdigest()


def _fingerprint_unchanged(digest):
    for fp in (VAULT_FINGERPRINT, SNAP_FINGERPRINT):
        try:
            with open(fp) as f:
                if f.read().strip() == digest:
                    return True
        except OSError:
            pass
    return False


def _safe_rel(rel):
    """Strip characters that are illegal on some OS filesystems so a vault
    captured on Linux/macOS can be restored on Windows/Android and vice versa."""
    parts = []
    for part in str(rel).replace('\\', '/').split('/'):
        clean = re.sub(r'[<>:"|?*]', '_', part).rstrip(' .')
        if clean and clean not in ('.', '..'):
            parts.append(clean)
    return os.path.join(*parts) if parts else ''


def _write_vault(folder, entries, digest):
    if not os.path.isdir(folder):
        os.makedirs(folder)
    manifest = []
    for addon in sorted(entries):
        rec = entries[addon]
        out_dir = os.path.join(folder, addon)
        if not os.path.isdir(out_dir):
            os.makedirs(out_dir)
        if rec['settings']:
            new_root = ElementTree.Element('settings')
            for sid, value in rec['settings']:
                item = ElementTree.SubElement(new_root, 'setting')
                item.set('id', sid)
                item.set('value', value)
            ElementTree.ElementTree(new_root).write(
                os.path.join(out_dir, 'settings.xml'), encoding='utf-8', xml_declaration=True)
        for rel, fpath in rec['files']:
            safe = _safe_rel(rel)
            if not safe:
                continue
            dst = os.path.join(out_dir, safe)
            dst_dir = os.path.dirname(dst)
            if not os.path.isdir(dst_dir):
                os.makedirs(dst_dir)
            try:
                shutil.copy2(fpath, dst)
            except OSError as e:
                logging.log('[Credentials] Cannot copy {0}: {1}'.format(fpath, e),
                            level=xbmc.LOGERROR)
        manifest.append(addon)
    with open(os.path.join(folder, 'manifest.txt'), 'w') as f:
        f.write('\n'.join(manifest) + '\n')
    with open(os.path.join(folder, '.fingerprint'), 'w') as f:
        f.write(digest + '\n')


def capture(force=False):
    """Snapshot every user credential found in Kodi's addon_data.

    Safe to call before any wipe / fresh install / build update / SaveData export,
    and cheap enough to call on every Kodi startup (change-detected).
    """
    result = {'sources': 0, 'keys': 0, 'files': 0, 'structured': [], 'changed': False}
    if not preserve_all():
        logging.log('[Credentials] Opt-in OFF: capture skipped (nothing written to Save Data)',
                    level=xbmc.LOGDEBUG)
        return result
    try:
        if not os.path.isdir(VAULT_FOLD):
            os.makedirs(VAULT_FOLD)
        if not os.path.isdir(SNAP_FOLD):
            os.makedirs(SNAP_FOLD)
    except OSError as e:
        logging.log('[Credentials] Cannot create vault folder: {0}'.format(e), level=xbmc.LOGERROR)
        return result

    entries, keys, files = _collect()
    digest = _fingerprint(entries)
    if not force and _fingerprint_unchanged(digest):
        result.update({'sources': len(entries), 'keys': keys, 'files': files})
        return result

    # 1. Structured XML + wizard "saved user" markers (used by the Save Data menus
    #    and SaveData.zip). Always captured, regardless of keep-* toggles.
    for name, func in (('traktit', 'trakt_it'),
                       ('debridit', 'debrid_it'),
                       ('loginit', 'login_it')):
        if _structured(name, func, 'update'):
            result['structured'].append(name)

    try:
        _write_vault(VAULT_FOLD, entries, digest)
        _write_vault(SNAP_FOLD, entries, digest)
    except OSError as e:
        logging.log('[Credentials] Cannot write vault: {0}'.format(e), level=xbmc.LOGERROR)
        return result

    result.update({'sources': len(entries), 'keys': keys, 'files': files, 'changed': True})
    logging.log('[Credentials] Captured {0} sources / {1} keys / {2} auth files (vault: {3})'.format(
        len(entries), keys, files, VAULT_FOLD), level=xbmc.LOGINFO)
    return result


def capture_if_changed():
    """Startup-friendly wrapper: only writes when credentials actually changed."""
    return capture(force=False)


def merge_settings(src_settings, dst_settings, keep=None, overwrite=False):
    """Merge credential settings from vault into the new build's settings.xml.

    By default only empty/missing destination values are filled, so a freshly
    refreshed token in the current build is never overwritten by an older one.
    """
    if not preserve_all():
        return 0
    keep = keep or _keep_flags()
    if not os.path.isfile(src_settings):
        return 0

    src_root = ElementTree.parse(src_settings).getroot()
    if os.path.isfile(dst_settings):
        try:
            dst_root = ElementTree.parse(dst_settings).getroot()
        except Exception:
            dst_root = ElementTree.Element('settings')
    else:
        dst_root = ElementTree.Element('settings')

    existing = {}
    for node in dst_root.findall('setting'):
        sid = node.get('id')
        if sid:
            existing[sid] = node

    merged = 0
    applied = []
    for node in src_root.findall('setting'):
        sid = node.get('id', '')
        value = _setting_value(node)
        if not sid or not value:
            continue
        cat = category_of(sid)
        if cat == 'trakt' and not keep['trakt']:
            continue
        if cat == 'debrid' and not keep['debrid']:
            continue
        if cat == 'other' and not (keep['login'] or keep['other']):
            continue
        if not is_credential(node):
            continue
        if sid in existing:
            if not overwrite and _setting_value(existing[sid]):
                continue
            _set_setting_value(existing[sid], value)
        else:
            new_node = ElementTree.SubElement(dst_root, 'setting')
            new_node.set('id', sid)
            new_node.set('value', value)
        merged += 1
        applied.append((sid, value))

    if merged:
        dst_dir = os.path.dirname(dst_settings)
        if not os.path.isdir(dst_dir):
            os.makedirs(dst_dir)
        ElementTree.ElementTree(dst_root).write(
            dst_settings, encoding='utf-8', xml_declaration=True)
        _apply_live_settings(os.path.basename(dst_dir), applied)
    return merged


def _apply_live_settings(addon_id, pairs):
    """Push restored values into Kodi's in-memory add-on settings when loaded."""
    try:
        addon = xbmcaddon.Addon(addon_id)
    except Exception:
        return 0
    applied = 0
    for sid, value in pairs:
        try:
            if not addon.getSetting(sid):
                addon.setSetting(sid, value)
                applied += 1
        except Exception:
            pass
    return applied


def _vault_has_entries(folder):
    if not os.path.isdir(folder):
        return False
    try:
        for name in os.listdir(folder):
            if name not in ('manifest.txt', '.fingerprint') and os.path.isdir(os.path.join(folder, name)):
                return True
    except OSError:
        return False
    return False


def _manifest_addons(folder):
    """Union of manifest entries and actual folders (robust to a missing manifest)."""
    addons = []
    try:
        if os.path.isfile(os.path.join(folder, 'manifest.txt')):
            with open(os.path.join(folder, 'manifest.txt')) as f:
                addons = [line.strip() for line in f if line.strip()]
    except OSError:
        pass
    try:
        for name in sorted(os.listdir(folder)):
            if name in ('manifest.txt', '.fingerprint'):
                continue
            if name not in addons and os.path.isdir(os.path.join(folder, name)):
                addons.append(name)
    except OSError:
        pass
    return addons


def _resolve_dir(base, name):
    """Case-insensitive folder lookup (Windows/Android FAT vs Linux ext4)."""
    direct = os.path.join(base, name)
    if os.path.isdir(direct):
        return direct
    try:
        target = name.lower()
        for entry in os.listdir(base):
            if entry.lower() == target and os.path.isdir(os.path.join(base, entry)):
                return os.path.join(base, entry)
    except OSError:
        pass
    return None


def restore(addons=None, structured=True):
    """Restore saved credentials into the currently installed build's addon_data.

    Works even when the newly installed build has no credentials configured at all,
    and even when the wizard itself was uninstalled/reinstalled in between.
    """
    result = {'sources': 0, 'keys': 0, 'files': 0, 'structured': [], 'changed': False}
    if not preserve_all():
        logging.log('[Credentials] Opt-in OFF: restore skipped', level=xbmc.LOGDEBUG)
        return result
    keep = _keep_flags()

    # Promote / synchronise vaults: a SaveData.zip import may only populate the
    # mirror, while a wizard reinstall may have wiped the mirror but kept the vault.
    if _vault_has_entries(VAULT_FOLD) and not _vault_has_entries(SNAP_FOLD):
        _copy_tree_merge(VAULT_FOLD, SNAP_FOLD)
    elif _vault_has_entries(SNAP_FOLD) and not _vault_has_entries(VAULT_FOLD):
        _copy_tree_merge(SNAP_FOLD, VAULT_FOLD)

    source = VAULT_FOLD if _vault_has_entries(VAULT_FOLD) else SNAP_FOLD
    if not os.path.isdir(source):
        logging.log('[Credentials] No vault found; nothing to restore', level=xbmc.LOGINFO)
        return result

    # 1. Structured restore (also updates Kodi's in-memory settings if addons loaded).
    if structured:
        for name, func in (('traktit', 'trakt_it'),
                           ('debridit', 'debrid_it'),
                           ('loginit', 'login_it')):
            mod = {'traktit': 'trakt', 'debridit': 'debrid', 'loginit': 'login'}[name]
            if keep[mod] and _structured(name, func, 'restore'):
                result['structured'].append(name)

    # 2. Universal merge: file-based, so it also works for add-ons that Kodi has
    #    not registered yet right after a build install.
    for addon in (addons if addons is not None else _manifest_addons(source)):
        src_dir = os.path.join(source, addon)
        if not os.path.isdir(src_dir):
            continue
        installed_dir = _resolve_dir(CONFIG.ADDONS, addon)
        dst_dir = _resolve_dir(CONFIG.ADDON_DATA, addon) or (
            os.path.join(CONFIG.ADDON_DATA, addon) if installed_dir else None)
        # Only restore for add-ons present in this build (installed or with data).
        if not installed_dir and not os.path.isdir(dst_dir or ''):
            logging.log('[Credentials] Skipping {0}: add-on not present in this build'.format(addon),
                        level=xbmc.LOGDEBUG)
            continue

        src_settings = os.path.join(src_dir, 'settings.xml')
        if os.path.isfile(src_settings):
            try:
                merged = merge_settings(src_settings, os.path.join(dst_dir, 'settings.xml'), keep)
                if merged:
                    result['keys'] += merged
                    result['sources'] += 1
                    result['changed'] = True
            except Exception as e:
                logging.log('[Credentials] Cannot restore {0}: {1}'.format(addon, e),
                            level=xbmc.LOGERROR)

        for root, dirs, names in os.walk(src_dir):
            rel_root = os.path.relpath(root, src_dir)
            for fname in sorted(names):
                if rel_root == '.' and fname in ('settings.xml', 'manifest.txt', '.fingerprint'):
                    continue
                src_file = os.path.join(root, fname)
                rel = fname if rel_root == '.' else os.path.join(rel_root, fname)
                dst_file = os.path.join(dst_dir, rel)
                if not os.path.isfile(src_file):
                    continue
                try:
                    # Never overwrite a working credential that is already present.
                    if os.path.isfile(dst_file) and os.path.getsize(dst_file) > 0:
                        continue
                    dst_file_dir = os.path.dirname(dst_file)
                    if not os.path.isdir(dst_file_dir):
                        os.makedirs(dst_file_dir)
                    shutil.copy2(src_file, dst_file)
                    result['files'] += 1
                    result['changed'] = True
                except Exception as e:
                    logging.log('[Credentials] Cannot restore {0}: {1}'.format(dst_file, e),
                                level=xbmc.LOGERROR)

    logging.log('[Credentials] Restored {0} sources / {1} keys / {2} auth files from {3}'.format(
        result['sources'], result['keys'], result['files'], source), level=xbmc.LOGINFO)
    return result


def restore_missing():
    """Incremental start-up restore for add-ons installed *after* the last build.

    Only touches add-ons that currently have no credentials configured, so it is
    fast and idempotent on every Kodi start. Disabled when opt-in is OFF.
    """
    if not preserve_all():
        return {'sources': 0, 'keys': 0, 'files': 0, 'changed': False}
    keep = _keep_flags()
    if not any(keep.values()):
        return {'sources': 0, 'keys': 0, 'files': 0, 'changed': False}
    source = VAULT_FOLD if _vault_has_entries(VAULT_FOLD) else SNAP_FOLD
    if not os.path.isdir(source):
        return {'sources': 0, 'keys': 0, 'files': 0, 'changed': False}
    todo = []
    for addon in _manifest_addons(source):
        installed = _resolve_dir(CONFIG.ADDONS, addon)
        dst_dir = _resolve_dir(CONFIG.ADDON_DATA, addon)
        if not installed and not dst_dir:
            continue
        dst_dir = dst_dir or os.path.join(CONFIG.ADDON_DATA, addon)
        has_cred = False
        sp = os.path.join(dst_dir, 'settings.xml')
        if os.path.isfile(sp):
            try:
                has_cred = any(is_credential(n) for n in ElementTree.parse(sp).getroot().findall('setting'))
            except Exception:
                pass
        if not has_cred:
            src_dir = os.path.join(source, addon)
            if os.path.isdir(src_dir):
                for root, dirs, names in os.walk(src_dir):
                    for fn in names:
                        rel = os.path.relpath(os.path.join(root, fn), src_dir)
                        if os.path.isfile(os.path.join(dst_dir, rel)):
                            has_cred = True
                            break
                    if has_cred:
                        break
        if not has_cred:
            todo.append(addon)
    if not todo:
        return {'sources': 0, 'keys': 0, 'files': 0, 'changed': False}
    result = restore(addons=todo, structured=False)
    logging.log('[Credentials] Incremental restore for newly installed add-ons: {0}'.format(
        ', '.join(todo)), level=xbmc.LOGINFO)
    return result


def export_portable(folder=None):
    """Write one OS-neutral Al8ina_Credentials.zip that can be carried to any
    Kodi installation (Windows, Android, Linux, macOS, LibreELEC, ...)."""
    if not preserve_all():
        logging.log('[Credentials] Opt-in OFF: portable export skipped', level=xbmc.LOGINFO)
        return None
    capture(force=True)
    if not folder:
        try:
            import xbmcgui
            folder = xbmcgui.Dialog().browse(
                3, 'Select folder for Al8ina_Credentials.zip', 'files', '',
                False, True, xbmcvfs.translatePath('special://home'))
        except Exception:
            folder = None
    if not folder:
        folder = CONFIG.HOME
    folder = os.path.normpath(xbmcvfs.translatePath(folder))
    if not os.path.isdir(folder):
        os.makedirs(folder)
    out = os.path.join(folder, 'Al8ina_Credentials.zip')
    source = VAULT_FOLD if _vault_has_entries(VAULT_FOLD) else SNAP_FOLD
    st = status()
    meta = {
        'format': 'al8ina-credentials', 'version': VAULT_FORMAT,
        'created': time.strftime('%Y-%m-%d %H:%M:%S'),
        'platform': tools.platform(),
        'kodi': xbmc.getInfoLabel('System.BuildVersion'),
        'sources': st['sources'], 'keys': st['keys'], 'files': st['files'],
    }
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        z.writestr('al8ina_vault.json', json.dumps(meta, indent=2, sort_keys=True))
        for root, dirs, names in os.walk(source):
            for name in sorted(names):
                p = os.path.join(root, name)
                arc = 'credentials/' + os.path.relpath(p, source).replace('\\', '/')
                z.write(p, arc)
    logging.log('[Credentials] Portable export: {0} ({1} keys, {2} files)'.format(
        out, st['keys'], st['files']), level=xbmc.LOGINFO)
    return out


def import_portable(zip_path=None):
    """Import Al8ina_Credentials.zip from any OS into this Kodi installation
    and restore the credentials immediately (only when opt-in is ON)."""
    if not preserve_all():
        logging.log('[Credentials] Opt-in OFF: portable import skipped', level=xbmc.LOGINFO)
        return {'imported': False, 'sources': 0, 'keys': 0, 'files': 0}
    if not zip_path:
        try:
            import xbmcgui
            zip_path = xbmcgui.Dialog().browse(
                1, 'Select Al8ina_Credentials.zip', 'files', '.zip',
                False, False, xbmcvfs.translatePath('special://home'))
        except Exception:
            zip_path = None
    if not zip_path or not str(zip_path).lower().endswith('.zip'):
        return {'imported': False, 'sources': 0, 'keys': 0, 'files': 0}
    zip_path = os.path.normpath(xbmcvfs.translatePath(zip_path))
    tmp = os.path.join(CONFIG.PLUGIN_DATA, '_cred_import')
    if os.path.isdir(tmp):
        shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    entries = 0
    try:
        with zipfile.ZipFile(zip_path) as z:
            for info in z.infolist():
                name = info.filename.replace('\\', '/')
                parts = name.split('/')
                if name.startswith('/') or '..' in parts:
                    continue
                if name != 'al8ina_vault.json' and not name.startswith('credentials/'):
                    continue
                dest = os.path.join(tmp, *parts)
                if info.is_dir():
                    if not os.path.isdir(dest):
                        os.makedirs(dest)
                    continue
                parent = os.path.dirname(dest)
                if not os.path.isdir(parent):
                    os.makedirs(parent)
                with z.open(info) as src, open(dest, 'wb') as out:
                    shutil.copyfileobj(src, out)
                entries += 1
        cred_dir = os.path.join(tmp, 'credentials')
        if os.path.isdir(cred_dir):
            _copy_tree_merge(cred_dir, VAULT_FOLD)
            _copy_tree_merge(VAULT_FOLD, SNAP_FOLD)
    except Exception as e:
        logging.log('[Credentials] Portable import failed: {0}'.format(e), level=xbmc.LOGERROR)
        return {'imported': False, 'sources': 0, 'keys': 0, 'files': 0}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    res = restore()
    res['imported'] = True
    res['entries'] = entries
    logging.log('[Credentials] Portable import: {0} entries from {1}'.format(entries, zip_path),
                level=xbmc.LOGINFO)
    return res


def status():
    """Read-only summary used by the Save Data menu and diagnostics."""
    source = VAULT_FOLD if _vault_has_entries(VAULT_FOLD) else SNAP_FOLD
    keys = 0
    files = 0
    if os.path.isdir(source):
        for root, dirs, names in os.walk(source):
            for name in names:
                path = os.path.join(root, name)
                if name == 'settings.xml':
                    try:
                        keys += len(ElementTree.parse(path).getroot().findall('setting'))
                    except Exception:
                        pass
                elif name not in ('manifest.txt', '.fingerprint'):
                    files += 1
    return {
        'snapshot': _vault_has_entries(source),
        'vault': source,
        'mirror': SNAP_FOLD,
        'sources': len(_manifest_addons(source)) if os.path.isdir(source) else 0,
        'keys': keys,
        'files': files,
        'preserve': preserve_all(),
        'enabled': preserve_all(),
    }
