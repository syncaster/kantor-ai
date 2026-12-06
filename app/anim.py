"""Animasi adegan: menggambar frame 1080x1920 dengan Pillow (ikon dari font emoji Windows).

Area penting dijaga di dalam zona aman TikTok: tidak di ~130px atas, ~400px bawah,
dan subtitle tidak menyentuh kolom tombol di kanan.
"""
import math
import os
import random
import textwrap
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
CX, CY = 520, 700          # pusat area animasi
SUB_X, SUB_Y = 500, 1270   # pusat subtitle
PALETTES = [((15, 23, 42), (37, 99, 235)), ((46, 16, 101), (192, 38, 211)), ((4, 47, 46), (13, 148, 136)),
            ((69, 10, 10), (234, 88, 12)), ((30, 27, 75), (124, 58, 237)), ((80, 7, 36), (225, 29, 72))]
YELLOW, WHITE, DARK = (255, 229, 0), (255, 255, 255), (10, 14, 28)
TYPES = ("focus", "flow", "compare", "list", "orbit", "scan", "stat", "rain", "transform")


def _font_path(names):
    for n in names:
        for folder in (r"C:\Windows\Fonts", "/usr/share/fonts/truetype/dejavu", "/Library/Fonts"):
            p = os.path.join(folder, n)
            if os.path.isfile(p):
                return p
    raise RuntimeError(f"Font tidak ditemukan: {', '.join(names)}")


@lru_cache(64)
def font(size):
    return ImageFont.truetype(_font_path(["arialbd.ttf", "DejaVuSans-Bold.ttf"]), size)


@lru_cache(1)
def _emoji_font():
    return ImageFont.truetype(_font_path(["seguiemj.ttf"]), 300)


def _raw_emoji(ch):
    im = Image.new("RGBA", (640, 640))
    ImageDraw.Draw(im).text((120, 120), ch, font=_emoji_font(), embedded_color=True)
    box = im.getbbox()
    return im.crop(box) if box else None


@lru_cache(256)
def clean_emoji(text):
    """Ambil satu emoji yang benar-benar bisa digambar; selain itu ✨."""
    for ch in str(text or ""):
        # lewati ZWJ, warna kulit, dan huruf bendera (tidak bisa berdiri sendiri)
        if ord(ch) < 0x2190 or 0x1F3FB <= ord(ch) <= 0x1F3FF or 0x1F1E6 <= ord(ch) <= 0x1F1FF or ord(ch) == 0xFE0F:
            continue
        im, missing = _raw_emoji(ch), _raw_emoji("\U0010FFFD")
        if im and not (missing and im.size == missing.size and im.tobytes() == missing.tobytes()):
            return ch
    return "✨"


@lru_cache(128)
def _base(ch):
    im = _raw_emoji(ch)
    side = max(im.size)
    out = Image.new("RGBA", (side, side))
    out.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    return out.resize((420, 420), Image.LANCZOS)


@lru_cache(512)
def _sprite(ch, size):
    return _base(ch).resize((size, size), Image.BILINEAR)


def paste(frame, im, x, y, alpha=1.0):
    if alpha <= 0.02:
        return
    mask = im.getchannel("A")
    if alpha < 0.99:
        mask = mask.point(lambda v: int(v * alpha))
    frame.paste(im, (round(x - im.width / 2), round(y - im.height / 2)), mask)


def emoji(frame, ch, x, y, size, angle=0.0, alpha=1.0):
    size = round(size / 4) * 4
    if size < 8:
        return
    im = _sprite(ch, size)
    if abs(angle) > 0.5:
        im = im.rotate(angle, Image.BILINEAR, expand=True)
    paste(frame, im, x, y, alpha)


@lru_cache(512)
def text_sprite(text, size, color=WHITE, stroke=8, width=18, box=None):
    lines = textwrap.wrap(text, width) or [""]
    f = font(size)
    while size > 28 and max(f.getlength(s) for s in lines) > 900:
        size -= 4
        f = font(size)
    lh = int(size * 1.18)
    pad = stroke + (28 if box else 6)
    w = int(max(f.getlength(s) for s in lines)) + 2 * pad
    im = Image.new("RGBA", (w, lh * len(lines) + 2 * pad))
    d = ImageDraw.Draw(im)
    if box:
        d.rounded_rectangle((0, 0, im.width - 1, im.height - 1), 28, fill=box)
    for i, s in enumerate(lines):
        d.text((w / 2, pad + lh * i + lh / 2), s, font=f, fill=color, anchor="mm", stroke_width=stroke, stroke_fill=DARK)
    return im


def label(frame, text, x, y, size=52, alpha=1.0, width=14):
    if text:
        paste(frame, text_sprite(text, size, WHITE, 6, width), x, y, alpha)


# ---------- kurva gerak ----------
def prog(t, start, dur):
    return max(0.0, min(1.0, (t - start) / dur))


def ease(p):
    return 1 - (1 - p) ** 3


def back(p):
    """Masuk dengan sedikit memantul."""
    return 0.0 if p <= 0 else 1 + 2.7 * (p - 1) ** 3 + 1.7 * (p - 1) ** 2


# ---------- jenis animasi; t = detik sejak adegan mulai, d = durasi adegan ----------
def _focus(fr, s, t, d):
    it, p = s["items"][0], back(prog(t, 0, .45))
    dr = ImageDraw.Draw(fr, "RGBA")
    for i in range(12):
        a = t * .5 + i * math.pi / 6
        dr.polygon([(CX, CY), (CX + 620 * math.cos(a), CY + 620 * math.sin(a)),
                    (CX + 620 * math.cos(a + .22), CY + 620 * math.sin(a + .22))], fill=(255, 255, 255, 16))
    m, x, y, ang, sc = s["motion"], CX, CY, 0.0, 1.0
    if m == "pulse":
        sc = 1 + .09 * math.sin(t * 8)
    elif m == "shake":
        x += 16 * math.sin(t * 34)
        ang = 6 * math.sin(t * 27)
    elif m == "spin":
        ang = -t * 110
    else:
        y += 26 * math.sin(t * 3)
        ang = 7 * math.sin(t * 2.2)
    emoji(fr, it["emoji"], x, y, 470 * p * sc, ang)
    for k, o in enumerate(s["items"][1:3]):
        q = back(prog(t, .3 + .2 * k, .4))
        emoji(fr, o["emoji"], CX + (-310 if k else 310), CY - 230 + 18 * math.sin(t * 3 + k), 170 * q, 10 * math.sin(t * 3 + k))
    label(fr, it["label"], CX, CY + 340, 64, prog(t, .25, .3), 20)


def _flow(fr, s, t, d):
    its, n = s["items"], len(s["items"])
    ys = [CY + (i - (n - 1) / 2) * 300 for i in range(n)]
    step = min(.7, d * .6 / n)
    dr = ImageDraw.Draw(fr, "RGBA")
    for i in range(n - 1):
        p = ease(prog(t, step * (i + .5), .35))
        if p > 0:
            y0, y1 = ys[i] + 105, ys[i + 1] - 105
            dr.line((CX - 150, y0, CX - 150, y0 + (y1 - y0) * p), fill=YELLOW, width=14)
            if p >= 1:
                dr.polygon([(CX - 184, y1 - 14), (CX - 116, y1 - 14), (CX - 150, y1 + 28)], fill=YELLOW)
    for i, it in enumerate(its):
        p = back(prog(t, step * i, .4))
        emoji(fr, it["emoji"], CX - 150, ys[i], 200 * p * (1 + .04 * math.sin(t * 5 + i)))
        label(fr, it["label"], CX + 160 + 80 * (1 - ease(prog(t, step * i, .4))), ys[i], 52, prog(t, step * i, .3), 12)
    if t > step * n:
        q = (t * .8) % 1
        y = ys[0] + (ys[-1] - ys[0]) * q
        dr.ellipse((CX - 172, y - 22, CX - 128, y + 22), fill=(255, 255, 255, 200))


def _compare(fr, s, t, d):
    a, b = s["items"][0], s["items"][1]
    p, q = ease(prog(t, 0, .45)), ease(prog(t, .25, .45))
    dr = ImageDraw.Draw(fr, "RGBA")
    dr.rounded_rectangle((60 - 600 * (1 - p), CY - 300, 500 - 600 * (1 - p), CY + 320), 40, fill=(255, 255, 255, 34))
    dr.rounded_rectangle((540 + 700 * (1 - q), CY - 300, 980 + 700 * (1 - q), CY + 320), 40, fill=(0, 0, 0, 80))
    emoji(fr, a["emoji"], 280 - 600 * (1 - p), CY - 60, 290, 7 * math.sin(t * 4))
    emoji(fr, b["emoji"], 760 + 700 * (1 - q), CY - 60, 290, 7 * math.sin(t * 4 + 2))
    label(fr, a["label"], 280 - 600 * (1 - p), CY + 200, 50, 1, 13)
    label(fr, b["label"], 760 + 700 * (1 - q), CY + 200, 50, 1, 13)
    r = back(prog(t, .6, .3))
    if r > 0:
        k = 70 * r
        dr.ellipse((520 - k, CY - 60 - k, 520 + k, CY - 60 + k), fill=YELLOW)
        if r > .7:
            dr.text((520, CY - 60), "VS", font=font(60), fill=DARK, anchor="mm")


def _list(fr, s, t, d):
    its, n = s["items"], len(s["items"])
    step = min(.8, d * .7 / n)
    dr = ImageDraw.Draw(fr, "RGBA")
    for i, it in enumerate(its):
        p = ease(prog(t, step * i, .4))
        if p <= 0:
            continue
        x, y = -1000 * (1 - p), CY + (i - (n - 1) / 2) * 235
        dr.rounded_rectangle((80 + x, y - 100, 960 + x, y + 100), 36, fill=(0, 0, 0, 95))
        emoji(fr, it["emoji"], 195 + x, y, 150, 9 * math.sin(t * 4 + i))
        label(fr, it["label"], 615 + x, y, 56, 1, 17)


def _orbit(fr, s, t, d):
    c, rest = s["items"][0], s["items"][1:]
    dr = ImageDraw.Draw(fr, "RGBA")
    dr.ellipse((CX - 350, CY - 350, CX + 350, CY + 350), outline=(255, 255, 255, 70), width=5)
    emoji(fr, c["emoji"], CX, CY, 310 * back(prog(t, 0, .4)) * (1 + .04 * math.sin(t * 6)))
    for i, it in enumerate(rest):
        a = t * .9 + i * 2 * math.pi / len(rest)
        p = back(prog(t, .25 + .15 * i, .4))
        emoji(fr, it["emoji"], CX + 350 * p * math.cos(a), CY + 350 * p * math.sin(a), 165 * p)
    label(fr, c["label"], CX, CY + 225, 54, prog(t, .3, .3), 18)


def _scan(fr, s, t, d):
    it = s["items"][0]
    emoji(fr, it["emoji"], CX, CY, 480 * back(prog(t, 0, .4)))
    dr = ImageDraw.Draw(fr, "RGBA")
    g, k = (74, 222, 128), 300 + 120 * (1 - ease(prog(t, 0, .5)))
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = CX + sx * k, CY + sy * k
            dr.line((x, y, x - sx * 100, y), fill=g, width=14)
            dr.line((x, y, x, y - sy * 100), fill=g, width=14)
    y = CY + 270 * math.sin(t * 3)
    dr.rectangle((CX - 290, y - 34, CX + 290, y + 34), fill=g + (45,))
    dr.rectangle((CX - 290, y - 4, CX + 290, y + 4), fill=g)
    pts = [(-110, -90), (110, -90), (0, 10), (-90, 120), (90, 120), (0, 160), (-180, 20), (180, 20)]
    shown = [q for i, q in enumerate(pts) if t > .4 + i * .13]
    for a, b in zip(shown, shown[1:]):
        dr.line((CX + a[0], CY + a[1], CX + b[0], CY + b[1]), fill=g + (150,), width=4)
    for a in shown:
        dr.ellipse((CX + a[0] - 11, CY + a[1] - 11, CX + a[0] + 11, CY + a[1] + 11), fill=WHITE, outline=g, width=5)
    label(fr, it["label"], CX, CY + 385, 58, prog(t, .3, .3), 20)


def _stat(fr, s, t, d):
    it = s["items"][0]
    emoji(fr, it["emoji"], CX, CY - 200 + 18 * math.sin(t * 3), 320 * back(prog(t, 0, .4)))
    paste(fr, text_sprite(s["value"], 150, YELLOW, 10, 12), CX, CY + 110 + 200 * (1 - ease(prog(t, .25, .35))), prog(t, .25, .2))
    p = ease(prog(t, .4, max(.5, min(1.5, d - .5))))
    dr = ImageDraw.Draw(fr, "RGBA")
    dr.rounded_rectangle((140, CY + 235, 900, CY + 265), 15, fill=(0, 0, 0, 110))
    if p > .05:
        dr.rounded_rectangle((140, CY + 235, 140 + 760 * p, CY + 265), 15, fill=YELLOW)
    label(fr, it["label"], CX, CY + 345, 56, prog(t, .4, .3), 20)


def _rain(fr, s, t, d):
    rnd, its = random.Random(7), s["items"]
    for i in range(16):
        x, sp, sz, o = rnd.uniform(60, 980), rnd.uniform(380, 760), rnd.choice([80, 108, 132]), rnd.uniform(0, 1300)
        y = (o + sp * t) % 1300 - 130 + 60
        emoji(fr, its[i % len(its)]["emoji"], x, y, sz, 20 * math.sin(t * 2 + i), .85)
    emoji(fr, its[0]["emoji"], CX, CY, 400 * back(prog(t, 0, .4)) * (1 + .05 * math.sin(t * 7)))
    label(fr, its[0]["label"], CX, CY + 310, 62, prog(t, .25, .3), 20)


def _transform(fr, s, t, d):
    a, b = s["items"][0], s["items"][1]
    cyc = t / max(.9, min(1.6, d / 2))
    p = cyc % 1
    cur, nxt = (a, b) if int(cyc) % 2 == 0 else (b, a)
    flip = prog(p, .7, .3)
    it = cur if flip < .5 else nxt
    size = round(450 * back(prog(t, 0, .4)) / 4) * 4
    if size >= 8:
        im = _sprite(it["emoji"], size)
        w = max(6, int(size * abs(math.cos(flip * math.pi))))
        paste(fr, im.resize((w, size), Image.BILINEAR), CX, CY)
    if flip > .3:
        for i in range(8):
            g = i * math.pi / 4 + t
            r = 200 + 200 * flip
            emoji(fr, "✨", CX + r * math.cos(g), CY + r * math.sin(g), 90, 0, 1 - flip * .6)
    label(fr, it["label"], CX, CY + 340, 62, 1, 20)


DRAW = {"focus": _focus, "flow": _flow, "compare": _compare, "list": _list, "orbit": _orbit,
        "scan": _scan, "stat": _stat, "rain": _rain, "transform": _transform}


def normalize(raw):
    """Rapikan satu adegan dari LLM; apa pun isinya, hasilnya selalu bisa digambar."""
    raw = raw if isinstance(raw, dict) else {}
    items = []
    for it in raw.get("items") if isinstance(raw.get("items"), list) else []:
        if isinstance(it, dict):
            text = "".join(c for c in str(it.get("label") or "") if 32 <= ord(c) < 0x2190)
            items.append({"emoji": clean_emoji(it.get("emoji")), "label": text.strip()[:28]})
    items = items[:4] or [{"emoji": "✨", "label": ""}]
    kind = raw.get("type") if raw.get("type") in TYPES else "focus"
    value = "".join(c for c in str(raw.get("value") or "") if 32 <= ord(c) < 0x2190).strip()[:12]
    if len(items) < 2 and kind in ("flow", "compare", "list", "orbit", "transform"):
        kind = "focus"
    if kind == "stat" and not value:
        kind = "focus"
    if kind == "flow":
        items = items[:3]
    motion = raw.get("motion") if raw.get("motion") in ("pulse", "shake", "spin", "float") else "float"
    return {"type": kind, "items": items, "value": value, "motion": motion}


# ---------- latar, hook, subtitle ----------
@lru_cache(8)
def _bg(i):
    a, b = PALETTES[i % len(PALETTES)]
    g = Image.linear_gradient("L").resize((W, H))
    glow = ImageChops.invert(Image.radial_gradient("L")).resize((1500, 1500)).point(lambda v: max(0, v - 80) * 3 // 5)
    im = Image.composite(Image.new("RGB", (W, H), b), Image.new("RGB", (W, H), a), g)
    layer = Image.new("L", (W, H))
    layer.paste(glow, (CX - 750, CY - 750))
    return Image.composite(Image.new("RGB", (W, H), tuple(min(255, v + 50) for v in b)), im, layer)


def _scene_frame(scene, idx, t, seed):
    fr = _bg(seed + idx).copy()
    rnd = random.Random(seed * 100 + idx)
    for i in range(9):  # ikon topik melayang samar di latar
        x, y = rnd.uniform(0, W), rnd.uniform(0, H)
        y = (y - t * rnd.uniform(30, 90)) % (H + 200) - 100
        emoji(fr, scene["items"][i % len(scene["items"])]["emoji"], x, y, rnd.choice([72, 96, 120]), 15 * math.sin(t + i), .13)
    DRAW[scene["type"]](fr, scene, t, max(.5, scene["end"] - scene["start"]))
    return fr


def _subtitle(fr, cues, t, sub_y=SUB_Y):
    for start, end, words in cues:
        if start <= t < end:
            active = next((i for i in reversed(range(len(words))) if t >= words[i][1]), 0)
            f, size = font(84), 84
            lines, cur = [], []
            for i, w in enumerate(words):
                if cur and f.getlength(" ".join(x for _, x in cur) + " " + w[0]) > 720:
                    lines.append(cur)
                    cur = []
                cur.append((i, w[0]))
            lines.append(cur)
            widest = max(f.getlength(" ".join(x for _, x in ln)) for ln in lines)
            if widest > 780:
                size = int(size * 780 / widest)
                f = font(size)
            d = ImageDraw.Draw(fr)
            sp = f.getlength(" ")
            y = sub_y - (len(lines) - 1) * 52
            for ln in lines:
                x = SUB_X - f.getlength(" ".join(x for _, x in ln)) / 2
                for i, w in ln:
                    lift = 8 if i == active else 0
                    d.text((x, y - lift), w, font=f, fill=YELLOW if i == active else WHITE, anchor="lm",
                           stroke_width=9, stroke_fill=DARK)
                    x += f.getlength(w) + sp
                y += 104
            return


def _hook(fr, text, t, hook_end):
    """Teks hook besar di atas: membesar lalu menetap; kilat putih di awal."""
    if t > hook_end:
        return
    # frame pertama sudah menampilkan hook penuh supaya thumbnail dan penonton langsung melihatnya
    sc = 1 + .35 * (1 - ease(prog(t, 0, .35))) + .02 * math.sin(t * 9)
    im = text_sprite(text.upper(), 96, DARK, 0, 15, YELLOW)
    if im.width * sc > 940:
        sc = 940 / im.width
    im = im.resize((int(im.width * sc), int(im.height * sc)), Image.BILINEAR)
    im = im.rotate(-2 + 1.5 * math.sin(t * 6), Image.BILINEAR, expand=True)
    paste(fr, im, CX, 270, 1 - prog(t, hook_end - .2, .2))


def frames(scenes, cues, hook_text, hook_end, total, seed=0):
    n = round(total * FPS)
    for k in range(n):
        t = k / FPS
        i = max((j for j, s in enumerate(scenes) if s["start"] <= t + 1e-6), default=0)
        local = t - scenes[i]["start"]
        fr = _scene_frame(scenes[i], i, local + (.25 if i == 0 else 0), seed)
        if i and local < .27:  # transisi geser ke atas
            p = ease(local / .27)
            prev = _scene_frame(scenes[i - 1], i - 1, t - scenes[i - 1]["start"], seed)
            mix = Image.new("RGB", (W, H))
            mix.paste(prev, (0, round(-H * p)))
            mix.paste(fr, (0, round(H * (1 - p))))
            fr = mix
        if t < .25:  # zoom-punch pembuka
            z = 1 + .18 * (1 - ease(t / .25))
            w, h = int(W / z), int(H / z)
            fr = fr.resize((W, H), Image.BILINEAR, box=((W - w) / 2, (H - h) / 2, (W + w) / 2, (H + h) / 2))
        if hook_text:
            _hook(fr, hook_text, t, hook_end)
        _subtitle(fr, cues, t)
        ImageDraw.Draw(fr).rectangle((0, 0, W * (k + 1) / n, 12), fill=YELLOW)
        yield fr.tobytes()
