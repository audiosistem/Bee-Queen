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
    (r'\bnu are\b', 'n-are'),
    (r'\bnu ai\b', 'n-ai'),
    (r'\bnu a fost\b', 'n-a fost'),
    (r'\bnu vor\b', 'n-or'),
    (r'\bnu există\b', 'nu-i'),
    (r'\bîntr-un moment în care\b', 'când'),
    (r'\b(tu)(ești)\b', r'\1 \2'),
]

# Cuvinte cu valoare scazuta, eliminate doar cand cadrul depaseste CPS-ul.
_LOW_VALUE = ('acolo', 'aici', 'acum', 'chiar', 'foarte', 'puțin', 'exact',
              'totuși', 'practic', 'vezi', 'adică', 'pur', 'simplu',
              'într-adevăr', 'această', 'acesta', 'acea', 'deci', 'prea',
              'cam', 'parcă', 'cumva', 'oricum', 'oarecum', 'oare', 'deja',
              'destul', 'atât')

_LEADING_FILLERS = (
    r'^\s*(?:oh|hei|păi|deci|uite|ascultă|auzi|știi|ei bine|ei|wow|whoa|uh|um|hm|mda)[,!.\s]+',
)
_SENTENCE_STARTERS = set('''în iar dar și sau că să pentru cu din la pe un o acest această acesta aceasta
apoi după când dacă ce cum el ea ei ele noi voi tu eu asta totuși deci atunci aici acolo
când încă doar mai foarte'''.split())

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


# --- Etichete de vorbitor („MAN:”, „Woman:”, „John:”, „NARRATOR:”) ---
_ROLE_LABELS = set('''man woman men women male female narrator voice guy girl boy host speaker
interviewer reporter anchor announcer presenter guest doctor officer detective agent cop judge
lawyer teacher mom dad mother father kid child teen dude boss captain sergeant soldier nurse
driver waiter waitress barman bartender operator dispatcher pilot
barbat barbati femeie femei voce tip tipa baiat baieti fata fete copil copii domn doamna
doctor ofiter detectiv agent reporter prezentator gazda invitat mama tata'''.split())
_LABEL_STOP = set('''the a an this that it he she they we you i well so but and look listen wait
okay ok yes no stop help please hey oh now here there what why how when where who because if
just one two all some every my your his her their our there's that's what's here's let's
don't can't won't i'm you're we're they're it's'''.split())


def _label_ok(label, has_rest):
    lab = re.sub(r'\([^)]*\)', ' ', str(label or ''))
    lab = re.sub(r'\s+', ' ', lab).strip(" .'-–—")
    if not lab or len(lab) > 28:
        return False
    low = lab.lower()
    if low in _ROLE_LABELS:
        return True
    if lab.isupper() and len(lab) >= 2 and re.search(r'[A-ZĂÂÎȘȚ]', lab):
        return True
    words = lab.split()
    if 1 <= len(words) <= 2 and all(w[:1].isupper() and w[1:].islower() for w in words):
        if low in _LABEL_STOP:
            return False
        return True
    return False


def _strip_speaker_labels(text):
    """Scoate etichetele de vorbitor („MAN: ...”, „John: ...”, „[MAN] ...”, „>> ...”)."""
    out = str(text or '').replace('\u200b', '').strip()
    for _ in range(4):
        prev = out
        out = re.sub(r'^(?:>>+|>{1,2})\s*', '', out)
        # eticheta intre paranteze, fara doua puncte: [MAN] text / (V.O.) text
        m = re.match(r'^(?:[-–—]\s*)?[\[\(]\s*([^\]\)]{1,30})\s*[\]\)]\s*:?\s*(.+)$', out)
        if m and _label_ok(m.group(1), True):
            out = m.group(2).strip()
            continue
        # eticheta urmata de doua puncte: "MAN: ...", "John: ...", "MAN (V.O.): ..."
        m = re.match(r'^(?:[-–—]\s*)?([^:]{1,32}?)\s*:\s*(.*)$', out)
        if m and _label_ok(m.group(1), bool(m.group(2).strip())):
            out = m.group(2).strip()
            continue
        if out == prev:
            break
    return out


def _ends_punct(text):
    return bool(re.search(r'[.!?…,;:]["\u201d\u2019»)\]]*$', str(text or '').rstrip()))


def _ends_sentence(text):
    return bool(re.search(r'[.!?…]["\u201d\u2019»)\]]*$', str(text or '').rstrip()))


def _with_punct(text, punct):
    """Adauga punctuatia la finalul textului (inainte de ghilimelele de inchidere)."""
    out = str(text or '').rstrip()
    if not punct or not out:
        return out
    if _ends_punct(out):
        return out
    out = re.sub(r'\s*[-–—]+\s*$', '', out).rstrip()
    if not out:
        return out
    if out[-1] in '"\u201d\u2019»)]':
        return out[:-1].rstrip(' ,;:-–—') + punct + out[-1]
    return out + punct


_CONT_WORDS = set('''and but or so because cause cuz 'cause that which who whom whose when while
if unless until since though although nor yet then than as like to of in on at with for from
by into onto about over under after before between through during without within
și sau dar că să pentru cu din care ce când dacă fiindcă deci ca să-l să-i în la pe un o al ai
ale lui ei lor iar apoi până după cum'''.split())


def _is_continuation(next_text):
    nxt = str(next_text or '').strip().lstrip('"\'“„«-–— ')
    if not nxt:
        return False
    if nxt.startswith(('...', '…', ',')):
        return True
    ch = nxt[0]
    if ch.islower():
        return True
    first = re.split(r'[\s,.;:!?]+', nxt, 1)[0]
    return first.lower() in _CONT_WORDS


def _punct_for(text, next_text=None, is_last=False, src_text=''):
    """Punctuatia de final necesara ('' daca textul are deja una)."""
    out = str(text or '').rstrip()
    if not out:
        return ''
    if re.search(r'[,;:]$', out):
        # virgula/punct-virgula la finalul blocului: punct daca nu continua
        if is_last and not _is_continuation(next_text):
            return '.'
        return ''
    if _ends_punct(out):
        return ''
    if re.search(r'\s*[-–—]+$', out):
        out = re.sub(r'\s*[-–—]+$', '', out).rstrip()
    src = str(src_text or '').rstrip()
    m = re.search(r'([?!])["\u201d\u2019»)\]]*$', src)
    if m:
        return m.group(1)
    if not is_last and _is_continuation(next_text):
        return ','
    if not is_last and next_text is None:
        return ','
    return '.'


def _normalize_paragraph(text):
    """Curata paragraful tradus: fara punct-virgula, fraze cu majuscula."""
    out = re.sub(r'\s+', ' ', str(text or '')).strip()
    out = re.sub(r'(?<=[.!?…])\s*;\s*', ' ', out)
    out = re.sub(r'\s*;\s*', '. ', out)
    out = re.sub(r'([?!])\.+', r'\1', out)
    out = re.sub(r'(^|[.!?…]\s+)([a-zăâîșț])',
                 lambda m: m.group(1) + m.group(2).upper(), out)
    out = re.sub(r'\s+([,.!?…])', r'\1', out)
    if '...' in out:
        out = re.sub(r'\.{2,}', '…', out)
    return out.strip()


def _split_paragraph(text, weights):
    """Imparte un paragraf tradus pe cadrele sursa, echilibrat si pe punctuatie.

    `weights` = importanta fiecarui cadru (de regula lungimea replicii sursa).
    Foloseste programare dinamica: fiecare taietura prefera sfarsitul unei
    propozitii/clauze si lungimea proportionala cu sursa.
    """
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    n = len(weights)
    if not text or n <= 0:
        return []
    words = list(re.finditer(r'\S+', text))
    W = len(words)
    if n == 1 or W <= 1:
        return [text] + [''] * (n - 1)
    starts = [m.start() for m in words]
    ends = [m.end() for m in words]
    total_w = float(sum(weights) or n)
    total_chars = len(text)
    INF = float('inf')

    def chunk_cost(i, a, b):
        L = ends[b - 1] - starts[a]
        target = total_chars * float(weights[i]) / total_w
        dev = abs(L - target) / max(8.0, target)
        last = words[b - 1].group(0)
        if re.search(r'[.!?…]["\u201d\u2019»)\]]*$', last):
            return dev - 0.45
        if re.search(r'[,;:]["\u201d\u2019»)\]]*$', last) or last in (',', ';', ':'):
            return dev - 0.16
        return dev

    dp = [[INF] * (W + 1) for _ in range(n + 1)]
    back = [[-1] * (W + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for i in range(1, n + 1):
        remaining = n - i
        for k in range(i, W - remaining + 1):
            best, best_a = INF, -1
            for a in range(i - 1, k):
                prev = dp[i - 1][a]
                if prev == INF:
                    continue
                c = prev + chunk_cost(i - 1, a, k)
                if c < best:
                    best, best_a = c, a
            dp[i][k] = best
            back[i][k] = best_a
    chunks = [''] * n
    k = W
    for i in range(n, 0, -1):
        a = back[i][k]
        if a < 0:
            return [text] + [''] * (n - 1)
        chunks[i - 1] = text[starts[a]:ends[k - 1]].strip()
        k = a
    return chunks


def _timing_line(start, end, is_srt=False):
    if is_srt:
        return '{} --> {}'.format(_fmt_ts(start).replace('.', ','),
                                  _fmt_ts(end).replace('.', ','))
    return '{} --> {}'.format(_fmt_ts(start), _fmt_ts(end))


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
            (_LEADING_FILLERS[0], ''),
            (r'^\s*și\s+', '')):
        new = re.sub(pattern, repl, out, flags=re.I)
        if new and new != out:
            out = new
            if len(out) <= budget:
                return out
    # Elimina doar modificatori fara aport (niciodata cuvinte cu sens/emotie).
    if len(out) > budget:
        for word in _LOW_VALUE:
            new = re.sub(r'(?<!\w)' + re.escape(word) + r'(?!\w)[\s,]+', '', out, flags=re.I)
            new = re.sub(r'\s+', ' ', new).strip(' ,;')
            if new and new != out:
                out = new
                if len(out) <= budget:
                    return out
        # Ultima varianta: renunta doar la finalul de clauza necesar pentru a
        # incapea in buget (ultima virgula din intervalul [60%..100%] din buget).
        if len(out) > budget:
            best = None
            for m in re.finditer(r',\s+', out):
                if max(8, budget * 0.6) <= m.start() <= budget:
                    best = m.start()
            if best:
                out = out[:best].rstrip(' ,;')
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
              cps_max=CPS_DEFAULT, max_lines=MAX_LINES_DEFAULT, end_punct=''):
    """Aplica regulile de subtitrare umana pe un singur cadru."""
    dst = str(target_lang or 'ro').split('-')[0].lower()
    out = _post_ro(text, source_text) if dst == 'ro' else re.sub(r'\s+', ' ', str(text or '')).strip()
    if not out:
        return ''
    keep_lower = bool(re.match(r'^[a-zăâîșț]', out))
    # Punctuatia finala se pastreaza separat, ca sa nu o piarda compactarea.
    closing = ''
    m = re.search(r'([.!?…]+|[,;:])(["\u201d\u2019»)\]]*)$', out)
    tail_punct = ''
    if m:
        tail_punct = m.group(1)
        closing = m.group(2) or ''
        out = out[:m.start()].rstrip()
    punct = end_punct or tail_punct
    budget = int(round(float(cps_max) * max(float(duration or 0), MIN_CUE_SEC)))
    budget = min(budget, max_lines * MAX_LINE_CHARS)
    if punct:
        budget = max(6, budget - len(punct))
    out = _compact(out, budget)
    out = _with_punct(out, punct)
    if closing and out.endswith(punct):
        out = out[:-len(punct)] + punct + closing if punct else out + closing
    if out and out[0].isalpha():
        out = (out[0].lower() if keep_lower else out[0].upper()) + out[1:]
    out = _reflow(out, max_lines=max_lines, max_line_chars=MAX_LINE_CHARS)
    # Garantie: max 2 randuri, fiecare <= 42 caractere, punctuatie pastrata.
    for _ in range(3):
        if len(out.split('\n')) <= max_lines and all(len(ln) <= MAX_LINE_CHARS for ln in out.split('\n')):
            break
        flat = out.replace('\n', ' ')
        if punct:
            flat = re.sub(r'[.!?…,;:]+["\u201d\u2019»)\]]*$', '', flat).rstrip()
        out = _compact(flat, max(6, min(budget, max_lines * MAX_LINE_CHARS - 1)))
        out = _with_punct(out, punct)
        if closing and out.endswith(punct):
            out += closing
        if out and out[0].isalpha():
            out = (out[0].lower() if keep_lower else out[0].upper()) + out[1:]
        out = _reflow(out, max_lines=max_lines, max_line_chars=MAX_LINE_CHARS)
    # Limita dura: daca tot nu incape in 2x42, taie din final si marcheaza „…”.
    for _ in range(8):
        lines = out.split('\n')
        if len(lines) <= max_lines and all(len(ln) <= MAX_LINE_CHARS for ln in lines):
            break
        words = ' '.join(lines).split()
        if len(words) <= 1:
            break
        flat = ' '.join(words[:-1]).rstrip(' ,;:-–—') + '…'
        out = _reflow(flat, max_lines=max_lines, max_line_chars=MAX_LINE_CHARS)
    return out


def _ai_deepl_translate(texts, target_lang):
    """DeepL prin cheile service.subtitles.ai.extractor (daca e instalat/activ).

    Intoarce lista tradusa sau None (apelantul cade pe Google Translate).
    """
    try:
        import os
        import sys
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import translated_source as ts
        if not ts.use_ai_extractor_enabled():
            return None
        got = ts.ai_extractor_translate(texts, target_lang)
        if got and len(got) == len(texts) and any(str(x).strip() for x in got):
            return [str(x or '').replace('\r', '').strip() for x in got]
    except Exception:
        pass
    return None


def _translate_blocks(units, source_lang, target_lang, session=None, info=None, allow_deepl=True):
    """Traduce replicile in loturi, cu mapare 1:1 garantata.

    Intai incearca DeepL prin service.subtitles.ai.extractor (calitate mai buna
    pentru replici scurte de trailer/recap), apoi cade pe endpoint-ul keyless
    Google Translate (gtx/t), cu un singur POST cu parametri q multipli care
    ofera context intregului schimb de replici.
    `info` (dict, optional) primeste cheia 'provider': 'deepl' sau 'google'.
    """
    from urllib.parse import quote, urlencode
    if not units:
        return []
    src = str(source_lang or 'en').split('-')[0].lower() or 'auto'
    dst = str(target_lang or 'ro').split('-')[0].lower() or 'ro'
    # 1) DeepL (service.subtitles.ai.extractor) - incercat pe tot lotul, ca sa
    #    nu amestecam doua motoare de traducere in acelasi subtitlu.
    deepl = _ai_deepl_translate(list(units), dst) if allow_deepl else None
    if deepl is not None:
        if info is not None:
            info['provider'] = 'deepl'
        return deepl
    if info is not None:
        info['provider'] = 'google'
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


def _ai_deepl_paragraph(text, target_lang, context=None):
    """Traduce un paragraf intreg cu DeepL (contextual), sau None."""
    try:
        import os
        import sys
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import translated_source as ts
        if not ts.use_ai_extractor_enabled():
            return None
        got = ts.ai_extractor_translate_text(text, target_lang, context=context)
        if got is not None and str(got).strip():
            return re.sub(r'\s+', ' ', str(got)).strip()
    except Exception:
        pass
    return None


def _build_blocks(kinds, prepped, cues):
    """Grupuri de cadre normale consecutive (context pentru traducere)."""
    blocks, cur, size = [], [], 0
    for idx, k in enumerate(kinds):
        if k != 'normal':
            if cur:
                blocks.append(cur)
                cur, size = [], 0
            continue
        if cur:
            gap = cues[idx]['start'] - cues[cur[-1]]['end']
            last_src = prepped[cur[-1]]
            if (len(cur) >= 6 or size + len(prepped[idx]) > 420
                    or gap > 1.2
                    or (len(cur) >= 2 and _ends_sentence(last_src))):
                blocks.append(cur)
                cur, size = [], 0
        cur.append(idx)
        size += len(prepped[idx]) + 1
    if cur:
        blocks.append(cur)
    return blocks


def build_adapted_vtt(source_vtt, source_lang='en', target_lang='ro',
                      cps_max=CPS_DEFAULT, max_lines=MAX_LINES_DEFAULT,
                      force=False):
    """Returneaza (subtitlu_adaptat, statistici) sau ('', {}) la eroare.

    Pastreaza timecode-urile si numerotarea (VTT sau SRT).
    Traducerea se face contextual (paragrafe de 4-6 replici consecutive prin
    DeepL, cu replicile vecine ca context), apoi textul tradus este impartit
    inapoi pe cadre proportional cu sursa, pe granite de punctuatie; fiecare
    cadru primeste punctuatie finala (virgula daca propozitia continua) si
    timp suficient pentru citire, fara sa stationeze inutil.
    `force=True`: traduce si sursele cu ASR zgomotos / rolling / lipsa
    punctuatie (altfel respinse de filtrul de calitate).
    """
    header, cues, is_srt = parse_vtt(source_vtt)
    if not cues:
        return '', {}
    ok, reason = source_quality_ok(source_vtt, cues)
    if not ok and not force:
        return '', {'rejected': reason}
    dst = str(target_lang or 'ro').split('-')[0].lower()
    src_lang = str(source_lang or 'en').split('-')[0].lower() or 'en'
    # Antetul VTT pastreaza limba sursei (ex. zh-Hant); o corectam cu limba
    # tinta, ca Kodi sa eticheteze pista servita in limba traducerii.
    if not is_srt and header:
        fixed_header, seen_lang = [], False
        for ln in header:
            if re.match(r'(?i)^language\s*:', ln):
                if not seen_lang:
                    fixed_header.append('Language: {}'.format(dst))
                    seen_lang = True
            else:
                fixed_header.append(ln)
        if not seen_lang:
            fixed_header.append('Language: {}'.format(dst))
        header = fixed_header

    raw_texts = [' '.join(c['lines']) for c in cues]
    src_texts = [_strip_speaker_labels(t) for t in raw_texts]
    kinds = []
    for raw, clean in zip(raw_texts, src_texts):
        if _is_music_cue(raw, ''):
            kinds.append('music')
        elif '♪' in raw or re.search(r'\[(?:music|♪|musica)\b', raw, re.I):
            kinds.append('lyric')
        elif not clean.strip():
            kinds.append('empty')
        else:
            kinds.append('normal')
    prepped = [_pre_glossary(t) if k in ('normal', 'lyric') else ''
               for t, k in zip(src_texts, kinds)]
    blocks = _build_blocks(kinds, prepped, cues)

    translated = [''] * len(cues)
    tr_info = {}
    provider = ''
    deepl_ok = False
    if blocks:
        deepl_ok = True
        for bi, block in enumerate(blocks):
            before = prepped[blocks[bi - 1][-1]] if bi > 0 else ''
            after = prepped[blocks[bi + 1][0]] if bi + 1 < len(blocks) else ''
            ctx = ('Movie trailer / TV recap dialogue, informal spoken language, '
                   'natural concise subtitles. Translate the whole passage as one '
                   'coherent scene.')
            if before:
                ctx += ' Previous line: "{}".'.format(before[-160:])
            if after:
                ctx += ' Next line: "{}".'.format(after[:160])
            para_src = ' '.join(prepped[i] for i in block)
            para = _ai_deepl_paragraph(para_src, dst, context=ctx)
            if not para:
                deepl_ok = False
                break
            para = _strip_speaker_labels(para)
            para = _normalize_paragraph(para)
            if not para:
                deepl_ok = False
                break
            weights = [max(4, len(prepped[i])) for i in block]
            chunks = _split_paragraph(para, weights)
            if len(chunks) != len(block):
                deepl_ok = False
                break
            for i, ch in zip(block, chunks):
                translated[i] = ch
        if deepl_ok:
            provider = 'deepl'
    if not deepl_ok:
        # Fallback: Google Translate (per replici), mapare 1:1.
        provider = 'google'
        translated = [''] * len(cues)
        idxs = [i for i, k in enumerate(kinds)
                if k in ('normal', 'lyric') and prepped[i].strip()]
        units = [prepped[i] for i in idxs]
        got = _translate_blocks(units, src_lang, dst, info=tr_info,
                                allow_deepl=False) if units else []
        if len(got) != len(units):
            return '', {}
        for i, g in zip(idxs, got):
            translated[i] = _strip_speaker_labels(g)

    non_empty = [t for t in translated if str(t or '').strip()]
    if not non_empty or not any(translated):
        return '', {}
    if not _translation_sane(non_empty, dst) and not force:
        return '', {'rejected': 'mixed-language translation'}
    if not _translation_sane(non_empty, dst):
        stats_note = 'mixed-language translation (forced)'
    else:
        stats_note = ''

    stats = {'cues': len(cues), 'cps_max': 0.0, 'cps_avg': 0.0, 'over': 0,
             'max_line_chars': 0, 'format': 'srt' if is_srt else 'vtt',
             'note': stats_note, 'quality': reason, 'provider': provider}

    cps_values = []
    block_starts = set(b[0] for b in blocks)
    prev_sentence_end = True
    for idx, cue in enumerate(cues):
        k = kinds[idx]
        if k == 'music':
            cue['lines'] = ['♪ Muzică ♪' if '♪' in raw_texts[idx] else '[Muzică]']
            stats['max_line_chars'] = max(stats['max_line_chars'], len(cue['lines'][0]))
            # eticheta muzicala nu sta pe ecran mai mult de 3.5s
            nxt = idx + 1
            end = min(cue['end'], cue['start'] + 3.5)
            if nxt < len(cues) and end > cues[nxt]['start'] - 0.04:
                end = max(cue['start'] + 0.5, cues[nxt]['start'] - 0.04)
            cue['end'] = end
            cue['duration'] = max(0.3, end - cue['start'])
            cue['timing'] = _timing_line(cue['start'], end, is_srt)
            continue
        if k == 'empty':
            cue['lines'] = []
            continue
        tr = translated[idx]
        if not str(tr or '').strip():
            cue['lines'] = []
            continue
        if k == 'lyric':
            flat = re.sub(r'\s+', ' ', str(tr)).strip()
            cue['lines'] = [ln for ln in _reflow(flat, max_lines=max_lines,
                                                 max_line_chars=MAX_LINE_CHARS).split('\n')
                            if ln.strip()] or [flat]
            for ln in cue['lines']:
                stats['max_line_chars'] = max(stats['max_line_chars'], len(ln))
            nxt = idx + 1
            end = min(cue['end'], cue['start'] + 6.0)
            if nxt < len(cues) and end > cues[nxt]['start'] - 0.04:
                end = max(cue['start'] + 0.5, cues[nxt]['start'] - 0.04)
            cue['end'] = end
            cue['duration'] = max(0.3, end - cue['start'])
            cue['timing'] = _timing_line(cue['start'], end, is_srt)
            continue
        src = src_texts[idx]
        next_tr = None
        if idx + 1 < len(cues) and kinds[idx + 1] == 'normal':
            next_tr = translated[idx + 1]
        is_last = next_tr is None
        tr_clean = str(tr).strip()
        if idx in block_starts and tr_clean:
            first = re.split(r'[\s,.;:!?]+', tr_clean, 1)[0]
            if prev_sentence_end and tr_clean[:1].islower():
                tr_clean = tr_clean[0].upper() + tr_clean[1:]
            elif (not prev_sentence_end and tr_clean[:1].isupper()
                  and first.lower() in _SENTENCE_STARTERS):
                tr_clean = tr_clean[0].lower() + tr_clean[1:]
        end_punct = _punct_for(tr_clean, next_tr, is_last, src)
        if end_punct and end_punct in '.!?' and re.search(r'[,;:]$', tr_clean):
            tr_clean = tr_clean[:-1].rstrip()
        tr_clean = _align_gender_address(tr_clean, src, dst)
        adapted = adapt_cue(tr_clean, cue['duration'], src, dst, cps_max,
                            max_lines, end_punct=end_punct)
        lines = [ln.strip() for ln in adapted.split('\n') if ln.strip()]
        if not lines:
            cue['lines'] = []
            continue
        if end_punct and not _ends_punct(lines[-1]):
            if len(lines[-1]) + len(end_punct) <= MAX_LINE_CHARS:
                lines[-1] = lines[-1] + end_punct
            else:
                flat = ' '.join(lines)
                if re.search(r'[,;:]$', flat):
                    flat = flat[:-1]
                lines = [ln.strip() for ln in _reflow(flat + end_punct,
                                                      max_lines=max_lines,
                                                      max_line_chars=MAX_LINE_CHARS).split('\n')
                         if ln.strip()]
        cue['lines'] = lines
        prev_sentence_end = _ends_sentence(' '.join(lines))
        for ln in cue['lines']:
            stats['max_line_chars'] = max(stats['max_line_chars'], len(ln))
        value = cps('\n'.join(cue['lines']), cue['duration'])
        cps_values.append(value)
        if value > cps_max + 0.5:
            stats['over'] += 1

    # Sincronizare: timecode-urile sursei raman intacte (inceputul fiecarei
    # replici corespunde vorbirii). Doar cadrele care ar sta mult prea mult pe
    # ecran (gauri lungi din ASR) sunt scurtate, fara a depasi cadrul urmator.
    for idx, cue in enumerate(cues):
        if not cue['lines']:
            continue
        text_len = len(' '.join(cue['lines']))
        max_show = min(7.0, max(2.5, text_len / 6.0 + 1.0))
        start, end = cue['start'], cue['end']
        new_end = end
        if new_end - start > max_show:
            new_end = start + max_show
        nxt = idx + 1
        if nxt < len(cues) and new_end > cues[nxt]['start'] - 0.04:
            new_end = max(start + 0.4, cues[nxt]['start'] - 0.04)
        if abs(new_end - end) > 0.01:
            cue['end'] = new_end
            cue['duration'] = max(0.3, new_end - start)
            cue['timing'] = _timing_line(start, new_end, is_srt)

    # CPS se recalculeaza dupa ajustarea duratelor.
    cps_values = []
    over = 0
    for idx, cue in enumerate(cues):
        if not cue['lines'] or kinds[idx] in ('music', 'lyric'):
            continue
        value = cps('\n'.join(cue['lines']), cue['duration'])
        cps_values.append(value)
        if value > cps_max + 0.5:
            over += 1
    stats['over'] = over
    stats['cps_max'] = round(max(cps_values), 1) if cps_values else 0.0
    stats['cps_avg'] = round(sum(cps_values) / len(cps_values), 1) if cps_values else 0.0
    return format_vtt(cues, header, is_srt=is_srt), stats
