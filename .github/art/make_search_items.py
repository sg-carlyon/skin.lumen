"""Regenerate the 20 static result items in 1080i/Includes_Lumen_Search.xml (Lumen_Search_Service_Items).
python .github/art/make_search_items.py          rewrite them
python .github/art/make_search_items.py --check  fail if the file is out of date (CI)"""
import os
import re
import sys

N = 20
FILE = os.path.join(os.path.dirname(__file__), '..', '..', '1080i', 'Includes_Lumen_Search.xml')
PROP = 'Window(Home).Property(Lumen.S.%d.%s)'


def item(n):
    p = lambda f: '$INFO[%s]' % (PROP % (n, f))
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
            <onclick>RunScript(special://skin/extras/scripts/recent_search.py,add,{p("Type")},{p("Id")})</onclick>
            <onclick condition="String.IsEqual({PROP % (n, "Type")},tv)">ActivateWindow(Videos,"plugin://plugin.video.themoviedb.helper/?info=seasons&amp;tmdb_type=tv&amp;tmdb_id={p("Id")}",return)</onclick>
            <onclick condition="String.IsEqual({PROP % (n, "Type")},movie)">SetProperty(Lumen.S.OpenInfo,{p("Id")},Home)</onclick>
            <visible>Integer.IsGreaterOrEqual(Window(Home).Property(Lumen.S.Count),{n})</visible>
        </item>'''


def main():
    src = open(FILE, encoding='utf-8').read()
    block = '    <include name="Lumen_Search_Service_Items">\n%s\n    </include>' % '\n'.join(item(n) for n in range(1, N + 1))
    new, count = re.subn(r'    <include name="Lumen_Search_Service_Items">.*?\n    </include>', lambda m: block, src, flags=re.S)
    assert count == 1
    if '--check' in sys.argv:
        sys.exit(0 if new == src else 'Includes_Lumen_Search.xml is out of date: run .github/art/make_search_items.py')
    open(FILE, 'w', encoding='utf-8').write(new)


if __name__ == '__main__':
    main()
