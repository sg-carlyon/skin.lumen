"""Unit tests for extras/scripts/lumen_search_core.py (no Kodi, no network)."""
import http.client
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'extras', 'scripts'))
import lumen_search_core as core  # noqa: E402


def movie(i, title, pop=10.0, poster='/p.jpg', date='2006-06-08', original=None):
    return {'id': i, 'title': title, 'original_title': original or title, 'popularity': pop,
            'poster_path': poster, 'release_date': date, 'overview': 'o', 'vote_average': 7.1, 'vote_count': 100}


class FakeResp:
    def __init__(self, status, body):
        self.status, self._body = status, body

    def read(self):
        return self._body


class FakeConn:
    """Scripted responses; an Exception instance in the script is raised by getresponse()."""
    def __init__(self, script, log):
        self.script, self.log = script, log

    def request(self, method, path, headers=None):
        self.log.append(path)

    def getresponse(self):
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return FakeResp(*item)

    def close(self):
        pass


def client(script):
    log, made = [], []

    def factory():
        made.append(1)
        return FakeConn(script, log)
    return core.TMDb('KEY', conn_factory=factory), log, made


class TestTMDb(unittest.TestCase):
    def test_search_builds_safe_query_and_converts(self):
        body = json.dumps({'results': [movie(920, 'Cars')]}).encode()
        t, log, _ = client([(200, body)])
        res = t.search('movie', 'tom & jerry')
        self.assertIn('/3/search/movie?', log[0])
        self.assertIn('query=tom+%26+jerry', log[0])
        self.assertIn('include_adult=false', log[0])
        self.assertEqual(res[0]['id'], '920')
        self.assertEqual(res[0]['year'], '2006')
        self.assertTrue(res[0]['poster'].endswith('/w342/p.jpg'))

    def test_connection_is_reused(self):
        body = json.dumps({'results': []}).encode()
        t, _, made = client([(200, body), (200, body)])
        t.search('movie', 'a'); t.search('movie', 'b')
        self.assertEqual(len(made), 1)

    def test_reconnects_once_after_dropped_connection(self):
        body = json.dumps({'results': [movie(1, 'Up')]}).encode()
        t, _, made = client([http.client.RemoteDisconnected('gone'), (200, body)])
        self.assertEqual(t.search('movie', 'up')[0]['title'], 'Up')
        self.assertEqual(len(made), 2)

    def test_errors_raise(self):
        for status in (401, 429, 500):
            t, _, _ = client([(status, b'{}')])
            with self.assertRaises(core.TMDbError):
                t.search('movie', 'x')
        t, _, _ = client([OSError(), OSError()])
        with self.assertRaises(core.TMDbError):
            t.search('tv', 'x')

    def test_tv_fields(self):
        r = core.convert('tv', {'id': 82728, 'name': 'Bluey', 'original_name': 'Bluey',
                                'first_air_date': '2018-10-01', 'popularity': 300})
        self.assertEqual((r['title'], r['year'], r['type'], r['rating']), ('Bluey', '2018', 'tv', ''))


class TestLanguage(unittest.TestCase):
    def test_original_language_lookup_and_search_lang(self):
        t, log, _ = client([(200, json.dumps({'original_language': 'ja'}).encode()),
                            (200, json.dumps({'results': [dict(movie(1, 'Cars'), original_language='en')]}).encode())])
        self.assertEqual(t.original_language('tv', '42'), 'ja')
        self.assertTrue(log[0].startswith('/3/tv/42?'))
        self.assertEqual(t.search('movie', 'cars')[0]['lang'], 'en')
        with self.assertRaises(ValueError):
            t.original_language('person', 1)


class TestRank(unittest.TestCase):
    def conv(self, *rows):
        return [core.convert('movie', r) for r in rows]

    def test_exact_and_prefix_beat_popular_loose_matches(self):
        items = self.conv(movie(1, 'Godzilla x Kong', pop=900), movie(2, 'Cars 3', pop=40),
                          movie(3, 'Cars', pop=60), movie(4, 'Cars 2', pop=45))
        self.assertEqual([i['title'] for i in core.rank('cars', items)][:3], ['Cars', 'Cars 2', 'Cars 3'])

    def test_partial_word_typing(self):
        items = self.conv(movie(1, 'The Blue Lagoon', pop=20), movie(2, 'Bluey: The Movie', pop=80),
                          movie(3, 'Something Else', pop=500))
        self.assertEqual(core.rank('blu', items)[0]['title'], 'Bluey: The Movie')

    def test_leading_the_and_ampersand(self):
        items = self.conv(movie(1, 'Incredibles 2', pop=50), movie(2, 'The Incredibles', pop=40))
        self.assertEqual(core.rank('incredibles', items)[0]['title'], 'The Incredibles')
        items = self.conv(movie(1, 'Tom and Jerry', pop=30), movie(2, 'Peeping Tom', pop=5))
        self.assertEqual(core.rank('tom & jerry', items)[0]['title'], 'Tom and Jerry')

    def test_no_poster_sinks(self):
        items = self.conv(movie(1, 'Moana', pop=5, poster=None), movie(2, 'Moana', pop=5))
        self.assertEqual(core.rank('moana', items)[0]['id'], '2')


class TestCacheAndDebounce(unittest.TestCase):
    def test_cache_normalises_and_evicts(self):
        c = core.ResultCache(size=2)
        c.put('movie', 'Amélie', [1])
        self.assertEqual(c.get('movie', ' amelie '), [1])
        self.assertIsNone(c.get('tv', 'amelie'))
        c.put('movie', 'b', [2]); c.put('movie', 'c', [3])
        self.assertIsNone(c.get('movie', 'amelie'))

    def test_cache_expires(self):
        c = core.ResultCache(ttl=-1)
        c.put('movie', 'x', [1])
        self.assertIsNone(c.get('movie', 'x'))

    def test_debounce_fires_once_after_pause(self):
        now = [0.0]
        d = core.Debouncer(0.3, clock=lambda: now[0])
        for t, text, want in [(0.0, 'c', None), (0.1, 'ca', None), (0.2, 'car', None), (0.3, 'car', None),
                              (0.55, 'car', 'car'), (0.7, 'car', None), (0.8, 'cars', None), (1.2, 'cars', 'cars')]:
            now[0] = t
            self.assertEqual(d.update(text), want, (t, text))

    def test_debounce_retypes_same_text_after_reset(self):
        now = [0.0]
        d = core.Debouncer(0.3, clock=lambda: now[0])
        d.update('up'); now[0] = 0.4
        self.assertEqual(d.update('up'), 'up')
        d.reset(); d.update('up'); now[0] = 0.8
        self.assertEqual(d.update('up'), 'up')


if __name__ == '__main__':
    unittest.main()
