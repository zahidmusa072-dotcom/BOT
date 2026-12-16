"""Tekent de geanimeerde emoji voor de spellen en zet ze in assets/emoji/anim/.

Elke animatie is een functie frame(t) die voor een moment t (0..1) één beeldje tekent.
Alle beeldjes achter elkaar vormen een GIF die naadloos herhaalt. De bot uploadt de
GIFs bij het opstarten als app-emoji (zie cogs/games.py).

Draaien vanuit de hoofdmap:  python tools/make_animations.py
Nodig: Pillow en het lettertype Noto Color Emoji (voor de symbolen op de slots-rol).
"""
import math
import os
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "emoji", "anim")
FONT_BOLD = os.path.join(ROOT, "assets", "fonts", "SpaceGrotesk-Bold.ttf")
CASH = os.path.join(ROOT, "assets", "emoji", "cash_512.png")
EMOJI_FONT = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"

SIZE = 128  # grootte van een emoji
S = 3  # tekenen op 3x en daarna verkleinen geeft zachte randen
BIG = SIZE * S

INK = (11, 12, 15, 255)
LIME = (198, 243, 107, 255)
GOLD = (247, 201, 72, 255)
GOLD_DARK = (201, 146, 20, 255)
GOLD_LIGHT = (255, 232, 150, 255)
WHITE = (255, 255, 255, 255)
TAU = math.tau


def blank(size=BIG):
    return Image.new("RGBA", (size, size), (0, 0, 0, 0))


def small(im):
    return im.resize((SIZE, SIZE), Image.LANCZOS)


def font(size):
    return ImageFont.truetype(FONT_BOLD, size)


def glyph(char: str, size: int) -> Image.Image:
    """Eén kleuren-emoji als afbeelding (Noto heeft alleen bitmaps op 109px, dus daarna schalen)."""
    f = ImageFont.truetype(EMOJI_FONT, 109)
    im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((80, 80), char, font=f, embedded_color=True, anchor="mm")
    im = im.crop(im.getbbox())
    scale = size / max(im.size)
    return im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)


def paste_center(base, im, cx, cy):
    base.alpha_composite(im, (round(cx - im.width / 2), round(cy - im.height / 2)))


def shine(im: Image.Image, t: float, width=0.22, strength=150) -> Image.Image:
    """Een schuine lichtstreep die van links naar rechts over de afbeelding trekt (alleen waar iets getekend is)."""
    w, h = im.size
    band = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(band)
    x = (-0.6 + t * 2.2) * w
    bw = width * w
    d.polygon([(x, 0), (x + bw, 0), (x + bw - h * 0.5, h), (x - h * 0.5, h)], fill=strength)
    band = band.filter(ImageFilter.GaussianBlur(w * 0.03))
    mask = ImageChops.multiply(band, im.getchannel("A"))
    out = im.copy()
    out.paste(Image.new("RGBA", (w, h), WHITE), (0, 0), mask)
    return out


def sparkle(d: ImageDraw.ImageDraw, x, y, r, alpha):
    """Een vierpuntig sterretje."""
    if alpha <= 0:
        return
    c = (255, 255, 255, int(255 * alpha))
    k = r * 0.22
    d.polygon([(x, y - r), (x + k, y - k), (x + r, y), (x + k, y + k), (x, y + r), (x - k, y + k), (x - r, y), (x - k, y - k)], fill=c)


def flip(front: Image.Image, back: Image.Image, t: float, edge) -> Image.Image:
    """Draait een plaatje om zijn verticale as: de breedte krimpt en groeit, halverwege wisselt de kant."""
    c = math.cos(t * TAU)
    face = front if c >= 0 else back
    w = max(0.06, abs(c))
    out = blank()
    squeezed = face.resize((max(4, round(face.width * w)), face.height), Image.LANCZOS)
    # dikte van de rand: een donkere kopie die een klein stukje opzij staat
    side = Image.new("RGBA", squeezed.size, edge)
    side.putalpha(squeezed.getchannel("A"))
    shift = (1 - w) * 5 * S * (1 if math.sin(t * TAU) > 0 else -1)
    bob = -abs(math.sin(t * TAU)) * 5 * S
    paste_center(out, side, BIG / 2 + shift, BIG / 2 + bob)
    paste_center(out, squeezed, BIG / 2, BIG / 2 + bob)
    return out


# ---------------- de animaties ----------------
def coin_faces():
    r = 54 * S
    faces = []
    for kind in ("heads", "tails"):
        im = blank(r * 2)
        d = ImageDraw.Draw(im)
        d.ellipse([0, 0, r * 2 - 1, r * 2 - 1], fill=GOLD_DARK)
        d.ellipse([5 * S, 5 * S, r * 2 - 5 * S, r * 2 - 5 * S], fill=GOLD)
        d.ellipse([12 * S, 12 * S, r * 2 - 12 * S, r * 2 - 12 * S], outline=GOLD_LIGHT, width=2 * S)
        if kind == "heads":
            d.text((r, r + 2 * S), "S", font=font(62 * S), fill=GOLD_DARK, anchor="mm")
        else:
            cash = Image.open(CASH).convert("RGBA").resize((r, r), Image.LANCZOS)
            paste_center(im, cash, r, r)
        faces.append(im)
    return faces


def make_coin():
    heads, tails = coin_faces()
    return lambda t: small(flip(heads, tails, t, GOLD_DARK))


def make_card():
    w, h = 78 * S, 108 * S
    back = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(back)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=12 * S, fill=INK, outline=LIME, width=4 * S)
    d.rounded_rectangle([11 * S, 11 * S, w - 11 * S, h - 11 * S], radius=6 * S, outline=(198, 243, 107, 120), width=2 * S)
    d.text((w / 2, h / 2 + S), "S", font=font(52 * S), fill=LIME, anchor="mm")
    face = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(face)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=12 * S, fill=(245, 245, 247, 255), outline=(200, 202, 210, 255), width=3 * S)
    d.text((w / 2, h / 2 + S), "?", font=font(64 * S), fill=INK, anchor="mm")
    return lambda t: small(flip(back, face, t, (60, 64, 75, 255)))


def make_reel():
    symbols = ["🍒", "🍋", "🍇", "🔔", "💎", "7️⃣"]
    cell = 104 * S
    strip = Image.new("RGBA", (BIG, cell * (len(symbols) + 2)), (0, 0, 0, 0))
    for i in range(len(symbols) + 2):  # twee extra, zodat het einde naadloos op het begin aansluit
        paste_center(strip, glyph(symbols[i % len(symbols)], 84 * S), BIG / 2, cell * i + cell / 2)
    window = Image.new("L", (BIG, BIG), 0)
    ImageDraw.Draw(window).rounded_rectangle([14 * S, 8 * S, BIG - 14 * S, BIG - 8 * S], radius=18 * S, fill=255)

    def frame(t):
        # bewegingsonscherpte: het gemiddelde van vier posities vlak na elkaar
        acc = None
        for k in range(4):
            y = ((t + k * 0.012) % 1) * cell * len(symbols)
            part = strip.crop((0, round(y), BIG, round(y) + BIG))
            acc = part if acc is None else Image.blend(acc, part, 1 / (k + 1))
        out = blank()
        d = ImageDraw.Draw(out)
        d.rounded_rectangle([14 * S, 8 * S, BIG - 14 * S, BIG - 8 * S], radius=18 * S, fill=(30, 31, 37, 255))
        out.paste(acc, (0, 0), ImageChops.multiply(acc.getchannel("A"), window))
        d.rounded_rectangle([14 * S, 8 * S, BIG - 14 * S, BIG - 8 * S], radius=18 * S, outline=LIME, width=4 * S)
        return small(out)

    return frame


def make_gem():
    gem = glyph("💎", 100 * S)

    def frame(t):
        pulse = 1 + 0.05 * math.sin(t * TAU)
        g = gem.resize((round(gem.width * pulse), round(gem.height * pulse)), Image.LANCZOS)
        out = blank()
        paste_center(out, shine(g, t), BIG / 2, BIG / 2 + 4 * S)
        d = ImageDraw.Draw(out)
        sparkle(d, 100 * S, 24 * S, 14 * S, math.sin(t * math.pi) ** 2)
        sparkle(d, 22 * S, 40 * S, 10 * S, math.sin(((t + 0.5) % 1) * math.pi) ** 2)
        return small(out)

    return frame


def make_boom():
    bomb = glyph("💣", 92 * S)

    def burst(d, cx, cy, r, color, points=10, inner=0.55, rot=0.0):
        pts = []
        for i in range(points * 2):
            a = rot + i * math.pi / points
            rr = r if i % 2 == 0 else r * inner
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        d.polygon(pts, fill=color)

    def frame(t):
        out = blank()
        d = ImageDraw.Draw(out)
        if t < 0.3:  # de bom trilt
            dx = math.sin(t * 60) * 4 * S * (t / 0.3)
            paste_center(out, bomb, BIG / 2 + dx, BIG / 2)
        else:  # de knal groeit en vervaagt
            k = (t - 0.3) / 0.7
            grow = 1 - (1 - k) ** 3
            fade = int(255 * (1 - max(0, (k - 0.6) / 0.4)))
            r = (20 + 42 * grow) * S
            burst(d, BIG / 2, BIG / 2, r, (255, 122, 40, fade), rot=0.2)
            burst(d, BIG / 2, BIG / 2, r * 0.72, (255, 205, 60, fade), rot=0.5)
            burst(d, BIG / 2, BIG / 2, r * 0.42, (255, 250, 220, fade), rot=0.1)
        return small(out)

    return frame


def make_cashwin():
    cash = Image.open(CASH).convert("RGBA").resize((112 * S, 112 * S), Image.LANCZOS)

    def frame(t):
        out = blank()
        bounce = -abs(math.sin(t * TAU)) * 6 * S
        paste_center(out, shine(cash, t, strength=190), BIG / 2, BIG / 2 + 6 * S + bounce)
        d = ImageDraw.Draw(out)
        sparkle(d, 104 * S, 22 * S, 15 * S, math.sin(t * math.pi) ** 2)
        sparkle(d, 20 * S, 34 * S, 11 * S, math.sin(((t + 0.4) % 1) * math.pi) ** 2)
        sparkle(d, 96 * S, 104 * S, 9 * S, math.sin(((t + 0.7) % 1) * math.pi) ** 2)
        return small(out)

    return frame


def make_draw():
    colors = [LIME, (139, 147, 255, 255), GOLD]

    def frame(t):
        out = blank()
        d = ImageDraw.Draw(out)
        for i, col in enumerate(colors):
            for trail in range(5, -1, -1):  # een staartje achter elke bal
                a = (t - trail * 0.022) * TAU + i * TAU / 3
                x, y = BIG / 2 + 36 * S * math.cos(a), BIG / 2 + 36 * S * math.sin(a)
                r = (21 - trail * 2.4) * S
                alpha = 255 if trail == 0 else int(70 - trail * 11)
                d.ellipse([x - r, y - r, x + r, y + r], fill=col[:3] + (alpha,))
                if trail == 0:
                    d.ellipse([x - r * 0.55, y - r * 0.62, x - r * 0.05, y - r * 0.12], fill=(255, 255, 255, 170))
        return small(out)

    return frame


# naam -> (maker, aantal beeldjes, milliseconden per beeldje)
ANIMATIONS = {
    "sensa_coin": (make_coin, 16, 45),
    "sensa_card": (make_card, 16, 50),
    "sensa_reel": (make_reel, 12, 40),
    "sensa_gem": (make_gem, 16, 70),
    "sensa_boom": (make_boom, 16, 60),
    "sensa_cashwin": (make_cashwin, 16, 70),
    "sensa_draw": (make_draw, 18, 45),
}


def to_gif_frame(im: Image.Image) -> Image.Image:
    """RGBA -> palet met één doorzichtige kleur (GIF kent geen halve doorzichtigheid)."""
    alpha = im.getchannel("A")
    p = im.convert("RGB").quantize(255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    p.paste(255, alpha.point(lambda a: 255 if a < 110 else 0))
    return p


def save_gif(path: str, frames: list[Image.Image], ms: int):
    gif = [to_gif_frame(f) for f in frames]
    gif[0].save(path, save_all=True, append_images=gif[1:], duration=ms, loop=0, disposal=2, transparency=255, optimize=False)


def render(name: str, n: int | None = None) -> list[Image.Image]:
    maker, frames, _ = ANIMATIONS[name]
    frame = maker()
    n = n or frames
    return [frame(i / n) for i in range(n)]


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, (_, _, ms) in ANIMATIONS.items():
        path = os.path.join(OUT, f"{name}.gif")
        save_gif(path, render(name), ms)
        kb = os.path.getsize(path) / 1024
        print(f"{name}.gif  {kb:.0f} KB" + ("  TE GROOT (max 256 KB)" if kb > 256 else ""))
        if kb > 256:
            sys.exit(1)


if __name__ == "__main__":
    main()
