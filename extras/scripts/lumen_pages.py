"""Lumen's own film and show pages, opened by the running search service (lumen_search.py), so no add-on starts.

A result's click sets Lumen.S.Open = <movie|tv>:<tmdb id>. A film goes to Kodi's normal info page as a finished list item; a show
opens script-lumen-show.xml: seasons in list 521, the highlighted season's episodes in row 531 (same ids and look as the combined
seasons view). A title highlighted for a moment is loaded ahead. If TMDb gives nothing, the TMDb Helper pages open as before.
Shows picked in POV's lists (Home > TV shows) come the same way: lumen_pov.py sets Lumen.S.OpenFor = videos with Lumen.S.Open.
    Lumen.Show.From   - where Back goes: "videos" (a POV list) or empty (search)
    Lumen.Show.Open   - the show page is open or something is playing from it: search keeps its text when it comes back
"""
import os
import queue
import threading
import time
from urllib.parse import urlencode

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

import lumen_details_core as details
import lumen_search_core as core

HOME = xbmcgui.Window(10000)
XML = 'script-lumen-show.xml'
SEASONS, EPISODES = 521, 531
SETTLE = 0.2                    # a season highlighted this long shows its episodes (every one on the way would only flicker)
ACTION_PREVIOUS_MENU, ACTION_SHOW_INFO, ACTION_CONTEXT_MENU = 10, 11, 117
PLAY_KEYS = (79, 229)            # Play and Play/Pause: remotes send either
ORIGINS = {'': 'Window.IsActive(1105)', 'videos': 'Window.IsActive(videos)'}
POV_SEASONS = 'plugin://plugin.video.pov/?mode=build_season_list&tmdb_id=%s&lumen=0'     # lumen: not caught again (lumen_pov.py)
POV = 'plugin://plugin.video.pov/?mode=play_media&mediatype=episode&tmdb_id=%s&season=%d&episode=%d'


def log(msg, level=xbmc.LOGINFO):
    xbmc.log('[lumen_pages] %s' % msg, level)


def visible(condition):
    return xbmc.getCondVisibility(condition)


def list_item(d):
    li = xbmcgui.ListItem(d['label'], path=d['path'], offscreen=True)
    li.setIsFolder(bool(d.get('folder')))
    li.setArt({k: v for k, v in d['art'].items() if v})
    li.setProperties({k: v for k, v in d['props'].items() if v})
    tag = li.getVideoInfoTag()
    tag.setMediaType(d['mediatype'])
    tag.setTitle(d['title'])
    tag.setPlot(d['plot'])
    tag.setTagLine(d['tagline'])
    tag.setGenres(d['genres'])
    tag.setMpaa(d['mpaa'])
    tag.setStudios(d['studios'])
    tag.setCountries(d['countries'])
    tag.setDirectors(d['directors'])
    tag.setWriters(d['writers'])
    tag.setTrailer(d['trailer'])
    tag.setCast([xbmc.Actor(c['name'], c['role'], n, c['thumb']) for n, c in enumerate(d['cast'])])
    tag.setUniqueIDs({k: v for k, v in d['ids'].items() if v}, 'tmdb')
    tag.setRating(d['rating'], d['votes'], 'tmdb', True)
    if d['status']:
        tag.setTvShowStatus(d['status'])
    if d['year']:
        tag.setYear(d['year'])
    if d['premiered']:
        tag.setPremiered(d['premiered'])
        if d['mediatype'] == 'episode':
            tag.setFirstAired(d['premiered'])
    if d['duration']:
        tag.setDuration(d['duration'])
    if d.get('original'):
        tag.setOriginalTitle(d['original'])
    if d.get('tvshowtitle'):
        tag.setTvShowTitle(d['tvshowtitle'])
    if d.get('season') is not None:
        tag.setSeason(d['season'])
        tag.setEpisode(d['episode'])
    return li


def show_info(li):
    """Kodi's info page for a list item. The call returns when the page closes, so it gets its own thread."""
    threading.Thread(target=lambda: xbmcgui.Dialog().info(li), daemon=True).start()


def watched_db():
    """POV's database with the watched episodes: its own, or its copy of what Trakt / MDBList has (settings.watched_indicators in POV)."""
    try:
        pov = xbmcaddon.Addon('plugin.video.pov')
        linked = pov.getSetting('trakt_user') or pov.getSetting('mdblist_user')
        name = {'1': 'traktcache.db', '2': 'mdblcache.db'}.get(pov.getSetting('watched_indicators') if linked else '0', 'watched.db')
        return os.path.join(xbmcvfs.translatePath('special://profile/addon_data/plugin.video.pov/'), name)
    except RuntimeError:                                    # POV isn't installed
        return ''


def set_watched(li, count, percent=0, props=None):
    tag = li.getVideoInfoTag()
    tag.setPlaycount(count)
    if percent or tag.getResumeTime():
        total = tag.getDuration() or 1
        tag.setResumePoint(total * percent / 100, total)
    li.setProperties(dict(props or {}, watchedprogress=str(round(percent))))


class Worker(threading.Thread):
    """Loads pages one at a time on its own connection. What was picked goes first; of the highlighted titles only the newest counts."""

    def __init__(self, key):
        super().__init__(daemon=True)
        self.loader = details.Loader(core.TMDb(key, timeout=4))
        self.wake = threading.Event()
        self.lock = threading.Lock()
        self.pick = self.ahead = self.rest = None
        self.done = queue.Queue()
        self.stopping = False

    def open(self, kind, tmdb_id):
        with self.lock:
            self.pick = (kind, tmdb_id)
        self.wake.set()

    def prefetch(self, kind, tmdb_id):
        with self.lock:
            self.ahead = (kind, tmdb_id)
        self.wake.set()

    def load_rest(self, page):
        """The other seasons of the open show; None stops it."""
        with self.lock:
            self.rest = page
        self.wake.set()

    def _next(self):
        with self.lock:
            if self.pick:
                job, self.pick = ('open',) + self.pick, None
            elif self.rest:
                job = ('rest', self.rest)
            elif self.ahead:
                job, self.ahead = ('ahead',) + self.ahead, None
            else:
                job = None
                self.wake.clear()
            return job

    def run(self):
        while not self.stopping:
            job = self._next()
            if job is None:
                self.wake.wait(0.5)
                continue
            t0 = time.time()
            try:
                if job[0] == 'rest':
                    self._rest(job[1])
                    continue
                known = self.loader.cached(*job[1:]) is not None
                page = self.loader.load(*job[1:])
                if not known:
                    log('%s %s loaded in %.2fs (%s)' % (job[1], job[2], time.time() - t0, job[0]))
                if job[0] == 'open':
                    self.done.put((job[1], job[2], page))
            except Exception as e:                      # noqa: BLE001 - an odd reply must not end the thread: use the fallback
                log('%s failed: %r' % (job[0], e), xbmc.LOGWARNING)
                if job[0] == 'open':
                    self.done.put((job[1], job[2], None))
                elif job[0] == 'rest':
                    with self.lock:
                        self.rest = None if self.rest is job[1] else self.rest

    def _rest(self, page):
        groups = details.to_load(page)
        if groups:
            self.loader.load_seasons(page, groups[0])
        if len(groups) <= 1:
            with self.lock:
                self.rest = None if self.rest is page else self.rest

    def stop(self):
        self.stopping = True
        self.wake.set()
        self.loader.tmdb.close()


class ShowWindow(xbmcgui.WindowXML):
    """The seasons + episodes page. Kodi empties the lists whenever the window is left (also for playback), so onInit fills them
    again and puts the focus back where it was."""

    def __new__(cls, *args, **kwargs):
        return super().__new__(cls, XML, xbmc.getSkinDir(), 'Default', '1080i')

    def __init__(self, page, worker):
        super().__init__()
        self.page, self.worker = page, worker
        self.items = {}                                     # season number -> list items
        self.seasons = details.season_items(page)
        self.season_pos, self.episode_pos, self.focus = 0, 0, SEASONS
        self.asked = time.time()
        self.shown, self.moved_at, self.closed, self.ready, self.opened = None, 0.0, False, False, False
        self.played_at = 0.0
        self.db, self.db_stamp, self.db_checked = watched_db(), None, 0.0
        self.watched, self.started = set(), {}
        self.covered = 0.0                                  # when last seen covered (playback); 0 once onInit has run again

    def onInit(self):
        self.ready = False
        self.shown = None
        self.setProperty('tvshowtitle', self.page['title'])
        self.season_lis = [list_item(s) for s in self.seasons]
        self.db_stamp = None
        self.check_watched()
        seasons = self.getControl(SEASONS)
        seasons.reset()
        seasons.addItems(self.season_lis)
        seasons.selectItem(self.season_pos)
        self.fill(self.season_pos, self.episode_pos)
        self.setFocusId(EPISODES if self.focus == EPISODES and self.shown is not None else SEASONS)
        self.ready = self.opened = True
        self.covered = 0.0
        HOME.clearProperty('Lumen.Busy')

    def fill(self, pos, select=0):
        """Show a season's episodes; False while they are still loading."""
        n = self.seasons[pos]['season']
        if n not in self.items:
            eps = details.episode_items(self.page, n)
            if eps is None:
                self.setProperty('loading', '1')
                if self.worker.rest is None and time.time() - self.asked > 3:     # its request failed: ask again
                    self.asked = time.time()
                    self.worker.load_rest(self.page)
                return False
            self.items[n] = [list_item(e) for e in eps]
            self.mark(n)
        row = self.getControl(EPISODES)
        row.reset()
        row.addItems(self.items[n])
        if select:
            row.selectItem(select)
        self.clearProperty('loading')
        self.shown = pos
        return True

    def check_watched(self):
        """Read POV's watched episodes when its database changed (something was watched or marked) and update the ticks."""
        self.db_checked = time.time()
        try:
            stamp = os.stat(self.db).st_mtime_ns
        except OSError:
            return
        if stamp != self.db_stamp:
            self.db_stamp = stamp
            self.watched, self.started = details.read_watched(self.db, self.page['id'])
            for n in {s['season'] for s in self.seasons}:
                self.mark(n)

    def mark(self, n):
        for li, d in zip(self.items.get(n, []), details.episode_items(self.page, n) or []):
            key = (n, d['episode'])
            set_watched(li, int(key in self.watched), 0 if key in self.watched else self.started.get(key, 0))
        for li, s in zip(self.season_lis, self.seasons):
            if s['season'] == n:
                seen, left = details.season_watched(self.page, n, self.watched)
                set_watched(li, int(seen > 0 and not left), props={'watchedepisodes': str(seen), 'unwatchedepisodes': str(left)})

    def tick(self):
        """Called ten times a second by the service while the page is in front."""
        if not self.ready or self.closed or time.time() - self.covered < 2:
            return                                          # back from playback: empty lists and the default focus until onInit
        try:
            pos = self.getControl(SEASONS).getSelectedPosition()
            focus = self.getFocusId()
            if focus == SEASONS:
                self.focus = SEASONS
            elif self.shown is not None and focus == EPISODES:
                self.focus, self.episode_pos = EPISODES, max(0, self.getControl(EPISODES).getSelectedPosition())
        except RuntimeError:                                # the window is just being left
            return
        now = time.time()
        if pos >= 0 and pos != self.season_pos:
            self.season_pos, self.episode_pos, self.moved_at = pos, 0, now
        if self.season_pos != self.shown and now - self.moved_at >= SETTLE:
            self.fill(self.season_pos)
        if now - self.db_checked >= 1:
            self.check_watched()

    def menu(self, on_episodes):
        """The context menu: what POV's own pages offer most - mark as watched - and the info page. Own thread: it waits for the pick."""
        if on_episodes:
            d, li = self.episode()
        else:
            d, li = self.seasons[self.season_pos], self.season_lis[self.season_pos]
        if d is None:
            return
        n, seen = d['season'], bool(li.getVideoInfoTag().getPlayCount())
        choices = [('Information', None)]
        if n:                                               # POV can't mark specials
            choices.insert(0, ('Mark as unwatched' if seen else 'Mark as watched', 'mark_as_unwatched' if seen else 'mark_as_watched'))

        def ask():
            pick = xbmcgui.Dialog().contextmenu([c[0] for c in choices])
            if pick < 0:
                return
            action = choices[pick][1]
            if action is None:
                xbmcgui.Dialog().info(li)
                return
            params = {'mode': 'mark_episode' if on_episodes else 'mark_season', 'action': action, 'title': self.page['title'],
                      'tmdb_id': self.page['id'], 'tvdb_id': self.page['tvdb'] or '0', 'season': n}
            if on_episodes:
                params['episode'] = d['episode']
            xbmc.executebuiltin('RunPlugin(plugin://plugin.video.pov/?%s)' % urlencode(params))
        threading.Thread(target=ask, daemon=True).start()

    def episode(self):
        n = self.seasons[self.season_pos]['season']
        pos = self.getControl(EPISODES).getSelectedPosition()
        if self.shown != self.season_pos or not 0 <= pos < len(self.items.get(n, [])):
            return None, None
        self.focus, self.episode_pos = EPISODES, pos
        return details.episode_items(self.page, n)[pos], self.items[n][pos]

    def play(self):
        d, _ = self.episode()
        if d is None:
            return
        if HOME.getProperty('Lumen.Busy'):                  # something is starting already: same rule as List_Core
            HOME.setProperty('Lumen.BusyNudge', '1')
            return
        # a press can reach us late, when the lock is gone again because POV's screen is up: it belongs to the first one
        if time.time() - self.played_at < 3 or visible('System.HasActiveModalDialog') or not visible('Window.IsActive(%s)' % XML):
            return
        self.played_at = time.time()
        log('play S%d E%d' % (d['season'], d['episode']))
        HOME.setProperty('Lumen.BusyTitle', d['tvshowtitle'])
        HOME.setProperty('Lumen.BusySub', 'S%d E%d' % (d['season'], d['episode']))
        HOME.setProperty('Lumen.Busy', 'play')
        xbmc.executebuiltin('RunPlugin(%s)' % (POV % (self.page['id'], d['season'], d['episode'])))

    def onClick(self, control_id):
        if control_id == EPISODES:
            self.play()
        elif control_id == SEASONS and self.shown == self.season_pos and self.items.get(self.seasons[self.shown]['season']):
            self.setFocusId(EPISODES)

    def onAction(self, action):
        act, focus = action.getId(), self.getFocusId()
        if act == ACTION_PREVIOUS_MENU:                     # Esc leaves at once; Back is in the XML (episodes, seasons, search)
            self.closed = True
            self.close()
        elif act == ACTION_CONTEXT_MENU and focus in (SEASONS, EPISODES):
            self.menu(focus == EPISODES)
        elif act == ACTION_SHOW_INFO and focus == EPISODES:
            _, li = self.episode()
            if li:
                show_info(li)
        elif act in PLAY_KEYS and focus == EPISODES:
            self.play()


class Pages:
    """What the service's loop drives: tick() on every pass."""

    def __init__(self, key):
        self.worker = Worker(key)
        self.worker.start()
        self.window = None
        self.waiting = None
        self.origin = ''
        self.ready = None                                   # a loaded page that waits for Kodi to finish with the list under it
        self.away_since = None

    def tick(self):
        """True while a show page is open (or playing from it): the service then stays alive."""
        want = HOME.getProperty('Lumen.S.Open')
        if want:
            HOME.setProperty('Lumen.S.Opening', '1')            # before clearing Open: the busy timer watches both
            HOME.clearProperty('Lumen.S.Open')
            self.origin, self.ready = HOME.getProperty('Lumen.S.OpenFor'), None
            HOME.clearProperty('Lumen.S.OpenFor')
            kind, _, tmdb_id = want.partition(':')
            if kind in core.KINDS and tmdb_id.isdigit():
                self.waiting = (kind, tmdb_id)
                self.worker.open(kind, tmdb_id)
            else:
                HOME.clearProperty('Lumen.S.Opening')
        while True:
            try:
                kind, tmdb_id, page = self.worker.done.get_nowait()
            except queue.Empty:
                break
            if (kind, tmdb_id) == self.waiting:
                self.waiting, self.ready = None, (kind, tmdb_id, page, time.time())
        # Kodi refuses a new window while the list under it reloads (lumen_pov.py ended its folder request)
        if self.ready and not (self.origin and time.time() - self.ready[3] < 4 and visible('Window.IsVisible(busydialog) | Container.IsUpdating')):
            (kind, tmdb_id, page, _), self.ready = self.ready, None
            # Back or Home meanwhile: don't pull the user into a page they left
            if visible(ORIGINS.get(self.origin, ORIGINS[''])) and HOME.getProperty('Lumen.Busy'):
                self.open(kind, tmdb_id, page)
            else:
                log('%s %s not opened: the list was left' % (kind, tmdb_id))
            HOME.clearProperty('Lumen.S.Opening')
        return self.watch_window()

    def open(self, kind, tmdb_id, page):
        if page is None or (kind == 'tv' and not page['seasons']):
            log('%s %s: using the old page instead' % (kind, tmdb_id), xbmc.LOGWARNING)
            if self.origin == 'videos':
                xbmc.executebuiltin('Container.Update(%s)' % (POV_SEASONS % tmdb_id))
            elif kind == 'movie':
                HOME.setProperty('Lumen.S.OpenInfo', tmdb_id)    # hidden list 508 + the openinfo timer
            else:
                xbmc.executebuiltin('ActivateWindow(Videos,"%sinfo=seasons&tmdb_type=tv&tmdb_id=%s",return)' % (details.HELPER, tmdb_id))
        elif kind == 'movie':
            show_info(list_item(page))
        else:
            self.window = ShowWindow(page, self.worker)
            self.away_since = None
            HOME.setProperty('Lumen.Show.From', self.origin)
            HOME.setProperty('Lumen.Show.Open', '1')
            self.window.show()
            self.worker.load_rest(page)

    def watch_window(self):
        w = self.window
        if w is None:
            return False
        if not HOME.getProperty('Lumen.Show.Open'):         # Home opened (Home.xml clears it)
            self.drop()
            return False
        if visible('Window.IsVisible(%s)' % XML):
            self.away_since = None
            w.tick()
            return True
        # closed: search (or the list) is back. Left another way (Home): gone from Kodi's history. Otherwise it is only covered, by playback.
        if ((w.closed or w.opened) and visible(ORIGINS.get(HOME.getProperty('Lumen.Show.From'), ORIGINS['']))) or visible('Window.IsActive(home)'):
            self.away_since = self.away_since or time.time()
            if time.time() - self.away_since > 0.5:
                self.drop()
                return False
        else:
            self.away_since = None
            w.covered = time.time()
        return True

    def drop(self):
        self.window = self.away_since = None
        self.worker.load_rest(None)
        HOME.clearProperty('Lumen.Show.Open')

    def stop(self):
        self.worker.stop()
        if self.window is not None:
            if visible('Window.IsVisible(%s)' % XML):
                self.window.close()
            self.drop()
        for name in ('Lumen.S.Open', 'Lumen.S.OpenFor', 'Lumen.S.Opening'):
            HOME.clearProperty(name)
