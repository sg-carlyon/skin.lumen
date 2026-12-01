"""One-off patch (kept for the record): Movies, TV shows and Library open in-place pill sub-menus on the glass home.

Replaces the Library list (9200) with a centred grouplist of pill buttons shared by all three sub-menus.
Run from the repo root: python .github/art/patch_sub_menus.py
"""
import re
import xml.dom.minidom
from xml.sax.saxutils import escape

P = "1080i/Includes_Lumen_Glass.xml"
s = open(P, encoding="utf-8").read()
POV = "plugin://plugin.video.pov/?"
OPEN_LIST = "RunScript(special://skin/extras/scripts/open_list.py,%s)"

SUBS = {
    "library": (9201, [
        ("My movies", "ActivateWindow(Videos,videodb://movies/titles/,return)", "Movies in your own library"),
        ("My TV shows", "ActivateWindow(Videos,videodb://tvshows/titles/,return)", "TV shows in your own library"),
        ("Music", "ActivateWindow(Music,library://music/artists.xml/,return)", "Your music, by artist"),
    ]),
    "movies": (9211, [
        ("Search", 'ActivateWindow(Videos,"%sname=Search&iconImage=search_movie.png&mode=search_history&action=movie",return)' % POV, "Find any movie by title"),
        ("Trending", 'ActivateWindow(Videos,"%sname=32458&iconImage=trending.png&mode=build_movie_list&action=trakt_movies_trending",return)' % POV, "What everyone's watching right now"),
        ("Popular", 'ActivateWindow(Videos,"%sname=32459&iconImage=popular.png&mode=build_movie_list&action=tmdb_movies_popular",return)' % POV, "Popular right now on TMDb"),
        ("New releases", 'ActivateWindow(Videos,"%sname=32461&iconImage=dvd.png&mode=build_movie_list&action=tmdb_movies_latest_releases",return)' % POV, "Recently out to stream or rent"),
        ("Genres", 'ActivateWindow(Videos,"%sname=32470&iconImage=genres.png&mode=navigator.genres&menu_type=movie",return)' % POV, "Browse by genre"),
        ("In progress", 'ActivateWindow(Videos,"%sname=32476&iconImage=player.png&mode=build_movie_list&action=in_progress_movies",return)' % POV, "Pick up where you left off"),
        ("More", OPEN_LIST % (POV + "name=32028&iconImage=movies.png&mode=navigator.main&action=MovieList"), "Everything in POV's Movies menu"),
    ]),
    "tvshows": (9221, [
        ("Search", 'ActivateWindow(Videos,"%sname=Search&iconImage=search_tv.png&mode=search_history&action=tvshow",return)' % POV, "Find any TV show by title"),
        ("Next episodes", 'ActivateWindow(Videos,"%sname=32483&iconImage=next_episodes.png&mode=build_next_episode",return)' % POV, "The next episode of each show you're watching"),
        ("Trending", 'ActivateWindow(Videos,"%sname=32458&iconImage=trending.png&mode=build_tvshow_list&action=trakt_tv_trending",return)' % POV, "What everyone's watching right now"),
        ("Popular", 'ActivateWindow(Videos,"%sname=32459&iconImage=popular.png&mode=build_tvshow_list&action=tmdb_tv_popular",return)' % POV, "Popular right now on TMDb"),
        ("Genres", 'ActivateWindow(Videos,"%sname=32470&iconImage=genres.png&mode=navigator.genres&menu_type=tvshow",return)' % POV, "Browse by genre"),
        ("In progress", 'ActivateWindow(Videos,"%sname=32481&iconImage=in_progress_tvshow.png&mode=build_tvshow_list&action=in_progress_tvshows",return)' % POV, "Shows you're part-way through"),
        ("More", OPEN_LIST % (POV + "name=32029&iconImage=tv.png&mode=navigator.main&action=TVShowList"), "Everything in POV's TV shows menu"),
    ]),
}

# 1. tiles open their sub-menu on the first pill
def tile(action_old, sub):
    global s
    first = SUBS[sub][0]
    new = "<onclick>SetProperty(Lumen.Sub,%s,Home)</onclick>\n            <onclick>SetFocus(%d)</onclick>" % (sub, first)
    assert s.count(action_old) == 1, action_old[:60]
    s = s.replace(action_old, new)

tile('<onclick>RunScript(special://skin/extras/scripts/open_list.py,plugin://plugin.video.pov/?name=32028&amp;iconImage=movies.png&amp;mode=navigator.main&amp;action=MovieList)</onclick>', "movies")
tile('<onclick>RunScript(special://skin/extras/scripts/open_list.py,plugin://plugin.video.pov/?name=32029&amp;iconImage=tv.png&amp;mode=navigator.main&amp;action=TVShowList)</onclick>', "tvshows")
old_lib = "<onclick>SetProperty(Lumen.Sub,library,Home)</onclick>\n            <onclick>SetFocus(9200)</onclick>"
assert s.count(old_lib) == 1
s = s.replace(old_lib, "<onclick>SetProperty(Lumen.Sub,library,Home)</onclick>\n            <onclick>SetFocus(9201)</onclick>")

# 2. the description line follows the focused pill
desc = "".join('        <value condition="Control.HasFocus(%d)">%s</value>\n' % (first + i, escape(d))
               for sub, (first, items) in SUBS.items() for i, (_, _, d) in enumerate(items))
old_var = re.search(r'    <variable name="Lumen_Glass_Desc_Line">\n.*?    </variable>\n', s, re.S).group(0)
s = s.replace(old_var, '    <variable name="Lumen_Glass_Desc_Line">\n' + desc +
              '        <value condition="!String.IsEmpty(Window(Home).Property(Lumen.Sub))"></value>\n'
              '        <value>$INFO[Container(9100).ListItem.Property(desc)]</value>\n    </variable>\n')

# 3. the pill row itself
buttons = ""
for sub, (first, items) in SUBS.items():
    for i, (label, action, _) in enumerate(items):
        buttons += '''                <control type="button" id="%d">
                    <include>Lumen_Sub_Pill</include>
                    <label>%s</label>
                    <onclick>ClearProperty(Lumen.Sub,Home)</onclick>
                    <onclick>%s</onclick>
                    <visible>String.IsEqual(Window(Home).Property(Lumen.Sub),%s)</visible>
                </control>
''' % (first + i, escape(label), escape(action), sub)
grouplist = '''            <!-- Library / Movies / TV shows sub-menus: a centred row of pills in the name row's place; Back, up or down return to the menu -->
            <control type="grouplist" id="9200">
                <left>60</left><top>795</top><width>1800</width><height>48</height>
                <orientation>horizontal</orientation>
                <align>center</align>
                <itemgap>10</itemgap>
                <visible allowhiddenfocus="true">!String.IsEmpty(Window(Home).Property(Lumen.Sub))</visible>
                <animation effect="fade" start="0" end="100" time="320" delay="100" tween="sine" easing="out">Visible</animation>
                <animation effect="slide" start="0,14" end="0,0" time="320" delay="100" tween="sine" easing="out">Visible</animation>
                <animation effect="fade" start="100" end="0" time="220" tween="sine" easing="in">Hidden</animation>
                <onback>ClearProperty(Lumen.Sub,Home)</onback>
                <onback>SetFocus(9100)</onback>
                <onup>ClearProperty(Lumen.Sub,Home)</onup>
                <onup>SetFocus(9100)</onup>
                <ondown>ClearProperty(Lumen.Sub,Home)</ondown>
                <ondown>SetFocus(9100)</ondown>
%s            </control>
''' % buttons
start = s.index("            <!-- Library sub-menu: takes the name row's place")
end = s.index("            <include>Lumen_Glass_Corner</include>", start)
s = s[:start] + grouplist + "\n" + s[end:]

# 4. pill button style (the home's white focus pill)
pill = '''    <include name="Lumen_Sub_Pill">
        <width>auto</width>
        <height>48</height>
        <textoffsetx>28</textoffsetx>
        <aligny>center</aligny>
        <font>font_midi_bold</font>
        <textcolor>80FFFFFF</textcolor>
        <focusedcolor>FF0C0F14</focusedcolor>
        <texturefocus colordiffuse="FFF4F6F9" border="24">lumen/glass/pill.png</texturefocus>
        <texturenofocus />
    </include>

'''
s = s.replace('    <variable name="Lumen_Glass_Desc_Line">', pill + '    <variable name="Lumen_Glass_Desc_Line">', 1)

xml.dom.minidom.parseString(s.encode("utf-8"))
open(P, "w", encoding="utf-8").write(s)
print("sub-menus:", {k: len(v[1]) for k, v in SUBS.items()})
