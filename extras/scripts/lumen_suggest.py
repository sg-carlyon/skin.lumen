"""Lumen search suggestions: the Kodi side, run inside the search service (lumen_search.py).

Writes up to 6 chips for the typed text into Home window properties, shown under the search box:
    Lumen.C.<n>.Label  (n = 1..6), Lumen.C.Count (written last), Lumen.C.Query
Picking a chip sets Lumen.C.Pick; the service puts that title in the search box, which then searches as usual.

Files in addon_data/skin.lumen/:
    suggest_movie.txt, suggest_tv.txt   the most popular Latin-script titles from TMDb's daily exports, rebuilt weekly
    suggest_lang2.json                  each title's original language ('-' = horror); only English-language titles
                                        become chips. (suggest_lang.json, before horror was left out, is no longer read.)
"""
import io
import json
import os
import threading
import time
import urllib.request

import xbmc
import xbmcgui
import xbmcvfs

import lumen_search_core as core
import lumen_suggest_core as sc

FOLDER = xbmcvfs.translatePath('special://profile/addon_data/skin.lumen/')
LANG_FILE = os.path.join(FOLDER, 'suggest_lang2.json')
COUNT = 6
P = 'Lumen.C.'
HOME = xbmcgui.Window(10000)
LOOKUPS_PER_SECOND = 8      # TMDb allows ~40/s; stay well under it
PREFILL = 1500              # most popular titles of each kind to check in the background while the service is idle


def log(msg, level=xbmc.LOGINFO):
    xbmc.log('[lumen_suggest] %s' % msg, level)


def index_path(kind):
    return os.path.join(FOLDER, 'suggest_%s.txt' % kind)


def read_text(path):
    try:
        with open(path, encoding='utf-8') as f:
            return f.read()
    except OSError:
        return ''


def write_text(path, text):
    os.makedirs(FOLDER, exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text)
    os.replace(tmp, path)        # never leave a half-written file behind


class Suggester(threading.Thread):
    """Loads (and weekly rebuilds) the indexes, then looks up unknown languages: chip candidates first,
    then the most popular titles in the background, at most LOOKUPS_PER_SECOND."""

    def __init__(self, api_key, monitor):
        super().__init__(daemon=True)
        self.monitor = monitor
        self.tmdb = core.TMDb(api_key)              # its own connection, so searches never queue behind it
        self.langs = sc.LangCache.loads(read_text(LANG_FILE))
        self.index = {}
        self.wanted = []                            # (kind, id) for the chips on screen now
        self.changed = threading.Event()            # set when a language arrives or an index loads
        self.stopping = False
        self._lock = threading.Lock()
        self._prefill = []
        self._saved_at = time.time()

    # --- called from the service's main loop -------------------------------------------------------------
    def labels(self, kind, typed):
        idx = self.index.get(kind)
        if not idx:
            return []
        labels, unknown = sc.chips(idx.lookup(typed), kind, self.langs, typed, COUNT)
        with self._lock:
            self.wanted = [(kind, i) for i in unknown[:12]]
        return labels

    def learn(self, results):
        self.langs.learn(results)

    def stop(self):
        self.stopping = True
        self.tmdb.close()
        self.save()

    # --- thread -------------------------------------------------------------------------------------------
    def run(self):
        for kind in core.KINDS:
            if self.stopping:
                return
            self.load(kind)
        self.changed.set()
        self._prefill = [(kind, i) for kind in core.KINDS if kind in self.index
                         for i in self.index[kind].ids[:PREFILL] if self.langs.get(kind, i) is None]
        while not self.stopping and not self.monitor.abortRequested():
            job = self.next_job()
            if job is None:
                if self.monitor.waitForAbort(0.25):
                    break
                continue
            kind, tmdb_id = job
            if self.langs.get(kind, tmdb_id) is None:
                try:
                    self.langs.put(kind, tmdb_id, self.tmdb.original_language(kind, tmdb_id))
                    self.changed.set()
                except core.TMDbError as e:
                    if '401' in str(e) or '429' in str(e):
                        log('language lookups paused: %s' % e, xbmc.LOGWARNING)
                        if self.monitor.waitForAbort(30):
                            break
                    elif 'http 404' in str(e):
                        self.langs.put(kind, tmdb_id, '?')      # deleted from TMDb: don't ask again
                if self.monitor.waitForAbort(1.0 / LOOKUPS_PER_SECOND):
                    break
            if time.time() - self._saved_at > 60:
                self.save()

    def next_job(self):
        with self._lock:
            while self.wanted:
                job = self.wanted.pop(0)
                if self.langs.get(*job) is None:
                    return job
        while self._prefill:
            job = self._prefill.pop(0)
            if self.langs.get(*job) is None:
                return job
        return None

    def load(self, kind):
        day, entries = sc.load_index(read_text(index_path(kind)))
        if entries:
            self.index[kind] = sc.SuggestIndex(entries)
            self.changed.set()
        if sc.index_is_fresh(day):
            return
        entries = self.download(kind) or entries
        if entries:
            self.index[kind] = sc.SuggestIndex(entries)
            self.changed.set()

    def download(self, kind):
        for url in sc.export_urls(kind):
            if self.stopping:
                return None
            t0 = time.time()
            try:
                req = urllib.request.Request(url, headers={'User-Agent': 'Kodi skin.lumen'})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    entries = sc.read_export(resp, kind)
            except Exception as e:                    # not published yet, offline, a broken file...
                log('%s: %s' % (url.rsplit('/', 1)[-1], e.__class__.__name__), xbmc.LOGDEBUG)
                continue
            if len(entries) < 1000:                   # a truncated file: keep the old index
                continue
            buf = io.StringIO()
            sc.save_index(entries, buf, sc.today())
            write_text(index_path(kind), buf.getvalue())
            log('%s index rebuilt: %d titles in %.1fs' % (kind, len(entries), time.time() - t0))
            return entries
        return None

    def save(self):
        self._saved_at = time.time()
        if not self.langs.dirty:
            return
        try:
            write_text(LANG_FILE, self.langs.dumps())
        except OSError as e:
            log('could not save languages: %s' % e, xbmc.LOGWARNING)


class ChipPublisher:
    def __init__(self):
        self.count = 0
        self.shown = None

    def show(self, typed, labels):
        if self.shown == (typed, labels):
            return
        HOME.setProperty(P + 'Count', '0')
        for n, label in enumerate(labels, 1):
            HOME.setProperty('%s%d.Label' % (P, n), label)
        for n in range(len(labels) + 1, self.count + 1):
            HOME.clearProperty('%s%d.Label' % (P, n))
        self.count = len(labels)
        HOME.setProperty(P + 'Query', typed)
        HOME.setProperty(P + 'Count', str(self.count))
        self.shown = (typed, labels)

    def clear(self):
        if self.shown is None and not self.count:
            return
        self.show('', [])
        HOME.clearProperty(P + 'Query')
        self.shown = None


def take_pick():
    """The chip just picked (Lumen.C.Pick, set by the chip's onclick), or ''. It is only taken once focus is
    back in the search box (the chip's second onclick), because the text goes to the focused control."""
    pick = HOME.getProperty(P + 'Pick')
    if not pick or not xbmc.getCondVisibility('Control.HasFocus(3000)'):
        return ''
    HOME.clearProperty(P + 'Pick')
    return pick


def put_in_search_box(text):
    """Type the title into the focused search box, as a remote app would (JSON-RPC Input.SendText).
    Don't use the edit control's Python object from this long-running script: on Kodi 21 setText() did
    nothing here and getText() crashed Kodi (2026-12-19)."""
    reply = xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'Input.SendText',
                                            'params': {'text': text, 'done': False}}))
    if '"OK"' not in reply:
        log('could not set the search box: %s' % reply[:200], xbmc.LOGWARNING)
        return False
    return True
