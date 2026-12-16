"""Tekent alle eigen emoji van Sensa en zet ze in assets/emoji/.

Alles is met code getekend in één eigen stijl ("sticker"): een inktzwarte rand, kleurverloop,
een glans linksboven. Er worden geen bestaande emoji gebruikt.

- assets/emoji/anim/*.gif   geanimeerde emoji (munt, kaart, slots-rol, diamant, mijn, cash, lottery)
- assets/emoji/static/*.png stilstaande emoji (de zes slots-symbolen, de mijn)

Een animatie is een functie frame(t) die voor een moment t (0..1) één beeldje tekent. Alle beeldjes
achter elkaar vormen een GIF die naadloos herhaalt. De bot uploadt alles bij het opstarten als
app-emoji (zie cogs/games.py).

Draaien vanuit de hoofdmap:  python tools/make_animations.py     (nodig: Pillow)
"""
import math
import os
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_ANIM = os.path.join(ROOT, "assets", "emoji", "anim")
OUT_STATIC = os.path.join(ROOT, "assets", "emoji", "static")
FONT_BOLD = os.path.join(ROOT, "assets", "fonts", "SpaceGrotesk-Bold.ttf")
CASH = os.path.join(ROOT, "assets", "emoji", "cash_512.png")

SIZE = 128  # grootte van een emoji
S = 4  # tekenen op 4x en daarna verkleinen geeft zachte randen
BIG = SIZE * S
TAU = math.tau

INK = (11, 12, 15, 255)
LIME = (198, 243, 107, 255)
WHITE = (255, 255, 255, 255)


# ---------------- gereedschap ----------------
def blank(w=BIG, h=None):
    return Image.new("RGBA", (w, h or w), (0, 0, 0, 0))


def small(im):
    return im.resize((SIZE, SIZE), Image.LANCZOS)


def font(size):
    return ImageFont.truetype(FONT_BOLD, round(size))


def P(points):
    """Punten in emoji-maat (0..128) naar tekenmaat."""
    return [(x * S, y * S) for x, y in points]


def mask_of(draw_fn, w=BIG, h=None) -> Image.Image:
    m = Image.new("L", (w, h or w), 0)
    draw_fn(ImageDraw.Draw(m))
    return m


def paint(base: Image.Image, mask: Image.Image, top, bottom=None):
    """Vult de vorm in het masker met een kleurverloop van boven (top) naar beneden (bottom)."""
    box = mask.getbbox()
    if not box:
        return
    w, h = box[2] - box[0], box[3] - box[1]
    if bottom is None:
        fill = Image.new("RGBA", (w, h), top)
    else:
        ramp = Image.linear_gradient("L").resize((w, h))
        fill = Image.composite(Image.new("RGBA", (w, h), bottom), Image.new("RGBA", (w, h), top), ramp)
    layer = blank(*base.size)
    layer.paste(fill, box[:2])
    base.paste(layer, (0, 0), mask)


def ball(base: Image.Image, cx, cy, r, light, dark, gloss=True):
    """Een bol met licht van linksboven (alles in emoji-maat)."""
    cx, cy, r = cx * S, cy * S, r * S
    d = round(r * 2)
    ramp = Image.radial_gradient("L").resize((d * 2, d * 2))
    ox, oy = round(d - r * 0.62), round(d - r * 0.68)  # het lichtpunt ligt linksboven het midden
    ramp = ramp.crop((ox, oy, ox + d, oy + d))
    fill = Image.composite(Image.new("RGBA", (d, d), dark), Image.new("RGBA", (d, d), light), ramp)
    m = mask_of(lambda dd: dd.ellipse([0, 0, d - 1, d - 1], fill=255), d, d)
    base.paste(fill, (round(cx - r), round(cy - r)), m)
    if gloss:
        glaze(base, lambda g: g.ellipse([cx - r * 0.55, cy - r * 0.62, cx - r * 0.12, cy - r * 0.3], fill=(255, 255, 255, 190)))


def glaze(base: Image.Image, draw_fn):
    """Tekent iets half-doorzichtigs óver de afbeelding (ImageDraw zelf mengt niet, maar vervangt)."""
    layer = blank(*base.size)
    draw_fn(ImageDraw.Draw(layer))
    base.alpha_composite(layer)


def sticker(im: Image.Image, width=3.2, color=INK) -> Image.Image:
    """Zet een rand om alles wat getekend is. Dat geeft de sticker-stijl en een strakke rand in een GIF."""
    w = width * S
    a = im.getchannel("A").filter(ImageFilter.GaussianBlur(w * 0.55)).point(lambda v: 255 if v > 26 else 0)
    out = Image.new("RGBA", im.size, color)
    out.putalpha(a)
    out.alpha_composite(im)
    return out


def paste_center(base, im, cx, cy):
    base.alpha_composite(im, (round(cx - im.width / 2), round(cy - im.height / 2)))


def shine(im: Image.Image, t: float, width=0.2, strength=165) -> Image.Image:
    """Een schuine lichtstreep die van links naar rechts over de afbeelding trekt (alleen waar iets getekend is)."""
    w, h = im.size
    band = Image.new("L", (w, h), 0)
    x = (-0.6 + t * 2.2) * w
    bw = width * w
    ImageDraw.Draw(band).polygon([(x, 0), (x + bw, 0), (x + bw - h * 0.5, h), (x - h * 0.5, h)], fill=strength)
    band = band.filter(ImageFilter.GaussianBlur(w * 0.025))
    out = im.copy()
    out.paste(Image.new("RGBA", (w, h), WHITE), (0, 0), ImageChops.multiply(band, im.getchannel("A")))
    return out


def sparkle(base: Image.Image, x, y, r, amount, color=WHITE):
    """Een vierpuntig sterretje met rand; amount (0..1) bepaalt hoe groot hij is."""
    if amount <= 0.12:
        return
    x, y, r = x * S, y * S, r * S * amount
    k = r * 0.24
    layer = blank(*base.size)
    ImageDraw.Draw(layer).polygon(
        [(x, y - r), (x + k, y - k), (x + r, y), (x + k, y + k), (x, y + r), (x - k, y + k), (x - r, y), (x - k, y - k)], fill=color
    )
    base.alpha_composite(sticker(layer, 1.6))


def bezier(p0, p1, p2, n=14):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0], (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]) for t in (i / n for i in range(n + 1))]


def leaf(base, x, y, w, h, angle):
    """Een blaadje met nerf, gedraaid om zijn steel."""
    im = blank(round(w * S * 2), round(w * S * 2))
    c = im.width / 2
    m = mask_of(lambda d: d.polygon([(c, c), *bezier((c, c), (c + w * S * 0.5, c - h * S), (c + w * S, c)), *bezier((c + w * S, c), (c + w * S * 0.5, c + h * S * 0.55), (c, c))], fill=255), im.width)
    paint(im, m, (126, 214, 74, 255), (52, 138, 44, 255))
    ImageDraw.Draw(im).line([(c + 3 * S, c), (c + w * S * 0.86, c - 1 * S)], fill=(38, 104, 36, 255), width=round(1.6 * S))
    im = im.rotate(angle, resample=Image.BICUBIC)
    paste_center(base, im, x * S, y * S)


# ---------------- de symbolen (stilstaand) ----------------
def draw_gem() -> Image.Image:
    """De Sensa-diamant: geslepen, in limoen. Elk vlak heeft zijn eigen tint, alsof het licht van linksboven komt."""
    im = blank()
    d = ImageDraw.Draw(im)
    T1, M, T2 = (38, 24), (64, 24), (90, 24)
    G0, G1, G2, G3, G4 = (12, 50), (42, 50), (64, 50), (86, 50), (116, 50)
    A = (64, 116)
    facets = [
        ([G0, T1, G1], (226, 255, 160)), ([T1, M, G2, G1], (246, 255, 214)), ([M, T2, G3, G2], (205, 246, 120)), ([T2, G4, G3], (158, 214, 70)),
        ([G0, G1, A], (170, 228, 82)), ([G1, G2, A], (124, 196, 52)), ([G2, G3, A], (92, 168, 40)), ([G3, G4, A], (60, 132, 32)),
    ]
    for pts, col in facets:
        d.polygon(P(pts), fill=col + (255,))
    def lights(g):
        for a, b in [(G0, G4), (T1, G1), (M, G2), (T2, G3), (G1, A), (G2, A), (G3, A)]:  # dunne lijntjes tussen de vlakken
            g.line(P([a, b]), fill=(255, 255, 255, 120), width=round(1.1 * S))
        g.polygon(P([(44, 28), (58, 28), (56, 44), (47, 44)]), fill=(255, 255, 255, 170))  # glans op de tafel

    glaze(im, lights)
    return sticker(im)


def draw_cherry() -> Image.Image:
    im = blank()
    d = ImageDraw.Draw(im)
    for end in [(40, 80), (90, 86)]:
        d.line(P(bezier((70, 20), ((end[0] + 70) / 2 + 2, 30), end)), fill=(92, 150, 50, 255), width=round(4.5 * S), joint="curve")
    leaf(im, 70, 21, 34, 15, 12)
    ball(im, 40, 86, 26, (255, 110, 116, 255), (168, 14, 44, 255))
    ball(im, 90, 92, 24, (255, 96, 104, 255), (150, 10, 40, 255))
    return sticker(im)


def draw_lemon() -> Image.Image:
    body = blank()
    m = mask_of(lambda d: (d.ellipse(P([(18, 34), (110, 94)]), fill=255), d.ellipse(P([(8, 54), (30, 74)]), fill=255), d.ellipse(P([(98, 54), (120, 74)]), fill=255)))
    paint(body, m, (255, 240, 120, 255), (242, 170, 20, 255))
    glaze(body, lambda g: g.arc(P([(28, 42), (100, 86)]), 200, 300, fill=(255, 255, 255, 210), width=round(4 * S)))
    d = ImageDraw.Draw(body)
    for x, y in [(52, 70), (66, 78), (80, 70), (60, 60), (74, 58)]:  # putjes in de schil
        d.ellipse(P([(x, y), (x + 2.4, y + 2.4)]), fill=(214, 150, 14, 255))
    body = body.rotate(24, resample=Image.BICUBIC)
    im = blank()
    leaf(im, 92, 30, 30, 14, 38)
    im.alpha_composite(body)
    return sticker(im)


def draw_grape() -> Image.Image:
    im = blank()
    d = ImageDraw.Draw(im)
    d.line(P(bezier((64, 34), (62, 22), (72, 12))), fill=(120, 84, 48, 255), width=round(5 * S), joint="curve")
    leaf(im, 66, 26, 34, 16, 20)
    for x, y in [(64, 106), (51, 88), (77, 88), (38, 68), (64, 70), (90, 68), (48, 48), (80, 48)]:
        ball(im, x, y, 15.5, (196, 150, 255, 255), (86, 40, 170, 255))
    return sticker(im)


def draw_bell() -> Image.Image:
    im = blank()
    d = ImageDraw.Draw(im)
    ball(im, 64, 104, 11, (255, 226, 130, 255), (176, 112, 12, 255), gloss=False)  # klepel
    d.ellipse(P([(56, 10), (72, 26)]), fill=(214, 150, 24, 255))  # oog bovenop
    d.ellipse(P([(60.5, 14.5), (67.5, 21.5)]), fill=(0, 0, 0, 0))
    body = mask_of(lambda dd: dd.polygon(P(
        bezier((36, 78), (34, 24), (64, 22)) + bezier((64, 22), (94, 24), (92, 78)) + bezier((92, 78), (98, 90), (110, 94)) + [(110, 100), (18, 100), (18, 94)] + bezier((18, 94), (30, 90), (36, 78))
    ), fill=255))
    paint(im, body, (255, 232, 120, 255), (224, 150, 16, 255))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle(P([(14, 92), (114, 104)]), radius=6 * S, fill=(200, 128, 12, 255))
    d.rounded_rectangle(P([(14, 92), (114, 97)]), radius=3 * S, fill=(255, 214, 96, 255))
    glaze(im, lambda g: g.line(P(bezier((48, 74), (46, 40), (60, 32))), fill=(255, 255, 255, 215), width=round(5 * S), joint="curve"))
    return sticker(im)


def draw_seven() -> Image.Image:
    f = font(124 * S)
    m = mask_of(lambda d: d.text((BIG / 2 + 2 * S, BIG / 2 + 2 * S), "7", font=f, fill=255, anchor="mm"))
    m = m.transform(m.size, Image.AFFINE, (1, 0.16, -0.08 * BIG, 0, 1, 0), resample=Image.BICUBIC)  # schuin, voor vaart
    im = blank()
    paint(im, m, (255, 122, 110, 255), (196, 22, 44, 255))
    hi = ImageChops.multiply(m, mask_of(lambda d: d.rectangle(P([(0, 0), (128, 46)]), fill=90)))
    im.paste(Image.new("RGBA", im.size, WHITE), (0, 0), hi)
    return sticker(sticker(im, 2.6, (255, 214, 92, 255)), 2.6)  # gouden rand, dan de inktrand


def draw_mine(lit: float = 1.0) -> Image.Image:
    """De mijn: een donkere bol met stekels en een rood lampje (lit 0..1 = hoe fel het brandt)."""
    im = blank()
    d = ImageDraw.Draw(im)
    for k in range(8):  # stekels
        a = k * TAU / 8 + TAU / 16
        x0, y0 = 64 + 36 * math.cos(a), 66 + 36 * math.sin(a)
        x1, y1 = 64 + 54 * math.cos(a), 66 + 54 * math.sin(a)
        d.line(P([(x0, y0), (x1, y1)]), fill=(96, 102, 118, 255), width=round(9 * S))
        d.ellipse(P([(x1 - 6.5, y1 - 6.5), (x1 + 6.5, y1 + 6.5)]), fill=(132, 140, 158, 255))
    ball(im, 64, 66, 40, (112, 120, 140, 255), (20, 22, 28, 255))
    d = ImageDraw.Draw(im)
    d.ellipse(P([(50, 52), (78, 80)]), fill=(28, 30, 38, 255))
    red = (round(120 + 135 * lit), round(30 + 60 * lit), round(40 + 50 * lit), 255)
    d.ellipse(P([(54, 56), (74, 76)]), fill=red)
    glaze(im, lambda g: g.ellipse(P([(58, 59), (65, 65)]), fill=(255, 255, 255, round(90 + 150 * lit))))
    return sticker(im)


# ---------------- VoiceMaster-iconen (stilstaand) ----------------
# Eén stijl: een limoen symbool met inktrand. Alles op 128x128, getekend op 4x.
VM_INK = (11, 12, 15, 255)
VM_LIME = (198, 243, 107, 255)
VM_WHITE = (240, 242, 245, 255)


def _vm(draw_fn) -> Image.Image:
    im = blank()
    draw_fn(ImageDraw.Draw(im), im)
    return sticker(im, 4.2)


def vm_lock(open_: bool = False) -> Image.Image:
    def fn(d, im):
        if open_:  # de beugel staat open: naar rechts gedraaid
            d.arc(P([(46, 10), (94, 60)]), 180, 360, fill=VM_WHITE, width=round(10 * S))
            d.line(P([(94, 35), (94, 46)]), fill=VM_WHITE, width=round(10 * S))
        else:
            d.arc(P([(36, 12), (92, 64)]), 180, 360, fill=VM_WHITE, width=round(10 * S))
            d.line(P([(36, 38), (36, 56)]), fill=VM_WHITE, width=round(10 * S))
            d.line(P([(92, 38), (92, 56)]), fill=VM_WHITE, width=round(10 * S))
        body = mask_of(lambda m: m.rounded_rectangle(P([(22, 52), (106, 118)]), radius=14 * S, fill=255))
        paint(im, body, (220, 252, 150, 255), (150, 210, 60, 255))
        d.ellipse(P([(56, 70), (72, 86)]), fill=VM_INK)
        d.rounded_rectangle(P([(60, 80), (68, 102)]), radius=3 * S, fill=VM_INK)
    return _vm(fn)


def vm_ghost() -> Image.Image:
    def fn(d, im):
        pts = bezier((22, 70), (20, 12), (64, 12)) + bezier((64, 12), (108, 12), (106, 70))
        pts += [(106, 112), (92, 100), (78, 114), (64, 100), (50, 114), (36, 100), (22, 112)]
        m = mask_of(lambda mm: mm.polygon(P(pts), fill=255))
        paint(im, m, (250, 251, 255, 255), (200, 206, 220, 255))
        d.ellipse(P([(42, 46), (56, 64)]), fill=VM_INK)
        d.ellipse(P([(72, 46), (86, 64)]), fill=VM_INK)
        d.ellipse(P([(56, 72), (72, 84)]), fill=(70, 74, 90, 255))
    return _vm(fn)


def vm_eye() -> Image.Image:
    def fn(d, im):
        m = mask_of(lambda mm: mm.polygon(P(bezier((8, 64), (64, 4), (120, 64)) + bezier((120, 64), (64, 124), (8, 64))), fill=255))
        paint(im, m, (250, 251, 255, 255), (214, 220, 230, 255))
        ball(im, 64, 64, 26, (220, 252, 150, 255), (110, 180, 40, 255), gloss=False)
        d = ImageDraw.Draw(im)
        d.ellipse(P([(52, 52), (76, 76)]), fill=VM_INK)
        d.ellipse(P([(56, 54), (64, 62)]), fill=VM_WHITE)
    return _vm(fn)


def vm_crown() -> Image.Image:
    def fn(d, im):
        pts = [(14, 46), (40, 70), (64, 24), (88, 70), (114, 46), (104, 104), (24, 104)]
        m = mask_of(lambda mm: mm.polygon(P(pts), fill=255))
        paint(im, m, (255, 232, 120, 255), (224, 150, 16, 255))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle(P([(22, 98), (106, 114)]), radius=5 * S, fill=(200, 128, 12, 255))
        for x, y, col in ((14, 46, VM_LIME), (64, 24, (255, 96, 110, 255)), (114, 46, VM_LIME)):
            d.ellipse(P([(x - 8, y - 8), (x + 8, y + 8)]), fill=col)
        d.ellipse(P([(58, 76), (70, 88)]), fill=(120, 200, 255, 255))
    return _vm(fn)


def vm_disconnect() -> Image.Image:
    """Iemand eruit zetten: een poppetje met een rood kruis."""
    def fn(d, im):
        ball(im, 50, 40, 20, (250, 251, 255, 255), (196, 202, 216, 255), gloss=False)
        body = mask_of(lambda mm: mm.pieslice(P([(14, 64), (86, 136)]), 180, 360, fill=255))
        paint(im, body, (250, 251, 255, 255), (196, 202, 216, 255))
        d = ImageDraw.Draw(im)
        d.ellipse(P([(70, 64), (118, 112)]), fill=(242, 72, 80, 255))
        d.line(P([(84, 78), (104, 98)]), fill=VM_WHITE, width=round(7 * S))
        d.line(P([(104, 78), (84, 98)]), fill=VM_WHITE, width=round(7 * S))
    return _vm(fn)


def vm_music() -> Image.Image:
    def fn(d, im):
        d.polygon(P([(46, 28), (106, 14), (106, 30), (46, 44)]), fill=VM_LIME)
        d.line(P([(48, 30), (48, 92)]), fill=VM_LIME, width=round(9 * S))
        d.line(P([(104, 16), (104, 80)]), fill=VM_LIME, width=round(9 * S))
        ball(im, 34, 94, 17, (220, 252, 150, 255), (110, 180, 40, 255))
        ball(im, 90, 82, 17, (220, 252, 150, 255), (110, 180, 40, 255))
    return _vm(fn)


def vm_info() -> Image.Image:
    def fn(d, im):
        ball(im, 64, 64, 54, (120, 190, 255, 255), (40, 100, 220, 255))
        d = ImageDraw.Draw(im)
        d.ellipse(P([(56, 28), (72, 44)]), fill=VM_WHITE)
        d.rounded_rectangle(P([(56, 52), (72, 100)]), radius=4 * S, fill=VM_WHITE)
    return _vm(fn)


def vm_sign(plus: bool) -> Image.Image:
    def fn(d, im):
        m = mask_of(lambda mm: mm.rounded_rectangle(P([(14, 14), (114, 114)]), radius=26 * S, fill=255))
        paint(im, m, (220, 252, 150, 255), (140, 200, 56, 255))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle(P([(32, 56), (96, 72)]), radius=5 * S, fill=VM_INK)
        if plus:
            d.rounded_rectangle(P([(56, 32), (72, 96)]), radius=5 * S, fill=VM_INK)
    return _vm(fn)


VM_ICONS = {
    "lock": lambda: vm_lock(False), "unlock": lambda: vm_lock(True), "ghost": vm_ghost, "reveal": vm_eye,
    "claim": vm_crown, "disconnect": vm_disconnect, "music": vm_music, "info": vm_info,
    "increase": lambda: vm_sign(True), "decrease": lambda: vm_sign(False),
}


SYMBOLS = {"cherry": draw_cherry, "lemon": draw_lemon, "grape": draw_grape, "bell": draw_bell, "gem": draw_gem, "seven": draw_seven}


# ---------------- de animaties ----------------
def flip(front: Image.Image, back: Image.Image, t: float, edge) -> Image.Image:
    """Draait een plaatje om zijn verticale as: de breedte krimpt en groeit, halverwege wisselt de kant."""
    c = math.cos(t * TAU)
    face = front if c >= 0 else back
    w = max(0.05, abs(c))
    squeezed = face.resize((max(4, round(face.width * w)), face.height), Image.LANCZOS)
    side = Image.new("RGBA", squeezed.size, edge)  # de dikte: een donkere kopie die een stukje opzij staat
    side.putalpha(squeezed.getchannel("A"))
    shift = (1 - w) * 6 * S * (1 if math.sin(t * TAU) > 0 else -1)
    bob = -abs(math.sin(t * TAU)) * 5 * S
    out = blank()
    paste_center(out, side, BIG / 2 + shift, BIG / 2 + 3 * S + bob)
    paste_center(out, squeezed, BIG / 2, BIG / 2 + 3 * S + bob)
    return sticker(out)


def coin_face(kind: str) -> Image.Image:
    r = 52
    d0 = r * 2 * S
    im = blank(d0)
    rim = mask_of(lambda d: d.ellipse([0, 0, d0 - 1, d0 - 1], fill=255), d0)
    paint(im, rim, (255, 236, 150, 255), (196, 132, 14, 255))
    d = ImageDraw.Draw(im)
    for k in range(40):  # kartelrand
        a = k * TAU / 40
        d.line([(r * S + (r - 1) * S * math.cos(a), r * S + (r - 1) * S * math.sin(a)), (r * S + (r - 6.5) * S * math.cos(a), r * S + (r - 6.5) * S * math.sin(a))], fill=(170, 108, 8, 255), width=round(1.5 * S))
    field = mask_of(lambda dd: dd.ellipse([8 * S, 8 * S, d0 - 8 * S, d0 - 8 * S], fill=255), d0)
    paint(im, field, (232, 168, 30, 255), (255, 222, 110, 255))  # omgekeerd verloop: het veld ligt iets verdiept
    d = ImageDraw.Draw(im)
    d.ellipse([13 * S, 13 * S, d0 - 13 * S, d0 - 13 * S], outline=(255, 240, 170, 255), width=round(1.6 * S))
    c = r * S
    if kind == "heads":
        f = font(66 * S)
        d.text((c + 2 * S, c + 4 * S), "S", font=f, fill=(150, 92, 6, 255), anchor="mm")  # schaduw
        d.text((c - 1 * S, c + 1 * S), "S", font=f, fill=(255, 246, 200, 255), anchor="mm")  # lichtrand
        d.text((c, c + 2 * S), "S", font=f, fill=(206, 138, 16, 255), anchor="mm")
    else:
        def star(off, col, rr=27):
            pts = []
            for i in range(10):
                a = -TAU / 4 + i * TAU / 10
                q = rr if i % 2 == 0 else rr * 0.45
                pts.append((c + off * S + q * S * math.cos(a), c + (off + 1) * S + q * S * math.sin(a)))
            d.polygon(pts, fill=col)
        star(2, (150, 92, 6, 255))
        star(-1, (255, 246, 200, 255))
        star(0, (206, 138, 16, 255))
    return im


def make_coin():
    heads, tails = coin_face("heads"), coin_face("tails")
    return lambda t: small(flip(heads, tails, t, (150, 92, 6, 255)))


def make_card():
    w, h = 80 * S, 110 * S
    rr = 13 * S
    back = blank(w, h)
    paint(back, mask_of(lambda d: d.rounded_rectangle([0, 0, w - 1, h - 1], radius=rr, fill=255), w, h), (30, 33, 42, 255), (11, 12, 15, 255))
    lat = blank(w, h)  # ruitpatroon, alleen binnen de rand
    dl = ImageDraw.Draw(lat)
    for k in range(-12, 24):
        dl.line([(k * 11 * S, 0), (k * 11 * S + h, h)], fill=(198, 243, 107, 70), width=round(1.2 * S))
        dl.line([(k * 11 * S, 0), (k * 11 * S - h, h)], fill=(198, 243, 107, 70), width=round(1.2 * S))
    inner = mask_of(lambda d: d.rounded_rectangle([9 * S, 9 * S, w - 9 * S, h - 9 * S], radius=7 * S, fill=255), w, h)
    back.paste(lat, (0, 0), ImageChops.multiply(lat.getchannel("A"), inner))
    d = ImageDraw.Draw(back)
    d.rounded_rectangle([3 * S, 3 * S, w - 3 * S, h - 3 * S], radius=rr - 3 * S, outline=LIME, width=round(3.5 * S))
    d.ellipse([w / 2 - 21 * S, h / 2 - 21 * S, w / 2 + 21 * S, h / 2 + 21 * S], fill=LIME)
    d.text((w / 2, h / 2 + 1.5 * S), "S", font=font(32 * S), fill=INK, anchor="mm")

    face = blank(w, h)
    paint(face, mask_of(lambda d: d.rounded_rectangle([0, 0, w - 1, h - 1], radius=rr, fill=255), w, h), (255, 255, 255, 255), (226, 228, 236, 255))
    d = ImageDraw.Draw(face)
    d.text((w / 2, h / 2 + 2 * S), "?", font=font(70 * S), fill=INK, anchor="mm")
    for cx, cy in [(15, 16), (65, 94)]:  # limoen ruitjes in de hoeken
        d.polygon([((cx) * S, (cy - 8) * S), ((cx + 6) * S, cy * S), (cx * S, (cy + 8) * S), ((cx - 6) * S, cy * S)], fill=(124, 196, 52, 255))
    return lambda t: small(flip(back, face, t, (70, 76, 90, 255)))


def make_reel():
    names = list(SYMBOLS)
    cell = 100 * S
    strip = blank(BIG, cell * (len(names) + 2))
    for i in range(len(names) + 2):  # twee extra, zodat het einde naadloos op het begin aansluit
        sym = SYMBOLS[names[i % len(names)]]().resize((round(BIG * 0.7), round(BIG * 0.7)), Image.LANCZOS)
        paste_center(strip, sym, BIG / 2, cell * i + cell / 2)
    box = [12 * S, 6 * S, BIG - 12 * S, BIG - 6 * S]
    window = mask_of(lambda d: d.rounded_rectangle(box, radius=20 * S, fill=255))
    shade = Image.linear_gradient("L").resize((BIG, BIG // 2))  # donker aan boven- en onderkant: de rol is rond

    def frame(t):
        acc = None  # bewegingsonscherpte: het gemiddelde van vier posities vlak na elkaar
        for k in range(4):
            y = ((t + k * 0.012) % 1) * cell * len(names)
            part = strip.crop((0, round(y), BIG, round(y) + BIG))
            acc = part if acc is None else Image.blend(acc, part, 1 / (k + 1))
        out = blank()
        paint(out, window, (44, 47, 58, 255), (20, 21, 27, 255))
        out.paste(acc, (0, 0), ImageChops.multiply(acc.getchannel("A"), window))
        dark = Image.new("RGBA", (BIG, BIG), (8, 9, 12, 255))
        edge = Image.new("L", (BIG, BIG), 0)
        edge.paste(ImageChops.invert(shade).point(lambda v: max(0, v - 120) * 2), (0, 0))
        edge.paste(shade.point(lambda v: max(0, v - 120) * 2), (0, BIG // 2))
        out.paste(dark, (0, 0), ImageChops.multiply(edge, window))
        ImageDraw.Draw(out).rounded_rectangle(box, radius=20 * S, outline=LIME, width=round(4.5 * S))
        return small(sticker(out, 2.4))

    return frame


def make_gem():
    gem = draw_gem()

    def frame(t):
        pulse = 0.9 + 0.045 * math.sin(t * TAU)
        g = shine(gem, t).resize((round(BIG * pulse), round(BIG * pulse)), Image.LANCZOS)
        out = blank()
        paste_center(out, g, BIG / 2, BIG / 2 + 5 * S)
        sparkle(out, 106, 20, 15, math.sin(t * math.pi) ** 2)
        sparkle(out, 18, 34, 11, math.sin(((t + 0.5) % 1) * math.pi) ** 2)
        return small(out)

    return frame


def make_boom():
    def burst(d, r, color, points, inner, rot):
        pts = []
        for i in range(points * 2):
            a = rot + i * math.pi / points
            q = r if i % 2 == 0 else r * inner
            pts.append((BIG / 2 + q * math.cos(a), BIG / 2 + q * math.sin(a)))
        d.polygon(pts, fill=color)

    def frame(t):
        out = blank()
        if t < 0.36:  # de mijn trilt en het lampje knippert steeds sneller
            k = t / 0.36
            lit = 0.5 + 0.5 * math.sin(k * k * 26)
            mine = draw_mine(lit).resize((round(BIG * (0.82 + 0.1 * k)),) * 2, Image.LANCZOS)
            paste_center(out, mine, BIG / 2 + math.sin(t * 70) * 3.5 * S * k, BIG / 2)
            return small(out)
        k = (t - 0.36) / 0.64  # de knal groeit, de brokken vliegen weg
        grow = 1 - (1 - k) ** 3
        shrink = 1 - max(0, (k - 0.72) / 0.28)
        layer = blank()
        d = ImageDraw.Draw(layer)
        r = (22 + 36 * grow) * S * max(0.25, shrink)
        burst(d, r, (255, 96, 44, 255), 11, 0.6, 0.2 + k)
        burst(d, r * 0.74, (255, 196, 54, 255), 9, 0.58, 0.6 - k)
        burst(d, r * 0.44, (255, 250, 214, 255), 8, 0.6, 0.1)
        for i in range(7):
            a = i * TAU / 7 + 0.4
            dist = (30 + 30 * grow) * S
            pr = (5.5 - 3.5 * k) * S
            x, y = BIG / 2 + dist * math.cos(a), BIG / 2 + dist * math.sin(a)
            d.ellipse([x - pr, y - pr, x + pr, y + pr], fill=(90, 96, 112, 255) if i % 2 else (255, 150, 50, 255))
        out.alpha_composite(sticker(layer, 2.6))
        return small(out)

    return frame


def make_cashwin():
    cash = Image.open(CASH).convert("RGBA").resize((108 * S, 108 * S), Image.LANCZOS)

    def frame(t):
        out = blank()
        bounce = -abs(math.sin(t * TAU)) * 6 * S
        paste_center(out, shine(cash, t, strength=200), BIG / 2, BIG / 2 + 8 * S + bounce)
        sparkle(out, 106, 22, 16, math.sin(t * math.pi) ** 2, (255, 246, 200, 255))
        sparkle(out, 18, 34, 12, math.sin(((t + 0.4) % 1) * math.pi) ** 2, LIME)
        sparkle(out, 100, 104, 10, math.sin(((t + 0.7) % 1) * math.pi) ** 2)
        return small(out)

    return frame


def make_draw():
    balls = [("7", (214, 255, 130, 255), (92, 168, 40, 255)), ("3", (178, 186, 255, 255), (74, 70, 200, 255)), ("9", (255, 226, 130, 255), (206, 124, 10, 255))]
    f = font(17 * S)

    def frame(t):
        out = blank()
        ring = blank()
        ImageDraw.Draw(ring).ellipse(P([(8, 8), (120, 120)]), outline=(60, 64, 78, 255), width=round(5 * S))
        out.alpha_composite(sticker(ring, 2))
        order = sorted(range(3), key=lambda i: math.sin(t * TAU + i * TAU / 3))  # de achterste eerst
        for i in order:
            a = t * TAU + i * TAU / 3
            x, y = 64 + 30 * math.cos(a), 64 + 30 * math.sin(a) * 0.86
            hop = -abs(math.sin(a * 1.5)) * 5
            layer = blank()
            num, light, dark = balls[i]
            ball(layer, x, y + hop, 21, light, dark)
            d = ImageDraw.Draw(layer)
            d.ellipse(P([(x - 10.5, y + hop - 9.5), (x + 10.5, y + hop + 11.5)]), fill=(255, 255, 255, 255))
            d.text((x * S, (y + hop + 1.5) * S), num, font=f, fill=INK, anchor="mm")
            out.alpha_composite(sticker(layer, 2.4))
        return small(out)

    return frame


# naam -> (maker, aantal beeldjes, milliseconden per beeldje)
ANIMATIONS = {
    "sensa_coin": (make_coin, 16, 45),
    "sensa_card": (make_card, 16, 50),
    "sensa_reel": (make_reel, 12, 40),
    "sensa_gem": (make_gem, 16, 70),
    "sensa_boom": (make_boom, 18, 60),
    "sensa_cashwin": (make_cashwin, 16, 70),
    "sensa_draw": (make_draw, 18, 50),
}
# naam -> functie die een stilstaand plaatje tekent
STATICS = {f"sensa_s_{name}": fn for name, fn in SYMBOLS.items()} | {"sensa_mine": draw_mine}
STATICS |= {f"sensa_vm_{name}": fn for name, fn in VM_ICONS.items()}


def to_gif_frame(im: Image.Image) -> Image.Image:
    """RGBA -> palet met één doorzichtige kleur (GIF kent geen halve doorzichtigheid)."""
    alpha = im.getchannel("A")
    p = im.convert("RGB").quantize(255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    p.paste(255, alpha.point(lambda a: 255 if a < 120 else 0))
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
    os.makedirs(OUT_ANIM, exist_ok=True)
    os.makedirs(OUT_STATIC, exist_ok=True)
    too_big = False
    for name, fn in STATICS.items():
        path = os.path.join(OUT_STATIC, f"{name}.png")
        small(fn()).save(path, optimize=True)
        print(f"{name}.png  {os.path.getsize(path) / 1024:.0f} KB")
    for name, (_, _, ms) in ANIMATIONS.items():
        path = os.path.join(OUT_ANIM, f"{name}.gif")
        save_gif(path, render(name), ms)
        kb = os.path.getsize(path) / 1024
        too_big |= kb > 256
        print(f"{name}.gif  {kb:.0f} KB" + ("  TE GROOT (max 256 KB)" if kb > 256 else ""))
    if too_big:
        sys.exit(1)


if __name__ == "__main__":
    main()
