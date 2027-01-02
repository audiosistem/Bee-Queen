# -*- coding: utf-8 -*-
"""
Stream Auto-Reconnect Service for Kodi
Monitorizează starea redării și reconectează automat fluxurile live întrerupte.
Compatibil cu Kodi 19 (Matrix), Kodi 20 (Nexus), Kodi 21 (Omega) și Kodi 22 (Piers).
"""
import os
import re
import sys
import threading
import time
import urllib.parse
import xbmc
import xbmcgui
import xbmcaddon

ADDON_ID = "script.stream.watcher"

# SubStudio-derived generic subtitle sync (all video plugins, not only TMDb Movies)
_SUBSYNC_LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "resources", "lib")
if _SUBSYNC_LIB not in sys.path:
    sys.path.insert(0, _SUBSYNC_LIB)
try:
    from subsync import auto_sync as sub_auto_sync
except Exception as _sub_exc:
    sub_auto_sync = None
    try:
        xbmc.log("[StreamWatcher] Auto Sync subsystem unavailable: {0}".format(_sub_exc),
                 xbmc.LOGWARNING)
    except Exception:
        pass

# Playback from these addons is excluded from auto-reconnect when the
# "exclude_youtube_trailers" setting is on (the default): YouTube clips and
# TMDbM Trailers (trailers) are finite items, and replaying their resolved URL
# would restart the trailer from zero or fail outright. Background trailer
# playback on Home also ends on purpose (focus change, dialog, idle timer) -
# reconnecting there would resurrect a trailer the skin just stopped.
_EXCLUDED_PLUGIN_PREFIXES = (
    "plugin://plugin.video.youtube/",
    "plugin://tmdbm.trailers/",
)
# Pluginuri care au DEJA propriul mecanism de reconectare si failover intre
# sursele aceluiasi canal (playlistbee: 3 surse / canal, skipurl, 3 incercari
# pe adresa, apoi trecere la urmatoarea locatie a aceluiasi canal).
# Daca StreamWatcher le monitorizeaza si pe acestea, doua reconectori se lupta
# si circuit breaker-ul opreste redarea inainte de failoverul corect.
_OWN_RECONNECT_PLUGINS = (
    "plugin://plugin.video.playlistbee/",
)


def _is_own_reconnect_playback(*urls):
    """True cand fluxul apartine unui plugin cu reconectare proprie."""
    for u in urls:
        if u and any(str(u).startswith(p) for p in _OWN_RECONNECT_PLUGINS):
            return True
    return False
# After setResolvedUrl the player no longer reports the plugin:// URL, so the
# resolved forms must be recognised too: direct googlevideo.com streams (both
# plugins) and the loopback MPD relays each plugin serves its manifest through
# (tmdbm.trailers: /mpd/<video_id>.mpd and yt_live_ manifests;
# plugin.video.youtube: /manifest/dash?file=<video_id>.mpd).
_EXCLUDED_HOST_MARKERS = ("googlevideo.com", "youtubei.googleapis.com")
_EXCLUDED_LOOPBACK_RE = re.compile(
    r"/(?:mpd/[\w-]{6,20}\.mpd(?:[?#/]|$)"
    r"|manifest/dash\?file=[\w-]{6,20}\.mpd"
    r"|[^?\s]*yt_live_)"
)


def _is_excluded_playback(*urls):
    """True when any candidate playing-file URL belongs to an excluded addon."""
    for url in urls:
        if not url or not isinstance(url, str):
            continue
        u = url.lower()
        if u.startswith(_EXCLUDED_PLUGIN_PREFIXES):
            return True
        if any(marker in u for marker in _EXCLUDED_HOST_MARKERS):
            return True
        if "special://temp/yt_" in u:
            return True
        if ("127.0.0.1" in u or "localhost" in u) and _EXCLUDED_LOOPBACK_RE.search(u):
            return True
    return False


# --- Selectable reconnect scope ("Ce se reconecteaza" in settings) -----------
# monitor_mode (enum in settings.xml):
#   0 = Toate fluxurile (direct + plugin + PVR)          [implicit, comportament vechi]
#   1 = Numai pluginurile din lista (monitored_plugin_*)
#   2 = Tot, mai putin pluginurile din lista
#   3 = Numai fluxuri directe (http/https/... fara plugin://)
#   4 = Numai PVR / Live TV (pvr://)
MONITOR_MODE_ALL = 0
MONITOR_MODE_ONLY_LISTED = 1
MONITOR_MODE_ALL_EXCEPT_LISTED = 2
MONITOR_MODE_DIRECT_ONLY = 3
MONITOR_MODE_PVR_ONLY = 4
_MONITOR_MODES = (
    MONITOR_MODE_ALL,
    MONITOR_MODE_ONLY_LISTED,
    MONITOR_MODE_ALL_EXCEPT_LISTED,
    MONITOR_MODE_DIRECT_ONLY,
    MONITOR_MODE_PVR_ONLY,
)


def _plugin_id_from_url(url):
    """Addon id from a plugin:// URL ('plugin://plugin.video.x/...' -> 'plugin.video.x')."""
    if not url or not isinstance(url, str):
        return ""
    u = url.strip().lower()
    if not u.startswith("plugin://"):
        return ""
    rest = u[len("plugin://"):]
    return rest.split("/")[0].split("?")[0].split("#")[0].strip()


def _normalize_plugin_entry(raw):
    """Normalize one user-typed plugin rubric entry to a bare addon id."""
    if raw is None:
        return ""
    t = str(raw).strip().strip('"').strip("'").strip()
    if not t:
        return ""
    low = t.lower()
    if low.startswith("plugin://"):
        low = low[len("plugin://"):]
    low = low.split("/")[0].split("?")[0].split("#")[0].strip()
    return low.strip(" .")


def _parse_plugin_list(*raw_values):
    """Merge all plugin rubrics into a deduped list of normalized addon ids.

    Each rubric may hold a single id or several separated by comma / semicolon /
    pipe / whitespace, e.g. "plugin.video.playlistbee, plugin.video.youtube".
    Accepts bare ids ('plugin.video.playlistbee') and full plugin:// URLs.
    """
    entries = []
    seen = set()
    for raw in raw_values:
        if not raw:
            continue
        for token in re.split(r"[\s,;|]+", str(raw).strip()):
            entry = _normalize_plugin_entry(token)
            if entry and entry not in seen:
                seen.add(entry)
                entries.append(entry)
    return entries


def _parse_monitor_mode(raw):
    """Parse the monitor_mode setting whatever form Kodi returns it in.

    Kodi may hand back the enum index as an int / digit string, or the selected
    label text (e.g. 'Numai pluginurile din listă'). Unknown values -> ALL (0),
    so a stored value from an older version can never silently disable watching.
    """
    if raw is None or isinstance(raw, bool):
        return MONITOR_MODE_ALL
    if isinstance(raw, int):
        return raw if raw in _MONITOR_MODES else MONITOR_MODE_ALL
    s = str(raw).strip().lower()
    if not s:
        return MONITOR_MODE_ALL
    if s.lstrip("-").isdigit():
        value = int(s)
        return value if value in _MONITOR_MODES else MONITOR_MODE_ALL
    # Label text: check the blacklist wording first, it also contains
    # 'pluginurile din listă' like the whitelist label does.
    if "pvr" in s:
        return MONITOR_MODE_PVR_ONLY
    if "direct" in s or "fara plugin" in s or "fără plugin" in s or "direct only" in s:
        return MONITOR_MODE_DIRECT_ONLY
    if (
        "mai putin" in s
        or "mai puțin" in s
        or "except" in s
        or "in afara" in s
        or "all except" in s
    ):
        return MONITOR_MODE_ALL_EXCEPT_LISTED
    if (
        "numai plugin" in s
        or "doar plugin" in s
        or "pluginurile din" in s
        or "din lista" in s
        or "din listă" in s
        or "only plugin" in s
        or "listed" in s
    ):
        return MONITOR_MODE_ONLY_LISTED
    return MONITOR_MODE_ALL


def _classify_source(*urls):
    """Return (kind, plugin_id): kind is 'plugin', 'pvr' or 'direct'.

    The first plugin:// URL among the candidates decides (the stored plugin
    URL wins over the already-resolved direct URL).
    """
    for url in urls:
        if not url or not isinstance(url, str):
            continue
        u = url.strip().lower()
        if u.startswith("plugin://"):
            return "plugin", _plugin_id_from_url(u)
    for url in urls:
        if url and isinstance(url, str) and url.strip().lower().startswith("pvr://"):
            return "pvr", ""
    return "direct", ""


def _plugin_entry_matches(plugin_id, entries):
    """True when a plugin:// addon id matches one rubric entry.

    Full ids match exactly ('plugin.video.playlistbee'); a bare segment typed by
    the user ('playlistbee') matches that segment of the id.
    """
    if not plugin_id:
        return False
    pid = plugin_id.lower()
    segments = pid.split(".")
    for entry in entries or []:
        if not entry:
            continue
        if pid == entry:
            return True
        if "." not in entry and entry in segments:
            return True
    return False


class SettingsHelper(object):
    """Asigură citirea setărilor compatibilă atât cu Kodi 19/20 cât și cu Kodi 21+."""

    def __init__(self, addon):
        self.addon = addon

    def get_bool(self, setting_id, default=True):
        try:
            if hasattr(self.addon, "getSettings"):
                return self.addon.getSettings().getBool(setting_id)
            if hasattr(self.addon, "getSettingBool"):
                return self.addon.getSettingBool(setting_id)
        except Exception:
            pass
        try:
            val = self.addon.getSetting(setting_id)
            if val != "":
                return val.lower() == "true"
        except Exception:
            pass
        return default

    def get_int(self, setting_id, default=3):
        try:
            if hasattr(self.addon, "getSettings"):
                return self.addon.getSettings().getInt(setting_id)
            if hasattr(self.addon, "getSettingInt"):
                return self.addon.getSettingInt(setting_id)
        except Exception:
            pass
        try:
            val = self.addon.getSetting(setting_id)
            if val != "":
                return int(val)
        except Exception:
            pass
        return default

    def get_string(self, setting_id, default=""):
        """Text/enum setting as a string ('' when unset, so defaults parse cleanly)."""
        try:
            val = self.addon.getSetting(setting_id)
            if val is not None:
                return str(val)
        except Exception:
            pass
        return default


class SystemMonitor(xbmc.Monitor):
    """Monitorizează evenimentele de sistem (setări, oprire Kodi) prin API-ul xbmc.Monitor."""

    def __init__(self, watcher=None):
        super(SystemMonitor, self).__init__()
        self.watcher = watcher

    def onSettingsChanged(self):
        if self.watcher:
            self.watcher.load_settings()

    def onNotification(self, sender, method, data):
        if self.watcher:
            self.watcher.on_system_notification(sender, method, data)


_DISMISS = {'end': 0, 'running': False}
_DISMISS_LOCK = threading.Lock()


def dismiss_playback_error(monitor, seconds=30, watcher=None):
    """Closes Kodi's own error pop-up (e.g. "Playback failed") during/just after a reconnect attempt,
    so the user never has to press OK. One shared thread total (not one per attempt): each call only
    extends the deadline. Scoped to a short window around the attempts rather than the whole session,
    so it can never auto-confirm an unrelated dialog while the user is browsing."""
    with _DISMISS_LOCK:
        _DISMISS['end'] = max(_DISMISS['end'], time.time() + seconds)
        if _DISMISS['running']:
            return
        _DISMISS['running'] = True

    def _run():
        logged = False
        try:
            while time.time() < _DISMISS['end'] and not monitor.abortRequested():
                try:
                    if monitor.abortRequested():
                        break
                    if watcher is not None and watcher.isPlaying() and not watcher.is_reconnecting:
                        break  # playback recovered: nothing left to dismiss
                    if xbmc.getCondVisibility("System.HasModalDialog") or xbmc.getCondVisibility("Window.IsVisible(10140)"):
                        if not logged:
                            xbmc.log("[StreamWatcher] Inchid automat dialogul de eroare Kodi (fara OK manual).", xbmc.LOGINFO)
                            logged = True
                        if monitor.abortRequested():
                            break
                        xbmc.executebuiltin("Dialog.Close(all,true)")
                        xbmc.sleep(50)
                        if not monitor.abortRequested() and xbmc.getCondVisibility("System.HasModalDialog"):
                            xbmc.executebuiltin("Action(Select)")   # press the focused OK button ourselves
                    else:
                        logged = False
                except Exception:
                    pass
                if monitor.waitForAbort(0.2):
                    break
        finally:
            with _DISMISS_LOCK:
                _DISMISS['running'] = False

    threading.Thread(target=_run, daemon=True).start()


class StreamWatcher(xbmc.Player):
    """Monitorizează starea player-ului și gestionează reconectarea automată a stream-urilor."""

    def __init__(self, monitor):
        super(StreamWatcher, self).__init__()
        self.monitor = monitor

        try:
            self.addon = xbmcaddon.Addon(ADDON_ID)
        except Exception:
            self.addon = xbmcaddon.Addon()

        self.settings = SettingsHelper(self.addon)

        self.last_url = ""
        self.plugin_url = ""
        self.last_name = "Live Stream"
        self.is_live = False
        self.is_active = True
        self.manual_stop = False
        self.retry_count = 0
        self.playback_start_time = 0
        self.is_reconnecting = False
        self.cancel_reconnect = False
        self.last_drop_time = 0
        self.last_reconnect_trigger = 0   # a reconnect play command was just sent: ignore the "manual stop" heuristics for a bit
        self.is_vod = False        # movie / episode (has a real duration)
        self.excluded = False      # YouTube / TMDbM Trailers: never reconnect
        self.not_monitored = False  # outside the user-selected scope (monitor_mode / plugin list)
        self.exclude_youtube_trailers = True   # setting below, read in load_settings()
        # Selectable scope ("Ce se reconecteaza"): read properly in load_settings().
        self.monitor_mode = MONITOR_MODE_ALL
        self.monitored_plugins = []
        self.reconnect_live = True
        self.reconnect_vod_setting = True
        self.last_pos = 0          # last known position (VOD), used to resume
        self.last_total = 0
        self.resume_pos = 0
        self.drop_times = []   # recent drop timestamps (circuit breaker)
        # Playlist Bee are 3 surse (MAC-uri) pentru acelasi canal TV. La fiecare
        # cadere il rugam sa sara peste sursa care a picat si sa o aleaga pe
        # urmatoarea din lista, nu pe canalul urmator.
        self.skip_sources = []
        self.last_channel = ""

        # Generic subtitle sync (imported from SubStudio, extended to all video plugins)
        self.sub_sync_settings = {
            'enabled': True,
            'tolerance': 300,
            'alt_lang': 'auto',
            'include_live': False,
            'hide_notifications': False,
        }
        self.sub_sync = (sub_auto_sync.SubtitleSyncController(self._sub_sync_settings)
                         if sub_auto_sync is not None else None)

        self.load_settings()
        xbmc.log("[StreamWatcher] Serviciul de fundal a pornit cu succes.", xbmc.LOGINFO)

    def _sub_sync_settings(self):
        return dict(self.sub_sync_settings)

    def load_settings(self):
        self.enabled = self.settings.get_bool("enabled", True)
        self.reconnect_delay = self.settings.get_int("reconnect_delay", 3)
        self.max_retries = self.settings.get_int("max_retries", 5)
        self.notifications = self.settings.get_bool("notifications", True)
        # "reconnect_vod" = also reconnect movies/series (resuming from the last position)
        self.reconnect_vod_setting = self.settings.get_bool("reconnect_vod", True)
        self.live_only = not self.reconnect_vod_setting
        # Selectable content type: LIVE streams and movies/series can each be
        # switched on/off independently ("Ce se reconecteaza" category).
        self.reconnect_live = self.settings.get_bool("reconnect_live", True)
        self.smart_idle_check = self.settings.get_bool("smart_idle_check", True)
        self.force_inputstream = self.settings.get_bool("force_inputstream", False)
        # Selectable source scope + the plugins the user typed in the rubrics.
        # monitor_mode may come back as an enum index or as its label text.
        self.monitor_mode = _parse_monitor_mode(self.settings.get_string("monitor_mode", ""))
        plugin_rubrics = [self.settings.get_string("monitored_plugins", "")]
        plugin_rubrics.extend(
            self.settings.get_string("monitored_plugin_{0}".format(i), "")
            for i in range(1, 11)
        )
        self.monitored_plugins = _parse_plugin_list(*plugin_rubrics)
        if self.monitor_mode == MONITOR_MODE_ONLY_LISTED and not self.monitored_plugins:
            # "Numai din lista" with an empty list would silently watch nothing:
            # fall back to watching everything until the user fills a rubric.
            xbmc.log(
                "[StreamWatcher] ATENTIE: modul 'Numai pluginurile din lista' este selectat, "
                "dar nicio rubrică de plugin nu este completată. Pana la completare "
                "se monitorizeaza toate fluxurile.",
                xbmc.LOGWARNING,
            )
        # Optional (checked by default): never reconnect YouTube / TMDbM Trailers.
        # Unchecking it restores reconnect for those addons like any other stream.
        self.exclude_youtube_trailers = self.settings.get_bool("exclude_youtube_trailers", True)
        if not self.exclude_youtube_trailers:
            # Toggled off (also live via onSettingsChanged): a playback currently
            # marked excluded becomes reconnectable again.
            self.excluded = False
        # Auto Sync Subtitles (SubStudio engine, all video plugins)
        tol_index = self.settings.get_int("sub_sync_tolerance", 3)
        tol_options = (0, 100, 200, 300, 400, 500)
        alt_index = self.settings.get_int("sub_sync_alt_lang", 0)
        self.sub_sync_settings = {
            'enabled': self.settings.get_bool("sub_sync_enabled", True),
            'tolerance': tol_options[tol_index] if 0 <= tol_index < len(tol_options) else 300,
            'alt_lang': 'off' if alt_index == 1 else 'auto',
            'include_live': self.settings.get_bool("sub_sync_include_live", False),
            'hide_notifications': self.settings.get_bool("sub_sync_hide_notifications", False),
        }
        xbmc.log(
            "[StreamWatcher] Setări încărcate: enabled={0}, delay={1}s, retries={2}, live_only={3}, notifications={4}, smart_idle={5}, monitor_mode={6}, reconnect_live={7}, plugins={8}".format(
                self.enabled,
                self.reconnect_delay,
                self.max_retries,
                self.live_only,
                self.notifications,
                self.smart_idle_check,
                self.monitor_mode,
                self.reconnect_live,
                self.monitored_plugins,
            ),
            xbmc.LOGDEBUG,
        )

    def _enter_excluded_state(self, url=""):
        """Mark the current playback as excluded and forget any previous stream.

        Clearing last_url/plugin_url is essential: without it, the end of a
        trailer would reconnect whatever channel/movie played before it.
        """
        self.excluded = True
        self.not_monitored = False
        self.last_url = ""
        self.plugin_url = ""
        self.is_live = False
        self.is_vod = False
        self.is_reconnecting = False
        self.cancel_reconnect = True
        self.manual_stop = True
        self.retry_count = 0
        self.resume_pos = 0
        self.drop_times = []
        self.skip_sources = []
        self.last_channel = ""
        xbmc.log(
            "[StreamWatcher] Redare exclusa de la reconectare (YouTube / TMDbM Trailers): {0}".format(url),
            xbmc.LOGINFO,
        )

    def _is_excluded(self, *urls):
        """True only when the setting is enabled and a URL is YouTube/TMDbM."""
        return self.exclude_youtube_trailers and _is_excluded_playback(*urls)

    def _plugin_orig_url(self):
        """Adresa initiala (din lista IPTV) a canalului redat, din plugin_url."""
        try:
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.plugin_url or "").query)
            return (q.get("url") or [""])[0]
        except Exception:
            return ""

    def _channel_key(self):
        """Identitatea canalului TV (sursa initiala + numele), pentru a sti
        cand utilizatorul a schimbat canalul si trebuie resetate sursele sarite."""
        orig = self._plugin_orig_url()
        if not orig:
            orig = (self.plugin_url or "").split("&url=")[0] or self.last_url
        return "{0}|{1}".format(orig, self.last_name)

    def _enter_not_monitored_state(self, url="", reason="in afara selecției din setări"):
        """Mark the current playback as outside the selected reconnect scope.

        Same forgetting as _enter_excluded_state: without clearing
        last_url/plugin_url the end of this playback would reconnect whatever
        played before it.
        """
        self.not_monitored = True
        self.last_url = ""
        self.plugin_url = ""
        self.is_live = False
        self.is_vod = False
        self.is_reconnecting = False
        self.cancel_reconnect = True
        self.manual_stop = True
        self.retry_count = 0
        self.resume_pos = 0
        self.drop_times = []
        self.skip_sources = []
        self.last_channel = ""
        xbmc.log(
            "[StreamWatcher] Redare nemonitorizata ({0}): {1}".format(reason, url),
            xbmc.LOGINFO,
        )

    def _is_not_selected(self, *urls):
        """True when the source/plugin of these URLs is outside monitor_mode.

        Uses getattr defaults so a watcher built without load_settings()
        (older tests, first ticks) behaves exactly like mode 0 (all streams).
        """
        mode = getattr(self, "monitor_mode", MONITOR_MODE_ALL) or MONITOR_MODE_ALL
        if mode == MONITOR_MODE_ALL:
            return False
        entries = getattr(self, "monitored_plugins", []) or []
        kind, plugin_id = _classify_source(*urls)
        if mode == MONITOR_MODE_ONLY_LISTED:
            if not entries:
                return False  # empty rubrics: fall back to all (warned in load_settings)
            if kind != "plugin":
                return True
            return not _plugin_entry_matches(plugin_id, entries)
        if mode == MONITOR_MODE_ALL_EXCEPT_LISTED:
            return kind == "plugin" and _plugin_entry_matches(plugin_id, entries)
        if mode == MONITOR_MODE_DIRECT_ONLY:
            return kind != "direct"
        if mode == MONITOR_MODE_PVR_ONLY:
            return kind != "pvr"
        return False

    def _content_not_selected(self):
        """True when the LIVE/VOD toggles in settings exclude the current type."""
        if getattr(self, "is_vod", False):
            vod_on = getattr(
                self, "reconnect_vod_setting", not getattr(self, "live_only", False)
            )
            return not vod_on
        if getattr(self, "is_live", False):
            return not getattr(self, "reconnect_live", True)
        # Type not classified yet: allowed while at least one type is selected.
        live_on = getattr(self, "reconnect_live", True)
        vod_on = getattr(
            self, "reconnect_vod_setting", not getattr(self, "live_only", False)
        )
        return not (live_on or vod_on)

    def on_system_notification(self, sender, method, data):
        # Dacă utilizatorul sau sistemul solicită oprirea Kodi / intrarea în sleep
        if method in ("System.OnQuit", "System.OnSleep"):
            self.cancel_reconnect = True
            self.is_active = False
            self.is_reconnecting = False
            xbmc.log("[StreamWatcher] Oprire Kodi detectată. Anulare monitorizare.", xbmc.LOGINFO)
            return

        # Monitorizare notificare Player.OnStop din sistem (JSON-RPC)
        if method == "Player.OnStop":
            try:
                import json
                data_obj = json.loads(data) if isinstance(data, str) else (data or {})
                was_end = data_obj.get("end", False)
                xbmc.log("[StreamWatcher] Player.OnStop notificare: end={0}".format(was_end), xbmc.LOGDEBUG)
                just_reconnected = (time.time() - self.last_reconnect_trigger) < 10
                if not was_end and not self.is_reconnecting and not just_reconnected:
                    # Utilizatorul a oprit manual redarea (tasta Stop/Back/meniu)
                    self.manual_stop = True
                    self.cancel_reconnect = True
                    self.is_reconnecting = False
                    self.retry_count = 0
                    xbmc.log("[StreamWatcher] Oprire manuală confirmată (Player.OnStop end=False).", xbmc.LOGINFO)
                elif not was_end:
                    xbmc.log("[StreamWatcher] Player.OnStop end=False ignorat: o reconectare e în curs.", xbmc.LOGDEBUG)
                else:
                    # Server deconectat / EOF atins
                    self.manual_stop = False
            except Exception:
                pass

    def onPlayBackStarted(self):
        try:
            # OnPlayBackStarted fires a few ms before Kodi marks the player as playing;
            # calling getPlayingFile()/getVideoInfoTag()/getTotalTime() in that window
            # raises "Kodi is not playing any videofile" (logged as EXCEPTION). Guard it.
            current_file = ""
            try:
                if self.isPlayingVideo() or self.isPlayingAudio():
                    current_file = self.getPlayingFile()
            except Exception:
                current_file = ""
            infolabel_file = xbmc.getInfoLabel("Player.Filenameandpath")

            active_url = current_file or infolabel_file
            if not active_url or active_url.startswith("announcement://"):
                return

            # YouTube / TMDbM Trailers: never reconnect. The state of the
            # previous stream is cleared by _enter_excluded_state so that
            # the trailer ending cannot reconnect whatever played before it.
            if self._is_excluded(current_file, infolabel_file):
                self._enter_excluded_state(active_url)
                return

            # Playlist Bee isi face singur reconectarea si failoverul pe cele 3
            # surse ale aceluiasi canal: StreamWatcher nu intervine aici.
            if _is_own_reconnect_playback(infolabel_file, current_file):
                self._enter_not_monitored_state(
                    active_url, "playlistbee își gestionează singur reconectarea"
                )
                return

            # Selectable scope: this source/plugin is outside monitor_mode
            # (e.g. "Numai pluginurile din lista" and this plugin is not listed,
            # or "Numai fluxuri directe" but playback came from a plugin).
            if self._is_not_selected(infolabel_file, current_file):
                self._enter_not_monitored_state(
                    active_url,
                    "monitor_mode={0}, pluginuri={1}".format(
                        getattr(self, "monitor_mode", MONITOR_MODE_ALL),
                        getattr(self, "monitored_plugins", []),
                    ),
                )
                return

            # Dacă utilizatorul a comutat manual pe alt canal, resetăm numărul de reîncercări
            if active_url != self.last_url and (not self.is_reconnecting or (time.time() - self.last_drop_time > 15)):
                self.retry_count = 0

            # Salvare cale plugin (ex: Playlist Bee plugin://...)
            if infolabel_file and infolabel_file.startswith("plugin://"):
                self.plugin_url = infolabel_file
            elif current_file and current_file.startswith("plugin://"):
                self.plugin_url = current_file
            elif not self.is_reconnecting:
                self.plugin_url = ""

            self.last_url = active_url
            self.cancel_reconnect = True
            self.manual_stop = False
            self.excluded = False
            self.not_monitored = False
            self.playback_start_time = time.time()

            # Extragem titlul
            title = ""
            try:
                tag = self.getVideoInfoTag() if (self.isPlayingVideo() or self.isPlayingAudio()) else None
                if tag:
                    title = tag.getTitle()
            except Exception:
                pass

            if not title:
                title = xbmc.getInfoLabel("Player.Title")
            if not title or title.strip() == "":
                title = "Live Stream"

            self.last_name = title
            self.is_live = self.detect_if_live()

            # Sursele deja incercate se pastreaza cat timp ramanem pe acelasi
            # canal (chiar daca s-a trecut la alta sursa a lui); se reseteaza
            # doar cand utilizatorul alege alt canal.
            _key = self._channel_key()
            if _key != self.last_channel:
                self.skip_sources = []
                self.drop_times = []
                self.last_channel = _key

            # Redarea a pornit cu succes -> deblocăm flag-ul de reconectare
            self.is_reconnecting = False

            xbmc.log(
                "[StreamWatcher] Stream pornit: '{0}' (Live={1}, Plugin={2}) -> {3}".format(
                    self.last_name, self.is_live, bool(self.plugin_url), self.last_url
                ),
                xbmc.LOGINFO,
            )
        except Exception as e:
            xbmc.log("[StreamWatcher] Eroare la onPlayBackStarted: {0}".format(str(e)), xbmc.LOGERROR)
            self.is_reconnecting = False

    def onAVStarted(self):
        try:
            # Re-check with the resolved labels: covers a start callback that
            # fired before the plugin URL was visible (and prevents
            # detect_if_live from marking an excluded MPD as "live").
            if self.excluded or self._is_excluded(
                self.getPlayingFile(), xbmc.getInfoLabel("Player.Filenameandpath")
            ):
                self._enter_excluded_state(self.getPlayingFile())
                return
            # Playlist Bee isi gestioneaza singur reconectarea: pastram motivul
            # explicit si aici, ca sa nu fie inlocuit de cel generic de mai jos.
            if _is_own_reconnect_playback(
                getattr(self, "plugin_url", ""),
                self.getPlayingFile(),
                xbmc.getInfoLabel("Player.Filenameandpath"),
            ):
                self._enter_not_monitored_state(
                    self.getPlayingFile(),
                    "playlistbee își gestionează singur reconectarea",
                )
                return
            # Same re-check for the selectable scope, now that the resolved
            # labels (and the stored plugin URL) are available.
            if getattr(self, "not_monitored", False) or self._is_not_selected(
                getattr(self, "plugin_url", ""),
                self.getPlayingFile(),
                xbmc.getInfoLabel("Player.Filenameandpath"),
            ):
                self._enter_not_monitored_state(
                    self.getPlayingFile(),
                    "monitor_mode={0}, pluginuri={1}".format(
                        getattr(self, "monitor_mode", MONITOR_MODE_ALL),
                        getattr(self, "monitored_plugins", []),
                    ),
                )
                return
            self.is_live = self.detect_if_live()
            # Generic SubStudio-derived subtitle sync for ANY video plugin / VOD.
            # Independent of the reconnect scope (monitor_mode / plugin list).
            if self.sub_sync is not None and self.isPlayingVideo():
                self.sub_sync.start(is_live=self.is_live)
            # After a reconnect of a movie/episode, jump back to where it dropped
            if self.is_vod and self.resume_pos > 30:
                pos, self.resume_pos = self.resume_pos, 0
                for _ in range(20):
                    if self.isPlaying() and self.getTotalTime() > 0:
                        self.seekTime(float(pos))
                        xbmc.log("[StreamWatcher] Resumed from {0}s.".format(int(pos)), xbmc.LOGINFO)
                        break
                    xbmc.sleep(500)
        except Exception:
            pass

    def detect_if_vod(self):
        """True for movies/episodes: a real, known duration and not a live-style address."""
        try:
            if not (self.isPlayingVideo() or self.isPlayingAudio()):
                return False
            if xbmc.getInfoLabel("Player.Live").lower() == "true":
                return False
            if not xbmc.getCondVisibility("Player.HasDuration"):
                return False
            if self.getTotalTime() <= 300:
                return False
            return "/live/" not in (self.last_url or "").lower()
        except Exception:
            return False

    def vod_finished(self):
        total = self.last_total
        return total > 0 and (self.last_pos >= total * 0.92 or total - self.last_pos < 180)

    def detect_if_live(self):
        """Detectează dacă media redată este un stream continuu (fără sfârșit natural)."""
        try:
            if not (self.isPlayingVideo() or self.isPlayingAudio()):
                return True  # not marked as playing yet; onAVStarted re-evaluates
            self.is_vod = self.detect_if_vod()
            if self.is_vod:
                return False
            if xbmc.getInfoLabel("Player.Live").lower() == "true":
                return True
            if not xbmc.getCondVisibility("Player.HasDuration"):
                return True
            total_time = self.getTotalTime()
            if total_time <= 0:
                return True
            # Verificare specifică fluxurilor TV/IPTV
            check_url = (self.last_url or "").lower()
            if any(ext in check_url for ext in (".m3u8", ".ts", ".mpd", ".ism", "/live/")) or (self.plugin_url or "").startswith("plugin://"):
                return True
        except Exception:
            pass
        return False

    def onPlayBackEnded(self):
        """
        Apelat când redarea atinge sfârșitul fluxului (EOF).
        Pentru stream-urile LIVE, EOF înseamnă căderi de rețea sau deconectare de server.
        """
        if self.sub_sync is not None:
            self.sub_sync.cancel()
        if (
            not self.enabled
            or not self.is_active
            or self.manual_stop
            or self.excluded
            or getattr(self, "not_monitored", False)
        ):
            return

        xbmc.log("[StreamWatcher] onPlayBackEnded declanșat.", xbmc.LOGDEBUG)

        if self.is_live and not self._content_not_selected():
            # Un stream LIVE nu se termină de la sine -> este 100% o cădere / deconectare de server
            self.manual_stop = False
            self.handle_drop(reason="Live stream deconectat de la server (EOF)")
        elif not self.live_only and self.is_vod and not self._content_not_selected():
            if self.vod_finished():
                xbmc.log("[StreamWatcher] Movie finished normally. No reconnect.", xbmc.LOGDEBUG)
            else:
                self.handle_drop(reason="Movie/episode interrupted before the end")

    def onPlayBackStopped(self):
        """
        Apelat când redarea este oprită (manual sau forțat de erori de rețea/buffer).
        """
        if self.sub_sync is not None:
            self.sub_sync.cancel()
        if (
            not self.enabled
            or not self.is_active
            or self.excluded
            or getattr(self, "not_monitored", False)
        ):
            return

        xbmc.log("[StreamWatcher] onPlayBackStopped declanșat.", xbmc.LOGDEBUG)

        # If we ourselves just triggered a reconnect, a near-instant stop is the server refusing the
        # connection again, not the user touching anything (our own executebuiltin calls can nudge
        # Kodi's idle timer too), so skip both manual-stop heuristics below for a short window.
        just_reconnected = (time.time() - self.last_reconnect_trigger) < 10

        # 1. Verificare oprire manuală explicită: utilizatorul a apăsat Stop/Back/tastatură în ultimele secunde
        if self.smart_idle_check and not just_reconnected:
            user_interacted_recently = not xbmc.getCondVisibility("System.IdleTime(5)")
            if user_interacted_recently:
                xbmc.log(
                    "[StreamWatcher] Activitate recentă a utilizatorului detectată (Stop/Back). Nu se reconectează.",
                    xbmc.LOGINFO,
                )
                self.manual_stop = True
                self.cancel_reconnect = True
                self.is_reconnecting = False
                self.retry_count = 0
                return

        # 2. Verificare oprire rapidă (< 8 secunde de la pornirea manuală): se consideră oprire intenționată
        playback_duration = time.time() - self.playback_start_time if self.playback_start_time > 0 else 0
        if self.playback_start_time > 0 and playback_duration < 8 and not self.is_reconnecting and not just_reconnected:
            xbmc.log(
                "[StreamWatcher] Oprire rapidă detectată ({0:.1f}s). Se presupune oprire manuală de utilizator.".format(
                    playback_duration
                ),
                xbmc.LOGINFO,
            )
            self.manual_stop = True
            self.cancel_reconnect = True
            self.is_reconnecting = False
            self.retry_count = 0
            return

        # Dacă utilizatorul a dat Stop manual confirmat, nu reconectăm
        if self.manual_stop:
            return

        # Dacă o reconectare este deja în curs (ex. din onPlayBackEnded), nu duplicăm
        if self.is_reconnecting:
            return

        if (self.is_live or not self.live_only) and not self._content_not_selected():
            self.handle_drop(reason="Stream oprit neașteptat (timeout rețea / conexiune picată)")

    def handle_drop(self, reason="Cădere neașteptată stream"):
        # Excluded addons (YouTube / TMDbM Trailers): never reconnect, even if
        # onPlayBackStarted could not tell yet but the stored URL turned out
        # to be a resolved googlevideo / loopback-MPD form.
        if self.excluded or self._is_excluded(self.plugin_url, self.last_url):
            self.excluded = True
            xbmc.log("[StreamWatcher] Reconectare omisa pentru plugin exclus (YouTube / TMDbM Trailers).", xbmc.LOGDEBUG)
            return
        # Selectable scope, last line of defence: the stored source/plugin is
        # outside monitor_mode (or the LIVE/VOD toggle excludes this type).
        if getattr(self, "not_monitored", False) or self._is_not_selected(
            self.plugin_url, self.last_url
        ):
            self._enter_not_monitored_state(
                self.last_url or self.plugin_url,
                "monitor_mode={0}, pluginuri={1}".format(
                    getattr(self, "monitor_mode", MONITOR_MODE_ALL),
                    getattr(self, "monitored_plugins", []),
                ),
            )
            return
        if self._content_not_selected():
            xbmc.log(
                "[StreamWatcher] Tipul de flux (LIVE={0}, VOD={1}) nu este selectat pentru reconectare. Reconectare omisă.".format(
                    getattr(self, "is_live", False), getattr(self, "is_vod", False)
                ),
                xbmc.LOGDEBUG,
            )
            return
        if not self.last_url and not self.plugin_url:
            return
        if self.manual_stop:
            xbmc.log("[StreamWatcher] Oprire manuală activă. Reconectare omisă.", xbmc.LOGDEBUG)
            return
        if self.is_reconnecting:
            xbmc.log("[StreamWatcher] Proces de reconectare deja activ.", xbmc.LOGDEBUG)
            return

        # Verificare număr maxim reîncercări
        if self.max_retries > 0 and self.retry_count >= self.max_retries:
            xbmc.log(
                "[StreamWatcher] S-a atins numărul maxim de reîncercări ({0}/{1}) pentru: {2}".format(
                    self.retry_count, self.max_retries, self.last_name
                ),
                xbmc.LOGWARNING,
            )
            if self.notifications:
                xbmcgui.Dialog().notification(
                    "Stream Watcher",
                    "Eșec reconectare: server indisponibil.",
                    xbmcgui.NOTIFICATION_ERROR,
                    4000,
                )
            self.retry_count = 0
            self.last_url = ""
            self.plugin_url = ""
            self.skip_sources = []
            self.last_channel = ""
            self.is_reconnecting = False
            dismiss_playback_error(self.monitor, seconds=15, watcher=self)  # close the final failure dialog too
            return

        if self.is_vod and self.vod_finished():
            return
        if self.is_vod and self.last_pos > 30:
            self.resume_pos = self.last_pos

        # Playlist Bee: 3 surse (MAC-uri) pentru acelasi canal. La cadere,
        # marcăm sursa care a picat ca exclusa si trecem la urmatoarea din lista
        # (prin skipurl), nu la canalul urmator. O sursa noua inseamna alt
        # server, deci resetam circuit breaker-ul la rotire.
        now = time.time()
        if "plugin.video.playlistbee" in (self.plugin_url or ""):
            _orig = self._plugin_orig_url()
            if _orig and _orig not in self.skip_sources:
                self.skip_sources.append(_orig)
                self.drop_times = []
                xbmc.log(
                    "[StreamWatcher] Sursa {0} a picat pentru '{1}'; se incearca urmatoarea sursa a aceluiasi canal ({2} excluse).".format(
                        _orig[-24:], self.last_name, len(self.skip_sources)
                    ),
                    xbmc.LOGINFO,
                )

        # Circuit breaker: too many drops in a short window = the server keeps refusing
        # this stream. Stop instead of fighting it all evening (the stable-playback reset
        # below alone would restart the retry counter forever on a flapping stream).
        self.drop_times = [t for t in self.drop_times if now - t < 600]
        self.drop_times.append(now)
        if len(self.drop_times) >= 4:
            xbmc.log(
                "[StreamWatcher] Circuit breaker: 4 căderi în 10 minute pentru '{0}'. Reconectarea se oprește.".format(
                    self.last_name
                ),
                xbmc.LOGWARNING,
            )
            if self.notifications:
                xbmcgui.Dialog().notification(
                    "Stream Watcher",
                    "Serverul refuză conexiunea. Reconectarea a fost oprită.",
                    xbmcgui.NOTIFICATION_ERROR,
                    5000,
                )
            self.retry_count = 0
            self.drop_times = []
            self.last_url = ""
            self.plugin_url = ""
            self.skip_sources = []
            self.last_channel = ""
            self.is_reconnecting = False
            dismiss_playback_error(self.monitor, seconds=15, watcher=self)  # close the final failure dialog too
            return

        self.retry_count += 1
        self.is_reconnecting = True
        self.cancel_reconnect = False
        self.last_drop_time = now

        self.last_reconnect_trigger = now
        dismiss_playback_error(self.monitor, watcher=self)
        max_str = str(self.max_retries) if self.max_retries > 0 else "∞"
        # Pauză de stabilizare (crește cu fiecare încercare, ca serverul să elibereze sesiunea veche)
        effective_delay = min(self.reconnect_delay * self.retry_count, 25)
        xbmc.log(
            "[StreamWatcher] {0}. Încercare de reconectare {1}/{2} pentru: '{3}' (Plugin={4})".format(
                reason, self.retry_count, max_str, self.last_name, bool(self.plugin_url)
            ),
            xbmc.LOGINFO,
        )

        # Reconectarea rulează silențios în fundal: fără toast pe ecran
        # (anunțul „Reconectare… în Xs” a fost scos din vizualizare).

        # Countdown + replay in a worker thread: Player callbacks must return
        # immediately instead of blocking Kodi's player thread for up to ~25s.
        threading.Thread(target=self._reconnect_worker, args=(effective_delay,), daemon=True).start()

    def _reconnect_worker(self, effective_delay):
        try:
            for i in range(effective_delay * 10):
                if self.monitor.abortRequested() or not self.is_active or self.cancel_reconnect or self.manual_stop:
                    xbmc.log("[StreamWatcher] Reconectarea a fost anulată.", xbmc.LOGINFO)
                    return

                # Dacă utilizatorul apasă o tastă pe telecomandă/tastatură în timpul numărătorii (anulare imediată)
                if i > 2 and self.smart_idle_check and not xbmc.getCondVisibility("System.IdleTime(5)"):
                    xbmc.log("[StreamWatcher] Interacțiune utilizator în timpul numărătorii inverse. Anulare reconectare.", xbmc.LOGINFO)
                    self.manual_stop = True
                    self.cancel_reconnect = True
                    self.retry_count = 0
                    return

                xbmc.sleep(100)

            # Executare comandă de redare
            if not self.isPlaying() and not self.manual_stop and not self.cancel_reconnect and self.is_active and not self.monitor.abortRequested():
                try:
                    success = self.trigger_playback()
                    # Extend the dismiss window over the connect attempt: a slow
                    # refusal shows "Playback failed" well after the countdown.
                    dismiss_playback_error(self.monitor, seconds=20, watcher=self)
                    if success:
                        xbmc.log("[StreamWatcher] Comanda de redare a fost transmisă cu succes.", xbmc.LOGINFO)
                    else:
                        xbmc.log("[StreamWatcher] Nu s-a putut trimite comanda de redare.", xbmc.LOGWARNING)
                except Exception as e:
                    xbmc.log("[StreamWatcher] Eșec la transmiterea comenzii de redare: {0}".format(str(e)), xbmc.LOGERROR)

            # Așteptăm confirmarea pornirii player-ului pentru a nu lăsa flag-ul blocat
            for _ in range(30):
                if self.isPlaying() or self.cancel_reconnect or self.manual_stop or self.monitor.abortRequested():
                    break
                xbmc.sleep(100)
        finally:
            self.is_reconnecting = False

    def trigger_playback(self):
        """
        Determină metoda corectă de redare:
        - Fluxuri din Addon-uri (plugin://, ex. Playlist Bee): PlayMedia("plugin://...") pentru re-rezolvare completă.
        - Fluxuri PVR (pvr://): PlayMedia("pvr://...").
        - Fluxuri directe (http, https): xbmc.Player().play cu ListItem fără forțare eronată de inputstream.adaptive.
        """
        # Last line of defence: an excluded addon can never be replayed, and
        # neither can a source outside the selected monitor_mode / LIVE-VOD scope.
        if (
            self.excluded
            or getattr(self, "not_monitored", False)
            or self._is_excluded(self.plugin_url, self.last_url)
            or _is_own_reconnect_playback(self.plugin_url, self.last_url)
            or self._is_not_selected(self.plugin_url, self.last_url)
            or self._content_not_selected()
        ):
            return False

        target_plugin = self.plugin_url if (self.plugin_url and self.plugin_url.startswith("plugin://")) else ""
        if not target_plugin and self.last_url and self.last_url.startswith("plugin://"):
            target_plugin = self.last_url

        # 1. Fluxuri din Addon / Plugin (Playlist Bee, etc.)
        if target_plugin:
            if "plugin.video.playlistbee" in target_plugin and self.skip_sources:
                try:
                    _parts = urllib.parse.urlsplit(target_plugin)
                    _q = dict(urllib.parse.parse_qsl(_parts.query, keep_blank_values=True))
                    _q["skipurl"] = "||".join(self.skip_sources)
                    target_plugin = urllib.parse.urlunsplit(
                        (_parts.scheme, _parts.netloc, _parts.path,
                         urllib.parse.urlencode(_q), _parts.fragment)
                    )
                except Exception:
                    pass
            safe_plugin_url = target_plugin.replace('"', '\\"')
            xbmc.log("[StreamWatcher] Re-executare prin PlayMedia (plugin): {0}".format(safe_plugin_url), xbmc.LOGINFO)
            xbmc.executebuiltin('PlayMedia("{0}")'.format(safe_plugin_url))
            return True

        # 2. Fluxuri PVR
        if self.last_url and self.last_url.startswith("pvr://"):
            safe_pvr = self.last_url.replace('"', '\\"')
            xbmc.log("[StreamWatcher] Re-executare prin PlayMedia (PVR): {0}".format(safe_pvr), xbmc.LOGINFO)
            xbmc.executebuiltin('PlayMedia("{0}")'.format(safe_pvr))
            return True

        # 3. Fluxuri directe (HTTP/HTTPS/RTMP etc.)
        if self.last_url:
            xbmc.log(
                "[StreamWatcher] Re-redare flux direct: '{0}' -> {1}".format(
                    self.last_name, self.last_url
                ),
                xbmc.LOGINFO,
            )
            try:
                liz = self.create_listitem(self.last_url, self.last_name)
                self.play(self.last_url, liz)
                return True
            except Exception as e:
                xbmc.log(
                    "[StreamWatcher] Player.play a eșuat ({0}), se încearcă fallback prin PlayMedia...".format(str(e)),
                    xbmc.LOGWARNING,
                )
                safe_url = self.last_url.replace('"', '\\"')
                xbmc.executebuiltin('PlayMedia("{0}")'.format(safe_url))
                return True

        return False

    def create_listitem(self, url, name):
        """Creează un ListItem conform standardelor moderne Kodi 20 Nexus și Kodi 21 Omega."""
        liz = xbmcgui.ListItem(name, path=url)
        liz.setProperty("IsPlayable", "true")

        # Setare metadate video conform Kodi 20/21 (InfoTagVideo)
        try:
            info_tag = liz.getVideoInfoTag()
            info_tag.setTitle(name)
            info_tag.setMediaType("video")
        except AttributeError:
            liz.setInfo(type="Video", infoLabels={"Title": name, "mediatype": "video"})

        url_lower = url.lower()

        # Suport pentru fluxuri adaptive doar unde este necesar (DASH, SmoothStreaming)
        if ".mpd" in url_lower:
            liz.setProperty("inputstream", "inputstream.adaptive")
            liz.setProperty("inputstream.adaptive.manifest_type", "mpd")
            liz.setMimeType("application/dash+xml")
        elif ".ism" in url_lower:
            liz.setProperty("inputstream", "inputstream.adaptive")
            liz.setProperty("inputstream.adaptive.manifest_type", "ism")
        elif ".m3u8" in url_lower and self.force_inputstream:
            liz.setProperty("inputstream", "inputstream.adaptive")
            liz.setProperty("inputstream.adaptive.manifest_type", "hls")
            liz.setMimeType("application/vnd.apple.mpegurl")

        return liz


def main():
    monitor = SystemMonitor()
    watcher = StreamWatcher(monitor)
    monitor.watcher = watcher

    xbmc.log("[StreamWatcher] Bucla principală a serviciului este activă.", xbmc.LOGINFO)

    while not monitor.abortRequested():
        if monitor.waitForAbort(1):
            break

        # Remember the position of movies/episodes so a reconnect can resume
        try:
            if watcher.is_vod and watcher.isPlaying():
                watcher.last_pos = watcher.getTime()
                watcher.last_total = watcher.getTotalTime()
        except Exception:
            pass

        # Dacă redarea a funcționat stabil cel puțin 60 secunde, resetăm contorul de reîncercări
        if watcher.retry_count > 0 and watcher.isPlaying():
            if watcher.playback_start_time > 0 and (time.time() - watcher.playback_start_time > 60):
                xbmc.log(
                    "[StreamWatcher] Redare stabilă confirmată (>60s). Contor reîncercări resetat la 0.",
                    xbmc.LOGDEBUG,
                )
                watcher.retry_count = 0

    watcher.is_active = False
    watcher.cancel_reconnect = True
    xbmc.log("[StreamWatcher] Serviciul de fundal a fost oprit.", xbmc.LOGINFO)


if __name__ == "__main__":
    main()