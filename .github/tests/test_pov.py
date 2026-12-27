import os
import sys
import time
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'extras', 'scripts'))


class Home(dict):
    def getProperty(self, k): return self.get(k, '')
    def setProperty(self, k, v): self[k] = v


HOME, KODI, ENDED = Home(), {}, []
xbmc = types.ModuleType('xbmc')
xbmc.getCondVisibility = lambda c: KODI['dialog'] if 'HasActiveModalDialog' in c else KODI.get('loading', False) if 'progress_media' in c else KODI.get('items', True) if 'NumItems' in c else KODI['videos']
xbmc.getInfoLabel = lambda n: KODI['labels'].get(n, '')
xbmc.LOGINFO, xbmc.log = 1, lambda *a: None
xbmcgui = types.ModuleType('xbmcgui')
xbmcgui.Window = lambda n: HOME
xbmcplugin = types.ModuleType('xbmcplugin')
xbmcplugin.endOfDirectory = lambda handle, **kw: ENDED.append((handle, kw['succeeded']))
sys.modules.update(xbmc=xbmc, xbmcgui=xbmcgui, xbmcplugin=xbmcplugin)
import lumen_pov  # noqa: E402

SEASONS = ['plugin://plugin.video.pov/', '7', '?mode=build_season_list&tmdb_id=82728']
FILM = ['plugin://plugin.video.pov/', '-1', '?mode=play_media&mediatype=movie&tmdb_id=862']


class Take(unittest.TestCase):
    def setUp(self):
        HOME.clear()
        ENDED.clear()
        HOME['Lumen.S.Heartbeat'] = str(time.time())
        KODI.update(videos=True, dialog=False, items=True, labels={'Container.FolderPath': 'plugin://plugin.video.pov/?mode=build_tvshow_list',
                                                       'ListItem.Label': 'Bluey', 'ListItem.Title': 'Toy Story', 'ListItem.Year': '1995'})

    def test_show_goes_to_the_service(self):
        self.assertTrue(lumen_pov.take(SEASONS))
        self.assertEqual((HOME['Lumen.S.Open'], HOME['Lumen.S.OpenFor'], HOME['Lumen.Busy']), ('tv:82728', 'videos', 'page'))
        self.assertEqual(ENDED, [(7, False)])

    def test_the_service_never_sees_a_pick_without_its_lock(self):
        order = []
        put = HOME.setProperty
        HOME.setProperty = lambda k, v: (order.append(k), put(k, v))
        try:
            lumen_pov.take(SEASONS)
        finally:
            del HOME.setProperty
        self.assertEqual(order[-3:], ['Lumen.S.Opening', 'Lumen.Busy', 'Lumen.S.Open'])

    def test_show_with_one_season(self):
        self.assertTrue(lumen_pov.take(SEASONS[:2] + ['?mode=build_episode_list&season=all&tmdb_id=82728']))
        self.assertEqual(HOME['Lumen.S.Open'], 'tv:82728')

    def test_show_pressed_twice_opens_once(self):
        lumen_pov.take(SEASONS)
        del HOME['Lumen.S.Open']
        self.assertTrue(lumen_pov.take(SEASONS))
        self.assertNotIn('Lumen.S.Open', HOME)

    def test_pov_keeps_its_page(self):
        cases = {'service gone': lambda: HOME.update({'Lumen.S.Heartbeat': '1'}), 'never started': lambda: HOME.pop('Lumen.S.Heartbeat'),
                 'other window': lambda: KODI.update(videos=False), 'other add-on': lambda: KODI['labels'].update({'Container.FolderPath': 'videodb://'})}
        path = lambda m: lambda: KODI['labels'].update({'Container.FolderPath': 'plugin://plugin.video.pov/?mode=%s&tmdb_id=82728' % m})
        cases.update({'window reopened': lambda: KODI.update(items=False), "POV's seasons": path('build_season_list'),
                      "Back from POV's episodes": path('build_episode_list')})
        for name, change in cases.items():
            self.setUp()
            change()
            self.assertFalse(lumen_pov.take(SEASONS), name)
            self.assertEqual(ENDED, [], name)
        self.setUp()
        self.assertFalse(lumen_pov.take(SEASONS[:2] + [SEASONS[2] + '&lumen=0']))

    def test_film_once(self):
        self.assertFalse(lumen_pov.take(FILM))
        self.assertEqual((HOME['Lumen.Busy'], HOME['Lumen.BusyTitle'], HOME['Lumen.BusySub']), ('play', 'Toy Story', '1995'))
        HOME['Lumen.LastPick'] = ''
        self.assertTrue(lumen_pov.take(FILM))
        self.assertEqual(HOME['Lumen.BusyNudge'], '1')

    def test_repeat_press_that_comes_late(self):
        lumen_pov.take(FILM)
        HOME['Lumen.Busy'] = HOME['Lumen.BusyBy'] = ''    # the loading screen came up, then Back
        self.assertTrue(lumen_pov.take(FILM))
        self.assertFalse(lumen_pov.take([FILM[0], FILM[1], FILM[2].replace('862', '12')]))    # another film counts
        HOME['Lumen.Busy'] = ''
        HOME['Lumen.LastPick'] = 'movie:862::|%.2f' % (time.time() - lumen_pov.LATE - 1)
        KODI['loading'] = True
        self.assertTrue(lumen_pov.take(FILM))             # still loading
        KODI['loading'] = False
        self.assertFalse(lumen_pov.take(FILM))            # picked again after cancelling

    def test_play_locked_elsewhere_is_left_alone(self):
        HOME['Lumen.Busy'] = 'play'                       # Play on the info page set it before POV started
        self.assertFalse(lumen_pov.take(FILM))
        HOME.clear()
        KODI['dialog'] = True
        self.assertFalse(lumen_pov.take(FILM))
        self.assertNotIn('Lumen.Busy', HOME)

    def test_everything_else_is_povs(self):
        for q in ('', '?mode=build_movie_list&action=x', '?mode=build_episode_list&tmdb_id=1&season=1'):
            self.assertFalse(lumen_pov.take(['plugin://plugin.video.pov/', '3', q]))


if __name__ == '__main__':
    unittest.main()
