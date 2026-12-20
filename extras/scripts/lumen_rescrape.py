"""Lumen "Rescrape" (info page): a fresh POV search that lists every link.

    RunScript(special://skin/extras/scripts/lumen_rescrape.py,movie,<tmdb_id>)
    RunScript(special://skin/extras/scripts/lumen_rescrape.py,episode,<show tmdb_id>,<season>,<episode>)

Does what POV's own "Clear and rescrape" option does (modules/dialogs.py clear_and_rescrape), plus its other two
rescrape options at once:
  1. deletes POV's saved scraper results for this film / show (providerscache.db, table results_data), so every
     scraper really searches again instead of returning what it found earlier;
  2. starts POV's play_media with autoplay=false (always ends on the link list), prescrape=false (full search,
     not the quick first pass), disabled_ignored=true (scrapers switched off in POV are used too, with POV's
     doubled timeout) and ignore_scrape_filters=true (no quality / size / language filters).
"""
import sqlite3
import sys

import xbmc
import xbmcvfs

DB = "special://profile/addon_data/plugin.video.pov/providerscache.db"
POV = "plugin://plugin.video.pov/?mode=play_media"


def log(msg, level=xbmc.LOGINFO):
    xbmc.log("lumen_rescrape: %s" % msg, level)


def clear_saved_results(mediatype, tmdb_id):
    path = xbmcvfs.translatePath(DB)
    if not xbmcvfs.exists(path):
        return 0
    try:
        con = sqlite3.connect(path, timeout=5)
        try:
            cur = con.execute("DELETE FROM results_data WHERE db_type = ? AND tmdb_id = ?", (mediatype, tmdb_id))
            con.commit()
            return cur.rowcount
        finally:
            con.close()
    except sqlite3.Error as e:              # never block the search: POV just uses its saved results then
        log("could not clear saved results: %s" % e, xbmc.LOGWARNING)
        return -1


def main(args):
    if len(args) < 2 or args[0] not in ("movie", "episode") or not args[1].isdigit():
        log("bad arguments %r" % (args,), xbmc.LOGWARNING)
        return
    mediatype, tmdb_id = args[0], args[1]
    url = "%s&mediatype=%s&tmdb_id=%s" % (POV, mediatype, tmdb_id)
    if mediatype == "episode":
        if len(args) < 4 or not args[2].isdigit() or not args[3].isdigit():
            log("episode needs season and episode %r" % (args,), xbmc.LOGWARNING)
            return
        url += "&season=%s&episode=%s" % (args[2], args[3])
    url += "&autoplay=false&prescrape=false&disabled_ignored=true&ignore_scrape_filters=true"
    deleted = clear_saved_results(mediatype, tmdb_id)
    log("%s %s: cleared %d saved results, searching again" % (mediatype, tmdb_id, deleted))
    xbmc.executebuiltin("RunPlugin(%s)" % url)


if __name__ == "__main__":
    main([a.strip() for a in sys.argv[1:]])
