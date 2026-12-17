"""
weapon_card.py — the shareable picture of one weapon (no GUI).

1080×1350: a rarity-coloured hero with the weapon, its name, a grid of stats
with bars, and a footer with the account name and creator code.
"""

from __future__ import annotations

import os
from datetime import datetime

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import game_weapons as weapon_data

W, H, PAD = 1080, 1350, 48
BG, CARD, BORDER = (20, 20, 20), (30, 30, 30), (48, 48, 48)
TEXT, DIM = (240, 236, 230), (154, 154, 154)
_TITLE = os.path.join("fonts", "BurbankBigRegular-BlackItalic.otf")
_BODY = os.path.join("fonts", "OpenSans-Regular.ttf")


def _font(path: str, size: int):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default(size)


def _rgb(color: str) -> tuple:
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _mix(a: tuple, b: tuple, t: float) -> tuple:
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _round_mask(size: tuple, radius: int) -> Image.Image:
    big = Image.new("L", (size[0] * 3, size[1] * 3), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius * 3, 255)
    return big.resize(size, Image.LANCZOS)


def _rounded(canvas, box: tuple, radius: int, fill: tuple, outline: tuple | None = None):
    x0, y0, x1, y1 = box
    size = (x1 - x0, y1 - y0)
    if outline:
        canvas.paste(Image.new("RGB", size, outline), (x0, y0), _round_mask(size, radius))
        size = (size[0] - 4, size[1] - 4)
        x0, y0, radius = x0 + 2, y0 + 2, radius - 2
    canvas.paste(Image.new("RGB", size, fill), (x0, y0), _round_mask(size, radius))


def _fit_font(d, text: str, path: str, size: int, width: int, smallest: int = 30):
    font = _font(path, size)
    while d.textlength(text, font=font) > width and size > smallest:
        size -= 4
        font = _font(path, size)
    return font


def _wrap(d, text: str, font, width: int, lines: int) -> list:
    words, out, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if d.textlength(trial, font=font) <= width or not line:
            line = trial
        else:
            out.append(line)
            line = word
    out.append(line)
    if len(out) > lines:
        out = out[:lines]
        while out[-1] and d.textlength(out[-1] + "…", font=font) > width:
            out[-1] = out[-1][:-1]
        out[-1] = out[-1].rstrip(" .,") + "…"
    return [ln for ln in out if ln]


def _hero(art, color: tuple, size: tuple) -> Image.Image:
    """Rarity gradient with a soft glow, and the weapon over its own shadow."""
    w, h = size
    ramp = Image.linear_gradient("L").resize(size)
    hero = Image.composite(Image.new("RGB", size, _mix(color, (0, 0, 0), 0.62)),
                           Image.new("RGB", size, color), ramp)
    glow = Image.new("L", size, 0)
    ImageDraw.Draw(glow).ellipse((w * 0.14, h * 0.10, w * 0.86, h * 0.94), fill=105)
    glow = glow.filter(ImageFilter.GaussianBlur(90))
    hero.paste(Image.new("RGB", size, _mix(color, (255, 255, 255), 0.55)), (0, 0), glow)
    if art is not None:
        box = art.getbbox()
        art = art.crop(box) if box else art
        k = min(w * 0.82 / art.width, h * 0.74 / art.height)
        art = art.resize((round(art.width * k), round(art.height * k)), Image.LANCZOS)
        x, y = (w - art.width) // 2, (h - art.height) // 2 + 26
        shadow = Image.new("L", size, 0)
        shadow.paste(art.getchannel("A").point(lambda a: int(a * 0.55)), (x + 14, y + 26))
        hero.paste((0, 0, 0), (0, 0), shadow.filter(ImageFilter.GaussianBlur(20)))
        hero.paste(art, (x, y), art)
    return hero


def render(info: dict) -> Image.Image:
    """info: name, rarity, subtitle, description, color, accent, art, mode,
    stats [(label, value, fraction)], account, footer, code."""
    color, accent = _rgb(info["color"]), _rgb(info["accent"])
    canvas = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(canvas)
    inner = W - 2 * PAD
    stats = info.get("stats") or []

    hero_h = 576 if stats else 780
    hero = _hero(info.get("art"), color, (inner, hero_h))
    canvas.paste(hero, (PAD, PAD), _round_mask(hero.size, 44))

    # chips over the hero: rarity on the left, game mode on the right
    chip_font = _font(_TITLE, 34)

    def chip(text: str, x: int, right: bool = False, dot: tuple | None = None):
        width = int(d.textlength(text, font=chip_font)) + 52 + (30 if dot else 0)
        x = x - width if right else x
        y = PAD + 28
        layer = Image.new("RGBA", (width, 62), (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle((0, 0, width - 1, 61), 31, (0, 0, 0, 140))
        canvas.paste(layer, (x, y), layer)
        tx = x + 26
        if dot:
            d.ellipse((tx, y + 22, tx + 18, y + 40), fill=dot)
            tx += 30
        d.text((tx, y + 32), text, font=chip_font, fill=(255, 255, 255), anchor="lm")

    chip(info["rarity"].upper(), PAD + 28, dot=accent)
    if info.get("mode"):
        chip(info["mode"].upper(), PAD + inner - 28, right=True)

    # name and what it is
    y = PAD + hero_h + 30
    name = info["name"].upper()
    name_font = _fit_font(d, name, _TITLE, 92, inner)
    d.text((PAD, y + 80), name, font=name_font, fill=TEXT, anchor="ls")
    y += 100
    d.rounded_rectangle((PAD, y + 10, PAD + 8, y + 42), 4, fill=accent)
    d.text((PAD + 24, y + 26), info.get("subtitle", ""), font=_font(_BODY, 31),
           fill=DIM, anchor="lm")
    y += 58
    body = _font(_BODY, 28)
    for line in _wrap(d, info.get("description", ""), body, inner, 2 if stats else 4):
        d.text((PAD, y), line, font=body, fill=(205, 202, 198))
        y += 40

    # stat tiles, three across
    foot_y = H - PAD - 66
    if stats:
        gap, rows = 16, (len(stats) + 2) // 3
        tile_w, tile_h = (inner - 2 * gap) // 3, 140
        top = foot_y - 30 - rows * tile_h - (rows - 1) * gap
        label_font = _font(_BODY, 24)
        for i, (label, value, fraction) in enumerate(stats):
            x = PAD + (i % 3) * (tile_w + gap)
            ty = top + (i // 3) * (tile_h + gap)
            _rounded(canvas, (x, ty, x + tile_w, ty + tile_h), 30, CARD, BORDER)
            value_font = _fit_font(d, value, _TITLE, 58, tile_w - 48)
            d.text((x + 26, ty + 68), value, font=value_font, fill=TEXT, anchor="ls")
            d.text((x + 26, ty + 92), label, font=label_font, fill=DIM, anchor="lm")
            left, right = x + 26, x + tile_w - 26
            d.rounded_rectangle((left, ty + 115, right, ty + 123), 4, fill=BORDER)
            fill = left + max(8, int((right - left) * min(1.0, fraction)))
            d.rounded_rectangle((left, ty + 115, fill, ty + 123), 4, fill=accent)

    # footer: account and hashtag, then the creator code or the date
    account = info.get("account") or "FNLeak"
    account_font = _font(_TITLE, 42)
    mid = foot_y + 33
    d.text((PAD, mid), account, font=account_font, fill=TEXT, anchor="lm")
    d.text((PAD + d.textlength(account, font=account_font) + 20, mid), info.get("footer", ""),
           font=_font(_BODY, 27), fill=DIM, anchor="lm")
    code = (info.get("code") or "").strip()
    if code:
        font = _font(_TITLE, 34)
        text = f"CODE {code.upper()}"
        width = int(d.textlength(text, font=font) + d.textlength("#AD", font=font)) + 76
        x = W - PAD - width
        _rounded(canvas, (x, foot_y, W - PAD, foot_y + 66), 33, CARD, (110, 110, 110))
        d.text((x + 28, mid), text, font=font, fill=TEXT, anchor="lm")
        d.text((W - PAD - 28, mid), "#AD", font=font, fill=accent, anchor="rm")
    else:
        today = datetime.now().strftime("%B %d, %Y").replace(" 0", " ")
        d.text((W - PAD, mid), today, font=_font(_BODY, 27), fill=DIM, anchor="rm")
    return canvas


def save(info: dict) -> str:
    """Render to merged/weapons/ and return the path."""
    info = dict(info)
    art = weapon_data.image(info.pop("image_url", ""))
    if art is None:
        try:
            art = Image.open(os.path.join("assets", "fnleakplaceholder.png")).convert("RGBA")
        except OSError:
            pass
    info["art"] = art
    folder = os.path.join("merged", "weapons")
    os.makedirs(folder, exist_ok=True)
    stem = "".join(c if c.isalnum() else "_" for c in f"{info['name']}_{info['rarity']}")
    path = os.path.join(folder, stem + ".png")
    render(info).save(path)
    return path
