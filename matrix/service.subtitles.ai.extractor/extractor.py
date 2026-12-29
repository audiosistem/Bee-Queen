import re
import struct
import urllib.parse
import requests
import xbmc, xbmcaddon

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Kodi/21.0"
PURE_PROBE_CACHE = {}

def get_deepgram_key():
    try:
        return xbmcaddon.Addon().getSetting("deepgram_api_key").strip()
    except Exception:
        return ""

def get_deepgram_balance_text(dg_key):
    """Verifică cheia și returnează creditul rămas formatat pentru bara de progres."""
    if not dg_key:
        return "Lipsă cheie!"
    try:
        domeniu = "api." + "deepgram.com"
        headers = {"Authorization": "Token " + dg_key}
        r_proj = requests.get("https://" + domeniu + "/v1/projects", headers=headers, timeout=6)
        if r_proj.status_code == 401:
            return "EROARE: Cheie invalidă!"
        if r_proj.status_code == 200:
            projects = r_proj.json().get("projects", [])
            if projects:
                pid = projects[0]["project_id"]
                r_bal = requests.get("https://" + domeniu + "/v1/projects/" + pid + "/balances", headers=headers, timeout=6)
                if r_bal.status_code == 200:
                    bals = r_bal.json().get("balances", [])
                    if bals:
                        amt = float(bals[0].get("amount", 0.0))
                        ore = int(amt / 0.26)
                        return "Credit: {0:.2f}$ (~{1}h)".format(amt, ore)
        return "Cheie OK"
    except Exception:
        return "Cheie OK"

def format_srt_time(seconds):
    if seconds < 0:
        seconds = 0.0
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int(round((seconds - int(seconds)) * 1000))
    if millis >= 1000:
        millis = 999
    return "{0:02d}:{1:02d}:{2:02d},{3:03d}".format(hrs, mins, secs, millis)

def build_clean_srt_from_words(res_json, max_chars_per_line=42, max_lines=2):
    """Generează SRT cu maxim 2 rânduri și pauză garantată de 80ms între replici."""
    try:
        channels = res_json.get("results", {}).get("channels", [])
        words = channels[0]["alternatives"][0].get("words", [])
    except Exception:
        words = []

    if not words:
        return ""

    max_block_chars = max_chars_per_line * max_lines
    blocks = []
    current_words = []
    current_len = 0

    for w in words:
        word_text = (w.get("punctuated_word") or w.get("word", "")).strip()
        if not word_text:
            continue

        added_len = len(word_text) + (1 if current_words else 0)
        ends_sentence = current_words and (current_words[-1].get("punctuated_word", "").endswith((".", "?", "!")))
        long_pause = current_words and (w["start"] - current_words[-1]["end"] > 0.65)

        if current_words and (current_len + added_len > max_block_chars or (ends_sentence and current_len > 28) or long_pause):
            blocks.append(current_words)
            current_words = [w]
            current_len = len(word_text)
        else:
            current_words.append(w)
            current_len += added_len

    if current_words:
        blocks.append(current_words)

    intervals = []
    for b_words in blocks:
        s_sec = float(b_words[0]["start"])
        e_sec = float(b_words[-1]["end"])
        if e_sec <= s_sec + 0.3:
            e_sec = s_sec + 0.8
        full_text = " ".join((x.get("punctuated_word") or x.get("word", "")).strip() for x in b_words)
        intervals.append([s_sec, e_sec, full_text])

    GAP = 0.08
    for i in range(len(intervals) - 1):
        curr_start, curr_end, _ = intervals[i]
        next_start = intervals[i + 1][0]

        if curr_end > next_start - GAP:
            curr_end = next_start - GAP
            if curr_end <= curr_start + 0.15:
                curr_end = max(curr_start + 0.15, next_start - 0.02)
                if intervals[i + 1][0] <= curr_end:
                    intervals[i + 1][0] = curr_end + 0.02
            intervals[i][1] = curr_end

    srt_output = []
    for idx, (s_sec, e_sec, full_text) in enumerate(intervals, start=1):
        if len(full_text) > max_chars_per_line:
            mid = len(full_text) // 2
            split_idx = full_text.find(" ", mid)
            if split_idx == -1 or split_idx > max_chars_per_line + 8:
                split_idx = full_text.rfind(" ", 0, max_chars_per_line + 1)
            if split_idx != -1:
                full_text = full_text[:split_idx].strip() + "\n" + full_text[split_idx + 1:].strip()

        srt_output.append("{0}\n{1} --> {2}\n{3}\n".format(
            idx, format_srt_time(s_sec), format_srt_time(e_sec), full_text
        ))

    return "\n".join(srt_output) + "\n"

def _parse_kodi_url(raw_url):
    headers = {
        "User-Agent": USER_AGENT,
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

def _parse_aac_config(codec_private):
    if len(codec_private) >= 2:
        b0, b1 = codec_private[0], codec_private[1]
        obj_type = (b0 >> 3) & 0x1F
        sr_idx = ((b0 & 0x07) << 1) | ((b1 >> 7) & 0x01)
        channels = (b1 >> 3) & 0x0F
        return max(0, obj_type - 1), sr_idx, channels
    return 1, 3, 2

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
        head = codec_private if codec_private.startswith(b"OpusHead") else (
            b"OpusHead\x01\x02\x38\x01\x80\xbb\x00\x00\x00\x00\x00"
        )
        self._write_page(head, 0x02, 0)
        self._write_page(b"OpusTags\x04\x00\x00\x00Kodi\x00\x00\x00\x00", 0x00, 0)

    @staticmethod
    def _ogg_crc(data):
        crc = 0
        for b in data:
            crc ^= (b << 24)
            for _ in range(8):
                crc = (((crc << 1) ^ 0x04C11DB7) if (crc & 0x80000000) else (crc << 1)) & 0xFFFFFFFF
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
        crc = self._ogg_crc(header + seg_table + packet)
        self.out.extend(header[:22] + struct.pack("<I", crc) + header[26:] + seg_table + packet)

    def add_packet(self, packet):
        self.granule += 960
        self._write_page(packet, 0x00, self.granule)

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
        return [payload[1 + i * frame_sz: 1 + (i + 1) * frame_sz] for i in range(num_frames)]
    elif lacing == 3:
        b0 = payload[pos]
        v_len = 1
        m = 0x80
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
            v_len = 1
            m = 0x80
            while not (b0 & m) and v_len <= 4:
                m >>= 1
                v_len += 1
            diff = b0 & ~m
            for i in range(1, v_len):
                diff = (diff << 8) | payload[pos + i]
            pos += v_len
            bias = (1 << (7 * v_len - 1)) - 1
            prev_sz += (diff - bias)
            sizes.append(prev_sz)

    frames = []
    for s in sizes:
        frames.append(payload[pos:pos + s])
        pos += s
    frames.append(payload[pos:])
    return frames

def _probe_mkv_tracks(buf):
    pos = 0
    CONTAINERS = {0x18538067, 0x1654AE6B, 0xAE}
    tracks = []
    curr = {}
    while pos < len(buf):
        elem_id, pos = _read_vint(buf, pos, False)
        if elem_id is None:
            break
        elem_size, pos = _read_vint(buf, pos, True)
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
                curr = {"lang": "unk", "name": "", "priv": b"", "container": "MKV"}
            continue
        if elem_size < 8192 and (pos + elem_size) <= len(buf):
            raw = buf[pos:pos + elem_size]
            if elem_id == 0xD7:
                curr["index"] = int.from_bytes(raw, "big")
            elif elem_id == 0x83:
                curr["type"] = int.from_bytes(raw, "big")
            elif elem_id == 0x86:
                curr["codec"] = raw.decode("utf-8", errors="ignore")
            elif elem_id == 0x63A2:
                curr["priv"] = raw
            elif elem_id == 0x22B59C:
                curr["lang"] = raw.decode("utf-8", errors="ignore").strip("\x00") or "unk"
            elif elem_id == 0x536E:
                curr["name"] = raw.decode("utf-8", errors="ignore").strip("\x00")
        pos += elem_size
    return tracks

def _iter_mp4_boxes(data):
    pos = 0
    while pos + 8 <= len(data):
        size = struct.unpack(">I", data[pos:pos+4])[0]
        btype = data[pos+4:pos+8]
        hdr = 8
        if size == 1 and pos + 16 <= len(data):
            size = struct.unpack(">Q", data[pos+8:pos+16])[0]
            hdr = 16
        if size < hdr or pos + size > len(data):
            break
        yield btype, data[pos + hdr : pos + size]
        pos += size

def _probe_mp4_tracks(url, headers, file_size, first_chunk):
    moov_data = b""
    pos = 0
    while pos + 8 <= len(first_chunk):
        size = struct.unpack(">I", first_chunk[pos:pos+4])[0]
        btype = first_chunk[pos+4:pos+8]
        hdr = 8
        if size == 1 and pos + 16 <= len(first_chunk):
            size = struct.unpack(">Q", first_chunk[pos+8:pos+16])[0]
            hdr = 16
        if size < hdr:
            break
        if btype == b"moov":
            if pos + size <= len(first_chunk):
                moov_data = first_chunk[pos + hdr : pos + size]
            else:
                h = dict(headers)
                h["Range"] = "bytes={0}-{1}".format(pos + hdr, pos + size - 1)
                moov_data = requests.get(url, headers=h, timeout=20).content
            break
        pos += size

    if not moov_data and file_size > 0:
        h = dict(headers)
        h["Range"] = "bytes={0}-{1}".format(max(0, file_size - 8388608), file_size - 1)
        tail = requests.get(url, headers=h, timeout=20).content
        idx = tail.find(b"moov")
        if idx >= 4:
            size = struct.unpack(">I", tail[idx-4:idx])[0]
            moov_data = tail[idx+4 : idx - 4 + size]

    tracks = []
    t_idx = 0
    for btype, bdata in _iter_mp4_boxes(moov_data):
        if btype != b"trak":
            continue
        t_idx += 1
        t_info = {"index": t_idx, "type": 0, "lang": "unk", "codec": "aac", "name": "", "priv": b"", "container": "MP4", "stsz": [], "stco": [], "stsc": []}
        for t_sub, t_val in _iter_mp4_boxes(bdata):
            if t_sub == b"mdia":
                for m_sub, m_val in _iter_mp4_boxes(t_val):
                    if m_sub == b"mdhd" and len(m_val) >= 24:
                        ver = m_val[0]
                        lb = struct.unpack(">H", m_val[20:22] if ver == 0 else m_val[32:34])[0]
                        t_info["lang"] = "{0}{1}{2}".format(chr(((lb>>10)&31)+96), chr(((lb>>5)&31)+96), chr((lb&31)+96))
                    elif m_sub == b"hdlr" and len(m_val) >= 12 and m_val[8:12] == b"soun":
                        t_info["type"] = 2
                    elif m_sub == b"minf":
                        for minf_s, minf_v in _iter_mp4_boxes(m_val):
                            if minf_s == b"stbl":
                                for s_t, s_v in _iter_mp4_boxes(minf_v):
                                    if s_t == b"stsd" and len(s_v) >= 16:
                                        entry = s_v[8:]
                                        t_info["codec"] = entry[4:8].decode("ascii", errors="ignore")
                                        esds = entry.find(b"esds")
                                        if esds != -1:
                                            dec = entry[esds:].find(b"\x05")
                                            if dec != -1 and esds + dec + 4 <= len(entry):
                                                t_info["priv"] = entry[esds + dec + 2 : esds + dec + 4]
                                    elif s_t == b"stsz" and len(s_v) >= 12:
                                        ssz, cnt = struct.unpack(">II", s_v[4:12])
                                        t_info["stsz"] = [ssz] * cnt if ssz > 0 else list(struct.unpack(">{0}I".format(cnt), s_v[12:12+cnt*4]))
                                    elif s_t == b"stco" and len(s_v) >= 8:
                                        cnt = struct.unpack(">I", s_v[4:8])[0]
                                        t_info["stco"] = list(struct.unpack(">{0}I".format(cnt), s_v[8:8+cnt*4]))
                                    elif s_t == b"co64" and len(s_v) >= 8:
                                        cnt = struct.unpack(">I", s_v[4:8])[0]
                                        t_info["stco"] = list(struct.unpack(">{0}Q".format(cnt), s_v[8:8+cnt*8]))
                                    elif s_t == b"stsc" and len(s_v) >= 8:
                                        cnt = struct.unpack(">I", s_v[4:8])[0]
                                        t_info["stsc"] = [struct.unpack(">III", s_v[8+i*12:20+i*12])[:2] for i in range(cnt)]
        if t_info["type"] == 2:
            tracks.append(t_info)
    return tracks

def _parse_sub_block(block_raw, target_num, cluster_tc, duration_ticks, tc_scale, srt_entries):
    first_b = block_raw[0]
    v_len = 1
    m = 0x80
    while not (first_b & m) and v_len <= 4:
        m >>= 1
        v_len += 1
    t_num = first_b & ~m
    for i in range(1, v_len):
        t_num = (t_num << 8) | block_raw[i]

    if t_num != target_num or len(block_raw) <= v_len + 3:
        return

    rel_tc = int.from_bytes(block_raw[v_len : v_len + 2], "big", signed=True)
    text = block_raw[v_len + 3 :].decode("utf-8", errors="ignore").strip("\x00").strip()
    text = re.sub(r'\{[^}]*\}', '', text)
    if not text:
        return

    scale_sec = tc_scale / 1000000000.0
    start_sec = (cluster_tc + rel_tc) * scale_sec
    end_sec = start_sec + (duration_ticks * scale_sec)
    srt_entries.append((start_sec, end_sec, text))

def _pure_extract_generator(meta, track_info):
    url = meta["url"]
    headers = meta["headers"]
    file_size = meta["file_size"]
    container = meta["container"]
    target_num = track_info["index"]
    track_type = track_info.get("type", 2)
    codec = track_info.get("codec", "").upper()
    priv = track_info.get("priv", b"")

    # A. Subtitrare text MKV
    if track_type == 17:
        buf = bytearray()
        downloaded = 0
        last_report_pct = 5
        current_cluster_tc = 0
        timecode_scale = 1000000
        srt_entries = []
        CONTAINERS = {0x18538067, 0x1654AE6B, 0xAE, 0x1F43B675, 0xA0, 0x1549A966}
        in_block_group = False
        bg_block_data = None

        with requests.get(url, headers=headers, stream=True, timeout=(30, 180)) as r:
            r.raise_for_status()
            for chunk in r.iter_content(chunk_size=2097152):
                if not chunk:
                    continue
                buf.extend(chunk)
                downloaded += len(chunk)
                pos = 0
                buf_len = len(buf)
                while pos < buf_len - 16:
                    elem_id, next_pos = _read_vint(buf, pos, False)
                    if elem_id is None:
                        break
                    elem_size, data_pos = _read_vint(buf, next_pos, True)
                    if elem_size is None:
                        break
                    if elem_id in CONTAINERS:
                        if elem_id == 0xA0:
                            in_block_group = True
                            bg_block_data = None
                        pos = data_pos
                        continue
                    if data_pos + elem_size > buf_len:
                        break
                    if elem_id == 0x2AD7B1 and elem_size <= 8:
                        timecode_scale = int.from_bytes(buf[data_pos : data_pos + elem_size], "big")
                    elif elem_id == 0xE7 and elem_size <= 8:
                        current_cluster_tc = int.from_bytes(buf[data_pos : data_pos + elem_size], "big")
                    elif elem_id in (0xA1, 0xA3) and elem_size > 4:
                        block_raw = bytes(buf[data_pos : data_pos + elem_size])
                        if elem_id == 0xA1 and in_block_group:
                            bg_block_data = block_raw
                        else:
                            _parse_sub_block(block_raw, target_num, current_cluster_tc, 3000, timecode_scale, srt_entries)
                    elif elem_id == 0x9B and in_block_group and elem_size <= 8:
                        bg_duration = int.from_bytes(buf[data_pos : data_pos + elem_size], "big")
                        if bg_block_data is not None:
                            _parse_sub_block(bg_block_data, target_num, current_cluster_tc, bg_duration, timecode_scale, srt_entries)
                            bg_block_data = None
                            in_block_group = False
                    pos = data_pos + elem_size
                if pos > 0:
                    del buf[:pos]
                if file_size > 0:
                    pct = 15 + int((downloaded / file_size) * 75)
                    if pct >= last_report_pct + 5:
                        last_report_pct = pct
                        yield "PROG_AI:{0}:Extragere subtitrare text: {1}%\n".format(min(95, pct), min(95, pct))

        srt_lines = []
        for idx, (s_sec, e_sec, txt) in enumerate(srt_entries, start=1):
            srt_lines.append("{0}\n{1} --> {2}\n{3}\n".format(idx, format_srt_time(s_sec), format_srt_time(e_sec), txt))
        yield ("RESULT_SRT", "\n".join(srt_lines) + "\n")
        return

    # B. Audio MP4
    if container == "MP4":
        stsz, stco, stsc = track_info["stsz"], track_info["stco"], track_info["stsc"]
        samples = []
        s_idx = 0
        for c_idx in range(len(stco)):
            spc = 1
            for fc, s_per_c in stsc:
                if (c_idx + 1) >= fc:
                    spc = s_per_c
                else:
                    break
            off = stco[c_idx]
            for _ in range(spc):
                if s_idx >= len(stsz):
                    break
                samples.append((off, stsz[s_idx]))
                off += stsz[s_idx]
                s_idx += 1

        groups = []
        if samples:
            gs, gsz = samples[0]
            ge = gs + gsz
            gi = [(gs, gsz)]
            for off, sz in samples[1:]:
                if (off + sz - gs) < 8388608:
                    ge = off + sz
                    gi.append((off, sz))
                else:
                    groups.append((gs, ge, gi))
                    gs, ge, gi = off, off + sz, [(off, sz)]
            groups.append((gs, ge, gi))

        sess = requests.Session()
        sess.headers.update(headers)
        is_aac = "MP4A" in codec
        adts_params = _parse_aac_config(priv)
        out = bytearray()

        for idx, (gs, ge, gi) in enumerate(groups):
            r = sess.get(url, headers={"Range": "bytes={0}-{1}".format(gs, ge - 1)}, timeout=(30, 180))
            r.raise_for_status()
            blob = r.content
            for off, sz in gi:
                fr = blob[off - gs : off - gs + sz]
                if is_aac:
                    out.extend(_make_adts_header(len(fr), *adts_params))
                out.extend(fr)
            pct = 10 + int((idx + 1) / max(1, len(groups)) * 75)
            yield "PROG_AI:{0}:Extragere sunet MP4: {1}%\n".format(pct, pct)

        yield ("RESULT", bytes(out))
        return
    # C. Audio MKV
    is_aac = "AAC" in codec
    is_opus = "OPUS" in codec
    adts_params = _parse_aac_config(priv)
    opus_muxer = _SimpleOggOpusMuxer(priv) if is_opus else None
    out = bytearray()

    buf = bytearray()
    downloaded = 0
    last_report_pct = 5
    CONTAINERS = {0x18538067, 0x1654AE6B, 0xAE, 0x1F43B675, 0xA0}

    with requests.get(url, headers=headers, stream=True, timeout=(30, 180)) as r:
        r.raise_for_status()
        for chunk in r.iter_content(chunk_size=2097152):
            if not chunk:
                continue
            buf.extend(chunk)
            downloaded += len(chunk)
            pos = 0
            buf_len = len(buf)
            while pos < buf_len - 16:
                elem_id, next_pos = _read_vint(buf, pos, False)
                if elem_id is None:
                    break
                elem_size, data_pos = _read_vint(buf, next_pos, True)
                if elem_size is None:
                    break
                if elem_id in CONTAINERS:
                    pos = data_pos
                    continue
                if data_pos + elem_size > buf_len:
                    break
                if elem_id in (0xA3, 0xA1) and elem_size > 4:
                    first_b = buf[data_pos]
                    v_len = 1
                    m = 0x80
                    while not (first_b & m) and v_len <= 4:
                        m >>= 1
                        v_len += 1
                    t_num = first_b & ~m
                    for i in range(1, v_len):
                        t_num = (t_num << 8) | buf[data_pos + i]
                    if t_num == target_num:
                        flags = buf[data_pos + v_len + 2]
                        lacing = (flags >> 1) & 0x03
                        payload = bytes(buf[data_pos + v_len + 3 : data_pos + elem_size])
                        for fr in _unpack_lacing(payload, lacing):
                            if is_opus:
                                opus_muxer.add_packet(fr)
                            elif is_aac:
                                out.extend(_make_adts_header(len(fr), *adts_params))
                                out.extend(fr)
                            else:
                                out.extend(fr)
                pos = data_pos + elem_size
            if pos > 0:
                del buf[:pos]
            if file_size > 0:
                pct = 10 + int((downloaded / file_size) * 75)
                if pct >= last_report_pct + 4:
                    last_report_pct = pct
                    yield "PROG_AI:{0}:Extragere sunet din film: {1}%\n".format(min(85, pct), min(85, pct))

    final_audio = bytes(opus_muxer.out) if is_opus else bytes(out)
    yield ("RESULT", final_audio)

# ==============================================================================
# 🎯 FUNCȚII PUBLICE APELATE DE SERVICE.PY (100% PYTHON PUR - ZERO FFMPEG)
# ==============================================================================
def probe_video(video_url):
    try:
        clean_url, headers = _parse_kodi_url(video_url)
        h_probe = dict(headers)
        h_probe["Range"] = "bytes=0-1048575"
        r = requests.get(clean_url, headers=h_probe, timeout=20, allow_redirects=True)
        r.raise_for_status()
        clean_url = r.url

        cr = r.headers.get("Content-Range", "")
        file_size = int(cr.split("/")[-1]) if ("/" in cr and cr.split("/")[-1].isdigit()) else 0
        first_chunk = r.content

        if first_chunk.startswith(b"\x1A\x45\xDF\xA3"):
            container = "MKV"
            raw_tracks = _probe_mkv_tracks(first_chunk)
        elif b"ftyp" in first_chunk[:32]:
            container = "MP4"
            raw_tracks = _probe_mp4_tracks(clean_url, headers, file_size, first_chunk)
        else:
            return {"ok": False, "message": "Format necunoscut (nu este MKV sau MP4)"}

        all_tracks = []
        are_cheie_dg = bool(get_deepgram_key())
        tracks_map = {}

        for t in raw_tracks:
            idx = t["index"]
            cname = t.get("codec", "unknown")
            lang = t.get("lang") or "unk"
            title = t.get("name", "")
            tracks_map[str(idx)] = t

            if t.get("type") == 17:
                all_tracks.append({
                    "index": idx,
                    "codec_name": cname,
                    "tags": {"language": lang, "title": title}
                })
            elif t.get("type") == 2 and are_cheie_dg:
                all_tracks.append({
                    "index": idx,
                    "codec_name": "audio-" + cname,
                    "tags": {
                        "language": lang,
                        "title": "AUDIO AI ({0})".format(title or cname)
                    }
                })

        PURE_PROBE_CACHE[video_url] = {
            "url": clean_url,
            "headers": headers,
            "file_size": file_size,
            "container": container,
            "tracks": tracks_map
        }
        return {"ok": True, "found": bool(all_tracks), "all_tracks": all_tracks}
    except Exception as e:
        xbmc.log("Pure probe error: " + str(e), xbmc.LOGERROR)
        return {"ok": False, "message": str(e)}

def extract_subtitle(v_url, t_idx="0"):
    try:
        meta = PURE_PROBE_CACHE.get(v_url)
        if not meta:
            probe_video(v_url)
            meta = PURE_PROBE_CACHE.get(v_url)
        track_info = meta["tracks"][str(t_idx)]
        yield "PROG_AI:10:Pornire extragere subtitrare text...\n"
        final_srt = ""
        for item in _pure_extract_generator(meta, track_info):
            if isinstance(item, tuple) and item[0] == "RESULT_SRT":
                final_srt = item[1]
            else:
                yield item
        if final_srt.strip():
            yield "SRT_START\n"
            yield final_srt
    except Exception as e:
        xbmc.log("Pure extract text error: " + str(e), xbmc.LOGERROR)

def extract_audio_ai(v_url, t_idx="0"):
    try:
        dg_key = get_deepgram_key()
        if not dg_key:
            yield "PROG_AI:0:Eroare! Lipseste cheia Deepgram in setari!\n"
            xbmc.sleep(2000)
            return

        yield "PROG_AI:1:Verificare cheie si credit Deepgram...\n"
        info_credit = get_deepgram_balance_text(dg_key)
        if "invalidă" in info_credit:
            yield "PROG_AI:0:EROARE: Cheia Deepgram este invalida!\n"
            xbmc.sleep(3000)
            return

        yield "PROG_CREDIT:{0}\n".format(info_credit)

        meta = PURE_PROBE_CACHE.get(v_url)
        if not meta:
            probe_video(v_url)
            meta = PURE_PROBE_CACHE.get(v_url)
        track_info = meta["tracks"][str(t_idx)]
        yield "PROG_AI:5:Pornire extragere sunet...\n"
        audio_bytes = b""
        for item in _pure_extract_generator(meta, track_info):
            if isinstance(item, tuple) and item[0] == "RESULT":
                audio_bytes = item[1]
            else:
                yield item

        if not audio_bytes or len(audio_bytes) < 1000:
            return

        marime_mb = len(audio_bytes) / (1024 * 1024)
        yield "PROG_AI:88:Transcriere vocala ({0:.1f} MB) cu Deepgram...\n".format(marime_mb)
        domeniu = "api." + "deepgram.com"
        url = "https://" + domeniu + "/v1/listen?model=nova-3&smart_format=true&detect_language=true&utterances=true&utt_split=0.8"
        headers = {"Authorization": "Token " + dg_key, "Content-Type": "application/octet-stream"}

        res = requests.post(url, headers=headers, data=audio_bytes, timeout=(300, 300))
        if res.status_code == 200:
            yield "PROG_AI:98:Generare fisier SRT...\n"
            final_srt = build_clean_srt_from_words(res.json(), max_chars_per_line=42, max_lines=2)
            if final_srt.strip():
                yield "SRT_START\n"
                yield final_srt
        else:
            xbmc.log("Deepgram error: " + str(res.text), xbmc.LOGERROR)
    except Exception as e:
        xbmc.log("Extract audio AI error: " + str(e), xbmc.LOGERROR)
