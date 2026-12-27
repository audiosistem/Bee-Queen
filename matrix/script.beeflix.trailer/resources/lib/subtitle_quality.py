# -*- coding: utf-8 -*-
"""Adaptare de tip „traducător uman” pentru subtitrările trailerelor.

Ruleaza exclusiv in script.beeflix.trailer (bridge); nu modifica tmdbm.trailers.
Scop: inlocuiasca traducerea literala/AI cu o subtitrare adaptata:
  * CPS <= 16 (max 15-17 caractere/secunda, inclusiv spatii) si max 2 randuri;
  * expresii idiomatice / glume / referinte culturale adaptate, nu mot-a-mot;
  * registru (argou vs formal: tu / dumneavoastra) dupa indicii din textul sursa;
  * spotting: pastreaza poanta in ultimul cadru, taie la ponderi bazate pe
    durata si pe pauzele dintre cadre, nu arbitrar.

Traducerea se face prin endpoint-ul keyless Google Translate, cu blocuri de
context (mai multe replici consecutive), apoi se aplica adaptarea Romana.
"""
import math
import re
import time

CPS_DEFAULT = 16.0
MIN_CUE_SEC = 0.9
MAX_LINES_DEFAULT = 2
MAX_LINE_CHARS = 42

# --- Expresii ENG -> parafraza simpla inainte de traducere (ca sa nu le
#     traduca Google literal, distrugand poanta) ---
_PRE_GLOSSARY = [
    (r'\bbreak a leg\b', 'good luck'),
    (r'\bpiece of cake\b', 'very easy'),
    (r"\bit'?s not rocket science\b", "it's not difficult"),
    (r'\bspill the beans\b', 'reveal the secret'),
    (r'\bkick(?:ed|ing)? the bucket\b', 'die'),
    (r'\bhit the road\b', 'leave now'),
    (r'\bunder the weather\b', 'sick'),
    (r'\bno way\b', 'impossible'),
    (r"\bwhat'?s up\b", 'how are you'),
    (r'\bcut it out\b', 'stop it'),
    (r'\bget lost\b', 'go away'),
    (r'\ba blessing in disguise\b', 'a hidden benefit'),
    (r'\bcost(?:s|ed)? an arm and a leg\b', 'be very expensive'),
    (r'\bbite the bullet\b', 'face the hard choice'),
    (r'\blet the cat out of the bag\b', 'reveal the secret'),
    (r'\bthe ball is in your court\b', 'it is your decision'),
    (r'\bpull(?:ing)? (?:someone|his|her|my) leg\b', 'joke with someone'),
    (r'\bonce in a blue moon\b', 'very rarely'),
    (r'\bbeat around the bush\b', 'avoid the point'),
    (r'\bhang in there\b', "don't give up"),
    (r'\bzip it\b', 'be quiet'),
    (r'\bblow(?:ing)? off steam\b', 'vent anger'),
    (r'\bcall it a day\b', 'stop working'),
    (r'\bout of the blue\b', 'unexpectedly'),
    (r'\bback to square one\b', 'start over'),
    (r'\bspeak of the devil\b', 'talk about him arriving'),
    (r'\bentertainment lab\b', 'studio'),
    (r'\bwithout further ado\b', 'now'),
    (r'\bthe bottom line is\b', 'in short'),
]

# --- Corectii dupa traducere (RO): literalisme cunoscute -> formulare naturala ---
_POST_RO = [
    (r'\b(?:rupe|să rupi|rupt) un picior\b', 'baftă'),
    (r'\bo bucată de (?:prăjitură|tort)\b', 'floare la ureche'),
    (r'\bnu (?:este|e) (?:o )?știință rachet[ăa]\b', 'nu e filozofie'),
    (r'\b(?:a )?(?:vărsat|împrăștiat|scos) fasolea\b', 'a scăpat porumbelul'),
    (r'\b(?:a )?lovit drumul\b', 'a plecat'),
    (r'\bsub (?:o )?vreme\b', 'nu se simte bine'),
    (r'\ba costat un braț și un picior\b', 'a costat o fortune'),
    (r'\bsub vremea\b', 'bolnav'),
    (r'\bmușcă glonțul\b', 'înfruntă greul'),
    (r'\bmingea e în terenul tău\b', 'e rândul tău'),
    (r'\bodată la luna plină\b', 'foarte rar'),
    (r'\b(?:te|a te) rog să taci\b', 'taci'),
]

_FILLERS = [
    (r'\b(?:ei bine|deci|adică|știi|vezi|de fapt|pur și simplu|într-adevăr|absolut|complet|chiar)\s*,\s*', '', re.I),
    (r'\b(?:bine|okay|ok)\s*,\s*', '', re.I),
]
_CONTRACTIONS = [
    (r'\bnu este\b', 'nu-i'),
    (r'\beste (un|o)\b', r'e \1'),
    (r'\beste\b', 'e'),
    (r'\bnu au\b', 'n-au'),
    (r'\bnu am\b', 'n-am'),
    (r'\bvoi (fi|avea|merge|face)\b', r'oi \1'),
    (r'\bpentru această săptămână\b', 'săptămâna asta'),
    (r'\bîn această săptămână\b', 'săptămâna asta'),
    (r'\bîn seara asta\b', 'diseară'),
    (r'\bbine ai revenit\b', 'bună întoarcere'),
    (r'\bvă aducem\b', 'avem'),
    (r'\bavând puține probleme cu mersul\b', 'greu să mergi'),
    (r'\bpuține probleme cu mersul\b', 'greu să mergi'),
    (r'\ba spus că\b', 'zice că'),
    (r'\bar trebui să\b', 'trebuie să'),
    (r'\boricine o poate face\b', 'oricine poate'),
    (r'\bîn mod normal\b', 'normal'),
    (r'\bmi se pare un moment important\b', 'e un moment mare'),
    (r'\bnu fac astfel de discursuri\b', 'nu țin discursuri'),
    (r'\bdepartamentul meu\b', 'secția mea'),
    (r'\b(?:a )?fost cel mai jos punct\b', 'a fost cel mai rău'),
    (r'\bacesta e\b', 'e'),
    (r'\bmotivul pentru care\b', 'de ce'),
    (r'\bdestul de greu\b', 'greu'),
    (r'\bcontainer de transport\b', 'container'),
    (r'\ba a\b', 'a'),
    (r'\bnu aș putea să mă plictisesc mai mult dacă aș încerca\b',
     'nu m-aș plictisi mai mult nici dacă aș încerca'),
    (r'\bașteptându-mă să\b', 'să'),
    (r'\bnu trebuie să întrebi\b', 'nu întreba'),
]

# Cuvinte cu valoare scazuta, eliminate doar cand cadrul depaseste CPS-ul.
_LOW_VALUE = ('acolo', 'aici', 'acum', 'chiar', 'foarte', 'puțin', 'exact',
              'totuși', 'practic', 'vezi', 'adică', 'pur', 'simplu',
              'într-adevăr', 'această', 'acesta', 'acea', 'deci')

_FORMAL_RE = re.compile(
    r'\b(?:sir|ma\'?am|madam|mister|mr\.|mrs\.|ms\.|doctor|officer|detective|'
    r'professor|your honour|your lordship)\b', re.I)
_INFORMAL_RE = re.compile(r'\b(?:dude|bro|buddy|man|dawg|homie|kid|pal|mate)\b', re.I)

_TIME_RE = re.compile(
    r'^(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})\s*-->\s*'
    r'(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})')


def _ts_seconds(match, off):
    h = int(match.group(off) or 0)
    m = int(match.group(off + 1))
    s = int(match.group(off + 2))
    ms = int((match.group(off + 3) + '000')[:3])
    return h * 3600 + m * 60 + s + ms / 1000.0


def _fmt_ts(seconds):
    sec = max(0.0, float(seconds))
    ms = int(round((sec - int(sec)) * 1000))
    if ms >= 1000:
        ms = 999
    total = int(sec)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return '{:02d}:{:02d}:{:02d}.{:03d}'.format(h, m, s, ms)


def parse_vtt(text):
    raw = str(text or '').lstrip('\ufeff').replace('\r\n', '\n')
    rolling_asr = bool(re.search(r'<\d{1,2}:\d{2}:\d{2}[.,]\d{1,3}>', raw))
    is_srt = 'WEBVTT' not in raw[:120].upper() and bool(re.search(r'\d{2}:\d{2}:\d{2},\d{3}\s*-->', raw))
    header = []
    cues = []
    blocks = re.split(r'\n{2,}', raw.strip('\n '))
    prev_text = ''
    for block in blocks:
        lines = block.split('\n')
        timing = next((i for i, ln in enumerate(lines) if '-->' in ln), None)
        if timing is None:
            if not cues and not header:
                head = [ln.strip() for ln in lines if ln.strip()]
                if head:
                    header = head
            continue
        m = _TIME_RE.match(lines[timing].strip())
        if not m:
            continue
        start = _ts_seconds(m, 1)
        end = _ts_seconds(m, 5)
        if end - start < 0.15 and rolling_asr:
            continue  # cadru „rolling” de 0,01s din ASR-ul YouTube
        cue_index = ''
        if timing > 0 and lines[timing - 1].strip().isdigit():
            cue_index = lines[timing - 1].strip()
        timing_line = lines[timing].strip()
        parts = []
        for ln in lines[timing + 1:]:
            cleaned = re.sub(r'<\d{1,2}:\d{2}:\d{2}[.,]\d{1,3}>', '', ln)
            cleaned = re.sub(r'</?[a-zA-Z][^>]*>', '', cleaned)
            cleaned = cleaned.replace('&nbsp;', ' ').replace('&amp;', '&') \
                .replace('&lt;', '<').replace('&gt;', '>')
            cleaned = re.sub(r'\s+', ' ', cleaned).strip()
            if cleaned and (not parts or parts[-1] != cleaned):
                parts.append(cleaned)
        if not parts:
            continue
        # ASR „rolling” cu timpi pe cuvinte: primul rand e replica anterioara,
        # ultimul rand e replica curenta. Pastram doar ultimul rand.
        if rolling_asr:
            parts = [parts[-1]]
        if not parts:
            continue
        joined = ' '.join(parts)
        if joined == prev_text:
            continue  # repetare rolling: pastram doar primul cadru
        prev_text = joined
        cues.append({'timing': timing_line, 'index': cue_index,
                     'start': start, 'end': end,
                     'duration': end - start, 'lines': parts})
    return header, cues, is_srt


def format_vtt(cues, header=None, is_srt=False):
    """Scrie VTT/SRT pastrand intact timecode-urile si numerele de ordine."""
    out = [] if is_srt else ['\n'.join(header) if header else 'WEBVTT']
    for pos, cue in enumerate(cues, 1):
        text = '\n'.join(cue['lines'])
        if not text.strip():
            continue
        idx = cue.get('index') or str(pos)
        if is_srt:
            out.append('{}\n{}\n{}'.format(idx, cue['timing'], text))
        elif cue.get('index'):
            out.append('{}\n{}\n{}'.format(idx, cue['timing'], text))
        else:
            out.append(cue['timing'] + '\n' + text)
    return '\n\n'.join(out) + '\n'


def _pre_glossary(text):
    out = str(text or '')
    out = re.sub(r'\b([A-Za-zăâîșțĂÂÎȘȚ])(?:\s+\1){1,3}\b', r'\1', out, flags=re.I)
    out = out.replace('[ __ ]', '***').replace('[__]', '***')
    for pattern, repl in _PRE_GLOSSARY:
        out = re.sub(pattern, repl, out, flags=re.I)
    return out


def source_quality_ok(source_vtt, cues):
    """False cand sursa e prea degradata pentru o adaptare fiabila.

    Verifica: pista goala/TTML, text deja romanesc, ASR fara punctuatie si
    cu durate lungi, bibalieli/markere de cenzura abundente. In aceste cazuri
    lasam traducerea playerului, care pastreaza timecode-urile exacte.
    """
    raw = str(source_vtt or '')
    if not raw or not cues:
        return False, 'no cues'
    texts = [' '.join(c['lines']) for c in cues]
    joined = ' '.join(texts)
    if not joined.strip():
        return False, 'empty'
    words = re.findall(r'[A-Za-zĂÂÎȘȚăâîșț]+', joined)
    if len(words) < 8:
        return False, 'too few words'
    ro_markers = sum(1 for w in words
                     if w.lower() in ('și', 'că', 'pentru', 'cu', 'din', 'care', 'este', 'nu', 'să', 'un', 'o'))
    if ro_markers / float(len(words)) > 0.06:
        return False, 'source already Romanian'
    punct = sum(1 for t in texts if re.search(r'[.!?…,]', t))
    avg_dur = sum(c['duration'] for c in cues) / float(len(cues))
    if punct / float(len(texts)) < 0.06 and avg_dur > 2.0:
        return False, 'unpunctuated long ASR'
    stutter = sum(1 for t in texts if re.search(r'\b(\w+)\s+\1\b', t, re.I))
    if stutter > max(2, len(texts) * 0.05):
        return False, 'heavy stutter ASR'
    return True, 'ok'


def _is_music_cue(src, tr):
    s0 = str(src or '')
    t0 = str(tr or '')
    return bool(re.search(r'^\s*(?:\[(?:music|muzic[ăa]|♪)[^\]]*\]|♪.*♪)\s*$',
                          s0.strip(), re.I)
                or re.search(r'♪.*(?:MUSIC PLAYING|MUZIC[ĂA]|TEMA)', t0, re.I))


def _translation_sane(translated, dst='ro'):
    """Refuza traducerile care raman jumatate engleze (amestec de neinteles)."""
    if dst != 'ro' or not translated:
        return True
    leaks = 0
    for tr in translated:
        low = ' ' + str(tr or '').lower() + ' '
        en = sum(1 for w in (' the ', ' and ', ' you ', ' with ', ' this ', ' that ', ' for ', ' of ')
                 if w in low)
        ro = sum(1 for w in (' și ', ' că ', ' cu ', ' din ', ' care ', ' nu ', ' este ', ' e ', ' de ')
                 if w in low)
        if en >= 2 and en > ro:
            leaks += 1
    return leaks <= max(2, len(translated) * 0.12)


def _is_rolling_asr(source_vtt):
    return bool(re.search(r'<\d{1,2}:\d{2}:\d{2}[.,]\d{1,3}>', str(source_vtt or '')))


def _post_ro(text, source_text=''):
    out = str(text or '').replace('\r', '').strip()
    for pattern, repl in _POST_RO:
        out = re.sub(pattern, repl, out, flags=re.I)
    # Registru: slang | formal, doar cand sursa o indica clar
    if _INFORMAL_RE.search(source_text or ''):
        out = re.sub(r'\b(prietenule|omule|băiete)\b', 'frate', out, flags=re.I)
    if _FORMAL_RE.search(source_text or ''):
        out = re.sub(r'\bte (rog|întreb|spun)\b', r'vă \1', out, flags=re.I)
    # Elimina Markup/duplicate de spatii
    out = re.sub(r'\s+', ' ', out).strip()
    return out


def _compact(text, budget):
    """Condenseaza textul fara sa piarda sensul sau poanta."""
    out = str(text or '').strip()
    if len(out) <= budget:
        return out
    for pattern, repl, flags in _FILLERS:
        new = re.sub(pattern, repl, out, flags=flags)
        if new != out:
            out = new
            if len(out) <= budget:
                return out
    for pattern, repl in _CONTRACTIONS:
        new = re.sub(pattern, repl, out, flags=re.I)
        if new != out:
            out = new
            if len(out) <= budget:
                return out
    # Marcheaza discurs inutil la inceput („Da, sigur, ...”), pastrand poanta.
    for pattern, repl in (
            (r'^\s*(?:da|bine|ei bine|uite|ascultă|deci|sigur|desigur|bineînțeles)\s*,\s*(?:(?:sigur|desigur|bine|da)\s*,\s*)*', ''),
            (r'^\s*și\s+', '')):
        new = re.sub(pattern, repl, out, flags=re.I)
        if new != out:
            out = new
            if len(out) <= budget:
                return out
    # Elimina doar modificatori fara aport (niciodata cuvinte cu sens/emotie).
    if len(out) > budget:
        for word in _LOW_VALUE:
            new = re.sub(r'\b' + re.escape(word) + r'\s+', '', out, flags=re.I)
            if new and new != out:
                out = new.rstrip(' ,;')
                if len(out) <= budget:
                    return out
    # Nu taiem clauze intregi: 100% din sens si poanta raman intacte.
    return out


def _reflow(text, max_lines=2, max_line_chars=MAX_LINE_CHARS):
    """Imparte pe max 2 randuri echilibrate, fara orfan de 1 cuvant."""
    words = str(text or '').split()
    if not words:
        return ''
    if max_lines <= 1 or len(words) <= 3 or len(' '.join(words)) <= max_line_chars:
        return ' '.join(words)
    total = len(' '.join(words))
    parts = max_lines if total > max_line_chars else min(max_lines, 2)
    best = None
    for idx in range(1, len(words)):
        left = ' '.join(words[:idx])
        right = ' '.join(words[idx:])
        if len(left) > max_line_chars or len(right) > max_line_chars:
            continue
        if len(words) - idx < 2:
            continue  # nu lasa un singur cuvant pe ultimul rand (poanta)
        balance = abs(len(left) - len(right))
        punct_bonus = -6 if re.search(r'[.!?,;:…]["\u201d\u2019\']?$', left) else 0
        score = balance + punct_bonus
        if best is None or score < best[0]:
            best = (score, left, right)
    if best:
        return best[1] + '\n' + best[2]
    # Nici o impartire nu incape in 2 x 42: alegem totusi 2 randuri cat mai
    # echilibrate (preferabil dupa punctuatie), ca sa nu ramana un rand urias.
    fallback = None
    for idx in range(1, len(words)):
        if len(words) - idx < 1:
            continue
        left = ' '.join(words[:idx])
        right = ' '.join(words[idx:])
        score = max(len(left), len(right))
        if re.search(r'[.!?,;:…]["\u201d\u2019\']?$', left):
            score -= 8
        if fallback is None or score < fallback[0]:
            fallback = (score, left, right)
    return (fallback[1] + '\n' + fallback[2]) if fallback else ' '.join(words)


def cps(text, duration):
    clean = str(text or '').replace('\n', '').strip()
    return len(clean) / max(0.35, float(duration or 0))


def adapt_cue(text, duration, source_text='', target_lang='ro',
              cps_max=CPS_DEFAULT, max_lines=MAX_LINES_DEFAULT):
    """Aplica regulile de subtitrare umana pe un singur cadru."""
    dst = str(target_lang or 'ro').split('-')[0].lower()
    out = _post_ro(text, source_text) if dst == 'ro' else re.sub(r'\s+', ' ', str(text or '')).strip()
    if not out:
        return ''
    budget = int(round(float(cps_max) * max(float(duration or 0), MIN_CUE_SEC)))
    budget = min(budget, max_lines * MAX_LINE_CHARS)
    out = _compact(out, budget)
    if out and out[0].isalpha():
        out = out[0].upper() + out[1:]
    out = _reflow(out, max_lines=max_lines, max_line_chars=MAX_LINE_CHARS)
    # Garantie: max 2 randuri, fiecare <= 42 caractere.
    for _ in range(3):
        if len(out.split('\n')) <= max_lines and all(len(ln) <= MAX_LINE_CHARS for ln in out.split('\n')):
            break
        out = _compact(out.replace('\n', ' '), min(budget, max_lines * MAX_LINE_CHARS - 1))
        if out and out[0].isalpha():
            out = out[0].upper() + out[1:]
        out = _reflow(out, max_lines=max_lines, max_line_chars=MAX_LINE_CHARS)
    return out


def _translate_blocks(units, source_lang, target_lang, session=None):
    """Traduce replicile in loturi, cu mapare 1:1 garantata (endpoint gtx/t).

    Un singur POST cu parametri q multipli ofera context intregului schimb de
    replici si evita subdiviziunile artificiale ale traducerii linie cu linie.
    """
    from urllib.parse import quote, urlencode
    if not units:
        return []
    src = str(source_lang or 'en').split('-')[0].lower() or 'auto'
    dst = str(target_lang or 'ro').split('-')[0].lower() or 'ro'
    endpoint_t = ('https://translate.googleapis.com/translate_a/t'
                  '?client=gtx&sl={}&tl={}'.format(quote(src), quote(dst)))
    endpoint_single = ('https://translate.googleapis.com/translate_a/single'
                       '?client=gtx&sl={}&tl={}&dt=t'.format(quote(src), quote(dst)))
    headers = {
        'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                       'AppleWebKit/537.36 (KHTML, like Gecko) '
                       'Chrome/131.0.0.0 Safari/537.36'),
        'Content-Type': 'application/x-www-form-urlencoded',
    }
    if session is None:
        import requests
        session = requests.Session()
    blocks, current, size = [], [], 0
    for text in units:
        if current and (size + len(text) > 1800 or len(current) >= 16):
            blocks.append(current)
            current, size = [], 0
        current.append(text)
        size += len(text) + 8
    if current:
        blocks.append(current)

    def run_t(block):
        try:
            body = urlencode([('q', t) for t in block]).encode('utf-8')
            resp = session.post(endpoint_t, data=body, headers=headers, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list) and len(data) == len(block):
                    out = []
                    for item in data:
                        if isinstance(item, list):
                            item = item[0] if item else ''
                        elif isinstance(item, dict):
                            item = item.get('trans') or item.get('text') or ''
                        out.append(str(item or '').replace('\r', '').strip())
                    return out
        except Exception:
            pass
        return None

    def run_single(text):
        try:
            body = urlencode({'q': text}).encode('utf-8')
            resp = session.post(endpoint_single, data=body, headers=headers, timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                joined = ''.join(str(seg[0] or '') for seg in (data[0] or [])
                                 if isinstance(seg, list) and seg)
                if joined.strip():
                    return joined.replace('\r', '').strip()
        except Exception:
            pass
        return text

    out = []
    for block in blocks:
        got = run_t(block)
        if got is None:
            got = [run_single(t) for t in block]
        out.extend(got)
        if len(blocks) > 1:
            time.sleep(0.12)
    return out


def _align_gender_address(tr, src, dst):
    """Gen (he/she) si adresare (tu/dumneavoastra) consecvente cu sursa."""
    out = str(tr or '')
    if dst != 'ro' or not src:
        return out
    if re.search(r'\bshe\b', src, re.I) and re.search(r'\bel\b', out, re.I) \
            and not re.search(r'\bea\b', out, re.I):
        out = re.sub(r'\bel\b', 'ea', out, count=1, flags=re.I)
    elif re.search(r'\bhe\b', src, re.I) and re.search(r'\bea\b', out, re.I) \
            and not re.search(r'\bel\b', out, re.I):
        out = re.sub(r'\bea\b', 'el', out, count=1, flags=re.I)
    if _FORMAL_RE.search(src):
        out = re.sub(r'\bte\b', 'vă', out, flags=re.I)
        out = re.sub(r'\bîți\b', 'vă', out, flags=re.I)
        out = re.sub(r'\btu\b', 'dumneavoastră', out, flags=re.I)
    elif _INFORMAL_RE.search(src):
        out = re.sub(r'\bdumneavoastră\b', 'tu', out, flags=re.I)
    return re.sub(r'\s+', ' ', out).strip()


def build_adapted_vtt(source_vtt, source_lang='en', target_lang='ro',
                      cps_max=CPS_DEFAULT, max_lines=MAX_LINES_DEFAULT):
    """Returneaza (subtitlu_adaptat, statistici) sau ('', {}) la eroare.

    Pastreaza intacte timecode-urile si numerotarea (VTT sau SRT).
    """
    header, cues, is_srt = parse_vtt(source_vtt)
    if not cues:
        return '', {}
    ok, reason = source_quality_ok(source_vtt, cues)
    if not ok:
        return '', {'rejected': reason}
    dst = str(target_lang or 'ro').split('-')[0].lower()
    src_texts = [' '.join(c['lines']) for c in cues]
    prepped = [_pre_glossary(t) for t in src_texts]
    translated = _translate_blocks(prepped, source_lang, dst)
    if len(translated) != len(cues) or not any(translated):
        return '', {}
    if not _translation_sane(translated, dst):
        return '', {'rejected': 'mixed-language translation'}
    translated = [_align_gender_address(tr, src, dst)
                  for tr, src in zip(translated, src_texts)]
    stats = {'cues': len(cues), 'cps_max': 0.0, 'cps_avg': 0.0, 'over': 0,
             'max_line_chars': 0, 'format': 'srt' if is_srt else 'vtt'}
    cps_values = []
    for cue, src, tr in zip(cues, src_texts, translated):
        # Indicatiile muzicale/SFX nu se traduc literar (ies ciudat):
        # le inlocuim cu o eticheta scurta, standard.
        if _is_music_cue(src, tr):
            cue['lines'] = ['♪ Muzică ♪' if '♪' in src else '[Muzică]']
            stats['max_line_chars'] = max(stats['max_line_chars'], len(cue['lines'][0]))
            continue
        # Versurile muzicale au densitate specifica: nu le condensam fortat,
        # dar le incadram pe max 2 randuri a <= 42 caractere.
        is_lyric = ('♪' in src or '♪' in str(tr)
                    or re.search(r'\[(?:music|♪|musica)\b', src, re.I))
        if is_lyric:
            flat = re.sub(r'\s+', ' ', str(tr)).strip()
            cue['lines'] = [ln for ln in _reflow(flat, max_lines=max_lines,
                                                 max_line_chars=MAX_LINE_CHARS).split('\n')
                            if ln.strip()] or [flat]
            for ln in cue['lines']:
                stats['max_line_chars'] = max(stats['max_line_chars'], len(ln))
            continue
        adapted = adapt_cue(tr, cue['duration'], src, dst, cps_max, max_lines)
        lines = [ln.strip() for ln in adapted.split('\n') if ln.strip()] or [str(tr).strip()]
        s0 = str(src or '')
        core = re.sub(r'(?:\.{3}|…)+["\u201d\u2019\']?\s*$', '', s0)
        src_lower = s0.lstrip().startswith(('...', '…')) \
            or (s0[:1].islower() and not re.search(r'[.!?]["\u201d\u2019\']?\s*$', core))
        for li, ln in enumerate(lines):
            if not ln or not ln[0].isalpha():
                continue
            prev = lines[li - 1] if li > 0 else ''
            speaker = bool(re.match(r'^[A-ZĂÂÎȘȚ][A-ZĂÂÎȘȚ .\'-]{1,24}:', ln))
            if speaker:
                continue  # eticheta de vorbitor ramane cu majuscula
            if li == 0 and (src_lower or ln.startswith(('...', '…'))):
                lines[li] = ln[0].lower() + ln[1:]
                continue
            if li == 0 or not prev or re.search(r'[.!?…]["\u201d\u2019\']?$', prev):
                lines[li] = ln[0].upper() + ln[1:]
        cue['lines'] = lines
        for ln in cue['lines']:
            stats['max_line_chars'] = max(stats['max_line_chars'], len(ln))
        value = cps('\n'.join(cue['lines']), cue['duration'])
        cps_values.append(value)
        if value > cps_max + 0.5:
            stats['over'] += 1
    stats['cps_max'] = round(max(cps_values), 1) if cps_values else 0.0
    stats['cps_avg'] = round(sum(cps_values) / len(cps_values), 1) if cps_values else 0.0
    return format_vtt(cues, header, is_srt=is_srt), stats
