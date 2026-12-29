"""Hubul Thrax (/hub/sources): toți providerii server-side într-un singur apel.

Răspunsul e NDJSON în flux, câte o linie pe provider, în ordinea ținută pe
server (`HUB_ORDINE`). Fiecare linie are forma brută a endpointului individual
(`{"source": 13, "name": "rivestream", "sources": [...]}`), sau `error` /
`skipped`; la final `{"done": true}`.

Fiecare provider își scrie fluxurile în slotul lui din `results`
(`SLOT_BAZA + indice`) imediat ce linia sosește, deci dialogul de surse le
adaugă din mers, exact ca la firele individuale. Serverul ține cache 10 min,
întrerupător pentru providerii căzuți și oprire după „suficient".
"""
import json
import threading
import time

import urllib.parse

import requests as _req
import xbmc

from resources.lib.resolvers._common import THRAX_BASE, THRAX_HEADERS, _stamp_token

SLOT_BAZA = 50

# indice hub -> prefixul din samusxui. Cei care existau deja ca resolvere
# individuale își păstrează prefixul (nume, ordine, provider memorat).
PREFIXE = {
    1: '[MOVY]', 2: '[VDY]', 4: '[VDL]', 7: '[MNT]', 8: '[VSE]', 10: '[VDR]',
    11: '[CSRC]', 12: '[VSME]', 13: '[RIVE]', 14: '[VYL]', 15: '[KISS]',
    17: '[DIR]', 18: '[SWH]', 19: '[MBX]',
}
# „Destul" pentru cine nu adaugă surse din mers (serialele): ca în aplicație,
# 3 provideri cu fluxuri sau ASTEPTARE_S de la primul flux.
SUFICIENT = 3
ASTEPTARE_S = 4.0
# Catalogul (16) e același cu /movie și /tv, pe care samusxui le cere deja
# separat (sursa „Thrax", 0,2 s) — din hub ar ieși dubluri.
_IGNORATE = {16}


def prefixe_sloturi(n=20):
    """Prefixele pentru sloturile SLOT_BAZA … SLOT_BAZA+n-1."""
    return [PREFIXE.get(i) for i in range(n)]


def _antete_kodi(url, referer, headers):
    """Referer + antetele sursei în sintaxa Kodi `url|Cheie=Valoare&...`."""
    if not url or '|' in url:
        return url
    parts, vazute = [], set()
    if referer:
        parts.append(f"Referer={referer}")
        vazute.add('referer')
    for k, v in (headers or {}).items():
        if not k or k.lower() in vazute or v is None:
            continue
        # Cookie-ul MovieBox (politica CloudFront) are `;` și `=`; codat, ca să
        # nu se rupă la despărțirea `&`/`=` (Kodi și ISA decodează valoarea).
        if any(c in str(v) for c in ';&%'):
            v = urllib.parse.quote(str(v), safe='')
        parts.append(f"{k}={v}")
        vazute.add(k.lower())
    return f"{url}|{'&'.join(parts)}" if parts else url


def _parseaza(surse, nume):
    out, token_cache = [], {}
    for s in surse:
        url = s.get('url')
        if not url or s.get('resolve_on_device'):
            continue
        referer = s.get('referer', '')
        url = _stamp_token(url, s.get('token_url'), referer, token_cache)
        titlu = (s.get('title') or '').strip()
        if titlu.startswith('Vyla · '):
            titlu = titlu[len('Vyla · '):]
        titlu = titlu or s.get('server') or nume
        direct = s.get('direct', True)
        intrare = {
            'url':          _antete_kodi(url, referer, s.get('headers')) if direct else url,
            'quality':      s.get('quality', ''),
            'title_line':   titlu,
            'display_name': titlu,
            'direct':       direct,
            'subtitles':    s.get('subtitles') or [],
        }
        # StreamWish servește HLS ca `master.txt`. Fără tip declarat, Kodi îl
        # ghicește după extensie când nu reușește să-l afle de la server, îl
        # deschide ca fișier, iar ffmpeg cere varianta fără Referer → 404.
        if url.split('|')[0].split('?')[0].lower().endswith('.txt'):
            intrare['mime'] = 'application/vnd.apple.mpegurl'
        out.append(intrare)
    return out


def get_sources(tmdb_id, media_type, results, season=None, episode=None,
                title='', year=None, imdb_id='', gata=None):
    """Citește hubul și umple sloturile din `results` pe măsură ce sosesc.

    `gata` (threading.Event), dacă e dat, se setează când sunt destule surse
    ca să nu mai merite așteptat; citirea continuă în fundal.
    """
    gata = gata or threading.Event()
    cu_fluxuri = 0
    params = {'tmdb_id': tmdb_id, 'type': media_type}
    # DASH (MovieBox) merge doar prin inputstream.adaptive.
    if xbmc.getCondVisibility('System.HasAddon(inputstream.adaptive)'):
        params['dash'] = 1
    if season is not None and episode is not None:
        params.update(season=season, episode=episode)
    if title:
        params['title'] = title
    if year:
        params['year'] = year
    if imdb_id:
        params['imdb_id'] = imdb_id
    t0 = time.time()
    rezumat = []
    try:
        # (conectare, tăcere între linii): hubul tace cât lucrează un provider
        # lent (VidSrcMe are termen 40 s pe server).
        with _req.get(f"{THRAX_BASE}/hub/sources", params=params, headers=THRAX_HEADERS,
                      stream=True, timeout=(10, 60)) as r:
            r.raise_for_status()
            for linie in r.iter_lines():
                if not linie:
                    continue
                d = json.loads(linie)
                if d.get('done'):
                    break
                idx = d.get('source')
                if idx is None or idx in _IGNORATE or idx not in PREFIXE:
                    continue
                nume = d.get('name') or str(idx)
                if 'sources' in d:
                    surse = _parseaza(d['sources'], nume)
                    if surse:
                        cu_fluxuri += 1
                        if cu_fluxuri == 1:
                            threading.Timer(ASTEPTARE_S, gata.set).start()
                        if cu_fluxuri >= SUFICIENT:
                            gata.set()
                    rezumat.append(f"{nume}={len(surse)}@{time.time() - t0:.1f}s")
                else:
                    surse = []
                    rezumat.append(f"{nume}={d.get('error') or d.get('skipped')}")
                if results[SLOT_BAZA + idx] is None:
                    results[SLOT_BAZA + idx] = surse
    except Exception as e:
        xbmc.log(f'[Samus/hub] {tmdb_id}: {e}', xbmc.LOGWARNING)
    xbmc.log(f'[Samus/hub] {tmdb_id} {media_type} s{season} e{episode}: '
             f'{" ".join(rezumat)} | {time.time() - t0:.1f}s', xbmc.LOGINFO)
    gata.set()
    # Providerii care n-au trimis linie (conexiune ruptă): sloturi goale,
    # ca dialogul să nu-i mai aștepte.
    for idx in PREFIXE:
        if results[SLOT_BAZA + idx] is None:
            results[SLOT_BAZA + idx] = []
    return []
