"""Lumen search suggestions - the parts that don't need Kodi (unit-tested in .github/tests).

YouTube-style suggestion chips under the search box, from the first letter, with no network wait:
  - TMDb publishes the id, original title and popularity of every film and TV show each day
    (files.tmdb.org/p/exports/movie_ids_MM_DD_YYYY.json.gz and tv_series_ids_..., no key needed).
  - build_index() keeps the most popular Latin-script titles of one kind (adult and video entries dropped),
    and SuggestIndex matches word prefixes against them in memory.
  - The files carry no language, so LangCache remembers each title's original language (from search results,
    or one TMDb lookup per title, saved to disk). Only English-language titles become chips.
"""
import gzip
import heapq
import io
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone

import lumen_search_core as core
from lumen_search_core import normalise

EXPORT_URL = 'https://files.tmdb.org/p/exports/%s_%s.json.gz'
EXPORT_NAMES = {'movie': ('movie_ids', 'original_title'), 'tv': ('tv_series_ids', 'original_name')}
KEEP = {'movie': 40000, 'tv': 20000}
LANGUAGE = 'en'

_POP = re.compile(r'"popularity":\s*([0-9.eE+-]+)')


def export_urls(kind, now=None):
    """Today's file (UTC) first, then yesterday's: today's is only ready from about 08:00 UTC."""
    now = now or datetime.now(timezone.utc)
    name = EXPORT_NAMES[kind][0]
    return [EXPORT_URL % (name, (now - timedelta(days=d)).strftime('%m_%d_%Y')) for d in (0, 1)]


def is_latin(title):
    """True if the title has letters and every letter is Latin script ('Amélie' yes, 'ドラえもん' no)."""
    letters = [c for c in title if c.isalpha()]
    if not letters:
        return False
    for c in letters:
        if c < '\u0250':                     # ASCII + Latin-1 + Latin Extended A/B
            continue
        if not unicodedata.name(c, '').startswith('LATIN'):
            return False
    return True


def build_index(lines, kind, keep=None):
    """Export lines (bytes or str, one JSON object each) -> [(id, title, popularity)], most popular first.
    Only json-parses lines that could make the cut, so a 1.3 M line file is quick even on the NUC."""
    keep = keep or KEEP[kind]
    title_key = EXPORT_NAMES[kind][1]
    heap = []                                # (popularity, id, title), smallest first
    for line in lines:
        if isinstance(line, bytes):
            line = line.decode('utf-8', 'replace')
        m = _POP.search(line)
        if not m:
            continue
        try:
            pop = float(m.group(1))
        except ValueError:
            continue
        if len(heap) >= keep and pop <= heap[0][0]:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get('adult') or r.get('video') or not r.get('id'):
            continue
        title = (r.get(title_key) or '').strip()
        if not is_latin(title):
            continue
        item = (pop, int(r['id']), title)
        if len(heap) < keep:
            heapq.heappush(heap, item)
        else:
            heapq.heapreplace(heap, item)
    return [(i, t, p) for p, i, t in sorted(heap, key=lambda x: (-x[0], x[1]))]


def read_export(fileobj, kind, keep=None):
    """A gzipped export (a file object, e.g. an HTTP response) -> build_index()."""
    with gzip.GzipFile(fileobj=fileobj) as gz:
        return build_index(io.BufferedReader(gz), kind, keep)


def save_index(entries, f, day):
    """Plain text: 'lumen-suggest <day>' then id<TAB>popularity<TAB>title per line."""
    f.write('lumen-suggest %s\n' % day)
    for i, t, p in entries:
        f.write('%d\t%.4f\t%s\n' % (i, p, t.replace('\t', ' ').replace('\n', ' ')))


def load_index(text):
    """-> (day, entries), or (None, []) if the text isn't an index file."""
    lines = text.split('\n')
    if not lines or not lines[0].startswith('lumen-suggest '):
        return None, []
    day = lines[0].split(' ', 1)[1].strip()
    entries = []
    for line in lines[1:]:
        parts = line.split('\t', 2)
        if len(parts) == 3:
            try:
                entries.append((int(parts[0]), parts[2], float(parts[1])))
            except ValueError:
                pass
    return day, entries


class SuggestIndex:
    """Word-prefix matching over one kind's titles, most popular first."""

    def __init__(self, entries):
        self.ids, self.titles, self.norm, self.words = [], [], [], []
        self.buckets = {}                    # first letter of any title word -> indices, popularity order
        for i, title, _pop in entries:
            n = normalise(title)
            if not n:
                continue
            k = len(self.ids)
            self.ids.append(i)
            self.titles.append(title)
            self.norm.append(n)
            words = n.split()
            self.words.append(words)
            for first in {w[0] for w in words}:
                self.buckets.setdefault(first, []).append(k)

    def __len__(self):
        return len(self.ids)

    def lookup(self, query, limit=24, scan=4000):
        """Titles for the typed text: the title starts with it first, then every typed word starts a title word.
        Popularity order within each group, one chip per distinct title. Returns [(id, title)]."""
        q = normalise(query)
        if not q:
            return []
        qwords = q.split()
        bucket = self.buckets.get(qwords[0][0], [])
        starts, words_match, seen = [], [], set()
        for k in bucket[:scan] if len(qwords[0]) == 1 else bucket:
            n = self.norm[k]
            if n in seen:
                continue
            bare = n[4:] if n.startswith('the ') else n
            if n.startswith(q) or bare.startswith(q):
                starts.append(k)
            elif all(any(w.startswith(qw) for w in self.words[k]) for qw in qwords):
                words_match.append(k)
            else:
                continue
            seen.add(n)
            if len(starts) >= limit:
                break
        return [(self.ids[k], self.titles[k]) for k in (starts + words_match)[:limit]]


class LangCache:
    """'movie:603' -> original language ('en', 'ja', ...). Filled from search results and lookups; kept on disk."""

    def __init__(self, data=None):
        self.d = dict(data or {})
        self.dirty = False

    @staticmethod
    def key(kind, tmdb_id):
        return '%s:%s' % (kind, tmdb_id)

    def get(self, kind, tmdb_id):
        return self.d.get(self.key(kind, tmdb_id))

    def put(self, kind, tmdb_id, lang):
        k = self.key(kind, tmdb_id)
        lang = lang or '?'
        if self.d.get(k) != lang:
            self.d[k] = lang
            self.dirty = True

    def learn(self, results):
        """Search results (lumen_search_core.convert dicts with 'lang') teach languages for free.
        Horror is stored as NOT_SHOWN, so it never becomes a chip."""
        for it in results:
            if not core.wanted(it):
                self.put(it['type'], it['id'], core.NOT_SHOWN)
            elif it.get('lang'):
                self.put(it['type'], it['id'], it['lang'])

    def dumps(self):
        self.dirty = False
        return json.dumps(dict(self.d), separators=(',', ':'))   # a copy: other threads may be adding

    @classmethod
    def loads(cls, text):
        try:
            data = json.loads(text or '{}')
            return cls(data if isinstance(data, dict) else {})
        except ValueError:
            return cls()


def chips(candidates, kind, langs, typed, count=6):
    """Pick the chips to show now and the titles whose language is still unknown.
    candidates: [(id, title)] from SuggestIndex.lookup. Returns (labels, unknown_ids)."""
    out, unknown, seen = [], [], {normalise(typed)}
    for tmdb_id, title in candidates:
        lang = langs.get(kind, tmdb_id)
        if lang is None:
            unknown.append(tmdb_id)
            continue
        n = normalise(title)
        if lang != LANGUAGE or n in seen:
            continue
        seen.add(n)
        out.append(title)
        if len(out) >= count:
            break
    return out, unknown


def index_is_fresh(day, now=None, max_age=timedelta(days=7)):
    """True if an index built on `day` (YYYY-MM-DD) is new enough to keep using. Popularity moves slowly,
    so a weekly refresh (~34 MB from files.tmdb.org) is plenty."""
    if not day:
        return False
    try:   # not datetime.strptime: in Kodi's Python its first call from a thread fails ('NoneType' object is not callable)
        y, m, d = (int(x) for x in day.split('-'))
        built = datetime(y, m, d, tzinfo=timezone.utc)
    except ValueError:
        return False
    now = now or datetime.now(timezone.utc)
    return now - built < max_age


def today(now=None):
    return (now or datetime.now(timezone.utc)).strftime('%Y-%m-%d')

