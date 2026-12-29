# -*- coding: utf-8 -*-
# Setarea „Cont Samus": intrarea cu codul din Samus, alegerea profilului și o
# privire la ce vine din aplicație. Logica de sincronizare e în samus_sync.py.

import threading

import xbmcgui

from resources.lib import samus_sync

_TITLU = "Cont Samus"


def stare():
    """Textul afișat lângă setare."""
    if not samus_sync.cod():
        return "neconectat"
    d = samus_sync._citeste_stare()
    return "conectat · %s" % (d.get("profil_nume") or d.get("profil") or "alege profilul")


def _cu_asteptare(mesaj, fn):
    """Rulează `fn` cu un dialog de progres (PBKDF2 + rețea durează o secundă-două)."""
    dlg = xbmcgui.DialogProgressBG()
    dlg.create(_TITLU, mesaj)
    rez = {}

    def lucru():
        try:
            rez["ok"] = fn()
        except Exception as e:  # noqa: BLE001 — mesajul ajunge la om
            rez["err"] = e

    t = threading.Thread(target=lucru)
    t.start()
    t.join()
    dlg.close()
    if "err" in rez:
        raise rez["err"]
    return rez.get("ok")


def _alege_profil():
    try:
        lista = _cu_asteptare("Citesc profilurile…", samus_sync.profiluri)
    except Exception as e:
        xbmcgui.Dialog().ok(_TITLU, "Nu pot citi profilurile: %s" % e)
        return False
    if not lista:
        xbmcgui.Dialog().ok(_TITLU, "Contul nu are încă profiluri sincronizate.\n"
                                    "Deschide Samus o dată pe un aparat din cont.")
        return False
    if len(lista) == 1:
        idx = 0
    else:
        idx = xbmcgui.Dialog().select("Profilul Samus pentru acest Kodi", [p.get("name") or p.get("sid") for p in lista])
        if idx < 0:
            return False
    p = lista[idx]
    samus_sync.alege_profil(p.get("sid", ""))
    d = samus_sync._citeste_stare()
    d["profil_nume"] = p.get("name") or ""
    samus_sync._scrie_stare(d)
    _sincronizeaza()
    return True


def _sincronizeaza():
    try:
        n = _cu_asteptare("Aduc Continue Watching din Samus…", lambda: samus_sync.importa(fortat=True))
    except Exception as e:
        xbmcgui.Dialog().ok(_TITLU, "Sincronizarea a eșuat: %s" % e)
        return
    xbmcgui.Dialog().notification(_TITLU, "%d intrări actualizate din Samus" % n if n else "Totul e la zi",
                                  xbmcgui.NOTIFICATION_INFO, 4000)


def _conecteaza():
    cod = xbmcgui.Dialog().input("Codul de cont din Samus (Setări → Sync)")
    if not cod:
        return False
    try:
        _cu_asteptare("Intru în cont…", lambda: samus_sync.conecteaza(cod))
    except Exception as e:
        xbmcgui.Dialog().ok(_TITLU, str(e))
        return False
    _alege_profil()
    return True


def _rezumat():
    def citeste():
        return (samus_sync.watchlist(), samus_sync.continua(), samus_sync.vizionari())
    try:
        wl, cw, viz = _cu_asteptare("Citesc din Samus…", citeste)
    except Exception as e:
        xbmcgui.Dialog().ok(_TITLU, "Citirea a eșuat: %s" % e)
        return
    linii = ["[B]Watchlist[/B]: %d" % len(wl)]
    linii += ["  • %s (%s)" % (w.get("title"), "film" if w.get("isMovie", True) else "serial") for w in wl[:15]]
    linii += ["", "[B]Continue Watching[/B]: %d" % len(cw)]
    for c in cw[:15]:
        ep = ""
        if c.get("seasonNumber") is not None and c.get("episodeNumber") is not None:
            ep = " S%02dE%02d" % (c["seasonNumber"], c["episodeNumber"])
        dur = c.get("durationMs") or 0
        pct = " · %d%%" % (100 * (c.get("positionMs") or 0) // dur) if dur else ""
        linii.append("  • %s%s%s" % (c.get("title"), ep, pct))
    vazute = sum(1 for v in viz.values() if v.get("w"))
    linii += ["", "[B]Episoade/filme în istoric[/B]: %d (văzute până la capăt: %d)" % (len(viz), vazute)]
    xbmcgui.Dialog().textviewer("Din Samus · %s" % stare(), "\n".join(linii))


def meniu():
    """Intrarea din setări. Întoarce True dacă s-a schimbat ceva."""
    if not samus_sync.cod():
        return _conecteaza()
    optiuni = ["Sincronizează acum", "Ce vine din Samus", "Alege profilul", "Ieși din contul Samus"]
    idx = xbmcgui.Dialog().select("%s · %s" % (_TITLU, stare()), optiuni)
    if idx == 0:
        _sincronizeaza()
        return True
    if idx == 1:
        _rezumat()
        return False
    if idx == 2:
        return _alege_profil()
    if idx == 3:
        if xbmcgui.Dialog().yesno(_TITLU, "Ieși din contul Samus pe acest Kodi?"):
            _cu_asteptare("Ies din cont…", samus_sync.deconecteaza)
            return True
    return False
