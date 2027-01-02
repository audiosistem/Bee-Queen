################################################################################
#  Download integrity verification for Al8inA Matrix Wizard                     #
#  - HTTP Content-Length vs bytes received                                      #
#  - optional size / SHA-256 / MD5 from builds.txt or shipped build_manifest.json #
#  - ZIP CRC check (testzip) and Kodi build structure check                      #
################################################################################

import hashlib
import json
import os
import zipfile

from resources.libs.common.config import CONFIG

_MANIFEST = None


def load_manifest():
    """Load checksum manifest shipped with the wizard + optional user override."""
    global _MANIFEST
    if _MANIFEST is not None:
        return _MANIFEST

    _MANIFEST = {}
    paths = (
        os.path.join(CONFIG.ADDON_PATH, 'resources', 'text', 'build_manifest.json'),
        os.path.join(CONFIG.PLUGIN_DATA, 'build_manifest.json'),
    )
    for path in paths:
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, dict):
                _MANIFEST.update(data)
        except Exception:
            pass
    return _MANIFEST


def expected_for(name, version=None):
    """Return expected {size, sha256, md5} for a build, when available.

    builds.txt can declare size="...", sha256="..." or md5="..." per build.
    If absent, fall back to the bundled build_manifest.json for the matching
    build name AND version (so a newer upstream release is never checked
    against an outdated checksum).
    """
    from resources.libs import check

    expected = {}
    for key in ('size', 'sha256', 'md5'):
        value = check.check_build(name, key)
        if value:
            expected[key] = value

    entry = load_manifest().get(name) or {}
    if version is None or (entry.get('version') and str(entry.get('version')) == str(version)):
        for key in ('size', 'sha256'):
            if key not in expected and entry.get(key):
                expected[key] = entry[key]
    return expected


def hash_file(path, algo='sha256'):
    h = hashlib.new(algo)
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def disk_free(path):
    import shutil

    folder = os.path.dirname(path) if os.path.isfile(path) else path
    while folder and not os.path.isdir(folder):
        parent = os.path.dirname(folder)
        if parent == folder:
            break
        folder = parent
    try:
        return shutil.disk_usage(folder).free
    except Exception:
        return None


def verify_file(dest, expected_size=None, expected_sha256=None, expected_md5=None,
                check_zip=True, check_build_structure=False,
                total_downloaded=None, total_expected=None):
    """Verify a downloaded file. Returns (ok, message)."""
    if not os.path.exists(dest):
        return False, 'Downloaded file is missing.'

    size = os.path.getsize(dest)
    if size == 0:
        return False, 'Downloaded file is empty.'

    if total_expected is not None and total_downloaded is not None and total_downloaded != total_expected:
        return False, 'Incomplete download: received {0} of {1} bytes.'.format(total_downloaded, total_expected)

    if expected_size not in (None, '', False):
        try:
            exp = int(float(expected_size))
            if exp > 0 and size != exp:
                return False, 'Size mismatch: got {0} bytes, expected {1}.'.format(size, exp)
        except (TypeError, ValueError):
            pass

    if expected_sha256:
        actual = hash_file(dest, 'sha256')
        if actual != str(expected_sha256).strip().lower():
            return False, 'SHA-256 checksum mismatch.'

    if expected_md5:
        actual = hash_file(dest, 'md5')
        if actual != str(expected_md5).strip().lower():
            return False, 'MD5 checksum mismatch.'

    if check_zip and str(dest).lower().endswith('.zip'):
        try:
            with zipfile.ZipFile(dest, 'r', allowZip64=True) as z:
                bad = z.testzip()
                if bad is not None:
                    return False, 'Corrupt ZIP entry: {0}'.format(bad)
                if check_build_structure:
                    names = z.namelist()
                    if not any(n.startswith('addons/') or n == 'addons' for n in names):
                        return False, 'Not a Kodi build: missing addons/ folder.'
                    if not any(n.startswith('userdata/') or n == 'userdata' for n in names):
                        return False, 'Not a Kodi build: missing userdata/ folder.'
        except Exception as e:
            return False, 'Invalid or corrupt ZIP archive: {0}'.format(e)

    return True, 'Verified ({0} bytes)'.format(size)
