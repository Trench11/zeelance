"""Рисует логотип Zeelance: тёмный фон, синяя цифровая сетка, Z с двумя чертами как у знака доллара.

python scripts/make_logo.py  ->  assets/logo-avatar.png (640x640), assets/logo-banner.png (1280x640)
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

BG = (8, 14, 28)
BLUE = (42, 171, 238)  # фирменный синий Telegram
WHITE = (240, 246, 255)
FONT = "C:/Windows/Fonts/segoeuib.ttf"
OUT = Path(__file__).resolve().parent.parent / "assets"


def background(w: int, h: int, step: int) -> Image.Image:
    img = Image.new("RGB", (w, h), BG)
    # мягкое синее свечение в центре
    glow = Image.new("RGB", (w, h), BG)
    ImageDraw.Draw(glow).ellipse((w * 0.15, h * 0.05, w * 0.85, h * 0.95), fill=(18, 52, 92))
    img = Image.blend(img, glow.filter(ImageFilter.GaussianBlur(min(w, h) // 5)), 0.9)
    grid = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    g = ImageDraw.Draw(grid)
    for x in range(0, w + 1, step):
        g.line((x, 0, x, h), fill=BLUE + (38,), width=1)
    for y in range(0, h + 1, step):
        g.line((0, y, w, y), fill=BLUE + (38,), width=1)
    for x in range(0, w + 1, step):  # «узлы» сетки
        for y in range(0, h + 1, step):
            if (x // step + y // step) % 3 == 0:
                g.ellipse((x - 2, y - 2, x + 2, y + 2), fill=BLUE + (120,))
    # сетка гаснет к краям
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).ellipse((-w * 0.1, -h * 0.1, w * 1.1, h * 1.1), fill=255)
    grid.putalpha(Image.composite(grid.getchannel("A"), Image.new("L", (w, h), 0), mask.filter(ImageFilter.GaussianBlur(min(w, h) // 6))))
    img = img.convert("RGBA")
    img.alpha_composite(grid)
    return img


def zmark(size: int) -> Image.Image:
    """Z с двумя вертикальными чертами насквозь (как $)."""
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    font = ImageFont.truetype(FONT, int(size * 0.78))
    l, t, r, b = d.textbbox((0, 0), "Z", font=font)
    zx, zy = (size - (r - l)) / 2 - l, (size - (b - t)) / 2 - t
    bar_w = max(4, size // 20)
    gap = size * 0.06
    top, bottom = (size - (b - t)) / 2 - size * 0.08, (size + (b - t)) / 2 + size * 0.08
    # две черты как у знака доллара — на заднем плане, буква поверх
    for cx in (size / 2 - gap, size / 2 + gap):
        d.rounded_rectangle((cx - bar_w / 2, top, cx + bar_w / 2, bottom), radius=bar_w // 2, fill=BLUE + (255,))
    d.text((zx, zy), "Z", font=font, fill=WHITE + (255,))
    glow = layer.filter(ImageFilter.GaussianBlur(size // 28))
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.alpha_composite(glow)
    out.alpha_composite(glow)
    out.alpha_composite(layer)
    return out


def avatar() -> None:
    s = 640
    img = background(s, s, 40)
    img.alpha_composite(zmark(int(s * 0.8)), (int(s * 0.1), int(s * 0.1)))
    img.convert("RGB").save(OUT / "logo-avatar.png")


def banner() -> None:
    w, h = 1280, 640
    img = background(w, h, 40)
    mark = zmark(360)
    font = ImageFont.truetype(FONT, 190)
    tag_font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 40)
    d = ImageDraw.Draw(img)
    word = "eelance"
    wl, wt, wr, wb = d.textbbox((0, 0), word, font=font, anchor="ls")
    total = 250 + (wr - wl)
    x0 = (w - total) // 2
    # Z в mark занимает центр квадрата 360x360; низ буквы ~ на 0.78*360/2*0.72 ниже центра
    zcy = h // 2 - 40
    img.alpha_composite(mark, (x0 - 60, zcy - 180))
    z_font = ImageFont.truetype(FONT, int(360 * 0.78))
    zl, zt, zr, zb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), "Z", font=z_font)
    baseline = zcy + (zb - zt) / 2
    d.text((x0 + 230, baseline), word, font=font, fill=WHITE, anchor="ls")
    tag = "private invoices for freelancers · Zcash × Telegram"
    d.text((w // 2, h // 2 + 150), tag, font=tag_font, fill=BLUE, anchor="mm")
    img.convert("RGB").save(OUT / "logo-banner.png")


def z_with_bars(d: ImageDraw.ImageDraw, cx: float, cy: float, size: int, z_fill, bar_fill, bar_scale=1.0, outline=0) -> None:
    font = ImageFont.truetype(FONT, size)
    l, t, r, b = d.textbbox((0, 0), "Z", font=font)
    zw, zh = r - l, b - t
    if outline:
        d.text((cx - zw / 2 - l, cy - zh / 2 - t), "Z", font=font, fill=(0, 0, 0, 0), stroke_width=outline, stroke_fill=z_fill)
    else:
        d.text((cx - zw / 2 - l, cy - zh / 2 - t), "Z", font=font, fill=z_fill)
    bw, gap, ext = size * 0.065 * bar_scale, size * 0.08, size * 0.12
    for x in (cx - gap, cx + gap):
        d.rounded_rectangle((x - bw / 2, cy - zh / 2 - ext, x + bw / 2, cy + zh / 2 + ext), radius=bw / 2, fill=bar_fill)


def variant_flat() -> Image.Image:
    """Плоская иконка-приложение: синий градиент, белая Z, тёмные черты."""
    s = 640
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    grad = Image.new("RGBA", (s, s))
    gd = ImageDraw.Draw(grad)
    for y in range(s):
        k = y / s
        gd.line((0, y, s, y), fill=(int(56 - 30 * k), int(190 - 70 * k), int(245 - 40 * k), 255))
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle((20, 20, s - 20, s - 20), radius=140, fill=255)
    img.paste(grad, (0, 0), mask)
    z_with_bars(ImageDraw.Draw(img), s / 2, s / 2, 400, WHITE, BG)
    bg = Image.new("RGBA", (s, s), (245, 248, 252, 255))
    bg.alpha_composite(img)
    return bg


def variant_coin() -> Image.Image:
    """Монета: тёмный круг, синий обод с насечками, Z со знаком доллара."""
    s = 640
    img = background(s, s, 40)
    d = ImageDraw.Draw(img)
    c, r = s / 2, 250
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((c - r, c - r, c + r, c + r), outline=BLUE + (255,), width=18)
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(14)))
    d.ellipse((c - r, c - r, c + r, c + r), fill=(12, 24, 46), outline=BLUE, width=12)
    import math
    for i in range(60):  # насечки по ободу
        a = 2 * math.pi * i / 60
        d.line((c + (r - 30) * math.cos(a), c + (r - 30) * math.sin(a), c + (r - 18) * math.cos(a), c + (r - 18) * math.sin(a)),
               fill=BLUE + (160,), width=3)
    z_with_bars(d, c, c, 300, WHITE, BLUE)
    return img


def variant_outline() -> Image.Image:
    """Неоновый контур: Z линией, черты пунктиром как цифровой сигнал."""
    s = 640
    img = background(s, s, 32)
    layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    font = ImageFont.truetype(FONT, 440)
    l, t, r, b = d.textbbox((0, 0), "Z", font=font)
    zw, zh = r - l, b - t
    d.text((s / 2 - zw / 2 - l, s / 2 - zh / 2 - t), "Z", font=font, fill=(0, 0, 0, 0), stroke_width=9, stroke_fill=WHITE + (255,))
    for x in (s / 2 - 34, s / 2 + 34):
        y = s / 2 - zh / 2 - 60
        while y < s / 2 + zh / 2 + 60:
            d.rounded_rectangle((x - 9, y, x + 9, y + 26), radius=6, fill=BLUE + (255,))
            y += 38
    glow = layer.filter(ImageFilter.GaussianBlur(10))
    img.alpha_composite(glow)
    img.alpha_composite(glow)
    img.alpha_composite(layer)
    return img


def variants() -> None:
    vdir = OUT / "variants"
    vdir.mkdir(exist_ok=True)
    items = [("1-neon-grid", Image.open(OUT / "logo-avatar.png").convert("RGBA")), ("2-flat-app", variant_flat()),
             ("3-coin", variant_coin()), ("4-neon-outline", variant_outline())]
    sheet = Image.new("RGB", (4 * 330 + 10, 380), (24, 28, 36))
    sd = ImageDraw.Draw(sheet)
    lab = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 26)
    for i, (name, im) in enumerate(items):
        im.convert("RGB").save(vdir / f"{name}.png")
        sheet.paste(im.convert("RGB").resize((320, 320)), (10 + i * 330, 10))
        sd.text((10 + i * 330 + 160, 355), str(i + 1), font=lab, fill=WHITE, anchor="mm")
    sheet.save(vdir / "sheet.png")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    avatar()
    banner()
    variants()
    print("saved", *(p.name for p in OUT.glob("logo-*.png")))
