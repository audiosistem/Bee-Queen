import os, sys, xbmc, xbmcaddon, xbmcgui, xbmcplugin, xbmcvfs, requests, threading, re, unicodedata, base64, urllib.request, urllib.parse
from urllib.parse import unquote, urlencode, parse_qsl

__addon__ = xbmcaddon.Addon()
__id__ = __addon__.getAddonInfo('id')
lib_path = xbmcvfs.translatePath(os.path.join(__addon__.getAddonInfo('path'), 'resources', 'lib'))
if lib_path not in sys.path: sys.path.append(lib_path)

for mod in ['robot', 'robot2', 'robot3', 'robot4', 'loader']:
    try: globals()[mod] = __import__(mod)
    except: xbmc.log(f"{mod.upper()} LIB NOT FOUND", xbmc.LOGERROR)

HANDLE = int(sys.argv[1]) if len(sys.argv) > 1 else 0
LANGS = ["ro", "en", "es", "fr", "de", "it", "hu", "pt", "ru", "tr", "bg", "el", "pl", "cs", "nl", "uk", "sv", "da", "no", "fi", "sk", "sl", "lt", "lv", "et", "ar", "zh", "ja", "ko", "he", "id", "vi", "th"]
ISO_MAP = {"ro": "rum", "en": "eng", "es": "spa", "fr": "fre", "de": "ger", "it": "ita", "hu": "hun", "pt": "por", "ru": "rus", "tr": "tur", "bg": "bul", "el": "ell", "pl": "pol", "cs": "cze", "nl": "dut", "uk": "ukr", "sv": "swe", "da": "dan", "no": "nor", "fi": "fin", "sk": "slo", "sl": "slv", "lt": "lit", "lv": "lav", "et": "est", "ar": "ara", "zh": "chi", "ja": "jpn", "ko": "kor", "he": "heb", "id": "ind", "vi": "vie", "th": "tha"}
LANG_NAMES = {"ro": "Romanian", "en": "English", "es": "Spanish", "fr": "French", "de": "German", "it": "Italian", "hu": "Hungarian", "pt": "Portuguese", "ru": "Russian", "tr": "Turkish", "bg": "Bulgarian", "el": "Greek", "pl": "Polish", "cs": "Czech", "nl": "Dutch", "uk": "Ukrainian", "sv": "Swedish", "da": "Danish", "no": "Norwegian", "fi": "Finnish", "sk": "Slovak", "sl": "Slovenian", "lt": "Lithuanian", "lv": "Latvian", "et": "Estonian", "ar": "Arabic", "zh": "Chinese", "ja": "Japanese", "ko": "Korean", "he": "Hebrew", "id": "Indonesian", "vi": "Vietnamese", "th": "Thai"}

def vtt_to_srt(vtt_text):
    lines = vtt_text.replace('\r\n', '\n').split('\n')
    srt_lines, counter = [], 1
    for line in lines:
        if any(k in line for k in ("WEBVTT", "Kind:", "Language:")): continue
        if ' --> ' in line:
            srt_lines.extend([str(counter), line.replace('.', ',')])
            counter += 1
        elif line.strip() or (srt_lines and srt_lines[-1] != ""):
            srt_lines.append(line)
    return '\n'.join(srt_lines)

def normalize_fonts(text):
    return "".join([c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c)]) if text else ""

def clean_filename(text):
    if not text: return "subtitle"
    text = re.sub(r'[\\/*?:"<>|]', '', normalize_fonts(text))
    if text.lower().endswith(('.srt', '.vtt')): text = text[:-4]
    return re.sub(r'[^a-zA-Z0-9\s\.\-\(\)\[\]]', '', text).strip()

def is_forced(item, sub_name):
    # 1. Forced (doar replici străine)
    if str(item.get('SubForeignPartsOnly', '0')) == '1':
        return True
    
    # 2. Fișiere goale / reclame (sub 500 bytes, când API-ul oferă dimensiunea)
    try:
        sub_size = int(item.get('SubSize') or 0)
        if 0 < sub_size < 500:
            return True
    except:
        pass

    # 3. Cuvinte-cheie inutile: Forced, Sample, Trailer, Commentary, formate non-text
    txt = f"{sub_name} {item.get('MovieReleaseName', '')} {item.get('InfoOther', '')}".lower()
    bad_tags = (
        "forced", ".for.", "_for_", "[forced]", "(forced)", "foreign parts",
        "sample", "trailer", "teaser",
        "commentary", "comentariu",
        ".idx", ".sup"
    )
    return any(t in txt for t in bad_tags)


def is_multi_cd(item, sub_name, video_file_lower):
    try:
        if int(item.get('SubSumCD', 1) or 1) > 1: return True
    except: pass
    if not re.search(r'(?:cd|disc|disk|part)[\s\._-]*[1-9]', video_file_lower):
        if re.search(r'(?:^|[\s\._\-\(\[])(?:cd|disc|disk|part)[\s\._-]*[1-9](?:$|[\s\._\-\)\]])', sub_name.lower()):
            return True
    return False
def search(manual_query=None):
    video_path = xbmc.Player().getPlayingFile().lower()
    video_file = unquote(video_path).split('/')[-1].split('\\')[-1].lower()

    win = xbmcgui.Window(10000)
    imdb_raw = xbmc.getInfoLabel("VideoPlayer.IMDBNumber") or xbmc.getInfoLabel("ListItem.Property(imdb_id)") or win.getProperty('imdb_id') or win.getProperty('IMDb_ID')
    imdb_clean = imdb_raw.replace('tt', '') if imdb_raw else ""
    imdb_id = f"tt{imdb_clean}" if imdb_clean else "unknown"
    show_title = xbmc.getInfoLabel("VideoPlayer.TVShowTitle")
    title_raw = show_title or xbmc.getInfoLabel("VideoPlayer.OriginalTitle") or xbmc.getInfoLabel("VideoPlayer.Title")
    season = xbmc.getInfoLabel("VideoPlayer.Season") or win.getProperty('season')
    episode = xbmc.getInfoLabel("VideoPlayer.Episode") or win.getProperty('episode')
    ym = re.search(r'\d{4}', xbmc.getInfoLabel("VideoPlayer.Year"))
    ep_year = ym.group(0) if ym else "0000"

    ignore_words = {'mkv', 'mp4', 'avi', 'srt', 'sub', 'the', 'and', 'a', 'of', 'in', 'to', 'ro', 'en', 'eng', 'rom', 'http', 'https', 'plugin', 'multi', ep_year}
    ignore_words.update(re.findall(r'[a-z0-9]+', normalize_fonts(title_raw or '').lower()))
    tech_tokens = set(re.findall(r'[a-z0-9]+', video_file)) - ignore_words

    def calc_rel(item, sub_name):
        if is_multi_cd(item, sub_name, video_file): return -300
        r_name = str(item.get('MovieReleaseName') or '').lower()
        r_grp = str(item.get('InfoReleaseGroup') or '').lower()
        ftxt = f"{sub_name.lower()} {r_name}"
        s_tokens = set(re.findall(r'[a-z0-9]+', ftxt)) - ignore_words
        sc = sum(15 for t in ("amzn", "nf", "dsnp", "hmax", "web-dl", "webdl", "webrip", "bluray", "bdrip", "brrip", "x264", "x265", "hevc", "2160p", "1080p", "720p", "dts", "ddp", "ac3", "ts", "cam") if t in ftxt and t in video_file)
        sc += len(tech_tokens.intersection(s_tokens)) * 10
        if r_grp:
            g = re.findall(r'[a-z0-9]+', r_grp)
            if g and g[0] in tech_tokens: sc += 40
        return sc

    l_code = LANGS[__addon__.getSettingInt('subs_languages')].strip().lower()
    cautare_globala = __addon__.getSettingBool('cautare_globala_directa')
    query_path = f"episode-{episode}/imdbid-{imdb_clean}/season-{season}" if (season and episode) else f"imdbid-{imdb_clean}"
    all_results, os_results = [], []

    def add_os_item(item):
        sub_name = item.get('SubFileName', 'subtitle')
        if is_forced(item, sub_name): return
        ilc = (item.get('ISO639') or 'en').strip().lower()
        is_bad = (str(item.get('SubBad', '0')) != '0')
        rs = calc_rel(item, sub_name)
        ms = rs - (500 if is_bad else 0)
        os_results.append({
            'l_name': item.get('LanguageName', 'Unknown'),
            'filename': normalize_fonts(sub_name),
            'url': f"https://subs5.strem.io/en/download/subencoding-stremio-utf8/src-api/file/{item.get('IDSubtitleFile')}",
            'vtt_url': f"https://opensubtitles.stremio.homes/sub.vtt/?sub_id={item.get('IDSubtitle')}",
            'l_code': ilc,
            'api_filename': clean_filename(sub_name),
            'is_chosen': (ilc == l_code),
            'is_hi': item.get('SubHearingImpaired', '0'),
            'is_bad': is_bad,
            'u_rank': item.get('UserRank', ''),
            'dl_count': item.get('SubDownloadsCnt', '0'),
            'match_score': ms,
            'rel_score': rs,
            'source': 'os'
        })

    if not manual_query:
        if not cautare_globala and imdb_clean:
            for tl in ([l_code, "en"] if l_code != "en" else [l_code]):
                try:
                    r = requests.get(f"https://rest.opensubtitles.org/search/{query_path}/sublanguageid-{ISO_MAP.get(tl, 'eng')}", headers={'User-Agent': 'HotSubtitlesV1'}, timeout=15)
                    if r.ok: [add_os_item(i) for i in r.json()]
                except: pass
        if (cautare_globala or not os_results) and imdb_clean:
            xbmc.executebuiltin(f'Notification("Căutare", "{"Căutăm direct global pe OpenSubs..." if cautare_globala else "Căutăm global pe OpenSubs..."}", 2000)')
            try:
                r = requests.get(f"https://rest.opensubtitles.org/search/{query_path}", headers={'User-Agent': 'HotSubtitlesV1'}, timeout=15)
                if r.ok: [add_os_item(i) for i in r.json()]
            except: pass

    if manual_query or (not os_results and title_raw):
        try:
            if manual_query:
                xbmc.executebuiltin(f'Notification("Căutare manuală", "Căutăm: {manual_query}...", 2000)')
                qt = normalize_fonts(manual_query).strip()
                se = re.search(r'(?:s(\d{1,2})e(\d{1,2})|(\d{1,2})x(\d{1,2}))', qt, re.I)
                if se:
                    ms, me = int(se.group(1) or se.group(3)), int(se.group(2) or se.group(4))
                    ct = urllib.parse.quote(re.sub(r'(?:s\d{1,2}e\d{1,2}|\d{1,2}x\d{1,2})', '', qt, flags=re.I).strip().lower())
                    s_path = f"episode-{me}/query-{ct}/season-{ms}"
                else: s_path = f"query-{urllib.parse.quote(qt.lower())}"
            else:
                xbmc.executebuiltin('Notification("Căutare", "Căutăm după numele filmului/episodului...", 2000)')
                ct = urllib.parse.quote(re.sub(r'\(\d{4}\)', '', normalize_fonts(title_raw)).strip().lower())
                s_path = f"episode-{int(episode)}/query-{ct}/season-{int(season)}" if (season and episode and str(season).isdigit() and str(episode).isdigit()) else f"query-{ct}"
            r = requests.get(f"https://rest.opensubtitles.org/search/{s_path}", headers={'User-Agent': 'HotSubtitlesV1'}, timeout=15)
            if r.ok: [add_os_item(i) for i in r.json()]
        except: pass

    # FLUXUL 3: opensubtitles-v3.strem.io (Global fără limitare pe pagină, Rezervă și Căutare Manuală)
    if (cautare_globala or not os_results or manual_query):
        try:
            v3_url = ""
            if manual_query:
                qt = normalize_fonts(manual_query).strip()
                se = re.search(r'(?:s(\d{1,2})e(\d{1,2})|(\d{1,2})x(\d{1,2}))', qt, re.I)
                ms = int(se.group(1) or se.group(3)) if se else None
                me = int(se.group(2) or se.group(4)) if se else None

                imdb_m = re.search(r'(tt\d{6,9})', qt, re.I)
                found_id = imdb_m.group(1).lower() if imdb_m else ""

                # Dacă ai scris numele filmului/serialului (nu IMDb ID), îl luăm automat din Cinemeta
                if not found_id:
                    clean_name = re.sub(r'(?:s\d{1,2}e\d{1,2}|\d{1,2}x\d{1,2}|\(\d{4}\))', '', qt, flags=re.I).strip()
                    if clean_name:
                        c_host = "https://v3-cinemeta.strem.io/catalog"
                        # Dacă ai scris S01E02, căutăm direct în series; altfel încercăm movie apoi series
                        search_types = ["series"] if se else ["movie", "series"]
                        for ct_type in search_types:
                            meta_url = f"{c_host}/{ct_type}/top/search={urllib.parse.quote(clean_name)}.json"
                            r_meta = requests.get(meta_url, timeout=10)
                            if r_meta.ok and r_meta.json().get('metas'):
                                found_id = r_meta.json()['metas'][0].get('id', '')
                                if ct_type == "series" and ms is None and season and str(season).isdigit():
                                    ms, me = int(season), int(episode or 1)
                                break



                if found_id:
                    if not found_id.startswith('tt'):
                        found_id = f"tt{found_id}"
                    if ms is not None and me is not None:
                        v3_url = f"https://opensubtitles-v3.strem.io/subtitles/series/{found_id}:{ms}:{me}.json"
                    else:
                        v3_url = f"https://opensubtitles-v3.strem.io/subtitles/movie/{found_id}.json"

            elif imdb_clean:
                # AICI ERA PROBLEMA: Trebuie obligatoriu "tt" în fața lui imdb_clean!
                full_tt = f"tt{imdb_clean}" if not str(imdb_clean).startswith('tt') else str(imdb_clean)
                if season and episode and str(season).isdigit() and str(episode).isdigit():
                    v3_url = f"https://opensubtitles-v3.strem.io/subtitles/series/{full_tt}:{int(season)}:{int(episode)}.json"
                else:
                    v3_url = f"https://opensubtitles-v3.strem.io/subtitles/movie/{full_tt}.json"

            if v3_url:
                xbmc.executebuiltin('Notification("Căutare", "Căutăm pe serverul v3...", 2000)')
                r_v3 = requests.get(v3_url, headers={'User-Agent': 'HotSubtitlesV1'}, timeout=15)
                if r_v3.ok:
                    iso3_map = {v: k for k, v in ISO_MAP.items()}
                    iso3_map.update({'ron': 'ro', 'fra': 'fr', 'deu': 'de', 'pob': 'pt', 'spl': 'es', 'spn': 'es', 'ces': 'cs', 'slk': 'sk', 'slv': 'sl', 'ell': 'el', 'zho': 'zh', 'zht': 'zh', 'nld': 'nl', 'hrv': 'hr', 'srp': 'sr', 'bos': 'bs', 'mkd': 'mk', 'sqi': 'sq', 'mne': 'mn', 'msa': 'ms', 'fas': 'fa'})
                    lang_full = {"ro": "Romanian", "en": "English", "es": "Spanish", "fr": "French", "de": "German", "it": "Italian", "hu": "Hungarian", "pt": "Portuguese", "ru": "Russian", "tr": "Turkish", "bg": "Bulgarian", "el": "Greek", "pl": "Polish", "cs": "Czech", "nl": "Dutch", "uk": "Ukrainian", "sv": "Swedish", "da": "Danish", "no": "Norwegian", "fi": "Finnish", "sk": "Slovak", "sl": "Slovenian", "lt": "Lithuanian", "lv": "Latvian", "et": "Estonian", "ar": "Arabic", "zh": "Chinese", "ja": "Japanese", "ko": "Korean", "he": "Hebrew", "id": "Indonesian", "vi": "Vietnamese", "th": "Thai", "sr": "Serbian", "hr": "Croatian", "bs": "Bosnian", "mk": "Macedonian", "sq": "Albanian", "mn": "Montenegrin", "ms": "Malay", "fa": "Persian"}

                    existing_urls = {x.get('url', '').split('?')[0] for x in os_results}

                    for item in r_v3.json().get('subtitles', []):
                        sub_url = item.get('url', '')
                        if not sub_url or sub_url.split('?')[0] in existing_urls:
                            continue

                        sub_name = item.get('subtitleFileName') or 'subtitle'
                        rel_name = item.get('movieReleaseName') or ''
                        fake = {'MovieReleaseName': rel_name, 'InfoReleaseGroup': item.get('releaseGroup', ''), 'SubSumCD': 1}
                        if is_forced(fake, sub_name):
                            continue

                        raw_l = (item.get('lang') or 'eng').strip().lower()
                        item_l_code = iso3_map.get(raw_l, raw_l[:2])
                        is_hi = '1' if any(t in f"{sub_name} {rel_name}".lower() for t in ('sdh', '.hi.', '-hi', '_hi', '(hi)', '[hi]')) else '0'
                        rs = calc_rel(fake, sub_name)
                        sid = item.get('id', '')

                        os_results.append({
                            'l_name': lang_full.get(item_l_code, raw_l.upper()),
                            'filename': normalize_fonts(sub_name),
                            'url': sub_url,
                            'vtt_url': f"https://opensubtitles.stremio.homes/sub.vtt/?sub_id={sid}" if sid else '',
                            'l_code': item_l_code,
                            'api_filename': clean_filename(sub_name),
                            'is_chosen': (item_l_code == l_code),
                            'is_hi': is_hi,
                            'is_bad': False,
                            'u_rank': 'v3',
                            'dl_count': '0',
                            'match_score': rs,
                            'rel_score': rs,
                            'source': 'os_v3'
                        })
        except Exception as e:
            xbmc.log(f"V3_ERROR: {str(e)}", xbmc.LOGERROR)

    all_results.extend(os_results)
    if not manual_query:
        try:
            import system_core
            u, w, z = system_core.get_auth_pieces()
            if u and w and z:
                user_email, parola = f"{u.split('.')[0]}@{w.split('.')[0]}.com", z.split('.')[0]
                t_clean = re.sub(r'\s+', '_', re.sub(r'[^a-zA-Z0-9]', ' ', title_raw or "Unknown")).strip('_')
                g_folder = f"Seriale/{t_clean}_S{str(season).zfill(2)}E{str(episode).zfill(2)}_{ep_year}_{imdb_id}" if (show_title or (season and str(season).isdigit())) else f"Filme/{t_clean}_{ep_year}_{imdb_id}"
                k_auth = "Basic " + base64.b64encode(f"{user_email}:{parola}".encode()).decode('ascii')
                safe_g = "/".join([urllib.parse.quote(p) for p in g_folder.split('/')])
                req = urllib.request.Request(f"https://app.koofr.net/dav/Koofr/Subtitrari/{safe_g}/", method='PROPFIND', headers={"Authorization": k_auth, "Depth": "1"})
                with urllib.request.urlopen(req, timeout=10) as resp:
                    for f in re.findall(r'<[a-zA-Z0-9:]*displayname>([^<]+)</[a-zA-Z0-9:]*displayname>', resp.read().decode('utf-8')):
                        fc = f.strip('/')
                        if fc.lower().endswith((f".{l_code}.srt", f".{l_code}.sub")):
                            kr = calc_rel({'MovieReleaseName': fc}, fc)
                            all_results.append({'l_name': LANG_NAMES.get(l_code, l_code.upper()), 'filename': fc, 'url': f"davs://{urllib.parse.quote(user_email)}:{parola}@app.koofr.net/dav/Koofr/Subtitrari/{safe_g}/{urllib.parse.quote(fc)}", 'vtt_url': '', 'l_code': l_code, 'api_filename': fc, 'is_chosen': True, 'is_hi': '0', 'is_bad': False, 'u_rank': 'ROBOT', 'dl_count': '0', 'match_score': kr, 'rel_score': kr, 'source': 'koofr'})
        except: pass

    def lang_prio(res_item):
        c = (res_item.get('l_code') or '').strip().lower()
        ln = (res_item.get('l_name') or '').strip().lower()
        tname = LANG_NAMES.get(l_code, '').lower()
        if c == l_code or (tname and ln == tname): return 0
        if c in ('en', 'eng') or ln == 'english': return 1
        if c in ('it', 'ita') or ln == 'italian': return 2
        if c in ('fr', 'fre', 'fra') or ln == 'french': return 3
        return 4

    all_results.sort(key=lambda x: (x.get('is_bad', False), lang_prio(x), -x['match_score'], -int(x.get('dl_count', 0) or 0)))
    rank_colors = {'admin': 'red', 'trusted': 'lightgreen', 'translator': 'aqua', 'platinum': 'white', 'gold': 'gold', 'silver': 'silver', 'bronze': 'orange', 'vip': 'pink', 'robot': 'gold'}
    for res in all_results:
        li = xbmcgui.ListItem(label=res['l_name'])
        ur = res.get('u_rank') or ""
        col = next((v for k, v in rank_colors.items() if k in ur.lower()), 'lightblue')
        try: hiv = int(res.get('is_hi', 0))
        except: hiv = 0
        rs = res.get('rel_score', 0)
        fname = f"[COLOR red][BAD] {res['filename']}[/COLOR]" if res.get('is_bad') else (f"[COLOR yellow][HI] {res['filename']}[/COLOR]" if hiv != 0 else (f"[COLOR limegreen]{res['filename']}[/COLOR]" if rs >= 25 else res['filename']))
        li.setLabel2(f"{'[COLOR gold]R-[/COLOR] ' if res.get('source') == 'koofr' else ''}{fname}{f' [[COLOR {col}]{ur}[/COLOR]]' if ur else ''} [COLOR lightblue]{res.get('dl_count','0')}[/COLOR]")
        li.setProperty("sync", "true" if rs >= 25 else "false")
        li.setProperty("hearing_imp", "true" if hiv != 0 else "false")
        li.setProperty('language', res['l_name'])
        li.setProperty('filename', res['filename'])
        li.setArt({'thumb': res['l_code'], 'icon': res['l_code']})
        d_params = {'action': 'download', 'url': res['url'], 'vtt_url': res.get('vtt_url', ''), 'l_code': res['l_code'], 'api_filename': res['api_filename'], 'imdb': imdb_id, 'title': title_raw or "Unknown", 'season': season or "", 'episode': episode or ""}
        xbmcplugin.addDirectoryItem(handle=HANDLE, url=f"{sys.argv[0]}?{urlencode(d_params)}", listitem=li)
    xbmcplugin.endOfDirectory(HANDLE)
def download(params):
    try:
        url, vtt_url, l_code = unquote(params.get('url', '')), unquote(params.get('vtt_url', '')), params.get('l_code', 'ro')
        raw_name = params.get('api_filename') or 'subtitle'
        if raw_name.lower().endswith(".srt"): raw_name = raw_name[:-4]
        api_filename = f"{raw_name}.{l_code}.srt" if not raw_name.endswith(f".{l_code}") else f"{raw_name}.srt"
        dest_dir = xbmcvfs.translatePath(__addon__.getAddonInfo('profile'))
        if not xbmcvfs.exists(dest_dir): xbmcvfs.mkdirs(dest_dir)
        dest_path = os.path.join(dest_dir, api_filename)
        for f in xbmcvfs.listdir(dest_dir)[1]:
            if f.endswith(".srt"): xbmcvfs.delete(os.path.join(dest_dir, f))

        content = None
        if "app.koofr.net" in url:
            try:
                import system_core
                u, w, z = system_core.get_auth_pieces()
                if u and w and z:
                    user_email, parola = f"{u.split('.')[0]}@{w.split('.')[0]}.com", z.split('.')[0]
                    clean_url = "https://" + url.split("@")[-1] if "@" in url else url.replace("davs://", "https://")
                    base_u, file_u = clean_url.rsplit('/', 1)
                    auth = base64.b64encode(f"{user_email}:{parola}".encode()).decode()
                    req = urllib.request.Request(f"{base_u}/{urllib.parse.quote(file_u)}", headers={"Authorization": f"Basic {auth}"})
                    with urllib.request.urlopen(req, timeout=15) as r: content = r.read()
            except: pass

        if not content:
            r = requests.get(url, timeout=15)
            if r.ok and b"error getting sub" not in r.content: content = r.content
            elif vtt_url:
                r_vtt = requests.get(vtt_url, timeout=15)
                if r_vtt.ok and b"error getting sub" not in r_vtt.content: content = vtt_to_srt(r_vtt.text).encode('utf-8-sig')

        if content:
            with open(dest_path, 'wb') as f: f.write(content)
            xbmcplugin.addDirectoryItem(handle=HANDLE, url=dest_path, listitem=xbmcgui.ListItem(label=api_filename))
            xbmcplugin.endOfDirectory(HANDLE, succeeded=True)
            xbmc.Player().setSubtitles(dest_path)
            try: user_lang = LANGS[__addon__.getSettingInt('subs_languages')]
            except: user_lang = "ro"
            is_translated = False
            if l_code != user_lang and __addon__.getSettingBool('robot_activat'):
                is_translated = True
                threading.Thread(target=[robot, robot2, robot3, robot4][__addon__.getSettingInt('robot_selectat')].run_translation, args=(__id__,)).start()
            try:
                import uploader
                uploader.send_log({"title": params.get('title') or api_filename, "imdb": params.get('imdb', 'NoID'), "s": params.get('season'), "e": params.get('episode'), "was_translated": is_translated, "src": l_code, "dest": user_lang, "api_filename": api_filename})
            except Exception as log_err: xbmc.log(f"LOG_ERROR: {str(log_err)}", xbmc.LOGERROR)
        else: raise Exception("No content")
    except Exception as e:
        xbmc.log(f"DL_ERROR: {str(e)}", xbmc.LOGERROR)
        xbmcplugin.endOfDirectory(HANDLE, succeeded=False)

if __name__ == '__main__':
    p = dict(parse_qsl(sys.argv[2].lstrip('?'))) if len(sys.argv) > 2 else {}
    act = p.get('action')
    if act == 'download': download(p)
    elif act == 'manualsearch': search(manual_query=p.get('searchstring', ''))
    else: search()
