"""Lumen search service: results as you type, without starting an add-on for every letter.

Started by the search screen (Custom_1105_Search.xml onload):
    RunScript(special://skin/extras/scripts/lumen_search.py)
Only one copy runs. It watches the search box, waits for a 0.3 s pause, asks TMDb directly over one
kept-open connection and writes the ranked results into Home window properties that Lumen's results
row (Lumen_Search_Results_Row) shows:
    Lumen.S.<n>.Id / Type / Title / Year / Genre / Rating / Plot / Poster / Fanart   (n = 1..20)
    Lumen.S.Count, Lumen.S.Query, Lumen.S.Kind     - written last, so a half-written set never shows
    Lumen.S.Busy                                   - a search for the box's text is in flight
    Lumen.S.Error                                  - "key" (TMDb rejected the key), "net" (no answer)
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


class Publisher:
    def __init__(self):
        self.count = 0
        self.shown = None

    def show(self, kind, query, results):
        if self.shown == (kind, query, id(results)):
            return
        results = results[:MAX_ITEMS]
        HOME.setProperty(P + 'Count', '0')                 # hide the row while it is rewritten
        for n, it in enumerate(results, 1):
            pre = '%s%d.' % (P, n)
            HOME.setProperty(pre + 'Id', it['id'])
            HOME.setProperty(pre + 'Type', it['type'])
            HOME.setProperty(pre + 'Title', it['title'])
            HOME.setProperty(pre + 'Year', it['year'])
            HOME.setProperty(pre + 'Genre', core.genre_names(it['genre_ids']))
            HOME.setProperty(pre + 'Rating', it['rating'])
            HOME.setProperty(pre + 'Plot', it['plot'])
            HOME.setProperty(pre + 'Poster', it['poster'])
            HOME.setProperty(pre + 'Fanart', it['fanart'])
        for n in range(len(results) + 1, self.count + 1):
            for f in ('Id', 'Type', 'Title', 'Year', 'Genre', 'Rating', 'Plot', 'Poster', 'Fanart'):
                HOME.clearProperty('%s%d.%s' % (P, n, f))
        self.count = len(results)
        HOME.setProperty(P + 'Kind', kind)
        HOME.setProperty(P + 'Query', query)
        HOME.setProperty(P + 'Count', str(self.count))
        self.shown = (kind, query, id(results))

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
                log('%s %r: %d results in %.2fs' % (kind, query, len(results), time.time() - t0), xbmc.LOGDEBUG)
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
    debounce = core.Debouncer(0.3)
    state = {'error': None, 'done': threading.Event()}

    def on_done(kind, query, error):
        state['error'] = error
        state['done'].set()

    searcher = Searcher(core.TMDb(key), cache, on_done)
    searcher.start()
    log('started')
    left_at = None
    try:
        while not monitor.waitForAbort(POLL):
            if HOME.getProperty(P + 'Owner') != me:        # a newer copy took over (e.g. after ReloadSkin)
                break
            HOME.setProperty(P + 'Heartbeat', '%.2f' % time.time())
            if not xbmc.getCondVisibility('Window.IsVisible(1105)'):
                left_at = left_at or time.time()
                debounce.reset()
                if time.time() - left_at > LINGER:
                    break
                continue
            left_at = None
            if xbmc.getInfoLabel('Skin.String(Lumen.TMDbKey)').strip() != key:   # key changed or removed
                break
            kind = current_kind()
            text = xbmc.getInfoLabel('Control.GetLabel(3000).index(1)').strip()
            if not text:
                publisher.clear()
                HOME.clearProperty(P + 'Busy')
                debounce.reset()
                continue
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
        if HOME.getProperty(P + 'Owner') == me:
            publisher.clear()
            for name in ('Owner', 'Heartbeat', 'Busy', 'Kind'):
                HOME.clearProperty(P + name)
        log('stopped')


if __name__ == '__main__':
    main()
