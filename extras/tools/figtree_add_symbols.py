"""Copy the symbols Lumen's labels use but Figtree lacks from Inter into the Figtree files (both are SIL OFL 1.1;
Figtree declares no Reserved Font Name). Run from the skin root with fontTools installed:
    python extras/tools/figtree_add_symbols.py
Re-running is safe: characters Figtree already has are skipped."""
from fontTools.ttLib import TTFont
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.transformPen import TransformPen

CHARS = "\u2304\u02c5\u25bc\u2605\u2606\u2012\u2007\u2009\u202f"   # ⌄ ˅ ▼ ★ ☆ ‒ figure/thin/narrow spaces
PAIRS = {"Light": "Light", "Regular": "Regular", "SemiBold": "Bold", "Bold": "Bold"}  # Figtree weight <- Inter weight

for fig_w, inter_w in PAIRS.items():
    path = "fonts/Figtree-%s.ttf" % fig_w
    fig, src = TTFont(path), TTFont("fonts/Inter-%s.ttf" % inter_w)
    scale = fig["head"].unitsPerEm / src["head"].unitsPerEm
    # match Inter's symbol height to Figtree by x-height so the arrow sits like a lowercase letter
    xh = fig["OS/2"].sxHeight / (src["OS/2"].sxHeight * scale) if fig["OS/2"].sxHeight and src["OS/2"].sxHeight else 1.0
    s = scale * xh
    fcmap, scmap, sgs = fig.getBestCmap(), src.getBestCmap(), src.getGlyphSet()
    order, added = fig.getGlyphOrder(), []
    for ch in CHARS:
        cp = ord(ch)
        if cp in fcmap or cp not in scmap: continue
        sname = scmap[cp]; name = "lumen_uni%04X" % cp
        pen = TTGlyphPen(None)
        sgs[sname].draw(TransformPen(pen, (s, 0, 0, s, 0, 0)))
        glyph = pen.glyph()
        fig["glyf"][name] = glyph
        glyph.recalcBounds(fig["glyf"])
        adv = round(src["hmtx"][sname][0] * s)
        fig["hmtx"][name] = (adv, getattr(glyph, "xMin", 0) or 0)
        if name not in order: order.append(name)
        added.append(ch)
        for t in fig["cmap"].tables:
            if t.isUnicode(): t.cmap[cp] = name
    order = list(dict.fromkeys(order)); fig.setGlyphOrder(order); fig["glyf"].glyphOrder = order
    fig["maxp"].numGlyphs = len(order)
    if "post" in fig and fig["post"].formatType == 2.0: fig["post"].extraNames = []  # rebuilt from glyph order
    fig.save(path)
    print(path, "added", " ".join("U+%04X" % ord(c) for c in added) or "nothing")
