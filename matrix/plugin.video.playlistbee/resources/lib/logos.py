# -*- coding: utf-8 -*-
"""
Logo de canal TV -> imagine cu format de poster.

Problema: sigla unui canal TV este, in general, o imagine orizontala
(240x146 pentru listele playlistbee), dar skin-urile o afiseaza intr-un
control de imagine cu format de poster (2:3). Cu aspectratio "scale" sigla
este intinsa pe toata inaltimea si pare enorma si taiata; cu "keep" ar
aparea prea mica, in colt.

Solutia: pluginul preia sigla, o aseaza centrare pe o plansa transparenta
2:3 (formatul de poster) si o foloseste ca imagine. Astfel, indiferent ce
aspectratio foloseste skin-ul (scale / keep / center), sigla apare cu
proportiile corecte, centrata si la o dimensiune rezonabila.

Este complet independenta de skin: se aplica doar listelor de canale live
(filme si seriale nu sunt atinse - raman posterele lor).
"""

import os
import threading
import time

try:
    from PIL import Image
    _HAS_PIL = True
except Exception:
    _HAS_PIL = False

# Formatul planei: 2:3 (portrait de poster), latime x inaltime.
# Folosit si pentru a calcula marimea siglei pe plansa.
CANVAS_W = 1000
CANVAS_H = 1500

# Cat de mult din latime poate ocupa sigla pe plansa.
# Sub 1.0 lasa margine pe dreapta/stanga, ca sigla sa nu atinga marginile.
LOGO_WIDTH_RATIO = 0.82

# Latimea/inaltimea maxima a siglei in pixeli (dupa scalare, inainte de
# centrare pe plansa). Evita ca o sigla mica sa fie marita exagerat.
MAX_LOGO_WIDTH = 900

# Ultima eroare din pad_logo (None daca ultimul apel a reusit).
# Folosita doar pentru diagnoza, ex. logata de apelant.
LAST_ERROR = None

# Negative cache pentru siglele care nu se mai descarca (404 / timeout / host
# mort): fara ea, fiecare deschidere de lista reincearca aceleasi URL-uri,
# ceea ce intarzia navigarea cu mai multe secunde.
FAIL_TTL = 6 * 3600   # 6 ore


def _fail_path(cache_dir, url):
    import hashlib
    return os.path.join(cache_dir, 'fail_{0}.txt'.format(
        hashlib.md5(url.encode('utf-8')).hexdigest()))


def _cache_path(cache_dir, url):
    import hashlib
    return os.path.join(cache_dir, 'logo_{0}.png'.format(
        hashlib.md5(url.encode('utf-8')).hexdigest()))


def pad_logo(url, cache_dir, download=None, timeout=5):
    """
    Returns the path of a local PNG where the logo is centred on a 2:3
    transparent canvas, or None if the logo could not be prepared
    (the caller then keeps the original URL).

    'download' is an optional callable(url) -> bytes, used for testing
    outside Kodi; by default the image is fetched with urllib.
    """
    global LAST_ERROR
    LAST_ERROR = None
    if not url or not url.lower().startswith('http'):
        LAST_ERROR = 'not an http url'
        return None
    if not _HAS_PIL:
        LAST_ERROR = 'PIL not available'
        return None

    path = _cache_path(cache_dir, url)
    if os.path.isfile(path):
        try:
            if os.path.getsize(path) > 0:
                return path
        except Exception:
            pass
        try:
            os.remove(path)
        except Exception as ex:
            LAST_ERROR = 'cache remove: %s' % ex
            return None

    fail_path = _fail_path(cache_dir, url)
    try:
        if os.path.isfile(fail_path) and time.time() - os.path.getmtime(fail_path) < FAIL_TTL:
            LAST_ERROR = 'negative cache'
            return None
    except Exception:
        pass

    def _mark_fail(reason):
        global LAST_ERROR
        LAST_ERROR = reason
        try:
            with open(fail_path, 'w', encoding='utf-8') as f:
                f.write(str(int(time.time())))
        except Exception:
            pass
        return None

    if not os.path.isdir(cache_dir):
        try:
            os.makedirs(cache_dir, exist_ok=True)
        except TypeError:
            # Python 2 style makedirs without exist_ok (not the case on Kodi
            # 19+, kept only as a safety net)
            try:
                os.makedirs(cache_dir)
            except Exception as ex:
                LAST_ERROR = 'mkdir: %s' % ex
                return None
        except Exception as ex:
            LAST_ERROR = 'mkdir: %s' % ex
            return None

    data = None
    try:
        if download is not None:
            data = download(url)
        else:
            import urllib.request
            req = urllib.request.Request(url)
            req.add_header('User-Agent',
                           'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                           'AppleWebKit/537.36 (KHTML, like Gecko) '
                           'Chrome/120.0 Safari/537.36')
            data = urllib.request.urlopen(req, timeout=timeout).read()
    except Exception as ex:
        return _mark_fail('download: %s' % ex)
    if not data:
        return _mark_fail('empty download')

    try:
        import io
        logo = Image.open(io.BytesIO(data))
        logo.load()
        logo = logo.convert('RGBA')
    except Exception as ex:
        return _mark_fail('decode: %s' % ex)

    # Sigla este deja portrait (mai inalta decat lata, ex. poster) - nu are
    # nevoie de planare, imaginea se foloseste asa cum este. O sigla
    # orizontala (w/h > 0.9) se planuieste mai jos.
    try:
        w, h = logo.size
    except Exception as ex:
        LAST_ERROR = 'size: %s' % ex
        return None
    if h > 0 and float(w) / float(h) <= 0.9:
        # Deja portrait - nu e o eroare, doar nu are nevoie de planare.
        return None

    try:
        # Scalam sigla ca sa încapă latimea maxima si marginea dorita.
        max_w = int(CANVAS_W * LOGO_WIDTH_RATIO)
        if logo.width > MAX_LOGO_WIDTH:
            max_w = min(max_w, MAX_LOGO_WIDTH)
        scale = float(max_w) / float(logo.width)
        new_w = max(1, int(logo.width * scale))
        new_h = max(1, int(logo.height * scale))
        if new_w > CANVAS_W or new_h > CANVAS_H:
            s2 = min(float(CANVAS_W) / new_w, float(CANVAS_H) / new_h)
            new_w = max(1, int(new_w * s2))
            new_h = max(1, int(new_h * s2))
        resized = logo.resize((new_w, new_h), Image.LANCZOS)

        canvas = Image.new('RGBA', (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
        canvas.paste(resized, ((CANVAS_W - new_w) // 2, (CANVAS_H - new_h) // 2),
                    resized)
        # Scriem intai intr-un fisier temporar si abia apoi il redenumim,
        # ca un PNG pe jumatate scris sa nu ramana niciodata in cache.
        # Nume unic per thread: mai multi workeri pot pregati aceeasi sigla
        # simultan fara sa se calce peste acelasi fisier .tmp (WinError 32).
        tmp = '%s.%d.tmp' % (path, threading.get_ident())
        # compress_level=1: PNG-ul e scris de 3-5x mai repede (si citit la fel
        # de repede in Kodi), important la prima deschidere a unei liste cu
        # zeci de sigle.
        canvas.save(tmp, 'PNG', compress_level=1)
        # Pe Windows, inlocuirea poate esua scurt daca Kodi citeste inca
        # PNG-ul vechi; incercam de cateva ori inainte sa abandonam.
        for _attempt in range(4):
            try:
                os.replace(tmp, path)
                break
            except OSError:
                if _attempt == 3:
                    raise
                time.sleep(0.03 * (_attempt + 1))
        try:
            if os.path.isfile(fail_path):
                os.remove(fail_path)
        except Exception:
            pass
    except Exception as ex:
        LAST_ERROR = 'compose/save: %s' % ex
        return None

    try:
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            LAST_ERROR = None
            return path
    except Exception:
        pass
    LAST_ERROR = 'output missing after save'
    return None
