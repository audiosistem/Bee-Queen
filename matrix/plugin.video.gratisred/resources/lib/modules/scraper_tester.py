# -*- coding: utf-8 -*-
"""
Scraper Tester
--------------
Lightweight reachability tester for the 'working' scrapers shipped with the
addon. For each scraper, we import the module, instantiate its `source` class
and HTTP-GET the address that scraper actually requests. `probe_link` (a URL,
a list, or a function) is that address. Otherwise a `search_link` is filled
and requested. The homepage is only used when the scraper has nothing more
specific, and a live homepage is never allowed to hide a dead API. Results
are presented in a Kodi dialog.

Triggered from:
  - Settings > Provider Settings > "Test All Scrapers"
  - Settings > Provider Settings > "Test a Single Scraper"
  - Context-menu action `scraper_test` / `scraper_test_one`
"""

import importlib
import os
import time

from kodi_six import xbmcgui

from resources.lib.modules import control
from resources.lib.modules import log_utils

try:
    # The addon's own client is preferred (honors cookies, UA, FlareSolverr, etc.).
    from resources.lib.modules import client as _client
except Exception:
    _client = None

try:
    import requests as _requests
except Exception:
    _requests = None


WORKING_DIR = os.path.join(control.addonPath, 'resources', 'lib', 'sources', 'working')
_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
       '(KHTML, like Gecko) Chrome/122.0 Safari/537.36')

# Cloudflare providers that rely on FlareSolverr during real scrapes.
FLARESOLVERR_SCRAPERS = frozenset({
    'bstsrs_one',
    'projectfreetv_cyou',
    'watchseries_cyou',
})


def _flaresolverr_configured():
    try:
        return bool((control.setting('flaresolverr.url') or '').strip())
    except Exception:
        return False


def _list_working_scrapers():
    """Return a sorted list of scraper module names present in sources/working/."""
    names = []
    try:
        for fn in sorted(os.listdir(WORKING_DIR)):
            if fn.endswith('.py') and fn != '__init__.py':
                names.append(fn[:-3])
    except Exception:
        log_utils.log('scraper_tester: failed to list working dir', 1)
    return names


def _body_text(body):
    if not body:
        return ''
    if not isinstance(body, str):
        try:
            body = body.decode('utf-8', 'replace')
        except Exception:
            return ''
    return body[:6000]


def _challenge(body, headers=None):
    """A Cloudflare interstitial. A 403 from an origin behind Cloudflare is not one."""
    try:
        if headers:
            mit = headers.get('cf-mitigated') or headers.get('CF-Mitigated') or ''
            if str(mit).lower() == 'challenge':
                return True
    except Exception:
        pass
    head = _body_text(body)[:2000]
    return ('Just a moment' in head or 'cf-chl' in head
            or 'challenge-platform' in head or '__cf_chl_' in head)


def _retired_page(body):
    """A homepage can return HTTP 200 and still be a shutdown notice."""
    low = _body_text(body).lower()
    if not low:
        return False
    return ('is deprecated' in low or 'is retired' in low or 'has been sunset' in low
            or 'addon is archived' in low)


def _probe(url, timeout=8, use_flaresolverr=False, headers=None):
    """HEAD/GET the url. Return (ok, status_code_or_err, elapsed_ms)."""
    started = time.time()
    headers = dict(headers or {})
    # FlareSolverr scrapers: use scrapePage so the probe matches real behaviour.
    if use_flaresolverr and _client is not None:
        try:
            page = _client.scrapePage(url, timeout=timeout)
            elapsed = int((time.time() - started) * 1000)
            if page is None:
                return False, 'NO-RESP', elapsed
            code = str(getattr(page, 'status_code', '') or '')
            body = getattr(page, 'text', '') or ''
            if _challenge(body, getattr(page, 'headers', None)):
                return False, 'CF-%s' % (code or '403'), elapsed
            ok = code.startswith('2') or code.startswith('3')
            if ok and _retired_page(body):
                return False, 'RETIRED', elapsed
            return ok, code or 'NO-CODE', elapsed
        except Exception as e:
            return False, type(e).__name__, int((time.time() - started) * 1000)

    # Try the addon's own client first - it mirrors the real scraper behaviour.
    if _client is not None:
        try:
            resp = _client.request(url, output='response', timeout=str(timeout), error=True,
                                   headers=headers or None)
            elapsed = int((time.time() - started) * 1000)
            if resp and isinstance(resp, tuple) and len(resp) >= 1:
                code = str(resp[0])
                body = resp[1] if len(resp) > 1 else ''
                if _challenge(body):
                    return False, 'CF-%s' % code, elapsed
                ok = code.startswith('2') or code.startswith('3')
                if ok and _retired_page(body):
                    return False, 'RETIRED', elapsed
                return ok, code, elapsed
        except Exception as e:
            log_utils.log('scraper_tester: client.request failed %s: %s' % (url, e))

    # Fallback: plain requests GET.
    if _requests is not None:
        try:
            req_headers = {'User-Agent': _UA}
            req_headers.update(headers)
            r = _requests.get(url, headers=req_headers, timeout=timeout,
                              allow_redirects=True)
            elapsed = int((time.time() - started) * 1000)
            if _challenge(r.text or '', r.headers):
                return False, 'CF-%s' % r.status_code, elapsed
            if r.status_code < 400 and _retired_page(r.text or ''):
                return False, 'RETIRED', elapsed
            return (r.status_code < 400), str(r.status_code), elapsed
        except Exception as e:
            return False, type(e).__name__, int((time.time() - started) * 1000)

    return False, 'no-http-client', 0


def _as_urls(value):
    if callable(value):
        try:
            value = value()
        except Exception:
            return []
    if isinstance(value, (list, tuple)):
        return [str(url) for url in value if url]
    if value:
        return [str(value)]
    return []


def _join(base, path):
    if path.startswith('http://') or path.startswith('https://'):
        return path
    return base.rstrip('/') + '/' + path.lstrip('/')


def _fill(template):
    """Put a sample query into the scraper's own search path."""
    template = template or ''
    try:
        if template.count('%s') == 2:
            return template % ('fight+club', '1999')
        if template.count('%s') == 1:
            return template % 'fight+club'
        if template.count('{}') == 1 and '%s' not in template:
            return template.format('fight+club')
    except Exception:
        return ''
    return ''


def _candidates(inst):
    """The URL this scraper requests. An explicit probe is not replaced by the homepage."""
    explicit = _as_urls(getattr(inst, 'probe_link', None))
    if explicit:
        return explicit
    base = (getattr(inst, 'base_link', None) or '').strip()
    filled = _fill(getattr(inst, 'search_link', None) or '')
    if base and filled:
        return [_join(base, filled)]
    urls = []
    if base:
        urls.append(base)
    for domain in list(getattr(inst, 'domains', []) or []):
        if not domain or domain in base:
            continue
        domain = str(domain)
        urls.append(domain if domain.startswith('http') else 'https://' + domain.lstrip('/'))
    return urls


def _load_scraper(name):
    """Import a scraper module and instantiate its source class. Returns (mod, instance) or (None,None)."""
    try:
        mod = importlib.import_module('resources.lib.sources.working.%s' % name)
        inst = mod.source()
        return mod, inst
    except Exception as e:
        log_utils.log('scraper_tester: import failed %s: %s' % (name, e), 1)
        return None, None


def _test_one(name):
    """Run probe for a single scraper; returns a result dict."""
    result = {
        'name': name,
        'ok': False,
        'cf': False,
        'status': 'LOAD-FAIL',
        'base': '-',
        'used': '-',
        'ms': 0,
    }
    mod, inst = _load_scraper(name)
    if inst is None:
        return result

    candidates = _candidates(inst)
    result['base'] = candidates[0] if candidates else '(no base_link)'

    fs_scraper = name in FLARESOLVERR_SCRAPERS
    use_fs = fs_scraper and _flaresolverr_configured()
    probe_headers = getattr(inst, 'probe_headers', None)

    # One scraper that calls more than one API is OK only when each API answers.
    if getattr(inst, 'probe_require_all', False) and len(candidates) > 1:
        elapsed = 0
        last_code = ''
        for url in candidates:
            ok, code, ms = _probe(url, use_flaresolverr=use_fs, headers=probe_headers)
            elapsed += ms
            if str(code).startswith('CF-'):
                result.update(ok=False, cf=True, status=code, used=url, ms=elapsed)
                return result
            if not ok:
                result.update(ok=False, cf=False, status=code, used=url, ms=elapsed)
                return result
            last_code = code
        result.update(ok=True, cf=False, status=last_code or '200', used=candidates[0], ms=elapsed)
        return result

    tried = []
    challenge = None
    hard = None

    for url in candidates:
        tried.append(url)
        ok, code, ms = _probe(url, use_flaresolverr=use_fs, headers=probe_headers)
        if ok:
            result.update(ok=True, cf=False, status=code, used=url, ms=ms)
            return result
        # A challenge page is yellow. A named FlareSolverr scraper stays yellow
        # when the probe cannot get past Cloudflare at all.
        if str(code).startswith('CF-'):
            challenge = (code, url, ms)
            continue
        if fs_scraper and code in ('403', '503', 'ConnectionError', 'NO-RESP', 'NO-CODE'):
            tag = ('CF-%s' % code) if code in ('403', '503') else ('FS-%s' % code)
            challenge = (tag, url, ms)
            continue
        hard = (code, url, ms)

    if hard:
        result.update(ok=False, cf=False, status=hard[0], used=hard[1], ms=hard[2])
    elif challenge:
        result.update(ok=False, cf=True, status=challenge[0], used=challenge[1], ms=challenge[2])
    elif not tried:
        result['status'] = 'NO-URL'
    return result


def _format_line(r):
    if r.get('cf'):
        icon = '[COLOR yellow]CF[/COLOR]'
    elif r['ok']:
        icon = '[COLOR lime]OK[/COLOR]'
    else:
        icon = '[COLOR red]DEAD[/COLOR]'
    fs_note = ' [I](FlareSolverr)[/I]' if r.get('fs') else ''
    return '[B]%s[/B]  %s  [I]%s[/I]  (%s, %dms)%s' % (r['name'], icon, r['status'], r['used'], r['ms'], fs_note)


def _back_to_provider_settings(row):
    """Settings actions use option=close. Reopen Provider Settings on that row."""
    try:
        control.openSettings('4.%d' % row)
    except Exception:
        pass


def test_all():
    """Test every scraper in sources/working/ with a progress dialog."""
    try:
        _test_all()
    finally:
        _back_to_provider_settings(4)


def _test_all():
    names = _list_working_scrapers()
    if not names:
        control.okDialog('No scrapers found in sources/working/.', 'Scraper Tester')
        return

    pd = xbmcgui.DialogProgress()
    pd.create('Gratis Red - Scraper Tester', 'Testing providers...')

    results = []
    alive = 0
    cf = 0
    total = len(names)
    for i, name in enumerate(names):
        if pd.iscanceled():
            break
        pd.update(int((i / float(total)) * 100),
                  'Testing [B]%s[/B]  (%d / %d)' % (name, i + 1, total))
        r = _test_one(name)
        r['fs'] = name in FLARESOLVERR_SCRAPERS
        if r['ok']:
            alive += 1
        elif r.get('cf'):
            cf += 1
        results.append(r)

    pd.close()

    dead = len(results) - alive - cf
    header = ('[B]Scraper Tester Report[/B]  -  '
              '[COLOR lime]%d alive[/COLOR] / '
              '[COLOR yellow]%d CF[/COLOR] / '
              '[COLOR red]%d dead[/COLOR] (of %d)' % (alive, cf, dead, len(results)))
    lines = [header, '']
    if cf:
        lines.append('[COLOR yellow]CF[/COLOR] = Cloudflare challenge. A scraper that uses FlareSolverr can still return links.')
        lines.append('')
    if any(r.get('status') == 'RETIRED' for r in results):
        lines.append('[COLOR red]RETIRED[/COLOR] = the address answered with a shutdown page, so it will not return streams.')
        lines.append('')
    lines.extend(_format_line(r) for r in results)
    body = '\n'.join(lines)

    try:
        xbmcgui.Dialog().textviewer('Gratis Red - Scraper Tester', body)
    except Exception:
        control.okDialog(body, 'Gratis Red - Scraper Tester')

    try:
        out = os.path.join(control.dataPath, 'scraper_tester_last.txt')
        with open(out, 'w') as f:
            f.write('Gratis Red Scraper Tester - %s\n' % time.strftime('%Y-%m-%d %H:%M:%S'))
            for r in results:
                tag = 'OK' if r['ok'] else ('CF' if r.get('cf') else 'DEAD')
                f.write('%s\t%s\t%s\t%s\t%dms\n' % (
                    r['name'], tag, r['status'], r['used'], r['ms']))
    except Exception:
        pass


def test_one():
    """Show a picker of scrapers, test the chosen one, show a dialog."""
    try:
        _test_one_picker()
    finally:
        _back_to_provider_settings(5)


def _test_one_picker():
    names = _list_working_scrapers()
    if not names:
        control.okDialog('No scrapers found in sources/working/.', 'Scraper Tester')
        return

    idx = xbmcgui.Dialog().select('Gratis Red - Select a Scraper to Test', names)
    if idx is None or idx < 0:
        return

    name = names[idx]
    pd = xbmcgui.DialogProgressBG()
    try:
        pd.create('Gratis Red', 'Testing %s...' % name)
    except Exception:
        pd = None

    r = _test_one(name)
    r['fs'] = name in FLARESOLVERR_SCRAPERS

    try:
        if pd is not None:
            pd.close()
    except Exception:
        pass

    msg = _format_line(r)
    if r.get('cf') and not _flaresolverr_configured():
        msg += '[CR][CR][COLOR yellow]Cloudflare-protected — set FlareSolverr URL in Playback Settings.[/COLOR]'
    try:
        xbmcgui.Dialog().textviewer('Gratis Red - Scraper Tester', msg)
    except Exception:
        control.okDialog(msg, 'Gratis Red - Scraper Tester')
