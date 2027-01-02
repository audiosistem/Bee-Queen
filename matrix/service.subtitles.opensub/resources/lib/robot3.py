# -*- coding: utf-8 -*-
import xbmc, xbmcgui, xbmcvfs, xbmcaddon
import os, sys, re, json, urllib.parse, urllib.request, urllib.error, html
import time, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

try:
    from . import uploader
except Exception:
    try:
        import uploader
    except Exception:
        uploader = None

API_TIMEOUT = 240
THINKING_LEVEL = "off"
FIRST_BATCH_SIZE = 150       # Primele 150 de linii se traduc instant în 4-5 secunde
NEXT_BATCH_SIZE = 2000        # Rezervă pentru filme foarte lungi (> 2200 linii)

MODEL_PREFERAT = [
    "gemini-helium",
    "gemini-4-hydrogen",
    "gemini-4-helium",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
]
FIRST_BATCH_TIMEOUT = 60     # Timeout scurt pentru primele 150 linii ca să nu te țină pe loc


STOP_WORDS = {
    "ok", "okay", "yeah", "yes", "no", "nah", "yep", "yup", "oh", "ah", "wow",
    "hey", "ha", "haha", "huh", "uh", "um", "mmm", "hmm", "oops", "phew",
    "...", "..", "-", "--"
}

AD_PATTERNS = [
    r"www\.[a-z0-9]+\.[a-z]{2,}", r"https?://[^\s]+", r"subtitles by|translated by",
    r"OpenSubtitles|Subscene", r"support us|donate", r"@[a-z0-9_]+"
]

PAUZA_DUPA_EROARE = 3.0
keys_lock = Lock()
write_lock = Lock()
keys_in_use = set()
DEAD_KEYS = set()

def notify(title, message, icon=xbmcgui.NOTIFICATION_INFO, duration=3000):
    xbmc.executebuiltin('Notification("{}", "{}", "{}", {})'.format(title, message, duration, icon))

def split_smart_long_line(text, max_chars=44):
    if not text or "\n" in text:
        return text

    visible_len = len(re.sub(r'<[^>]+>', '', text))
    if visible_len <= max_chars:
        return text

    match_dialog = re.search(r'\s+-\s*([A-ZĂÎȘȚÂa-zăîșțâ])', text)
    if match_dialog:
        p1, p2 = text[:match_dialog.start()].strip(), text[match_dialog.start():].strip()
        if len(p1) <= max_chars and len(p2) <= max_chars:
            return p1 + "\n" + (p2 if p2.startswith('-') else "- " + p2)

    match_punct = re.search(r'([.!?]+)\s+', text)
    if match_punct:
        p1, p2 = text[:match_punct.end(1)].strip(), text[match_punct.end(1):].strip()
        if len(p1) <= max_chars and len(p2) <= max_chars:
            return p1 + "\n" + p2

    if ',' in text:
        mid = len(text) // 2
        commas = [i for i, c in enumerate(text) if c == ',']
        if commas:
            best_comma = min(commas, key=lambda x: abs(x - mid))
            p1, p2 = text[:best_comma+1].strip(), text[best_comma+1:].strip()
            if len(p1) <= max_chars and len(p2) <= max_chars:
                return p1 + "\n" + p2

    cuvinte_legatura = {'în', 'la', 'pe', 'cu', 'de', 'din', 'un', 'o', 'și', 'sau', 'să', 'nu', 'ce', 'că', 'dar', 'iar', 'îi', 'le', 'ne', 'vă', 'se'}
    mid = len(text) // 2
    best_pos = -1

    for i in range(0, len(text) // 2):
        for pos in [mid + i, mid - i]:
            if 0 < pos < len(text) and text[pos] == ' ':
                cuvant_anterior = text[:pos].split()[-1].lower().strip('.,!?"\'-')
                if cuvant_anterior not in cuvinte_legatura:
                    best_pos = pos
                    break
        if best_pos != -1:
            break

    if best_pos != -1:
        return text[:best_pos].strip() + "\n" + text[best_pos:].strip()

    return text

try:
    from .key import api_keys as backup_keys
except ImportError:
    try:
        import key
        backup_keys = key.api_keys
    except Exception:
        backup_keys = []

def precheck_keys_on_carbon(all_keys):
    valid_keys = []
    dead_info = []
    host = "generativelanguage" + ".googleapis.com"

    def _test_single(idx, key):
        url = "https://" + host + f"/v1beta/models/gemini-4-carbon:generateContent?key={key}"
        payload = json.dumps({
            "contents": [{"parts": [{"text": "hi"}]}],
            "generationConfig": {"maxOutputTokens": 5, "thinkingConfig": {"thinkingLevel": "LOW"}}
        }).encode("utf-8")

        try:
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=6) as resp:
                return idx, key, resp.getcode()
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            if e.code == 400 and ("API_KEY_INVALID" in err_body or "API key not valid" in err_body or "expired" in err_body.lower()):
                return idx, key, 401
            return idx, key, e.code
        except Exception:
            return idx, key, 503

    with ThreadPoolExecutor(max_workers=max(1, len(all_keys))) as ex:
        futures = [ex.submit(_test_single, i + 1, k) for i, k in enumerate(all_keys)]
        for f in as_completed(futures):
            idx, key, code = f.result()
            if code in (400, 401, 403):
                DEAD_KEYS.add(key)
                dead_info.append(f"K{idx} (HTTP {code})")
            else:
                valid_keys.append((idx, key))

    valid_keys.sort(key=lambda x: x[0])
    ordered_valid = [k for _, k in valid_keys]

    if dead_info:
        msg = "Chei moarte: {} ({}/{} invalide)".format(", ".join(dead_info), len(dead_info), len(all_keys))
        xbmc.log("[Gemini] " + msg, xbmc.LOGERROR)
        notify("Chei Gemini Expirate", msg, icon=xbmcgui.NOTIFICATION_ERROR, duration=5000)

    return ordered_valid
def _build_prompt(target_lang, num_texts):
    LANG_NAMES = {
        "ro": "Romanian", "en": "English", "es": "Spanish", "fr": "French",
        "de": "German", "it": "Italian", "hu": "Hungarian", "pt": "Portuguese",
        "ru": "Russian", "tr": "Turkish", "bg": "Bulgarian", "el": "Greek",
        "pl": "Polish", "cs": "Czech", "nl": "Dutch", "uk": "Ukrainian",
        "sv": "Swedish", "da": "Danish", "no": "Norwegian", "fi": "Finnish",
        "sk": "Slovak", "sl": "Slovenian", "lt": "Lithuanian", "lv": "Latvian",
        "et": "Estonian", "ar": "Arabic", "zh": "Chinese (Simplified)",
        "ja": "Japanese", "ko": "Korean", "he": "Hebrew",
        "id": "Indonesian", "vi": "Vietnamese", "th": "Thai"
    }

    LANG_SPECIFIC = {
        'ro': {
            'name': 'Romanian',
            'diacritics': 'Use all Romanian diacritics correctly: ă, â, î, ș, ț.',
            'style': (
                '- Adapt profanity to strong but non-vulgar Romanian expressions.\n'
                '- "marry me" → "căsătorește-te cu mine"\n'
                '- "babe/honey" → "iubire", "dragoste", "iubi"\n'
                '- "baby" → "puiule"\n'
                '- "Oh my God" → "Doamne Dumnezeule"\n'
                '- "my treat" → "fac eu cinste"\n'
                '- Adapt threats stylistically: "Kill them" → "Elimină-i" (not "Ucide-i")\n'
                '- "lakh" = sută de mii, "crore" = zece milioane\n'
                '- "But" (conjunction) → "Dar" — NEVER leave "But" untranslated at sentence start\n'
            ),
        },
        'en': {'name': 'English', 'diacritics': '', 'style': '- Use natural spoken American/British English.\n'}
    }

    full_lang_name = LANG_NAMES.get(target_lang, target_lang.upper())
    lang_info = LANG_SPECIFIC.get(target_lang, {
        'name': full_lang_name,
        'diacritics': f'Use correct {full_lang_name} characters, script, and diacritics.',
        'style': f'- Use natural, modern spoken {full_lang_name}.\n',
    })

    lang_name = lang_info['name']
    diacritics_rule = lang_info.get('diacritics', '')
    style_rules = lang_info.get('style', '')

    return f"""**MISSION:**
You are a world-class expert in video subtitle localization and cultural adaptation.
Translate ALL subtitle texts below into natural, modern, impactful {lang_name}.

**OUTPUT FORMAT (CRITICAL):**
- Return ONLY a valid JSON array of objects. No markdown, no code fences.
- Format strictly as: [{{"index": "ID", "text": "translated text"}}]
- You MUST return exactly {num_texts} items in the array.

**MULTILINGUAL SOURCE HANDLING:**
- The source text may be in ANY language. Identify and translate accurately into {lang_name}.
- If a line contains bilingual duplicates (two languages at the same timestamp), translate the primary dialogue naturally into {lang_name} without duplicating it.
- Preserve the original meaning 100%.

**STYLE AND TONE ({lang_name.upper()}):**
- Sound natural, as if spoken by a talented actor in a contemporary {lang_name} film.
- Use modern, spoken {lang_name} — avoid rigid, literal translations.
- Adapt idioms and expressions to culturally equivalent {lang_name} ones.
- Adapt profanity to strong but appropriate {lang_name} expressions (not literal).
{style_rules}
**FORMATTING RULES (STRICT):**
- Each line must NOT exceed 43 characters.
- If translation exceeds 43 chars, split logically across two lines with \\n.
- Dialogue lines starting with "-" must be followed by space + capital letter.
- NEVER output more than 2 text lines per subtitle block.
- Translate descriptive sound effects in brackets/parentheses naturally into {lang_name} keeping the brackets (e.g., "[sighs]", "[door slams]").
{f'- {diacritics_rule}' if diacritics_rule else ''}
- Final output must be grammatically flawless.

**STRICT 1-TO-1 INDEX PRESERVATION:**
- Do NOT skip, delete, or omit ANY index from the input array.
- Keep proper names, numbers, and music symbols (♪) intact. Never invent unrelated sentences.

**CRITICAL ANTI-SHIFTING RULES:**
- Text from input index X MUST remain in output index X.
- If a single sentence is broken across two indices, translate the broken parts EXACTLY where they are. Do NOT combine them."""

def translate_gemini(texts_dict, target_lang, api_key, model_name, timeout=API_TIMEOUT, thinking_level=THINKING_LEVEL):
    host = "generativelanguage" + ".googleapis.com"
    url = "https://" + host + f"/v1beta/models/{model_name}:generateContent?key={api_key}"
    base_prompt = _build_prompt(target_lang, len(texts_dict))

    LANG_NAMES = {
        "ro": "Romanian", "en": "English", "es": "Spanish", "fr": "French",
        "de": "German", "it": "Italian", "hu": "Hungarian", "pt": "Portuguese",
        "ru": "Russian", "tr": "Turkish", "bg": "Bulgarian", "el": "Greek",
        "pl": "Polish", "cs": "Czech", "nl": "Dutch", "uk": "Ukrainian",
        "sv": "Swedish", "da": "Danish", "no": "Norwegian", "fi": "Finnish",
        "sk": "Slovak", "sl": "Slovenian", "lt": "Lithuanian", "lv": "Latvian",
        "et": "Estonian", "ar": "Arabic", "zh": "Chinese (Simplified)",
        "ja": "Japanese", "ko": "Korean", "he": "Hebrew",
        "id": "Indonesian", "vi": "Vietnamese", "th": "Thai"
    }
    full_lang_name = LANG_NAMES.get(target_lang, target_lang)

    anti_untranslated_rule = (
        "\n\n**TRANSLATION RULE:**\n"
        f"Translate all spoken dialogue and text naturally into {full_lang_name}. "
        "Keep proper names, numbers, and music symbols (♪) intact. "
        "NEVER invent unrelated or nonsensical sentences."
    )
    prompt = base_prompt + anti_untranslated_rule
    json_input = [{"index": str(k), "text": v} for k, v in texts_dict.items()]

    generation_config = {
        "temperature": 0.35,
        "maxOutputTokens": 65536,
        "response_mime_type": "application/json",
        "responseSchema": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "index": {"type": "STRING"},
                    "text": {"type": "STRING"}
                },
                "required": ["index", "text"]
            }
        }
    }

    model_name_l = model_name.lower()
    if "helium" in model_name_l or "hydrogen" in model_name_l or "neon" in model_name_l:
        generation_config["thinkingConfig"] = {"thinkingLevel": "LOW"}
    elif model_name_l.startswith("gemini-3") and thinking_level and str(thinking_level).lower() not in ("off", "none"):
        generation_config["thinkingConfig"] = {"thinkingLevel": str(thinking_level).upper()}

    text_intrare_curat = json.dumps(json_input, ensure_ascii=False)
    text_instructiune_fuzionata = f"{prompt}\n\nDATA TO TRANSLATE (JSON FORMAT):\n{text_intrare_curat}"

    payload = {
        "contents": [{"role": "user", "parts": [{"text": text_instructiune_fuzionata}]}],
        "generationConfig": generation_config,
        "safetySettings": [
            {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_CIVIC_INTEGRITY", "threshold": "BLOCK_NONE"},
        ],
    }

    result_container = {'response': None, 'error': None, 'code': 0}

    def _do_request():
        try:
            body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            req = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json; charset=utf-8'}, method='POST')
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                result_container['response'] = resp.read().decode('utf-8')
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode('utf-8', errors='replace')[:300]
            except Exception:
                err_body = str(e)
            result_container['error'] = err_body
            if e.code == 400 and ("API_KEY_INVALID" in err_body or "API key not valid" in err_body or "expired" in err_body.lower()):
                result_container['code'] = 401
            else:
                result_container['code'] = e.code
        except Exception as e:
            result_container['error'] = "{}: {}".format(type(e).__name__, e)

    req_thread = threading.Thread(target=_do_request, daemon=True)
    req_thread.start()

    while req_thread.is_alive():
        req_thread.join(timeout=1.0)
        if not xbmc.Player().isPlaying():
            return None, -1

    if result_container['code'] > 0:
        xbmc.log("Eroare HTTP {} de la API: {}".format(result_container['code'], result_container['error']), xbmc.LOGERROR)
        return None, result_container['code']

    if not result_container['response']:
        return None, 0

    try:
        res_data = json.loads(result_container['response'])
    except Exception:
        return None, 0

    if 'error' in res_data:
        return None, res_data['error'].get('code', 0)

    candidates = res_data.get('candidates', [])
    if not candidates:
        return None, 0

    first_candidate = candidates[0]
    if first_candidate.get('finishReason') in ('SAFETY', 'PROHIBITED_CONTENT', 'RECITATION'):
        return None, 0

    text_r = None
    try:
        parts = first_candidate.get('content', {}).get('parts', [])
        if isinstance(parts, list):
            for part in parts:
                if 'text' in part and not part.get('thought'):
                    text_r = part['text']
                    break
            if not text_r and len(parts) > 0:
                text_r = parts[-1].get('text', '')
    except Exception:
        return None, 0

    if not text_r:
        return None, 0

    text_r = text_r.strip()
    if text_r.startswith("```"):
        text_r = re.sub(r"^```(?:json)?\n|\n```$", "", text_r).strip()

    text_r = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', text_r)
    text_r = re.sub(r',\s*([\]}])', r'\1', text_r)

    try:
        parsed_array = json.loads(text_r, strict=False)
        return {str(item['index']): str(item['text']) for item in parsed_array if isinstance(item, dict) and 'index' in item and 'text' in item}, 0
    except Exception as e:
        fallback_matches = re.findall(r'["\']?index["\']?\s*:\s*["\'](\d+)["\']\s*,\s*["\']?text["\']?\s*:\s*"((?:[^"\\]|\\.)*)"', text_r)
        if fallback_matches:
            xbmc.log(f"[Gemini] JSON parțial recuperat: {len(fallback_matches)}/{len(texts_dict)} linii salvate.", xbmc.LOGWARNING)
            return {idx: txt.replace('\\n', '\n').replace('\\"', '"') for idx, txt in fallback_matches}, 0
        xbmc.log("JSON Parse Error: {}".format(e), xbmc.LOGERROR)
        return None, -2

def _validate_translation_quality(to_translate, result, target_lang, un_retry, but_retry):
    normalized_result = {str(k): str(v).strip() for k, v in result.items()}
    valid_translations = {}
    failed_ids = []
    has_untranslated = False
    has_but_issue = False

    for b_id, orig_text in to_translate.items():
        b_id_str = str(b_id)

        if b_id_str not in normalized_result:
            failed_ids.append(b_id_str)
            continue

        trans_text = normalized_result[b_id_str]
        if not trans_text and len(orig_text.strip()) > 10:
            xbmc.log(f"[Gemini] [Validare] Text gol la [{b_id_str}]: '{orig_text[:30]}'", xbmc.LOGWARNING)
            failed_ids.append(b_id_str)
            continue

        # Ignorăm parantezele [Paul] și numele proprii cu majusculă (ex. Atreides, Duncan)
        no_brackets = re.sub(r'\[[^\]]*\]', '', orig_text)
        common_words = re.findall(r'\b[a-z]{3,}\b', no_brackets)

        orig_clean = re.sub(r'[^\w\s]', '', orig_text).lower().strip()
        trans_clean = re.sub(r'[^\w\s]', '', trans_text).lower().strip()

        if len(common_words) >= 2 and len(orig_clean) > 10 and orig_clean == trans_clean and un_retry < 2:
            xbmc.log(f"[Gemini] [Validare] Linie netradusă la [{b_id_str}]: '{orig_text[:35]}'", xbmc.LOGWARNING)
            failed_ids.append(b_id_str)
            has_untranslated = True
            continue

        if target_lang == 'ro' and trans_text:
            clean_start = re.sub(r'^[\s\-♪]+', '', trans_text)
            if re.match(r'^But\b', clean_start, re.IGNORECASE) and but_retry < 2:
                xbmc.log(f"[Gemini] [Validare] 'But' rămas în RO la [{b_id_str}]: '{trans_text[:35]}'", xbmc.LOGWARNING)
                failed_ids.append(b_id_str)
                has_but_issue = True
                continue

        valid_translations[b_id_str] = trans_text

    if failed_ids and len(failed_ids) == len(to_translate) and not has_untranslated and not has_but_issue:
        xbmc.log(f"[Gemini] [Validare] Indici lipsă ({len(failed_ids)}): {failed_ids[:5]}", xbmc.LOGWARNING)

    if has_untranslated:
        un_retry += 1
    if has_but_issue:
        but_retry += 1

    return valid_translations, failed_ids, un_retry, but_retry


def process_batch_worker(batch, target_lang, all_keys, timeout_current, models_override=None):
    if not xbmc.Player().isPlaying():
        return None, 0, ""
    to_translate, skipped_lines = {}, {}

    for b_id, timing, text in batch:
        clean_text = re.sub(r'\s+', ' ', re.sub(r'<[^>]*>', '', text)).strip()

        if any(re.search(p, clean_text, re.IGNORECASE) for p in AD_PATTERNS):
            skipped_lines[str(b_id)] = ""
            continue

        if clean_text and re.fullmatch(r'[♪♫\s\-]+', clean_text):
            skipped_lines[str(b_id)] = clean_text
            continue

        word_only = re.sub(r'[^\w\s]', '', clean_text).lower().strip()
        if word_only in STOP_WORDS:
            skipped_lines[str(b_id)] = clean_text
            continue

        to_translate[str(b_id)] = clean_text

    if not to_translate:
        return "".join(f"{b_id}\n{timing}\n{skipped_lines.get(str(b_id), '')}\n\n" for b_id, timing, _ in batch), 1, "Skipped"

    translated_so_far = {}
    pending_to_translate = dict(to_translate)
    untrans_retries, but_retries = 0, 0
    models_list = models_override if models_override is not None else MODEL_PREFERAT

    for model in models_list:

        if not xbmc.Player().isPlaying():
            return None, 0, ""
        tried_keys_indices = set()

        while True:
            if not xbmc.Player().isPlaying():
                break
            current_key, k_idx_real = None, None

            with keys_lock:
                alive_indices = [i for i, k in enumerate(all_keys) if k not in DEAD_KEYS]
                if not alive_indices:
                    xbmc.log("[Gemini] TOATE cheile API sunt invalide (401/403)!", xbmc.LOGERROR)
                    return None, -99, "ALL_KEYS_DEAD"

                if all(i in tried_keys_indices for i in alive_indices):
                    break

                for i in alive_indices:
                    k = all_keys[i]
                    if k not in keys_in_use and i not in tried_keys_indices:
                        current_key = k
                        keys_in_use.add(k)
                        k_idx_real = i + 1
                        break

            if not current_key or k_idx_real is None:
                time.sleep(1.0)
                continue

            try:
                err_code = 0
                for retry_idx in range(2):
                    if not xbmc.Player().isPlaying():
                        return None, 0, ""
                    rezultat, err_code = translate_gemini(pending_to_translate, target_lang, current_key, model, timeout=timeout_current)
                    
                    if rezultat:
                        valid_chunk, failed_ids, untrans_retries, but_retries = _validate_translation_quality(
                            pending_to_translate, rezultat, target_lang, untrans_retries, but_retries
                        )
                        translated_so_far.update(valid_chunk)
                        if not failed_ids:
                            pending_to_translate.clear()
                            break
                        pending_to_translate = {fid: pending_to_translate[fid] for fid in failed_ids}
                        err_code = -2

                    if err_code not in (-1, -2, 503):
                        break
                    if retry_idx == 0:
                        if err_code == -2:
                            xbmc.log(f"[Gemini] Reîncercare pe loc ({len(pending_to_translate)} linii rămase) {model} (K{k_idx_real})...", xbmc.LOGWARNING)
                        time.sleep(2.0)
                        if not xbmc.Player().isPlaying():
                            return None, 0, ""

                if not pending_to_translate:
                    chunk_srt = ""
                    for b_id, timing, orig_text in batch:
                        trad = translated_so_far.get(str(b_id), skipped_lines.get(str(b_id), orig_text))
                        trad = split_smart_long_line(str(trad).strip(), max_chars=44)
                        final_text = "\n".join(l.strip() for l in trad.splitlines() if l.strip())
                        chunk_srt += f"{b_id}\n{timing}\n{final_text}\n\n"
                    return chunk_srt, k_idx_real, f"{model} (K{k_idx_real})"

                if err_code == -1:
                    return None, 0, ""

                if err_code in (401, 403):
                    with keys_lock:
                        already_dead = current_key in DEAD_KEYS
                        DEAD_KEYS.add(current_key)
                        total_moarte, total_chei = len(DEAD_KEYS), len(all_keys)
                    if not already_dead:
                        msg_err = f"Cheia K{k_idx_real} este moartă (HTTP {err_code})! ({total_moarte}/{total_chei} moarte)"
                        xbmc.log("[Gemini] " + msg_err, xbmc.LOGERROR)
                        notify("Cheie Gemini Invalidă", msg_err, icon=xbmcgui.NOTIFICATION_ERROR, duration=4500)
                    tried_keys_indices.add(k_idx_real - 1)
                    continue

                xbmc.log(f"[Gemini] Modelul {model} a eșuat pe K{k_idx_real} (Cod {err_code}). Schimbăm cheia...", xbmc.LOGWARNING)
                tried_keys_indices.add(k_idx_real - 1)
                time.sleep(2.0 if err_code in (429, 503) else 0.5)

            finally:
                if current_key is not None:
                    with keys_lock:
                        keys_in_use.discard(current_key)

        xbmc.log(f"[Gemini] Toate cheile au eșuat pentru {model}. Trecem la următorul model...", xbmc.LOGWARNING)
        time.sleep(1.0)

    return None, 0, ""

def run_translation(sub_addon_id, mode="fast"):
    global MODEL_PREFERAT, FIRST_BATCH_TIMEOUT
    global FIRST_BATCH_SIZE, NEXT_BATCH_SIZE, THINKING_LEVEL
    DEAD_KEYS.clear()

    # Modele rapide pentru primele 150 linii (pornire instantanee pe ecran)
    FAST_START_MODELS = [
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3-flash-preview",
    ]
    # Modele de calitate maximă pentru traducerea completă a întregului film
    FULL_HQ_MODELS = [
        "gemini-4-helium",
        "gemini-4-hydrogen",    
        "gemini-helium",

    ]

    try:
        _addon = xbmcaddon.Addon(sub_addon_id)
    except Exception as e:
        xbmc.log("Nu pot accesa addon {}: {}".format(sub_addon_id, e), xbmc.LOGERROR)
        return

    if _addon.getSetting('robot_activat') != 'true':
        return

    try:
        max_workers_setat = _addon.getSettingInt('max_workers_count') + 1
    except Exception:
        max_workers_setat = 1

    keys_din_setari = [_addon.getSetting('api_key_r3_{}'.format(i)) for i in range(1, 6)]
    all_keys_initial = list(dict.fromkeys([k for k in keys_din_setari if k] + backup_keys))

    if not all_keys_initial:
        if xbmcgui.Dialog().yesno("Eroare Gemini", "Lipsă Chei API! Mergi la setări?"):
            _addon.openSettings()
        return

    total_chei_initiale = len(all_keys_initial)
    all_keys = precheck_keys_on_carbon(all_keys_initial)
    if not all_keys:
        if xbmcgui.Dialog().yesno(
            "Toate Cheile Gemini sunt Moarte",
            "Toate cele {} chei API din setări au expirat sau sunt invalide (400/401/403).\n\nVrei să deschizi setările pentru a introduce chei noi?".format(total_chei_initiale)
        ):
            _addon.openSettings()
        return

    langs = [
        "ro", "en", "es", "fr", "de", "it", "hu", "pt", "ru", "tr",
        "bg", "el", "pl", "cs", "nl", "uk", "sv", "da", "no", "fi",
        "sk", "sl", "lt", "lv", "et", "ar", "zh", "ja", "ko", "he",
        "id", "vi", "th"
    ]
    try:
        target_lang = langs[_addon.getSettingInt('subs_languages')]
    except Exception:
        target_lang = "ro"

    profile_path = xbmcvfs.translatePath('special://profile/addon_data/{}/'.format(sub_addon_id))
    _, files = xbmcvfs.listdir(profile_path)

    srt_files = [f for f in files if f.lower().endswith(('.srt', '.ass')) and not (f.startswith('Google-') or f.startswith('Gemini-') or f.startswith('Lingva-') or f.startswith('DeepL-'))]
    if not srt_files:
        return

    orig_full_name = srt_files[0]
    sub_path = os.path.join(profile_path, orig_full_name)
    base_name = orig_full_name.rsplit('.', 1)[0]
    final_name = "Gemini-{}.{}.srt".format(base_name, target_lang)
    output_path = os.path.join(profile_path, final_name)

    if uploader:
        cale_cloud = uploader.get_folder_grup()
        auth = uploader.koofr_get_auth()
        remote_url = "https://app.koofr.net/dav/Koofr/Subtitrari/{}/{}".format(cale_cloud, urllib.parse.quote(final_name))
        try:
            req_c = urllib.request.Request(remote_url, method='GET', headers={"Authorization": auth})
            with urllib.request.urlopen(req_c, timeout=10) as r:
                if r.getcode() == 200:
                    notify("Cloud", "Subtitrare găsită! Descărcăm...", duration=2000)
                    with xbmcvfs.File(output_path, 'wb') as f_o:
                        f_o.write(r.read())
                    xbmc.Player().setSubtitles(output_path)
                    return
        except Exception:
            pass

    try:
        with xbmcvfs.File(sub_path, 'rb') as f:
            raw_content = f.read()

        if isinstance(raw_content, bytes):
            try:
                content = raw_content.decode('utf-8')
            except Exception:
                content = raw_content.decode('latin-1', errors='ignore')
        else:
            content = str(raw_content)

        # CONVERSIE AUTOMATĂ DIN .ASS ÎN .SRT
        if "[Script Info]" in content or "Dialogue:" in content:
            linii_ass = content.splitlines()
            linii_srt_generate = []
            indice_srt = 1
            for linie in linii_ass:
                if linie.strip().startswith("Dialogue:"):
                    try:
                        parti_meta = linie.split(",", 9)
                        if len(parti_meta) < 10:
                            continue
                        start_time = parti_meta[1].strip()
                        end_time = parti_meta[2].strip()
                        text_ass = parti_meta[9].strip()

                        text_ass = re.sub(r'\{[^\}]+\}', '', text_ass)
                        text_ass = text_ass.replace(r'\N', '\n').replace(r'\n', '\n')

                        def format_ass_time_to_srt(t_str):
                            if t_str.count(":") == 1:
                                t_str = f"00:{t_str}"
                            elif len(t_str.split(":")) == 1:
                                t_str = f"0{t_str}"
                            return t_str.replace('.', ',') + "0" if len(t_str.split('.')[-1]) == 2 else t_str.replace('.', ',')

                        srt_start = format_ass_time_to_srt(start_time)
                        srt_end = format_ass_time_to_srt(end_time)
                        linii_srt_generate.append(f"{indice_srt}\n{srt_start} --> {srt_end}\n{text_ass}\n\n")
                        indice_srt += 1
                    except Exception:
                        continue
            content = "".join(linii_srt_generate).strip()

        # PRE-CURĂȚARE HIBRID VTT/SRT
        if "WEBVTT" in content or "header" in content.lower() or "&gt;" in content:
            content = re.sub(r'(?i)WEBVTT\b', '', content)
            content = re.sub(r'(?i)header\b', '', content)
            content = re.sub(r'(?i).*?opensubtitles.*?\n', '', content)
            content = re.sub(r'(?i).*?\.srt.*?\n', '', content)
            content = content.replace("&gt;", ">").replace("&lt;", "<")

            linii_brute = content.split('\n')
            linii_ajustate = []
            for linie in linii_brute:
                lin_curata = linie.strip()
                if " --> " in lin_curata:
                    lin_curata = lin_curata.replace('.', ',')
                linii_ajustate.append(lin_curata)
            content = "\n".join(linii_ajustate).strip()

        content = re.sub(r'</?c[^>]*>', '', content, flags=re.IGNORECASE)
        content = re.sub(r'\[/?br\]', '\n', content, flags=re.IGNORECASE)
        content = re.sub(r'<br\s*/?>', '\n', content, flags=re.IGNORECASE)
        content = re.sub(r'\{[^\}]+\}', '', content)
        content = re.sub(r'</?(i|b|u|em|strong|font|span)[^>]*>', '', content, flags=re.IGNORECASE)
        content = re.sub(r'\[/?(i|b|u|font|color)[^\]]*\]', '', content, flags=re.IGNORECASE)

        blocks_raw = re.findall(
            r'(\d+)\s*\n((?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3} --> (?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3})[^\n]*\n([\s\S]*?)(?=\n\n|\r?\n\r?\n|$)',
            content
        )

        blocks = []
        for b_id, timing, text_block in blocks_raw:
            text_curat = "\n".join([l.strip() for l in text_block.splitlines() if l.strip()])
            parti_timp = timing.replace(".", ",").split(" --> ")
            timp_stanga = parti_timp[0] if parti_timp[0].count(":") == 2 else f"00:{parti_timp[0]}"
            timp_dreapta = parti_timp[1] if parti_timp[1].count(":") == 2 else f"00:{parti_timp[1]}"
            blocks.append((str(b_id), f"{timp_stanga} --> {timp_dreapta}", text_curat))

        if not blocks:
            vtt_raw = re.findall(
                r'((?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3} --> (?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3})[^\n]*\n([\s\S]*?)(?=\n\n|\r?\n\r?\n|$)',
                content
            )
            for i, (timing, text_block) in enumerate(vtt_raw):
                text_curat = "\n".join([l.strip() for l in text_block.splitlines() if l.strip()])
                parti_timp = timing.replace(".", ",").split(" --> ")
                timp_stanga = parti_timp[0] if parti_timp[0].count(":") == 2 else f"00:{parti_timp[0]}"
                timp_dreapta = parti_timp[1] if parti_timp[1].count(":") == 2 else f"00:{parti_timp[1]}"
                blocks.append((str(i + 1), f"{timp_stanga} --> {timp_dreapta}", text_curat))

        # CURĂȚARE AUTOMATĂ DUBLURI BILINGVE
        curatate = []
        for b_id, timing, text_curat in blocks:
            if curatate and curatate[-1][1] == timing:
                prev_text = curatate[-1][2]
                prev_latin = bool(re.search(r'[a-zA-Z]', prev_text))
                curr_latin = bool(re.search(r'[a-zA-Z]', text_curat))
                if not prev_latin and curr_latin:
                    curatate[-1] = (curatate[-1][0], timing, text_curat)
                continue
            curatate.append((str(len(curatate) + 1), timing, text_curat))
        blocks = curatate

        total_lines = len(blocks)
        if total_lines == 0:
            return

        # ========================================================================
        # ⚡ ETAPA 1: Traducere ULTRA-RAPIDĂ pentru primele 150 de linii
        # ========================================================================
        MODEL_PREFERAT = list(FAST_START_MODELS)
        first_chunk = blocks[:FIRST_BATCH_SIZE]
        notify("Gemini Rapid", "Traduc primele {} linii pentru pornire instant...".format(len(first_chunk)), duration=2500)

        res_fast, k_fast, mod_fast = process_batch_worker(first_chunk, target_lang, all_keys, 45)
        if res_fast and xbmc.Player().isPlaying():
            with xbmcvfs.File(output_path, 'wb') as f_out:
                f_out.write(res_fast.encode('utf-8'))
            xbmc.Player().setSubtitles(output_path)
            notify("⚡ Start Rapid", "Primele {} linii gata ({})! Se traduce tot filmul HQ...".format(
                len(first_chunk), mod_fast.split(' ')[0]
            ), duration=3000)
        elif k_fast == -99 or len(DEAD_KEYS) >= len(all_keys):
            if xbmcgui.Dialog().yesno(
                "Toate Cheile Gemini sunt Moarte",
                "Toate cele {} chei API au dat eroare (400/401/403).\n\nDeschizi setările pentru chei noi?".format(total_chei_initiale)
            ):
                _addon.openSettings()
            return

        if not xbmc.Player().isPlaying():
            return

        # ========================================================================
        # 🏆 ETAPA 2: Traducere COMPLETĂ HQ (de la linia 1 la final) + Watchdog 5 min
        # ========================================================================
        MODEL_PREFERAT = list(FULL_HQ_MODELS) + list(FAST_START_MODELS)
        full_hq_done = threading.Event()

        def _watchdog_extindere_5min():
            if not res_fast:
                return
            accumulated_srt = res_fast
            current_offset = FIRST_BATCH_SIZE

            while current_offset < total_lines and xbmc.Player().isPlaying():
                # Așteaptă 5 minute (300s); dacă Etapa 2 termină oricând în acest timp, iese instant
                if full_hq_done.wait(timeout=300):
                    return
                if not xbmc.Player().isPlaying():
                    return

                next_chunk = blocks[current_offset : current_offset + 150]
                if not next_chunk:
                    return

                xbmc.log(
                    "[Gemini] ⏱️ HQ încă lucrează -> traduc rapid liniile {}-{}...".format(
                        current_offset + 1, current_offset + len(next_chunk)
                    ),
                    xbmc.LOGINFO
                )
                res_next, _, mod_next = process_batch_worker(
                    next_chunk, target_lang, all_keys, 45, models_override=list(FAST_START_MODELS)
                )
                if res_next and not full_hq_done.is_set() and xbmc.Player().isPlaying():
                    accumulated_srt += res_next
                    current_offset += len(next_chunk)
                    with write_lock:
                        if not full_hq_done.is_set():
                            with xbmcvfs.File(output_path, 'wb') as f_out:
                                f_out.write(accumulated_srt.encode('utf-8'))
                            xbmc.Player().setSubtitles(output_path)
                            notify(
                                "⚡ Extindere Rapidă (+{})".format(len(next_chunk)),
                                "Acoperit până la linia {} ({})...".format(
                                    current_offset, mod_next.split(' ')[0]
                                ),
                                duration=3500
                            )
                else:
                    break

        if total_lines > FIRST_BATCH_SIZE and res_fast:
            threading.Thread(target=_watchdog_extindere_5min, daemon=True).start()

        # Până la 2200 linii = 1 singur calup; peste 2200 linii = bucăți de câte 2000 linii
        hq_batches = [blocks] if total_lines <= 2200 else [blocks[i:i + 2000] for i in range(0, total_lines, 2000)]
        final_results = {}
        modele_folosite = set()
        notificat_fallback_rapid = False

        try:
            with ThreadPoolExecutor(max_workers=max_workers_setat) as executor:
                futures = {
                    executor.submit(process_batch_worker, b, target_lang, all_keys, API_TIMEOUT): idx
                    for idx, b in enumerate(hq_batches)
                }

                for future in as_completed(futures):
                    if not xbmc.Player().isPlaying():
                        break
                    idx = futures[future]
                    res_srt, k_num, model_name = future.result()

                    if res_srt:
                        with write_lock:
                            final_results[idx] = res_srt
                            if model_name:
                                modele_folosite.add(model_name)

                            nume_model_curat = model_name.split(' ')[0] if model_name else ""
                            if nume_model_curat in FAST_START_MODELS and not notificat_fallback_rapid and xbmc.Player().isPlaying():
                                notificat_fallback_rapid = True
                                notify(
                                    "Gemini Fallback Rapid",
                                    "Helium & Hydrogen au eșuat. Tradus cu {}!".format(nume_model_curat),
                                    duration=4500
                                )
                    else:
                        if k_num == -99 or len(DEAD_KEYS) >= len(all_keys):
                            for f_rem in futures:
                                f_rem.cancel()
                            if xbmcgui.Dialog().yesno(
                                "Toate Cheile Gemini sunt Moarte",
                                "Toate cele {} chei API au expirat.\n\nDeschizi setările?".format(total_chei_initiale)
                            ):
                                _addon.openSettings()
                            return
                        break

            if not xbmc.Player().isPlaying():
                return

            # Dacă Etapa 2 a reușit complet, oprim watchdog-ul și RESCRIEM tot fișierul HQ
            if len(final_results) == len(hq_batches):
                full_hq_done.set()
                full_hq_srt = "".join([final_results[i] for i in sorted(final_results.keys())])
                with write_lock:
                    with xbmcvfs.File(output_path, 'wb') as f_out:
                        f_out.write(full_hq_srt.encode('utf-8'))

                    if xbmc.Player().isPlaying():
                        xbmc.Player().setSubtitles(output_path)

                statistici_text = ", ".join(sorted(modele_folosite))
                nr_moarte = len(DEAD_KEYS)
                info_moarte = " | ⚠️ {} chei moarte".format(nr_moarte) if nr_moarte > 0 else ""

                notify("🏆 Subtitrare HQ Completă", "Rescrisă cu: {}{}".format(statistici_text, info_moarte), duration=6000)
                xbmc.log("🏆 Subtitrare HQ Completă (rescrisă): {}{}".format(statistici_text, info_moarte), xbmc.LOGINFO)

                # Urcăm pe Koofr DOAR varianta finală de calitate maximă!
                if uploader:
                    threading.Thread(target=uploader.upload_now, args=(output_path, final_name), daemon=True).start()
            else:
                xbmc.log("[Gemini] Etapa 2 HQ nu s-a finalizat complet; rămâne activă subtitrarea rapidă inițială.", xbmc.LOGWARNING)
        finally:
            full_hq_done.set()

    except Exception as e:
        xbmc.log("Eroare Critica Robot Gemini: " + str(e), xbmc.LOGERROR)
