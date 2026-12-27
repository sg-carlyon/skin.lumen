"""Unit tests for extras/scripts/lumen_suggest_core.py (no Kodi, no network)."""
import gzip
import io
import json
import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'extras', 'scripts'))
import lumen_suggest_core as sc  # noqa: E402


def mline(i, title, pop, adult=False, video=False):
    return json.dumps({'adult': adult, 'id': i, 'original_title': title, 'popularity': pop, 'video': video})


def tline(i, name, pop):
    return json.dumps({'id': i, 'original_name': name, 'popularity': pop})


class TestBuild(unittest.TestCase):
    def test_keeps_most_popular_latin_titles_and_drops_adult_and_video(self):
        lines = [mline(1, 'Bluey Movie', 5), mline(2, 'ドラえもん', 50), mline(3, 'Blue Film', 9, adult=True),
                 mline(4, 'Concert', 40, video=True), mline(5, 'Amélie', 7), mline(6, 'Obscure', 0.1),
                 mline(7, '1917', 30), 'not json', '']
        got = sc.build_index(lines, 'movie', keep=3)
        self.assertEqual(got, [(5, 'Amélie', 7.0), (1, 'Bluey Movie', 5.0), (6, 'Obscure', 0.1)])

    def test_heap_replaces_least_popular(self):
        lines = [tline(i, 'Show %d' % i, float(i)) for i in range(1, 11)]
        got = sc.build_index(lines, 'tv', keep=3)
        self.assertEqual([g[0] for g in got], [10, 9, 8])

    def test_read_gzipped_export(self):
        raw = '\n'.join([tline(82728, 'Bluey', 60.5), tline(2, 'Clerks', 6.7)]).encode()
        got = sc.read_export(io.BytesIO(gzip.compress(raw)), 'tv', keep=10)
        self.assertEqual(got[0], (82728, 'Bluey', 60.5))

    def test_is_latin(self):
        self.assertTrue(sc.is_latin('Recep İvedik 8'))
        self.assertTrue(sc.is_latin('Æon Flux'))
        self.assertFalse(sc.is_latin('런닝맨'))
        self.assertFalse(sc.is_latin('Ramayana रामायणम्'))
        self.assertFalse(sc.is_latin('1917'))           # no letters: nothing to suggest by typing

    def test_save_load_round_trip(self):
        entries = [(1, 'Tab\there', 2.5), (2, 'Bluey', 1.0)]
        buf = io.StringIO()
        sc.save_index(entries, buf, '2026-12-19')
        day, back = sc.load_index(buf.getvalue())
        self.assertEqual(day, '2026-12-19')
        self.assertEqual(back, [(1, 'Tab here', 2.5), (2, 'Bluey', 1.0)])
        self.assertEqual(sc.load_index('junk'), (None, []))

    def test_export_urls_today_then_yesterday(self):
        now = datetime(2026, 1, 1, 9, tzinfo=timezone.utc)
        urls = sc.export_urls('tv', now)
        self.assertTrue(urls[0].endswith('tv_series_ids_01_01_2026.json.gz'))
        self.assertTrue(urls[1].endswith('tv_series_ids_12_31_2025.json.gz'))

    def test_index_freshness(self):
        now = datetime(2026, 12, 20, 10, tzinfo=timezone.utc)
        self.assertTrue(sc.index_is_fresh('2026-12-14', now))
        self.assertFalse(sc.index_is_fresh('2026-12-13', now))
        self.assertFalse(sc.index_is_fresh(None, now))
        self.assertFalse(sc.index_is_fresh('bad', now))


class TestLookup(unittest.TestCase):
    def setUp(self):
        self.idx = sc.SuggestIndex([
            (1, 'Blue Bloods', 90), (2, 'Bluey', 60), (3, 'The Blues Brothers', 50), (4, 'Once Upon a Blue Moon', 40),
            (5, 'Bluey', 5), (6, 'Tom & Jerry', 30), (7, 'Tom and Jerry Tales', 20), (8, 'Star Wars', 80)])

    def test_title_prefix_before_word_match_popularity_within(self):
        self.assertEqual([t for _, t in self.idx.lookup('blu')],
                         ['Blue Bloods', 'Bluey', 'The Blues Brothers', 'Once Upon a Blue Moon'])

    def test_duplicate_titles_once(self):
        self.assertEqual(self.idx.lookup('bluey'), [(2, 'Bluey')])

    def test_multi_word_and_ampersand(self):
        self.assertEqual([t for _, t in self.idx.lookup('tom & j')], ['Tom & Jerry', 'Tom and Jerry Tales'])
        self.assertEqual([t for _, t in self.idx.lookup('wars st')], ['Star Wars'])

    def test_empty_and_no_match(self):
        self.assertEqual(self.idx.lookup('  '), [])
        self.assertEqual(self.idx.lookup('zzz'), [])


class TestLangAndChips(unittest.TestCase):
    def test_learn_and_round_trip(self):
        c = sc.LangCache()
        c.learn([{'type': 'tv', 'id': '82728', 'lang': 'en'}, {'type': 'tv', 'id': '1', 'lang': ''}])
        self.assertEqual(c.get('tv', 82728), 'en')
        self.assertIsNone(c.get('tv', 1))
        self.assertTrue(c.dirty)
        c2 = sc.LangCache.loads(c.dumps())
        self.assertEqual(c2.get('tv', '82728'), 'en')
        self.assertFalse(c.dirty)
        self.assertEqual(sc.LangCache.loads('[1]').d, {})
        self.assertEqual(sc.LangCache.loads('bad').d, {})

    def test_chips_english_only_skip_typed_and_report_unknown(self):
        c = sc.LangCache({'tv:1': 'en', 'tv:2': 'de', 'tv:3': 'en', 'tv:5': '?'})
        cands = [(1, 'Bluey'), (2, 'Bares für Rares'), (4, 'Unknown Show'), (3, 'Blue Peter'), (5, 'Failed')]
        labels, unknown = sc.chips(cands, 'tv', c, 'blu')
        self.assertEqual(labels, ['Bluey', 'Blue Peter'])
        self.assertEqual(unknown, [4])
        labels, _ = sc.chips(cands, 'tv', c, 'Bluey')
        self.assertEqual(labels, ['Blue Peter'])       # what's already typed isn't offered again

    def test_horror_never_becomes_a_chip(self):
        c = sc.LangCache()
        c.learn([{'type': 'movie', 'id': '1', 'lang': 'en', 'genre_ids': [27]},
                 {'type': 'movie', 'id': '2', 'lang': 'en', 'genre_ids': [16]}])
        self.assertEqual(c.get('movie', 1), '-')
        labels, unknown = sc.chips([(1, 'Scary Film'), (2, 'Cars')], 'movie', c, 'c')
        self.assertEqual((labels, unknown), (['Cars'], []))

    def test_chip_count(self):
        c = sc.LangCache({'movie:%d' % i: 'en' for i in range(10)})
        labels, _ = sc.chips([(i, 'T%d' % i) for i in range(10)], 'movie', c, 't', count=6)
        self.assertEqual(len(labels), 6)


if __name__ == '__main__':
    unittest.main()
