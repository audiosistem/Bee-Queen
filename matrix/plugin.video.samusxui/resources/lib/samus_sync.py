# -*- coding: utf-8 -*-
# samus_sync.py — același cont ca aplicația Samus: cine pune aici codul de cont
# din Samus (Setări → Sync) vede Watchlist-ul, Continue Watching și episoadele
# văzute de pe celelalte aparate.
#
# Formatul e cel din aplicație (SyncCrypto.kt / SyncService.kt):
# - codul (12 caractere) nu pleacă de pe aparat. PBKDF2-HMAC-SHA256, salt fix
#   „samus-sync-v1", 120 000 de iterații, 64 B: SHA-256 peste primii 32 =
#   amprenta trimisă serverului, ultimii 32 = cheia AES-256-GCM;
# - documentele sunt „e1:" + base64(iv[12] | text criptat | tag[16]), cu
#   AAD = „<profil>/<colecție>";
# - profilul apare pe server ca HMAC(cheie, „profil:<syncId>")[:16] în hex;
#   lista de profiluri stă sub HMAC-ul lui „#profiluri";
# - documentul: {"items": {cheie: {"t": ms, "d": 0|1, "v": "<json>"}}}, cu
#   d = 1 pentru o intrare ștearsă.
#
# Deocamdată doar citire: nu urcăm nimic, deci nu putem strica listele contului.

import base64
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.request

try:
    import xbmc
    import xbmcvfs
    _DIR = xbmcvfs.translatePath("special://profile/addon_data/plugin.video.samusxui/")
except Exception:  # în afara Kodi (teste)
    xbmc = None
    _DIR = os.path.join(os.path.expanduser("~"), ".samusxui_sync")

try:
    from Cryptodome.Cipher import AES
except ImportError:  # pragma: no cover
    from Crypto.Cipher import AES

from resources.lib import thrax_auth

BASE = "https://api.derzis.xyz"
_FISIER = os.path.join(_DIR, "samus_sync.json")
_ALFABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_SALT = b"samus-sync-v1"
_ITERATII = 120000
_PREFIX = "e1:"

WATCHLIST = "watchlist"
PROGRES = "progres"
VIZIONARI = "vizionari"
PROFILES = "profiles"
_CAI_DE_CONT = {PROFILES: "#profiluri"}

_MESAJE = {
    "cod_invalid": "Codul nu există. Verifică-l în Samus → Setări → Sync.",
    "cod necunoscut": "Codul nu există. Verifică-l în Samus → Setări → Sync.",
    "cont_plin": "Contul are deja numărul maxim de aparate active.",
    "prea_multe_incercari": "Prea multe coduri greșite. Mai încearcă peste o oră.",
    "fara_cont": "Aparatul nu mai e în contul Samus (scos sau cod schimbat).",
}


class SyncError(Exception):
    def __init__(self, cod, eroare=""):
        self.cod = cod
        self.eroare = eroare
        Exception.__init__(self, _MESAJE.get(eroare) or ("%s (HTTP %s)" % (eroare, cod) if eroare else "HTTP %s" % cod))


def _log(msg):
    if xbmc is not None:
        xbmc.log("[SamusXUI/sync] " + msg, xbmc.LOGINFO)


# ── Starea locală ────────────────────────────────────────────────────────────

def _citeste_stare():
    try:
        with open(_FISIER, "r") as f:
            return json.load(f)
    except Exception:
        return {}


def _scrie_stare(d):
    os.makedirs(_DIR, exist_ok=True)
    tmp = _FISIER + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f)
    os.replace(tmp, _FISIER)


def cod():
    return _citeste_stare().get("cod", "")


def profil_ales():
    """syncId-ul profilului Samus urmărit de acest Kodi."""
    return _citeste_stare().get("profil", "")


def alege_profil(sid):
    d = _citeste_stare()
    d["profil"] = sid
    _scrie_stare(d)


# ── Criptare ─────────────────────────────────────────────────────────────────

def normalizeaza(text):
    return "".join(c for c in (text or "").upper() if c.isalnum())


def deriva(cod_cont):
    iesire = hashlib.pbkdf2_hmac("sha256", normalizeaza(cod_cont).encode(), _SALT, _ITERATII, 64)
    return hashlib.sha256(iesire[:32]).hexdigest(), iesire[32:]


def nume_profil(cheie, profil):
    return hmac.new(cheie, ("profil:" + profil).encode(), hashlib.sha256).digest()[:16].hex()


def decripteaza(cheie, document, context):
    if not document.startswith(_PREFIX):
        raise ValueError("document necriptat")
    brut = base64.b64decode(document[len(_PREFIX):])
    c = AES.new(cheie, AES.MODE_GCM, nonce=brut[:12], mac_len=16)
    c.update(context.encode())
    return c.decrypt_and_verify(brut[12:-16], brut[-16:]).decode("utf-8")


def cripteaza(cheie, text, context):
    iv = os.urandom(12)
    c = AES.new(cheie, AES.MODE_GCM, nonce=iv, mac_len=16)
    c.update(context.encode())
    corp, tag = c.encrypt_and_digest(text.encode("utf-8"))
    return _PREFIX + base64.b64encode(iv + corp + tag).decode()


def _cheie():
    k = _citeste_stare().get("cheie")
    if not k:
        raise SyncError(0, "fara_cod")
    return base64.b64decode(k)


# ── HTTP ─────────────────────────────────────────────────────────────────────

def _cerere(metoda, cale, corp=None):
    date = json.dumps(corp).encode() if corp is not None else None
    req = urllib.request.Request(BASE + cale, data=date, method=metoda)
    req.add_header("User-Agent", "Kodi samusxui-sync/1")
    req.add_header("Accept", "application/json")
    if date is not None:
        req.add_header("Content-Type", "application/json")
    for k, v in thrax_auth.headers().items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        text = e.read()
        if e.code == 401:
            thrax_auth.uita()
        try:
            o = json.loads(text)
            eroare = o.get("error") or (o.get("detail") or {}).get("error", "")
        except Exception:
            eroare = ""
        if eroare == "fara_cont":
            _uita_cod()
        raise SyncError(e.code, eroare)


def _uita_cod():
    d = _citeste_stare()
    for k in ("cod", "cheie", "amprenta"):
        d.pop(k, None)
    _scrie_stare(d)


# ── Cont ─────────────────────────────────────────────────────────────────────

def conecteaza(cod_cont):
    """Intră în contul Samus al codului. Aruncă SyncError cu mesaj de afișat."""
    curat = normalizeaza(cod_cont)
    if len(curat) != 12 or any(c not in _ALFABET for c in curat):
        raise SyncError(0, "cod necunoscut")
    amprenta, cheie = deriva(curat)
    _cerere("POST", "/auth/account/join", {"amprenta": amprenta})
    d = _citeste_stare()
    if d.get("cod") != curat:
        d["profil"] = ""
    d.update(cod=curat, amprenta=amprenta, cheie=base64.b64encode(cheie).decode())
    _scrie_stare(d)
    _log("intrat în contul Samus")


def deconecteaza():
    """Iese din cont (pe server și local). Ce e deja în Kodi rămâne."""
    try:
        info = _cerere("GET", "/auth/account")
        for a in info.get("devices", []):
            if a.get("acesta"):
                _cerere("DELETE", "/auth/account/devices/%s" % a["id"])
    except SyncError as e:
        _log("ieșire din cont: %s" % e)
    _uita_cod()


def aparate():
    return _cerere("GET", "/auth/account").get("devices", [])


# ── Citire ───────────────────────────────────────────────────────────────────

def citeste(colectie, profil_sid=None):
    """Intrările vii ale colecției: {cheie: (t, valoare_json)}."""
    cheie = _cheie()
    cale = _CAI_DE_CONT.get(colectie) or profil_sid or profil_ales()
    if not cale:
        raise SyncError(0, "fara_profil")
    profil = nume_profil(cheie, cale)
    r = _cerere("GET", "/sync/%s/%s" % (profil, colectie))
    doc = r.get("date")
    if not doc:
        return {}
    items = json.loads(decripteaza(cheie, doc, "%s/%s" % (profil, colectie))).get("items", {})
    out = {}
    for k, e in items.items():
        if e.get("d") == 0:
            try:
                out[k] = (e.get("t", 0), json.loads(e.get("v") or "{}"))
            except ValueError:
                pass
    return out


def profiluri():
    """[{sid, name, imageUrl}] din contul Samus, în ordinea din aplicație."""
    return [v for _, (_, v) in sorted(citeste(PROFILES).items(), key=lambda kv: kv[1][0])]


def watchlist(profil_sid=None):
    """Cele mai noi întâi, ca în Samus."""
    vii = citeste(WATCHLIST, profil_sid)
    return [v for _, v in sorted(vii.values(), key=lambda tv: -tv[0])]


def continua(profil_sid=None):
    """Continue Watching din Samus, cel mai recent întâi."""
    vii = citeste(PROGRES, profil_sid)
    return sorted((v for _, v in vii.values()), key=lambda v: -(v.get("updatedAt") or 0))


def vizionari(profil_sid=None):
    """{„tmdb|id|sS|eE" sau „tmdb|id|movie": {p, d, w, t}} (ms)."""
    out = {}
    for k, (_, v) in citeste(VIZIONARI, profil_sid).items():
        out[v.pop("k", k)] = v
    return out


# ── Din Samus în Kodi ────────────────────────────────────────────────────────
#
# Continue Watching din Samus intră în tabela `history` a addonului, deci apare
# în „Continuă vizionarea" și reia de unde ai rămas. O intrare locală mai nouă
# decât cea din Samus nu e atinsă. Ce am adus ținem minte (cheie → momentul din
# Samus): dacă dispare din Samus și n-a mai fost redată aici, o scoatem și din Kodi.

def _citeste_cu_versiune(colectie, profil_sid):
    """Ca `citeste`, dar întreabă serverul doar dacă s-a schimbat ceva (`?v=`).
    Întoarce None când documentul e același ca data trecută."""
    cheie = _cheie()
    sid = _CAI_DE_CONT.get(colectie) or profil_sid
    profil = nume_profil(cheie, sid)
    d = _citeste_stare()
    vk = "ver_%s_%s" % (sid, colectie)
    v = d.get(vk)
    cale = "/sync/%s/%s" % (profil, colectie) + ("?v=%d" % v if v is not None else "")
    r = _cerere("GET", cale)
    if r.get("neschimbat"):
        return None
    doc = r.get("date")
    items = json.loads(decripteaza(cheie, doc, "%s/%s" % (profil, colectie))).get("items", {}) if doc else {}
    d = _citeste_stare()
    d[vk] = r.get("versiune", 0)
    _scrie_stare(d)
    out = {}
    for k, e in items.items():
        if e.get("d") == 0:
            try:
                out[k] = (e.get("t", 0), json.loads(e.get("v") or "{}"))
            except ValueError:
                pass
    return out


def _ts_local(conn, tmdb_id, media, s, e):
    r = conn.execute("SELECT CAST(strftime('%s', updated_at) AS INTEGER) FROM history "
                     "WHERE tmdb_id=? AND media_type=? AND season=? AND episode=?",
                     (tmdb_id, media, s, e)).fetchone()
    return None if r is None else (r[0] or 0) * 1000


def importa(fortat=False):
    """Aduce Continue Watching și episoadele văzute din Samus. Întoarce câte
    intrări s-au schimbat în Kodi."""
    sid = profil_ales()
    if not cod() or not sid:
        return 0
    if fortat:
        d = _citeste_stare()
        for k in [k for k in d if k.startswith("ver_")]:
            d.pop(k)
        _scrie_stare(d)
    progres = _citeste_cu_versiune(PROGRES, sid)
    viz = _citeste_cu_versiune(VIZIONARI, sid)
    if progres is None and viz is None:
        return 0
    from resources.lib import db
    conn = db._connect()
    schimbate = 0
    try:
        if progres is not None:
            d = _citeste_stare()
            vechi = d.get("importat_%s" % sid, {})
            nou = {}
            for _, v in progres.values():
                if v.get("kind") == "ANIME" or not v.get("tmdbId") or int(v["tmdbId"]) <= 0:
                    continue
                tid = int(v["tmdbId"])
                media = "movie" if v.get("isMovie", True) else "tv"
                s = v.get("seasonNumber") if v.get("seasonNumber") is not None and media == "tv" else -1
                e = v.get("episodeNumber") if v.get("episodeNumber") is not None and media == "tv" else -1
                t = int(v.get("updatedAt") or 0)
                k = "%d|%s|%d|%d" % (tid, media, s, e)
                nou[k] = t
                local = _ts_local(conn, tid, media, s, e)
                # Secunde întregi în SQLite: o intrare scrisă de noi are exact t//1000*1000.
                if local is not None and local >= t // 1000 * 1000:
                    continue
                poz = (v.get("positionMs") or 0) / 1000.0
                dur = (v.get("durationMs") or 0) / 1000.0
                pct = poz / dur * 100 if dur > 0 else 0
                conn.execute(
                    """INSERT INTO history (tmdb_id, media_type, season, episode, title, poster, plot,
                                            position, duration, percent, watched, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?, datetime(?, 'unixepoch'))
                       ON CONFLICT(tmdb_id, media_type, season, episode) DO UPDATE SET
                         title=excluded.title, poster=excluded.poster, plot=excluded.plot,
                         position=excluded.position, duration=excluded.duration,
                         percent=excluded.percent, watched=excluded.watched,
                         updated_at=excluded.updated_at""",
                    (tid, media, s, e, v.get("title") or "", v.get("posterUrl") or "",
                     v.get("overview") or "", poz, dur, pct, 1 if pct >= 90 else 0, t // 1000))
                schimbate += 1
            # Scos din Continue Watching în Samus și neatins de atunci în Kodi.
            for k, t in vechi.items():
                if k in nou:
                    continue
                tid, media, s, e = k.split("|")
                local = _ts_local(conn, int(tid), media, int(s), int(e))
                if local is not None and local <= t // 1000 * 1000:
                    conn.execute("DELETE FROM history WHERE tmdb_id=? AND media_type=? AND season=? AND episode=?",
                                 (int(tid), media, int(s), int(e)))
                    schimbate += 1
            d = _citeste_stare()
            d["importat_%s" % sid] = nou
            _scrie_stare(d)
        if viz is not None:
            for k, (_, v) in viz.items():
                if not v.get("w"):
                    continue
                parti = v.get("k", k).split("|")  # tmdb|id|movie sau tmdb|id|sS|eE
                try:
                    if len(parti) == 3 and parti[2] == "movie":
                        args = (int(parti[1]), "movie", -1, -1)
                    elif len(parti) == 4:
                        args = (int(parti[1]), "tv", int(parti[2][1:]), int(parti[3][1:]))
                    else:
                        continue
                except ValueError:
                    continue
                n = conn.execute("UPDATE history SET watched=1 WHERE tmdb_id=? AND media_type=? "
                                 "AND season=? AND episode=? AND watched=0", args).rowcount
                schimbate += n
        conn.commit()
    finally:
        conn.close()
    _log("import din Samus: %d schimbări" % schimbate)
    return schimbate


def bucla(monitor, interval=120):
    """Rulează în service.py: aduce periodic ce s-a schimbat în Samus."""
    while not monitor.abortRequested():
        try:
            if cod() and profil_ales():
                n = importa()
                if n and xbmc is not None:
                    xbmc.executebuiltin("Container.Refresh")
        except Exception as e:  # rețea, cont scos etc.: încercăm la tura următoare
            _log("import eșuat: %s" % e)
        if monitor.waitForAbort(interval):
            break
