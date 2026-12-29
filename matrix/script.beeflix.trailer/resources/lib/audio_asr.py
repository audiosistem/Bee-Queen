# -*- coding: utf-8 -*-
"""Audio AI (Deepgram nova-3) prin cheia din service.subtitles.ai.extractor.

Cand trailerul oficial al filmului/serialului nu are NICIO pista de subtitrare
pe YouTube (cazul Netflix / Alice in Borderland), generam textul direct din
pista audio a trailerului, exact ca optiunea «Audio AI» din Extractor Audio
Text, apoi traducem/adaptam cu DeepL din acelasi addon.

Folosim aceeasi cheie `deepgram_api_key` si aceeasi combinatie de parametri
ca in `service.subtitles.ai.extractor/extractor.py::extract_audio_ai`:
  model=nova-3&smart_format=true&detect_language=true&utterances=true&utt_split=0.8
Rezultatul e pus in cache pe 30 zile, deci trailerul se reda instant ulterior.
"""
import json
import os
import re
import time
import urllib.request

LOG_PREFIX = '[beeflix-trailer-asr]'
_MAX_AUDIO_BYTES = 10 * 1024 * 1024
_CACHE_AGE = 30 * 86400


def _log(msg, level=None):
    try:
        import xbmc
        xbmc.log('{} {}'.format(msg), level if level is not None else xbmc.LOGINFO)
    except Exception:
        pass


_ADDON = None


def _addon():
    global _ADDON
    if _ADDON is None:
        import xbmcaddon
        _ADDON = xbmcaddon.Addon('script.beeflix.trailer')
    return _ADDON


def _setting_on(name='audioAsr'):
    try:
        raw = (_addon().getSetting(name) or '').strip().lower()
        return raw != 'false'
    except Exception:
        return True


def deepgram_key():
    """Cheia Deepgram configurata in service.subtitles.ai.extractor."""
    try:
        import xbmcaddon
        return (xbmcaddon.Addon('service.subtitles.ai.extractor')
                .getSetting('deepgram_api_key') or '').strip()
    except Exception:
        return ''


def asr_available():
    return _setting_on() and bool(deepgram_key())


def _cache_dir():
    try:
        import xbmcvfs
        path = xbmcvfs.translatePath('special://temp/yt_subs')
    except Exception:
        import tempfile
        path = os.path.join(tempfile.gettempdir(), 'yt_subs')
    try:
        if not os.path.isdir(path):
            os.makedirs(path)
    except Exception:
        pass
    return path


def _fmt_time(seconds):
    try:
        sec = max(0.0, float(seconds))
    except Exception:
        sec = 0.0
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    if ms >= 1000:
        ms = 999
        s += 1
    return '{:02d}:{:02d}:{:02d}.{:03d}'.format(h, m, s, ms)


def _join_words(texts):
    """Japoneza/chineza nu folosesc spatii intre cuvinte; latinul da."""
    texts = [str(t or '').strip() for t in texts if str(t or '').strip()]
    if not texts:
        return ''
    cjk = sum(1 for t in texts
              if re.search(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]', t))
    return ('' if cjk * 2 >= len(texts) else ' ').join(texts)


def _words_to_vtt(words, max_chars_per_line=42, max_lines=2):
    """Transforma cuvintele cu timpi Deepgram in VTT (max 2 x 42 char, gap 80ms)."""
    words = [w for w in (words or [])
             if str(w.get('punctuated_word') or w.get('word') or '').strip()]
    if not words:
        return ''
    max_block = max_chars_per_line * max_lines
    blocks, cur, cur_len = [], [], 0
    for w in words:
        txt = str(w.get('punctuated_word') or w.get('word') or '').strip()
        add = len(txt) + (1 if cur else 0)
        prev_punct = str(cur[-1].get('punctuated_word') or '') if cur else ''
        ends_sentence = prev_punct.endswith(('.', '?', '!'))
        try:
            long_pause = bool(cur) and (
                float(w.get('start') or 0) - float(cur[-1].get('end') or 0) > 0.65)
        except Exception:
            long_pause = False
        if cur and (cur_len + add > max_block or (ends_sentence and cur_len > 28)
                    or long_pause):
            blocks.append(cur)
            cur, cur_len = [w], len(txt)
        else:
            cur.append(w)
            cur_len += add
    if cur:
        blocks.append(cur)

    intervals = []
    for block in blocks:
        try:
            start = float(block[0].get('start') or 0)
            end = float(block[-1].get('end') or 0)
        except Exception:
            continue
        if end <= start + 0.3:
            end = start + 0.8
        text = _join_words([str(x.get('punctuated_word') or x.get('word') or '').strip()
                            for x in block])
        intervals.append([start, end, text])

    gap = 0.08
    for i in range(len(intervals) - 1):
        if intervals[i][1] > intervals[i + 1][0] - gap:
            intervals[i][1] = max(intervals[i][0] + 0.15,
                                  intervals[i + 1][0] - gap)
            if intervals[i + 1][0] <= intervals[i][1]:
                intervals[i + 1][0] = intervals[i][1] + 0.02

    lines = ['WEBVTT', '']
    for idx, (start, end, text) in enumerate(intervals, start=1):
        lines.append(str(idx))
        lines.append('{} --> {}'.format(_fmt_time(start), _fmt_time(end)))
        if len(text) > max_chars_per_line:
            mid = len(text) // 2
            cut = text.find(' ', mid)
            if -1 < cut <= max_chars_per_line + 8:
                lines.append(text[:cut].strip())
                lines.append(text[cut:].strip())
            else:
                lines.append(text[:max_chars_per_line].rstrip() + '…')
        else:
            lines.append(text)
        lines.append('')
    return '\n'.join(lines)


def _download_audio(url, mime):
    """Ia fluxul audio-only al trailerului (<=10 MB), fara FFmpeg."""
    headers = {'User-Agent': 'com.google.ios.youtube/20.20.7',
               'Range': 'bytes=0-{}'.format(_MAX_AUDIO_BYTES - 1)}
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read(_MAX_AUDIO_BYTES)
    return data, mime or 'audio/mp4'


def _deepl_available():
    try:
        from resources.lib import translated_source as ts
        return bool(ts._deepl_keys_live())
    except Exception:
        return False


def source_vtt(video_id):
    """(vtt_text, detected_lang, how) din audio-ul YouTube prin Deepgram."""
    video_id = str(video_id or '').strip()
    if not video_id:
        return '', '', 'no_id'
    key = deepgram_key()
    if not key:
        return '', '', 'no_deepgram_key'
    if not _setting_on():
        return '', '', 'disabled'

    folder = _cache_dir()
    vtt_path = os.path.join(folder, '{}_dgasr.vtt'.format(video_id))
    meta_path = os.path.join(folder, '{}_dgasr.json'.format(video_id))
    try:
        if (os.path.isfile(vtt_path) and os.path.getsize(vtt_path) > 100
                and time.time() - os.path.getmtime(vtt_path) < _CACHE_AGE):
            lang = 'en'
            if os.path.isfile(meta_path):
                with open(meta_path, 'r', encoding='utf-8') as fh:
                    lang = str((json.load(fh) or {}).get('lang') or 'en')
            with open(vtt_path, 'r', encoding='utf-8') as fh:
                return fh.read(), lang, 'deepgram_cache'
    except Exception:
        pass

    try:
        from resources.lib import translated_source as ts
        info = ts.video_info(video_id)
    except Exception as exc:
        _log('video_info esuat {}: {}'.format(video_id, exc))
        return '', '', 'no_info'
    audio_url = str(info.get('audio_url') or '')
    if not audio_url:
        return '', '', 'no_audio_stream'

    try:
        audio, mime = _download_audio(audio_url, info.get('audio_mime'))
        if len(audio) < 1000:
            return '', '', 'empty_audio'
        _log('Deepgram Audio AI {}: {:.2f} MB ({})'.format(
            video_id, len(audio) / (1024.0 * 1024.0), mime))
        url = ('https://api.deepgram.com/v1/listen?model=nova-3'
               '&smart_format=true&detect_language=true'
               '&utterances=true&utt_split=0.8')
        headers = {'Authorization': 'Token ' + key, 'Content-Type': mime}
        req = urllib.request.Request(url, data=audio, headers=headers, method='POST')
        with urllib.request.urlopen(req, timeout=(60, 240)) as resp:
            payload = json.loads(resp.read().decode('utf-8', 'replace'))
        channels = ((payload.get('results') or {}).get('channels') or [])
        alt = ((channels[0].get('alternatives') or [{}])[0]) if channels else {}
        words = alt.get('words') or []
        lang = str(channels[0].get('detected_language')
                   or alt.get('detected_language') or 'en').split('-')[0].lower() if channels else 'en'
        vtt = _words_to_vtt(words)
        if not vtt:
            _log('Deepgram nu a returnat cuvinte pentru {}'.format(video_id))
            return '', '', 'empty_transcript'
        with open(vtt_path, 'w', encoding='utf-8') as fh:
            fh.write(vtt)
        with open(meta_path, 'w', encoding='utf-8') as fh:
            json.dump({'lang': lang, 'at': int(time.time()),
                       'bytes': len(audio)}, fh)
        _log('Deepgram Audio AI {}: {} cuvinte, limba detectata={}, '
             'DeepL={}'.format(video_id, len(words), lang,
                               'da' if _deepl_available() else 'nu'))
        return vtt, lang, 'deepgram'
    except Exception as exc:
        msg = str(exc)
        code = getattr(exc, 'code', '')
        _log('Deepgram Audio AI esuat {}: {} {}'.format(video_id, code, msg[:120]))
        if code in (401, 402, 403):
            return '', '', 'deepgram_auth_or_credit'
        return '', '', 'deepgram_error'
