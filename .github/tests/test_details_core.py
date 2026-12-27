import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'extras', 'scripts'))
import lumen_details_core as d  # noqa: E402

FILM = {'id': 862, 'title': 'Toy Story', 'original_title': 'Toy Story', 'release_date': '1995-11-22', 'runtime': 81, 'budget': 30000000,
        'revenue': 0, 'overview': 'Toys.', 'vote_average': 7.96, 'vote_count': 20905, 'genres': [{'id': 16, 'name': 'Animation'}],
        'poster_path': '/p.jpg', 'backdrop_path': '/b.jpg', 'imdb_id': 'tt0114709', 'production_companies': [{'name': 'Pixar'}, {'name': 'X'}],
        'credits': {'cast': [{'name': 'Tom Hanks', 'character': 'Woody', 'profile_path': None}],
                    'crew': [{'name': 'John Lasseter', 'job': 'Director'}, {'name': 'A', 'job': 'Story'}, {'name': 'A', 'job': 'Screenplay'}]},
        'release_dates': {'results': [{'iso_3166_1': 'AU', 'release_dates': [{'certification': 'PG'}]},
                                      {'iso_3166_1': 'US', 'release_dates': [{'certification': ''}, {'certification': 'G'}]}]},
        'videos': {'results': [{'site': 'YouTube', 'type': 'Teaser', 'key': 'no'}, {'site': 'YouTube', 'type': 'Trailer', 'key': 'yes'}]},
        'images': {'logos': [{'file_path': '/l.svg', 'iso_639_1': 'en', 'vote_average': 9}, {'file_path': '/l.png', 'iso_639_1': 'en'}]}}
SHOW = {'id': 82728, 'name': 'Bluey', 'overview': 'A dog.', 'episode_run_time': [], 'last_episode_to_air': {'runtime': 7}, 'networks': [{'name': 'ABC Kids'}],
        'poster_path': '/show.jpg', 'vote_average': 8.6,
        'seasons': [{'season_number': 0, 'episode_count': 9, 'name': 'Specials'}, {'season_number': 1, 'episode_count': 2, 'name': 'Series 1', 'poster_path': '/s1.jpg', 'air_date': '2018-10-01'},
                    {'season_number': 2, 'episode_count': 1, 'name': 'Series 2'}, {'season_number': 4, 'episode_count': 0, 'name': 'Series 4'}],
        'season/1': {'season_number': 1, 'episodes': [
            {'episode_number': 1, 'name': 'The Magic Xylophone', 'air_date': '2018-10-01', 'still_path': '/e1.jpg', 'runtime': 8, 'crew': [{'name': 'Joe Brumm', 'job': 'Writer'}]},
            {'episode_number': 2, 'name': '', 'air_date': '2018-10-02'}, {'episode_number': 3, 'name': 'Later', 'air_date': '2999-01-01'}]}}


class FakeTMDb:
    api_key = 'k'

    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def _get(self, path):
        self.asked.append(path)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class Film(unittest.TestCase):
    def test_fields(self):
        f = d.film(FILM)
        self.assertEqual((f['year'], f['duration'], f['mpaa'], f['rating']), (1995, 4860, 'G', 8.0))
        self.assertEqual((f['directors'], f['writers'], f['studios']), (['John Lasseter'], ['A'], ['Pixar']))
        self.assertEqual((f['props']['budget'], f['props']['revenue']), ('$30,000,000', ''))
        self.assertTrue(f['trailer'].endswith('=yes'))
        self.assertTrue(f['art']['clearlogo'].endswith('/l.png'))
        self.assertEqual(f['path'], 'plugin://plugin.video.themoviedb.helper/?info=play&tmdb_type=movie&tmdb_id=862')

    def test_bare_reply(self):
        f = d.film({'id': 1, 'title': 'X'})
        self.assertEqual((f['year'], f['duration'], f['mpaa'], f['trailer'], f['cast'], f['art']['poster']), (0, 0, '', '', [], ''))


class Show(unittest.TestCase):
    def setUp(self):
        self.sh = d.add_seasons(d.show(SHOW), SHOW)

    def test_seasons_in_order_without_empty_ones(self):
        self.assertEqual([s['label'] for s in d.season_items(self.sh)], ['Series 1', 'Series 2', 'Specials'])
        self.assertTrue(d.season_items(self.sh)[1]['art']['poster'].endswith('/show.jpg'))

    def test_episodes(self):
        eps = d.episode_items(self.sh, 1)
        self.assertEqual([e['label'] for e in eps], ['1x01. The Magic Xylophone', '1x02. Episode 2'])     # the unaired one is left out
        self.assertEqual((eps[0]['duration'], eps[1]['duration'], eps[0]['writers']), (480, 420, ['Joe Brumm']))
        self.assertIn('tmdb_id=82728&season=1&episode=2', eps[1]['path'])
        self.assertEqual(eps[0]['props']['tvshow.tmdb_id'], '82728')

    def test_not_loaded_yet(self):
        self.assertIsNone(d.episode_items(self.sh, 2))
        self.assertEqual(d.to_load(self.sh), [[2, 0]])


class LoaderTest(unittest.TestCase):
    def test_one_request_then_cached(self):
        t = FakeTMDb(FILM)
        ld = d.Loader(t)
        self.assertIs(ld.load('movie', 862), ld.load('movie', '862'))
        self.assertEqual(len(t.asked), 1)

    def test_show_without_season_one(self):
        t = FakeTMDb({'id': 5, 'name': 'N', 'seasons': [{'season_number': 2020, 'episode_count': 1}]}, {'season/2020': {'season_number': 2020, 'episodes': [{'episode_number': 1, 'name': 'A'}]}})
        self.assertEqual(len(d.Loader(t).load('tv', 5)['episodes'][2020]), 1)

    def test_errors_are_not_kept(self):
        t = FakeTMDb(d.core.TMDbError('network'), FILM)
        ld = d.Loader(t)
        with self.assertRaises(d.core.TMDbError):
            ld.load('movie', 862)
        self.assertEqual(ld.load('movie', 862)['title'], 'Toy Story')

    def test_missing_season_is_not_asked_for_again(self):
        t = FakeTMDb(SHOW, {'season/2': {'season_number': 2, 'episodes': []}})
        ld = d.Loader(t)
        page = ld.load('tv', 82728)
        ld.load_seasons(page, [2, 0])
        self.assertEqual(d.to_load(page), [])


class Watched(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dir.name, "a b.db")
        db = sqlite3.connect(self.db)
        db.execute('CREATE TABLE watched_status (db_type TEXT, media_id TEXT, season INTEGER, episode INTEGER, last_played TEXT, title TEXT)')
        db.execute('CREATE TABLE progress (db_type TEXT, media_id TEXT, season INTEGER, episode INTEGER, resume_point TEXT, curr_time TEXT, last_played TEXT, resume_id INTEGER, title TEXT)')
        db.executemany('INSERT INTO watched_status VALUES (?,?,?,?,?,?)', [('episode', '82728', 1, 1, '', ''), ('episode', '999', 1, 2, '', ''), ('movie', '82728', '', '', '', '')])
        db.execute("INSERT INTO progress VALUES ('episode', '82728', 1, 2, '41.5', '90', '', 0, '')")
        db.commit()
        db.close()

    def tearDown(self):
        self.dir.cleanup()

    def test_only_this_show(self):
        self.assertEqual(d.read_watched(self.db, 82728), ({(1, 1)}, {(1, 2): 41.5}))

    def test_missing_or_broken_database(self):
        gone = os.path.join(self.dir.name, 'no.db')
        self.assertEqual(d.read_watched(gone, 1), (set(), {}))
        self.assertFalse(os.path.exists(gone))
        self.assertEqual(d.read_watched('', 1), (set(), {}))

    def test_season_counts(self):
        sh = d.add_seasons(d.show(SHOW), SHOW)
        self.assertEqual(d.season_watched(sh, 1, {(1, 1)}), (1, 1))          # the one not aired yet doesn't count
        self.assertEqual(d.season_watched(sh, 1, {(1, 1), (1, 2)}), (2, 0))
        self.assertEqual(d.season_watched(sh, 2, {(2, 1), (2, 2)}), (1, 0))  # not loaded: TMDb's count
        self.assertEqual(d.season_watched(sh, 0, set()), (0, 9))


if __name__ == '__main__':
    unittest.main()
