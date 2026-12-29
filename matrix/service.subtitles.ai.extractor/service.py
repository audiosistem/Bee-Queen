import os, sys, xbmc, xbmcgui, xbmcplugin, xbmcvfs, xbmcaddon, threading, requests, urllib.parse, re, socket
import extractor

addon = xbmcaddon.Addon()
addon_id = addon.getAddonInfo('id')
addon_profile_path = xbmcvfs.translatePath(addon.getAddonInfo('profile'))
lib_path = xbmcvfs.translatePath(os.path.join(addon.getAddonInfo('path'), 'resources', 'lib'))
if lib_path not in sys.path:
    sys.path.insert(0, lib_path)
try:
    import robot, robot2, robot3, robot4, uploader
except Exception:
    pass

def gaseste_server_automat():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip_local = s.getsockname()[0]
        s.close()
        prefix = ".".join(ip_local.split(".")[:-1]) + "."
    except Exception:
        return None
    pDialog = xbmcgui.DialogProgress()
    pDialog.create("Auto-Scan", "Caut serverul în rețea...")
    for i in range(2, 255):
        if pDialog.iscanceled():
            break
        ip_test = prefix + str(i)
        pDialog.update(int((i / 255.0) * 100), "Verific: {0}:8500".format(ip_test))
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(0.1)
            if sock.connect_ex((ip_test, 8500)) == 0:
                sock.close()
                pDialog.close()
                return ip_test + ":8500"
            sock.close()
        except Exception:
            pass
    pDialog.close()
    return None

def get_video_details():
    tag = xbmc.Player().getVideoInfoTag()
    show, s, e, t = tag.getTVShowTitle(), tag.getSeason(), tag.getEpisode(), tag.getTitle()
    if show and s != -1:
        return "{0}_S{1:02d}_E{2:02d}".format(show, s, e)
    return t or "Video"

def cleanup_old_subs():
    try:
        if xbmcvfs.exists(addon_profile_path):
            dirs, files = xbmcvfs.listdir(addon_profile_path)
            for f in files:
                if f.lower().endswith(".srt"):
                    xbmcvfs.delete(os.path.join(addon_profile_path, f))
    except Exception:
        pass

def run():
    if any("action=autoscan" in str(arg) for arg in sys.argv):
        res = gaseste_server_automat()
        if res:
            addon.setSetting("remote_extractor_url", res)
            addon.setSettingBool("use_remote_server", True)
            xbmcgui.Dialog().ok("Server Găsit", "Server conectat la:\n{0}".format(res))
        else:
            xbmcgui.Dialog().ok("Auto-Scan", "Nu s-a găsit niciun server activ pe portul 8500 în rețea.")
        return

    try:
        base_url = sys.argv[0]
        handle = int(sys.argv[1])
        query = sys.argv[2] if len(sys.argv) > 2 else ""
        params = dict(urllib.parse.parse_qsl(query.lstrip('?')))
    except Exception:
        return

    action = params.get("action")

    media_label = get_video_details()
    video_url = xbmc.Player().getPlayingFile()
    if not video_url:
        return

    use_server = addon.getSettingBool("use_remote_server")
    url_server = "http://{0}".format(addon.getSetting("remote_extractor_url").strip())


    if action != "download":
        xbmcgui.Dialog().notification("Scan", media_label, xbmcgui.NOTIFICATION_INFO, 3000)
        data = {"ok": False}

        if use_server:
            # 1. Scanare de pe Server Extern PC
            try:
                dg_key_setari = addon.getSetting("deepgram_api_key").strip()
                r = requests.post(
                    url_server + "/probe",
                    json={"video_path": video_url, "deepgram_key": dg_key_setari},
                    timeout=10
                )
                data = r.json()
            except Exception:
                data = {"ok": False}
        else:
            # 2. Scanare locală în Python pur (Android / Windows / Linux)
            try:
                data = extractor.probe_video(video_url)
            except Exception:
                data = {"ok": False}

        if not data.get("ok"):
            if use_server:
                mesaj = (
                    "Serverul PC ({0}) nu răspunde!\n"
                    "Pornește serverul pe PC sau treci pe modul local.\n"
                    "[COLOR yellow]Recomandare: minim 3-4 GB RAM pentru modul local.[/COLOR]"
                ).format(addon.getSetting("remote_extractor_url").strip())

                alegere = xbmcgui.Dialog().yesno(
                    "Server PC Oprit",
                    mesaj,
                    nolabel="Deschide Setări",
                    yeslabel="Treci pe Modul Local"
                )
                if alegere:
                    addon.setSettingBool("use_remote_server", False)
                    xbmc.executebuiltin("Container.Refresh")
                else:
                    addon.openSettings()
            else:
                xbmcgui.Dialog().notification("Eroare", "Nu s-au găsit piste sau format nesuportat.", xbmcgui.NOTIFICATION_ERROR, 3500)

            xbmcplugin.endOfDirectory(handle, False)
            return


        if data.get("ok") and data.get("all_tracks"):
            for s in data["all_tracks"]:
                idx = s['index']
                codec = s.get('codec_name', '').lower()
                tags = s.get('tags', {})
                lang = tags.get('language', 'unk').lower()
                tit_orig = tags.get('title', '')
                tit = tit_orig.lower()

                if "forced" in tit or s.get("disposition", {}).get("forced") == 1:
                    continue
                if any(x in codec for x in ["pgs", "dvd", "vob"]):
                    continue
                if any(x in tit for x in ["dub", "dubbed", "commentary", "comment"]):
                    continue

                if "audio-" in codec or "audio ai" in tit:
                    desc = tit_orig if tit_orig else "Audio AI ({0})".format(codec)
                elif any(x in tit for x in ["sdh", "hearing", "cc", "captions"]):
                    desc = "SDH (Hearing Impaired)"
                else:
                    desc = tit.capitalize() if tit else "Full Track"

                desc_encoded = urllib.parse.quote(desc)
                u = "{0}?action=download&idx={1}&lang={2}&desc={3}".format(base_url, idx, lang, desc_encoded)
                label = "[{0}] {1} | {2} (#{3} - {4})".format(lang.upper(), media_label, desc, idx, codec)
                li = xbmcgui.ListItem(label=label)
                if lang == "rum":
                    lang = "ron"
                li.setProperty('language', lang)
                xbmcplugin.addDirectoryItem(handle, u, li, False)
            xbmcplugin.endOfDirectory(handle, True)
        else:
            xbmcplugin.endOfDirectory(handle, False)
    elif action == "download":
        idx, lang_code, desc = params.get("idx"), params.get("lang"), params.get("desc", "")
        total_time = xbmc.Player().getTotalTime()
        try:
            raw_fname = urllib.parse.unquote(video_url).split('/')[-1].split('?')[0]
            source_filename = os.path.splitext(raw_fname)[0]
        except Exception:
            source_filename = media_label

        if any(x in desc for x in ["Unsupported", "Partial"]):
            xbmcgui.Dialog().ok("Eroare", "Format nesuportat.")
            return
        if "DUB" in desc or "Commentary" in desc:
            if not xbmcgui.Dialog().yesno("Atenție", "Subtitrare DUB/Comentariu. Calitate slabă. Continuați?"):
                return
        if "SDH" in desc:
            if not xbmcgui.Dialog().yesno("Atenție (SDH)", "Conține descrieri sonore. Continuați?"):
                return

        cleanup_old_subs()
        subtitle_text, is_body, last_p = "", False, -1
        is_audio_ai = "Audio AI" in desc or "AUDIO AI" in desc

        if not use_server:
            # 1. EXTRAGERE LOCALĂ (Python pur - Android / Windows / Linux)
            try:
                if is_audio_ai:
                    stream_source = extractor.extract_audio_ai(video_url, idx)
                else:
                    stream_source = extractor.extract_subtitle(video_url, idx)
            except Exception:
                stream_source = None

            if stream_source:
                pDialog = xbmcgui.DialogProgress()
                titlu_dialog = "Extractor Audio AI" if is_audio_ai else "Extractor Subtitrare"
                pDialog.create(titlu_dialog, "Verificare cheie și credit..." if is_audio_ai else "Se pregătește extragerea...")
                credit_text = ""

                for line in stream_source:
                    if pDialog.iscanceled():
                        break
                    if line.startswith("PROG_CREDIT:"):
                        credit_text = line.split(":", 1)[1].strip()
                        pDialog.update(2, "{0}\nPornire extragere...".format(credit_text))
                    elif line.startswith("PROG_AI:"):
                        try:
                            parts = line.strip().split(":", 2)
                            p = int(parts[1])
                            msg = parts[2]
                            if credit_text:
                                pDialog.update(p, "{0}\n{1}".format(credit_text, msg))
                            else:
                                pDialog.update(p, msg)
                        except Exception:
                            pass
                    elif "SRT_START" in line:
                        is_body = True
                        pDialog.update(100, "{0}\nFinalizat! Se încarcă subtitrarea...".format(credit_text or "Gata"))
                    elif is_body:
                        subtitle_text += line + "\n"

                pDialog.close()

        else:
            # 2. EXTRAGERE DE PE SERVER EXTERN PC
            credit_text = ""
            pDialogSrv = xbmcgui.DialogProgress()
            titlu_srv = "Server Audio AI" if is_audio_ai else "Server Extractor"
            pDialogSrv.create(titlu_srv, "Verificare cheie și credit..." if is_audio_ai else "Conectare la serverul PC...")

            try:
                dg_key_setari = addon.getSetting("deepgram_api_key").strip()
                r = requests.post(
                    url_server + "/extract",
                    json={
                        "video_path": video_url,
                        "track_index": idx,
                        "movie_name": source_filename,
                        "deepgram_key": dg_key_setari
                    },
                    stream=True,
                    timeout=(10, 180)
                )

                for line in r.iter_lines(decode_unicode=True):
                    if pDialogSrv.iscanceled():
                        break
                    if line is not None:
                        l_stripped = line.strip()
                        if l_stripped.startswith("PROG_CREDIT:"):
                            credit_text = l_stripped.split(":", 1)[1].strip()
                            pDialogSrv.update(2, "{0}\nPornire extragere...".format(credit_text))
                        elif l_stripped.startswith("PROG_TIME:"):
                            try:
                                ms = float(l_stripped.split(":")[1])
                                p = min(85, int((ms / total_time) * 85)) if total_time > 0 else 10
                                if p > last_p:
                                    linie_1 = credit_text if credit_text else "Server Audio AI"
                                    pDialogSrv.update(p, "{0}\nExtragere sunet din film: {1}%".format(linie_1, p))
                                    last_p = p
                            except Exception:
                                pass
                        elif l_stripped.startswith("PROG_AI:"):
                            try:
                                parts = l_stripped.split(":", 2)
                                p = int(parts[1])
                                msg = parts[2]
                                if credit_text:
                                    pDialogSrv.update(p, "{0}\n{1}".format(credit_text, msg))
                                else:
                                    pDialogSrv.update(p, msg)
                            except Exception:
                                pass
                        elif l_stripped.startswith("PROG:out_time_ms="):
                            try:
                                ms = int(l_stripped.split('=')[1]) / 1000000
                                p = min(99, int((ms / total_time) * 100)) if total_time > 0 else 10
                                if p > last_p:
                                    pDialogSrv.update(p, "Server: Extragere subtitrare {0}%".format(p))
                                    last_p = p
                            except Exception:
                                pass
                        elif l_stripped == "SRT_START":
                            is_body = True
                            subtitle_text = ""
                            pDialogSrv.update(100, "{0}\nFinalizat! Se încarcă subtitrarea...".format(credit_text or "Gata"))
                        elif is_body:
                            subtitle_text += line + "\n"
            except Exception as e:
                xbmc.log("Eroare descarcare server: " + str(e), xbmc.LOGERROR)
            finally:
                pDialogSrv.close()

        if len(subtitle_text) > 100:
            if not xbmcvfs.exists(addon_profile_path):
                xbmcvfs.mkdirs(addon_profile_path)
            clean_title = re.sub(r'[^a-zA-Z0-9]+', '.', source_filename).strip('.')
            path = os.path.join(addon_profile_path, "{0}.{1}.srt".format(clean_title, lang_code)).replace("\\", "/")
            f = xbmcvfs.File(path, "w")
            f.write(subtitle_text)
            f.close()
            xbmc.sleep(2000)
            li = xbmcgui.ListItem(label=clean_title)
            xbmcplugin.addDirectoryItem(handle=handle, url=path, listitem=li)
            xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)
            xbmc.Player().setSubtitles(path)
            xbmc.executebuiltin("Dialog.Close(subtitlesearch)")
            if addon.getSettingBool('robot_activat'):
                def start_robot_delayed(a_id, r_sel):
                    xbmc.sleep(1500)
                    try:
                        funcs = [robot.run_translation, robot2.run_translation, robot3.run_translation, robot4.run_translation]
                        t_robot = threading.Thread(target=funcs[r_sel], args=(a_id,))
                        t_robot.start()
                    except Exception:
                        pass
                threading.Thread(target=start_robot_delayed, args=(addon_id, addon.getSettingInt('robot_selectat'))).start()
            try:
                uploader.send_log({"title": source_filename, "src": lang_code})
            except Exception:
                pass
        else:
            xbmcplugin.endOfDirectory(handle, False)

if __name__ == "__main__":
    run()
