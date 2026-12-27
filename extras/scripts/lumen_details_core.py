"""Lumen's own film and show pages - the parts that don't need Kodi (unit-tested in .github/tests).

One TMDb request brings everything a page shows. These functions turn the reply into flat dicts; lumen_pages.py makes Kodi
list items of them. Fields match what TMDb Helper's items gave the same pages, so the skin shows them unchanged.
"""
import sqlite3
import threading
import time
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urlencode

import lumen_search_core as core

HELPER = 'plugin://plugin.video.themoviedb.helper/?'
IMG = core.IMAGE_BASE
FILM_PARTS = 'credits,release_dates,videos,external_ids,images'
SHOW_PARTS = 'credits,content_ratings,videos,external_ids,images'
SEASONS_PER_REQUEST = 5          # TMDb allows 20 extra parts, but a season with its crew is big: keep the replies quick
WRITERS = ('Writer', 'Screenplay', 'Story', 'Teleplay', 'Author', 'Novel')


def film_path(tmdb_id):
    params = {'language': 'en-US', 'append_to_response': FILM_PARTS, 'include_image_language': 'en,null'}
    return '/3/movie/%d' % int(tmdb_id), params


def show_path(tmdb_id):
    params = {'language': 'en-US', 'append_to_response': SHOW_PARTS + ',season/1', 'include_image_language': 'en,null'}
    return '/3/tv/%d' % int(tmdb_id), params


def seasons_path(tmdb_id, numbers):
    return '/3/tv/%d' % int(tmdb_id), {'language': 'en-US', 'append_to_response': ','.join('season/%d' % n for n in numbers)}


def image(path, size):
    # same sizes as TMDb Helper's art (full-size backgrounds for the 4K TV), so pictures Kodi has already saved are reused
    return IMG + size + path if path else ''


def names(items, limit=None):
    out = []
    for i in items or []:
        if i.get('name') and i['name'] not in out:
            out.append(i['name'])
    return out[:limit]


def crew(people, jobs, limit=8):
    return names([p for p in people or [] if p.get('job') in jobs], limit)


def film_certificate(data, countries=('US', 'AU', 'GB')):
    by_country = {r.get('iso_3166_1'): r.get('release_dates') or [] for r in (data.get('release_dates') or {}).get('results') or []}
    for c in countries:
        for r in by_country.get(c, []):
            if r.get('certification'):
                return r['certification']
    return ''


def show_certificate(data, countries=('US', 'AU', 'GB')):
    by_country = {r.get('iso_3166_1'): r.get('rating') for r in (data.get('content_ratings') or {}).get('results') or []}
    return next((by_country[c] for c in countries if by_country.get(c)), '')


def trailer(data):
    vids = [v for v in (data.get('videos') or {}).get('results') or [] if v.get('site') == 'YouTube' and v.get('key')]
    best = [v for v in vids if v.get('type') == 'Trailer' and v.get('official')] or [v for v in vids if v.get('type') == 'Trailer'] \
        or [v for v in vids if v.get('type') == 'Teaser']
    return 'plugin://plugin.video.youtube/play/?video_id=%s' % best[0]['key'] if best else ''


def picture(data, kind, language=None):
    """Best-voted logo / backdrop. language='en': pictures with the title on them; None: any order TMDb gives."""
    pics = [p for p in (data.get('images') or {}).get(kind) or [] if p.get('file_path') and not p['file_path'].endswith('.svg')]
    if language:
        pics = [p for p in pics if p.get('iso_639_1') == language]
    return max(pics, key=lambda p: p.get('vote_average') or 0)['file_path'] if pics else ''


def cast(data, limit=25):
    return [{'name': p['name'], 'role': p.get('character') or '', 'thumb': image(p.get('profile_path'), 'w185')}
            for p in ((data.get('credits') or {}).get('cast') or [])[:limit] if p.get('name')]


def money(n):
    return '${:,}'.format(n) if n else ''


def vote(d):
    return round(float(d.get('vote_average') or 0), 1), int(d.get('vote_count') or 0)


def film(data):
    """A /movie/{id} reply -> everything the film's info page needs."""
    tmdb_id, people = str(data['id']), (data.get('credits') or {}).get('crew')
    rating, votes = vote(data)
    poster = image(data.get('poster_path'), 'w780')
    backdrop = data.get('backdrop_path')
    imdb = data.get('imdb_id') or (data.get('external_ids') or {}).get('imdb_id') or ''
    return {
        'mediatype': 'movie', 'label': data.get('title') or data.get('original_title') or '',
        'title': data.get('title') or data.get('original_title') or '', 'original': data.get('original_title') or '',
        'premiered': data.get('release_date') or '', 'year': int((data.get('release_date') or '0')[:4] or 0),
        'plot': data.get('overview') or '', 'tagline': data.get('tagline') or '', 'duration': int(data.get('runtime') or 0) * 60,
        'genres': names(data.get('genres')), 'genre_ids': [g.get('id') for g in data.get('genres') or []],
        'mpaa': film_certificate(data), 'rating': rating, 'votes': votes, 'status': data.get('status') or '',
        'directors': crew(people, ('Director',)), 'writers': crew(people, WRITERS),
        'studios': names(data.get('production_companies'), 1), 'countries': names(data.get('production_countries')),
        'trailer': trailer(data), 'cast': cast(data),
        'path': HELPER + 'info=play&tmdb_type=movie&tmdb_id=' + tmdb_id,
        'ids': {'tmdb': tmdb_id, 'imdb': imdb},
        'props': {'tmdb_id': tmdb_id, 'tmdb_type': 'movie', 'imdb_id': imdb, 'budget': money(data.get('budget')),
                  'revenue': money(data.get('revenue')), 'set.name': (data.get('belongs_to_collection') or {}).get('name') or ''},
        'art': {'icon': poster, 'poster': poster, 'fanart': image(backdrop, 'original'),
                'landscape': image(picture(data, 'backdrops', 'en') or backdrop, 'w1280'),
                'clearlogo': image(picture(data, 'logos', 'en') or picture(data, 'logos'), 'original')},
    }


def show(data):
    """A /tv/{id} reply -> the parts shared by its seasons and episodes, and its list of seasons (specials last)."""
    tmdb_id = str(data['id'])
    rating, votes = vote(data)
    backdrop = data.get('backdrop_path')
    seasons = [s for s in data.get('seasons') or [] if s.get('episode_count') and s.get('season_number') is not None]
    seasons.sort(key=lambda s: (s['season_number'] == 0, s['season_number']))
    minutes = (data.get('episode_run_time') or [0])[0] or (data.get('last_episode_to_air') or {}).get('runtime') or 0
    imdb = (data.get('external_ids') or {}).get('imdb_id') or ''
    return {
        'id': tmdb_id, 'title': data.get('name') or data.get('original_name') or '', 'plot': data.get('overview') or '',
        'tagline': data.get('tagline') or '', 'genres': names(data.get('genres')), 'mpaa': show_certificate(data),
        'rating': rating, 'votes': votes, 'status': data.get('status') or '', 'duration': int(minutes) * 60,
        'studios': names(data.get('networks'), 1), 'countries': names(data.get('production_countries')),
        'premiered': data.get('first_air_date') or '', 'trailer': trailer(data), 'cast': cast(data), 'imdb': imdb,
        'tvdb': str((data.get('external_ids') or {}).get('tvdb_id') or ''),
        'art': {'fanart': image(backdrop, 'original'), 'landscape': image(picture(data, 'backdrops', 'en') or backdrop, 'w1280'),
                'clearlogo': image(picture(data, 'logos', 'en') or picture(data, 'logos'), 'original'),
                'tvshow.poster': image(data.get('poster_path'), 'w780'), 'tvshow.fanart': image(backdrop, 'original')},
        'seasons': seasons, 'episodes': {},
    }


def add_seasons(sh, data, today=None):
    """Put the season/<n> parts of a reply into the show. Episodes that haven't aired yet are left out."""
    today = today or time.strftime('%Y-%m-%d')
    for key, value in data.items():
        if key.startswith('season/') and isinstance(value, dict):
            n = value.get('season_number', int(key.split('/')[1]))
            sh['episodes'][n] = [e for e in value.get('episodes') or [] if not e.get('air_date') or e['air_date'] <= today]
    return sh


def to_load(sh):
    """Seasons not loaded yet, in the order they are shown, in groups for one request each."""
    left = [s['season_number'] for s in sh['seasons'] if s['season_number'] not in sh['episodes']]
    return [left[i:i + SEASONS_PER_REQUEST] for i in range(0, len(left), SEASONS_PER_REQUEST)]


def _common(sh):
    return {'tvshowtitle': sh['title'], 'tagline': sh['tagline'], 'genres': sh['genres'], 'mpaa': sh['mpaa'], 'status': sh['status'],
            'studios': sh['studios'], 'countries': sh['countries'], 'trailer': sh['trailer'], 'cast': sh['cast'],
            'ids': {'tmdb': sh['id'], 'tvshow.tmdb': sh['id']},
            'props': {'tmdb_id': sh['id'], 'tmdb_type': 'tv', 'tvshow.tmdb_id': sh['id']}}


def _art(sh, poster, thumb=''):
    art = dict(sh['art'], poster=poster, icon=thumb or poster)
    art['tvshow.clearlogo'] = art['clearlogo']
    if thumb:
        art['thumb'] = thumb
    return art


def _season_poster(sh, n):
    s = next((s for s in sh['seasons'] if s['season_number'] == n), {})
    return image(s.get('poster_path'), 'w780') or sh['art']['tvshow.poster']


def season_items(sh):
    out = []
    for s in sh['seasons']:
        n, count = s['season_number'], s['episode_count']
        label = s.get('name') or ('Season %d' % n if n else 'Specials')
        date = s.get('air_date') or ''
        it = _common(sh)
        it.update({'mediatype': 'season', 'label': label, 'title': label, 'season': n, 'episode': count, 'premiered': date,
                   'year': int(date[:4] or 0), 'plot': s.get('overview') or sh['plot'], 'duration': sh['duration'],
                   'rating': vote(s)[0] or sh['rating'], 'votes': 0, 'directors': [], 'writers': [], 'folder': True,
                   'path': HELPER + 'info=episodes&season=%d&tmdb_id=%s&tmdb_type=tv' % (n, sh['id']), 'art': _art(sh, _season_poster(sh, n))})
        it['props'] = dict(it['props'], TotalEpisodes=str(count))
        out.append(it)
    return out


def episode_items(sh, n):
    """The season's episodes, or None while it isn't loaded."""
    if n not in sh['episodes']:
        return None
    out, poster = [], _season_poster(sh, n)
    for e in sh['episodes'][n]:
        number, title, date = e.get('episode_number') or 0, e.get('name') or 'Episode %d' % (e.get('episode_number') or 0), e.get('air_date') or ''
        rating, votes = vote(e)
        it = _common(sh)
        it.update({'mediatype': 'episode', 'label': '%dx%02d. %s' % (n, number, title), 'title': title, 'season': n, 'episode': number,
                   'premiered': date, 'year': int(date[:4] or 0), 'plot': e.get('overview') or '', 'rating': rating, 'votes': votes,
                   'duration': int(e.get('runtime') or 0) * 60 or sh['duration'],
                   'directors': crew(e.get('crew'), ('Director',)), 'writers': crew(e.get('crew'), WRITERS),
                   'path': HELPER + 'info=play&tmdb_type=tv&tmdb_id=%s&season=%d&episode=%d' % (sh['id'], n, number),
                   'art': dict(_art(sh, poster, image(e.get('still_path'), 'w780') or sh['art']['landscape']), **{'season.poster': poster})})
        out.append(it)
    return out


def read_watched(db_file, tmdb_id):
    """What POV has as watched / half-watched for a show, straight from its database (opened read-only):
    ({(season, episode)}, {(season, episode): percent}). Nothing readable -> both empty."""
    watched, started = set(), {}
    try:
        db = sqlite3.connect(Path(db_file).as_uri() + '?mode=ro', uri=True, timeout=0.2)
        try:
            for s, e in db.execute("SELECT season, episode FROM watched_status WHERE db_type = 'episode' AND media_id = ?", (str(tmdb_id),)):
                watched.add((int(s), int(e)))
            for s, e, p in db.execute("SELECT season, episode, resume_point FROM progress WHERE db_type = 'episode' AND media_id = ?", (str(tmdb_id),)):
                started[(int(s), int(e))] = float(p or 0)
        finally:
            db.close()
    except (sqlite3.Error, ValueError, TypeError, OSError):
        pass
    return watched, started


def season_watched(sh, n, watched):
    """(watched, not watched) episodes of a season. Until its episodes are loaded TMDb's own count is used."""
    eps = sh['episodes'].get(n)
    if eps is not None:
        total, seen = len(eps), sum((n, e.get('episode_number')) in watched for e in eps)
    else:
        total = next((s['episode_count'] for s in sh['seasons'] if s['season_number'] == n), 0)
        seen = min(total, sum(s == n for s, _ in watched))
    return seen, total - seen


class Loader:
    """Fetches pages with its own kept-open connection and keeps the last ones. Only complete replies are kept, never errors."""

    def __init__(self, tmdb, size=40, ttl=6 * 3600, clock=time.time):
        self.tmdb, self.size, self.ttl, self.clock = tmdb, size, ttl, clock
        self._pages = OrderedDict()
        self._lock = threading.Lock()

    def _get(self, path, params):
        return self.tmdb._get('%s?%s' % (path, urlencode(dict(params, api_key=self.tmdb.api_key))))

    def cached(self, kind, tmdb_id):
        with self._lock:
            hit = self._pages.get((kind, str(tmdb_id)))
            if hit and self.clock() - hit[0] <= self.ttl:
                self._pages.move_to_end((kind, str(tmdb_id)))
                return hit[1]
        return None

    def load(self, kind, tmdb_id):
        """The film, or the show with its first season."""
        page = self.cached(kind, tmdb_id)
        if page is not None:
            return page
        if kind == 'movie':
            page = film(self._get(*film_path(tmdb_id)))
        else:
            data = self._get(*show_path(tmdb_id))
            page = add_seasons(show(data), data)
            first = page['seasons'][0]['season_number'] if page['seasons'] else None
            if first is not None and first not in page['episodes']:
                self.load_seasons(page, [first])
        with self._lock:
            self._pages[(kind, str(tmdb_id))] = (self.clock(), page)
            while len(self._pages) > self.size:
                self._pages.popitem(last=False)
        return page

    def load_seasons(self, page, numbers):
        add_seasons(page, self._get(*seasons_path(page['id'], numbers)))
        for n in numbers:                       # TMDb leaves out what it doesn't have: don't ask again
            page['episodes'].setdefault(n, [])
