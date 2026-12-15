"""Spellen met een eigen saldo: roulette (met wiel-afbeelding) en mines (met knoppen).

Commands: balance, daily, give, addmoney, roulette, mines.
"""
import io
import math
import os
import random
import re

import discord
from discord.ext import commands

from core.utils import embed, err, now, ok

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # Pillow is optioneel: zonder Pillow geen roulette-afbeelding
    Image = None

# ---------------- instellingen ----------------
START_BALANCE = 10_000
DAILY_AMOUNT = 5_000
DAILY_COOLDOWN = 24 * 3600
MIN_BET = 10
HOUSE_EDGE = 0.97  # mines: 3% huisvoordeel
MINES_TILES = 16
MINES_TIMEOUT = 180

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
CREATE TABLE IF NOT EXISTS roulette_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER, number INTEGER, created_at INTEGER
);
"""


# ---------------- helpers ----------------
def fmt(n: int | float) -> str:
    return f"{int(round(n)):,}"


def parse_bet(text: str, balance: int) -> int | None:
    """'1000', '10k', '1.5m', 'all', 'half' -> bedrag. None bij ongeldige invoer."""
    t = text.strip().lower().replace(",", "").replace("_", "")
    if t in ("all", "alles", "max"):
        return balance
    if t in ("half", "helft"):
        return balance // 2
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


def parse_choice(text: str):
    """Geeft (label, uitbetaling, check) of None."""
    t = text.strip().lower()
    t = BET_ALIASES.get(t, t)
    if t in SIMPLE_BETS:
        return SIMPLE_BETS[t]
    if t.isdigit() and 1 <= int(t) <= 36:
        n = int(t)
        return (f"Number {n}", 36, lambda x, n=n: x == n)
    return None


def mines_multiplier(safe: int, mines: int, tiles: int = MINES_TILES) -> float:
    if safe <= 0:
        return 1.0
    m = 1.0
    for i in range(safe):
        m *= (tiles - i) / (tiles - mines - i)
    return m * HOUSE_EDGE


# ---------------- roulette afbeelding ----------------
_FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "fonts")


def _font(size: int, bold: bool = True):
    names = (["SpaceGrotesk-Bold.ttf"] if bold else ["Inter-Regular.ttf", "SpaceGrotesk-Medium.ttf"]) + (
        ["DejaVuSans-Bold.ttf"] if bold else ["DejaVuSans.ttf"]
    )
    for name in names:
        for path in (os.path.join(_FONT_DIR, name), name):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def render_roulette(win: int, bet_label: str, bet: int, result: int, balance: int, history: list[int]) -> io.BytesIO:
    S = 2  # supersampling voor zachte randen
    W, H = 1040, 560
    img = Image.new("RGB", (W * S, H * S), INK)
    d = ImageDraw.Draw(img)

    # --- wiel ---
    cx, cy, n = (40 + 240) * S, (40 + 240) * S, len(WHEEL)
    step = 360 / n
    off = -WHEEL.index(win) * step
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
        # nummer, gedraaid mee met het segment
        am = off + i * step
        txt = Image.new("RGBA", (40 * S, 24 * S), (0, 0, 0, 0))
        td = ImageDraw.Draw(txt)
        td.text((20 * S, 12 * S), str(num), font=num_font, fill=(255, 255, 255), anchor="mm")
        txt = txt.rotate(-am, resample=Image.BICUBIC, expand=True)
        a = math.radians(am - 90)
        x, y = cx + 197 * S * math.cos(a), cy + 197 * S * math.sin(a)
        img.paste(txt, (int(x - txt.width / 2), int(y - txt.height / 2)), txt)

    d.ellipse([cx - 138 * S, cy - 138 * S, cx + 138 * S, cy + 138 * S], fill=(15, 16, 20), outline=BORDER_2, width=2 * S)
    for k in range(8):
        a = math.radians(k * 45 - 90)
        d.line([(cx + 60 * S * math.cos(a), cy + 60 * S * math.sin(a)), (cx + 132 * S * math.cos(a), cy + 132 * S * math.sin(a))], fill=(36, 38, 45), width=2 * S)
    hub = {"red": RED, "black": (42, 44, 51), "green": GREEN}[color_of(win)]
    d.ellipse([cx - 62 * S, cy - 62 * S, cx + 62 * S, cy + 62 * S], fill=hub, outline=(255, 255, 255), width=2 * S)
    d.text((cx, cy + 2 * S), str(win), font=_font(58 * S), fill=(255, 255, 255), anchor="mm")
    by = cy - 154 * S
    d.ellipse([cx - 9 * S, by - 9 * S, cx + 9 * S, by + 9 * S], fill=(244, 244, 245), outline=INK, width=2 * S)
    top = cy - 240 * S
    d.polygon([(cx - 13 * S, top), (cx + 13 * S, top), (cx, top + 24 * S)], fill=LIME, outline=INK, width=2 * S)

    # --- rechterpaneel ---
    x0, x1 = 564 * S, (W - 40) * S
    y = 40 * S
    d.rounded_rectangle([x0, y, x0 + 30 * S, y + 30 * S], radius=9 * S, fill=LIME)
    d.text((x0 + 15 * S, y + 15 * S), "S", font=_font(18 * S), fill=INK, anchor="mm")
    d.text((x0 + 40 * S, y + 15 * S), "Roulette", font=_font(20 * S), fill=TEXT, anchor="lm")

    y = 100 * S
    d.rounded_rectangle([x0, y, x0 + 92 * S, y + 92 * S], radius=22 * S, fill=hub)
    d.text((x0 + 46 * S, y + 46 * S), str(win), font=_font(50 * S), fill=(255, 255, 255), anchor="mm")
    name = f"{color_of(win).capitalize()} {win}" if win else "Green 0"
    d.text((x0 + 110 * S, y + 30 * S), name, font=_font(34 * S), fill=TEXT, anchor="lm")
    props = []
    if win:
        props.append("Even" if win % 2 == 0 else "Odd")
        props.append(["1st", "2nd", "3rd"][(win - 1) // 12] + " dozen")
        props.append("1–18" if win <= 18 else "19–36")
    d.text((x0 + 110 * S, y + 66 * S), " · ".join(props) or "House number", font=_font(15 * S, bold=False), fill=MUTED, anchor="lm")

    # kaart met inzet / resultaat / saldo
    y = 250 * S
    d.rounded_rectangle([x0, y, x1, y + 150 * S], radius=16 * S, fill=PANEL, outline=BORDER, width=S)
    small, mid = _font(15 * S, bold=False), _font(15 * S)
    px0, px1 = x0 + 20 * S, x1 - 20 * S
    d.text((px0, y + 30 * S), "Bet", font=small, fill=MUTED, anchor="lm")
    d.text((px1, y + 30 * S), f"{fmt(bet)} on {bet_label}", font=mid, fill=TEXT, anchor="rm")
    d.line([(px0, y + 54 * S), (px1, y + 54 * S)], fill=BORDER, width=S)
    d.text((px0, y + 84 * S), "Result", font=small, fill=MUTED, anchor="lm")
    res_txt = f"+{fmt(result)}" if result > 0 else f"−{fmt(-result)}"
    d.text((px1, y + 84 * S), res_txt, font=_font(26 * S), fill=LIME if result > 0 else RED_LIGHT, anchor="rm")
    d.text((px0, y + 124 * S), "Balance", font=small, fill=MUTED, anchor="lm")
    d.text((px1, y + 124 * S), fmt(balance), font=mid, fill=TEXT, anchor="rm")

    # laatste spins
    y = 446 * S
    d.text((x0, y), "LAST SPINS", font=_font(12 * S), fill=MUTED, anchor="lt")
    y += 24 * S
    for i, num in enumerate(history[:8]):
        bx = x0 + i * 48 * S
        c = {"red": RED, "black": (42, 44, 51), "green": GREEN}[color_of(num)]
        if i == 0:
            d.rounded_rectangle([bx - 2 * S, y - 2 * S, bx + 42 * S, y + 42 * S], radius=12 * S, fill=LIME)
        d.rounded_rectangle([bx, y, bx + 40 * S, y + 40 * S], radius=10 * S, fill=c)
        d.text((bx + 20 * S, y + 20 * S), str(num), font=_font(15 * S), fill=(255, 255, 255), anchor="mm")

    img = img.resize((W, H), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    buf.seek(0)
    return buf


# ---------------- mines ----------------
class MinesView(discord.ui.View):
    def __init__(self, cog: "Games", ctx: commands.Context, bet: int, mines: int):
        super().__init__(timeout=MINES_TIMEOUT)
        self.cog, self.ctx, self.bet, self.mines = cog, ctx, bet, mines
        self.mine_set = set(random.sample(range(MINES_TILES), mines))
        self.opened: list[int] = []
        self.state = "play"  # play | lost | won
        self.message: discord.Message | None = None
        for i in range(MINES_TILES):
            self.add_item(TileButton(i))
        self.add_item(CashoutButton())
        self.refresh()

    @property
    def safe(self) -> int:
        return len([i for i in self.opened if i not in self.mine_set])

    @property
    def payout(self) -> int:
        return int(self.bet * mines_multiplier(self.safe, self.mines))

    def refresh(self):
        done = self.state != "play"
        for item in self.children:
            if isinstance(item, TileButton):
                i = item.index
                shown = i in self.opened or done
                item.disabled = shown or done
                if not shown:
                    item.style, item.emoji, item.label = discord.ButtonStyle.secondary, None, "​"
                elif i in self.mine_set:
                    item.style, item.emoji, item.label = discord.ButtonStyle.danger, "💣", None
                else:
                    item.style, item.emoji, item.label = discord.ButtonStyle.success, "💎", None
                # niet-geopende vakjes na afloop: grijs maar wel zichtbaar
                if done and i not in self.opened:
                    item.style = discord.ButtonStyle.secondary
            elif isinstance(item, CashoutButton):
                if self.state == "won":
                    item.label, item.style = f"Won {fmt(self.payout)}", discord.ButtonStyle.success
                elif self.state == "lost":
                    item.label, item.style = f"Lost {fmt(self.bet)}", discord.ButtonStyle.danger
                else:
                    item.label, item.style = f"Cash out {fmt(self.payout)}", discord.ButtonStyle.success
                item.disabled = done or self.safe == 0

    def build_embed(self) -> discord.Embed:
        status = {"play": "In play", "lost": "Busted", "won": "Cashed out"}[self.state]
        color = {"play": C_LIME, "lost": C_RED, "won": C_GREEN}[self.state]
        mult = 0 if self.state == "lost" else mines_multiplier(self.safe, self.mines)
        nxt = "—" if self.state != "play" else f"x{mines_multiplier(self.safe + 1, self.mines):.2f}"
        e = discord.Embed(
            title="Mines",
            description=f"{MINES_TILES} tiles · {self.mines} mines · **{status}**",
            color=color,
        )
        e.add_field(name="Bet", value=fmt(self.bet))
        e.add_field(name="Multiplier", value=f"x{mult:.2f}")
        e.add_field(name="Next tile", value=nxt)
        if self.state == "lost":
            e.add_field(name="​", value="You hit a mine and lost your bet.", inline=False)
        elif self.state == "won":
            e.add_field(name="​", value=f"Paid out **{fmt(self.payout)}** after {self.safe} safe tiles.", inline=False)
        else:
            e.add_field(name="​", value="Every safe tile raises your payout. Hit a mine and the bet is gone.", inline=False)
        e.set_author(name=self.ctx.author.display_name, icon_url=self.ctx.author.display_avatar.url)
        return e

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.ctx.author.id:
            await interaction.response.send_message("Dit is niet jouw spel. Start er zelf een met mines.", ephemeral=True)
            return False
        return True

    async def finish(self, state: str):
        self.state = state
        self.cog.active_mines.discard((self.ctx.guild.id, self.ctx.author.id))
        if state == "won":
            await self.cog.add_balance(self.ctx.guild.id, self.ctx.author.id, self.payout)
        self.refresh()
        self.stop()

    async def on_timeout(self):
        if self.state != "play":
            return
        # Na de tijd: uitbetalen wat er staat. Zonder geopende vakjes is dat precies de inzet (x1.00).
        await self.finish("won")
        if self.message:
            try:
                await self.message.edit(embed=self.build_embed(), view=self)
            except discord.HTTPException:
                pass


class TileButton(discord.ui.Button):
    def __init__(self, index: int):
        super().__init__(style=discord.ButtonStyle.secondary, label="​", row=index // 4)
        self.index = index

    async def callback(self, interaction: discord.Interaction):
        view: MinesView = self.view
        if view.state != "play" or self.index in view.opened:
            return await interaction.response.defer()
        view.opened.append(self.index)
        if self.index in view.mine_set:
            await view.finish("lost")
        elif view.safe == MINES_TILES - view.mines:
            await view.finish("won")
        else:
            view.refresh()
        await interaction.response.edit_message(embed=view.build_embed(), view=view)


class CashoutButton(discord.ui.Button):
    def __init__(self):
        super().__init__(style=discord.ButtonStyle.success, label="Cash out", row=4)

    async def callback(self, interaction: discord.Interaction):
        view: MinesView = self.view
        if view.state != "play" or view.safe == 0:
            return await interaction.response.defer()
        await view.finish("won")
        await interaction.response.edit_message(embed=view.build_embed(), view=view)


# ---------------- cog ----------------
class Games(commands.Cog):
    """Roulette, mines en een saldo per server."""

    def __init__(self, bot):
        self.bot = bot
        self.active_mines: set[tuple[int, int]] = set()

    async def cog_load(self):
        await self.bot.db.conn.executescript(SCHEMA)
        await self.bot.db.conn.commit()

    async def cog_check(self, ctx):
        if not ctx.guild:
            raise commands.NoPrivateMessage()
        return True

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
        """Haalt de inzet van het saldo af. Geeft None (en stuurt een melding) als het niet kan."""
        balance = await self.get_balance(ctx.guild.id, ctx.author.id)
        bet = parse_bet(amount_text, balance)
        if bet is None:
            await ctx.send(embed=err("Ongeldig bedrag. Gebruik bijvoorbeeld `1000`, `10k`, `half` of `all`."))
            return None
        if bet < MIN_BET:
            await ctx.send(embed=err(f"De minimale inzet is **{fmt(MIN_BET)}**."))
            return None
        if bet > balance:
            await ctx.send(embed=err(f"Je hebt maar **{fmt(balance)}**."))
            return None
        await self.add_balance(ctx.guild.id, ctx.author.id, -bet)
        return bet

    @commands.command(name="balance", aliases=["bal", "saldo", "money"])
    async def balance(self, ctx, member: discord.Member = None):
        """Bekijk je saldo (of dat van iemand anders)."""
        member = member or ctx.author
        bal = await self.get_balance(ctx.guild.id, member.id)
        await ctx.send(embed=embed(f"**{member.display_name}** heeft **{fmt(bal)}**.", color=C_LIME))

    @commands.command(name="daily")
    async def daily(self, ctx):
        """Haal elke 24 uur gratis geld op."""
        await self.get_balance(ctx.guild.id, ctx.author.id)
        row = await self.bot.db.fetchone(
            "SELECT last_daily FROM economy WHERE guild_id = ? AND user_id = ?", ctx.guild.id, ctx.author.id
        )
        ready_at = (row["last_daily"] or 0) + DAILY_COOLDOWN
        if now() < ready_at:
            return await ctx.send(embed=err(f"Je kunt je daily weer ophalen <t:{ready_at}:R>."))
        await self.bot.db.execute(
            "UPDATE economy SET last_daily = ? WHERE guild_id = ? AND user_id = ?", now(), ctx.guild.id, ctx.author.id
        )
        bal = await self.add_balance(ctx.guild.id, ctx.author.id, DAILY_AMOUNT)
        await ctx.send(embed=ok(f"Je kreeg **{fmt(DAILY_AMOUNT)}**. Saldo: **{fmt(bal)}**."))

    @commands.command(name="give", aliases=["pay"])
    async def give(self, ctx, member: discord.Member, amount: str):
        """Geef iemand geld van je eigen saldo. Voorbeeld: give @user 5k"""
        if member.bot or member.id == ctx.author.id:
            return await ctx.send(embed=err("Kies iemand anders."))
        bet = await self.take_bet(ctx, amount)
        if bet is None:
            return
        await self.add_balance(ctx.guild.id, member.id, bet)
        await ctx.send(embed=ok(f"Je gaf **{fmt(bet)}** aan {member.mention}."))

    @commands.command(name="addmoney")
    @commands.has_permissions(manage_guild=True)
    async def addmoney(self, ctx, member: discord.Member, amount: int):
        """Geld toevoegen of afhalen (negatief bedrag). Alleen met Manage Server."""
        bal = await self.add_balance(ctx.guild.id, member.id, amount)
        await ctx.send(embed=ok(f"Saldo van {member.mention} is nu **{fmt(bal)}**."))

    # ---- roulette ----
    @commands.command(name="roulette", aliases=["rl", "rou"])
    @commands.cooldown(1, 3, commands.BucketType.user)
    async def roulette(self, ctx, amount: str, *, choice: str):
        """Speel roulette. Voorbeeld: roulette 10k red

        Inzetten: red/black/even/odd/low (1–18)/high (19–36) betalen 2x,
        1st/2nd/3rd (dozen) 3x, een getal 1–36 of green (0) 36x."""
        picked = parse_choice(choice)
        if picked is None:
            return await ctx.send(
                embed=err("Kies `red`, `black`, `green`, `even`, `odd`, `low`, `high`, `1st`, `2nd`, `3rd` of een getal 1–36.")
            )
        label, mult, check = picked
        bet = await self.take_bet(ctx, amount)
        if bet is None:
            return
        win = random.choice(WHEEL)
        won = check(win)
        payout = bet * mult if won else 0
        balance = await self.add_balance(ctx.guild.id, ctx.author.id, payout) if payout else await self.get_balance(ctx.guild.id, ctx.author.id)
        result = payout - bet

        await self.bot.db.execute(
            "INSERT INTO roulette_history (guild_id, number, created_at) VALUES (?, ?, ?)", ctx.guild.id, win, now()
        )
        rows = await self.bot.db.fetchall(
            "SELECT number FROM roulette_history WHERE guild_id = ? ORDER BY id DESC LIMIT 8", ctx.guild.id
        )
        history = [r["number"] for r in rows]

        color = C_GREEN if won else C_RED
        text = f"**{ctx.author.display_name}** bet **{fmt(bet)}** on **{label}**. " + (
            f"You win **{fmt(payout)}**!" if won else "You lose your bet."
        )
        e = discord.Embed(description=text, color=color)
        if Image is None:
            e.add_field(name="Result", value=f"{color_of(win).capitalize()} {win}")
            e.add_field(name="Balance", value=fmt(balance))
            return await ctx.send(embed=e)
        buf = await self.bot.loop.run_in_executor(None, render_roulette, win, label, bet, result, balance, history)
        e.set_image(url="attachment://roulette.png")
        await ctx.send(embed=e, file=discord.File(buf, "roulette.png"))

    # ---- mines ----
    @commands.command(name="mines", aliases=["mine", "ms"])
    async def mines(self, ctx, amount: str, mines: int = 3):
        """Speel mines op 16 vakjes. Voorbeeld: mines 10k 3

        Open vakjes voor een hogere multiplier en cash op tijd uit.
        Raak je een mijn, dan ben je je inzet kwijt."""
        if not 1 <= mines <= MINES_TILES - 1:
            return await ctx.send(embed=err(f"Kies tussen 1 en {MINES_TILES - 1} mijnen."))
        key = (ctx.guild.id, ctx.author.id)
        if key in self.active_mines:
            return await ctx.send(embed=err("Je hebt al een mines-spel open. Maak dat eerst af."))
        bet = await self.take_bet(ctx, amount)
        if bet is None:
            return
        self.active_mines.add(key)
        view = MinesView(self, ctx, bet, mines)
        view.message = await ctx.send(embed=view.build_embed(), view=view)


async def setup(bot):
    await bot.add_cog(Games(bot))
