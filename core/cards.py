"""Eigen speelkaarten (Sensa-design) en de tafel-afbeeldingen voor blackjack en high low.

Alles wordt met Pillow getekend: crèmekleurige kaarten met eigen getekende symbolen,
plaatjes (J/Q/K) met een donker vlak en de letter in limoen, en een donkere achterkant.
"""
import functools
import io
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_DIR = os.path.join(ROOT, "assets", "fonts")

INK = (11, 12, 15)
PANEL = (20, 22, 27)
LINE = (38, 41, 49)
TEXT = (236, 237, 239)
MUTED = (150, 154, 164)
LIME = (198, 243, 107)
GREEN = (52, 199, 120)
RED = (229, 72, 77)
GREY = (120, 124, 134)
CREAM = (247, 244, 236)
CREAM_EDGE = (214, 208, 194)
SUIT_RED = (220, 53, 69)
SUIT_BLACK = (24, 26, 32)

SS = 4  # op 4x tekenen en verkleinen = zachte randen


def font(size: int, bold: bool = True):
    for name in (["SpaceGrotesk-Bold.ttf", "DejaVuSans-Bold.ttf"] if bold else ["SpaceGrotesk-Medium.ttf", "DejaVuSans.ttf"]):
        for path in (os.path.join(FONT_DIR, name), name):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def is_red(suit: str) -> bool:
    return suit in ("♥", "♦")


# ---------------- symbolen ----------------
def draw_suit(d: ImageDraw.ImageDraw, suit: str, cx: float, cy: float, size: float, color):
    """Tekent ♠ ♥ ♦ ♣ als vormen (niet als lettertype), gecentreerd op (cx, cy)."""
    s = size / 2
    if suit == "♦":
        d.polygon([(cx, cy - s), (cx + s * 0.72, cy), (cx, cy + s), (cx - s * 0.72, cy)], fill=color)
    elif suit == "♥":
        r = s * 0.52
        d.ellipse([cx - s * 0.98, cy - s * 0.72, cx - s * 0.98 + 2 * r, cy - s * 0.72 + 2 * r], fill=color)
        d.ellipse([cx + s * 0.98 - 2 * r, cy - s * 0.72, cx + s * 0.98, cy - s * 0.72 + 2 * r], fill=color)
        d.polygon([(cx - s * 0.95, cy - s * 0.1), (cx + s * 0.95, cy - s * 0.1), (cx, cy + s * 0.95)], fill=color)
    elif suit == "♠":
        r = s * 0.5
        d.polygon([(cx, cy - s), (cx + s * 0.95, cy + s * 0.12), (cx - s * 0.95, cy + s * 0.12)], fill=color)
        d.ellipse([cx - s * 0.96, cy - s * 0.2, cx - s * 0.96 + 2 * r, cy - s * 0.2 + 2 * r], fill=color)
        d.ellipse([cx + s * 0.96 - 2 * r, cy - s * 0.2, cx + s * 0.96, cy - s * 0.2 + 2 * r], fill=color)
        d.polygon([(cx, cy + s * 0.25), (cx + s * 0.32, cy + s), (cx - s * 0.32, cy + s)], fill=color)
    else:  # ♣
        r = s * 0.42
        for ox, oy in ((0, -0.5), (-0.5, 0.12), (0.5, 0.12)):
            d.ellipse([cx + ox * s - r, cy + oy * s - r, cx + ox * s + r, cy + oy * s + r], fill=color)
        d.ellipse([cx - r * 0.6, cy - r * 0.4, cx + r * 0.6, cy + r * 0.6], fill=color)
        d.polygon([(cx, cy), (cx + s * 0.32, cy + s), (cx - s * 0.32, cy + s)], fill=color)


# ---------------- kaarten ----------------
def _shadowed(card: Image.Image) -> Image.Image:
    """Kaart met een zachte schaduw eronder (de afbeelding wordt 2*pad groter)."""
    pad = card.width // 10
    out = Image.new("RGBA", (card.width + 2 * pad, card.height + 2 * pad), (0, 0, 0, 0))
    shadow = Image.new("RGBA", out.size, (0, 0, 0, 0))
    a = card.getchannel("A").point(lambda v: v * 0.55)
    sh = Image.new("RGBA", card.size, (0, 0, 0, 255))
    sh.putalpha(a)
    shadow.alpha_composite(sh, (pad, pad + pad // 2))
    out.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(pad / 2)))
    out.alpha_composite(card, (pad, pad))
    return out


@functools.lru_cache(maxsize=128)
def card_face(rank: str, suit: str, w: int = 150) -> Image.Image:
    h = int(w * 1.4)
    W, H = w * SS, h * SS
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = W * 0.1
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=r, fill=CREAM_EDGE)
    d.rounded_rectangle([SS * 2, SS * 2, W - 1 - SS * 2, H - 1 - SS * 2], radius=r - SS * 2, fill=CREAM)
    color = SUIT_RED if is_red(suit) else SUIT_BLACK

    # hoek linksboven: rang + klein symbool
    f = font(int(W * (0.2 if rank != "10" else 0.17)))
    d.text((W * 0.15, H * 0.1), rank, font=f, fill=color, anchor="mm")
    draw_suit(d, suit, W * 0.15, H * 0.2, W * 0.12, color)

    if rank in ("J", "Q", "K"):  # plaatje: donker vlak met de letter in limoen
        x0, y0, x1, y1 = W * 0.28, H * 0.2, W * 0.86, H * 0.86
        d.rounded_rectangle([x0, y0, x1, y1], radius=W * 0.07, fill=INK)
        d.rounded_rectangle([x0 + SS * 3, y0 + SS * 3, x1 - SS * 3, y1 - SS * 3], radius=W * 0.055, outline=LIME, width=SS * 2)
        d.text(((x0 + x1) / 2, (y0 + y1) / 2 - H * 0.04), rank, font=font(int(W * 0.36)), fill=LIME, anchor="mm")
        draw_suit(d, suit, (x0 + x1) / 2, y1 - H * 0.12, W * 0.13, SUIT_RED if is_red(suit) else CREAM)
    elif rank == "A":
        draw_suit(d, suit, W * 0.56, H * 0.54, W * 0.5, color)
    else:
        draw_suit(d, suit, W * 0.56, H * 0.54, W * 0.36, color)

    # hoek rechtsonder: hetzelfde, op z'n kop
    corner = Image.new("RGBA", (int(W * 0.3), int(H * 0.28)), (0, 0, 0, 0))
    cd = ImageDraw.Draw(corner)
    cd.text((W * 0.15, H * 0.1), rank, font=f, fill=color, anchor="mm")
    draw_suit(cd, suit, W * 0.15, H * 0.2, W * 0.12, color)
    if rank not in ("J", "Q", "K"):
        im.alpha_composite(corner.rotate(180), (W - corner.width, H - corner.height))
    return _shadowed(im.resize((w, h), Image.LANCZOS))


@functools.lru_cache(maxsize=8)
def card_back(w: int = 150) -> Image.Image:
    h = int(w * 1.4)
    W, H = w * SS, h * SS
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = W * 0.1
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=r, fill=(46, 50, 58))
    d.rounded_rectangle([SS * 2, SS * 2, W - 1 - SS * 2, H - 1 - SS * 2], radius=r - SS * 2, fill=INK)
    # schuine strepen in het midden
    pattern = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pattern)
    for x in range(-H, W, SS * 14):
        pd.line([(x, H), (x + H, 0)], fill=(198, 243, 107, 40), width=SS * 3)
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([W * 0.1, H * 0.08, W * 0.9, H * 0.92], radius=W * 0.06, fill=255)
    im.paste(pattern, (0, 0), Image.composite(pattern.getchannel("A"), Image.new("L", (W, H), 0), mask))
    d.rounded_rectangle([W * 0.1, H * 0.08, W * 0.9, H * 0.92], radius=W * 0.06, outline=(198, 243, 107, 140), width=SS * 2)
    cx, cy, rr = W / 2, H / 2, W * 0.2
    d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=LIME)
    d.text((cx, cy + SS), "S", font=font(int(W * 0.26)), fill=INK, anchor="mm")
    return _shadowed(im.resize((w, h), Image.LANCZOS))


def card(c, w: int = 150) -> Image.Image:
    """c = (rang, symbool), of None voor een dichte kaart."""
    return card_back(w) if c is None else card_face(c[0], c[1], w)


# ---------------- tafel ----------------
def _table(w: int, h: int) -> Image.Image:
    im = Image.new("RGBA", (w, h), INK + (255,))
    d = ImageDraw.Draw(im)
    for x in range(0, w, 36):
        d.line([(x, 0), (x, h)], fill=(18, 20, 24))
    for y in range(0, h, 36):
        d.line([(0, y), (w, y)], fill=(18, 20, 24))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([w * 0.2, h * 0.15, w * 0.8, h * 0.85], fill=(198, 243, 107, 26))
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(min(w, h) / 5)))
    return im


def _pill(d: ImageDraw.ImageDraw, x: int, y: int, text: str, bg, fg, size: int = 22) -> int:
    f = font(size)
    tw = d.textlength(text, font=f)
    hgt = size + 16
    d.rounded_rectangle([x, y, x + tw + 28, y + hgt], radius=hgt // 2, fill=bg)
    d.text((x + 14, y + hgt / 2), text, font=f, fill=fg, anchor="lm")
    return int(x + tw + 28)


def _row(im: Image.Image, cards, x: int, y: int, w: int, max_width: int):
    """Een rij kaarten die overlapt als het er veel zijn."""
    if not cards:
        return
    imgs = [card(c, w) for c in cards]
    step = min(int(w * 0.78), (max_width - imgs[0].width) // max(1, len(imgs) - 1)) if len(imgs) > 1 else 0
    for n, ci in enumerate(imgs):
        im.alpha_composite(ci, (x + n * step, y))


def _png(im: Image.Image) -> io.BytesIO:
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "PNG", compress_level=1)
    buf.seek(0)
    return buf


STATE_PILL = {
    "play": ("IN PLAY", LIME, INK),
    "win": ("WIN", GREEN, INK),
    "blackjack": ("BLACKJACK", GREEN, INK),
    "push": ("PUSH", GREY, INK),
    "lose": ("LOST", RED, TEXT),
}


def render_blackjack(dealer, player, dealer_val: str, player_val: str, player_name: str, state: str) -> io.BytesIO:
    """Compacte tafel (760x250): dealer links, speler rechts. dealer/player: (rang, symbool) of None (dicht)."""
    W, H, CW = 760, 250, 104
    im = _table(W, H)
    d = ImageDraw.Draw(im)
    half = W // 2
    d.line([(half, 24), (half, H - 24)], fill=LINE, width=2)

    def side(x: int, title: str, value, cards, value_bg, value_fg):
        end = _pill(d, x, 16, title, PANEL, MUTED, 16)
        _pill(d, end + 8, 16, str(value), value_bg, value_fg, 16)
        _row(im, cards, x - 8, 66, CW, half - 40)

    side(24, "DEALER", dealer_val, dealer, LINE, TEXT)
    pv = int(player_val) if str(player_val).isdigit() else 0
    side(half + 24, player_name.upper()[:14], player_val, player, RED if pv > 21 else LIME, TEXT if pv > 21 else INK)
    label, bg, fg = STATE_PILL[state]
    f = font(14)
    _pill(d, W - 24 - int(d.textlength(label, font=f)) - 28, 19, label, bg, fg, 14)
    return _png(im)


def render_highlow(trail, current, bet: int, mult: float, options, state: str, fmt) -> io.BytesIO:
    """trail: eerdere kaarten (oud -> nieuw), current: huidige kaart of None (draait nog).
    options: [(label, mult, kans, uitbetaling)] voor hoger/lager."""
    W, H = 760, 270
    im = _table(W, H)
    d = ImageDraw.Draw(im)

    # eerdere kaarten klein en wat donkerder
    small = 64
    for n, c in enumerate(trail[-4:]):
        ci = card(c, small).copy()
        dark = Image.new("RGBA", ci.size, (11, 12, 15, 120))
        dark.putalpha(ci.getchannel("A").point(lambda v: v * 0.45))
        ci.alpha_composite(dark)
        im.alpha_composite(ci, (16 + n * 34, 112))
    cx = 16 + max(0, min(len(trail), 4) - 1) * 34 + (small + 22 if trail else 0)
    im.alpha_composite(card(current, 140), (max(cx, 30), 14))

    # rechts: wat je krijgt per keuze
    x0 = 390
    d.text((x0, 38), "CASH OUT NU", font=font(14), fill=MUTED, anchor="ls")
    d.text((x0, 76), fmt(int(bet * mult)), font=font(34), fill=TEXT, anchor="ls")
    d.text((W - 24, 76), f"x{mult:.2f}", font=font(24), fill=LIME, anchor="rs")
    y = 92
    if state != "play":
        won = state == "won"
        d.rounded_rectangle([x0, y, W - 24, y + 156], radius=16, fill=PANEL, outline=GREEN if won else RED, width=3)
        d.text(((x0 + W - 24) / 2, y + 58), "CASHED OUT" if won else "WRONG GUESS", font=font(28), fill=GREEN if won else RED, anchor="mm")
        d.text(((x0 + W - 24) / 2, y + 104), f"+{fmt(int(bet * mult))}" if won else f"-{fmt(bet)}", font=font(22),
               fill=TEXT, anchor="mm")
        return _png(im)
    for label, m, chance, pay in options:
        ok = m > 0
        d.rounded_rectangle([x0, y, W - 24, y + 74], radius=14, fill=PANEL, outline=LINE, width=2)
        up = label.startswith("H")
        d.text((x0 + 18, y + 25), label.upper(), font=font(16), fill=TEXT if ok else GREY, anchor="lm")
        d.text((x0 + 18, y + 53), f"{chance:.0%} kans" if ok else "kan niet", font=font(14, bold=False), fill=MUTED, anchor="lm")
        d.text((W - 42, y + 27), fmt(pay) if ok else "—", font=font(24), fill=LIME if ok else GREY, anchor="rm")
        if ok:
            tx = W - 42 - d.textlength(f"x{m:.2f}", font=font(14, bold=False))
            d.text((W - 42, y + 54), f"x{m:.2f}", font=font(14, bold=False), fill=MUTED, anchor="rm")
            ax, ay = tx - 14, y + 54
            d.polygon([(ax - 7, ay + 5), (ax + 7, ay + 5), (ax, ay - 7)] if up else [(ax - 7, ay - 5), (ax + 7, ay - 5), (ax, ay + 7)],
                      fill=GREEN if up else RED)
        y += 84
    return _png(im)
