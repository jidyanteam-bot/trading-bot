"""Build the launch screen (presplash.png) from the brand logo.

Android shows the presplash with FIT_CENTER over `android.presplash_color`, so
every edge of this image fades to exactly that colour: no visible bands on any
screen ratio.   Run:  python3 tools/make_splash.py
"""
import math
import os

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FONTS = os.path.join(ROOT, "assets", "fonts")
EDGE = (3, 10, 28)                       # = android.presplash_color #030A1C
W, H = 1080, 2400


def bird_mask(logo):
    """White line-art falcon from the logo as an alpha mask (blue background removed)."""
    crop = logo.crop((300, 205, 750, 655))
    r, g, b = crop.split()
    m = ImageChops.darker(ImageChops.darker(r, g), b)          # min channel: blue bg ≈ 0, white ≈ 255
    m = m.point(lambda v: max(0, min(255, int((v - 45) * 255 / 175))))
    return m.resize((560, 560), Image.LANCZOS)


def text_width(draw, s, font, spacing=0):
    return sum(draw.textlength(ch, font=font) for ch in s) + spacing * (len(s) - 1)


def draw_spaced(draw, x, y, s, font, fill, spacing=0):
    for ch in s:
        draw.text((x, y), ch, font=font, fill=fill)
        x += draw.textlength(ch, font=font) + spacing


def main():
    logo = Image.open(os.path.join(HERE, "logo_source.png")).convert("RGB")
    img = Image.new("RGB", (W, H), EDGE)
    cx, cy = W // 2, int(H * 0.43)

    # soft brand-blue glow behind the logo, fading to EDGE well before the borders
    glow = Image.new("RGB", (W, H), EDGE)
    gd = ImageDraw.Draw(glow)
    for i in range(60, 0, -1):
        rad = 10 * i + 60
        t = (1 - i / 60) ** 2
        col = tuple(int(EDGE[k] + (c - EDGE[k]) * t) for k, c in enumerate((24, 96, 196)))
        gd.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=col)
    img = glow.filter(ImageFilter.GaussianBlur(60))

    # ring with a faint outer glow
    R = 330
    ring = Image.new("L", (W, H), 0)
    ImageDraw.Draw(ring).ellipse((cx - R, cy - R, cx + R, cy + R), outline=255, width=10)
    halo = ring.filter(ImageFilter.GaussianBlur(18)).point(lambda v: int(v * 0.55))
    img.paste((120, 180, 255), (0, 0), halo)
    img.paste((255, 255, 255), (0, 0), ring)

    # falcon
    m = bird_mask(logo)
    img.paste((255, 255, 255), (cx - m.width // 2 + 10, cy - m.height // 2 - 10), m)

    # wordmark
    d = ImageDraw.Draw(img)
    f_reg = ImageFont.truetype(os.path.join(FONTS, "Montserrat-Regular.ttf"), 92)
    f_bold = ImageFont.truetype(os.path.join(FONTS, "Montserrat-Bold.ttf"), 92)
    f_tag = ImageFont.truetype(os.path.join(FONTS, "Montserrat-SemiBold.ttf"), 34)
    y = cy + R + 110
    w1, w2, gap = d.textlength("TRADE", font=f_reg), d.textlength("FALCONS", font=f_bold), 26
    x = cx - (w1 + gap + w2) / 2
    d.text((x, y), "TRADE", font=f_reg, fill=(235, 242, 252))
    d.text((x + w1 + gap, y), "FALCONS", font=f_bold, fill=(255, 255, 255))
    tag, sp = "SMART TRADING", 14
    draw_spaced(d, cx - text_width(d, tag, f_tag, sp) / 2, y + 128, tag, f_tag, (125, 160, 215), sp)

    # credit line at the bottom: short accent rule, then the signature in small type
    credit = "Made By Eng. Samer Awad"
    f_credit = ImageFont.truetype(os.path.join(FONTS, "Montserrat-Regular.ttf"), 30)
    f_name = ImageFont.truetype(os.path.join(FONTS, "Montserrat-SemiBold.ttf"), 30)
    yc = int(H * 0.905)
    d.rounded_rectangle((cx - 28, yc - 34, cx + 28, yc - 30), radius=2, fill=(47, 128, 237))
    pre, name = "Made By ", "Eng. Samer Awad"
    wp, wn = d.textlength(pre, font=f_credit), d.textlength(name, font=f_name)
    xc = cx - (wp + wn) / 2
    d.text((xc, yc), pre, font=f_credit, fill=(110, 130, 165))
    d.text((xc + wp, yc), name, font=f_name, fill=(190, 205, 230))
    assert credit == pre + name

    # guarantee seamless edges: blend the outer 12 % into EDGE
    fade = Image.new("L", (W, H), 0)
    fd = ImageDraw.Draw(fade)
    steps = 120
    for i in range(steps):
        a = int(255 * (1 - i / steps) ** 2)
        fd.rectangle((i, i, W - 1 - i, H - 1 - i), outline=a)
    img.paste(EDGE, (0, 0), fade)

    img.save(os.path.join(ROOT, "presplash.png"), optimize=True)
    print("presplash.png", img.size, "edge", img.getpixel((0, 0)), img.getpixel((W // 2, 0)), img.getpixel((0, H // 2)))


if __name__ == "__main__":
    main()
