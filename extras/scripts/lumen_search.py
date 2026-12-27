"""Lumen search service: results as you type, without starting an add-on for every letter.

Started by the search screen (Custom_1105_Search.xml onload):
    RunScript(special://skin/extras/scripts/lumen_search.py)
Only one copy runs. It watches the search box, waits for a 0.15 s pause, asks TMDb directly over one
kept-open connection and writes the ranked results into Home window properties that Lumen's results
row (Lumen_Search_Results_Row) shows:
    Lumen.S.<n>.Id / Type / Title / Year / Genre / Rating / Plot / Poster / Fanart   (n = 1..20)
    Lumen.S.Count, Lumen.S.Query, Lumen.S.Kind     - written last, so a half-written set never shows
    Lumen.S.Busy                                   - a search for the box's text is in flight
    Lumen.S.Error                                  - "key" (TMDb rejected the key), "net" (no answer)
It also runs the suggestion chips under the search box (lumen_suggest.py: Lumen.C.* properties), and
Recently searched (2026-12-26), so the search screen starts no add-on per pick:
    Lumen.R.<n>.Id / Type / Title / ... , Lumen.R.Count  - the current kind's recent picks (recent_search.json)
    Lumen.S.Picked = <type>:<id>   (set by a result's onclick) - put that title first in Recently searched
    Lumen.S.Cmd = clear:<movie|tv> ("Clear recent searches")
    Lumen.S.Open = <type>:<id>     - open that title's page (lumen_pages.py); a title highlighted for a moment is loaded ahead
    Lumen.S.ClearBox (set when the screen opens from Home) - empty the box, ready to type
    Lumen.S.FocusFirst             - after a chip pick: the first result takes focus when it shows (Timers.xml)
Home's Movies / TV shows tiles start it too: shows picked in POV's lists open the same page (lumen_pov.py).
It stays warm for 30 minutes after the search screen or a POV list was last used, then exits and clears its properties.

The TMDb v3 API key is the user's own, in Skin.String(Lumen.TMDbKey). Without one this script exits at once
and the screen keeps using TMDb Helper's results row.
"""
import json
import os
import queue
import sys
import threading
import time
import uuid

import xbmc
import xbmcgui
import xbmcvfs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lumen_pages  # noqa: E402
import lumen_search_core as core  # noqa: E402
import lumen_suggest as suggest  # noqa: E402

MAX_ITEMS = 20
POLL = 0.1
LINGER = 1800           # seconds to stay warm after leaving search (a fresh start costs ~1 s of Python start-up)
HEARTBEAT_STALE = 2.0   # another copy is alive if its heartbeat is newer than this
HOME = xbmcgui.Window(10000)
P = 'Lumen.S.'
R = 'Lumen.R.'
DWELL = 0.25            # a title highlighted this long gets its page loaded ahead
RECENT_DIR = 'special://profile/addon_data/skin.lumen/'
RECENT_FILE = RECENT_DIR + 'recent_search.json'


def log(msg, level=xbmc.LOGINFO):
    xbmc.log('[lumen_search] %s' % msg, level)


def other_copy_alive():
    try:
        return time.time() - float(HOME.getProperty(P + 'Heartbeat') or 0) < HEARTBEAT_STALE
    except ValueError:
        return False


def current_kind():
    path = HOME.getProperty('TMDbHelper.UserDiscover.FolderPath')
    return 'movie' if 'tmdb_type=movie' in path else 'tv'    # same rule as the skin's Lumen_Recent_Kind


FIELDS = ('Id', 'Type', 'Title', 'Year', 'Genre', 'Rating', 'Plot', 'Poster', 'Fanart')


class Publisher:
    def __init__(self, prefix=P, meta=True):
        self.prefix, self.meta = prefix, meta
        self.count = 0
        self.shown = None
        self.written = {}
        self.results = []

    def show(self, kind, query, results):
        if self.shown == (kind, query, id(results)):     # the cache's own list: same object = same results
            return
        shown = (kind, query, id(results))
        t0 = time.time()
        results = results[:MAX_ITEMS]
        # no hiding the row first: a Count change makes Kodi rebuild it, and the writes take ~0.02 s
        writes = 0
        for n, it in enumerate(results, 1):
            pre = '%s%d.' % (self.prefix, n)
            values = (it['id'], it['type'], it['title'], it['year'], core.genre_names(it['genre_ids']),
                      it['rating'], it['plot'], it['poster'], it['fanart'])
            for f, v in zip(FIELDS, values):
                if self.written.get(pre + f) != v:      # each write takes Kodi's GUI lock: skip unchanged ones
                    HOME.setProperty(pre + f, v)
                    self.written[pre + f] = v
                    writes += 1
        old_count, self.count = self.count, len(results)
        self.results = results
        pre = self.prefix
        if self.count != old_count:
            HOME.setProperty(pre + 'Count', str(self.count))   # before clearing, so emptied items are hidden first
        for n in range(len(results) + 1, old_count + 1):
            for f in FIELDS:
                HOME.clearProperty('%s%d.%s' % (pre, n, f))
                self.written.pop('%s%d.%s' % (pre, n, f), None)
        if query:
            log('%s %r shown: %d results, %d writes in %.2fs' % (kind, query, self.count, writes, time.time() - t0))
        if self.meta:
            HOME.setProperty(pre + 'Kind', kind)
            HOME.setProperty(pre + 'Query', query)
        if HOME.getProperty(pre + 'Count') != str(self.count):
            HOME.setProperty(pre + 'Count', str(self.count))
        self.shown = shown

    def clear(self):
        if self.shown is None and not self.count:
            return
        self.show('', '', [])
        if self.meta:
            HOME.clearProperty(self.prefix + 'Query')
        self.shown = None


def load_recents():
    try:
        with xbmcvfs.File(RECENT_FILE) as f:
            return core.Recents(json.loads(f.read() or '[]'))
    except Exception as e:                              # noqa: BLE001 - a broken file just starts the list again
        log('recent_search.json unreadable (%s): starting empty' % e, xbmc.LOGWARNING)
        return core.Recents()


def save_recents(recents):
    try:
        if not xbmcvfs.exists(RECENT_DIR):
            xbmcvfs.mkdirs(RECENT_DIR)
        with xbmcvfs.File(RECENT_FILE, 'w') as f:
            f.write(recents.to_json())
    except Exception as e:                              # noqa: BLE001
        log('could not save recent_search.json: %s' % e, xbmc.LOGWARNING)


class Backfill(threading.Thread):
    """Looks up titles Recently searched only knows by id (picked before it kept artwork, or not in the results
    any more), one at a time on its own connection so searches never wait for it."""

    def __init__(self, key):
        super().__init__(daemon=True)
        self.tmdb = core.TMDb(key)
        self.jobs, self.done = queue.Queue(), queue.Queue()
        self.asked = set()
        self.stopping = False

    def want(self, pairs):
        for p in pairs:
            if p not in self.asked:
                self.asked.add(p)
                self.jobs.put(p)

    def run(self):
        while not self.stopping:
            try:
                kind, tmdb_id = self.jobs.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self.done.put(self.tmdb.details(kind, tmdb_id))
            except core.TMDbError as e:
                log('recent %s %s: no details (%s)' % (kind, tmdb_id, e), xbmc.LOGWARNING)

    def stop(self):
        self.stopping = True
        self.tmdb.close()


class Searcher(threading.Thread):
    """Runs TMDb requests one at a time; only the newest waiting request is kept."""

    def __init__(self, tmdb, cache, on_done):
        super().__init__(daemon=True)
        self.tmdb, self.cache, self.on_done = tmdb, cache, on_done
        self.jobs = queue.Queue()
        self.stopping = False
        self.learn = None                # called with every fresh result list (the chips learn languages from it)

    def submit(self, kind, query):
        while True:                      # drop older waiting requests: only the latest matters
            try:
                self.jobs.get_nowait()
            except queue.Empty:
                break
        self.jobs.put((kind, query))

    def run(self):
        while not self.stopping:
            try:
                kind, query = self.jobs.get(timeout=0.5)
            except queue.Empty:
                continue
            if self.cache.get(kind, query) is not None:
                self.on_done(kind, query, None)
                continue
            t0 = time.time()
            try:
                found = self.tmdb.search(kind, query)
                if self.learn:
                    self.learn(found)
                results = [it for it in core.rank(query, found) if core.wanted(it)]   # no horror
                self.cache.put(kind, query, results)          # errors are never cached
                log('%s %r: %d results from TMDb in %.2fs' % (kind, query, len(results), time.time() - t0))
                self.on_done(kind, query, None)
            except core.TMDbError as e:
                log('%s %r failed: %s' % (kind, query, e), xbmc.LOGWARNING)
                self.on_done(kind, query, 'key' if '401' in str(e) else 'net')

    def stop(self):
        self.stopping = True
        self.tmdb.close()


def take(name):
    """Read a one-shot property the skin set, and clear it."""
    value = HOME.getProperty(P + name)
    if value:
        HOME.clearProperty(P + name)
    return value


def main():
    key = xbmc.getInfoLabel('Skin.String(Lumen.TMDbKey)').strip()
    if not key:
        return
    if other_copy_alive():
        return
    me = uuid.uuid4().hex
    monitor = xbmc.Monitor()
    cache = core.ResultCache()
    publisher = Publisher()
    recent_pub = Publisher(prefix=R, meta=False)
    recents = load_recents()
    debounce = core.Debouncer(0.15)
    state = {'error': None, 'done': threading.Event()}

    def on_done(kind, query, error):
        state['error'] = error
        state['done'].set()

    def find(kind, tmdb_id):
        for it in publisher.results + recent_pub.results:
            if it['type'] == kind and it['id'] == tmdb_id:
                return it
        return None

    searcher = Searcher(core.TMDb(key), cache, on_done)
    suggester = suggest.Suggester(key, monitor)
    searcher.learn = suggester.learn
    backfill = Backfill(key)
    pages = lumen_pages.Pages(key)
    chips = suggest.ChipPublisher()
    chip_key = None
    left_at = None
    key_checked = time.time()
    recent_version, recent_shown = 0, None
    clear_box_since = None
    dwell_id, dwell_since = None, 0.0
    try:
        # Owner is only claimed here, inside try/finally: the search screen starts the service only while Owner is
        # empty, so a copy that failed half-way must never leave it set.
        HOME.setProperty(P + 'Owner', me)
        HOME.setProperty(P + 'Heartbeat', '%.2f' % time.time())
        HOME.clearProperty(P + 'Error')
        searcher.start()
        suggester.start()
        backfill.start()
        backfill.want(recents.missing())
        log('started')
        while not monitor.waitForAbort(POLL):
            if HOME.getProperty(P + 'Owner') != me:        # a newer copy took over (e.g. after ReloadSkin)
                break
            HOME.setProperty(P + 'Heartbeat', '%.2f' % time.time())
            # --- Recently searched: before the visibility check, since a pick's click usually leaves the screen
            changed = False
            picked = take('Picked')
            if picked:
                kind, _, tmdb_id = picked.partition(':')
                item = find(kind, tmdb_id) or {'type': kind, 'id': tmdb_id}
                if recents.add(item):
                    changed = True
                    if not item.get('title'):
                        backfill.want([(kind, tmdb_id)])
            cmd = take('Cmd')
            if cmd.startswith('clear:'):
                recents.clear(cmd[len('clear:'):] or None)
                changed = True
            while True:
                try:
                    changed = recents.update(backfill.done.get_nowait()) or changed
                except queue.Empty:
                    break
            if changed:
                save_recents(recents)
                recent_version += 1
            page_open = pages.tick()
            if not xbmc.getCondVisibility('Window.IsVisible(1105)'):
                pov_list = (not page_open and xbmc.getCondVisibility('Window.IsActive(videos)')
                            and xbmc.getInfoLabel('Container.FolderPath').startswith('plugin://plugin.video.pov/'))
                # a show page or a POV list keeps the service alive
                left_at = time.time() if page_open or pov_list else left_at or time.time()
                debounce.reset()
                here = xbmc.getInfoLabel('ListItem.UniqueID(tmdb)') if pov_list and xbmc.getCondVisibility(
                    'String.IsEqual(ListItem.DBType,tvshow) + !Container.IsUpdating') else None
                if here != dwell_id:                               # a show highlighted for a moment: load its page now
                    dwell_id, dwell_since = here, time.time()
                elif here and dwell_since and time.time() - dwell_since >= DWELL and here.isdigit():
                    dwell_since = 0.0
                    pages.worker.prefetch('tv', here)
                HOME.clearProperty('Lumen.C.Pick')                 # a pick never carries over to the next visit
                if time.time() - left_at > LINGER:
                    break
                continue
            left_at = None
            now = time.time()
            if now - key_checked > 2:                    # key changed or removed (checked now and then: each read costs)
                key_checked = now
                if xbmc.getInfoLabel('Skin.String(Lumen.TMDbKey)').strip() != key:
                    break
            kind = current_kind()
            if (kind, recent_version) != recent_shown:     # Movies / TV switch, or the list changed
                recent_pub.shown = None
                recent_pub.show(kind, '', [i for i in recents.of_kind(kind) if i['title'] and core.wanted(i)])
                recent_shown = (kind, recent_version)
            # --- opened from Home: empty the box, ready to type (Custom_1105_Search.xml sets Lumen.S.ClearBox)
            if HOME.getProperty(P + 'ClearBox'):
                clear_box_since = clear_box_since or now
                if xbmc.getCondVisibility('Control.HasFocus(3000)'):
                    if xbmc.getInfoLabel('Control.GetLabel(3000).index(1)'):
                        suggest.put_in_search_box('')
                    HOME.clearProperty(P + 'ClearBox')
                    clear_box_since = None
                elif now - clear_box_since > 2:          # focus went elsewhere: leave the text alone
                    HOME.clearProperty(P + 'ClearBox')
                    clear_box_since = None
            pick = suggest.take_pick()
            if pick:                                      # a chip was picked: it becomes the search text,
                if suggest.put_in_search_box(pick):       # and its first result takes focus once it shows
                    HOME.setProperty(P + 'FocusFirst', '1')
                continue
            # --- a title highlighted for a moment: load its page now, so Select opens it at once
            focus = xbmc.getInfoLabel('System.CurrentControlID')
            if focus in ('501', '509'):
                item = 'Container(%s).ListItem.Property(tmdb_%%s)' % focus
                here = (xbmc.getInfoLabel(item % 'type'), xbmc.getInfoLabel(item % 'id'))
                if here != dwell_id:
                    dwell_id, dwell_since = here, now
                elif dwell_since and now - dwell_since >= DWELL and here[0] in core.KINDS and here[1].isdigit():
                    dwell_since = 0.0                      # once per stop
                    pages.worker.prefetch(*here)
            else:
                dwell_id = None
            text = xbmc.getInfoLabel('Control.GetLabel(3000).index(1)').strip()
            if not text and xbmc.getCondVisibility('System.HasActiveModalDialog | System.HasVisibleModalDialog'):
                continue     # a dialog on top (a film's info page) hides the box from GetLabel: it isn't empty, keep the row
            if not text:
                publisher.clear()
                chips.clear()
                chip_key = None
                HOME.clearProperty(P + 'Busy')
                debounce.reset()
                continue
            if (kind, text) != chip_key or suggester.changed.is_set():   # local, so no waiting for a pause
                suggester.changed.clear()
                chips.show(text, suggester.labels(kind, text))
                chip_key = (kind, text)
            hit = cache.get(kind, text)
            if hit is not None:                           # typed or backspaced to something already searched
                fresh = publisher.shown != (kind, text, id(hit))
                publisher.show(kind, text, hit)
                if fresh and hit:                          # the top result is the likeliest pick: have its page ready
                    pages.worker.prefetch(kind, hit[0]['id'])
                HOME.clearProperty(P + 'Busy')
                debounce.update(kind + '\n' + text)
                continue
            if debounce.update(kind + '\n' + text):
                HOME.setProperty(P + 'Busy', '1')
                searcher.submit(kind, text)
            if state['done'].is_set():
                state['done'].clear()
                if state['error']:
                    HOME.setProperty(P + 'Error', state['error'])
                    HOME.clearProperty(P + 'Busy')
                    if state['error'] == 'key':
                        break
                else:
                    HOME.clearProperty(P + 'Error')
    finally:
        searcher.stop()
        suggester.stop()
        backfill.stop()
        pages.stop()
        if HOME.getProperty(P + 'Owner') == me:
            publisher.clear()
            recent_pub.clear()
            chips.clear()
            for name in ('Owner', 'Heartbeat', 'Busy', 'Kind', 'FocusFirst', 'ClearBox'):
                HOME.clearProperty(P + name)
        log('stopped')


if __name__ == '__main__':
    main()
