"""Lumen search history: the films and TV shows picked from search results.

RunScript(special://skin/extras/scripts/recent_search.py,addpath,<path>[,<path>])  - put a title first (no repeats, newest 8);
    the title is read from a TMDb Helper path (tmdb_type=... & tmdb_id=...)
RunScript(special://skin/extras/scripts/recent_search.py,add,<dbtype>,<tmdb_id>)  - the same, by type and id
RunScript(special://skin/extras/scripts/recent_search.py,clear[,movie|tv])        - forget them all, or one kind

The list lives in addon_data/skin.lumen/recent_search.json. It is published as two rows, Skin.String(Lumen.Recent.Movie.Path)
and Skin.String(Lumen.Recent.TV.Path), so Movies > Search only shows films and TV shows > Search only shows TV. Each is
one script.skinvariables get_filter_dir path that merges a TMDb Helper "details" item per title, so every entry has full
artwork and opens exactly like a search result would.

With a TMDb key set, the search service (lumen_search.py) keeps this file itself, as full entries with artwork
(lumen_search_core.Recents), and the screen shows them without TMDb Helper. This script is only used without a key; it
reads both formats and keeps whatever it doesn't change.
"""
import json
import re
import sys
from urllib.parse import quote_plus

import xbmc
import xbmcvfs

KEEP = 8  # newest 8 of each kind (films and TV are trimmed separately)
FOLDER = 'special://profile/addon_data/skin.lumen/'
FILE = FOLDER + 'recent_search.json'
TYPES = {'movie': 'movie', 'tvshow': 'tv', 'tv': 'tv'}


def read_raw():
    try:
        with xbmcvfs.File(FILE) as f:
            data = json.loads(f.read() or '[]')
        return data if isinstance(data, list) else []
    except Exception:
        return []


def pair(entry):
    """(type, id) from a [type, id] pair or a full entry (dict), or None."""
    if isinstance(entry, dict):
        t, i = entry.get('type'), entry.get('id')
    elif isinstance(entry, (list, tuple)) and len(entry) == 2:
        t, i = entry
    else:
        return None
    return (str(t), str(i)) if t in TYPES.values() and str(i).isdigit() else None


def load():
    return [p for p in (pair(e) for e in read_raw()) if p]


def save(items):
    """Write the (type, id) list, keeping the full entry the service wrote for any title it already knows."""
    full = {pair(e): e for e in read_raw() if isinstance(e, dict) and pair(e)}
    if not xbmcvfs.exists(FOLDER):
        xbmcvfs.mkdirs(FOLDER)
    with xbmcvfs.File(FILE, 'w') as f:
        f.write(json.dumps([full.get(tuple(i), list(i)) for i in items]))
    publish(items)


def publish(items):
    xbmc.executebuiltin('Skin.Reset(Lumen.Recent.Path)')  # the old single row (before films and TV were split)
    for kind, name in (('movie', 'Movie'), ('tv', 'TV')):
        ids = [i for i in items if i[0] == kind]
        if not ids:
            xbmc.executebuiltin('Skin.Reset(Lumen.Recent.%s.Path)' % name)
            continue
        paths = ['plugin://plugin.video.themoviedb.helper/?info=details&tmdb_type=%s&tmdb_id=%s' % i for i in ids]
        path = 'plugin://script.skinvariables/?info=get_filter_dir&&' + '&&'.join(quote_plus(p) for p in paths)
        xbmc.executebuiltin('Skin.SetString(Lumen.Recent.%s.Path,"%s")' % (name, path))


def trim(items):
    """Keep the newest KEEP of each kind, in order."""
    count, out = {}, []
    for i in items:
        count[i[0]] = count.get(i[0], 0) + 1
        if count[i[0]] <= KEEP:
            out.append(i)
    return out


def from_paths(paths):
    for path in paths:
        kind = re.search(r'tmdb_type=(movie|tv)', path or '')
        tmdb_id = re.search(r'tmdb_id=(\d+)', path or '')
        if kind and tmdb_id:
            return kind.group(1), tmdb_id.group(1)
    return None, None


def main(args):
    action = args[0] if args else ''
    if action == 'addpath':
        kind, tmdb_id = from_paths(args[1:])
        if kind:
            args = ['add', kind, tmdb_id]
            action = 'add'
    if action == 'add' and len(args) >= 3:
        kind, tmdb_id = TYPES.get(args[1]), args[2].strip()
        if not kind or not tmdb_id.isdigit():
            return
        items = [(kind, tmdb_id)] + [i for i in load() if i != (kind, tmdb_id)]
        save(trim(items))
    elif action == 'clear':
        only = TYPES.get(args[1]) if len(args) > 1 else None
        save([i for i in load() if only and i[0] != only])
    elif action == 'refresh':
        publish(load())


if __name__ == '__main__':
    main(sys.argv[1:])
