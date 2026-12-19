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
It also runs the suggestion chips under the search box (lumen_suggest.py: Lumen.C.* properties).
It stays warm for 10 minutes after the search screen closes, then exits and clears its properties.

The TMDb v3 API key is the user's own, in Skin.String(Lumen.TMDbKey). Without one this script exits at once
and the screen keeps using TMDb Helper's results row.
"""
import os
import queue
import sys
import threading
import time
import uuid

import xbmc
import xbmcgui

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lumen_search_core as core  # noqa: E402
import lumen_suggest as suggest  # noqa: E402

MAX_ITEMS = 20
POLL = 0.1
LINGER = 600            # seconds to stay warm after leaving search
HEARTBEAT_STALE = 2.0   # another copy is alive if its heartbeat is newer than this
HOME = xbmcgui.Window(10000)
P = 'Lumen.S.'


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
    def __init__(self):
        self.count = 0
        self.shown = None
        self.written = {}

    def show(self, kind, query, results):
        if self.shown == (kind, query, id(results)):     # the cache's own list: same object = same results
            return
        shown = (kind, query, id(results))
        t0 = time.time()
        results = results[:MAX_ITEMS]
        # no hiding the row first: a Count change makes Kodi rebuild it, and the writes take ~0.02 s
        writes = 0
        for n, it in enumerate(results, 1):
            pre = '%s%d.' % (P, n)
            values = (it['id'], it['type'], it['title'], it['year'], core.genre_names(it['genre_ids']),
                      it['rating'], it['plot'], it['poster'], it['fanart'])
            for f, v in zip(FIELDS, values):
                if self.written.get(pre + f) != v:      # each write takes Kodi's GUI lock: skip unchanged ones
                    HOME.setProperty(pre + f, v)
                    self.written[pre + f] = v
                    writes += 1
        old_count, self.count = self.count, len(results)
        if self.count != old_count:
            HOME.setProperty(P + 'Count', str(self.count))   # before clearing, so emptied items are hidden first
        for n in range(len(results) + 1, old_count + 1):
            for f in FIELDS:
                HOME.clearProperty('%s%d.%s' % (P, n, f))
                self.written.pop('%s%d.%s' % (P, n, f), None)
        if query:
            log('%s %r shown: %d results, %d writes in %.2fs' % (kind, query, self.count, writes, time.time() - t0))
        HOME.setProperty(P + 'Kind', kind)
        HOME.setProperty(P + 'Query', query)
        if HOME.getProperty(P + 'Count') != str(self.count):
            HOME.setProperty(P + 'Count', str(self.count))
        self.shown = shown

    def clear(self):
        if self.shown is None and not self.count:
            return
        self.show('', '', [])
        HOME.clearProperty(P + 'Query')
        self.shown = None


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
                results = core.rank(query, self.tmdb.search(kind, query))
                self.cache.put(kind, query, results)          # errors are never cached
                if self.learn:
                    self.learn(results)
                log('%s %r: %d results from TMDb in %.2fs' % (kind, query, len(results), time.time() - t0))
                self.on_done(kind, query, None)
            except core.TMDbError as e:
                log('%s %r failed: %s' % (kind, query, e), xbmc.LOGWARNING)
                self.on_done(kind, query, 'key' if '401' in str(e) else 'net')

    def stop(self):
        self.stopping = True
        self.tmdb.close()


def main():
    key = xbmc.getInfoLabel('Skin.String(Lumen.TMDbKey)').strip()
    if not key:
        return
    if other_copy_alive():
        return
    me = uuid.uuid4().hex
    HOME.setProperty(P + 'Owner', me)
    HOME.clearProperty(P + 'Error')
    monitor = xbmc.Monitor()
    cache = core.ResultCache()
    publisher = Publisher()
    debounce = core.Debouncer(0.15)
    state = {'error': None, 'done': threading.Event()}

    def on_done(kind, query, error):
        state['error'] = error
        state['done'].set()

    searcher = Searcher(core.TMDb(key), cache, on_done)
    suggester = suggest.Suggester(key, monitor)
    searcher.learn = suggester.learn
    chips = suggest.ChipPublisher()
    chip_key = None
    searcher.start()
    suggester.start()
    log('started')
    left_at = None
    key_checked = time.time()
    try:
        while not monitor.waitForAbort(POLL):
            if HOME.getProperty(P + 'Owner') != me:        # a newer copy took over (e.g. after ReloadSkin)
                break
            HOME.setProperty(P + 'Heartbeat', '%.2f' % time.time())
            if not xbmc.getCondVisibility('Window.IsVisible(1105)'):
                left_at = left_at or time.time()
                debounce.reset()
                HOME.clearProperty('Lumen.C.Pick')                 # a pick never carries over to the next visit
                if time.time() - left_at > LINGER:
                    break
                continue
            left_at = None
            if time.time() - key_checked > 2:            # key changed or removed (checked now and then: each read costs)
                key_checked = time.time()
                if xbmc.getInfoLabel('Skin.String(Lumen.TMDbKey)').strip() != key:
                    break
            pick = suggest.take_pick()
            if pick:                                      # a chip was picked: it becomes the search text
                suggest.put_in_search_box(pick)
                continue
            kind = current_kind()
            text = xbmc.getInfoLabel('Control.GetLabel(3000).index(1)').strip()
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
                publisher.show(kind, text, hit)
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
        if HOME.getProperty(P + 'Owner') == me:
            publisher.clear()
            chips.clear()
            for name in ('Owner', 'Heartbeat', 'Busy', 'Kind'):
                HOME.clearProperty(P + name)
        log('stopped')


if __name__ == '__main__':
    main()
