#!/usr/bin/env python3
"""ASTRAL AGE procedural pilot renderer.

Builds a 60 second vertical (540x960 rendered, upscaled to 1080x1920)
80s New Age space magic fantasy video from nothing but code: every pixel
is drawn by this program (numpy + PIL), every sound is synthesised by
audio.py. No borrowed footage, art, music or characters. Deterministic:
same seed, same frames, every run.

Eight shots of 7.5 s, one story: a hooded traveller meets a sigil gate,
crosses crystal and chrome country, steps through a portal, and stands
on an alien ridge at the end, remembered from the first shot.
"""
import math
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 540, 960
FPS = 24
SHOT = 7.5
NSHOTS = 8
DUR = SHOT * NSHOTS
NFRAMES = int(DUR * FPS)
SEED = 7

rng = np.random.default_rng(SEED)


# ---------------------------------------------------------------- helpers
def to_pil(arr):
    """float RGB(A) 0..1 -> PIL image."""
    if arr.shape[2] == 4:
        return Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8), "RGBA")
    return Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8), "RGB")


def from_pil(img):
    return np.asarray(img).astype(np.float32) / 255.0


def blur(arr, radius):
    img = to_pil(arr)
    return from_pil(img.filter(ImageFilter.GaussianBlur(radius)))


def alpha_over(dst, src):
    """src RGBA float over dst RGB float, in place style (returns new)."""
    a = src[..., 3:4]
    return src[..., :3] * a + dst * (1.0 - a)


def add_glow(dst, src, strength=1.0):
    """Additive blend of an RGBA layer's colour (glow pass)."""
    a = src[..., 3:4]
    return np.clip(dst + src[..., :3] * a * strength, 0, 1)


def translate(layer, dx, dy):
    """Shift an RGBA layer by (dx, dy) pixels, zero padded."""
    out = np.zeros_like(layer)
    h, w = layer.shape[:2]
    x0, x1 = max(0, dx), min(w, w + dx)
    y0, y1 = max(0, dy), min(h, h + dy)
    sx0, sx1 = max(0, -dx), min(w, w - dx)
    sy0, sy1 = max(0, -dy), min(h, h - dy)
    if x1 > x0 and y1 > y0:
        out[y0:y1, x0:x1] = layer[sy0:sy1, sx0:sx1]
    return out


def scale_layer(layer, factor):
    """Scale an RGBA sprite (its own size), return the scaled sprite."""
    img = to_pil(layer)
    nw, nh = max(1, int(img.width * factor)), max(1, int(img.height * factor))
    return from_pil(img.resize((nw, nh), Image.LANCZOS))


def rotate_layer(layer, angle):
    """Rotate an RGBA sprite about its own centre, keep its size."""
    img = to_pil(layer)
    return from_pil(img.rotate(angle, resample=Image.BICUBIC, expand=False))


def hexcol(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def hexcolf(h):
    return tuple(v / 255.0 for v in hexcol(h))


def vgrad(h, w, top, bottom):
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    top = np.array(hexcolf(top), dtype=np.float32)
    bot = np.array(hexcolf(bottom), dtype=np.float32)
    return np.broadcast_to(top * (1 - t) + bot * t, (h, w, 3)).copy()


def blob(canvas, cx, cy, rx, ry, colour, peak):
    """Add a soft elliptical gaussian blob to an RGB canvas."""
    yy, xx = np.mgrid[0:canvas.shape[0], 0:canvas.shape[1]].astype(np.float32)
    g = np.exp(-(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2))
    c = np.array(hexcolf(colour), dtype=np.float32)
    canvas += g[..., None] * c * peak
    return canvas


# ---------------------------------------------------------------- assets
def make_nebula(palette):
    """Cloudy nebula sky, 540x960 RGB float."""
    base = vgrad(H, W, palette["top"], palette["bottom"])
    for _ in range(46):
        cx = float(rng.uniform(-80, W + 80))
        cy = float(rng.uniform(-80, H + 80))
        rx = float(rng.uniform(60, 260))
        ry = float(rng.uniform(40, 180))
        col = palette["clouds"][int(rng.integers(0, len(palette["clouds"])))]
        blob(base, cx, cy, rx, ry, col, float(rng.uniform(0.10, 0.30)))
    base = np.clip(base, 0, 1)
    base = blur(base, 2.0)
    # fine grain so the sky is not banded
    base += rng.normal(0, 0.012, base.shape).astype(np.float32)
    return np.clip(base, 0, 1)


def make_stars(n=650, bright=1.0):
    """Transparent starfield RGBA."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for _ in range(n):
        x = float(rng.uniform(0, W))
        y = float(rng.uniform(0, H))
        r = float(rng.uniform(0.5, 1.9))
        b = float(rng.uniform(0.35, 1.0)) * bright
        tint = [(255, 255, 255), (200, 220, 255), (255, 230, 200),
                (255, 200, 230)][int(rng.integers(0, 4))]
        a = int(255 * b)
        d.ellipse([x - r, y - r, x + r, y + r], fill=tint + (a,))
        if b > 0.85 and r > 1.2:  # cross flare on the brightest
            d.line([x - r * 4, y, x + r * 4, y], fill=tint + (int(a * 0.5),), width=1)
            d.line([x, y - r * 4, x, y + r * 4], fill=tint + (int(a * 0.5),), width=1)
    return from_pil(img)


def make_planet(size=430):
    """Ringed planet sprite, RGBA, on its own square canvas."""
    s = size
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy, r = s // 2, s // 2, s // 2 - 46
    # back half of the ring
    d.ellipse([cx - r - 78, cy - 34, cx + r + 78, cy + 34],
              outline=(255, 190, 150, 150), width=13)
    d.ellipse([cx - r - 52, cy - 22, cx + r + 52, cy + 22],
              outline=(255, 220, 190, 110), width=6)
    # disc: warm gradient with bands
    disc = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    dd = ImageDraw.Draw(disc)
    bands = ["#f7c98b", "#e8977a", "#c96a8e", "#8f5fb0", "#5a4a9e", "#3c3678"]
    for i, col in enumerate(bands):
        y0 = cy - r + i * (2 * r // len(bands))
        dd.rectangle([cx - r, y0, cx + r, y0 + 2 * r // len(bands) + 2], fill=col + "ff")
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    disc.putalpha(Image.composite(disc.split()[3], Image.new("L", (s, s), 0), mask))
    # terminator shadow: dark overlay on the right side
    sh = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse([cx - r, cy - r, cx + r, cy + r], fill=(10, 8, 40, 130))
    shm = Image.new("L", (s, s), 0)
    ImageDraw.Draw(shm).ellipse([cx - r + 70, cy - r - 20, cx + r + 90, cy + r + 20], fill=255)
    sh.putalpha(Image.composite(sh.split()[3], Image.new("L", (s, s), 0), shm))
    img = Image.alpha_composite(img, disc)
    img = Image.alpha_composite(img, sh)
    # front half of the ring
    d = ImageDraw.Draw(img)
    d.arc([cx - r - 78, cy - 34, cx + r + 78, cy + 34], start=8, end=172,
          fill=(255, 205, 165, 200), width=13)
    d.arc([cx - r - 52, cy - 22, cx + r + 52, cy + 22], start=8, end=172,
          fill=(255, 230, 200, 150), width=6)
    # soft glow
    glow = img.filter(ImageFilter.GaussianBlur(18))
    out = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    out = Image.alpha_composite(out, glow)
    out = Image.alpha_composite(out, img)
    return from_pil(out)


def make_traveller(scale=1.0, sigil_bright=0.5):
    """Hooded traveller silhouette with rim light, staff and orb. RGBA."""
    tw, th = 300, 560
    img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = tw // 2
    body = (13, 10, 34)
    # cloak: shoulders to flared hem
    d.polygon([(cx - 52, 210), (cx - 30, 168), (cx + 30, 168), (cx + 52, 210),
               (cx + 88, 520), (cx + 70, 540), (cx - 70, 540), (cx - 88, 520)],
              fill=body + (255,))
    # hood
    d.ellipse([cx - 46, 96, cx + 46, 196], fill=body + (255,))
    d.polygon([(cx - 46, 150), (cx - 30, 96), (cx + 30, 96), (cx + 46, 150),
               (cx + 34, 205), (cx - 34, 205)], fill=body + (255,))
    # face shadow
    d.ellipse([cx - 24, 128, cx + 24, 178], fill=(4, 3, 12, 255))
    # faint star glint where the face is
    d.ellipse([cx - 3, 150, cx + 3, 156], fill=(190, 230, 255, 200))
    # rim light, left edge (cool cyan) and right edge (warm magenta)
    d.line([(cx - 52, 212), (cx - 86, 518)], fill=(120, 220, 255, 220), width=3)
    d.arc([cx - 46, 96, cx + 46, 196], start=90, end=250, fill=(120, 220, 255, 220), width=3)
    d.line([(cx + 52, 212), (cx + 86, 518)], fill=(255, 120, 210, 200), width=3)
    # staff
    d.line([(cx + 96, 120), (cx + 108, 540)], fill=(30, 22, 55, 255), width=6)
    # orb glow + orb
    orb = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    od = ImageDraw.Draw(orb)
    od.ellipse([cx + 78, 82, cx + 126, 130], fill=(150, 240, 255, 255))
    od.ellipse([cx + 86, 90, cx + 118, 122], fill=(255, 255, 255, 255))
    orb = orb.filter(ImageFilter.GaussianBlur(10))
    img = Image.alpha_composite(img, orb)
    # small sigil on the cloak chest
    sg = int(255 * sigil_bright)
    d.ellipse([cx - 13, 250, cx + 13, 276], outline=(140, 240, 255, sg), width=2)
    d.line([cx, 237, cx, 289], fill=(140, 240, 255, sg), width=2)
    d.line([cx - 13, 263, cx + 13, 263], fill=(140, 240, 255, sg), width=2)
    # glow behind the whole figure
    glow = img.filter(ImageFilter.GaussianBlur(22))
    out = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    out = Image.alpha_composite(out, glow)
    out = Image.alpha_composite(out, img)
    if scale != 1.0:
        out = out.resize((int(tw * scale), int(th * scale)), Image.LANCZOS)
    return from_pil(out)


def make_sigil(size=460, colour=(150, 235, 255)):
    """Glowing rune circle: rings, spokes, ticks, inner star. RGBA."""
    s = size
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = s // 2
    r1, r2, r3 = s // 2 - 14, s // 2 - 52, s // 2 - 96
    for r, wdt in ((r1, 5), (r2, 3), (r3, 3)):
        d.ellipse([c - r, c - r, c + r, c + r], outline=colour + (235,), width=wdt)
    for k in range(12):
        a = math.radians(k * 30)
        x1, y1 = c + r3 * math.cos(a), c + r3 * math.sin(a)
        x2, y2 = c + r2 * math.cos(a), c + r2 * math.sin(a)
        d.line([x1, y1, x2, y2], fill=colour + (210,), width=3)
        # tick marks on the outer ring
        x3, y3 = c + r1 * math.cos(a + 0.10), c + r1 * math.sin(a + 0.10)
        x4, y4 = c + (r1 - 16) * math.cos(a + 0.10), c + (r1 - 16) * math.sin(a + 0.10)
        d.line([x3, y3, x4, y4], fill=colour + (180,), width=3)
    # inner six-point star
    pts = []
    for k in range(12):
        rr = r3 - 14 if k % 2 == 0 else (r3 - 14) * 0.45
        a = math.radians(k * 30 - 90)
        pts.append((c + rr * math.cos(a), c + rr * math.sin(a)))
    d.polygon(pts, outline=colour + (240,), width=3)
    d.ellipse([c - 16, c - 16, c + 16, c + 16], fill=(255, 255, 255, 235))
    glow = img.filter(ImageFilter.GaussianBlur(16))
    out = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    out = Image.alpha_composite(out, glow)
    out = Image.alpha_composite(out, img)
    return from_pil(out)


def make_crystals():
    """Cluster of faceted crystals, RGBA, bottom-anchored."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    shards = [
        (60, 960, 130, 520, 210, 960, "#7be9ff"),
        (150, 960, 230, 430, 320, 960, "#b48cff"),
        (270, 960, 360, 560, 450, 960, "#ff7ad9"),
        (390, 960, 470, 470, 540, 960, "#5ce8c8"),
        (20, 960, 90, 700, 160, 960, "#4a6fd8"),
    ]
    for (x1, y1, x2, y2, x3, y3, col) in shards:
        # gradient fill via a clipped vertical gradient
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(g)
        top = hexcolf(col)
        for yy in range(y2, y1, 4):
            f = (yy - y2) / max(1, (y1 - y2))
            cc = tuple(int(255 * (top[i] * (1 - f) + 0.12 * f)) for i in range(3))
            gd.line([(0, yy), (W, yy)], fill=cc + (255,), width=4)
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).polygon([(x1, y1), (x2, y2), (x3, y3)], fill=255)
        g.putalpha(Image.composite(g.split()[3], Image.new("L", (W, H), 0), m))
        img = Image.alpha_composite(img, g)
        d = ImageDraw.Draw(img)
        d.line([(x1, y1), (x2, y2)], fill=(255, 255, 255, 200), width=3)
        d.line([(x2, y2), (x3, y3)], fill=(255, 255, 255, 160), width=3)
        d.line([(x2, y2), ((x1 + x3) // 2, y1)], fill=(255, 255, 255, 90), width=2)
    glow = img.filter(ImageFilter.GaussianBlur(10))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out = Image.alpha_composite(out, glow)
    out = Image.alpha_composite(out, img)
    return from_pil(out)


def make_moon(size=150, colour="#ffe9c4"):
    s = size
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = s // 2
    r = s // 2 - 12
    d.ellipse([c - r, c - r, c + r, c + r], fill=hexcol(colour) + (255,))
    for _ in range(9):
        x = float(rng.uniform(c - r * 0.6, c + r * 0.6))
        y = float(rng.uniform(c - r * 0.6, c + r * 0.6))
        rr = float(rng.uniform(3, 9))
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(210, 190, 160, 110))
    glow = img.filter(ImageFilter.GaussianBlur(14))
    out = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    out = Image.alpha_composite(out, glow)
    out = Image.alpha_composite(out, img)
    return from_pil(out)


def make_ridge():
    """Dark foreground ridge silhouette, RGBA."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pts = [(0, H)]
    x = 0
    while x < W:
        pts.append((x, int(rng.uniform(830, 890))))
        x += int(rng.uniform(40, 90))
    pts += [(W, H)]
    d.polygon(pts, fill=(8, 6, 24, 255))
    # faint top edge light
    for i in range(len(pts) - 2):
        d.line([pts[i + 1], pts[i + 2]], fill=(140, 120, 220, 90), width=2)
    return from_pil(img)


def place(dst, layer, x, y):
    """Paste an RGBA layer at top-left (x, y) onto an RGB canvas."""
    h, w = layer.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return dst
    sx0, sy0 = x0 - x, y0 - y
    sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)
    sub = layer[sy0:sy1, sx0:sx1]
    region = dst[y0:y1, x0:x1]
    dst[y0:y1, x0:x1] = alpha_over(region, sub)
    return dst


def place_add(dst, layer, x, y, strength=1.0):
    """Additive paste (for glows)."""
    h, w = layer.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return dst
    sx0, sy0 = x0 - x, y0 - y
    sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)
    sub = layer[sy0:sy1, sx0:sx1]
    region = dst[y0:y1, x0:x1]
    a = sub[..., 3:4]
    dst[y0:y1, x0:x1] = np.clip(region + sub[..., :3] * a * strength, 0, 1)
    return dst


# ---------------------------------------------------------------- build assets
print("building assets ...", file=sys.stderr)
NEB_VIOLET = make_nebula({
    "top": "#1b0f3d", "bottom": "#05030f",
    "clouds": ["#ff4fd8", "#7b5cff", "#3b2a8f", "#ff9a5c", "#271a5e"]})
NEB_TEAL = make_nebula({
    "top": "#062a3a", "bottom": "#030710",
    "clouds": ["#27e0c8", "#2a7fff", "#7b5cff", "#19b8a6", "#123a6e"]})
NEB_MAGENTA = make_nebula({
    "top": "#3d0f33", "bottom": "#0a0310",
    "clouds": ["#ff4f9a", "#b44fff", "#ff7a3c", "#7b2a8f", "#ff4fd8"]})
STARS_A = make_stars(650)
STARS_B = make_stars(420)
PLANET = make_planet(430)
TRAV = make_traveller(1.0, sigil_bright=0.5)
TRAV_END = make_traveller(1.0, sigil_bright=1.0)
SIGIL = make_sigil(460, (150, 235, 255))
SIGIL_GOLD = make_sigil(430, (255, 214, 130))
CRYSTALS = make_crystals()
MOON_A = make_moon(150, "#ffe9c4")
MOON_B = make_moon(96, "#cfe6ff")
RIDGE = make_ridge()
# soft white disc for light bursts
BURST = np.zeros((H, W, 4), dtype=np.float32)
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
_g = np.exp(-(((xx - W / 2) / 260) ** 2 + ((yy - H / 2) / 260) ** 2))
BURST[..., 0] = 1.0
BURST[..., 1] = 0.95
BURST[..., 2] = 0.85
BURST[..., 3] = _g
# vignette mask, applied to every frame
_vy, _vx = np.mgrid[0:H, 0:W].astype(np.float32)
_vd = np.sqrt((( _vx - W / 2) / (W * 0.62)) ** 2 + ((_vy - H / 2) / (H * 0.62)) ** 2)
VIGNETTE = np.clip(1.0 - 0.32 * np.clip(_vd - 0.55, 0, None) ** 2 * 3.2, 0.55, 1.0)
# title text, drawn once
TITLE = Image.new("RGBA", (W, H), (0, 0, 0, 0))
_td = ImageDraw.Draw(TITLE)
_text = "A S T R A L   A G E"
_font = ImageFont.load_default()
for _sz in (64, 56, 48, 44, 40, 36):
    try:
        _f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", _sz)
    except OSError:
        break
    if _td.textlength(_text, font=_f) <= W - 48:
        _font = _f
        break
_tw = _td.textlength(_text, font=_font)
_ty = 150
for _dx, _dy, _col, _wd in ((0, 3, (20, 8, 40, 255), 0),):
    _td.text(((W - _tw) / 2 + _dx, _ty + _dy), _text, font=_font, fill=_col)
_td.text(((W - _tw) / 2, _ty), _text, font=_font,
         fill=(255, 226, 160, 255), stroke_width=2, stroke_fill=(120, 60, 160, 255))
TITLE = from_pil(TITLE.filter(ImageFilter.GaussianBlur(0.6)))
TITLE_GLOW = blur(TITLE, 10)


def fade(k, a, b):
    """Smooth 0..1 ramp between a and b for progress k in 0..1."""
    if k <= a:
        return 0.0
    if k >= b:
        return 1.0
    x = (k - a) / (b - a)
    return x * x * (3 - 2 * x)


def finish(frame, zoom=1.0, grain_seed=0):
    """Vignette + slow zoom + faint grain, returns uint8 RGB."""
    if zoom != 1.0:
        img = to_pil(frame).resize((int(W * zoom), int(H * zoom)), Image.LANCZOS)
        img = img.crop(((img.width - W) // 2, (img.height - H) // 2,
                        (img.width - W) // 2 + W, (img.height - H) // 2 + H))
        frame = from_pil(img)
    frame = frame * VIGNETTE[..., None]
    g = np.random.default_rng(SEED * 1000 + grain_seed)
    frame = frame + g.normal(0, 0.008, frame.shape).astype(np.float32)
    return (np.clip(frame, 0, 1) * 255).astype(np.uint8)


# ---------------------------------------------------------------- shots
def shot0(k, f):
    """Opening: traveller on the ridge under a ringed planet, title fades in."""
    frame = NEB_VIOLET.copy()
    frame = place(frame, translate(STARS_A, 0, int(-6 * k)), 0, 0)
    pl = scale_layer(PLANET, 1.0 + 0.05 * k)
    frame = place(frame, pl, 55, 60 - int(14 * k))
    frame = place_add(frame, SIGIL_GOLD, 55, 500, 0.10 + 0.10 * k)
    frame = place(frame, RIDGE, 0, 0)
    tr = scale_layer(TRAV, 1.0 + 0.03 * k)
    frame = place(frame, tr, 120, 330)
    a = fade(k, 0.10, 0.22) * (1 - fade(k, 0.82, 0.97))
    if a > 0.01:
        frame = add_glow(frame, TITLE_GLOW, 0.5 * a)
        frame = alpha_over(frame, TITLE * np.array([1, 1, 1, a], dtype=np.float32))
    return finish(frame, zoom=1.0 + 0.03 * k, grain_seed=f)


def shot1(k, f):
    """The sigil gate: giant rotating rune, traveller walks toward it."""
    frame = NEB_TEAL.copy()
    frame = place(frame, translate(STARS_B, 0, int(-10 * k)), 0, 0)
    sg = rotate_layer(SIGIL, 14 * k)
    sg = scale_layer(sg, 1.05 + 0.10 * k)
    frame = place_add(frame, sg, 40, 180, 0.85)
    frame = place(frame, sg, 40, 180)
    frame = place(frame, RIDGE, 0, 0)
    tr = scale_layer(TRAV, 0.72 + 0.20 * k)
    frame = place(frame, tr, 140 - int(15 * k), 470 - int(40 * k))
    return finish(frame, zoom=1.0 + 0.04 * k, grain_seed=f)


def shot2(k, f):
    """Crystal cavern: faceted crystals, floating shards rising."""
    frame = NEB_VIOLET.copy()
    frame = place(frame, translate(STARS_A, int(-8 * k), 0), 0, 0)
    frame = place(frame, CRYSTALS, 0, 0)
    tr = scale_layer(TRAV, 0.62)
    frame = place(frame, tr, 175, 560)
    return finish(frame, zoom=1.0 + 0.02 * k, grain_seed=f)


def shot3(k, f):
    """Chrome geometry: the traveller passes through a ring of light."""
    frame = NEB_MAGENTA.copy()
    frame = place(frame, STARS_B, 0, 0)
    # two chrome rings, counter-rotating
    ring = rotate_layer(SIGIL_GOLD, -20 * k)
    ring = scale_layer(ring, 0.9 + 0.06 * k)
    frame = place_add(frame, ring, 55, 240, 0.55)
    frame = place(frame, ring, 55, 240)
    ring2 = rotate_layer(SIGIL, 26 * k)
    ring2 = scale_layer(ring2, 0.55 + 0.05 * k)
    frame = place_add(frame, ring2, 140, 330, 0.7)
    frame = place(frame, ring2, 140, 330)
    tr = scale_layer(TRAV, 0.66 + 0.10 * k)
    frame = place(frame, tr, 150, 500 - int(30 * k))
    return finish(frame, zoom=1.0 + 0.03 * k, grain_seed=f)


def shot4(k, f):
    """Nebula storm: dense cloud, shooting stars, traveller far below."""
    frame = NEB_MAGENTA.copy()
    # slow cloud drift
    frame = np.roll(frame, int(24 * k), axis=1)
    frame = place(frame, translate(STARS_A, int(-14 * k), int(-8 * k)), 0, 0)
    # shooting star streaks
    streak = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(streak)
    for i, (sx, sy, ln) in enumerate(((80, 180, 150), (300, 90, 190), (420, 300, 130))):
        p = (k * 1.4 + i * 0.33) % 1.0
        x = sx + int(260 * p)
        y = sy + int(150 * p)
        a = int(220 * (1 - p))
        sd.line([x, y, x - ln * 0.45, y - ln * 0.28], fill=(255, 255, 255, a), width=3)
        sd.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(255, 255, 255, a))
    frame = place_add(frame, from_pil(streak), 0, 0, 0.9)
    frame = place(frame, RIDGE, 0, 0)
    tr = scale_layer(TRAV, 0.68)
    frame = place(frame, tr, 168, 560)
    return finish(frame, zoom=1.0 + 0.05 * k, grain_seed=f)


def shot5(k, f):
    """Crystal bridge over the void, stars below and above."""
    frame = NEB_TEAL.copy()
    frame = place(frame, translate(STARS_B, 0, int(10 * k)), 0, 0)
    # bridge: glowing perspective lines converging to the horizon
    br = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(br)
    bd.polygon([(150, 960), (270, 560), (300, 560), (430, 960)],
               fill=(40, 120, 160, 170))
    bd.line([(150, 960), (270, 560)], fill=(140, 240, 255, 220), width=4)
    bd.line([(430, 960), (300, 560)], fill=(140, 240, 255, 220), width=4)
    for j in range(1, 6):
        y = 560 + j * j * 14
        x0 = 270 - j * 24
        x1 = 300 + j * 24
        bd.line([(x0, y), (x1, y)], fill=(140, 240, 255, 150), width=3)
    frame = place_add(frame, from_pil(br.filter(ImageFilter.GaussianBlur(6))), 0, 0, 0.8)
    frame = place(frame, from_pil(br), 0, 0)
    sg = scale_layer(SIGIL_GOLD, 0.4)
    frame = place_add(frame, sg, 184, 380, 0.8)
    frame = place(frame, sg, 184, 380)
    tr = scale_layer(TRAV, 0.55 + 0.16 * k)
    frame = place(frame, tr, 165, 640 - int(120 * k))
    return finish(frame, zoom=1.0 + 0.03 * k, grain_seed=f)


def shot6(k, f):
    """The portal opens: gold light swallows the frame, traveller steps in."""
    frame = NEB_VIOLET.copy()
    frame = place(frame, STARS_A, 0, 0)
    pl = scale_layer(PLANET, 0.8)
    frame = place(frame, pl, 320, 60)
    # portal ellipse grows and brightens
    pr = 0.25 + 0.75 * fade(k, 0.0, 0.75)
    sg = scale_layer(SIGIL_GOLD, pr)
    frame = place_add(frame, sg, 55, 250, 0.9)
    frame = place(frame, sg, 55, 250)
    burst = fade(k, 0.55, 0.95)
    if burst > 0.01:
        b = BURST.copy()
        b[..., 3] *= burst * 0.85
        frame = add_glow(frame, b, 1.0)
    tr = scale_layer(TRAV, 0.7 + 0.10 * k)
    frame = place(frame, tr, 135, 480 - int(30 * k))
    frame = place(frame, RIDGE, 0, 0)
    return finish(frame, zoom=1.0 + 0.06 * k, grain_seed=f)


def shot7(k, f):
    """Return: the traveller on the ridge under twin moons, sigil lit."""
    frame = NEB_VIOLET.copy()
    frame = place(frame, translate(STARS_A, 0, int(-4 * k)), 0, 0)
    pl = scale_layer(PLANET, 1.0 + 0.04 * k)
    frame = place(frame, pl, 55, 20 - int(10 * k))
    frame = place(frame, MOON_A, 380, 130)
    frame = place(frame, MOON_B, 60, 300)
    frame = place(frame, RIDGE, 0, 0)
    tr = scale_layer(TRAV_END, 1.0 + 0.02 * k)
    frame = place(frame, tr, 120, 330)
    a = fade(k, 0.55, 0.8)  # cloak sigil flares as the traveller turns
    if a > 0.01:
        sg = scale_layer(SIGIL, 0.22)
        frame = place_add(frame, sg, 220, 540, 0.7 * a)
    return finish(frame, zoom=1.0 + 0.02 * k, grain_seed=f)


SHOTS = [shot0, shot1, shot2, shot3, shot4, shot5, shot6, shot7]


def main():
    cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
        "-r", str(FPS), "-i", "-",
        "-vf", "scale=1080:1920:flags=lanczos,unsharp=5:5:0.6:5:5:0.0",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
        "-preset", "medium", "-r", str(FPS),
        "frames.mp4",
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in range(NFRAMES):
        si = min(NSHOTS - 1, int(f / (SHOT * FPS)))
        local = f - si * int(SHOT * FPS)
        k = local / (SHOT * FPS)
        frame = SHOTS[si](k, f)
        proc.stdin.write(frame.tobytes())
        if f % 240 == 0:
            print(f"frame {f}/{NFRAMES} shot {si}", file=sys.stderr)
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise SystemExit("ffmpeg failed")
    print("wrote frames.mp4", file=sys.stderr)


if __name__ == "__main__":
    main()
