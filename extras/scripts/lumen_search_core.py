"""Lumen search service - the parts that don't need Kodi (unit-tested in .github/tests).

TMDb client on one kept-open HTTPS connection, an in-memory results cache, ranking, and the
wait-for-a-pause logic. lumen_search.py wires these to the search screen.
"""
import http.client
import json
import math
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from urllib.parse import urlencode

API_HOST = 'api.themoviedb.org'
IMAGE_BASE = 'https://image.tmdb.org/t/p/'
KINDS = ('movie', 'tv')


def normalise(text):
    """Lower case, accents and punctuation stripped, single spaces: 'Amélie!' -> 'amelie'."""
    text = unicodedata.normalize('NFKD', text or '')
    text = ''.join(c for c in text if not unicodedata.combining(c)).lower().replace('&', ' and ')
    return ' '.join(re.sub(r'[^\w\s]', ' ', text).split())


class TMDbError(Exception):
    pass


class TMDb:
    """Minimal TMDb v3 client. One connection is kept open and reused (TLS set-up is the slow part)."""

    def __init__(self, api_key, language='en-US', timeout=6, conn_factory=None):
        self.api_key = api_key
        self.language = language
        self.timeout = timeout
        self._factory = conn_factory or (lambda: http.client.HTTPSConnection(API_HOST, timeout=self.timeout))
        self._conn = None
        self._lock = threading.Lock()

    def search(self, kind, query):
        if kind not in KINDS:
            raise ValueError(kind)
        params = {'api_key': self.api_key, 'query': query, 'include_adult': 'false',
                  'language': self.language, 'page': 1}
        data = self._get('/3/search/%s?%s' % (kind, urlencode(params)))
        return [convert(kind, r) for r in data.get('results') or [] if r.get('id')]

    def original_language(self, kind, tmdb_id):
        """One title's original language ('en', 'ja', ...), for the suggestion chips' English-only rule."""
        if kind not in KINDS:
            raise ValueError(kind)
        data = self._get('/3/%s/%d?%s' % (kind, int(tmdb_id), urlencode({'api_key': self.api_key})))
        return data.get('original_language') or ''

    def _get(self, path):
        with self._lock:
            for attempt in (1, 2):              # a kept-open connection may have been closed by the server
                try:
                    if self._conn is None:
                        self._conn = self._factory()
                    self._conn.request('GET', path, headers={'Accept': 'application/json',
                                                             'Connection': 'keep-alive'})
                    resp = self._conn.getresponse()
                    body = resp.read()
                except (OSError, http.client.HTTPException) as e:
                    self.close()
                    if attempt == 2:
                        raise TMDbError('network: %s' % e.__class__.__name__)
                    continue
                if resp.status == 401:
                    raise TMDbError('key rejected (401)')
                if resp.status == 429:
                    raise TMDbError('rate limited (429)')
                if resp.status != 200:
                    raise TMDbError('http %s' % resp.status)
                try:
                    return json.loads(body.decode('utf-8'))
                except ValueError:
                    raise TMDbError('bad json')

    def close(self):
        try:
            if self._conn is not None:
                self._conn.close()
        finally:
            self._conn = None


def convert(kind, r):
    """One TMDb search result -> the flat dict the skin shows."""
    title = r.get('title') if kind == 'movie' else r.get('name')
    original = r.get('original_title') if kind == 'movie' else r.get('original_name')
    date = (r.get('release_date') if kind == 'movie' else r.get('first_air_date')) or ''
    poster, backdrop = r.get('poster_path'), r.get('backdrop_path')
    vote = r.get('vote_average') or 0
    return {
        'id': str(r['id']), 'type': kind, 'title': title or original or '',
        'original': original or '', 'year': date[:4], 'plot': r.get('overview') or '',
        'rating': ('%.1f' % vote) if vote and r.get('vote_count', 0) >= 5 else '',
        'popularity': float(r.get('popularity') or 0),
        'poster': (IMAGE_BASE + 'w342' + poster) if poster else '',
        'fanart': (IMAGE_BASE + 'w1280' + backdrop) if backdrop else '',
        'genre_ids': r.get('genre_ids') or [],
        'lang': r.get('original_language') or '',
    }


def rank(query, items):
    """Best first: exact title > title starts with the query > every query word starts a title word,
    then by popularity. TMDb's own order breaks ties (it is a decent relevance signal)."""
    q = normalise(query)
    qwords = q.split()

    def score(pos_item):
        pos, it = pos_item
        best = 0
        for t in {normalise(it['title']), normalise(it['original'])}:
            if not t:
                continue
            words = t.split()
            if t == q or re.sub(r'^the ', '', t) == q:
                s = 3
            elif t.startswith(q) or re.sub(r'^the ', '', t).startswith(q):
                s = 2
            elif all(any(w.startswith(qw) for w in words) for qw in qwords):
                s = 1
            else:
                s = 0
            best = max(best, s)
        pop = math.log10(1 + it['popularity'])          # ~0..3.5
        no_art = 0 if it['poster'] else -1.5            # artless entries are usually obscure
        return (best * 2.0 + pop + no_art, -pos)

    return [it for _, it in sorted(enumerate(items), key=score, reverse=True)]


class ResultCache:
    """LRU of (kind, normalised query) -> ranked results. Failures are never stored."""

    def __init__(self, size=300, ttl=6 * 3600):
        self.size, self.ttl = size, ttl
        self._d = OrderedDict()

    @staticmethod
    def key(kind, query):
        return kind, normalise(query)

    def get(self, kind, query):
        k = self.key(kind, query)
        hit = self._d.get(k)
        if not hit or time.time() - hit[0] > self.ttl:
            self._d.pop(k, None)
            return None
        self._d.move_to_end(k)
        return hit[1]

    def put(self, kind, query, results):
        k = self.key(kind, query)
        self._d[k] = (time.time(), results)
        self._d.move_to_end(k)
        while len(self._d) > self.size:
            self._d.popitem(last=False)


class Debouncer:
    """Says when typed text has been still for `delay` seconds and hasn't been searched yet."""

    def __init__(self, delay=0.3, clock=time.monotonic):
        self.delay, self.clock = delay, clock
        self.text, self.changed_at, self.fired = None, 0.0, None

    def update(self, text):
        """Feed the current box text; returns the text to search now, or None."""
        now = self.clock()
        if text != self.text:
            self.text, self.changed_at = text, now
            return None
        if text != self.fired and now - self.changed_at >= self.delay:
            self.fired = text
            return text
        return None

    def reset(self):
        self.text, self.fired = None, None


GENRES = {  # TMDb's fixed genre ids (movie + tv)
    28: 'Action', 12: 'Adventure', 16: 'Animation', 35: 'Comedy', 80: 'Crime', 99: 'Documentary', 18: 'Drama',
    10751: 'Family', 14: 'Fantasy', 36: 'History', 27: 'Horror', 10402: 'Music', 9648: 'Mystery',
    10749: 'Romance', 878: 'Science Fiction', 10770: 'TV Movie', 53: 'Thriller', 10752: 'War', 37: 'Western',
    10759: 'Action & Adventure', 10762: 'Kids', 10763: 'News', 10764: 'Reality', 10765: 'Sci-Fi & Fantasy',
    10766: 'Soap', 10767: 'Talk', 10768: 'War & Politics',
}


def genre_names(ids, limit=2):
    return ' / '.join([GENRES[i] for i in ids if i in GENRES][:limit])
