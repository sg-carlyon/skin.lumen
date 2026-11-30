"""One-off patch (kept for the record): Library opens an in-place sub-menu on the black glass home."""
import xml.dom.minidom

P = "1080i/Includes_Lumen_Glass.xml"
s = open(P, encoding="utf-8").read()


def rep(a, b, count=1):
    global s
    assert a in s, "missing: " + a[:80]
    s = s.replace(a, b, count) if count else s.replace(a, b)


OPEN = "String.IsEqual(Window(Home).Property(Lumen.Sub),library)"
CLOSED = "String.IsEmpty(Window(Home).Property(Lumen.Sub))"

# Library: open the sub-menu instead of the pop-up chooser
rep("<onclick>RunScript(special://profile/scripts/library_menu.py)</onclick>",
    "<onclick>SetProperty(Lumen.Sub,library,Home)</onclick>\n            <onclick>SetFocus(9200)</onclick>")

# the carousel's name row steps aside while a sub-menu is open
fade = ('\n                        <animation effect="fade" start="100" end="0" time="250" tween="sine" easing="in">Hidden</animation>'
        '\n                        <animation effect="fade" start="0" end="100" time="300" delay="120" tween="sine" easing="out">Visible</animation>')
for label in ('<font>font_midi</font>\n                        <textcolor>80FFFFFF</textcolor>\n                        <label>$INFO[ListItem.Label]</label>',
              '<font>font_midi</font>\n                        <textcolor>2EFFFFFF</textcolor>\n                        <label>/</label>'):
    rep(label, label + "\n                        <visible>%s</visible>%s" % (CLOSED, fade), 0)
rep('<control type="group">\n                        <animation effect="fade" start="0" end="100" time="300" delay="120" tween="sine" easing="out">Focus</animation>',
    '<control type="group">\n                        <visible>%s</visible>%s\n                        <animation effect="fade" start="0" end="100" time="300" delay="120" tween="sine" easing="out">Focus</animation>' % (CLOSED, fade))

# description line follows the sub-menu while it is open
rep("<label>$INFO[Container(9100).ListItem.Property(desc)]</label>", "<label>$VAR[Lumen_Glass_Desc_Line]</label>")
rep("    <variable name=\"Lumen_Glass_AmPm\">",
    "    <variable name=\"Lumen_Glass_Desc_Line\">\n"
    "        <value condition=\"%s\">$INFO[Container(9200).ListItem.Property(desc)]</value>\n"
    "        <value>$INFO[Container(9100).ListItem.Property(desc)]</value>\n"
    "    </variable>\n\n    <variable name=\"Lumen_Glass_AmPm\">" % OPEN)

SUB = '''
            <!-- Library sub-menu: takes the name row's place under the carousel; Back, up or down return to the menu -->
            <control type="list" id="9200">
                <left>510</left><top>795</top><width>900</width><height>48</height>
                <orientation>horizontal</orientation>
                <scrolltime tween="sine" easing="inout">300</scrolltime>
                <visible>%(open)s</visible>
                <animation effect="fade" start="0" end="100" time="320" delay="100" tween="sine" easing="out">Visible</animation>
                <animation effect="slide" start="0,14" end="0,0" time="320" delay="100" tween="sine" easing="out">Visible</animation>
                <animation effect="fade" start="100" end="0" time="220" tween="sine" easing="in">Hidden</animation>
                <onback>ClearProperty(Lumen.Sub,Home)</onback>
                <onback>SetFocus(9100)</onback>
                <onup>ClearProperty(Lumen.Sub,Home)</onup>
                <onup>SetFocus(9100)</onup>
                <ondown>ClearProperty(Lumen.Sub,Home)</ondown>
                <ondown>SetFocus(9100)</ondown>
                <content>
                    <item>
                        <label>My films</label>
                        <onclick>ClearProperty(Lumen.Sub,Home)</onclick>
                        <onclick>ActivateWindow(Videos,videodb://movies/titles/,return)</onclick>
                        <property name="desc">Films in your own library</property>
                    </item>
                    <item>
                        <label>My TV shows</label>
                        <onclick>ClearProperty(Lumen.Sub,Home)</onclick>
                        <onclick>ActivateWindow(Videos,videodb://tvshows/titles/,return)</onclick>
                        <property name="desc">TV shows in your own library</property>
                    </item>
                    <item>
                        <label>Music</label>
                        <onclick>ClearProperty(Lumen.Sub,Home)</onclick>
                        <onclick>ActivateWindow(Music,library://music/artists.xml/,return)</onclick>
                        <property name="desc">Your music, by artist</property>
                    </item>
                </content>
                <itemlayout width="300" height="48">
                    <control type="label">
                        <width>300</width><height>48</height>
                        <align>center</align><aligny>center</aligny>
                        <font>font_midi</font>
                        <textcolor>99FFFFFF</textcolor>
                        <label>$INFO[ListItem.Label]</label>
                    </control>
                </itemlayout>
                <focusedlayout width="300" height="48">
                    <control type="image">
                        <left>22</left><width>256</width><height>48</height>
                        <texture colordiffuse="FFF4F6F9" border="24">lumen/glass/pill.png</texture>
                        <animation effect="zoom" start="92" end="100" center="auto" time="220" tween="sine" easing="out">Focus</animation>
                    </control>
                    <control type="label">
                        <width>300</width><height>48</height>
                        <align>center</align><aligny>center</aligny>
                        <font>font_midi_bold</font>
                        <textcolor>FF0C0F14</textcolor>
                        <label>$INFO[ListItem.Label]</label>
                    </control>
                </focusedlayout>
            </control>
''' % {"open": OPEN}
rep("\n            <include>Lumen_Glass_Corner</include>", SUB + "\n            <include>Lumen_Glass_Corner</include>")
xml.dom.minidom.parseString(s.encode("utf-8"))
open(P, "w", encoding="utf-8").write(s)
print("Library sub-menu added")
