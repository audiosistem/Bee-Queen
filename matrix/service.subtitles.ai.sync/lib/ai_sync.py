import os
import re
import json
import time
import zlib
import struct
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
import requests
import xbmc
import xbmcvfs
import xbmcaddon
import xbmcgui

RAZA_FEREASTRA_SEC = 45.0

def _fmt_time(sec):
    sec = max(0.0, float(sec))
    h, m, s = int(sec // 3600), int((sec % 3600) // 60), int(sec % 60)
    ms = min(999, int(round((sec - int(sec)) * 1000)))
    return "{0:02d}:{1:02d}:{2:02d},{3:03d}".format(h, m, s, ms)

def parse_srt_text(txt):
    txt = txt.replace("\r\n", "\n").replace("\r", "\n").strip()
    blocks = re.split(r"\n\s*\n", txt)
    entries = []
    time_re = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})")
    for b in blocks:
        lines = [ln.strip() for ln in b.split("\n") if ln.strip()]
        if len(lines) < 2:
            continue
        m = time_re.search(lines[0]) or time_re.search(lines[1])
        if not m:
            continue
        idx_t = 0 if time_re.search(lines[0]) else 1
        text = "\n".join(lines[idx_t + 1:]).strip()
        if not text:
            continue
        h1, m1, s1, ms1, h2, m2, s2, ms2 = map(int, m.groups())
        start = h1 * 3600 + m1 * 60 + s1 + ms1 / 1000.0
        end = h2 * 3600 + m2 * 60 + s2 + ms2 / 1000.0
        entries.append({"idx": len(entries) + 1, "start": start, "end": max(end, start + 0.4), "text": text})
    return entries

import gzip

def _find_latest_temp_subtitle():
    temp_dir = xbmcvfs.translatePath("special://temp/")
    if not os.path.isdir(temp_dir):
        return ""
    candidates = []
    for fn in os.listdir(temp_dir):
        if fn.lower().endswith((".srt", ".vtt", ".ass", ".ssa")) and ".ai.sync." not in fn.lower():
            full_p = os.path.join(temp_dir, fn)
            candidates.append((os.path.getmtime(full_p), full_p))
    if candidates:
        candidates.sort(reverse=True)
        return candidates[0][1]
    return ""

def read_active_subtitle(sub_path):
    xbmc.log("AI Sync: Citesc subtitrarea din: " + repr(sub_path), xbmc.LOGWARNING)
    raw = b""

    if sub_path.startswith(("http://", "https://")):
        try:
            r = requests.get(sub_path, timeout=15)
            r.raise_for_status()
            raw = r.content
        except Exception as e:
            xbmc.log("AI Sync HTTP sub error: " + repr(e), xbmc.LOGWARNING)
    else:
        real_p = xbmcvfs.translatePath(sub_path)
        if os.path.exists(real_p) and os.path.isfile(real_p):
            with open(real_p, "rb") as f:
                raw = f.read()
        else:
            try:
                vf = xbmcvfs.File(sub_path, "rb")
                raw = bytes(vf.readBytes())
                vf.close()
            except Exception:
                raw = b""

        # Fallback: daca Kodi a returnat doar numele limbii (ex. 'Romanian'), cautam ultimul SRT din special://temp/
        if not raw:
            fallback_p = _find_latest_temp_subtitle()
            if fallback_p:
                xbmc.log("AI Sync: Folosesc fallback temp: " + repr(fallback_p), xbmc.LOGWARNING)
                with open(fallback_p, "rb") as f:
                    raw = f.read()

    if not raw:
        xbmc.log("AI Sync: Nu s-au putut citi octeti pentru: " + repr(sub_path), xbmc.LOGWARNING)
        return []

    if raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)
        except Exception:
            pass

    decoded = ""
    for enc in ("utf-8-sig", "utf-8", "cp1250", "latin-1"):
        try:
            decoded = raw.decode(enc)
            break
        except Exception:
            continue
    if not decoded:
        decoded = raw.decode("utf-8", errors="ignore")

    entries = parse_srt_text(decoded)
    if len(entries) < 8:
        entries = _parse_ass_or_vtt_text(decoded)

    xbmc.log("AI Sync: Replici parsate = " + str(len(entries)), xbmc.LOGWARNING)
    return entries


def _extract_invariant_keywords(text):
    clean = re.sub(r"<[^>]+>", "", text).strip()
    keywords = set()

    for num in re.findall(r"\b\d{2,}\b", clean):
        keywords.add(num)

    for acr in re.findall(r"\b[A-Z]{3,6}\b", clean):
        keywords.add(acr.lower())

    for sent in re.split(r"[.!?\n—\-]+", clean):
        words = re.findall(r"\b[A-ZĂÂÎȘȚ][a-zăâîșțA-ZĂÂÎȘȚ\-]{2,}\b", sent.strip())
        for w in words[1:]:
            base_w = w.split("-")[0].lower()
            if len(base_w) >= 3:
                keywords.add(base_w)

    return list(keywords)

def _select_fallback_anchors(entries, from_sec=0.0, num_anchors=10):
    valid_indices = [i for i, e in enumerate(entries) if e["start"] >= from_sec and i + 3 < len(entries)]
    if len(valid_indices) < 8:
        return []

    step = len(valid_indices) / float(num_anchors)
    anchors = []

    for b in range(num_anchors):
        b_start = int(b * step)
        b_end = max(b_start + 1, int((b + 1) * step))
        best_i = -1
        best_score = -1.0

        for idx_pos in range(b_start, min(b_end, len(valid_indices))):
            i = valid_indices[idx_pos]
            gaps = [entries[i + k + 1]["start"] - entries[i + k]["start"] for k in range(3)]
            durs = [entries[i + k]["end"] - entries[i + k]["start"] for k in range(4)]
            if max(gaps) > 25.0 or min(gaps) < 0.3:
                continue
            kws = _extract_invariant_keywords(entries[i]["text"])
            rhythm_var = (max(gaps) - min(gaps)) + (max(durs) - min(durs))
            score = rhythm_var + (len(kws) * 6.0)
            if score > best_score:
                best_score = score
                best_i = i

        if best_i != -1:
            anchors.append({
                "idx": entries[best_i]["idx"],
                "start_ro": entries[best_i]["start"],
                "keywords": _extract_invariant_keywords(entries[best_i]["text"]),
                "is_fallback": True
            })

    return anchors

def get_anchors_smart(entries, addon, from_sec=0.0, target_lang_hint="en"):
    gemini_key = ""
    try:
        gemini_key = addon.getSetting("gemini_api_key").strip()
    except Exception:
        pass

    sub_entries = [e for e in entries if e["start"] >= from_sec]
    if len(sub_entries) < 8:
        return [], "NONE"

    if gemini_key:
        try:
            compact_lines = []
            for item in sub_entries:
                clean = re.sub(r"<[^>]+>", "", item["text"]).replace("\n", " ").strip()
                if clean and not clean.isupper() and len(clean) >= 12:
                    compact_lines.append("{0}|{1}|{2}".format(item["idx"], round(item["start"], 2), clean))

            if len(compact_lines) > 850:
                step = len(compact_lines) / 850.0
                compact_lines = [compact_lines[int(i * step)] for i in range(850)]

            lang_desc = "English" if target_lang_hint.lower() in ("en", "eng", "und", "unk", "") else "'{0}' (and English)".format(target_lang_hint)
            prompt = (
                "You are a subtitle synchronization expert. You receive movie dialogue lines in any source language ('index|second|text').\n"
                "Select EXACTLY 10 LONG AND DISTINCTIVE SPOKEN lines by actors (minimum 4 words each), distributed evenly across the dialogue.\n"
                "RULES:\n"
                "1. Pick lines with proper nouns (characters, places) or very specific actions.\n"
                "2. Translate each line naturally into {0} ('translation') and list meaningful keywords ('keywords', min 3 chars, lowercase).\n"
                "Respond STRICTLY with a valid JSON array:\n"
                '[{{"idx": 84, "start_ro": 825.12, "translation": "I pitched my tent right next to yours.", "keywords": ["pitched", "tent", "right", "next", "yours"]}}]'
            ).format(lang_desc)

            host = "generativelanguage." + "googleapis.com"
            payload = {
                "contents": [{"parts": [{"text": "{0}\n\nDIALOGUE:\n{1}".format(prompt, "\n".join(compact_lines))}]}],
                "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}
            }
            for model_name in ("gemini-3.5-flash-lite","gemini-3.1-flash-lite","gemini-3-flash-preview",):
                url = "https://{0}/v1beta/models/{1}:generateContent?key={2}".format(host, model_name, gemini_key)
                r = requests.post(url, json=payload, timeout=25)
                if r.status_code == 200:
                    raw_txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    return json.loads(raw_txt), "GEMINI"
        except Exception as e:
            xbmc.log("AI Sync Gemini fallback: " + repr(e), xbmc.LOGWARNING)

    return _select_fallback_anchors(entries, from_sec=from_sec, num_anchors=10), "RITM+NUME"

# ==============================================================================
# 🛡️ FILTRU STRICT ANTI-COMMENTARY / ANTI-FORCED / ANTI-SIGNS
# ==============================================================================
BAD_TRACK_KEYWORDS = (
    "commentary", "director", "cast", "crew", "producer", "writer",
    "forced", "signs", "songs", "karaoke", "foreign", "non-english",
    "description", "descriptive", "visually impaired", "ad ", "(ad)", "[ad]",
    "isolated", "score", "music", "effects", "sfx", "dubtitle", "full sdh"
)

def rank_reference_tracks(tracks, preferred_lang="en"):
    en_codes = {"eng", "en", "english"}
    pref_l = (preferred_lang or "en").lower().strip()
    scored = []
    for idx, t in enumerate(tracks):
        lang = t.get("lang", "").lower().strip()
        name = t.get("name", "").lower().strip()
        is_forced_flag = bool(t.get("forced", False))
        is_default_flag = bool(t.get("default", False))

        is_pref = (lang == pref_l) or (pref_l in ("en", "eng") and ((lang in en_codes) or ("english" in name) or (re.search(r"\beng\b", name) is not None)))
        is_en = (lang in en_codes) or ("english" in name) or (re.search(r"\beng\b", name) is not None)
        is_und = (lang in ("", "und", "unk"))

        has_bad_kw = any(bad in name for bad in BAD_TRACK_KEYWORDS)
        is_sdh = ("sdh" in name) or ("cc" in name) or ("hearing" in name)

        score = 0
        if is_pref:
            score += 35
        elif is_en:
            score += 30
        elif is_und:
            score += 10

        if is_default_flag:
            score += 5
        if is_sdh:
            score -= 4
        codec_u = t.get("codec", "").upper()
        if any(c in codec_u for c in ("AAC", "MP4A", "AC3", "EAC3", "EC-3", "OPUS", "MP3")):
            score += 12
        elif any(c in codec_u for c in ("DTS", "TRUEHD", "MLP")):
            score -= 15            
        if is_forced_flag or has_bad_kw:
            score -= 100

        scored.append((score, -idx, t))

    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    clean = [item[2] for item in scored if item[0] > -50]
    return clean if clean else ([scored[0][2]] if scored else [])
def align_and_check_subtitles(tgt, ai_anchors, ref, out_path, from_sec=0.0):
    total_anc = len(ai_anchors)
    if not ref or not ai_anchors:
        return 0, total_anc, False, 0.0

    matched_anchors = []
    stop = {
        "the", "and", "that", "this", "with", "from", "have", "what", "when",
        "where", "your", "they", "will", "just", "like", "know", "here",
        "there", "are", "was", "were", "for", "you", "not", "but", "all",
        "can", "her", "his", "him", "she", "out", "one", "get", "got", "going",
        "que", "los", "las", "por", "para", "con", "una", "les", "des", "est",
        "dans", "pour", "pas", "der", "die", "das", "und", "nicht", "che", "non", "per"
    }

    for anc in ai_anchors:
        ti = int(anc["idx"]) - 1
        if ti < 0 or ti >= len(tgt):
            continue
        t_ro_start = tgt[ti]["start"]
        is_fb = anc.get("is_fallback", False)

        tr_txt = anc.get("translation") or anc.get("en_translation") or ""
        raw_kws = list(anc.get("keywords") or anc.get("en_keywords") or []) + re.findall(r"\w{3,}", tr_txt.lower(), re.UNICODE)
        kw_set = {k.lower().strip() for k in raw_kws if len(k.strip()) >= 3 and k.lower().strip() not in stop}

        best_ri = -1
        best_score = -999.0

        for ri, r in enumerate(ref):
            if abs(r["start"] - t_ro_start) > 600.0:
                continue

            ref_clean = re.sub(r"<[^>]+>", "", r["text"]).lower()
            combined_txt = ref_clean
            if ri + 1 < len(ref) and (ref[ri + 1]["start"] - r["end"]) < 2.5:
                combined_txt += " " + re.sub(r"<[^>]+>", "", ref[ri + 1]["text"]).lower()

            ref_words = set(re.findall(r"\w{3,}", combined_txt, re.UNICODE))
            word_score = 0.0
            hits = 0
            for kw in kw_set:
                for rw in ref_words:
                    if kw == rw:
                        word_score += 3.0 if len(kw) >= 5 else 2.0
                        hits += 1
                        break
                    elif len(kw) >= 5 and len(kw) == len(rw) and sum(a != b for a, b in zip(kw, rw)) == 1:
                        word_score += 2.0
                        hits += 1
                        break

            first_words = set(re.findall(r"\w{3,}", ref_clean, re.UNICODE))
            if kw_set & first_words:
                word_score += 1.0

            if not is_fb:
                if hits >= 2 and word_score >= 6.0 and word_score > best_score:
                    best_score = word_score
                    best_ri = ri
            else:
                if ti + 3 < len(tgt) and ri + 3 < len(ref):
                    t_gaps = [tgt[ti + k + 1]["start"] - tgt[ti + k]["start"] for k in range(3)]
                    t_durs = [tgt[ti + k]["end"] - tgt[ti + k]["start"] for k in range(4)]
                    r_gaps = [ref[ri + k + 1]["start"] - ref[ri + k]["start"] for k in range(3)]
                    r_durs = [ref[ri + k]["end"] - ref[ri + k]["start"] for k in range(4)]
                    err = sum(abs(rg - tg) for rg, tg in zip(r_gaps, t_gaps)) + sum(abs(rd - td) for rd, td in zip(r_durs, t_durs)) * 0.4
                    if err < 1.5 or (word_score >= 4.0 and err < 3.5):
                        comb = (word_score * 2.0) - err
                        if comb > best_score:
                            best_score = comb
                            best_ri = ri

        if best_ri != -1:
            matched_anchors.append((ti, best_ri))

    clean_anchors = []
    for ti, ri in sorted(matched_anchors, key=lambda x: x[0]):
        if not clean_anchors:
            clean_anchors.append((ti, ri))
        else:
            prev_ti, prev_ri = clean_anchors[-1]
            if ti > prev_ti and ri > prev_ri:
                prev_off = ref[prev_ri]["start"] - tgt[prev_ti]["start"]
                curr_off = ref[ri]["start"] - tgt[ti]["start"]
                dt = max(1.0, tgt[ti]["start"] - tgt[prev_ti]["start"])
                if abs(curr_off - prev_off) <= dt * 0.20 + 15.0:
                    clean_anchors.append((ti, ri))

    if not clean_anchors:
        return 0, total_anc, False, 0.0

    offsets = [abs(ref[ri]["start"] - tgt[ti]["start"]) for ti, ri in clean_anchors]
    avg_abs_off = sum(offsets) / float(len(offsets))
    signed_avg = sum(ref[ri]["start"] - tgt[ti]["start"] for ti, ri in clean_anchors) / float(len(clean_anchors))
    if avg_abs_off < 0.35 and max(offsets) < 0.65:
        return len(clean_anchors), total_anc, False, signed_avg

    mapped = []
    last_snapped_ri = -1

    for ti, item in enumerate(tgt):
        if from_sec > 0.0 and item["start"] < from_sec:
            mapped.append([item["start"], item["end"], item["text"]])
            continue

        if ti <= clean_anchors[0][0]:
            a_ti, a_ri = clean_anchors[0]
            off_first = ref[a_ri]["start"] - tgt[a_ti]["start"]
            if len(clean_anchors) >= 2:
                n_ti, n_ri = clean_anchors[-1]
                dt_span = tgt[n_ti]["start"] - tgt[a_ti]["start"]
                slope_global = (ref[n_ri]["start"] - tgt[n_ti]["start"] - off_first) / max(1.0, dt_span)
                if dt_span >= 900.0 and 0.025 <= abs(slope_global) <= 0.06:
                    off = off_first + slope_global * (item["start"] - tgt[a_ti]["start"])
                else:
                    off = off_first
            else:
                off = off_first
            s_min, s_max = 0, a_ri
        elif ti >= clean_anchors[-1][0]:
            a_ti, a_ri = clean_anchors[-1]
            off_last = ref[a_ri]["start"] - tgt[a_ti]["start"]
            if len(clean_anchors) >= 2:
                f_ti, f_ri = clean_anchors[0]
                dt_span = tgt[a_ti]["start"] - tgt[f_ti]["start"]
                slope_global = (off_last - (ref[f_ri]["start"] - tgt[f_ti]["start"])) / max(1.0, dt_span)
                if dt_span >= 900.0 and 0.025 <= abs(slope_global) <= 0.06:
                    off = off_last + slope_global * (item["start"] - tgt[a_ti]["start"])
                else:
                    off = off_last
            else:
                off = off_last
            s_min, s_max = a_ri, len(ref) - 1
        else:
            for k in range(len(clean_anchors) - 1):
                t1, r1 = clean_anchors[k]
                t2, r2 = clean_anchors[k + 1]
                if t1 <= ti <= t2:
                    ratio = (ti - t1) / float(t2 - t1)
                    off1 = ref[r1]["start"] - tgt[t1]["start"]
                    off2 = ref[r2]["start"] - tgt[t2]["start"]
                    off = off1 + ratio * (off2 - off1)
                    s_min, s_max = r1, r2
                    break

        pred_s = item["start"] + off
        dur = item["end"] - item["start"]

        best_ri, best_dist = -1, 1.2
        for ri in range(max(s_min, last_snapped_ri + 1), min(len(ref), s_max + 1)):
            dist = abs(ref[ri]["start"] - pred_s)
            if dist < best_dist:
                best_dist, best_ri = dist, ri

        if best_ri != -1:
            ns = ref[best_ri]["start"]
            ref_dur = ref[best_ri]["end"] - ref[best_ri]["start"]
            ne = ref[best_ri]["end"] if abs(ref_dur - dur) < 1.0 else (ns + dur)
            last_snapped_ri = best_ri
        else:
            ns, ne = pred_s, pred_s + dur

        mapped.append([ns, ne, item["text"]])


    for i in range(len(mapped) - 1):
        if mapped[i + 1][0] < mapped[i][0] + 0.15:
            mapped[i + 1][0] = mapped[i][0] + 0.25
            mapped[i + 1][1] = max(mapped[i + 1][0] + 0.5, mapped[i + 1][1])
        if mapped[i][1] > mapped[i + 1][0] - 0.04:
            mapped[i][1] = max(mapped[i][0] + 0.3, mapped[i + 1][0] - 0.04)

    out_lines = ["{0}\n{1} --> {2}\n{3}\n".format(i, _fmt_time(s), _fmt_time(e), txt) for i, (s, e, txt) in enumerate(mapped, 1)]
    f = xbmcvfs.File(out_path, "w")
    f.write("\n".join(out_lines) + "\n")
    f.close()
    return len(clean_anchors), total_anc, True, signed_avg
def _parse_kodi_url(raw_url):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Kodi/21.0",
        "Referer": "https://real-debrid.com"
    }
    if "|" in raw_url:
        clean_url, header_str = raw_url.split("|", 1)
        for pair in header_str.split("&"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                headers[urllib.parse.unquote(k)] = urllib.parse.unquote(v)
        return clean_url, headers
    return raw_url, headers


def _make_adts_header(frame_len, profile, sr_idx, channels):
    full_len = frame_len + 7
    return bytes([
        0xFF, 0xF1,
        ((profile & 0x03) << 6) | ((sr_idx & 0x0F) << 2) | ((channels >> 2) & 0x01),
        ((channels & 0x03) << 6) | ((full_len >> 11) & 0x03),
        (full_len >> 3) & 0xFF,
        ((full_len & 0x07) << 5) | 0x1F,
        0xFC
    ])

class _SimpleOggOpusMuxer:
    def __init__(self, codec_private):
        self.out = bytearray()
        self.serial = 0x12345678
        self.seq = 0
        self.granule = 0
        head = codec_private if codec_private.startswith(b"OpusHead") else b"OpusHead\x01\x02\x38\x01\x80\xbb\x00\x00\x00\x00\x00"
        self._write_page(head, header_type=0x02, granule=0)
        self._write_page(b"OpusTags\x04\x00\x00\x00Kodi\x00\x00\x00\x00", header_type=0x00, granule=0)

    @staticmethod
    def _ogg_crc(data):
        crc = 0
        for b in data:
            crc ^= (b << 24)
            for _ in range(8):
                crc = (((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF) if (crc & 0x80000000) else ((crc << 1) & 0xFFFFFFFF)
        return crc

    def _write_page(self, packet, header_type=0x00, granule=0):
        segs = []
        rem = len(packet)
        while rem >= 255:
            segs.append(255)
            rem -= 255
        segs.append(rem)
        seg_table = bytes(segs)
        header = struct.pack("<4sBBqIIIB", b"OggS", 0, header_type, granule, self.serial, self.seq, 0, len(seg_table))
        self.seq += 1
        page_no_crc = header + seg_table + packet
        crc = self._ogg_crc(page_no_crc)
        self.out.extend(header[:22] + struct.pack("<I", crc) + header[26:] + seg_table + packet)

    def add_packet(self, packet):
        self.granule += 960
        self._write_page(packet, header_type=0x00, granule=self.granule)

    def get_bytes(self):
        return bytes(self.out)

def _parse_aac_config(codec_private):
    sr_table = [96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350]
    if len(codec_private) >= 2:
        b0, b1 = codec_private[0], codec_private[1]
        obj_type = (b0 >> 3) & 0x1F
        sr_idx = ((b0 & 0x07) << 1) | ((b1 >> 7) & 0x01)
        channels = (b1 >> 3) & 0x0F
        if obj_type == 31 and len(codec_private) >= 3:
            obj_type = 32 + (((b0 & 0x07) << 3) | ((b1 >> 5) & 0x07))
            sr_idx = ((b1 >> 1) & 0x0F)
            channels = ((b1 & 0x01) << 3) | ((codec_private[2] >> 5) & 0x07)
        # In antetul ADTS profilul pe 2 biti trebuie sa fie mereu 1 (AAC-LC) pentru AAC-LC / HE-AAC (obj_type 2, 5, 29)
        adts_profile = 0 if obj_type == 1 else 1
        if sr_idx >= len(sr_table):
            sr_idx = 3
        if channels == 0 or channels > 7:
            channels = 2
        sr = sr_table[sr_idx]
        return adts_profile, sr_idx, channels, sr
    return 1, 3, 2, 48000

def _pack_frames(frames, target_track):
    codec = target_track.get("codec", "").upper()
    priv = target_track.get("priv", b"")
    comp_algo = target_track.get("comp_algo", -1)
    comp_settings = target_track.get("comp_settings", b"")

    if "OPUS" in codec:
        muxer = _SimpleOggOpusMuxer(priv)
        for fr in frames:
            if comp_algo == 3 and comp_settings:
                fr = comp_settings + fr
            muxer.add_packet(fr)
        return muxer.get_bytes()

    out = bytearray()
    if "AAC" in codec or "MP4A" in codec:
        prof, sr_idx, ch, _ = _parse_aac_config(priv)
        for fr in frames:
            if comp_algo == 3 and comp_settings:
                fr = comp_settings + fr
            if not fr:
                continue
            # Daca cadrul are deja antet ADTS valid (0xFFFx), nu mai adaugam inca unul
            if len(fr) >= 7 and fr[0] == 0xFF and (fr[1] & 0xF0) == 0xF0:
                out.extend(fr)
            else:
                out.extend(_make_adts_header(len(fr), prof, sr_idx, ch))
                out.extend(fr)
    elif "AC3" in codec or "EC-3" in codec or "EAC3" in codec:
        for fr in frames:
            if comp_algo == 3 and comp_settings:
                fr = comp_settings + fr
            if len(fr) >= 8 and fr[0] == 0x0B and fr[1] == 0x77:
                out.extend(fr)
            elif b"\x0b\x77" in fr:
                idx = fr.find(b"\x0b\x77")
                out.extend(fr[idx:])
    else:
        for fr in frames:
            if comp_algo == 3 and comp_settings:
                fr = comp_settings + fr
            out.extend(fr)

    return bytes(out)


def _clean_sub_payload(raw_bytes, track_info):
    comp_algo = track_info.get("comp_algo", -1)
    comp_settings = track_info.get("comp_settings", b"")
    if comp_algo == 0:
        try:
            raw_bytes = zlib.decompress(raw_bytes)
        except Exception:
            pass
    elif comp_algo == 3 and comp_settings:
        raw_bytes = comp_settings + raw_bytes

    txt = raw_bytes.decode("utf-8", errors="ignore").strip("\x00").strip()
    codec = track_info.get("codec", "").upper()
    if "ASS" in codec or "SSA" in codec:
        parts = txt.split(",", 8)
        if len(parts) >= 9:
            txt = parts[8]
    txt = re.sub(r"\{[^}]*\}", "", txt).replace("\\N", "\n").replace("\\n", "\n")
    return txt.strip()

class MKVSurgicalExtractor:
    def __init__(self, url, headers, file_size, first_chunk):
        self.url = url
        self.headers = headers
        self.file_size = file_size
        self.first_chunk = first_chunk
        self.timecode_scale = 1000000

    @staticmethod
    def _read_vint(buf, pos, mask_first_bit=True):
        if pos >= len(buf):
            return None, pos
        first = buf[pos]
        if first == 0:
            return None, pos + 1
        length = 1
        mask = 0x80
        while not (first & mask) and length <= 8:
            mask >>= 1
            length += 1
        if pos + length > len(buf):
            return None, len(buf)
        val = buf[pos] & (~mask if mask_first_bit else 0xFF)
        for i in range(1, length):
            val = (val << 8) | buf[pos + i]
        return val, pos + length

    @staticmethod
    def _unpack_lacing(payload, lacing):
        if lacing == 0 or len(payload) < 2:
            return [payload]
        num_frames = payload[0] + 1
        pos = 1
        sizes = []
        if lacing == 1:
            for _ in range(num_frames - 1):
                s = 0
                while pos < len(payload):
                    b = payload[pos]
                    pos += 1
                    s += b
                    if b < 255:
                        break
                sizes.append(s)
        elif lacing == 2:
            frame_sz = (len(payload) - 1) // num_frames
            return [payload[1 + i * frame_sz : 1 + (i + 1) * frame_sz] for i in range(num_frames)]
        elif lacing == 3:
            b0 = payload[pos]
            v_len, m = 1, 0x80
            while not (b0 & m) and v_len <= 4:
                m >>= 1
                v_len += 1
            first_sz = b0 & ~m
            for i in range(1, v_len):
                first_sz = (first_sz << 8) | payload[pos + i]
            pos += v_len
            sizes.append(first_sz)
            prev_sz = first_sz
            for _ in range(num_frames - 2):
                b0 = payload[pos]
                v_len, m = 1, 0x80
                while not (b0 & m) and v_len <= 4:
                    m >>= 1
                    v_len += 1
                diff = b0 & ~m
                for i in range(1, v_len):
                    diff = (diff << 8) | payload[pos + i]
                pos += v_len
                prev_sz += (diff - ((1 << (7 * v_len - 1)) - 1))
                sizes.append(prev_sz)
        frames = []
        for s in sizes:
            frames.append(payload[pos : pos + s])
            pos += s
        frames.append(payload[pos:])
        return frames

    def probe_tracks(self):
        buf = self.first_chunk
        pos = 0
        CONTAINERS = {0x18538067, 0x1549A966, 0x1654AE6B, 0xAE, 0x6D80, 0x6240, 0x5034}
        tracks = []
        curr = {}
        while pos < len(buf):
            elem_id, pos = self._read_vint(buf, pos, False)
            if elem_id is None:
                break
            elem_size, pos = self._read_vint(buf, pos, True)
            if elem_size is None:
                break
            if elem_id == 0x1F43B675:
                if curr.get("type") in (2, 17):
                    tracks.append(curr)
                break
            if elem_id in CONTAINERS:
                if elem_id == 0xAE:
                    if curr.get("type") in (2, 17):
                        tracks.append(curr)
                    curr = {"lang": "und", "name": "", "priv": b"", "comp_algo": -1, "comp_settings": b"", "forced": False, "default": False}
                continue
            if elem_size < 16384 and (pos + elem_size) <= len(buf):
                raw = buf[pos : pos + elem_size]
                if elem_id == 0x2AD7B1:
                    self.timecode_scale = int.from_bytes(raw, "big") or 1000000
                elif elem_id == 0xD7:
                    curr["number"] = int.from_bytes(raw, "big")
                elif elem_id == 0x83:
                    curr["type"] = int.from_bytes(raw, "big")
                elif elem_id == 0x86:
                    curr["codec"] = raw.decode("utf-8", errors="ignore")
                elif elem_id == 0x63A2:
                    curr["priv"] = raw
                elif elem_id == 0x22B59C:
                    curr["lang"] = raw.decode("utf-8", errors="ignore").strip("\x00")
                elif elem_id == 0x536E:
                    curr["name"] = raw.decode("utf-8", errors="ignore").strip("\x00")
                elif elem_id == 0x55AA:
                    curr["forced"] = (int.from_bytes(raw, "big") == 1)
                elif elem_id == 0x88:
                    curr["default"] = (int.from_bytes(raw, "big") == 1)
                elif elem_id == 0x4254:
                    curr["comp_algo"] = int.from_bytes(raw, "big")
                elif elem_id == 0x4255:
                    curr["comp_settings"] = raw
            pos += elem_size
        return tracks
    def _read_cluster_timecode_at(self, byte_pos):
        end_p = min(self.file_size - 1, byte_pos + 3145728)
        h = dict(self.headers)
        h["Range"] = "bytes={0}-{1}".format(byte_pos, end_p)
        r = requests.get(self.url, headers=h, timeout=15)
        r.raise_for_status()
        buf = r.content
        search_from = 0
        while True:
            idx = buf.find(b"\x1F\x43\xB6\x75", search_from)
            if idx == -1:
                return None, byte_pos
            pos = idx + 4
            c_size, pos = self._read_vint(buf, pos, True)
            if c_size is None or c_size > 200 * 1024 * 1024:
                search_from = idx + 1
                continue
            for _ in range(6):
                if pos >= len(buf) - 8:
                    break
                eid, npos = self._read_vint(buf, pos, False)
                esize, dpos = self._read_vint(buf, npos, True)
                if eid is None or esize is None or dpos + esize > len(buf):
                    break
                if eid == 0xE7 and esize <= 8:
                    tc = int.from_bytes(buf[dpos : dpos + esize], "big")
                    return (tc * self.timecode_scale) / 1e9, byte_pos + idx
                pos = dpos + esize
            search_from = idx + 1

    def _seek_cluster_byte(self, req_start, total_dur_est):
        est_ratio = min(0.96, max(0.01, req_start / max(1.0, total_dur_est)))
        guess_byte = int(self.file_size * est_ratio)
        avg_bps = self.file_size / max(1.0, total_dur_est)
        valid_c_byte = guess_byte
        for _ in range(3):
            tc_sec, c_byte = self._read_cluster_timecode_at(guess_byte)
            if tc_sec is None:
                break
            valid_c_byte = c_byte
            diff_sec = req_start - tc_sec
            if -15.0 <= diff_sec <= 8.0:
                break
            guess_byte = max(0, min(self.file_size - 1048576, c_byte + int((diff_sec - 3.0) * avg_bps)))
        return valid_c_byte

    def _estimate_frame_dur(self, target_track):
        codec = target_track.get("codec", "").upper()
        priv = target_track.get("priv", b"")
        if "OPUS" in codec:
            return 0.020
        if "AAC" in codec or "MP4A" in codec:
            _, _, _, sr = _parse_aac_config(priv)
            return 1024.0 / float(sr)
        if "AC3" in codec:
            return 0.032
        return 0.020

    def _extract_window(self, target_sec, radius_sec, total_dur_est, target_track, is_text=False):
        req_start = max(0.0, target_sec - radius_sec)
        req_end = target_sec + radius_sec
        avg_bps = self.file_size / max(1.0, total_dur_est)
        start_byte = self._seek_cluster_byte(req_start, total_dur_est)

        mult = 1.4 if is_text else 1.5
        min_b = 25 * 1024 * 1024 if is_text else 55 * 1024 * 1024
        bytes_to_fetch = int((radius_sec * 2 + 35.0) * avg_bps * mult)
        bytes_to_fetch = max(min_b, min(160 * 1024 * 1024, bytes_to_fetch))
        fetch_end = min(self.file_size - 1, start_byte + bytes_to_fetch)

        h = dict(self.headers)
        h["Range"] = "bytes={0}-{1}".format(start_byte, fetch_end)
        target_num = target_track["number"]
        frame_dur = 0.0 if is_text else self._estimate_frame_dur(target_track)
        CLUSTER_SIG = b"\x1F\x43\xB6\x75"
        buf = bytearray()
        in_cluster = False
        cluster_end = 0
        stream_offset = start_byte
        cluster_tc = 0
        first_frame_sec = None
        frames_out = []
        text_entries = []
        in_bg = False
        bg_block = None

        with requests.get(self.url, headers=h, stream=True, timeout=25) as r:
            r.raise_for_status()
            for chunk in r.iter_content(chunk_size=1048576):
                if not chunk:
                    continue
                buf.extend(chunk)
                pos = 0
                buf_len = len(buf)

                while pos < buf_len - 16:
                    abs_pos = stream_offset + pos
                    if not in_cluster:
                        idx = buf.find(CLUSTER_SIG, pos)
                        if idx == -1:
                            pos = max(0, buf_len - 3)
                            break
                        pos = idx + 4
                        c_size, pos = self._read_vint(buf, pos, True)
                        if c_size is None:
                            pos = idx
                            break
                        in_cluster = True
                        in_bg = False
                        bg_block = None
                        cluster_end = stream_offset + pos + c_size
                        cluster_tc = 0
                        continue

                    if abs_pos >= cluster_end:
                        in_cluster = False
                        continue

                    elem_id, next_pos = self._read_vint(buf, pos, False)
                    if elem_id is None:
                        break
                    elem_size, data_pos = self._read_vint(buf, next_pos, True)
                    if elem_size is None or data_pos + elem_size > buf_len:
                        break

                    if elem_id == 0xA0:
                        in_bg = True
                        bg_block = None
                        pos = data_pos
                        continue

                    if elem_id == 0xE7 and elem_size <= 8:
                        cluster_tc = int.from_bytes(buf[data_pos : data_pos + elem_size], "big")
                        cur_sec = (cluster_tc * self.timecode_scale) / 1e9
                        if cur_sec > req_end and (text_entries if is_text else first_frame_sec is not None):
                            if is_text:
                                return text_entries
                            return first_frame_sec, _pack_frames(frames_out, target_track)
                    elif elem_id in (0xA3, 0xA1) and elem_size > 4:
                        first_b = buf[data_pos]
                        v_len, m = 1, 0x80
                        while not (first_b & m) and v_len <= 4:
                            m >>= 1
                            v_len += 1
                        t_num = first_b & ~m
                        for i in range(1, v_len):
                            t_num = (t_num << 8) | buf[data_pos + i]
                        if t_num == target_num:
                            rel_tc = struct.unpack(">h", buf[data_pos + v_len : data_pos + v_len + 2])[0]
                            pkt_sec = ((cluster_tc + rel_tc) * self.timecode_scale) / 1e9
                            flags = buf[data_pos + v_len + 2]
                            lacing = (flags >> 1) & 0x03
                            payload = bytes(buf[data_pos + v_len + 3 : data_pos + elem_size])
                            if is_text:
                                if req_start <= pkt_sec <= req_end:
                                    if elem_id == 0xA1 and in_bg:
                                        bg_block = (pkt_sec, payload)
                                    else:
                                        txt = _clean_sub_payload(payload, target_track)
                                        if txt:
                                            text_entries.append({"start": pkt_sec, "end": pkt_sec + 2.5, "text": txt})
                            else:
                                sub_frames = self._unpack_lacing(payload, lacing)
                                for idx_f, sfr in enumerate(sub_frames):
                                    f_sec = pkt_sec + idx_f * frame_dur
                                    if req_start <= f_sec <= req_end:
                                        if first_frame_sec is None:
                                            first_frame_sec = f_sec
                                        frames_out.append(sfr)
                    elif is_text and elem_id == 0x9B and in_bg and elem_size <= 8:
                        if bg_block is not None:
                            bg_dur = (int.from_bytes(buf[data_pos : data_pos + elem_size], "big") * self.timecode_scale) / 1e9
                            txt = _clean_sub_payload(bg_block[1], target_track)
                            if txt:
                                text_entries.append({"start": bg_block[0], "end": bg_block[0] + max(0.5, bg_dur), "text": txt})
                            bg_block = None
                            in_bg = False

                    pos = data_pos + elem_size

                if pos > 0:
                    del buf[:pos]
                    stream_offset += pos

        if is_text:
            return text_entries
        return (first_frame_sec or req_start), _pack_frames(frames_out, target_track)

    def extract_windows(self, target_track, target_seconds, radius_sec, total_dur_est, is_text=False):
        with ThreadPoolExecutor(max_workers=len(target_seconds)) as pool:
            futs = [
                pool.submit(self._extract_window, ts, radius_sec, total_dur_est, target_track, is_text)
                for ts in target_seconds
            ]
            res = [f.result() for f in futs]
        if is_text:
            all_e = []
            for sub_l in res:
                all_e.extend(sub_l)
            all_e.sort(key=lambda x: x["start"])
            dedup = []
            for item in all_e:
                if not dedup or abs(item["start"] - dedup[-1]["start"]) > 0.05 or item["text"] != dedup[-1]["text"]:
                    dedup.append(item)
            return dedup
        return [r for r in res if len(r[1]) > 2000]
class MP4SurgicalExtractor:
    def __init__(self, url, headers, file_size, first_chunk):
        self.url = url
        self.headers = headers
        self.file_size = file_size
        self.first_chunk = first_chunk

    @staticmethod
    def _iter_boxes(buf, start=0, end=None):
        if end is None:
            end = len(buf)
        pos = start
        while pos + 8 <= end:
            sz = struct.unpack(">I", buf[pos:pos + 4])[0]
            btype = buf[pos + 4:pos + 8].decode("latin1", errors="ignore")
            hdr_len = 8
            if sz == 1:
                if pos + 16 > end:
                    break
                sz = struct.unpack(">Q", buf[pos + 8:pos + 16])[0]
                hdr_len = 16
            elif sz == 0:
                sz = end - pos
            if sz < hdr_len or pos + sz > end:
                break
            yield btype, pos + hdr_len, pos + sz
            pos += sz

    def _fetch_moov_bytes(self):
        for btype, dstart, dend in self._iter_boxes(self.first_chunk):
            if btype == "moov":
                return self.first_chunk[dstart:dend]

        pos = 0
        while pos + 16 < self.file_size:
            h = dict(self.headers)
            h["Range"] = "bytes=" + str(pos) + "-" + str(min(self.file_size - 1, pos + 31))
            r = requests.get(self.url, headers=h, timeout=15)
            if r.status_code not in (200, 206) or len(r.content) < 8:
                break
            sz = struct.unpack(">I", r.content[:4])[0]
            btype = r.content[4:8].decode("latin1", errors="ignore")
            hdr = 8
            if sz == 1 and len(r.content) >= 16:
                sz = struct.unpack(">Q", r.content[8:16])[0]
                hdr = 16
            elif sz == 0:
                sz = self.file_size - pos
            if btype == "moov" and sz < 60 * 1024 * 1024:
                h2 = dict(self.headers)
                h2["Range"] = "bytes=" + str(pos + hdr) + "-" + str(pos + sz - 1)
                r2 = requests.get(self.url, headers=h2, timeout=25)
                r2.raise_for_status()
                return r2.content
            if sz < 8:
                break
            pos += sz
        return b""

    @staticmethod
    def _decode_mp4_lang(lang_bits):
        if lang_bits == 0:
            return "und"
        chars = [chr(((lang_bits >> shift) & 0x1F) + 0x60) for shift in (10, 5, 0)]
        code = "".join(chars)
        return code if code.isalpha() else "und"

    def probe_tracks(self):
        moov = self._fetch_moov_bytes()
        if not moov:
            return []

        tracks = []
        trk_idx = 0

        for btype, t_start, t_end in self._iter_boxes(moov):
            if btype != "trak":
                continue
            trk_idx += 1
            info = dict(
                number=trk_idx, type=0, lang="und", name="", codec="",
                priv=b"", timescale=48000, stts=[], stsc=[],
                stsz=[], stco=[], default=True, forced=False
            )
            hdlr_type = ""

            for mtype, m_start, m_end in self._iter_boxes(moov, t_start, t_end):
                if mtype == "udta":
                    for utype, u_s, u_e in self._iter_boxes(moov, m_start, m_end):
                        if utype == "name":
                            info["name"] = moov[u_s:u_e].decode("utf-8", errors="ignore").strip("\x00")
                elif mtype == "mdia":
                    for mdtype, md_s, md_e in self._iter_boxes(moov, m_start, m_end):
                        if mdtype == "mdhd":
                            ver = moov[md_s]
                            if ver == 1 and md_s + 28 <= md_e:
                                info["timescale"] = struct.unpack(">I", moov[md_s + 20:md_s + 24])[0]
                                lbits = struct.unpack(">H", moov[md_s + 28:md_s + 30])[0]
                            elif md_s + 18 <= md_e:
                                info["timescale"] = struct.unpack(">I", moov[md_s + 12:md_s + 16])[0]
                                lbits = struct.unpack(">H", moov[md_s + 16:md_s + 18])[0]
                            else:
                                lbits = 0
                            info["lang"] = self._decode_mp4_lang(lbits)
                        elif mdtype == "hdlr" and md_s + 12 <= md_e:
                            hdlr_type = moov[md_s + 8:md_s + 12].decode("latin1", errors="ignore")
                            raw_name = moov[md_s + 24:md_e].decode("utf-8", errors="ignore").strip("\x00")
                            if raw_name and not info["name"]:
                                info["name"] = raw_name
                        elif mdtype == "minf":
                            for mintype, min_s, min_e in self._iter_boxes(moov, md_s, md_e):
                                if mintype == "stbl":
                                    self._parse_stbl(moov, min_s, min_e, info)

            if hdlr_type == "soun" and info["stco"]:
                info["type"] = 2
                tracks.append(info)
            elif hdlr_type in ("sbtl", "text") and info["stco"]:
                info["type"] = 17
                tracks.append(info)

        return tracks
    def _parse_stbl(self, buf, s, e, info):
        for stype, d_s, d_e in self._iter_boxes(buf, s, e):
            if stype == "stsd" and d_s + 16 <= d_e:
                fmt = buf[d_s + 12:d_s + 16].decode("latin1", errors="ignore")
                info["codec"] = fmt
                esds_idx = buf.find(b"esds", d_s + 16, d_e)
                if esds_idx != -1 and esds_idx + 12 <= d_e:
                    p_scan = esds_idx + 8
                    end_scan = min(d_e, esds_idx + 80)
                    while p_scan < end_scan - 3:
                        if buf[p_scan] == 0x05:
                            p_len = p_scan + 1
                            while p_len < end_scan - 2 and (buf[p_len] & 0x80):
                                p_len += 1
                            sz_dsi = buf[p_len] & 0x7F
                            if sz_dsi >= 2 and p_len + 1 + sz_dsi <= end_scan:
                                info["priv"] = buf[p_len + 1:p_len + 1 + sz_dsi]
                                break
                        p_scan += 1
            elif stype == "stts" and d_s + 8 <= d_e:
                cnt = struct.unpack(">I", buf[d_s + 4:d_s + 8])[0]
                p = d_s + 8
                for _ in range(min(cnt, (d_e - p) // 8)):
                    sc, sd = struct.unpack(">II", buf[p:p + 8])
                    info["stts"].append((sc, sd))
                    p += 8
            elif stype == "stsc" and d_s + 8 <= d_e:
                cnt = struct.unpack(">I", buf[d_s + 4:d_s + 8])[0]
                p = d_s + 8
                for _ in range(min(cnt, (d_e - p) // 12)):
                    fc, spc, sdi = struct.unpack(">III", buf[p:p + 12])
                    info["stsc"].append((fc, spc, sdi))
                    p += 12
            elif stype == "stsz" and d_s + 12 <= d_e:
                uniform_sz, cnt = struct.unpack(">II", buf[d_s + 4:d_s + 12])
                if uniform_sz > 0:
                    info["stsz"] = [uniform_sz] * cnt
                else:
                    p = d_s + 12
                    n = min(cnt, (d_e - p) // 4)
                    info["stsz"] = list(struct.unpack(">" + str(n) + "I", buf[p:p + n * 4]))
            elif stype == "stco" and d_s + 8 <= d_e:
                cnt = struct.unpack(">I", buf[d_s + 4:d_s + 8])[0]
                p = d_s + 8
                n = min(cnt, (d_e - p) // 4)
                info["stco"] = list(struct.unpack(">" + str(n) + "I", buf[p:p + n * 4]))
            elif stype == "co64" and d_s + 8 <= d_e:
                cnt = struct.unpack(">I", buf[d_s + 4:d_s + 8])[0]
                p = d_s + 8
                n = min(cnt, (d_e - p) // 8)
                info["stco"] = list(struct.unpack(">" + str(n) + "Q", buf[p:p + n * 8]))


    def _build_sample_map(self, info):
        ts = float(info["timescale"] or 48000)
        stsz, stco, stsc, stts = info["stsz"], info["stco"], info["stsc"], info["stts"]
        if not stsz or not stco or not stsc or not stts:
            return []

        sample_times = []
        cur_tick = 0
        for count, delta in stts:
            for _ in range(count):
                sample_times.append((cur_tick / ts, delta / ts))
                cur_tick += delta
                if len(sample_times) >= len(stsz):
                    break
            if len(sample_times) >= len(stsz):
                break

        samples = []
        s_idx = 0
        num_chunks = len(stco)
        for idx_entry, (first_chunk, samples_per_chunk, _) in enumerate(stsc):
            next_first = stsc[idx_entry + 1][0] if idx_entry + 1 < len(stsc) else (num_chunks + 1)
            for chunk_1based in range(first_chunk, next_first):
                if chunk_1based - 1 >= num_chunks or s_idx >= len(stsz):
                    break
                byte_off = stco[chunk_1based - 1]
                for _ in range(samples_per_chunk):
                    if s_idx >= len(stsz) or s_idx >= len(sample_times):
                        break
                    sz = stsz[s_idx]
                    st_sec, dur_sec = sample_times[s_idx]
                    samples.append((st_sec, dur_sec, byte_off, sz))
                    byte_off += sz
                    s_idx += 1
        return samples

    def _extract_mp4_range(self, samples, req_start, req_end):
        selected = [s for s in samples if (s[0] + s[1]) >= req_start and s[0] <= req_end and s[3] > 0]
        if not selected:
            return []
        min_b = selected[0][2]
        max_b = selected[-1][2] + selected[-1][3] - 1
        h = dict(self.headers)
        h["Range"] = "bytes=" + str(min_b) + "-" + str(max_b)
        r = requests.get(self.url, headers=h, timeout=25)
        r.raise_for_status()
        blob = r.content
        out = []
        for st_sec, dur_sec, b_off, b_sz in selected:
            rel = b_off - min_b
            if 0 <= rel and rel + b_sz <= len(blob):
                out.append((st_sec, dur_sec, blob[rel:rel + b_sz]))
        return out

    def extract_windows(self, target_track, target_seconds, radius_sec, total_dur_est, is_text=False):
        samples = self._build_sample_map(target_track)
        if not samples:
            return []

        def fetch_one(ts):
            raw_list = self._extract_mp4_range(samples, max(0.0, ts - radius_sec), ts + radius_sec)
            if is_text:
                res = []
                for st_sec, dur_sec, data in raw_list:
                    if len(data) > 2:
                        tlen = struct.unpack(">H", data[:2])[0]
                        txt_bytes = data[2:2 + tlen] if tlen <= len(data) - 2 else data
                        clean = _clean_sub_payload(txt_bytes, dict(codec="TX3G"))
                        if clean:
                            res.append(dict(start=st_sec, end=max(st_sec + 0.4, st_sec + dur_sec), text=clean))
                return res
            else:
                if not raw_list:
                    return None
                first_sec = raw_list[0][0]
                frames = [x[2] for x in raw_list]
                packed = _pack_frames(frames, target_track)
                return (first_sec, packed) if len(packed) > 2000 else None

        with ThreadPoolExecutor(max_workers=len(target_seconds)) as pool:
            res = list(pool.map(fetch_one, target_seconds))

        if is_text:
            all_e = []
            for sub_l in res:
                all_e.extend(sub_l)
            all_e.sort(key=lambda x: x["start"])
            dedup = []
            for item in all_e:
                if not dedup or abs(item["start"] - dedup[-1]["start"]) > 0.05 or item["text"] != dedup[-1]["text"]:
                    dedup.append(item)
            return dedup
        return [x for x in res if x is not None]

def transcribe_windows_parallel(windows, api_key):
    domeniu_api = "api." + "deepgram.com"
    url = "https://" + domeniu_api + "/v1/listen?model=nova-3&smart_format=true&detect_language=true&utterances=true&utt_split=0.8"
    headers = {"Authorization": "Token " + api_key.strip(), "Content-Type": "application/octet-stream"}

    def send_one(win):
        offset_sec, audio_blob = win
        if not audio_blob or len(audio_blob) < 4000:
            return []
        try:
            r = requests.post(url, headers=headers, data=audio_blob, timeout=(20, 90))
            if r.status_code != 200:
                xbmc.log("AI Sync Deepgram window skip (" + str(r.status_code) + "): " + r.text[:150], xbmc.LOGWARNING)
                return []
            res = r.json().get("results", {})
        except Exception as e:
            xbmc.log("AI Sync Deepgram window err: " + repr(e), xbmc.LOGWARNING)
            return []


        try:
            words = res["channels"][0]["alternatives"][0].get("words", [])
        except Exception:
            words = []

        blocks, cur, cur_len = [], [], 0
        for w in words:
            wt = (w.get("punctuated_word") or w.get("word", "")).strip()
            if not wt:
                continue
            ends = cur and cur[-1].get("punctuated_word", "").endswith((".", "?", "!"))
            pause = cur and (w["start"] - cur[-1]["end"] > 0.65)
            if cur and (cur_len + len(wt) + 1 > 84 or (ends and cur_len > 28) or pause):
                blocks.append(cur)
                cur, cur_len = [w], len(wt)
            else:
                cur.append(w)
                cur_len += len(wt) + 1
        if cur:
            blocks.append(cur)

        entries = []
        for bw in blocks:
            s = offset_sec + float(bw[0]["start"])
            e = offset_sec + float(bw[-1]["end"])
            txt = " ".join((x.get("punctuated_word") or x.get("word", "")).strip() for x in bw)
            entries.append(dict(start=s, end=max(e, s + 0.4), text=txt))
        return entries

    all_entries = []
    with ThreadPoolExecutor(max_workers=len(windows)) as pool:
        for ent_list in pool.map(send_one, windows):
            all_entries.extend(ent_list)
    all_entries.sort(key=lambda x: x["start"])
    return all_entries


def _predict_wave2_targets(tgt, wave1_anchors, wave1_ref, wave2_secs):
    stop = {
        "the", "and", "that", "this", "with", "from", "have", "what", "when",
        "where", "your", "they", "will", "just", "like", "know", "here",
        "there", "are", "was", "were", "for", "you", "not", "but", "all",
        "can", "her", "his", "him", "she", "out", "one", "get", "got", "going"
    }
    found = []
    for anc in wave1_anchors:
        ti = int(anc["idx"]) - 1
        if ti < 0 or ti >= len(tgt):
            continue
        t_src = tgt[ti]["start"]
        tr_txt = anc.get("translation") or anc.get("en_translation") or ""
        raw_kws = list(anc.get("keywords") or anc.get("en_keywords") or []) + re.findall(r"\w{3,}", tr_txt.lower(), re.UNICODE)
        kw_set = {k.lower().strip() for k in raw_kws if len(k.strip()) >= 3 and k.lower().strip() not in stop}
        if not kw_set:
            continue

        best_ri, best_score, best_hits = -1, 0, 0
        for ri, r in enumerate(wave1_ref):
            if abs(r["start"] - t_src) > 95.0:
                continue
            combined_txt = r["text"].lower()
            if ri + 1 < len(wave1_ref) and (wave1_ref[ri + 1]["start"] - r["end"]) < 2.5:
                combined_txt += " " + wave1_ref[ri + 1]["text"].lower()
            ref_words = set(re.findall(r"\w{3,}", combined_txt, re.UNICODE))
            score, hits = 0, 0
            for kw in kw_set:
                for rw in ref_words:
                    if kw == rw:
                        score += 3 if len(kw) >= 5 else 2
                        hits += 1
                        break
                    elif len(kw) >= 5 and len(kw) == len(rw) and sum(a != b for a, b in zip(kw, rw)) == 1:
                        score += 2
                        hits += 1
                        break
            if score > best_score:
                best_score, best_ri, best_hits = score, ri, hits

        if best_ri != -1 and best_hits >= 2 and best_score >= 6:
            found.append((t_src, wave1_ref[best_ri]["start"] - t_src))

    if len(found) >= 2:
        t_first, off_first = found[0]
        t_last, off_last = found[-1]
        slope = (off_last - off_first) / max(1.0, t_last - t_first)
        if abs(slope) > 0.15:
            slope = 0.0
        shifted_secs = [max(0.0, ts + off_last + slope * (ts - t_last)) for ts in wave2_secs]
        return shifted_secs, 35.0
    elif len(found) == 1:
        _, off_only = found[0]
        shifted_secs = [max(0.0, ts + off_only) for ts in wave2_secs]
        return shifted_secs, 70.0

    return wave2_secs, 110.0
def run_kodi_ai_sync(sub_path, video_url, out_path=None, addon=None, from_sec=0.0):
    if addon is None:
        addon = xbmcaddon.Addon()

    tgt_entries = read_active_subtitle(sub_path)
    if len(tgt_entries) < 8:
        xbmc.log("AI Sync: Subtitrare prea scurta sau invalida.", xbmc.LOGWARNING)
        return False, sub_path, "INVALID_SRT"

    if not out_path:
        base, ext = os.path.splitext(sub_path)
        out_path = base + "_synced" + (ext or ".srt")

    total_dur_est = tgt_entries[-1]["end"] + 120.0
    ai_anchors, anchor_mode = get_anchors_smart(tgt_entries, addon, from_sec=from_sec, target_lang_hint="en")
    if not ai_anchors:
        return False, sub_path, "NO_ANCHORS"

    target_secs = [
        float(a.get("start_ro") or a.get("start_src") or tgt_entries[int(a["idx"]) - 1]["start"])
        for a in ai_anchors
    ]

    url, headers = _parse_kodi_url(video_url)
    h = dict(headers)
    h["Range"] = "bytes=0-3145727"
    r = requests.get(url, headers=h, timeout=20, allow_redirects=True)
    r.raise_for_status()
    url = r.url
    cr = r.headers.get("Content-Range", "")
    file_size = int(cr.split("/")[-1]) if "/" in cr and cr.split("/")[-1].isdigit() else 0

    if r.content[:4] == b"\x1A\x45\xDF\xA3":
        extractor = MKVSurgicalExtractor(url, headers, file_size, r.content)
    else:
        extractor = MP4SurgicalExtractor(url, headers, file_size, r.content)

    all_tracks = extractor.probe_tracks()
    raw_text = [t for t in all_tracks if t.get("type") == 17]
    raw_audio = [t for t in all_tracks if t.get("type") == 2]

    piste_text = rank_reference_tracks(raw_text, preferred_lang="en")
    piste_audio = rank_reference_tracks(raw_audio, preferred_lang="en")

    split_idx = min(4, len(target_secs))
    w1_anc, w2_anc = ai_anchors[:split_idx], ai_anchors[split_idx:]
    w1_secs, w2_secs = target_secs[:split_idx], target_secs[split_idx:]

    for pista_sub in piste_text:
        try:
            ref_w1 = extractor.extract_windows(pista_sub, w1_secs, 65.0, total_dur_est, is_text=True)
            ref_entries = list(ref_w1)
            if w2_secs:
                w2_shifted, w2_rad = _predict_wave2_targets(tgt_entries, w1_anc, ref_w1, w2_secs)
                ref_w2 = extractor.extract_windows(pista_sub, w2_shifted, w2_rad, total_dur_est, is_text=True)
                ref_entries.extend(ref_w2)
            ref_entries.sort(key=lambda x: x["start"])

            if len(ref_entries) < 25:
                continue

            matched, total_a, changed, avg_off = align_and_check_subtitles(
                tgt_entries, ai_anchors, ref_entries, out_path, from_sec=from_sec
            )
            if matched >= 2:
                final_p = out_path if changed else sub_path
                xbmc.log("AI Sync TEXT OK: " + str(matched) + "/" + str(total_a), xbmc.LOGINFO)
                return True, final_p, "TEXT_" + anchor_mode
        except Exception as e:
            xbmc.log("AI Sync Text track error: " + repr(e), xbmc.LOGWARNING)

    deepgram_key = ""
    try:
        deepgram_key = addon.getSetting("deepgram_api_key").strip()
    except Exception:
        pass

    if not deepgram_key or not piste_audio:
        xbmc.log("AI Sync: Lipseste deepgram_api_key sau pista audio valida.", xbmc.LOGWARNING)
        return False, sub_path, "NO_AUDIO_OR_KEY"

    pista = piste_audio[0]
    try:
        win_w1 = extractor.extract_windows(pista, w1_secs, 65.0, total_dur_est, is_text=False)
        ref_w1 = transcribe_windows_parallel(win_w1, deepgram_key) if win_w1 else []
        ref_entries = list(ref_w1)

        if w2_secs:
            w2_shifted, w2_rad = _predict_wave2_targets(tgt_entries, w1_anc, ref_w1, w2_secs)
            win_w2 = extractor.extract_windows(pista, w2_shifted, w2_rad, total_dur_est, is_text=False)
            if win_w2:
                ref_entries.extend(transcribe_windows_parallel(win_w2, deepgram_key))

        ref_entries.sort(key=lambda x: x["start"])
        matched, total_a, changed, avg_off = align_and_check_subtitles(
            tgt_entries, ai_anchors, ref_entries, out_path, from_sec=from_sec
        )
        if matched >= 2:
            final_p = out_path if changed else sub_path
            xbmc.log("AI Sync AUDIO OK: " + str(matched) + "/" + str(total_a), xbmc.LOGINFO)
            return True, final_p, "AUDIO_" + anchor_mode
    except Exception as e:
        xbmc.log("AI Sync Audio error: " + repr(e), xbmc.LOGERROR)

    return False, sub_path, "FAILED"
def sync_active_subtitle(video_url, sub_path, addon=None, addon_profile_path=None, from_sec=0.0):
    if addon is None:
        addon = xbmcaddon.Addon()
    if not addon_profile_path:
        addon_profile_path = xbmcvfs.translatePath(addon.getAddonInfo("profile"))
    if not xbmcvfs.exists(addon_profile_path):
        xbmcvfs.mkdirs(addon_profile_path)

    base_name = os.path.splitext(os.path.basename(sub_path))[0]
    base_name = re.sub(r"\.ai\.sync$", "", base_name, flags=re.IGNORECASE)
    out_path = os.path.join(addon_profile_path, base_name + ".ai.sync.srt")

    ok, final_sub, metoda = run_kodi_ai_sync(
        sub_path=sub_path,
        video_url=video_url,
        out_path=out_path,
        addon=addon,
        from_sec=from_sec
    )

    if ok and final_sub == out_path and os.path.exists(out_path):
        return out_path, "Sincronizat ({0})!".format(metoda), True
    elif ok:
        return sub_path, "Subtitrarea este deja sincronizată ({0}).".format(metoda), False
    else:
        return sub_path, "Nu s-a putut sincroniza ({0}).".format(metoda), False
