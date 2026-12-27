"""Regenerate the static items in 1080i/Includes_Lumen_Search.xml: the 20 search results (Lumen_Search_Service_Items)
and the 8 Recently searched titles (Lumen_Search_Recent_Items).
python .github/art/make_search_items.py          rewrite them
python .github/art/make_search_items.py --check  fail if the file is out of date (CI)"""
import os
import re
import sys

N = 20          # search results (Lumen.S.<n>.*)
N_RECENT = 8    # Recently searched (Lumen.R.<n>.*), the service keeps 8 of each kind
FILE = os.path.join(os.path.dirname(__file__), '..', '..', '1080i', 'Includes_Lumen_Search.xml')


def item(n, pre='Lumen.S', row=501):
    prop = lambda f: 'Window(Home).Property(%s.%d.%s)' % (pre, n, f)
    p = lambda f: '$INFO[%s]' % prop(f)
    is_tv = 'String.IsEqual(%s,tv)' % prop('Type')
    is_movie = 'String.IsEqual(%s,movie)' % prop('Type')
    # The service records the pick (Lumen.S.Picked: no add-on start per click). A show opens its seasons; a film sets
    # Lumen.S.OpenInfo and the hidden list 508 shows its info page. Lumen.Busy (set last) shows the busy capsule and
    # makes List_Core ignore more clicks until the page is up (Timers.xml lumen_busy_*).
    return f'''        <item>
            <label>{p("Title")}</label>
            <label2>{p("Year")}</label2>
            <icon>{p("Poster")}</icon>
            <thumb>{p("Poster")}</thumb>
            <property name="override_poster">{p("Poster")}</property>
            <property name="fanart_image">{p("Fanart")}</property>
            <property name="tmdb_id">{p("Id")}</property>
            <property name="tmdb_type">{p("Type")}</property>
            <property name="lumen_year">{p("Year")}</property>
            <property name="lumen_genre">{p("Genre")}</property>
            <property name="lumen_rating">{p("Rating")}</property>
            <property name="lumen_plot">{p("Plot")}</property>
            <onclick>SetProperty(Lumen.S.Picked,{p("Type")}:{p("Id")},Home)</onclick>
            <onclick condition="{is_tv}">ActivateWindow(Videos,"plugin://plugin.video.themoviedb.helper/?info=seasons&amp;tmdb_type=tv&amp;tmdb_id={p("Id")}",return)</onclick>
            <onclick condition="{is_movie}">SetProperty(Lumen.S.OpenFrom,{row},Home)</onclick>
            <onclick condition="{is_movie}">SetProperty(Lumen.S.OpenInfo,{p("Id")},Home)</onclick>
            <onclick>SetProperty(Lumen.BusyTitle,$ESCINFO[{prop("Title")}],Home)</onclick>
            <onclick>ClearProperty(Lumen.BusySub,Home)</onclick>
            <onclick condition="{is_tv}">SetProperty(Lumen.Busy,open,Home)</onclick>
            <onclick condition="{is_movie}">SetProperty(Lumen.Busy,info,Home)</onclick>
            <visible>Integer.IsGreaterOrEqual(Window(Home).Property({pre}.Count),{n})</visible>
        </item>'''


def block(name, items):
    return '    <include name="%s">\n%s\n    </include>' % (name, '\n'.join(items))


def main():
    src = open(FILE, encoding='utf-8').read()
    new = src
    for name, items in (('Lumen_Search_Service_Items', [item(n) for n in range(1, N + 1)]),
                        ('Lumen_Search_Recent_Items', [item(n, 'Lumen.R', 509) for n in range(1, N_RECENT + 1)])):
        new, count = re.subn(r'    <include name="%s">.*?\n    </include>' % name, lambda m: block(name, items), new,
                             flags=re.S)
        assert count == 1, name
    if '--check' in sys.argv:
        sys.exit(0 if new == src else 'Includes_Lumen_Search.xml is out of date: run .github/art/make_search_items.py')
    open(FILE, 'w', encoding='utf-8').write(new)


if __name__ == '__main__':
    main()
