"""Generate the black glass home textures into media/lumen/glass/ (run from the repo root: python .github/art/make_glass.py).

Everything is drawn white (or near-black for the side fades) with alpha, and coloured in the skin with colordiffuse.
"""
import math
import os

from PIL import Image, ImageDraw, ImageFilter

OUT = os.path.join("media", "lumen", "glass")
os.makedirs(OUT, exist_ok=True)


def white_alpha(alpha, path):
    Image.merge("RGBA", (Image.new("L", alpha.size, 255),) * 3 + (alpha,)).save(os.path.join(OUT, path), optimize=True)


def smoothstep(e0, e1, x):
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


def radial(w, h, cy, fn):
    a = Image.new("L", (w, h))
    px = a.load()
    for y in range(h):
        for x in range(w):
            dx = (x - w * .5) / (w * .5)
            dy = (y - h * cy) / (h * .5)
            px[x, y] = int(round(255 * fn(math.sqrt(dx * dx + dy * dy))))
    return a


def vertical(h, fn, w=4):
    a = Image.new("L", (w, h))
    px = a.load()
    for y in range(h):
        v = int(round(255 * fn(y / h)))
        for x in range(w):
            px[x, y] = v
    return a


def rounded(size, r, top, bottom, border, highlight=None, scale=4):
    w, h = size[0] * scale, size[1] * scale
    grad = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(grad)
    for y in range(h):
        t = y / (h - 1)
        c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(4))
        d.line([(0, y), (w, y)], fill=c)
    mask = Image.new("L", (w, h))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), r * scale, fill=255)
    out = Image.new("RGBA", (w, h))
    out.paste(grad, (0, 0), mask)
    ImageDraw.Draw(out).rounded_rectangle((0, 0, w - 1, h - 1), r * scale, outline=border, width=int(1.4 * scale))
    if highlight:
        hi = Image.new("RGBA", (w, h))
        ImageDraw.Draw(hi).rounded_rectangle((int(1.5 * scale), int(1.5 * scale), w - 1 - int(1.5 * scale), h // 2),
                                             (r - 1) * scale, outline=highlight, width=int(1.2 * scale))
        cut = Image.new("L", (w, h))
        ImageDraw.Draw(cut).rectangle((0, 0, w, int(r * .9 * scale)), fill=255)
        out = Image.alpha_composite(out, Image.composite(hi, Image.new("RGBA", (w, h)), cut))
    return out.resize(size, Image.LANCZOS)


def a(v):
    return int(round(255 * v))


# room glow (coloured per menu item) and the room's dark edges
white_alpha(radial(960, 540, .36, lambda r: math.exp(-3.0 * (r / .78) ** 2) * (1 - smoothstep(.72, 1.0, r / .78))), "glow.png")
vig = radial(960, 540, .45, lambda r: .72 * min(1.0, max(0.0, (r - .35) / .65)))
Image.merge("RGBA", (Image.new("L", (960, 540), 0),) * 3 + (vig,)).save(os.path.join(OUT, "vignette.png"), optimize=True)

# side fades so the outer columns melt into the room
sw = 280
sf = Image.new("L", (sw, 8))
for x in range(sw):
    for y in range(8):
        sf.putpixel((x, y), int(255 * .9 * (1 - x / sw) ** 1.6))
Image.merge("RGBA", (Image.new("L", (sw, 8), 7), Image.new("L", (sw, 8), 9), Image.new("L", (sw, 8), 12), sf)).save(os.path.join(OUT, "sidefade.png"))

# black glass floor, its lit edge, the colour pool and the reflection fade
white_alpha(vertical(256, lambda t: .07 + (.015 - .07) * t / .3 if t < .3 else (.015 * (1 - (t - .3) / .3) if t < .6 else 0)), "floor.png")
edge = Image.new("L", (512, 2))
for x in range(512):
    for y in range(2):
        edge.putpixel((x, y), a(.35 * (1 - abs(x - 256) / 256)))
white_alpha(edge, "edge.png")
spot = Image.new("L", (520, 120))
ImageDraw.Draw(spot).ellipse((30, 30, 490, 90), fill=140)
white_alpha(spot.filter(ImageFilter.GaussianBlur(18)), "spot.png")
white_alpha(vertical(256, lambda t: .58 * max(0.0, 1 - t / .55) ** 1.3), "reflmask.png")

# smoked glass capsule, its shadow, the chips, the divider and the focus pill (9-slice textures)
rounded((200, 200), 29, (255, 255, 255, a(.055)), (255, 255, 255, a(.02)), (255, 255, 255, a(.09)), (255, 255, 255, a(.12))).save(os.path.join(OUT, "capsule.png"))
sh = Image.new("L", (260, 260))
ImageDraw.Draw(sh).rounded_rectangle((40, 52, 220, 232), 30, fill=a(.55))
Image.merge("RGBA", (Image.new("L", (260, 260), 0),) * 3 + (sh.filter(ImageFilter.GaussianBlur(20)),)).save(os.path.join(OUT, "capsule_shadow.png"))
rounded((120, 36), 18, (255, 255, 255, a(.045)), (255, 255, 255, a(.045)), (255, 255, 255, a(.08))).save(os.path.join(OUT, "chip.png"))
rounded((120, 36), 18, (255, 180, 40, a(.07)), (255, 180, 40, a(.07)), (255, 190, 60, a(.22))).save(os.path.join(OUT, "chip_warn.png"))
Image.new("RGBA", (2, 8), (255, 255, 255, a(.12))).save(os.path.join(OUT, "bar.png"))
pill = Image.new("RGBA", (384, 192))
ImageDraw.Draw(pill).rounded_rectangle((0, 0, 383, 191), 96, fill=(255, 255, 255, 255))
pill.resize((96, 48), Image.LANCZOS).save(os.path.join(OUT, "pill.png"))
# dialog rim: Arctic Fuse's dialog shape (64 px, ~20 px corners) with a capsule-style lit top edge
S = 8
rim = Image.new("L", (64 * S, 64 * S))
ImageDraw.Draw(rim).rounded_rectangle((0, 0, 64 * S - 1, 64 * S - 1), 20 * S, outline=255, width=int(1.2 * S))
fade = Image.new("L", (64 * S, 64 * S))
for y in range(64 * S):
    t = y / (64 * S)
    ImageDraw.Draw(fade).line([(0, y), (64 * S, y)], fill=int(255 * (1.0 if t < .25 else max(.45, 1 - (t - .25) * 1.4))))
from PIL import ImageChops
white_alpha(ImageChops.multiply(rim, fade).resize((64, 64), Image.LANCZOS), "dialog-rim.png")
# Lumen's default dialog backdrop: smoked black with a faint cool sheen at the top (under dialog_overlay this reads like the capsule)
bw = 720
bd = Image.new("RGB", (bw, bw))
px = bd.load()
for y in range(bw):
    for x in range(bw):
        t = y / bw
        dx = (x - bw * .5) / (bw * .5)
        sheen = math.exp(-((t / .38) ** 2) - (dx / 1.1) ** 2)
        px[x, y] = (int(14 + 26 * sheen), int(16 + 28 * sheen), int(21 + 33 * sheen))
# same rounded corners as Arctic Fuse's backdrops
bd.putalpha(Image.open(os.path.join("extras", "backgrounds", "dialogs", "classic_blur.png")).getchannel("A"))
bd.save(os.path.join("extras", "backgrounds", "dialogs", "lumen_blur.png"), optimize=True)
# Lumen's wallpaper for screens without artwork: the home's room colour with a faint cool glow at the top
ww, wh = 960, 540
wp = Image.new("RGB", (ww, wh))
px = wp.load()
for y in range(wh):
    for x in range(ww):
        dx = (x - ww * .5) / (ww * .62)
        dy = (y - wh * .18) / (wh * .75)
        g = math.exp(-2.2 * (dx * dx + dy * dy))
        px[x, y] = (int(7 + 9 * g), int(9 + 12 * g), int(12 + 17 * g))
wp.resize((1920, 1080), Image.BICUBIC).save(os.path.join("extras", "backgrounds", "blur", "lumen_blur.jpg"), quality=95)
print("glass textures written to", OUT)
