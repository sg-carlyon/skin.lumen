"""Called at the top of POV's router.py (script.htpc.tools/pov_nohorror.py adds the call), before POV loads any of its own modules.

POV's lists (Home > Movies / TV shows) open in Kodi's Videos window, where a skin can't change what Select does. So the pick is
caught here:
    a show        goes to the running search service, which opens Lumen's show page (lumen_pages.py) over the list. The folder request
                  ends as "failed": Kodi then simply stays on the list. No service running -> POV's own seasons page, as before.
    a film / an episode picked in a list   shows the busy capsule; the same pick again while it is starting does nothing.
"""
import time
from urllib.parse import parse_qsl

import xbmc
import xbmcgui

POV = 'plugin://plugin.video.pov/'
STALE = 2.0                     # the service writes its heartbeat ten times a second


def service_alive(home, now=None):
    try:
        return (now or time.time()) - float(home.getProperty('Lumen.S.Heartbeat') or 0) < STALE
    except ValueError:
        return False


def in_pov_list():
    return xbmc.getCondVisibility('Window.IsActive(videos)') and xbmc.getInfoLabel('Container.FolderPath').startswith(POV)


def take_show(home, handle, params):
    tmdb_id = params.get('tmdb_id', '')
    if handle < 0 or 'lumen' in params or params.get('season', 'all') != 'all' or not tmdb_id.isdigit():
        return False
    if not service_alive(home) or not in_pov_list():
        return False
    if not home.getProperty('Lumen.Busy'):              # pressed again while it opens: the first press counts
        home.setProperty('Lumen.BusyTitle', xbmc.getInfoLabel('ListItem.Label'))
        home.setProperty('Lumen.BusySub', '')
        home.setProperty('Lumen.S.OpenFor', 'videos')
        home.setProperty('Lumen.S.Open', 'tv:' + tmdb_id)
        home.setProperty('Lumen.Busy', 'page')          # last: the busy timer ends it once Open and Opening are empty
    import xbmcplugin
    xbmcplugin.endOfDirectory(handle, succeeded=False, cacheToDisc=False)
    return True


def take_play(home, params):
    """True: drop this run. Only picks made in a POV list are looked at; Play on the info page has its own lock."""
    if not in_pov_list() or xbmc.getCondVisibility('System.HasActiveModalDialog | Player.HasMedia'):
        return False
    pick = ':'.join(params.get(k, '') for k in ('mediatype', 'tmdb_id', 'season', 'episode'))
    if home.getProperty('Lumen.Busy'):
        if home.getProperty('Lumen.BusyBy') == pick:
            home.setProperty('Lumen.BusyNudge', '1')
            xbmc.log('[lumen_pov] pressed again: ignored', xbmc.LOGINFO)
            return True
        return False
    episode = params.get('mediatype') == 'episode'
    home.setProperty('Lumen.BusyTitle', xbmc.getInfoLabel('ListItem.TVShowTitle' if episode else 'ListItem.Title') or xbmc.getInfoLabel('ListItem.Label'))
    home.setProperty('Lumen.BusySub', 'S%s E%s' % (params.get('season'), params.get('episode')) if episode else xbmc.getInfoLabel('ListItem.Year'))
    home.setProperty('Lumen.BusyBy', pick)              # cleared with Lumen.Busy (Timers.xml)
    home.setProperty('Lumen.Busy', 'play')
    xbmc.log('[lumen_pov] play', xbmc.LOGINFO)
    return False


def take(argv):
    """True when the request is dealt with and POV must not run."""
    params = dict(parse_qsl(argv[2].lstrip('?')))
    mode = params.get('mode')
    if mode in ('build_season_list', 'build_episode_list'):         # a show with one season: POV lists all its episodes at once
        return take_show(xbmcgui.Window(10000), int(argv[1]), params)
    if mode == 'play_media':
        return take_play(xbmcgui.Window(10000), params)
    return False
