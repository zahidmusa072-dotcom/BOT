"""Spellen met cash: coinflip, roulette (met wiel-afbeelding) en mines (met knoppen).

Commands: cash, daily, give, addmoney, cf, roulette, mines. Ook met prefix w (bv. wcf all).
Alle bedragen zijn cash; het icoon is de stapel biljetten (CASH_EMOJI of de app-emoji "sensa_cash").
Maximale inzet 250,000; "all" zet dat maximum in.
"""
import asyncio
import functools
import io
import logging
import math
import os
import random
import re

import discord
from discord.ext import commands

from core import config
from core.guard import ActiveSet
from core.utils import now

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # Pillow is optioneel: zonder Pillow geen afbeeldingen
    Image = None

log = logging.getLogger("games")

# ---------------- instellingen ----------------
START_BALANCE = 10_000
DAILY_AMOUNT = 5_000
DAILY_COOLDOWN = 24 * 3600
STREAK_GRACE = 48 * 3600  # binnen 48 uur opnieuw claimen houdt je streak in leven
MIN_BET = 10
CLAIM_AMOUNT = 1_000_000_000_000  # .claim: eenmalige beloning
CLAIM_SPOTS = 10  # voor de eerste 10 mensen per server
MAX_BET = 250_000  # "all" zet maximaal dit in, zoals bij .cf all
HOUSE_EDGE = 0.97  # mines: 3% huisvoordeel
MINES_TILES = 9  # 3x3
MINES_SIDE = 3
MINES_TIMEOUT = 180
EMOJI_NAME = "sensa_cash"
FALLBACK_EMOJI = "💵"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_DIR = os.path.join(ROOT, "assets", "fonts")
EMOJI_PATH = os.path.join(ROOT, "assets", "emoji", "cash.png")  # emoji (128x128)
CASH_ICON_PATH = os.path.join(ROOT, "assets", "emoji", "cash_512.png")  # groot, voor afbeeldingen
EMOJI_DIR = os.path.join(ROOT, "assets", "emoji")  # eigen emoji, getekend door tools/make_animations.py
# sleutel -> (naam van de app-emoji, bestand, gewone emoji als de upload niet lukt)
ANIM_EMOJI = {  # geanimeerd: alleen als GAME_ANIMATIONS aan staat
    "coin": ("sensa_coin", "anim/sensa_coin.gif", "🪙"),
    "card": ("sensa_card", "anim/sensa_card.gif", "🎴"),
    "reel": ("sensa_reel", "anim/sensa_reel.gif", "🎰"),
    "gem": ("sensa_gem", "anim/sensa_gem.gif", "@s_gem"),  # @ = val terug op een andere emoji
    "boom": ("sensa_boom", "anim/sensa_boom.gif", "💥"),
    "cashwin": ("sensa_cashwin", "anim/sensa_cashwin.gif", "@cash"),
    "draw": ("sensa_draw", "anim/sensa_draw.gif", "🎟️"),
}
STATIC_EMOJI = {  # stilstaand: de slots-symbolen en de mijn
    "s_cherry": ("sensa_s_cherry", "static/sensa_s_cherry.png", "🍒"),
    "s_lemon": ("sensa_s_lemon", "static/sensa_s_lemon.png", "🍋"),
    "s_grape": ("sensa_s_grape", "static/sensa_s_grape.png", "🍇"),
    "s_bell": ("sensa_s_bell", "static/sensa_s_bell.png", "🔔"),
    "s_gem": ("sensa_s_gem", "static/sensa_s_gem.png", "💎"),
    "s_seven": ("sensa_s_seven", "static/sensa_s_seven.png", "7️⃣"),
    "mine": ("sensa_mine", "static/sensa_mine.png", "💣"),
}
COIN_SECONDS = 1.3  # zo lang draait de munt voor de uitslag komt

# Sensa kleuren
INK = (11, 12, 15)
PANEL = (18, 19, 24)
BORDER = (30, 32, 38)
BORDER_2 = (42, 45, 53)
TEXT = (236, 237, 239)
MUTED = (163, 166, 175)
LIME = (198, 243, 107)
RED = (229, 72, 77)
RED_LIGHT = (255, 138, 141)
BLACK = (30, 31, 37)
CHIP = (42, 44, 51)
GREEN = (31, 169, 104)
C_LIME = 0xC6F36B
C_RED = 0xE5484D
C_GREEN = 0x248046

WHEEL = [0, 32, 15, 19, 4, 21, 2, 25, 17, 34, 6, 27, 13, 36, 11, 30, 8, 23, 10, 5, 24, 16, 33, 1, 20, 14, 31, 9, 22, 18, 29, 7, 28, 12, 35, 3, 26]
REDS = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}

SCHEMA = """
CREATE TABLE IF NOT EXISTS economy (
    guild_id INTEGER, user_id INTEGER,
    balance INTEGER DEFAULT 0, last_daily INTEGER DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS claims (
    guild_id INTEGER, user_id INTEGER, spot INTEGER, created_at INTEGER,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS roulette_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER, number INTEGER, created_at INTEGER
);
"""


# ---------------- helpers ----------------
def fmt(n: int | float) -> str:
    return f"{int(round(n)):,}"


def fmt_wait(seconds: int) -> str:
    h, m = divmod(max(0, int(seconds)) // 60, 60)
    return f"{h}h {m}m" if h else f"{m}m"


def parse_bet(text: str, balance: int) -> int | None:
    """'1000', '10k', '1.5m', 'all', 'half' -> bedrag. None bij ongeldige invoer."""
    t = text.strip().lower().replace(",", "").replace("_", "")
    if t in ("all", "alles", "max"):
        return min(balance, MAX_BET)
    if t in ("half", "helft"):
        return min(balance // 2, MAX_BET)
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([kmb]?)", t)
    if not m:
        return None
    return int(float(m.group(1)) * {"": 1, "k": 1_000, "m": 1_000_000, "b": 1_000_000_000}[m.group(2)])


def color_of(n: int) -> str:
    return "green" if n == 0 else ("red" if n in REDS else "black")


# (naam, uitbetaling inclusief inzet, check)
SIMPLE_BETS = {
    "red": ("Red", 2, lambda n: n in REDS),
    "black": ("Black", 2, lambda n: n != 0 and n not in REDS),
    "green": ("Green", 36, lambda n: n == 0),
    "even": ("Even", 2, lambda n: n != 0 and n % 2 == 0),
    "odd": ("Odd", 2, lambda n: n % 2 == 1),
    "low": ("1–18", 2, lambda n: 1 <= n <= 18),
    "high": ("19–36", 2, lambda n: 19 <= n <= 36),
    "1st": ("1st dozen", 3, lambda n: 1 <= n <= 12),
    "2nd": ("2nd dozen", 3, lambda n: 13 <= n <= 24),
    "3rd": ("3rd dozen", 3, lambda n: 25 <= n <= 36),
}
BET_ALIASES = {
    "r": "red", "rood": "red", "b": "black", "zwart": "black", "g": "green", "groen": "green", "0": "green",
    "e": "even", "o": "odd", "oneven": "odd", "1-18": "low", "19-36": "high", "laag": "low", "hoog": "high",
    "first": "1st", "second": "2nd", "third": "3rd", "d1": "1st", "d2": "2nd", "d3": "3rd",
}


MAX_NUMBERS = 3  # zoveel getallen mag je tegelijk kiezen bij roulette


def parse_choice(text: str):
    """Geeft (label, uitbetaling, check) of None."""
    t = text.strip().lower()
    t = BET_ALIASES.get(t, t)
    if t in SIMPLE_BETS:
        return SIMPLE_BETS[t]
    if t.isdigit() and 1 <= int(t) <= 36:
        n = int(t)
        return (f"Number {n}", 36, lambda x, n=n: x == n)
    # meerdere getallen (max 3): roulette all 20 12 11 -> de inzet wordt verdeeld, winst 36x op dat deel
    parts = t.replace(",", " ").split()
    if 2 <= len(parts) <= MAX_NUMBERS and all(p.isdigit() and 0 <= int(p) <= 36 for p in parts):
        nums = tuple(dict.fromkeys(int(p) for p in parts))  # dubbele weg, volgorde houden
        if len(nums) == 1:
            return parse_choice(str(nums[0])) if nums[0] else SIMPLE_BETS.get("green")
        return (f"Numbers {', '.join(map(str, nums))}", 36 // len(nums), lambda x, nums=nums: x in nums)
    return None


def mines_multiplier(safe: int, mines: int, tiles: int = MINES_TILES) -> float:
    if safe <= 0:
        return 1.0
    m = 1.0
    for i in range(safe):
        m *= (tiles - i) / (tiles - mines - i)
    return m * HOUSE_EDGE


# ---------------- tekenen ----------------
def _font(size: int, bold: bool = True):
    names = (["SpaceGrotesk-Bold.ttf", "DejaVuSans-Bold.ttf"] if bold else ["SpaceGrotesk-Medium.ttf", "DejaVuSans.ttf"])
    for name in names:
        for path in (os.path.join(FONT_DIR, name), name):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


@functools.lru_cache(maxsize=16)
def _cash_icon(size: int) -> "Image.Image":
    """Het cash-icoon (de stapel biljetten) op een bepaalde grootte."""
    return Image.open(CASH_ICON_PATH).convert("RGBA").resize((size, size), Image.LANCZOS)


@functools.lru_cache(maxsize=38)
def _wheel(win: int | None) -> "Image.Image":
    """Het wiel voor één winnend nummer (560x560). Gecachet, zodat een spin geen wiel opnieuw tekent.

    Met win=None: het kale wiel (0 bovenaan, zonder bal, pijl of uitslag) voor de draai-animatie."""
    S = 2
    img = Image.new("RGB", (560 * S, 560 * S), INK)
    d = ImageDraw.Draw(img)
    cx, cy, n = 280 * S, 280 * S, len(WHEEL)
    step = 360 / n
    off = -WHEEL.index(win) * step if win is not None else 0
    d.ellipse([cx - 236 * S, cy - 236 * S, cx + 236 * S, cy + 236 * S], fill=(21, 22, 27), outline=BORDER_2, width=2 * S)

    def seg(r_out, r_in, a0, a1, fill, outline, w):
        pts = []
        for k in range(13):
            a = math.radians(a0 + (a1 - a0) * k / 12 - 90)
            pts.append((cx + r_out * S * math.cos(a), cy + r_out * S * math.sin(a)))
        for k in range(13):
            a = math.radians(a1 - (a1 - a0) * k / 12 - 90)
            pts.append((cx + r_in * S * math.cos(a), cy + r_in * S * math.sin(a)))
        d.polygon(pts, fill=fill, outline=outline, width=w)

    num_font = _font(15 * S)
    for i, num in enumerate(WHEEL):
        a0 = off + i * step - step / 2
        c = GREEN if num == 0 else (RED if num in REDS else BLACK)
        if num == win and c == RED:
            c = (255, 107, 111)
        seg(222, 170, a0, a0 + step, c, INK, int(1.5 * S))
        seg(168, 140, a0, a0 + step, (16, 17, 21), (36, 38, 45), S)
        am = off + i * step
        txt = Image.new("RGBA", (40 * S, 24 * S), (0, 0, 0, 0))
        ImageDraw.Draw(txt).text((20 * S, 12 * S), str(num), font=num_font, fill=(255, 255, 255), anchor="mm")
        txt = txt.rotate(-am, resample=Image.BICUBIC, expand=True)
        a = math.radians(am - 90)
        x, y = cx + 197 * S * math.cos(a), cy + 197 * S * math.sin(a)
        img.paste(txt, (int(x - txt.width / 2), int(y - txt.height / 2)), txt)

    d.ellipse([cx - 138 * S, cy - 138 * S, cx + 138 * S, cy + 138 * S], fill=(15, 16, 20), outline=BORDER_2, width=2 * S)
    for k in range(8):
        a = math.radians(k * 45 - 90)
        d.line([(cx + 60 * S * math.cos(a), cy + 60 * S * math.sin(a)), (cx + 132 * S * math.cos(a), cy + 132 * S * math.sin(a))], fill=(36, 38, 45), width=2 * S)
    if win is None:
        d.ellipse([cx - 62 * S, cy - 62 * S, cx + 62 * S, cy + 62 * S], fill=(21, 22, 27), outline=BORDER_2, width=2 * S)
        return img.resize((560, 560), Image.LANCZOS)
    hub = {"red": RED, "black": CHIP, "green": GREEN}[color_of(win)]
    d.ellipse([cx - 62 * S, cy - 62 * S, cx + 62 * S, cy + 62 * S], fill=hub, outline=(255, 255, 255), width=2 * S)
    d.text((cx, cy + 2 * S), str(win), font=_font(58 * S), fill=(255, 255, 255), anchor="mm")
    by = cy - 154 * S
    d.ellipse([cx - 9 * S, by - 9 * S, cx + 9 * S, by + 9 * S], fill=(244, 244, 245), outline=INK, width=2 * S)
    top = cy - 240 * S
    d.polygon([(cx - 13 * S, top), (cx + 13 * S, top), (cx, top + 24 * S)], fill=LIME, outline=INK, width=2 * S)
    return img.resize((560, 560), Image.LANCZOS)


SPIN_FRAMES = 20
SPIN_MS = 60
SPIN_SECONDS = SPIN_FRAMES * SPIN_MS / 1000 + 0.5  # zo lang blijft de draai-GIF staan voor de uitslag komt


@functools.lru_cache(maxsize=37)
def render_spin(win: int) -> bytes:
    """GIF (448x240) waarin het wiel uitdraait op het winnende nummer. Gecachet per nummer.

    Het wiel draait met de klok mee en remt af; de bal rolt de andere kant op en valt bovenaan
    in het vakje onder de pijl. Het laatste beeldje toont de uitslag en blijft staan.
    Bewust klein en met weinig kleuren (~200 KB), zodat versturen snel gaat."""
    wh = 240
    W, H = wh * 624 // 336, wh
    u = wh / 336  # alle maten zijn bedacht op 336px hoog
    k = wh / 560
    cx = cy = wh / 2
    face = _wheel(None).resize((wh, wh), Image.LANCZOS)
    final_angle = WHEEL.index(win) * 360 / len(WHEEL)  # zoveel linksom draaien zet het nummer bovenaan

    def px(v: float) -> int:
        return round(v * u)

    base = Image.new("RGB", (W, H), INK)
    d = ImageDraw.Draw(base)
    x0 = wh + px(4)
    d.rounded_rectangle([x0, px(24), x0 + px(18), px(42)], radius=px(5), fill=LIME)
    d.text((x0 + px(9), px(33)), "S", font=_font(px(11)), fill=INK, anchor="mm")
    d.text((x0 + px(24), px(33)), "Roulette", font=_font(px(13)), fill=TEXT, anchor="lm")

    def compose(angle: float, ball: float, t: float) -> "Image.Image":
        im = base.copy()
        im.paste(face.rotate(angle, resample=Image.BICUBIC, fillcolor=INK), (0, 0))
        dd = ImageDraw.Draw(im)
        dd.text((cx, cy + 1), "S", font=_font(px(34)), fill=LIME, anchor="mm")
        a = math.radians(ball)
        bx, by = cx + 154 * k * math.sin(a), cy - 154 * k * math.cos(a)
        r = 5.5 * u
        dd.ellipse([bx - r, by - r, bx + r, by + r], fill=(244, 244, 245), outline=INK)
        top = cy - 240 * k
        dd.polygon([(cx - px(8), top), (cx + px(8), top), (cx, top + px(14))], fill=LIME, outline=INK)
        dots = "." * (1 + int(t * 6) % 3)
        dd.text((x0, px(150)), "Spinning" + dots, font=_font(px(30)), fill=TEXT, anchor="lm")
        dd.text((x0, px(182)), "No more bets", font=_font(px(13), bold=False), fill=MUTED, anchor="lm")
        return im

    frames = []
    for i in range(SPIN_FRAMES):
        t = i / (SPIN_FRAMES - 1)
        left = (1 - t) ** 3  # ease-out: snel beginnen, langzaam uitdraaien
        frames.append(compose(final_angle + 900 * left, -620 * left, t))

    # laatste beeldje: de uitslag
    last = base.copy()
    last.paste(_wheel(win).resize((wh, wh), Image.LANCZOS), (0, 0))
    dl = ImageDraw.Draw(last)
    hub = {"red": RED, "black": CHIP, "green": GREEN}[color_of(win)]
    dl.rounded_rectangle([x0, px(118), x0 + px(64), px(182)], radius=px(15), fill=hub)
    dl.text((x0 + px(32), px(150)), str(win), font=_font(px(34)), fill=(255, 255, 255), anchor="mm")
    dl.text((x0 + px(76), px(150)), f"{color_of(win).capitalize()} {win}", font=_font(px(26)), fill=TEXT, anchor="lm")
    frames.append(last)

    # één gedeeld kleurenpalet voor alle beeldjes: klein bestand en geen flikkering
    # (met een strook van de merkkleuren erbij, anders verdwijnen limoen en groen uit het palet)
    both = Image.new("RGB", (W * 2, H + 60))
    both.paste(frames[0], (0, 0))
    both.paste(last, (W, 0))
    key = [LIME, GREEN, RED, (255, 107, 111), CHIP, (255, 255, 255), TEXT, MUTED]
    for i, col in enumerate(key):
        both.paste(col, (i * W * 2 // len(key), H, (i + 1) * W * 2 // len(key), H + 60))
    palette = both.quantize(28, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    gif = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    buf = io.BytesIO()
    gif[0].save(buf, "GIF", save_all=True, append_images=gif[1:], duration=[SPIN_MS] * SPIN_FRAMES + [6000], loop=0)
    return buf.getvalue()


def render_roulette(win: int, player: str, bet_label: str, mult: int, bet: int, result: int, balance: int, history: list[int]) -> io.BytesIO:
    """Compacte uitslag (760x300): het wiel links, rechts het getal, de bedragen en de laatste spins."""
    S = 2  # supersampling voor zachte randen
    W, H, WH = 760, 300, 300
    PW = W - WH
    panel = Image.new("RGB", (PW * S, H * S), INK)
    d = ImageDraw.Draw(panel)
    hub = {"red": RED, "black": CHIP, "green": GREEN}[color_of(win)]
    x0, x1 = 6 * S, (PW - 22) * S

    # getal + naam
    y = 22 * S
    d.rounded_rectangle([x0, y, x0 + 70 * S, y + 70 * S], radius=18 * S, fill=hub)
    d.text((x0 + 35 * S, y + 35 * S), str(win), font=_font(38 * S), fill=(255, 255, 255), anchor="mm")
    d.text((x0 + 86 * S, y + 22 * S), f"{color_of(win).capitalize()} {win}", font=_font(26 * S), fill=TEXT, anchor="lm")
    props = []
    if win:
        props.append("Even" if win % 2 == 0 else "Odd")
        props.append(["1st", "2nd", "3rd"][(win - 1) // 12] + " dozen")
        props.append("1–18" if win <= 18 else "19–36")
    d.text((x0 + 86 * S, y + 52 * S), " · ".join(props) or "House number", font=_font(13 * S, bold=False), fill=MUTED, anchor="lm")
    name = player if len(player) <= 16 else player[:15] + "…"
    d.text((x1, y + 22 * S), name, font=_font(13 * S), fill=MUTED, anchor="rm")

    # bedragen
    y = 110 * S
    d.rounded_rectangle([x0, y, x1, y + 110 * S], radius=14 * S, fill=PANEL, outline=BORDER, width=S)
    small, mid = _font(13 * S, bold=False), _font(14 * S)
    px0, px1 = x0 + 16 * S, x1 - 16 * S

    def amount(right: float, cy_: float, text: str, font, color, note_w: float):
        tw = d.textlength(text, font=font)
        d.text((right, cy_), text, font=font, fill=color, anchor="rm")
        size = int(note_w * 1.6)
        icon = _cash_icon(size)
        panel.paste(icon, (int(right - tw - 6 * S - size), int(cy_ - size / 2)), icon)

    d.text((px0, y + 22 * S), "Bet", font=small, fill=MUTED, anchor="lm")
    chip = f"{bet_label} · {mult}x"
    if len(chip) > 26:
        chip = chip[:25] + "…"
    cw = d.textlength(chip, font=_font(11 * S)) + 16 * S
    d.rounded_rectangle([px1 - cw, y + 12 * S, px1, y + 32 * S], radius=10 * S, fill=CHIP)
    d.text((px1 - cw / 2, y + 22 * S), chip, font=_font(11 * S), fill=TEXT, anchor="mm")
    amount(px1 - cw - 8 * S, y + 22 * S, fmt(bet), mid, TEXT, 16 * S)
    d.text((px0, y + 56 * S), "Result", font=small, fill=MUTED, anchor="lm")
    res_txt = f"+{fmt(result)}" if result > 0 else f"−{fmt(-result)}"
    amount(px1, y + 56 * S, res_txt, _font(20 * S), LIME if result > 0 else RED_LIGHT, 20 * S)
    d.text((px0, y + 88 * S), "Balance", font=small, fill=MUTED, anchor="lm")
    amount(px1, y + 88 * S, fmt(balance), mid, TEXT, 15 * S)

    # laatste spins
    y = 238 * S
    for i, num in enumerate(history[:8]):
        bx = x0 + i * 52 * S
        if bx + 44 * S > x1:
            break
        c = {"red": RED, "black": CHIP, "green": GREEN}[color_of(num)]
        if i == 0:
            d.rounded_rectangle([bx - 2 * S, y - 2 * S, bx + 42 * S, y + 42 * S], radius=12 * S, fill=LIME)
        d.rounded_rectangle([bx, y, bx + 40 * S, y + 40 * S], radius=10 * S, fill=c)
        d.text((bx + 20 * S, y + 20 * S), str(num), font=_font(14 * S), fill=(255, 255, 255), anchor="mm")

    img = Image.new("RGB", (W, H), INK)
    img.paste(_wheel(win).resize((WH - 20, WH - 20), Image.LANCZOS), (10, 10))
    img.paste(panel.resize((PW, H), Image.LANCZOS), (WH, 0))
    buf = io.BytesIO()
    img.save(buf, "PNG", compress_level=1)
    buf.seek(0)
    return buf


# ---------------- animatie in stappen ----------------
class TextView(discord.ui.LayoutView):
    """Een kader met alleen tekst (en optioneel een afbeelding): een tussenstap van een animatie."""

    def __init__(self, text: str, color: int = C_LIME, image: str | None = None):
        super().__init__(timeout=None)
        box = discord.ui.Container(accent_colour=color)
        if image:
            box.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(image)))
        box.add_item(discord.ui.TextDisplay(text))
        self.add_item(box)


class Stage:
    """Eén bericht dat in stappen wordt bijgewerkt. Zo ontstaat de animatie:
    show(tussenstap) -> even wachten -> show(volgende stap) -> ... -> show(uitslag).

    De eerste show() stuurt het bericht (of werkt het bericht van een knop bij),
    elke volgende show() bewerkt datzelfde bericht."""

    def __init__(self, ctx, interaction: discord.Interaction | None = None):
        self.ctx, self.interaction = ctx, interaction
        self.message = None
        self.started = False

    async def show(self, view, file: discord.File | None = None):
        kw = {"view": view}
        try:
            if not self.started:
                self.started = True
                if self.interaction:
                    if file:
                        kw["attachments"] = [file]
                    await self.interaction.response.edit_message(**kw)
                    self.message = self.interaction.message
                else:
                    if file:
                        kw["file"] = file
                    self.message = await self.ctx.send(allowed_mentions=discord.AllowedMentions.none(), **kw)
            else:
                if file:
                    kw["attachments"] = [file]
                if self.interaction:
                    await self.interaction.edit_original_response(**kw)
                else:
                    await self.message.edit(**kw)
        except discord.HTTPException:  # bericht verwijderd tijdens de animatie
            return
        if hasattr(view, "message"):
            view.message = self.message

    @staticmethod
    async def wait(seconds: float):
        await asyncio.sleep(seconds)


# ---------------- mines (Components V2) ----------------
class MinesView(discord.ui.LayoutView):
    def __init__(self, cog: "Games", ctx: commands.Context, bet: int, mines: int):
        super().__init__(timeout=MINES_TIMEOUT)
        self.cog, self.ctx, self.bet, self.mines = cog, ctx, bet, mines
        self.mine_set = set(random.sample(range(MINES_TILES), mines))
        self.opened: list[int] = []
        self.state = "play"  # play | lost | won
        self.message: discord.Message | None = None
        self.build()

    @property
    def safe(self) -> int:
        return len([i for i in self.opened if i not in self.mine_set])

    @property
    def payout(self) -> int:
        return int(self.bet * mines_multiplier(self.safe, self.mines))

    def tile(self, i: int) -> discord.ui.Button:
        done = self.state != "play"
        shown = i in self.opened or done
        b = discord.ui.Button(style=discord.ButtonStyle.secondary, label="​", disabled=shown)
        if shown:
            b.label = None
            b.emoji = self.cog.a("mine") if i in self.mine_set else self.cog.a("s_gem")
            if i in self.opened:  # zelf geopend: bewegende diamant, of een knal op de mijn
                b.emoji = self.cog.a("boom") if i in self.mine_set else self.cog.a("gem")
                b.style = discord.ButtonStyle.danger if i in self.mine_set else discord.ButtonStyle.success

        async def click(interaction: discord.Interaction, i=i):
            await self.open_tile(interaction, i)

        b.callback = click
        return b

    def build(self):
        e = self.cog.cash_emoji
        done = self.state != "play"
        status = {"play": "In play", "lost": "Busted", "won": "Cashed out"}[self.state]
        color = {"play": C_LIME, "lost": C_RED, "won": C_GREEN}[self.state]
        mult = 0 if self.state == "lost" else mines_multiplier(self.safe, self.mines)
        profit = -self.bet if self.state == "lost" else self.payout - self.bet
        sign = "+" if profit >= 0 else "−"

        self.clear_items()
        box = discord.ui.Container(accent_colour=color)
        box.add_item(discord.ui.TextDisplay(
            f"## Mines\n-# {self.ctx.author.display_name} · {MINES_TILES} tiles · {self.mines} mines · **{status}**"
        ))
        box.add_item(discord.ui.TextDisplay(
            f"Bet {e} **{fmt(self.bet)}**   ·   Multiplier **x{mult:.2f}**   ·   Profit {e} **{sign}{fmt(abs(profit))}**"
        ))
        box.add_item(discord.ui.Separator())
        for r in range(MINES_SIDE):
            box.add_item(discord.ui.ActionRow(*[self.tile(r * MINES_SIDE + c) for c in range(MINES_SIDE)]))
        box.add_item(discord.ui.Separator())

        cash = discord.ui.Button(style=discord.ButtonStyle.success, emoji=self.cog.cash_partial())
        if self.state == "won":
            cash.label = f"Won {fmt(self.payout)}"
        elif self.state == "lost":
            cash.label, cash.style = f"Lost {fmt(self.bet)}", discord.ButtonStyle.danger
        else:
            cash.label = f"Cash out {fmt(self.payout)}"
        cash.disabled = done or self.safe == 0
        cash.callback = self.cash_out
        again = discord.ui.Button(style=discord.ButtonStyle.secondary, label="Play again", emoji="🔁", disabled=not done)
        again.callback = self.play_again
        box.add_item(discord.ui.ActionRow(cash, again))

        hint = {
            "play": f"Find gems, dodge the mines. Next tile **x{mines_multiplier(self.safe + 1, self.mines):.2f}**",
            "lost": "Boom. The bet is gone.",
            "won": f"Paid out {self.cog.a('cashwin')} **{fmt(self.payout)}** after {self.safe} gems.",
        }[self.state]
        box.add_item(discord.ui.TextDisplay(f"-# {hint}"))
        self.add_item(box)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.ctx.author.id:
            await interaction.response.send_message("This is not your game. Start your own with mines.", ephemeral=True)
            return False
        return True

    async def end(self, interaction: discord.Interaction | None, state: str):
        """Eerst het bericht bijwerken (direct antwoord), daarna pas de database."""
        self.state = state
        self.cog.active_mines.discard((self.ctx.guild.id, self.ctx.author.id))
        self.build()
        if interaction:
            await interaction.response.edit_message(view=self)
        if state == "won":
            await self.cog.add_balance(self.ctx.guild.id, self.ctx.author.id, self.payout)
        self.timeout = 60  # nog even 'Play again' laten staan

    async def open_tile(self, interaction: discord.Interaction, i: int):
        if self.state != "play" or i in self.opened:
            return await interaction.response.defer()
        self.opened.append(i)
        if i in self.mine_set:
            return await self.end(interaction, "lost")
        if self.safe == MINES_TILES - self.mines:
            return await self.end(interaction, "won")
        self.build()
        await interaction.response.edit_message(view=self)

    async def cash_out(self, interaction: discord.Interaction):
        if self.state != "play" or self.safe == 0:
            return await interaction.response.defer()
        await self.end(interaction, "won")

    async def play_again(self, interaction: discord.Interaction):
        if self.state == "play":
            return await interaction.response.defer()
        self.stop()
        await self.cog.start_mines(self.ctx, self.bet, self.mines, interaction)

    async def on_timeout(self):
        if self.state == "play":
            # Na de tijd: uitbetalen wat er staat. Zonder geopende vakjes is dat precies de inzet (x1.00).
            await self.end(None, "won")
        for item in self.walk_children():
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


# ---------------- roulette (Components V2) ----------------
class RouletteView(discord.ui.LayoutView):
    def __init__(self, cog: "Games", ctx: commands.Context, amount: int, choice: str, won: bool, text: str):
        super().__init__(timeout=60)
        self.cog, self.ctx, self.amount, self.choice = cog, ctx, amount, choice
        self.message: discord.Message | None = None
        box = discord.ui.Container(accent_colour=C_GREEN if won else C_RED)
        box.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem("attachment://roulette.png")))
        box.add_item(discord.ui.TextDisplay(text))
        again = discord.ui.Button(style=discord.ButtonStyle.secondary, label="Spin again", emoji="🔁")
        again.callback = self.spin_again
        double = discord.ui.Button(
            style=discord.ButtonStyle.primary, label=f"Double ({fmt(min(amount * 2, MAX_BET))})",
            emoji=cog.cash_partial(), disabled=amount >= MAX_BET,
        )
        double.callback = self.spin_double
        box.add_item(discord.ui.ActionRow(again, double))
        self.add_item(box)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.ctx.author.id:
            await interaction.response.send_message("Spin your own wheel with roulette.", ephemeral=True)
            return False
        return True

    async def spin_again(self, interaction: discord.Interaction):
        self.stop()
        await self.cog.spin(self.ctx, self.amount, self.choice, interaction)

    async def spin_double(self, interaction: discord.Interaction):
        self.stop()
        await self.cog.spin(self.ctx, min(self.amount * 2, MAX_BET), self.choice, interaction)

    async def on_timeout(self):
        for item in self.walk_children():
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


# ---------------- coinflip (Components V2) ----------------
SIDES = {"h": "heads", "heads": "heads", "head": "heads", "kop": "heads", "t": "tails", "tails": "tails", "tail": "tails", "munt": "tails"}


class CoinflipView(discord.ui.LayoutView):
    def __init__(self, cog: "Games", ctx: commands.Context, amount: int, side: str, won: bool, text: str):
        super().__init__(timeout=60)
        self.cog, self.ctx, self.amount, self.side = cog, ctx, amount, side
        self.message: discord.Message | None = None
        box = discord.ui.Container(accent_colour=C_GREEN if won else C_RED)
        box.add_item(discord.ui.TextDisplay(text))
        again = discord.ui.Button(style=discord.ButtonStyle.secondary, label="Flip again", emoji="🪙")
        again.callback = self.flip_again
        double = discord.ui.Button(
            style=discord.ButtonStyle.primary, label=f"Double ({fmt(min(amount * 2, MAX_BET))})",
            emoji=cog.cash_partial(), disabled=amount >= MAX_BET,
        )
        double.callback = self.flip_double
        box.add_item(discord.ui.ActionRow(again, double))
        self.add_item(box)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.ctx.author.id:
            await interaction.response.send_message("Flip your own coin with cf.", ephemeral=True)
            return False
        return True

    async def flip_again(self, interaction: discord.Interaction):
        self.stop()
        await self.cog.flip(self.ctx, self.amount, self.side, interaction)

    async def flip_double(self, interaction: discord.Interaction):
        self.stop()
        await self.cog.flip(self.ctx, min(self.amount * 2, MAX_BET), self.side, interaction)

    async def on_timeout(self):
        for item in self.walk_children():
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


# ---------------- cog ----------------
class Games(commands.Cog):
    """Coinflip, roulette, mines en cash per server. Prefix . of w (bv. wcf all)."""

    def __init__(self, bot):
        self.bot = bot
        self.active_mines = ActiveSet(MINES_TIMEOUT + 300)  # vergeet een vastgelopen spel vanzelf
        self.history: dict[int, list[int]] = {}
        self.claim_locks: dict[int, asyncio.Lock] = {}
        self.cash_emoji = config.CASH_EMOJI or FALLBACK_EMOJI
        self.anim: dict[str, str] = {key: fb for key, (_, _, fb) in (ANIM_EMOJI | STATIC_EMOJI).items()}

    def a(self, key: str) -> str:
        """Een eigen emoji: geanimeerd ('coin', 'reel', 'card', 'gem', 'boom', 'cashwin', 'draw')
        of stilstaand ('s_cherry' ... 's_seven', 'mine')."""
        value = self.anim.get(key, "")
        if value == "@cash":
            return self.cash_emoji
        return self.a(value[1:]) if value.startswith("@") else value

    async def cog_load(self):
        await self.bot.db.conn.executescript(SCHEMA)
        try:  # kolom voor de daily-streak, ook in oudere databases
            await self.bot.db.conn.execute("ALTER TABLE economy ADD COLUMN streak INTEGER DEFAULT 0")
        except Exception:
            pass
        await self.bot.db.conn.commit()
        self._emoji_task = asyncio.create_task(self.setup_emoji())
        if Image is not None:  # alle wielen (en draai-GIFs) alvast tekenen, zodat ook de eerste spin direct is
            self._warm_task = asyncio.create_task(asyncio.to_thread(self.warm_up))

    @staticmethod
    def warm_up():
        for n in WHEEL:
            _wheel(n)
        if config.GAME_ANIMATIONS:
            for n in WHEEL:
                render_spin(n)

    async def setup_emoji(self):
        """Zoekt of maakt de app-emoji: 'sensa_cash' (de stapel biljetten) en de geanimeerde emoji.
        App-emoji werken in elke server. Lukt het niet, dan blijven de gewone emoji staan."""
        try:
            await self.bot.wait_until_ready()
            existing = {e.name: e for e in await self.bot.fetch_application_emojis()}
        except Exception as e:
            return log.warning("Kon de app-emoji niet ophalen: %s", e)

        async def ensure(name: str, path: str) -> str | None:
            if name in existing:
                return str(existing[name])
            try:
                with open(path, "rb") as f:
                    emoji = await self.bot.create_application_emoji(name=name, image=f.read())
                log.info("App-emoji %s aangemaakt", emoji)
                return str(emoji)
            except Exception as e:  # zonder emoji werkt alles nog
                log.warning("Kon de emoji %s niet instellen: %s", name, e)
                return None

        if not config.CASH_EMOJI:
            self.cash_emoji = await ensure(EMOJI_NAME, EMOJI_PATH) or self.cash_emoji
        wanted = STATIC_EMOJI | (ANIM_EMOJI if config.GAME_ANIMATIONS else {})
        for key, (name, file, _) in wanted.items():
            self.anim[key] = await ensure(name, os.path.join(EMOJI_DIR, file)) or self.anim[key]

    def cash_partial(self):
        return discord.PartialEmoji.from_str(self.cash_emoji)

    async def cog_check(self, ctx):
        if not ctx.guild:
            raise commands.NoPrivateMessage()
        return True

    def line(self, text: str, win: bool = False) -> str:
        """Een cash-regel. Met win=True begint hij met het glinsterende cash-icoon."""
        return f"{self.a('cashwin') if win else self.cash_emoji} | {text}"

    async def say(self, ctx, text: str, win: bool = False):
        await ctx.send(self.line(text, win), allowed_mentions=discord.AllowedMentions.none())

    # ---- saldo ----
    async def get_balance(self, guild_id: int, user_id: int) -> int:
        row = await self.bot.db.fetchone("SELECT balance FROM economy WHERE guild_id = ? AND user_id = ?", guild_id, user_id)
        if row is None:
            await self.bot.db.execute(
                "INSERT INTO economy (guild_id, user_id, balance) VALUES (?, ?, ?)", guild_id, user_id, START_BALANCE
            )
            return START_BALANCE
        return row["balance"]

    async def add_balance(self, guild_id: int, user_id: int, amount: int) -> int:
        await self.get_balance(guild_id, user_id)
        await self.bot.db.execute(
            "UPDATE economy SET balance = balance + ? WHERE guild_id = ? AND user_id = ?", amount, guild_id, user_id
        )
        return await self.get_balance(guild_id, user_id)

    async def take_bet(self, ctx: commands.Context, amount_text: str) -> int | None:
        """Leest een bedrag ('10k', 'all', ...) en haalt het van het saldo af. None als het niet kan."""
        bet = parse_bet(amount_text, await self.get_balance(ctx.guild.id, ctx.author.id))
        if bet is None:
            await self.say(ctx, f"**{ctx.author.display_name}**, that is not a valid amount. Try `1000`, `10k`, `half` or `all`.")
            return None
        return bet if await self.charge(ctx, bet) else None

    @commands.command(name="cash", aliases=["balance", "bal", "money", "saldo", "wallet"])
    async def cash(self, ctx, member: discord.Member = None):
        """Bekijk je cash (of die van iemand anders)."""
        member = member or ctx.author
        bal = await self.get_balance(ctx.guild.id, member.id)
        await self.say(ctx, f"**{member.display_name}**, you have **{fmt(bal)}** cash!")

    @commands.command(name="daily")
    async def daily(self, ctx):
        """Haal elke 24 uur gratis cash op. Elke dag op rij bouwt je streak op."""
        name = ctx.author.display_name
        await self.get_balance(ctx.guild.id, ctx.author.id)
        row = await self.bot.db.fetchone(
            "SELECT last_daily, streak FROM economy WHERE guild_id = ? AND user_id = ?", ctx.guild.id, ctx.author.id
        )
        last = row["last_daily"] or 0
        if now() < last + DAILY_COOLDOWN:
            return await self.say(ctx, f"**{name}**, your next daily is in **{fmt_wait(last + DAILY_COOLDOWN - now())}**.")
        streak = (row["streak"] or 0) + 1 if last and now() - last <= STREAK_GRACE else 1
        await self.bot.db.execute(
            "UPDATE economy SET last_daily = ?, streak = ? WHERE guild_id = ? AND user_id = ?",
            now(), streak, ctx.guild.id, ctx.author.id,
        )
        await self.add_balance(ctx.guild.id, ctx.author.id, DAILY_AMOUNT)
        days = "day" if streak == 1 else "days"
        await self.say(ctx, f"**{name}**, you claimed **{fmt(DAILY_AMOUNT)}** cash! Streak: **{streak} {days}**", win=True)

    @commands.command(name="give", aliases=["pay", "send"])
    async def give(self, ctx, member: discord.Member, amount: str):
        """Geef iemand cash van je eigen saldo. Voorbeeld: give @user 5k"""
        if member.bot or member.id == ctx.author.id:
            return await self.say(ctx, f"**{ctx.author.display_name}**, pick someone else.")
        bet = await self.take_bet(ctx, amount)
        if bet is None:
            return
        await self.add_balance(ctx.guild.id, member.id, bet)
        await self.say(ctx, f"**{ctx.author.display_name}** sent **{fmt(bet)}** cash to **{member.display_name}**!")

    @commands.command(name="addmoney", aliases=["addcash"])
    @commands.has_permissions(manage_guild=True)
    async def addmoney(self, ctx, member: discord.Member, amount: int):
        """Cash toevoegen of afhalen (negatief bedrag). Alleen met Manage Server."""
        bal = await self.add_balance(ctx.guild.id, member.id, amount)
        await self.say(ctx, f"**{member.display_name}** now has **{fmt(bal)}** cash.")

    # ---- roulette ----
    async def charge(self, ctx, amount: int, interaction: discord.Interaction | None = None) -> bool:
        """Haalt een bedrag van het saldo af. Bij een probleem een melding (privé als het via een knop gaat)."""
        name = ctx.author.display_name
        balance = await self.get_balance(ctx.guild.id, ctx.author.id)
        problem = None
        if amount < MIN_BET:
            problem = f"**{name}**, the minimum is **{fmt(MIN_BET)}** cash."
        elif amount > MAX_BET:
            problem = f"**{name}**, the max bet is **{fmt(MAX_BET)}** cash."
        elif amount > balance:
            problem = f"**{name}**, you don't have enough cash! You have **{fmt(balance)}**."
        if problem:
            if interaction:
                await interaction.response.send_message(self.line(problem), ephemeral=True)
            else:
                await self.say(ctx, problem)
            return False
        await self.add_balance(ctx.guild.id, ctx.author.id, -amount)
        return True

    async def last_spins(self, guild_id: int) -> list[int]:
        if guild_id not in self.history:
            rows = await self.bot.db.fetchall(
                "SELECT number FROM roulette_history WHERE guild_id = ? ORDER BY id DESC LIMIT 8", guild_id
            )
            self.history[guild_id] = [r["number"] for r in rows]
        return self.history[guild_id]

    async def spin(self, ctx, amount: int, choice: str, interaction: discord.Interaction | None = None):
        picked = parse_choice(choice)
        if picked is None:
            return await self.say(
                ctx, "Pick `red`, `black`, `green`, `even`, `odd`, `low`, `high`, `1st`, `2nd`, `3rd`, a number 1–36 or up to 3 numbers (`20 12 11`)."
            )
        if not await self.charge(ctx, amount, interaction):
            return
        label, mult, check = picked
        win = random.choice(WHEEL)
        won = check(win)
        payout = amount * mult if won else 0
        balance = await self.add_balance(ctx.guild.id, ctx.author.id, payout) if payout else await self.get_balance(ctx.guild.id, ctx.author.id)
        history = await self.last_spins(ctx.guild.id)
        history.insert(0, win)
        del history[8:]

        name = ctx.author.display_name
        bets = f"**{name}** bets **{fmt(amount)}** on **{label}**. "
        text = self.line(bets + (f"You win **{fmt(payout)}** cash!" if won else "You lose your bet."), win=won)
        if Image is None:
            await (interaction.response.send_message(text) if interaction else ctx.send(text))
        else:
            stage = Stage(ctx, interaction)
            result = asyncio.create_task(
                asyncio.to_thread(render_roulette, win, name, label, mult, amount, payout - amount, balance, history)
            )
            if config.GAME_ANIMATIONS:
                # stap 1: de GIF waarin het wiel uitdraait op het winnende nummer
                gif = await asyncio.to_thread(render_spin, win)
                await stage.show(
                    TextView(self.line(bets + "The wheel spins..."), C_LIME, "attachment://spin.gif"),
                    discord.File(io.BytesIO(gif), "spin.gif"),
                )
                await stage.wait(SPIN_SECONDS)
            # stap 2: de uitslag met alle bedragen
            await stage.show(RouletteView(self, ctx, amount, choice, won, text), discord.File(await result, "roulette.png"))
        # Opslaan na het antwoord, zodat de speler niet wacht
        await self.bot.db.execute(
            "INSERT INTO roulette_history (guild_id, number, created_at) VALUES (?, ?, ?)", ctx.guild.id, win, now()
        )

    @commands.command(name="roulette", aliases=["rou"])
    @commands.cooldown(1, 1, commands.BucketType.user)
    async def roulette(self, ctx, amount: str, *, choice: str):
        """Speel roulette. Voorbeeld: roulette 10k red of roulette all 20 12 11

        Inzetten: red/black/even/odd/low (1–18)/high (19–36) betalen 2x,
        1st/2nd/3rd (dozen) 3x, een getal 1–36 of green (0) 36x.
        Tot 3 getallen tegelijk: je inzet wordt verdeeld (2 getallen 18x, 3 getallen 12x).
        Daarna speel je verder met Spin again of Double."""
        if parse_choice(choice) is None:
            return await self.say(
                ctx, "Pick `red`, `black`, `green`, `even`, `odd`, `low`, `high`, `1st`, `2nd`, `3rd`, a number 1–36 or up to 3 numbers (`20 12 11`)."
            )
        bet = parse_bet(amount, await self.get_balance(ctx.guild.id, ctx.author.id))
        if bet is None:
            return await self.say(ctx, f"**{ctx.author.display_name}**, that is not a valid amount. Try `1000`, `10k`, `half` or `all`.")
        await self.spin(ctx, bet, choice)

    # ---- claim ----
    @commands.command(name="claim")
    async def claim(self, ctx):
        """Eenmalige beloning: de eerste 10 mensen per server krijgen 1,000,000,000,000 cash."""
        name = ctx.author.display_name
        lock = self.claim_locks.setdefault(ctx.guild.id, asyncio.Lock())
        async with lock:  # zo kunnen twee mensen tegelijk nooit dezelfde plek krijgen
            mine = await self.bot.db.fetchone(
                "SELECT spot FROM claims WHERE guild_id = ? AND user_id = ?", ctx.guild.id, ctx.author.id
            )
            if mine:
                return await self.say(ctx, f"**{name}**, you already claimed your reward (spot {mine['spot']}/{CLAIM_SPOTS}).")
            row = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM claims WHERE guild_id = ?", ctx.guild.id)
            if row["n"] >= CLAIM_SPOTS:
                return await self.say(ctx, f"**{name}**, all {CLAIM_SPOTS} rewards have already been claimed.")
            spot = row["n"] + 1
            await self.bot.db.execute(
                "INSERT INTO claims (guild_id, user_id, spot, created_at) VALUES (?, ?, ?, ?)",
                ctx.guild.id, ctx.author.id, spot, now(),
            )
            await self.add_balance(ctx.guild.id, ctx.author.id, CLAIM_AMOUNT)
        await self.say(ctx, f"**{name}**, you claimed **{fmt(CLAIM_AMOUNT)}** cash! Spot **{spot}/{CLAIM_SPOTS}**", win=True)

    # ---- coinflip ----
    async def flip(self, ctx, amount: int, side: str, interaction: discord.Interaction | None = None):
        if not await self.charge(ctx, amount, interaction):
            return
        landed = random.choice(("heads", "tails"))
        won = landed == side
        if won:
            await self.add_balance(ctx.guild.id, ctx.author.id, amount * 2)
        name = ctx.author.display_name
        head = self.line(f"**{name}** spent **{fmt(amount)}** and chose **{side}**")
        result = (
            f"The coin landed on **{landed}** and you won {self.a('cashwin')} **{fmt(amount * 2)}**!"
            if won else f"The coin landed on **{landed}** and you lost it all... :c"
        )
        stage = Stage(ctx, interaction)
        if config.GAME_ANIMATIONS:
            # stap 1: de draaiende munt; stap 2 (even later): de uitslag
            await stage.show(TextView(f"{head}\n{self.a('coin')} The coin spins..."))
            await stage.wait(COIN_SECONDS)
        await stage.show(CoinflipView(self, ctx, amount, side, won, f"{head}\n🪙 {result}"))

    @commands.command(name="cf", aliases=["coinflip", "flip"])
    @commands.cooldown(1, 1, commands.BucketType.user)
    async def coinflip(self, ctx, *args: str):
        """Gooi een munt. Voorbeeld: cf all, cf 10k tails of cf t 500

        Win je, dan krijg je je inzet dubbel terug (cf all met 250,000 geeft 500,000).
        Zonder kant kies je heads. Daarna verder met Flip again of Double."""
        side, amount_text = "heads", None
        for a in args:
            if a.lower() in SIDES:
                side = SIDES[a.lower()]
            elif amount_text is None:
                amount_text = a
        if amount_text is None:
            return await self.say(ctx, f"**{ctx.author.display_name}**, how much? Try `cf all` or `cf 10k tails`.")
        bet = parse_bet(amount_text, await self.get_balance(ctx.guild.id, ctx.author.id))
        if bet is None:
            return await self.say(ctx, f"**{ctx.author.display_name}**, that is not a valid amount. Try `1000`, `10k`, `half` or `all`.")
        await self.flip(ctx, bet, side)

    # ---- mines ----
    async def start_mines(self, ctx, bet: int, mines: int, interaction: discord.Interaction | None = None):
        key = (ctx.guild.id, ctx.author.id)
        if key in self.active_mines:
            msg = f"**{ctx.author.display_name}**, finish your open mines game first."
            if interaction:
                return await interaction.response.send_message(self.line(msg), ephemeral=True)
            return await self.say(ctx, msg)
        if not await self.charge(ctx, bet, interaction):
            return
        self.active_mines.add(key)
        view = MinesView(self, ctx, bet, mines)
        if interaction:
            await interaction.response.edit_message(view=view)
            view.message = interaction.message
        else:
            view.message = await ctx.send(view=view)

    @commands.command(name="mines", aliases=["mine", "ms"])
    async def mines(self, ctx, amount: str, mines: int = 3):
        """Speel mines op 9 vakjes (3x3). Voorbeeld: mines 10k 3

        Open vakjes voor een hogere multiplier en cash op tijd uit.
        Raak je een mijn, dan ben je je inzet kwijt. Daarna kan het meteen opnieuw met Play again."""
        if not 1 <= mines <= MINES_TILES - 1:
            return await self.say(ctx, f"**{ctx.author.display_name}**, pick between 1 and {MINES_TILES - 1} mines.")
        bet = parse_bet(amount, await self.get_balance(ctx.guild.id, ctx.author.id))
        if bet is None:
            return await self.say(ctx, f"**{ctx.author.display_name}**, that is not a valid amount. Try `1000`, `10k`, `half` or `all`.")
        await self.start_mines(ctx, bet, mines)


async def setup(bot):
    await bot.add_cog(Games(bot))
