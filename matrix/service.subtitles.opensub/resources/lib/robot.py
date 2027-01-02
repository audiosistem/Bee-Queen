import xbmc, xbmcgui, xbmcvfs, xbmcaddon
import os, sys, re, json, urllib.parse, urllib.request, html, threading, time, math, textwrap

try:
    from . import uploader
except:
    try: import uploader
    except: uploader = None

try:
    from .key import api_keys as backup_keys
except ImportError:
    try:
        import key
        backup_keys = key.api_keys
    except:
        try:
            from .key import api_key as b_key
            backup_keys = [b_key]
        except:
            backup_keys = []

# --- CONFIGURARE TV BOX (46 CARACTERE, MAX 2 RÂNDURI) ---
MAX_CHARS_PER_LINE = 46
MAX_LINES = 2
TARGET_CPS = 17.5
MIN_GAP_SEC = 0.080
MIN_DURATION = 1.4
MAX_EXTENSION = 2.5
REMOVE_LINE1_COMMA = False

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

def translate_batch(texts, target_lang, api_key):
    """Logica originala Google Translate V2."""
    try:
        base_url = "https://translation.googleapis.com/language/translate/v2?key=" + api_key
        google_trg = "zh-CN" if target_lang == "zh" else target_lang
        payload = {'q': texts, 'target': google_trg, 'format': 'text'}
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        headers = {'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0'}
        req = urllib.request.Request(base_url, data=body, headers=headers, method='POST')
        with urllib.request.urlopen(req, timeout=15) as r:
            res_data = json.loads(r.read().decode('utf-8'))
            return [html.unescape(t['translatedText']) for t in res_data['data']['translations']]
    except urllib.error.HTTPError:
        return "ERROR_KEY"
    except:
        return None

def run_translation(sub_addon_id):
  _addon = xbmcaddon.Addon(sub_addon_id)
  if _addon.getSetting("robot_activat") != "true":
    return
  all_keys = []
  for i in range(1, 6):
    kn = _addon.getSetting("api_key_r1_%d" % i)
    if kn and kn not in all_keys:
      all_keys.append(kn)
  for k in backup_keys:
    if k and k not in all_keys:
      all_keys.append(k)
  if not all_keys:
    if xbmcgui.Dialog().yesno("Eroare", "Lipsa Chei API! Deschizi setarile?"):
      _addon.openSettings()
    return
  langs = [
      "ro", "en", "es", "fr", "de", "it", "hu", "pt", "ru", "tr",
      "bg", "el", "pl", "cs", "nl", "uk", "sv", "da", "no", "fi",
      "sk", "sl", "lt", "lv", "et", "ar", "zh", "ja", "ko", "he",
      "id", "vi", "th"
  ]
  try:
    target_lang = langs[_addon.getSettingInt("subs_languages")]
  except:
    target_lang = "ro"
  profile_path = xbmcvfs.translatePath(
      "special://profile/addon_data/%s/" % sub_addon_id
  )
  _, files = xbmcvfs.listdir(profile_path)
  srt_files = [
      f
      for f in files
      if f.lower().endswith((".srt", ".ass"))
      and not (
          f.startswith("Google-")
          or f.startswith("Gemini-")
          or f.startswith("Lingva-")
          or f.startswith("DeepL-")
      )
  ]

  if not srt_files:
    return
  orig_full_name = srt_files[0]
  sub_path = os.path.join(profile_path, orig_full_name)
  base_name = orig_full_name.rsplit(".", 1)[0]
  final_name = "Google-{}.{}.srt".format(base_name, target_lang)
  output_path = os.path.join(profile_path, final_name)
  if uploader:
    cale_cloud = uploader.get_folder_grup()
    auth = uploader.koofr_get_auth()
    remote_url = "https://app.koofr.net/dav/Koofr/Subtitrari/{}/{}".format(
        cale_cloud, urllib.parse.quote(final_name)
    )
    try:
      req_c = urllib.request.Request(
          remote_url, method="GET", headers={"Authorization": auth}
      )
      with urllib.request.urlopen(req_c, timeout=10) as r:
        if r.getcode() == 200:
          xbmc.executebuiltin(
              'Notification("Cloud", "Subtitrare găsită!", 2000)'
          )
          with xbmcvfs.File(output_path, "wb") as f_o:
            f_o.write(r.read())
          xbmc.Player().setSubtitles(output_path)
          return
    except:
      pass
  try:
    f = xbmcvfs.File(sub_path)
    content = f.read()
    f.close()

    # CONVERSIE INTERNĂ DIN .ASS ÎN .SRT
    if "[Script Info]" in content or "Dialogue:" in content:
      xbmc.log("[Google/Kodi] Conversie internă .ASS în .SRT...", xbmc.LOGINFO)
      linii_srt_generate, indice_srt = [], 1
      for linie in content.splitlines():
        if linie.strip().startswith("Dialogue:"):
          try:
            parti_meta = linie.split(",", 9)
            if len(parti_meta) < 10:
              continue
            text_ass = (
                re.sub(r"\{[^\}]+\}", "", parti_meta[9].strip())
                .replace(r"\N", "\n")
                .replace(r"\n", "\n")
            )

            def fmt_ass(t_str):
              if t_str.count(":") == 1:
                t_str = "00:" + t_str
              elif len(t_str.split(":")) == 1:
                t_str = "0" + t_str
              return (
                  t_str.replace(".", ",") + "0"
                  if len(t_str.split(".")[-1]) == 2
                  else t_str.replace(".", ",")
              )

            linii_srt_generate.append(
                "{}\n{} --> {}\n{}\n\n".format(
                    indice_srt,
                    fmt_ass(parti_meta[1].strip()),
                    fmt_ass(parti_meta[2].strip()),
                    text_ass,
                )
            )
            indice_srt += 1
          except:
            continue
      content = "".join(linii_srt_generate).strip()

    # PRE-CURĂȚARE HIBRID WEBVTT / SRT ȘI TAG-URI
    if "WEBVTT" in content or "header" in content.lower() or "&gt;" in content:
      for pat in [
          r"(?i)WEBVTT\b",
          r"(?i)header\b",
          r"(?i).*?opensubtitles.*?\n",
          r"(?i).*?\.srt.*?\n",
      ]:
        content = re.sub(pat, "", content)
      content = content.replace("&gt;", ">").replace("&lt;", "<")
      content = "\n".join([
          l.strip().replace(".", ",") if " --> " in l else l.strip()
          for l in content.split("\n")
      ]).strip()

    for pat, rep in [
        (r"</?c[^>]*>", ""),
        (r"\[/?br\]", "\n"),
        (r"<br\s*/?>", "\n"),
        (r"\{[^\}]+\}", ""),
        (r"</?(i|b|u|em|strong|font|span)[^>]*>", ""),
        (r"\[/?(i|b|u|font|color)[^\]]*\]", ""),
    ]:
      content = re.sub(pat, rep, content, flags=re.IGNORECASE)

    # PARSARE UNIVERSALĂ ÎN BLOCURI (SRT + WEBVTT)
    blocks_raw = re.findall(
        r"(\d+)\s*\n((?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3} -->"
        r" (?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3})[^\n]*\n([\s\S]*?)(?=\n\n|\r?\n\r?\n|$)",
        content,
    )
    if not blocks_raw:
      vtt_raw = re.findall(
          r"((?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3} -->"
          r" (?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3})[^\n]*\n([\s\S]*?)(?=\n\n|\r?\n\r?\n|$)",
          content,
      )
      blocks_raw = [(str(i + 1), t, b) for i, (t, b) in enumerate(vtt_raw)]

    blocks = []
    for b_id, timing, text_block in blocks_raw:
      text_curat = "\n".join(
          [l.strip() for l in text_block.splitlines() if l.strip()]
      )
      parti_timp = timing.replace(".", ",").split(" --> ")
      timp_stanga = (
          parti_timp[0]
          if parti_timp[0].count(":") == 2
          else "00:" + parti_timp[0]
      )
      timp_dreapta = (
          parti_timp[1]
          if parti_timp[1].count(":") == 2
          else "00:" + parti_timp[1]
      )
      blocks.append(
          (str(b_id), "{} --> {}".format(timp_stanga, timp_dreapta), text_curat)
      )

    total = len(blocks)
    translated_srt, batch_size, current_key_idx = "", 80, 0
    xbmc.executebuiltin(
        'Notification("Google", "Linii: 0/{}", 1500)'.format(total)
    )
    for i in range(0, total, batch_size):
      if not xbmc.Player().isPlaying():
        return
      batch = blocks[i : i + batch_size]
      original_texts = [
          " ".join(re.sub(r"<[^>]*>", "", b[2]).split()) for b in batch
      ]
      translations = None
      while current_key_idx < len(all_keys):
        res = translate_batch(
            original_texts, target_lang, all_keys[current_key_idx]
        )
        if res == "ERROR_KEY":
          current_key_idx += 1
          continue
        if res:
          translations = res
          break
        else:
          break
      if not translations:
        if xbmcgui.Dialog().yesno(
            "Eroare", "Toate cheile au esuat! Mergi la setari?"
        ):
          _addon.openSettings()
        return
      for j, (idx, timing, _) in enumerate(batch):
        t_text = (
            " ".join(str(translations[j]).split())
            if j < len(translations)
            else original_texts[j]
        )
        translated_srt += "{}\n{}\n{}\n\n".format(idx, timing, t_text)
      formatted_srt = format_srt_content(translated_srt)
      with xbmcvfs.File(output_path, "wb") as f_w:
        f_w.write(bytearray(formatted_srt.encode("utf-8-sig")))
      if xbmc.Player().isPlaying():
        xbmc.Player().setSubtitles(output_path)
      xbmc.executebuiltin(
          'Notification("Google", "Linii: {}/{}", 1000)'.format(
              min(i + batch_size, total), total
          )
      )
    if xbmc.Player().isPlaying() and uploader:
      threading.Thread(
          target=uploader.upload_now, args=(output_path, final_name)
      ).start()
  except Exception as e:
    xbmc.log("Eroare Robot Google: " + str(e), xbmc.LOGERROR)
