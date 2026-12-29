# -*- coding: utf-8 -*-
"""BeeQueen - Stable + self-updating Home widgets (v10.0.17).

Why plain static <item> snapshots were replaced:
  * remote artwork URLs were not in Kodi's texture cache, so posters/logos
    downloaded lazily on first view and popped in ("se populau la trecere");
  * static lists never noticed when the underlying info changed.

Kodi-native solution used here:
  * <content sortby="playlist" browse="never"> has SortBy::PLAYLIST_ORDER.
    CDirectoryProvider::OnEventPublished(Topic::PLAYER) only invalidates for
    NONE / LAST_PLAYED / DATE_ADDED / PLAYCOUNT / LAST_USED, so PLAYER events
    (starting/stopping a trailer, exiting an action) NO LONGER re-fetch widgets.
  * ByPlaylistOrder yields "0" for all items and SortUtils uses std::stable_sort
    with SortAttributeIgnoreFolders, so the plugin's original order is preserved.
  * CDirectoryJob::DoWork() calls GetThumbLoader()->LoadItem() -> textures are
    pre-warmed into Kodi's cache before items are displayed.
  * An append-only $INFO[Window(Home).Property(BeeQueen.Reload.<id>),,&_bq=]
    suffix lets a background watcher trigger a targeted re-fetch ONLY for the
    widgets whose content signature actually changed.

Modes (sys.argv[1]):
    apply   - ensure dynamic content has sortby="playlist" + reload hook
              (called automatically from Home.xml <onload>)
    watch   - background change detector (periodic, idle-only targeted refresh)
    refresh - force-refresh every widget now and update the baseline
    freeze  - optional legacy mode: bake pure static <item> lists
    revert  - remove baked static lists, restore dynamic content
    status  - log/notify baseline state
"""
import hashlib
import json
import os
import re
import sys
import time
from urllib.parse import unquote
from xml.sax.saxutils import escape

import xbmc
import xbmcvfs

SKIN_DIR = xbmcvfs.translatePath('special://skin/')
INCLUDES = os.path.join(SKIN_DIR, '16x9', 'script-skinshortcuts-includes.xml')
BASELINE = os.path.join(SKIN_DIR, 'widgets_baseline.json')
OLD_SNAPSHOT = os.path.join(SKIN_DIR, 'widgets_snapshot.json')
HASH_FILE = xbmcvfs.translatePath(
    'special://profile/addon_data/script.skinshortcuts/skin.bee.queen.silvo.hash')
ADDON_NAME = 'BeeQueen Widgets'
MAX_ITEMS = 40
CHECK_INTERVAL = 900  # seconds (15 minutes)

CONTENT_RE = re.compile(r'(?P<indent>[ \t]*)<content(?P<attrs>[^>]*)>(?P<body>.*?)</content>', re.S)
PANEL_RE = re.compile(r'<control type="panel" id="(?P<pid>\d+)">')
RELOAD_SUFFIX = '$INFO[Window(Home).Property(BeeQueen.Reload.{0}),,&_bq=]'

LIST_PROPS = ['title', 'year', 'rating', 'plot', 'tagline', 'showtitle',
              'thumbnail', 'file', 'art', 'customproperties']


def _log(message):
    xbmc.log('[BeeQueen Widgets] {0}'.format(message), level=xbmc.LOGINFO)


def _notify(message):
    xbmc.executebuiltin('Notification({0},{1},4000,special://skin/icon.png)'.format(
        ADDON_NAME, message.replace(',', ' ').replace('"', '')))


def _read(path):
    if not os.path.isfile(path):
        return ''
    with open(path, 'r', encoding='utf-8') as handle:
        return handle.read()


def _write(path, text):
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(text)


def _rpc(method, params):
    try:
        payload = json.dumps({'jsonrpc': '2.0', 'method': method,
                              'params': params, 'id': 1})
        return json.loads(xbmc.executeJSONRPC(payload))
    except Exception as exc:
        _log('JSON-RPC {0} failed: {1}'.format(method, exc))
        return {}


def _panel_ids(text):
    """Map every <content> offset to its enclosing panel id."""
    return [PANEL_RE.finditer(text[:m.start()]) for m in CONTENT_RE.finditer(text)]


def _contents(text):
    result = []
    for match in CONTENT_RE.finditer(text):
        panels = list(PANEL_RE.finditer(text[:match.start()]))
        pid = panels[-1].group('pid') if panels else None
        body = ' '.join(match.group('body').split())
        result.append({'match': match, 'id': pid, 'attrs': match.group('attrs').strip(),
                       'body': body, 'static': body.startswith('<item'),
                       'include': body.startswith('<include')})
    return result


def _base_url(body):
    """Strip our reload hook and unescape XML entities to get the pure URL."""
    url = body.replace('&amp;', '&')
    return re.sub(r'\$INFO\[Window\(Home\)\.Property\(BeeQueen\.Reload\.\d+\).*?\]$', '', url).strip()


def _normalize_attr(attrs, pid, add_hook=True):
    parts = dict(re.findall(r'(\w+)="([^"]*)"', attrs))
    parts['sortby'] = 'playlist'
    parts['browse'] = 'never'
    order = ['target', 'sortby', 'sortorder', 'limit', 'browse']
    out = []
    for key in order:
        if key in parts:
            out.append('{0}="{1}"'.format(key, parts[key]))
    for key, value in parts.items():
        if key not in order:
            out.append('{0}="{1}"'.format(key, value))
    return ' '.join(out), (RELOAD_SUFFIX.format(pid) if add_hook else '')


def _kodi_home():
    try:
        return xbmcvfs.translatePath('special://home/').rstrip('\\/')
    except Exception:
        return ''


def _decode_image(value):
    if not value:
        return ''
    if value.startswith('image://'):
        value = unquote(value[8:].rstrip('/'))
    home = _kodi_home()
    if home and value.lower().startswith(home.lower()):
        value = 'special://home/' + value[len(home):].lstrip('\\/').replace('\\', '/')
    return value


def _best_art(item):
    art = item.get('art') or {}
    thumb = (art.get('poster') or art.get('tvshow.poster') or art.get('thumb')
             or art.get('icon') or art.get('landscape') or item.get('thumbnail') or '')
    icon = art.get('clearlogo') or art.get('icon') or ''
    fanart = art.get('fanart') or art.get('landscape') or art.get('thumb') or ''
    return (_decode_image(thumb), _decode_image(icon), _decode_image(fanart))


def _is_pagination(item):
    label = str(item.get('label') or item.get('title') or '').strip().lower()
    if not label:
        return True
    cp = item.get('customproperties') or {}
    if str(cp.get('node.type', '')).lower() == 'target_folder':
        return True
    if any(token in label for token in ('nextpage', 'next page', 'more...', 'pagina urm')):
        return True
    art = item.get('art') or {}
    if any('nextpage' in str(v).lower() for v in art.values()):
        return True
    return False


def _click_action(item, target=''):
    path = item.get('file') or ''
    if not path:
        return ''
    cp = item.get('customproperties') or {}
    playable = str(cp.get('isplayable', '')).lower() == 'true'
    if path.startswith('image://'):
        path = _decode_image(path)
    path = path.replace('"', '')
    if playable:
        return 'PlayMedia("{0}")'.format(path)
    if path.startswith('addons://'):
        return 'ActivateWindow(AddonBrowser,"{0}",return)'.format(path)
    if path.startswith('pvr://'):
        return 'ActivateWindow(TVChannels)'
    if target == 'programs' or path.startswith('plugin://plugin.program.'):
        return 'ActivateWindow(Programs,"{0}",return)'.format(path)
    if path.startswith(('http://', 'https://')):
        return 'PlayMedia("{0}")'.format(path)
    return 'ActivateWindow(Videos,"{0}",return)'.format(path)


def _item_xml(item, target=''):
    thumb, icon, fanart = _best_art(item)
    label = item.get('label') or item.get('title') or ''
    label2 = item.get('label2') or ''
    cp = item.get('customproperties') or {}
    lines = ['<item>', '\t\t\t<label>{0}</label>'.format(escape(str(label)))]
    if label2:
        lines.append('\t\t\t<label2>{0}</label2>'.format(escape(str(label2))))
    if thumb:
        lines.append('\t\t\t<thumb>{0}</thumb>'.format(escape(thumb)))
    if icon:
        lines.append('\t\t\t<icon>{0}</icon>'.format(escape(icon)))
    props = []
    if fanart:
        props.append(('Fanart', fanart))
    for key, field in (('Year', 'year'), ('Rating', 'rating'), ('Plot', 'plot'),
                       ('Tagline', 'tagline'), ('TVShowTitle', 'showtitle')):
        if item.get(field) not in (None, '', 0, 0.0):
            props.append((key, str(item[field])))
    for key, value in cp.items():
        low = key.lower()
        if low.startswith('contextmenu') or low.startswith('art.') or len(str(value)) > 300:
            continue
        props.append((key, str(value)))
    for key, value in props:
        lines.append('\t\t\t<property name="{0}">{1}</property>'.format(
            escape(key, {'"': '&quot;'}), escape(value)))
    onclick = _click_action(item, target)
    if onclick:
        lines.append('\t\t\t<onclick>{0}</onclick>'.format(escape(onclick)))
    lines.append('\t\t\t</item>')
    return '\n'.join(lines)


def _fetch_items(url):
    resp = _rpc('Files.GetDirectory', {'directory': url, 'properties': LIST_PROPS,
                                       'limits': {'end': MAX_ITEMS}})
    return (resp.get('result') or {}).get('files') or []


def _signature(files):
    digest = hashlib.md5()
    for item in files:
        if _is_pagination(item):
            continue
        thumb, icon, _ = _best_art(item)
        token = '|'.join((str(item.get('label') or item.get('title') or ''),
                          str(item.get('file') or ''), thumb, icon))
        digest.update(token.encode('utf-8'))
        digest.update(b'\n')
    return digest.hexdigest()


def _update_hash():
    if not os.path.isfile(HASH_FILE):
        return
    try:
        data = json.loads(_read(HASH_FILE))
        digest = hashlib.md5()
        with open(INCLUDES, 'rb') as handle:
            for chunk in iter(lambda: handle.read(16384), b''):
                digest.update(chunk)
        changed = False
        for pair in data:
            if (len(pair) >= 2 and isinstance(pair[0], str)
                    and pair[0].lower().endswith('script-skinshortcuts-includes.xml')):
                if pair[1] != digest.hexdigest():
                    pair[1] = digest.hexdigest()
                    changed = True
        if changed:
            _write(HASH_FILE, json.dumps(data, indent=4))
            _log('Updated skinshortcuts hash: {0}'.format(digest.hexdigest()))
    except Exception as exc:
        _log('Hash update skipped: {0}'.format(exc))


def _baseline():
    if os.path.isfile(BASELINE):
        try:
            return json.loads(_read(BASELINE))
        except Exception:
            pass
    if os.path.isfile(OLD_SNAPSHOT):
        try:
            old = json.loads(_read(OLD_SNAPSHOT))
            return {'version': 2, 'updated_at': old.get('captured_at', ''),
                    'widgets': {pid: {'url': rec['url'], 'signature': _signature(_fetch_items(rec['url']))}
                                for pid, rec in old.get('containers', {}).items() if rec.get('url')}}
        except Exception as exc:
            _log('Baseline migration skipped: {0}'.format(exc))
    return {'version': 2, 'updated_at': '', 'widgets': {}}


def _save_baseline(data):
    data['updated_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    _write(BASELINE, json.dumps(data, indent=1, ensure_ascii=True))


def _apply_dynamic(force=False):
    """Ensure every dynamic widget uses sortby=playlist + reload hook."""
    text = _read(INCLUDES)
    if not text:
        return False
    changed = False

    def repl(match):
        nonlocal changed
        panels = list(PANEL_RE.finditer(text[:match.start()]))
        pid = panels[-1].group('pid') if panels else None
        body = ' '.join(match.group('body').split())
        if body.startswith('<include'):
            return match.group(0)
        if xbmc.getCondVisibility('Skin.HasSetting(Widget.Static.Disabled)'):
            return match.group(0)  # legacy full-static mode stays untouched
        attrs, hook = _normalize_attr(match.group('attrs'), pid or '0')
        want_body = (_base_url(body) + hook).replace('&', '&amp;')
        if match.group('attrs').strip() == attrs and body == want_body and not force:
            return match.group(0)
        changed = True
        return '{0}<content {1}>{2}</content>'.format(match.group('indent'), attrs, want_body)

    new_text = CONTENT_RE.sub(repl, text)
    if changed:
        _write(INCLUDES, new_text)
        _update_hash()
        _log('Applied stable dynamic widget content (sortby=playlist)')
    return changed


def _bake_static():
    """Optional legacy mode: bake pure static <item> lists."""
    text = _read(INCLUDES)
    base = _baseline()
    if not base['widgets']:
        _notify('No baseline - run refresh first')
        return False
    changed = False

    def repl(match):
        nonlocal changed
        panels = list(PANEL_RE.finditer(text[:match.start()]))
        pid = panels[-1].group('pid') if panels else None
        body = ' '.join(match.group('body').split())
        if body.startswith('<include') or body.startswith('<item') or pid not in base['widgets']:
            return match.group(0)
        url = base['widgets'][pid]['url']
        files = _fetch_items(url)
        amatch = re.search(r'target="([^"]*)"', match.group('attrs'))
        target = amatch.group(1) if amatch else ''
        items = []
        seen = set()
        for item in files:
            if _is_pagination(item):
                continue
            sig = (item.get('label') or '', item.get('file') or '')
            if sig in seen:
                continue
            seen.add(sig)
            items.append(_item_xml(item, target))
        if not items:
            return match.group(0)
        changed = True
        indent = match.group('indent')
        items = '\n'.join(items).replace('\t\t\t', indent + '\t')
        return '{0}<content{1}>\n{2}\n{3}</content>'.format(
            indent, match.group('attrs'), items, indent)

    new_text = CONTENT_RE.sub(repl, text)
    if changed:
        _write(INCLUDES, new_text)
        _update_hash()
        _log('Baked legacy static widget content')
    return changed


def _unbake_static():
    text = _read(INCLUDES)
    base = _baseline()
    changed = False

    def repl(match):
        nonlocal changed
        panels = list(PANEL_RE.finditer(text[:match.start()]))
        pid = panels[-1].group('pid') if panels else None
        body = ' '.join(match.group('body').split())
        if not body.startswith('<item') or not pid or pid not in base['widgets']:
            return match.group(0)
        attrs, hook = _normalize_attr(match.group('attrs'), pid)
        changed = True
        return '{0}<content {1}>{2}</content>'.format(
            match.group('indent'), attrs, (base['widgets'][pid]['url'] + hook).replace('&', '&amp;'))

    new_text = CONTENT_RE.sub(repl, text)
    if changed:
        _write(INCLUDES, new_text)
        _update_hash()
        _log('Restored dynamic widget content')
    return changed


def _wait_for_skinshortcuts():
    for _ in range(80):
        if xbmc.getInfoLabel('Window(Home).Property(skinshortcuts-isrunning)') != 'True':
            return
        xbmc.sleep(250)
    _log('skinshortcuts still running after 20s, proceeding')


def _apply():
    if xbmc.getCondVisibility('Skin.HasSetting(Widget.Static.Disabled)'):
        return
    _wait_for_skinshortcuts()
    if _apply_dynamic(force=False):
        _notify('Stable widgets applied')
        xbmc.executebuiltin('ReloadSkin()')


def _refresh():
    xbmc.executebuiltin('Skin.Reset(Widget.Static.Disabled)')
    if _apply_dynamic(force=True):
        xbmc.executebuiltin('ReloadSkin()')
    base = _baseline()
    widgets = list(_contents(_read(INCLUDES)))
    changed_ids = []
    for entry in widgets:
        if not entry['id'] or entry['include'] or entry['static']:
            continue
        url = _base_url(entry['body'])
        files = _fetch_items(url)
        sig = _signature(files)
        prev = (base['widgets'].get(entry['id']) or {}).get('signature')
        base['widgets'][entry['id']] = {'url': url, 'signature': sig, 'count': len(files)}
        changed_ids.append(entry['id'])
    _save_baseline(base)
    for pid in changed_ids:
        xbmc.executebuiltin('SetProperty(BeeQueen.Reload.{0},{1},Home)'.format(
            pid, int(time.time())))
    _notify('Widgets refreshed ({0})'.format(len(changed_ids)))


def _idle():
    """Only apply background updates when Kodi is on Home and not playing."""
    try:
        if xbmc.getCondVisibility('Player.HasMedia'):
            return False
        if not xbmc.getCondVisibility('Window.IsVisible(Home)'):
            return False
        if xbmc.getCondVisibility('Window.IsVisible(DialogBusy) + Window.IsVisible(DialogConfirm)'):
            return False
        return True
    except Exception:
        return True


def _watch():
    if xbmc.getInfoLabel('Window(Home).Property(BeeQueen.Watch.Running)') == 'True':
        _log('Watch already running')
        return
    xbmc.executebuiltin('SetProperty(BeeQueen.Watch.Running,True,Home)')
    monitor = xbmc.Monitor()
    _log('Background change detector started (interval {0}s)'.format(CHECK_INTERVAL))
    # Let Kodi finish startup, services and network before first check.
    if monitor.waitForAbort(25):
        return
    while not monitor.abortRequested():
        if xbmc.getCondVisibility('Skin.HasSetting(Widget.AutoCheck.Disabled)'):
            if monitor.waitForAbort(60):
                break
            continue
        base = _baseline()
        entries = [e for e in _contents(_read(INCLUDES))
                   if e['id'] and not e['include'] and not e['static']]
        updated = []
        for entry in entries:
            if monitor.abortRequested():
                break
            url = _base_url(entry['body'])
            files = _fetch_items(url)
            sig = _signature(files)
            rec = base['widgets'].get(entry['id']) or {}
            if rec.get('signature') and sig != rec['signature']:
                rec['signature'] = sig
                rec['url'] = url
                rec['count'] = len(files)
                base['widgets'][entry['id']] = rec
                updated.append((entry['id'], files, rec))
            elif not rec.get('signature'):
                rec['signature'] = sig
                rec['url'] = url
                rec['count'] = len(files)
                base['widgets'][entry['id']] = rec
        if updated and _idle():
            amatch = None
            for pid, files, rec in updated:
                # Trigger targeted CDirectoryProvider refresh (pre-warms textures).
                xbmc.executebuiltin('SetProperty(BeeQueen.Reload.{0},{1},Home)'.format(
                    pid, int(time.time())))
                _log('Info changed for {0} -> targeted refresh ({1} items)'.format(pid, rec['count']))
            _save_baseline(base)
            _notify('{0} widget(s) updated'.format(len(updated)))
        elif updated:
            _log('Deferred {0} widget update until Home is idle'.format(len(updated)))
            # Keep old signatures so the next cycle detects and applies them.
        else:
            _save_baseline(base)
            _log('No widget info changes detected')
        if monitor.waitForAbort(CHECK_INTERVAL):
            break
    xbmc.executebuiltin('ClearProperty(BeeQueen.Watch.Running,Home)')
    _log('Background change detector stopped')


def _status():
    base = _baseline()
    _notify('{0}: {1} widgets tracked ({2})'.format(
        base.get('updated_at', 'never'), len(base.get('widgets', {})),
        'stable dynamic' if not xbmc.getCondVisibility('Skin.HasSetting(Widget.Static.Disabled)')
        else 'full static'))


def main():
    mode = (sys.argv[1] if len(sys.argv) > 1 else 'apply').lower()
    if mode == 'refresh':
        _refresh()
    elif mode == 'watch':
        _watch()
    elif mode == 'freeze':
        xbmc.executebuiltin('Skin.SetBool(Widget.Static.Disabled)')
        if _bake_static():
            xbmc.executebuiltin('ReloadSkin()')
    elif mode == 'revert':
        xbmc.executebuiltin('Skin.Reset(Widget.Static.Disabled)')
        if _unbake_static() or _apply_dynamic(force=True):
            xbmc.executebuiltin('ReloadSkin()')
    elif mode == 'status':
        _status()
    else:
        _apply()


if __name__ == '__main__':
    main()
