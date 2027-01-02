import xbmc, xbmcgui, xbmcvfs, xbmcaddon
import os, re, json, urllib.parse, urllib.request, time, html, random
from threading import Thread, Lock

try:
    from . import uploader
except Exception:
    try:
        import uploader
    except Exception:
        uploader = None

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
]

def smart_wrap(text, limit=45):
    try:
        text = html.unescape(text)
    except Exception:
        pass
    if not text or '\n' in text or len(text) <= limit:
        return text
    if ' ' not in text:
        mid = len(text) // 2
        return text[:mid].strip() + '\n' + text[mid:].strip()
    words = text.split(' ')
    mid = len(text) // 2
    curr = 0
    for i, w in enumerate(words):
        curr += len(w) + 1
        if curr >= mid:
            return ' '.join(words[:i + 1]).strip() + '\n' + ' '.join(words[i + 1:]).strip()
    return text

class PerfectRocket:
    def __init__(self, target_lang):
        self.target_lang = "zh-CN" if target_lang == "zh" else target_lang
        self.results = {}
        self.failed_indices = set()
        self.lock = Lock()
        self.sep = " @@@ "
        self.br = " [n] "

    def _fetch_raw(self, text_batch):
        if not xbmc.Player().isPlaying():
            return ""
        q_encoded = urllib.parse.quote(text_batch)
        host = "translate.googleapis" + ".com"
        url = f"https://{host}/translate_a/single?client=gtx&sl=auto&tl={self.target_lang}&dt=t&q={q_encoded}"

        for attempt in range(3):
            if not xbmc.Player().isPlaying():
                break
            try:
                time.sleep(random.uniform(0.45, 0.95))
                req = urllib.request.Request(url, headers={'User-Agent': random.choice(USER_AGENTS)})
                with urllib.request.urlopen(req, timeout=10) as r:
                    data = json.loads(r.read().decode('utf-8'))
                    if isinstance(data, list) and data[0]:
                        return "".join([seg[0] for seg in data[0] if seg and seg[0]])
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    xbmc.log("[Robot2 GTX] Rate limit (429) - pauză 4s...", xbmc.LOGWARNING)
                    time.sleep(4.0 + attempt * 2.0)
                else:
                    time.sleep(1.0)
            except Exception:
                time.sleep(0.8)
        return ""

    def _process_recursive(self, lines, start_offset):
        if not lines or not xbmc.Player().isPlaying():
            return []
        batch_text = self.sep.join([l.replace('\n', self.br).strip() for l in lines])
        translated = self._fetch_raw(batch_text)
        parts = [p.strip() for p in re.split(r'\s*@@@\s*', translated) if p.strip()]
        if len(parts) == len(lines):
            final = []
            for p in parts:
                clean = re.sub(r'\s*\[[nN]\]\s*|<br\s*/?>', '\n', p)
                clean = "\n".join([line.strip() for line in clean.split('\n') if line.strip()])
                final.append(smart_wrap(clean))
            return final
        if len(lines) > 1 and xbmc.Player().isPlaying():
            mid = len(lines) // 2
            return self._process_recursive(lines[:mid], start_offset) + \
                   self._process_recursive(lines[mid:], start_offset + mid)
        else:
            txt = lines[0] if isinstance(lines, list) else lines
            res = self._fetch_raw(txt.replace('\n', self.br))
            if res:
                clean = re.sub(r'\s*\[[nN]\]\s*|<br\s*/?>', '\n', res)
                return [smart_wrap(clean)]
            else:
                with self.lock:
                    self.failed_indices.add(start_offset)
                return [txt]

    def worker(self, start_idx, chunk):
        if not xbmc.Player().isPlaying():
            return
        res = self._process_recursive(chunk, start_idx)
        with self.lock:
            for i, line in enumerate(res):
                self.results[start_idx + i] = line
def run_translation(sub_addon_id):
    _addon = xbmcaddon.Addon(sub_addon_id)
    if _addon.getSetting('robot_activat') != 'true':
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

    profile_path = xbmcvfs.translatePath('special://profile/addon_data/%s/' % sub_addon_id)
    _, files = xbmcvfs.listdir(profile_path)
    srt_files = [
        f for f in files
        if f.lower().endswith('.srt')
        and not (f.startswith('Google-') or f.startswith('Gemini-') or f.startswith('Lingva-') or f.startswith('DeepL-'))
    ]
    if not srt_files:
        return

    orig_full_name = srt_files[0]
    sub_path = os.path.join(profile_path, orig_full_name)
    base_name = orig_full_name.rsplit('.', 1)[0]
    final_name = "Lingva-{}.{}.srt".format(base_name, target_lang)
    output_path = os.path.join(profile_path, final_name)

    if uploader:
        cale_cloud = uploader.get_folder_grup()
        auth = uploader.koofr_get_auth()
        koofr_host = "app.koofr" + ".net"
        remote_url = "https://{}/dav/Koofr/Subtitrari/{}/{}".format(
            koofr_host, cale_cloud, urllib.parse.quote(final_name)
        )
        try:
            req_c = urllib.request.Request(remote_url, method='GET', headers={"Authorization": auth})
            with urllib.request.urlopen(req_c, timeout=10) as r:
                if r.getcode() == 200:
                    xbmc.executebuiltin('Notification("Cloud", "Subtitrare găsită!", 2000)')
                    with xbmcvfs.File(output_path, 'wb') as f_o:
                        f_o.write(r.read())
                    xbmc.Player().setSubtitles(output_path)
                    return
        except Exception:
            pass

    try:
        f = xbmcvfs.File(sub_path)
        content = f.read()
        f.close()

        pattern = re.compile(r'(\d+)\r?\n(\d{2}:\d{2}:\d{2},\d{3} --> \d{2}:\d{2}:\d{2},\d{3})\r?\n([\s\S]*?)(?=\r?\n\r?\n|$)')
        blocks = pattern.findall(content)
        original_texts = [re.sub(r'<[^>]*>', '', b[2]).strip() for b in blocks]
        rocket = PerfectRocket(target_lang)

        def sync_player(curr_count):
            if not xbmc.Player().isPlaying():
                return
            srt_output = ""
            with rocket.lock:
                for k in range(len(blocks)):
                    idx, timing, _ = blocks[k]
                    t_text = rocket.results.get(k, original_texts[k])
                    srt_output += f"{idx}\n{timing}\n{t_text}\n\n"
            with xbmcvfs.File(output_path, 'wb') as f_out:
                f_out.write(bytearray(srt_output.encode('utf-8-sig')))
            xbmc.Player().setSubtitles(output_path)
            xbmc.executebuiltin('Notification("Google Free", "Linii: {}/{}", 1200)'.format(curr_count, len(original_texts)))

        i, total = 0, len(original_texts)
        for _ in range(3):
            if i < total and xbmc.Player().isPlaying():
                chunk = original_texts[i:i + 15]
                rocket.worker(i, chunk)
                i += len(chunk)
                sync_player(i)

        batch_size = 15
        while i < total and xbmc.Player().isPlaying():
            threads = []
            for _ in range(2):
                if i >= total or not xbmc.Player().isPlaying():
                    break
                t = Thread(target=rocket.worker, args=(i, original_texts[i:i + batch_size]))
                threads.append(t)
                t.start()
                i += batch_size
            for t in threads:
                t.join()
            if xbmc.Player().isPlaying():
                sync_player(i)

        if xbmc.Player().isPlaying() and uploader:
            Thread(target=uploader.upload_now, args=(output_path, final_name)).start()
    except Exception as e:
        xbmc.log(f"Robot2 GTX Error: {str(e)}", xbmc.LOGERROR)
