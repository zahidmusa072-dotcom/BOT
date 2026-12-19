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

# Thema "midnight": donkerblauwe tafel, mint accent
INK = (10, 13, 22)
BG_TOP = (17, 24, 40)
BG_BOTTOM = (8, 10, 18)
PANEL = (20, 27, 44)
LINE = (40, 50, 74)
TEXT = (238, 241, 247)
MUTED = (140, 150, 172)
MINT = (0, 255, 159)
LIME = MINT  # oude naam, voor code die LIME nog gebruikt
GREEN = (46, 204, 128)
RED = (240, 72, 90)
GREY = (110, 120, 142)
FACE = (250, 251, 253)
FACE_EDGE = (206, 212, 224)
SUIT_RED = (235, 64, 82)
SUIT_BLACK = (20, 26, 40)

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


def _tint(color, alpha: float, base=FACE):
    return tuple(round(base[i] + (color[i] - base[i]) * alpha) for i in range(3))


@functools.lru_cache(maxsize=160)
def card_face(rank: str, suit: str, w: int = 84) -> Image.Image:
    """Minimal kaart: grote rang linksboven, klein symbool eronder, groot symbool als watermerk rechtsonder."""
    h = int(w * 1.4)
    W, H = w * SS, h * SS
    r = W * 0.12
    color = SUIT_RED if is_red(suit) else SUIT_BLACK
    face = Image.new("RGBA", (W, H), FACE + (255,))
    d = ImageDraw.Draw(face)
    draw_suit(d, suit, W * 0.72, H * 0.74, W * 0.86, _tint(color, 0.13))  # watermerk, loopt van de kaart af
    d.text((W * 0.12, H * 0.035), rank, font=font(int(W * (0.36 if rank != "10" else 0.31))), fill=color, anchor="la")
    draw_suit(d, suit, W * 0.24, H * 0.43, W * 0.2, color)
    if rank in ("J", "Q", "K"):  # plaatje: donker labeltje onderaan
        label = {"J": "JACK", "Q": "QUEEN", "K": "KING"}[rank]
        f = font(int(W * 0.125))
        tw = d.textlength(label, font=f)
        d.rounded_rectangle([W * 0.1, H * 0.8, W * 0.1 + tw + W * 0.14, H * 0.92], radius=H * 0.06, fill=SUIT_BLACK)
        d.text((W * 0.17, H * 0.86), label, font=f, fill=MINT, anchor="lm")
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, W - 1, H - 1], radius=r, fill=255)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    im.paste(face, (0, 0), mask)
    ImageDraw.Draw(im).rounded_rectangle([0, 0, W - 1, H - 1], radius=r, outline=FACE_EDGE, width=SS)
    return _shadowed(im.resize((w, h), Image.LANCZOS))


@functools.lru_cache(maxsize=8)
def card_back(w: int = 84) -> Image.Image:
    h = int(w * 1.4)
    W, H = w * SS, h * SS
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = W * 0.12
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=r, fill=(18, 26, 44), outline=(52, 66, 96), width=SS)
    for n, alpha in enumerate((150, 70, 34)):  # ringen naar binnen
        inset = W * (0.09 + n * 0.08)
        d.rounded_rectangle([inset, inset, W - inset, H - inset], radius=max(2, r - inset * 0.6),
                            outline=(0, 255, 159, alpha), width=SS)
    cx, cy, rr = W / 2, H / 2, W * 0.17
    d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=MINT)
    d.text((cx, cy + SS), "S", font=font(int(W * 0.22)), fill=INK, anchor="mm")
    return _shadowed(im.resize((w, h), Image.LANCZOS))


def card(c, w: int = 84) -> Image.Image:
    """c = (rang, symbool), of None voor een dichte kaart."""
    return card_back(w) if c is None else card_face(c[0], c[1], w)


# ---------------- tafel ----------------
@functools.lru_cache(maxsize=8)
def _table_base(w: int, h: int) -> Image.Image:
    col = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        col.putpixel((0, y), tuple(round(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * t) for i in range(3)))
    im = col.resize((w, h)).convert("RGBA")
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([w * 0.55, -h * 0.5, w * 1.1, h * 0.6], fill=(0, 255, 159, 34))
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(h / 3)))
    ImageDraw.Draw(im).line([(0, 0), (w, 0)], fill=MINT, width=3)
    return im


def _table(w: int, h: int) -> Image.Image:
    return _table_base(w, h).copy()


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
    "play": ("IN PLAY", MINT, INK),
    "win": ("WIN", GREEN, INK),
    "blackjack": ("BLACKJACK", GREEN, INK),
    "push": ("PUSH", GREY, INK),
    "lose": ("LOST", RED, TEXT),
}


def render_blackjack(dealer, player, dealer_val: str, player_val: str, player_name: str, state: str) -> io.BytesIO:
    """Compacte tafel (640x190): dealer links, speler rechts. dealer/player: (rang, symbool) of None (dicht)."""
    W, H, CW = 640, 190, 78
    im = _table(W, H)
    d = ImageDraw.Draw(im)
    half = W // 2
    d.line([(half, 20), (half, H - 20)], fill=LINE, width=2)

    def side(x: int, title: str, value, cards, value_bg, value_fg):
        end = _pill(d, x, 14, title, PANEL, MUTED, 13)
        _pill(d, end + 6, 14, str(value), value_bg, value_fg, 13)
        _row(im, cards, x - 8, 48, CW, half - 30)

    side(18, "DEALER", dealer_val, dealer, LINE, TEXT)
    pv = int(player_val) if str(player_val).isdigit() else 0
    side(half + 18, player_name.upper()[:12], player_val, player, RED if pv > 21 else MINT, TEXT if pv > 21 else INK)
    label, bg, fg = STATE_PILL[state]
    f = font(12)
    _pill(d, W - 18 - int(d.textlength(label, font=f)) - 28, 15, label, bg, fg, 12)
    return _png(im)


def render_highlow(trail, current, bet: int, mult: float, options, state: str, fmt) -> io.BytesIO:
    """Compact (640x190). trail: eerdere kaarten (oud -> nieuw), current: huidige kaart of None (draait nog).
    options: [(label, mult, kans, uitbetaling)] voor hoger/lager."""
    W, H = 640, 190
    im = _table(W, H)
    d = ImageDraw.Draw(im)

    small = 46
    for n, c in enumerate(trail[-4:]):  # eerdere kaarten klein en wat donkerder
        ci = card(c, small).copy()
        dark = Image.new("RGBA", ci.size, INK + (130,))
        dark.putalpha(ci.getchannel("A").point(lambda v: v * 0.45))
        ci.alpha_composite(dark)
        im.alpha_composite(ci, (12 + n * 26, 86))
    cx = 12 + max(0, min(len(trail), 4) - 1) * 26 + (small + 16 if trail else 0)
    im.alpha_composite(card(current, 104), (max(cx, 24), 12))

    x0, x1 = 322, W - 18
    d.text((x0, 30), "CASH OUT NU", font=font(11), fill=MUTED, anchor="ls")
    d.text((x0, 60), fmt(int(bet * mult)), font=font(27), fill=TEXT, anchor="ls")
    d.text((x1, 60), f"x{mult:.2f}", font=font(19), fill=MINT, anchor="rs")
    y = 72
    if state != "play":
        won = state == "won"
        d.rounded_rectangle([x0, y, x1, y + 106], radius=14, fill=PANEL, outline=GREEN if won else RED, width=2)
        d.text(((x0 + x1) / 2, y + 40), "CASHED OUT" if won else "WRONG GUESS", font=font(21), fill=GREEN if won else RED, anchor="mm")
        d.text(((x0 + x1) / 2, y + 74), f"+{fmt(int(bet * mult))}" if won else f"-{fmt(bet)}", font=font(17), fill=TEXT, anchor="mm")
        return _png(im)
    for label, m, chance, pay in options:
        ok = m > 0
        up = label.startswith("H")
        d.rounded_rectangle([x0, y, x1, y + 50], radius=12, fill=PANEL, outline=LINE, width=2)
        ax, ay = x0 + 20, y + 25
        d.polygon([(ax - 7, ay + 5), (ax + 7, ay + 5), (ax, ay - 7)] if up else [(ax - 7, ay - 5), (ax + 7, ay - 5), (ax, ay + 7)],
                  fill=(GREEN if up else RED) if ok else GREY)
        d.text((x0 + 38, y + 17), label.upper(), font=font(13), fill=TEXT if ok else GREY, anchor="lm")
        d.text((x0 + 38, y + 35), f"{chance:.0%} kans · x{m:.2f}" if ok else "kan niet", font=font(11, bold=False), fill=MUTED, anchor="lm")
        d.text((x1 - 14, y + 25), fmt(pay) if ok else "—", font=font(20), fill=MINT if ok else GREY, anchor="rm")
        y += 56
    return _png(im)
