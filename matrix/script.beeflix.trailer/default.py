import re
import sys

import xbmc
import xbmcaddon
import xbmcgui

LOG_PREFIX = '[beeflix-trailer]'


def _log(msg, level=xbmc.LOGINFO):
    xbmc.log('{} {}'.format(LOG_PREFIX, msg), level)


def _parse_args(argv):
    params = {}
    positional = []
    for token in argv:
        if '=' in token and not token.startswith(('plugin://', 'http')):
            key, value = token.split('=', 1)
            params[key.strip().lower()] = value.strip()
        else:
            positional.append(token)
    return params, positional


def _extract_video_id(url):
    if not url:
        return ''
    url = url.strip()
    for pattern in (r'[?&]video_id=([\w-]{6,20})', r'[?&]videoid=([\w-]{6,20})',
                    r'[?&]v=([\w-]{6,20})',
                    r'youtu\.be/([\w-]{6,20})', r'watch/([\w-]{6,20})'):
        m = re.search(pattern, url)
        if m:
            return m.group(1)
    if re.fullmatch(r'[\w-]{6,20}', url):
        return url
    return ''


def _has_addon(addon_id):
    try:
        xbmcaddon.Addon(addon_id)
        return True
    except Exception:
        return False


def _set_home_props(play_trailer, src, video_id):
    try:
        window = xbmcgui.Window(10000)
        if play_trailer:
            window.setProperty('PlayTrailer', play_trailer)
        if src:
            window.setProperty('PlayTrailerSrc', src)
        if video_id:
            window.setProperty('PlayTrailerId', video_id)
    except Exception as exc:
        _log('home props failed: {}'.format(exc), xbmc.LOGWARNING)



def _probe(params):
    src = params.get('src', 'unknown')
    window = xbmcgui.Window(10000)
    names = ['TMDbHelper.ListItem.Trailer', 'TMDbHelper.ListItem.Title',
             'TMDbHelper.ListItem.tmdb_id', 'TMDbHelper.ListItem.base_dbtype',
             'PlayTrailer', 'PlayTrailerSrc', 'AutoTrailer']
    for name in names:
        _log('[probe:{}] prop {} = {!r}'.format(src, name, window.getProperty(name) or ''))
    for label in ('ListItem.Trailer', 'ListItem.Title', 'Window(Home).Property(TMDbHelper.ListItem.Trailer)',
                  'Container.ListItem.FolderPath', 'Container.ListItem.Path', 'Container.ListItem.Trailer',
                  'Container.ListItem.DBType', 'ListItem.Property(TMDb_ID)',
                  'Container.ListItem.FileNameAndPath', 'Container.ListItem.UniqueId(tmdb)'):
        try:
            _log('[probe:{}] info {} = {!r}'.format(src, label, xbmc.getInfoLabel(label) or ''))
        except Exception as exc:
            _log('[probe:{}] info {} failed {}'.format(src, label, exc), xbmc.LOGWARNING)
    conds = [
        'System.HasAddon(tmdbm.trailers)',
        'System.HasAddon(script.beeflix.trailer)',
        '!String.IsEmpty(Window(Home).Property(TMDbHelper.ListItem.Trailer))',
        '!String.IsEqual(Window(Home).Property(PlayTrailerSrc),Window(Home).Property(TMDbHelper.ListItem.Trailer))',
        'System.HasAddon(tmdbm.trailers) + System.HasAddon(script.beeflix.trailer)',
    ]
    for cond in conds:
        try:
            _log('[probe:{}] cond {!r} = {}'.format(src, cond, xbmc.getCondVisibility(cond)))
        except Exception as exc:
            _log('[probe:{}] cond {!r} failed {}'.format(src, cond, exc), xbmc.LOGWARNING)


def _zoom_until_stop():
    """Fill the Home video box like fullscreen (zoom crop), restore on stop.

    With zoom the picture fills the whole videowindow height, so subtitles sit
    on the film itself at the window bottom - exactly like normal movie viewing.
    Restores 'normal' as soon as playback stops so movies are unaffected.
    """
    player = xbmc.Player()
    for _ in range(90):
        if player.isPlaying():
            break
        xbmc.sleep(1000)
    else:
        return
    try:
        xbmc.executeJSONRPC(
            '{"jsonrpc":"2.0","method":"Player.SetViewMode",'
            '"params":{"playerid":1,"viewmode":"zoom"},"id":1}')
        _log('viewmode zoom set for Home trailer')
    except Exception as exc:
        _log('zoom set failed: {}'.format(exc), xbmc.LOGWARNING)
        return
    while player.isPlaying():
        xbmc.sleep(2000)
    try:
        xbmc.executeJSONRPC(
            '{"jsonrpc":"2.0","method":"Player.SetViewMode",'
            '"params":{"playerid":1,"viewmode":"normal"},"id":1}')
        _log('viewmode restored to normal on stop')
    except Exception:
        pass


def _prewarm_mpd(video_id):
    """Warm the tmdbm shared-proxy MPD cache so the player's first demux probe
    does not race the handler's first-hit manifest generation."""
    if not video_id:
        return
    try:
        import urllib.request
        import xbmcvfs
        port_file = xbmcvfs.translatePath(
            'special://profile/addon_data/tmdbm.trailers/proxy_port.txt')
        with open(port_file, 'r') as fh:
            port = int((fh.read() or '').strip())
        req = urllib.request.Request(
            'http://127.0.0.1:{}/mpd/{}.mpd'.format(port, video_id),
            headers={'User-Agent': 'Kodi'})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=20) as resp:
            resp.read()
        _log('mpd prewarmed for {}'.format(video_id))
    except Exception as exc:
        _log('mpd prewarm skipped: {}'.format(exc), xbmc.LOGWARNING)


def _play(target_url, background):
    """Start playback exactly like the skin did with PlayMedia.

    Player().play() opens VideoFullScreen, which hides Home; the skin idle
    timer then stops and its onstop Action(Stop) kills the trailer ~1s in.
    PlayMedia(url,1) from Home plays in the background video window, and
    PlayMedia(url,False) is the fullscreen trailer button behaviour.
    """
    try:
        if background:
            # PlayMedia must run while Home (with its videowindow) is the active
            # window, otherwise Kodi opens VideoFullScreen (start-up race).
            for _ in range(30):
                try:
                    if (xbmc.getCondVisibility('Window.IsVisible(Home.xml)') or
                            xbmc.getCondVisibility('Window.IsVisible(MyVideoNav.xml)')):
                        break
                except Exception:
                    break
                xbmc.sleep(1000)
            xbmc.executebuiltin('PlayMedia({},1)'.format(target_url))
        else:
            xbmc.executebuiltin('PlayMedia({},False)'.format(target_url))
    except Exception as exc:
        _log('PlayMedia failed ({}), falling back to Player().play'.format(exc),
             xbmc.LOGWARNING)
        xbmc.Player().play(target_url)


def _read_tmdb_api_key():
    try:
        import xbmcvfs
        path = xbmcvfs.translatePath(
            'special://home/addons/plugin.video.themoviedb.helper/resources/tmdbhelper/lib/api/api_keys/tmdb.py')
        with open(path, 'r', encoding='utf-8') as fh:
            m = re.search(r"API_KEY\s*=\s*['\"]([^'\"]+)['\"]", fh.read())
        return m.group(1) if m else ''
    except Exception:
        return ''


def _youtube_has_captions(video_id):
    """True daca YouTube are subtitrari (orice limba) pentru video."""
    try:
        import urllib.request
        req = urllib.request.Request(
            'https://www.youtube.com/watch?v=' + video_id,
            headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                                   'AppleWebKit/537.36 (KHTML, like Gecko) '
                                   'Chrome/120 Safari/537.36',
                     'Accept-Language': 'en-US,en;q=0.9'})
        html = urllib.request.urlopen(req, timeout=10).read().decode('utf-8', 'replace')
        return '"captionTracks":[' in html
    except Exception:
        return False


def _tmdb_trailer_video_id(tmdb_id, dbtype):
    key = _read_tmdb_api_key()
    if not key or not str(tmdb_id).isdigit():
        return ''
    media = 'tv' if str(dbtype).lower() in ('tvshow', 'tv', 'season', 'episode') else 'movie'
    url = 'https://api.themoviedb.org/3/{}/{}/videos?api_key={}&language=en-US'.format(media, tmdb_id, key)
    try:
        import json
        import urllib.request
        req = urllib.request.Request(url, headers={'User-Agent': 'Kodi'})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode('utf-8', 'replace'))
    except Exception as exc:
        _log('TMDB videos request failed: {}'.format(exc), xbmc.LOGWARNING)
        return ''
    results = [v for v in data.get('results', []) if v.get('site') == 'YouTube' and v.get('key')]
    if not results:
        return ''

    def _rank(v):
        t = (v.get('type') or '').lower()
        return (0 if t == 'trailer' else 1 if t == 'teaser' else 2,
                0 if v.get('official') else 1)

    results.sort(key=_rank)
    best = results[0].get('key') or ''
    # regula: prefera un trailer care are subtitrari, ca sa poata fi tradus
    for candidate in results[:3]:
        video = candidate.get('key') or ''
        if video and _youtube_has_captions(video):
            return video
    return best


def main():
    _main()


def _main():
    params, positional = _parse_args(sys.argv[1:])
    url = params.get('url') or params.get('src') or (positional[0] if positional else '')
    url = (url or '').strip()
    if url == 'probe' or params.get('probe'):
        _probe(params)
        return
    tmdbquery = params.get('tmdbquery') or ''
    dbtype = (params.get('dbtype') or '').strip().lower()
    background = (params.get('bg') or '').strip().lower() in ('1', 'true', 'yes')
    m = re.search(r'tmdb_id=(\d+)', tmdbquery)
    tmdb_id = m.group(1) if m else (params.get('tmdbid') or params.get('tmdb_id') or '').strip()
    tvshow_id = (params.get('tvshowid') or params.get('tvshow_id') or '').strip()
    season = (params.get('season') or '').strip()
    episode = (params.get('episode') or '').strip()
    if not tmdb_id:
        m = re.search(r'tmdb_id=(\d+)', url)
        if m:
            tmdb_id = m.group(1)
    if not dbtype:
        m = re.search(r'(?:dbtype|tmdb_type)=(\w+)', url)
        if m:
            dbtype = m.group(1).lower()
    # Pentru episod/sezon, tmdbm vrea id-ul serialului, nu al episodului.
    if dbtype in ('episode', 'season') and tvshow_id.isdigit():
        tmdb_id = tvshow_id
    if not url and not tmdb_id.isdigit():
        # apel din meniul contextual global (orice addon video): citim itemul focusat
        if params.get('ctx'):
            url = (xbmc.getInfoLabel('ListItem.Trailer') or '').strip()
            dbtype = (xbmc.getInfoLabel('ListItem.DBType') or '').strip().lower()
            tmdb_id = (xbmc.getInfoLabel('ListItem.UniqueId(tmdb)') or '').strip()
            tvshow_id = (xbmc.getInfoLabel('ListItem.UniqueId(tvshow.tmdb)') or '').strip()
            season = (xbmc.getInfoLabel('ListItem.Season') or '').strip()
            episode = (xbmc.getInfoLabel('ListItem.Episode') or '').strip()
            if dbtype in ('episode', 'season') and tvshow_id.isdigit():
                tmdb_id = tvshow_id
            _log('ctx: url={!r} tmdb={} dbtype={} s{}e{}'.format(
                url[:80], tmdb_id, dbtype, season, episode))
        if not url and not tmdb_id.isdigit():
            _log('no url received, nothing to play', xbmc.LOGWARNING)
            return

    if url.startswith('plugin://tmdbm.trailers/'):
        _set_home_props(url, url, _extract_video_id(url))
        _log('already tmdbm url, playing as-is')
        _prewarm_mpd(_extract_video_id(url))
        _play(url, background)
        return

    if not _has_addon('tmdbm.trailers'):
        _log('tmdbm.trailers missing, playing original url')
        if url:
            _set_home_props(url, url, _extract_video_id(url))
            _play(url, background)
        return

    # Fisier local: subtitrarea vine din fisier, nu are ce traduce tmdbm.
    if url and not url.startswith(('plugin://', 'http://', 'https://')):
        _log('local trailer, playing as-is: {}'.format(url))
        _set_home_props(url, url, '')
        _play(url, background)
        return

    # cat timp se cauta trailerul: art-urile sunt gestionate de serviciu
    video_id = _extract_video_id(url)
    if not video_id and tmdb_id:
        video_id = _tmdb_trailer_video_id(tmdb_id, dbtype)
        if video_id:
            _log('resolved trailer via TMDB API for tmdb_id={}: {}'.format(tmdb_id, video_id))
    if not video_id:
        _log('could not extract video_id from {!r}'.format(url[:80]), xbmc.LOGWARNING)
        if url.startswith('plugin://'):
            _log('plugin url without video_id and no TMDB resolution, not playing')
            return
        _set_home_props(url, url, '')
        _play(url, background)
        return

    built = 'plugin://tmdbm.trailers/play/?video_id={}'.format(video_id)
    if tmdb_id and tmdb_id.isdigit():
        built += '&tmdb_id={}'.format(tmdb_id)
    if dbtype in ('movie', 'tvshow', 'tv', 'season', 'episode'):
        built += '&dbtype={}'.format(dbtype)
    if season.isdigit():
        built += '&season={}'.format(season)
    if episode.isdigit():
        built += '&episode={}'.format(episode)
    _set_home_props(built, url, video_id)
    _log('playing via tmdbm.trailers: {}'.format(built))
    _prewarm_mpd(video_id)
    _play(built, background)


if __name__ == '__main__':
    main()
