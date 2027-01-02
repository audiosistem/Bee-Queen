import xbmc, xbmcgui, xbmcvfs, xbmcaddon
import os, re, json, urllib.parse, urllib.request, time, threading, random, sys, math, textwrap
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

keys_lock = Lock()
write_lock = Lock()
keys_in_use = set()
TRADUCERI_CACHE = {}
STAT_TOTAL_CHARS = STAT_CONSUM_DEEPL = STAT_ECONOMIE = 0

MAX_CHARS_PER_LINE = 46
MAX_LINES = 2
TARGET_CPS = 17.5
MIN_GAP_SEC = 0.080
MIN_DURATION = 1.4
MAX_EXTENSION = 2.5
REMOVE_LINE1_COMMA = False

STOP_WORDS = {
    "ok", "okay", "yeah", "yes", "no", "nah", "yep", "yup", "oh", "ah", "wow",
    "hey", "ha", "haha", "huh", "uh", "um", "mmm", "hmm", "oops", "phew",
    "shh", "brrr", "sigh", "pant", "gasp", "laugh", "sob", "...", "..", "-", "--"
}
AD_PATTERNS = [
    r"www\.[a-z0-9]+\.[a-z]{2,}", r"https?://[^\s]+", r"subtitles by|translated by",
    r"OpenSubtitles|Subscene", r"support us|donate", r"@[a-z0-9_]+"
]

addon_path = xbmcaddon.Addon().getAddonInfo('path')
for p in [os.path.join(addon_path, 'lib'), os.path.join(addon_path, 'resources', 'lib')]:
    if p not in sys.path: sys.path.append(p)
try:
    import uploader
    xbmc.log("[DeepL_Robot_4] Uploader.py găsit și încărcat din /lib", xbmc.LOGINFO)
except Exception as e:
    uploader = None
    xbmc.log("[DeepL_Robot_4] EROARE Import Uploader: " + str(e), xbmc.LOGERROR)

def log(msg): xbmc.log("[DeepL_Robot_4] {}".format(msg), xbmc.LOGINFO)
def notify(title, message, duration=3500): xbmc.executebuiltin('Notification("{}", "{}", {})'.format(title, message, duration))
def show_error_and_open_settings(sub_addon_id, message):
    if xbmcgui.Dialog().yesno("Eroare DeepL R4", message + "\nVrei să mergi la setări?"):
        xbmc.executebuiltin('Addon.OpenSettings({})'.format(sub_addon_id))

def _parse_time(ts):
    h, m, s_ms = ts.split(":")
    s, ms = s_ms.split(",")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0

def _format_time(seconds):
    ms = int(round((seconds - int(seconds)) * 1000))
    total_sec = int(seconds)
    if ms == 1000: total_sec += 1; ms = 0
    return "{:02d}:{:02d}:{:02d},{:03d}".format(total_sec // 3600, (total_sec % 3600) // 60, total_sec % 60, ms)

def _clean_end_punctuation(text, remove_line1_comma=False):
    lines = text.splitlines()
    if not lines: return text
    if remove_line1_comma and len(lines) == 2:
        lines[0] = re.sub(r",$", "", lines[0]).strip()
    lines[-1] = re.sub(r"(?<!\.)\.$|,$", "", lines[-1]).strip()
    return "\n".join(lines)

def _clean_end_punctuation(text, remove_line1_comma=False):
    lines = text.splitlines()
    if not lines: return text
    if remove_line1_comma and len(lines) == 2:
        lines[0] = re.sub(r"[,，、]$", "", lines[0]).strip()
    lines[-1] = re.sub(r"(?<!\.)[.\。]$|[,，、]$", "", lines[-1]).strip()
    return "\n".join(lines)

def _format_two_lines_smart(text):
    clean = " ".join(text.split())
    if len(clean) <= MAX_CHARS_PER_LINE: return clean, False
    if " " not in clean:
        if len(clean) > MAX_CHARS_PER_LINE * MAX_LINES:
            return clean, True
        mid = len(clean) // 2
        return "{}\n{}".format(clean[:mid].strip(), clean[mid:].strip()), False
    standard_wrap = textwrap.wrap(clean, width=MAX_CHARS_PER_LINE, break_long_words=False)
    if len(standard_wrap) > MAX_LINES: return "\n".join(standard_wrap), True
    mid = len(clean) // 2
    min_split, max_split, best_pos = len(clean) - MAX_CHARS_PER_LINE, MAX_CHARS_PER_LINE, -1
    for pattern in [r'[.?!…。？！]+["”»)]?\s+', r"[,;:，、；：]\s+|\s+[–-]\s+"]:
        for m in re.finditer(pattern, clean):
            pos = m.end() - 1
            if min_split <= pos <= max_split and (best_pos == -1 or abs(pos - mid) < abs(best_pos - mid)):
                best_pos = pos
        if best_pos != -1: break
    if best_pos == -1:
        for m in re.finditer(r"\s+", clean):
            pos = m.start()
            if min_split <= pos <= max_split and (best_pos == -1 or abs(pos - mid) < abs(best_pos - mid)):
                best_pos = pos
    if best_pos != -1:
        return "{}\n{}".format(clean[:best_pos].strip(), clean[best_pos:].strip()), False
    return "\n".join(standard_wrap), False

def _split_in_two_smart(text):
    mid, s_start, s_end, best_split = len(text) // 2, int(len(text) * 0.25), int(len(text) * 0.75), -1
    if " " not in text:
        for m in re.finditer(r'[.?!…。？！,，、；：]', text):
            pos = m.end()
            if s_start <= pos <= s_end and (best_split == -1 or abs(pos - mid) < abs(best_split - mid)):
                best_split = pos
        if best_split == -1:
            best_split = mid
        return (text, "") if best_split <= 0 else (text[:best_split].strip(), text[best_split:].strip())
    for pattern in [r'[.?!…。？！]+["”»)]?\s+', r"[,;:，、；：]\s+|\s+[–-]\s+"]:
        for m in re.finditer(pattern, text):
            pos = m.end() - 1
            if s_start <= pos <= s_end and (best_split == -1 or abs(pos - mid) < abs(best_split - mid)):
                best_split = pos
        if best_split != -1: break
    if best_split == -1:
        l_sp, r_sp = text.rfind(" ", 0, mid), text.find(" ", mid)
        best_split = r_sp if l_sp == -1 else (l_sp if r_sp == -1 or (mid - l_sp) <= (r_sp - mid) else r_sp)
    return (text, "") if best_split <= 0 else (text[:best_split].strip(), text[best_split:].strip())


def _split_recursive_safe(text, max_parts):
    _, too_long = _format_two_lines_smart(text)
    if not too_long or max_parts <= 1: return [text]
    part1, part2 = _split_in_two_smart(text)
    if not part2 or max_parts == 2: return [part1, part2] if part2 else [text]
    _, long1 = _format_two_lines_smart(part1)
    _, long2 = _format_two_lines_smart(part2)
    if long1 and not long2:
        p1a, p1b = _split_in_two_smart(part1)
        return [p1a, p1b, part2] if p1b else [part1, part2]
    if long2 and not long1:
        p2a, p2b = _split_in_two_smart(part2)
        return [part1, p2a, p2b] if p2b else [part1, part2]
    return [part1, part2]

def format_srt_content(srt_text):
    content = srt_text.lstrip("\ufeff").strip()
    if not content: return ""
    raw_subs = []
    for block in re.split(r"\n\s*\n", content):
        lines = block.splitlines()
        if len(lines) < 3 or "-->" not in lines[1]: continue
        start_str, end_str = [t.strip() for t in lines[1].split("-->")]
        raw_txt = _clean_end_punctuation(" ".join(lines[2:]).strip(), False)
        raw_subs.append({"start": _parse_time(start_str), "end": _parse_time(end_str), "text": raw_txt})
    final_subs = []
    for i, sub in enumerate(raw_subs):
        start_sec, end_sec, text = sub["start"], sub["end"], sub["text"]
        max_allowed_end = (raw_subs[i + 1]["start"] - MIN_GAP_SEC) if i + 1 < len(raw_subs) else (end_sec + MAX_EXTENSION)
        ideal_dur, cur_dur = max(MIN_DURATION, len(text) / TARGET_CPS), end_sec - start_sec
        if cur_dur < ideal_dur and max_allowed_end > end_sec:
            end_sec = min(start_sec + ideal_dur, max_allowed_end, end_sec + MAX_EXTENSION)
            cur_dur = end_sec - start_sec
        formatted_txt, is_too_long = _format_two_lines_smart(text)
        if is_too_long:
            allowed_parts = min(3, max(1, int((cur_dur + MIN_GAP_SEC) // (MIN_DURATION + MIN_GAP_SEC))))
            chunks = _split_recursive_safe(text, allowed_parts)
            if len(chunks) > 1:
                total_chars, usable_time = sum(len(c) for c in chunks), cur_dur - (MIN_GAP_SEC * (len(chunks) - 1))
                raw_durs = [max(MIN_DURATION, usable_time * (len(c) / max(1, total_chars))) for c in chunks]
                scale = usable_time / sum(raw_durs)
                cursor = start_sec
                for idx_c, (chunk, c_dur) in enumerate(zip(chunks, [d * scale for d in raw_durs])):
                    chunk_end = end_sec if idx_c == len(chunks) - 1 else cursor + c_dur
                    final_subs.append((cursor, chunk_end, _format_two_lines_smart(chunk)[0]))
                    cursor = chunk_end + MIN_GAP_SEC
            else:
                final_subs.append((start_sec, end_sec, formatted_txt))
        else:
            final_subs.append((start_sec, end_sec, formatted_txt))
    out_blocks = [
        "{}\n{} --> {}\n{}".format(idx, _format_time(st), _format_time(en), _clean_end_punctuation(txt, REMOVE_LINE1_COMMA))
        for idx, (st, en, txt) in enumerate(final_subs, 1)
    ]
    return "\n\n".join(out_blocks) + "\n\n"

def get_sorted_keys(all_keys, blacklist_path, chars_film):
    necesar_minim = int(chars_film * 1.2)
    colectate = []
    suma_totala_liber = 0
    keys_reale = [k.strip() for k in all_keys if k.strip() and k != "cloud_fallback"]
    if keys_reale:
        log("Verificăm {} chei din setări...".format(len(keys_reale)))
        random.shuffle(keys_reale)
        for k in keys_reale:
            url = "https://api-free.deepl.com/v2/usage" if k.endswith(":fx") else "https://api.deepl.com/v2/usage"
            try:
                req = urllib.request.Request(url, headers={"Authorization": "DeepL-Auth-Key {}".format(k)})
                with urllib.request.urlopen(req, timeout=6) as r:
                    data = json.loads(r.read().decode('utf-8'))
                    liber = int(data.get('character_limit', 0)) - int(data.get('character_count', 0))
                    if liber > 500:
                        colectate.append((k, liber))
                        suma_totala_liber += liber
                        log("Sursă din setări: {}... ({} libere)".format(k[:5], liber))
                    if suma_totala_liber >= necesar_minim:
                        log("Total suficient din setări.")
                        return colectate
            except: continue
    if suma_totala_liber < necesar_minim:
        log("Caractere insuficiente în setări. Apelăm la system_core (Koofr)...")
        try:
            import system_core
            cheie_cloud = system_core.get_cloud_key()
            if cheie_cloud:
                url_c = "https://api-free.deepl.com/v2/usage" if cheie_cloud.endswith(":fx") else "https://api.deepl.com/v2/usage"
                req_c = urllib.request.Request(url_c, headers={"Authorization": "DeepL-Auth-Key {}".format(cheie_cloud)})
                with urllib.request.urlopen(req_c, timeout=6) as r_c:
                    d_c = json.loads(r_c.read().decode('utf-8'))
                    lib_c = int(d_c.get('character_limit', 0)) - int(d_c.get('character_count', 0))
                    if lib_c > 1000:
                        colectate.append((cheie_cloud, lib_c))
                        suma_totala_liber += lib_c
                        log("Cheie primită din Cloud și activată!")
        except Exception as e:
            log("Eroare la apelarea Cloud-ului: " + str(e))
    return colectate
def translate_deepl(texts_list, target_lang, api_key):
    if not texts_list: return []
    url = "https://api-free.deepl.com/v2/translate" if api_key.endswith(":fx") else "https://api.deepl.com/v2/translate"
    deepl_api_fix = {"EN": "EN-GB", "PT": "PT-PT", "NO": "NB"}
    trg = deepl_api_fix.get(target_lang.upper(), target_lang.upper())
    payload = {

        "text": texts_list,
        "target_lang": trg,
        "split_sentences": "nonewlines",
        "preserve_formatting": True,
        "formality": "prefer_less",
        "context": "Movie dialogue, informal street talk, use 'tu' not 'dumneavoastra'"
    }
    try:
        body = json.dumps(payload).encode('utf-8')
        headers = {"Authorization": "DeepL-Auth-Key {}".format(api_key), "Content-Type": "application/json"}
        req = urllib.request.Request(url, data=body, headers=headers, method='POST')
        with urllib.request.urlopen(req, timeout=18) as r:
            res_data = json.loads(r.read().decode('utf-8'))
            return [item.get('text', '') for item in res_data.get('translations', [])]
    except Exception as e:
        log("Eroare cheie {}... : {}".format(api_key[:5], str(e)))
        return None
def process_batch_worker(batch, target_lang, keys_valide):
    if not xbmc.Player().isPlaying(): return None, 0
    global STAT_TOTAL_CHARS, STAT_CONSUM_DEEPL, STAT_ECONOMIE
    processed_batch, to_api = [], []
    for idx, (b_id, timing, text) in enumerate(batch):
        clean_text = re.sub(r'\s+', ' ', re.sub(r'<[^>]*>', '', text).strip())
        with keys_lock: STAT_TOTAL_CHARS += len(clean_text)
        if any(re.search(p, clean_text, re.IGNORECASE) for p in AD_PATTERNS):
            with keys_lock: STAT_ECONOMIE += len(clean_text)
            processed_batch.append(""); continue
        core_text = clean_text.lstrip('- ').rstrip(',. ')
        if not core_text: processed_batch.append(""); continue
        if core_text in TRADUCERI_CACHE:
            processed_batch.append(TRADUCERI_CACHE[core_text])
            with keys_lock: STAT_ECONOMIE += len(clean_text)
        else:
            word_only = re.sub(r'[^\w\s]', '', core_text).lower().strip()
            if word_only in STOP_WORDS:
                processed_batch.append(core_text)
                with keys_lock: STAT_ECONOMIE += len(clean_text)
            else:
                processed_batch.append(None); to_api.append(core_text)
                with keys_lock: STAT_CONSUM_DEEPL += len(core_text)
    res_api = []
    if to_api:
        for current_key, _ in keys_valide:
            if not xbmc.Player().isPlaying(): break
            temp_res = translate_deepl(to_api, target_lang, current_key)
            if temp_res and len(temp_res) == len(to_api):
                res_api = temp_res
                for i, trans in enumerate(res_api): TRADUCERI_CACHE[to_api[i]] = trans
                break
            log("Cheia {}... s-a epuizat. Încercăm următoarea...".format(current_key[:5]))
    api_idx, chunk = 0, ""
    for i in range(len(processed_batch)):
        final = processed_batch[i]
        if final is None:
            final = res_api[api_idx] if res_api and api_idx < len(res_api) else ""
            api_idx += 1
        final_curat = " ".join([l.strip().lstrip('- ').strip() for l in str(final).replace('- ', '').splitlines() if l.strip()]) if final else ""
        b_id, timing, _ = batch[i]
        chunk += "{}\n{}\n{}\n\n".format(b_id, timing, final_curat)
    return chunk, 0

def run_translation(sub_addon_id):
    _addon = xbmcaddon.Addon(sub_addon_id)
    profile_path = xbmcvfs.translatePath("special://profile/addon_data/{}/".format(sub_addon_id))
    combined_keys = [_addon.getSetting('api_key_r4_{}'.format(i)).strip() for i in range(1, 6) if _addon.getSetting('api_key_r4_{}'.format(i)).strip()]
    keys_file = os.path.join(profile_path, "keys.txt")
    if xbmcvfs.exists(keys_file):
        try:
            with xbmcvfs.File(keys_file) as f: combined_keys.extend([k.strip() for k in f.read().splitlines() if k.strip()])
        except: pass
    all_keys = list(set(combined_keys)) or ["cloud_fallback"]
    langs = [
        "ro", "en", "es", "fr", "de", "it", "hu", "pt", "ru", "tr",
        "bg", "el", "pl", "cs", "nl", "uk", "sv", "da", "no", "fi",
        "sk", "sl", "lt", "lv", "et", "ar", "zh", "ja", "ko", "he",
        "id", "vi", "th"
    ]

    try: target_lang = langs[_addon.getSettingInt('subs_languages')]
    except: target_lang = "ro"
    _, files = xbmcvfs.listdir(profile_path)
    srt_files = [f for f in files if f.lower().endswith(('.srt', '.ass')) and not f.startswith('DeepL-')]
    if not srt_files: log("Nu am găsit niciun fișier SRT sau ASS în: " + profile_path); return
    orig_name = srt_files[0]
    sub_path = os.path.join(profile_path, orig_name)
    final_name = "DeepL-{}.{}.srt".format(orig_name.rsplit('.', 1)[0], target_lang)
    out_path = os.path.join(profile_path, final_name)
    if uploader:
        try:
            req_c = urllib.request.Request("https://app.koofr.net/dav/Koofr/Subtitrari/{}/{}".format(uploader.get_folder_grup(), urllib.parse.quote(final_name)), method='GET', headers={"Authorization": uploader.koofr_get_auth()})
            with urllib.request.urlopen(req_c, timeout=10) as r:
                if r.getcode() == 200:
                    notify("Cloud", "Găsită în cloud! Descărcăm...", 3000)
                    with xbmcvfs.File(out_path, 'wb') as f_o: f_o.write(r.read())
                    xbmc.Player().setSubtitles(out_path); return
        except: pass
    try:
        with xbmcvfs.File(sub_path) as f: content = f.read()
        if "[Script Info]" in content or "Dialogue:" in content:
            log("[DeepL/Kodi] S-a detectat format avansat .ASS. Se inițiază conversia internă...")
            linii_srt_generate, indice_srt = [], 1
            for linie in content.splitlines():
                if linie.strip().startswith("Dialogue:"):
                    try:
                        parti_meta = linie.split(",", 9)
                        if len(parti_meta) < 10: continue
                        text_ass = re.sub(r'\{[^\}]+\}', '', parti_meta[9].strip()).replace(r'\N', '\n').replace(r'\n', '\n')
                        def fmt_ass(t_str):
                            if t_str.count(":") == 1: t_str = "00:" + t_str
                            elif len(t_str.split(":")) == 1: t_str = "0" + t_str
                            return t_str.replace('.', ',') + "0" if len(t_str.split('.')[-1]) == 2 else t_str.replace('.', ',')
                        linii_srt_generate.append("{}\n{} --> {}\n{}\n\n".format(indice_srt, fmt_ass(parti_meta[1].strip()), fmt_ass(parti_meta[2].strip()), text_ass))
                        indice_srt += 1
                    except: continue
            content = "".join(linii_srt_generate).strip()
        if "WEBVTT" in content or "header" in content.lower() or "&gt;" in content:
            for pat in [r'(?i)WEBVTT\b', r'(?i)header\b', r'(?i).*?opensubtitles.*?\n', r'(?i).*?\.srt.*?\n']: content = re.sub(pat, '', content)
            content = content.replace("&gt;", ">").replace("&lt;", "<")
            content = "\n".join([l.strip().replace('.', ',') if " --> " in l else l.strip() for l in content.split('\n')]).strip()
        for pat, rep in [(r'</?c[^>]*>', ''), (r'\[/?br\]', '\n'), (r'<br\s*/?>', '\n'), (r'\{[^\}]+\}', ''), (r'</?(i|b|u|em|strong|font|span)[^>]*>', ''), (r'\[/?(i|b|u|font|color)[^\]]*\]', '')]:
            content = re.sub(pat, rep, content, flags=re.IGNORECASE)
        blocks_raw = re.findall(r'(\d+)\s*\n((?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3} --> (?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3})[^\n]*\n([\s\S]*?)(?=\n\n|\r?\n\r?\n|$)', content)
        blocks = []
        for b_id, timing, text_block in blocks_raw:
            text_curat = "\n".join([l.strip() for l in text_block.splitlines() if l.strip()])
            p_timp = timing.replace(".", ",").split(" --> ")
            blocks.append((str(b_id), "{} --> {}".format(p_timp[0] if p_timp[0].count(":") == 2 else "00:" + p_timp[0], p_timp[1] if p_timp[1].count(":") == 2 else "00:" + p_timp[1]), text_curat))
        if not blocks:
            vtt_raw = re.findall(r'((?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3} --> (?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3})[^\n]*\n([\s\S]*?)(?=\n\n|\r?\n\r?\n|$)', content)
            for i, (timing, text_block) in enumerate(vtt_raw):
                text_curat = "\n".join([l.strip() for l in text_block.splitlines() if l.strip()])
                p_timp = timing.replace(".", ",").split(" --> ")
                blocks.append((str(i + 1), "{} --> {}".format(p_timp[0] if p_timp[0].count(":") == 2 else "00:" + p_timp[0], p_timp[1] if p_timp[1].count(":") == 2 else "00:" + p_timp[1]), text_curat))
        if not blocks: notify("Eroare", "Format subtitrare invalid!"); return
        chars_estimat = sum(len(re.sub(r'<[^>]*>', '', b[2]).strip()) for b in blocks)
        log("Film curent: ~{} caractere estimate".format(chars_estimat))
        keys_valide = get_sorted_keys(all_keys, os.path.join(profile_path, "blacklist.json"), chars_estimat)
        suma_disponibila = sum(k[1] for k in keys_valide) if keys_valide else 0
        if not keys_valide or suma_disponibila < int(chars_estimat * 1.1):
            show_error_and_open_settings(sub_addon_id, "FALIMENT CARACTERE!\nFilm: ~{}\nDisponibil: {}\nAdaugă chei noi în setări!".format(chars_estimat, suma_disponibila)); return
        notify("DeepL Robot", "Folosim {} surse ({} char)".format(len(keys_valide), suma_disponibila), 4000)
        batches = [blocks[i:i + 50] for i in range(0, len(blocks), 50)]
        final_results, last_write = {}, 0
        workers = max(1, _addon.getSettingInt('max_workers_count_r4') + 1)
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(process_batch_worker, b, target_lang, keys_valide): i for i, b in enumerate(batches)}
            for future in as_completed(futures):
                if not xbmc.Player().isPlaying(): break
                idx = futures[future]
                res_srt, _ = future.result()
                if res_srt:
                    with write_lock:
                        final_results[idx] = res_srt
                        if (time.time() - last_write > 3.0) or (len(final_results) == len(batches)):
                            raw_full_srt = "".join([final_results[i] for i in sorted(final_results.keys())])
                            formatted_full_srt = format_srt_content(raw_full_srt)
                            with xbmcvfs.File(out_path, 'wb') as f_o: f_o.write(bytearray(formatted_full_srt.encode('utf-8-sig')))
                            if xbmc.Player().isPlaying(): xbmc.Player().setSubtitles(out_path)
                            last_write = time.time()
        if len(final_results) == len(batches):
            notify("Succes", "Traducere completă (Multi-Key)!")
            if uploader:
                threading.Thread(target=uploader.upload_now, args=(out_path, final_name)).start()
                log("Upload inițiat pentru: " + final_name)
    except Exception as e:
        log("Eroare Critică Runner: " + str(e))
        notify("Eroare", "Vezi log-ul pentru detalii.")
