# -*- coding: utf-8 -*-
"""Aplica automat patch-urile de subtitrari pe tmdbm.trailers, din script.beeflix.trailer.

tmdbm.trailers ramane stock pe disc. La pornirea Kodi, serviciul acestui addon
verifica player.py din tmdbm si aplica, in ordine, patch-urile care lipsesc:
- limba subtitrarii preferate = limba setata in Kodi la Player > Subtitles
  (locale.subtitlelanguage); cand in Kodi nu e setata o limba anume, engleza;
- trailerul pornit prin acest bridge are mereu subtitrarea in acea limba:
  pista existenta in limba respectiva sau traducerea automata a subtitrarii
  auto-generate (ASR) / a celei originale, inclusiv cand YouTube nu serveste
  tlang= si se foloseste traducerea de rezerva;
- subtitrarea auto-generata (ASR) este si ea tradusa in limba preferata;
- numele vorbitorului nu apare in replica ("JOHN:", "Peter:", "Ned");
- liniile care sunt doar numele vorbitorului sunt scoase din cue.

Fiecare patch e identificat printr-un marker in text, deci aplicarea e
idempotenta si se reface automat dupa un update al tmdbm.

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

STOCK_SHA256 = '980cbbd9f92f0cbfe8be8daf8d9d6ac135453f0eb55b3760344f199c36d49b3d'
PATCHED_SHA256 = 'a34e86658f662e1e3f8f6f435ed3367c4c766cf6bae0ff6bd48a339288e19292'
ASSET_NAME = 'tmdbm_1.0.49_patched.py'
TARGET = 'special://home/addons/tmdbm.trailers/resources/lib/player.py'

# (marker deja aplicat, text vechi, text nou, descriere)
PATCHES = [
    ('beeflix: subtitrare in limba din Kodi (blocul de constante)',
     """SUBTITLE_OFF = 0
SUBTITLE_ORIGINAL = 1
SUBTITLE_PREFERRED = 2
""",
     """SUBTITLE_OFF = 0
SUBTITLE_ORIGINAL = 1
SUBTITLE_PREFERRED = 2
# beeflix: subtitrare in limba din Kodi (blocul de constante)
_BEEFLIX_SUB_LANG = None
_BEEFLIX_SUB_TS = 0.0


def _beeflix_kodi_subtitle_lang():
    \"\"\"Limba de subtitrare aleasa in Kodi (Player > Language > Subtitle
    language), ca ISO 639-1. Cand nu e setata o limba anume (none, original,
    forced_only, default sau gol) se foloseste engleza.\"\"\"
    global _BEEFLIX_SUB_LANG, _BEEFLIX_SUB_TS
    now = time.time()
    if _BEEFLIX_SUB_TS and now - _BEEFLIX_SUB_TS < 1.0:
        return _BEEFLIX_SUB_LANG or 'en'
    _BEEFLIX_SUB_TS = now
    raw = ''
    try:
        reply = json.loads(xbmc.executeJSONRPC(json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'method': 'Settings.GetSettingValue',
            'params': {'setting': 'locale.subtitlelanguage'}})) or '{}')
        raw = str((reply.get('result') or {}).get('value') or '').strip()
    except Exception:
        raw = ''
    code = ''
    if raw and raw.lower() not in ('none', 'original', 'forced_only',
                                   'default', 'forced', 'off'):
        try:
            code = str(xbmc.convertLanguage(raw, xbmc.ISO_639_1) or '').strip()
        except Exception:
            code = ''
    _BEEFLIX_SUB_LANG = code or 'en'
    return _BEEFLIX_SUB_LANG


def _beeflix_kodi_subtitle_fallback():
    \"\"\"Pentru care piste se foloseste traducerea de rezerva (Google) cand
    YouTube nu serveste tlang=: ASR / pista originala in limba clipului, cand
    limba ceruta difera de limba clipului.\"\"\"
    try:
        return bool(_beeflix_kodi_subtitle_lang()) and _same_language(
            _clip_language(raw_tracks, audio_language), preferred)
    except Exception:
        return False
""",
     'limba de subtitrare din Kodi'),
    ('beeflix: modul de subtitrare = limba din Kodi',
     """    raw = str(_subtitle_setting('subtitles', '') or '').strip().lower()
    if raw in ('original', '1'):
        return SUBTITLE_ORIGINAL
""",
     """    # beeflix: modul de subtitrare = limba din Kodi (Player > Subtitles)
    if _beeflix_kodi_subtitle_lang():
        return SUBTITLE_PREFERRED
    raw = str(_subtitle_setting('subtitles', '') or '').strip().lower()
    if raw in ('original', '1'):
        return SUBTITLE_ORIGINAL
""",
     'modul de subtitrare'),
    ('beeflix: limba subtitrarii preferate = limba din Kodi',
     """def _preferred_subtitle_lang():
    custom = str(_subtitle_setting('subtitle_language', '') or '').strip().replace('_', '-')
""",
     """def _preferred_subtitle_lang():
    # beeflix: limba subtitrarii preferate = limba din Kodi (implicit engleza)
    if _beeflix_kodi_subtitle_lang():
        return _beeflix_kodi_subtitle_lang()
    custom = str(_subtitle_setting('subtitle_language', '') or '').strip().replace('_', '-')
""",
     'limba subtitrarii preferate'),
    ('beeflix: traducere de rezerva si fara tlang',
     """        elif 'tlang=' in url and 'fmt=ttml' not in url:
            if (_warm_subtitle_translation(url, status)
""",
     """        elif ('tlang=' in url or _beeflix_kodi_subtitle_fallback()) and 'fmt=ttml' not in url:
            # beeflix: traducere de rezerva si fara tlang
            if (_warm_subtitle_translation(url, status)
""",
     'traducere de rezerva si fara tlang'),
    ('beeflix: traducere automata cand YouTube nu serveste tlang',
     """        if (not _same_language(asr.get('languageCode'), preferred)
                and _probe_subtitle_track(_subtitle_url(asr, preferred))):
            add(asr, translate_to=preferred, default=True)
        else:
            add(asr, default=True)
    elif translatable:
""",
     """        if (not _same_language(asr.get('languageCode'), preferred)
                and _probe_subtitle_track(_subtitle_url(asr, preferred))):
            add(asr, translate_to=preferred, default=True)
        elif not _same_language(asr.get('languageCode'), preferred):
            # beeflix: traducere automata cand YouTube nu serveste tlang
            add(asr, translate_to=preferred, default=True)
        else:
            add(asr, default=True)
    elif translatable:
""",
     'traducere automata ASR'),
    ('beeflix: traducere automata a pistei originale',
     """        if (not skip_translation
                and _probe_subtitle_track(_subtitle_url(translatable, preferred))):
            add(translatable, translate_to=preferred, default=True)
        else:
            add(original, default=True)
    if not picked and original:
""",
     """        if (not skip_translation
                and _probe_subtitle_track(_subtitle_url(translatable, preferred))):
            add(translatable, translate_to=preferred, default=True)
        elif not skip_translation:
            # beeflix: traducere automata a pistei originale
            add(translatable, translate_to=preferred, default=True)
        else:
            add(original, default=True)
    if not picked and original:
""",
     'traducere automata pista originala'),
    ('add(asr, translate_to=preferred',
     """    elif asr:
        add(asr, default=True)
""",
     """    elif asr:
        # beeflix: si subtitrarea auto-generata se traduce in limba preferata
        # cand YouTube o serveste; altfel ramane originalul
        if (not _same_language(asr.get('languageCode'), preferred)
                and _probe_subtitle_track(_subtitle_url(asr, preferred))):
            add(asr, translate_to=preferred, default=True)
        else:
            add(asr, default=True)
""",
     'traducerea subtitrarii ASR'),
    ('numele vorbitorului',
     """    s = _re.sub(r'(^|\\s)>+\\s*', ' ', s)
""",
     """    s = _re.sub(r'(^|\\s)>+\\s*', ' ', s)
    # numele vorbitorului nu face parte din replica (ex. "JOHN:", "NARRATOR:")
    s = _re.sub(r"^\\s*([A-Z][A-Z0-9 .'&/-]{1,24}):\\s*", "", s)
""",
     'numele vorbitorului cu majuscule'),
    ('acelasi lucru pentru nume normale',
     """    s = _re.sub(r"^\\s*([A-Z][A-Z0-9 .'&/-]{1,24}):\\s*", "", s)
""",
     """    s = _re.sub(r"^\\s*([A-Z][A-Z0-9 .'&/-]{1,24}):\\s*", "", s)
    # acelasi lucru pentru nume normale la inceput ("Peter:", "Peter Parker:", "Ned:")
    _m = _re.match(r"^\\s*([A-Z][a-z]+(?: [A-Z][a-z]+){0,2})\\s*:\\s+(\\S.*)$", s)
    if _m and _m.group(1).lower() not in (
            'no', 'yes', 'wait', 'hey', 'look', 'listen', 'ok', 'okay', 'well',
            'oh', 'ah', 'hmm', 'stop', 'sorry', 'thanks', 'please', 'why', 'what',
            'who', 'where', 'how', 'now', 'one', 'two', 'three', 'man', 'dude',
            'guys', 'but', 'and', 'so', 'later', 'first', 'second', 'final',
            'hello', 'hi', 'bye', 'goodbye', 'welcome', 'morning', 'night',
            'tonight', 'today', 'tomorrow', 'yesterday', 'attention', 'note',
            'warning', 'important', 'congratulations', 'finally', 'again',
            'question', 'answer', 'name', 'date', 'time', 'place'):
        s = _m.group(2)
""",
     'numele normale la inceput'),
    ('def _drop_speaker_lines',
     """def _clean_caption_line(text):
""",
     """def _drop_speaker_lines(lines):
    \"\"\"Scoate liniile care sunt doar numele vorbitorului (ex. "Peter Parker").\"\"\"
    import re as _re
    name = _re.compile(r"^[A-Z][a-z]+(?: [A-Z][a-z]+){0,2}$")
    kept = [ln for ln in (lines or []) if ln.strip()]
    if len(kept) < 2:
        return kept
    return [ln for i, ln in enumerate(kept)
            if not (i < len(kept) - 1 and name.match(ln.strip()))]


def _clean_caption_line(text):
""",
     'functia _drop_speaker_lines'),
    ('cleaned = _drop_speaker_lines(cleaned)',
     """        if prev_last and cleaned and cleaned[0] == prev_last:
""",
     """        cleaned = _drop_speaker_lines(cleaned)
        if prev_last and cleaned and cleaned[0] == prev_last:
""",
     'curatare cue in sanitize'),
    ('parts = _drop_speaker_lines(parts)',
     """        if prev_last and parts and parts[0] == prev_last:
""",
     """        parts = _drop_speaker_lines(parts)
        if prev_last and parts and parts[0] == prev_last:
""",
     'curatare cue in translate'),
]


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


def _backup_dir():
    return xbmcvfs.translatePath(
        'special://profile/addon_data/script.beeflix.trailer/tmdbm_backup')


def ensure_patched():
    """Patch tmdbm.trailers once; safe to call on every start."""
    try:
        target = xbmcvfs.translatePath(TARGET)
        if not os.path.isfile(target):
            _log('tmdbm.trailers nu este instalat, nimic de facut')
            return False
        try:
            version = xbmcaddon.Addon('tmdbm.trailers').getAddonInfo('version') or ''
        except Exception:
            version = ''
        current = _read(target)
        text = current.decode('utf-8', 'replace')
        original = text

        for marker, old, new, label in PATCHES:
            if marker in text:
                continue
            if old in text:
                text = text.replace(old, new, 1)
                _log('{}: aplicat'.format(label))

        if text != original:
            backup_dir = _backup_dir()
            try:
                os.makedirs(backup_dir, exist_ok=True)
            except OSError:
                pass
            backup = os.path.join(
                backup_dir, 'player.py.{}.{}'.format(version or 'unknown', _sha256(current)[:12]))
            if not os.path.exists(backup):
                shutil.copy2(target, backup)
            _write_atomic(target, text.encode('utf-8'))
            _log('patch-uri scrise pe {}, backup: {}'.format(version or '?', backup))
            return True

        # fallback istoric: patch-ul vechi pe baza de hash (stock 1.0.48)
        addon_path = xbmcaddon.Addon().getAddonInfo('path')
        asset = os.path.join(addon_path, 'resources', ASSET_NAME)
        digest = _sha256(current)
        if digest == PATCHED_SHA256:
            _log('tmdbm.trailers player.py este deja patch-uit')
            return False
        if digest != STOCK_SHA256:
            _log('tmdbm.trailers {} - player.py nu are ce patch-ui ({}), nimic de facut'
                 .format(version or '?', digest[:12]))
            return False
        if not os.path.isfile(asset):
            _log('resursa {} lipseste'.format(ASSET_NAME), xbmc.LOGWARNING)
            return False
        payload = _read(asset)
        if _sha256(payload) != PATCHED_SHA256:
            _log('resursa patch nu corespunde hash-ului asteptat', xbmc.LOGWARNING)
            return False
        backup_dir = _backup_dir()
        try:
            os.makedirs(backup_dir, exist_ok=True)
        except OSError:
            pass
        backup = os.path.join(backup_dir, 'player.py.1.0.48.{}'.format(digest[:12]))
        if not os.path.exists(backup):
            shutil.copy2(target, backup)
        _write_atomic(target, payload)
        _log('tmdbm.trailers player.py patch-uit; backup: {}'.format(backup))
        return True
    except Exception as exc:
        _log('patch tmdbm esuat: {}'.format(exc), xbmc.LOGWARNING)
        return False


def ensure_patched_async():
    threading.Thread(target=ensure_patched, daemon=True).start()
