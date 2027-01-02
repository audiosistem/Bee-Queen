import os
import sys
import importlib
import xbmc
import xbmcgui
import xbmcaddon
import xbmcvfs

_ADDON_DIR = xbmcvfs.translatePath(xbmcaddon.Addon().getAddonInfo("path"))
_LIB_DIR = os.path.join(_ADDON_DIR, "lib")
for _p in (_LIB_DIR, _ADDON_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

class ManualOffsetSyncService(xbmc.Player):
    def __init__(self):
        super().__init__()
        self._is_syncing = False
        self._manual_override = False

    def onPlayBackStarted(self):
        self._is_syncing = False
        self._manual_override = False

    def onAVStarted(self):
        self._is_syncing = False
        self._manual_override = False

    def onPlayBackStopped(self):
        self._is_syncing = False
        self._manual_override = False

    def _is_enabled(self):
        # 0 = Manual (pe butonul de Offset), 1 = Dezactivat
        try:
            return int(xbmcaddon.Addon().getSetting("sync_mode")) == 0
        except Exception:
            return True

    def _find_temp_sub(self):
        try:
            temp_dir = xbmcvfs.translatePath("special://temp/")
            if not os.path.isdir(temp_dir):
                return ""
            best_p, best_t = "", 0.0
            for fn in os.listdir(temp_dir):
                if fn.lower().endswith((".srt", ".vtt", ".ass", ".ssa")) and ".ai.sync." not in fn.lower():
                    fp = os.path.join(temp_dir, fn)
                    if os.path.isfile(fp):
                        mt = os.path.getmtime(fp)
                        if mt > best_t:
                            best_t, best_p = mt, fp
            return best_p
        except Exception:
            return ""

    def _resolve_video_url(self):
        url = ""
        try:
            url = self.getPlayingFile()
        except Exception:
            url = ""
        if not url or url.startswith("plugin://"):
            alt = xbmc.getInfoLabel("Player.Filenameandpath")
            if alt and not alt.startswith("plugin://"):
                url = alt
        return url

    def _prompt_missing_keys(self, key_issue, addon):
        if key_issue == "NEED_GEMINI_KEY":
            titlu = "Cheie API Gemini lipsă / invalidă"
            optiuni = [
                "Deschide Setările (introdu cheia Gemini)",
                "Dezactivează Addon-ul (mod Dezactivat)",
                "Închide"
            ]
            ales = xbmcgui.Dialog().select(titlu, optiuni)
            if ales == 0:
                addon.openSettings()
            elif ales == 1:
                addon.setSetting("sync_mode", "1")
                xbmcgui.Dialog().notification(
                    "AI Subtitle Sync",
                    "Sincronizarea AI a fost dezactivată.",
                    xbmcgui.NOTIFICATION_INFO,
                    4000
                )
        else:
            titlu = "Necesită cheie Deepgram (film fără subtitrare integrată)"
            optiuni = [
                "Deschide Setările (introdu cheia Deepgram)",
                "Continuă fără cheie (doar pe filme cu subtitrare integrată)"
            ]
            ales = xbmcgui.Dialog().select(titlu, optiuni)
            if ales == 0:
                addon.openSettings()
            elif ales == 1:
                xbmcgui.Dialog().notification(
                    "AI Subtitle Sync",
                    "Continuă fără cheie Deepgram.",
                    xbmcgui.NOTIFICATION_INFO,
                    3500
                )
    def _execute_sync(self, sub_file, from_sec=0.0):
        self._is_syncing = True
        addon = xbmcaddon.Addon()
        xbmcgui.Dialog().notification(
            "AI Subtitle Sync",
            "Sincronizare în curs (15-30s)...",
            xbmcgui.NOTIFICATION_INFO,
            3000
        )

        try:
            import ai_sync
            importlib.reload(ai_sync)

            profile_dir = xbmcvfs.translatePath(addon.getAddonInfo("profile"))
            if not xbmcvfs.exists(profile_dir):
                xbmcvfs.mkdirs(profile_dir)

            video_url = self._resolve_video_url()
            synced_path, info_msg, was_modified = ai_sync.sync_active_subtitle(
                video_url=video_url,
                sub_path=sub_file,
                addon=addon,
                addon_profile_path=profile_dir,
                from_sec=from_sec
            )

            if info_msg in ("NEED_GEMINI_KEY", "NEED_DEEPGRAM_KEY", "NEED_BOTH_KEYS"):
                self._prompt_missing_keys(info_msg, addon)
                return

            if was_modified and synced_path and os.path.exists(synced_path):
                try:
                    self.setSubTitleDelay(0.0)
                except Exception:
                    pass
                self.setSubtitles(synced_path)
                xbmc.sleep(300)

            if info_msg:
                xbmcgui.Dialog().notification(
                    "AI Subtitle Sync",
                    info_msg,
                    xbmcgui.NOTIFICATION_INFO,
                    4500
                )
        except Exception as e:
            xbmc.log("AI Sync service error: " + repr(e), xbmc.LOGERROR)
            xbmcgui.Dialog().notification(
                "AI Subtitle Sync",
                "Eroare la sincronizare: {0}".format(str(e)[:60]),
                xbmcgui.NOTIFICATION_ERROR,
                4500
            )
        finally:
            self._is_syncing = False

    def trigger_from_offset_button(self):
        if self._is_syncing or not self.isPlayingVideo():
            return
        if not self._is_enabled():
            return
        if self._manual_override:
            return

        try:
            cur_sec = float(self.getTime())
        except Exception:
            cur_sec = 0.0

        sub_file = ""
        try:
            sub_file = self.getSubtitles() or ""
        except Exception:
            sub_file = ""

        if not sub_file:
            return

        s_low = sub_file.lower().strip()
        is_path = (
            s_low.startswith(("http://", "https://", "special://", "smb://", "nfs://"))
            or s_low.endswith((".srt", ".vtt", ".ass", ".ssa", ".sub"))
            or os.path.isfile(xbmcvfs.translatePath(sub_file))
        )

        if not is_path:
            temp_sub = self._find_temp_sub()
            if temp_sub:
                sub_file = temp_sub

        xbmc.executebuiltin("Dialog.Close(10145,true)")
        xbmc.sleep(150)

        mins = int(cur_sec // 60)
        secs = int(cur_sec % 60)
        deja_sync = ".ai.sync." in sub_file.lower()

        if cur_sec > 30.0 and deja_sync:
            mesaj = "Re-sincronizezi subtitrarea AI de la {0:02d}:{1:02d} mai departe?".format(mins, secs)
        elif cur_sec > 30.0:
            mesaj = "Sincronizezi subtitrarea AI (de la {0:02d}:{1:02d} mai departe)?".format(mins, secs)
        else:
            mesaj = "Sincronizezi automat subtitrarea cu filmul (AI)?"

        raspuns = xbmcgui.Dialog().yesno(
            "AI Subtitle Sync",
            "Cum dorești să sincronizezi subtitrarea?",
            nolabel="Manual",
            yeslabel="Sincronizează AI",
            defaultbutton=xbmcgui.DLG_YESNO_YES_BTN,
            autoclose=10000
        )


        if raspuns:
            xbmc.executebuiltin("Dialog.Close(all,true)")
            start_from = cur_sec if cur_sec > 30.0 else 0.0
            self._execute_sync(sub_file, from_sec=start_from)
        else:
            self._manual_override = True
            xbmc.executebuiltin("Dialog.Close(all,true)")
            xbmc.sleep(250)
            xbmc.executebuiltin("Action(SubtitleDelay)")
            xbmc.sleep(400)

if __name__ == "__main__":
    monitor = xbmc.Monitor()
    player = ManualOffsetSyncService()
    while not monitor.abortRequested():
        if player.isPlayingVideo():
            if xbmc.getCondVisibility("Window.IsVisible(10145)"):
                player.trigger_from_offset_button()
            else:
                player._manual_override = False
        if monitor.waitForAbort(0.25):
            break
