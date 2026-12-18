"""Levels: xp voor berichten, een rank-kaart, een leaderboard en rollen bij een level. Standaard uit."""
import asyncio
import io
import os
import random

import discord
from discord.ext import commands

from core import config
from core.utils import embed, err, now, ok

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None

XP_MIN, XP_MAX = 15, 25
XP_COOLDOWN = 60  # één keer xp per minuut, zodat spammen niets oplevert
FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts")

INK, PANEL, BORDER = (11, 12, 15), (18, 19, 24), (42, 45, 53)
TEXT, MUTED, LIME = (236, 237, 239), (163, 166, 175), (198, 243, 107)


def xp_for(level: int) -> int:
    """Hoeveel xp je nodig hebt om van dit level naar het volgende te gaan."""
    return 5 * level * level + 50 * level + 100


def level_of(xp: int) -> tuple[int, int, int]:
    """Totaal xp -> (level, xp binnen dit level, xp nodig voor het volgende)."""
    level = 0
    while xp >= xp_for(level):
        xp -= xp_for(level)
        level += 1
    return level, xp, xp_for(level)


def _font(size: int, bold: bool = True):
    for name in (("SpaceGrotesk-Bold.ttf", "DejaVuSans-Bold.ttf") if bold else ("SpaceGrotesk-Medium.ttf", "DejaVuSans.ttf")):
        for path in (os.path.join(FONT_DIR, name), name):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def render_rank(name: str, avatar: bytes | None, level: int, rank: int, cur: int, need: int, total: int, messages: int) -> io.BytesIO:
    """De rank-kaart (900x260) in de Sensa-stijl."""
    S = 2
    W, H = 900, 260
    img = Image.new("RGB", (W * S, H * S), INK)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([12 * S, 12 * S, (W - 12) * S, (H - 12) * S], radius=28 * S, fill=PANEL, outline=BORDER, width=2 * S)

    # avatar (rond), of de eerste letter als er geen is
    ax, ay, ar = 46 * S, 50 * S, 160 * S
    mask = Image.new("L", (ar, ar), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, ar - 1, ar - 1], fill=255)
    try:
        av = Image.open(io.BytesIO(avatar)).convert("RGB").resize((ar, ar), Image.LANCZOS) if avatar else None
    except Exception:
        av = None
    if av is None:
        av = Image.new("RGB", (ar, ar), BORDER)
        ImageDraw.Draw(av).text((ar / 2, ar / 2), (name[:1] or "?").upper(), font=_font(84 * S), fill=TEXT, anchor="mm")
    img.paste(av, (ax, ay), mask)
    d.ellipse([ax - 4 * S, ay - 4 * S, ax + ar + 4 * S, ay + ar + 4 * S], outline=LIME, width=4 * S)

    x0, x1 = 240 * S, (W - 46) * S
    shown = name if len(name) <= 20 else name[:19] + "…"
    d.text((x0, 76 * S), shown, font=_font(40 * S), fill=TEXT, anchor="lm")
    d.text((x1, 62 * S), f"#{rank}", font=_font(44 * S), fill=LIME, anchor="rm")
    d.text((x1, 100 * S), "RANK", font=_font(14 * S), fill=MUTED, anchor="rm")

    d.text((x0, 132 * S), f"Level {level}", font=_font(26 * S), fill=LIME, anchor="lm")
    d.text((x1, 134 * S), f"{cur:,} / {need:,} xp", font=_font(18 * S, bold=False), fill=MUTED, anchor="rm")

    # voortgangsbalk
    by, bh = 160 * S, 28 * S
    d.rounded_rectangle([x0, by, x1, by + bh], radius=bh // 2, fill=INK, outline=BORDER, width=S)
    frac = max(0.0, min(1.0, cur / need if need else 0))
    if frac > 0:
        d.rounded_rectangle([x0, by, x0 + max(bh, int((x1 - x0) * frac)), by + bh], radius=bh // 2, fill=LIME)

    d.text((x0, 214 * S), f"{total:,} xp totaal  ·  {messages:,} berichten", font=_font(16 * S, bold=False), fill=MUTED, anchor="lm")
    d.text((x1, 214 * S), config.BOT_NAME, font=_font(16 * S), fill=BORDER, anchor="rm")

    img = img.resize((W, H), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG", compress_level=1)
    buf.seek(0)
    return buf


class Levels(commands.Cog):
    """Levels: verdien xp door te chatten. `levels on` zet het aan."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_check(self, ctx):
        if not ctx.guild:
            raise commands.NoPrivateMessage()
        return True

    async def rank_of(self, guild_id: int, xp: int) -> int:
        row = await self.bot.db.fetchone("SELECT COUNT(*) AS n FROM levels WHERE guild_id = ? AND xp > ?", guild_id, xp)
        return row["n"] + 1

    async def add_xp(self, guild_id: int, user_id: int, amount: int) -> tuple[int, int]:
        """Geeft xp. Antwoord: (oud level, nieuw level)."""
        row = await self.bot.db.fetchone("SELECT xp, level FROM levels WHERE guild_id = ? AND user_id = ?", guild_id, user_id)
        xp = (row["xp"] if row else 0) + amount
        old = row["level"] if row else 0
        new = level_of(xp)[0]
        await self.bot.db.execute(
            "INSERT INTO levels (guild_id, user_id, xp, level, last_xp, messages) VALUES (?, ?, ?, ?, ?, 1) "
            "ON CONFLICT(guild_id, user_id) DO UPDATE SET xp = excluded.xp, level = excluded.level, last_xp = excluded.last_xp, messages = messages + 1",
            guild_id, user_id, xp, new, now(),
        )
        return old, new

    # ---------------- xp verdienen ----------------
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or message.author.bot or not message.content:
            return
        data = await self.bot.db.get(message.guild.id)
        lv = data["levels"]
        if not lv["enabled"] or message.author.id in data["blacklist"]:
            return
        ctx = await self.bot.get_context(message)
        if ctx.command is not None:  # commands leveren geen xp op
            return
        row = await self.bot.db.fetchone("SELECT last_xp FROM levels WHERE guild_id = ? AND user_id = ?", message.guild.id, message.author.id)
        if row and now() - row["last_xp"] < XP_COOLDOWN:
            return
        old, new = await self.add_xp(message.guild.id, message.author.id, random.randint(XP_MIN, XP_MAX))
        if new > old:
            await self.level_up(message, lv, new)

    async def level_up(self, message: discord.Message, lv: dict, level: int):
        member = message.author
        gained = None
        role = message.guild.get_role(lv["roles"].get(str(level), 0))
        if role and role < message.guild.me.top_role:
            try:
                await member.add_roles(role, reason=f"Level {level}")
                gained = role
            except discord.HTTPException:
                pass
        if not lv["announce"]:
            return
        channel = message.guild.get_channel(lv["channel"] or 0) or message.channel
        text = f"⭐ {member.mention} is nu **level {level}**!" + (f" Je krijgt {gained.mention}." if gained else "")
        try:
            await channel.send(embed=embed(text), allowed_mentions=discord.AllowedMentions(users=[member]))
        except discord.HTTPException:
            pass

    # ---------------- commands ----------------
    @commands.command(aliases=["level", "lvl", "xp"])
    async def rank(self, ctx, member: discord.Member = None):
        """Je level en rank als kaart (of van iemand anders)."""
        member = member or ctx.author
        row = await self.bot.db.fetchone("SELECT xp, messages FROM levels WHERE guild_id = ? AND user_id = ?", ctx.guild.id, member.id)
        xp = row["xp"] if row else 0
        level, cur, need = level_of(xp)
        rank = await self.rank_of(ctx.guild.id, xp)
        if Image is None:
            return await ctx.send(embed=embed(f"**{member.display_name}** · level **{level}** · rank **#{rank}** · {cur}/{need} xp"))
        try:
            avatar = await member.display_avatar.replace(size=256, format="png").read()
        except Exception:
            avatar = None
        buf = await asyncio.to_thread(render_rank, member.display_name, avatar, level, rank, cur, need, xp, row["messages"] if row else 0)
        await ctx.send(file=discord.File(buf, "rank.png"))

    @commands.group(name="levels", aliases=["leaderboard", "lb", "top"], invoke_without_command=True)
    async def levels(self, ctx, state: str = None):
        """De top 10 van de server. Admins: `levels on` / `levels off`."""
        data = await self.bot.db.get(ctx.guild.id)
        if state and state.lower() in ("on", "aan", "off", "uit"):
            if not ctx.author.guild_permissions.manage_guild:
                return await ctx.send(embed=err("Je hebt **Manage Server** nodig."))
            data["levels"]["enabled"] = state.lower() in ("on", "aan")
            await self.bot.db.save(ctx.guild.id, data)
            return await ctx.send(embed=ok(f"Levels **{'aan' if data['levels']['enabled'] else 'uit'}**."))
        rows = await self.bot.db.fetchall("SELECT user_id, xp, level FROM levels WHERE guild_id = ? ORDER BY xp DESC LIMIT 10", ctx.guild.id)
        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        lines = [f"{medals.get(i, f'`#{i}`')} <@{r['user_id']}> · level **{r['level']}** · {r['xp']:,} xp" for i, r in enumerate(rows, 1)]
        e = embed("\n".join(lines) or "Nog niemand heeft xp.", title=f"⭐ Leaderboard van {ctx.guild.name}")
        if not data["levels"]["enabled"]:
            e.set_footer(text=f"Levels staan uit. Zet ze aan met {ctx.clean_prefix}levels on")
        await ctx.send(embed=e, allowed_mentions=discord.AllowedMentions.none())

    @levels.command(name="channel")
    @commands.has_permissions(manage_guild=True)
    async def levels_channel(self, ctx, channel: discord.TextChannel = None):
        """Kanaal voor level-up berichten (leeg = in het kanaal waar iemand typt)."""
        await self.bot.db.update(ctx.guild.id, "levels", channel=channel.id if channel else None)
        await ctx.send(embed=ok(f"Level-up berichten komen {'in ' + channel.mention if channel else 'in het kanaal waar iemand typt'}."))

    @levels.command(name="announce")
    @commands.has_permissions(manage_guild=True)
    async def levels_announce(self, ctx, state: bool):
        """Level-up berichten aan of uit."""
        await self.bot.db.update(ctx.guild.id, "levels", announce=state)
        await ctx.send(embed=ok(f"Level-up berichten **{'aan' if state else 'uit'}**."))

    @commands.command(aliases=["levelroles"])
    @commands.has_permissions(manage_guild=True)
    async def levelrole(self, ctx, level: int = None, role: discord.Role = None):
        """Geef een rol bij een level: levelrole 5 @rol. Zonder rol haal je hem weg, zonder iets zie je de lijst."""
        data = await self.bot.db.get(ctx.guild.id)
        roles = data["levels"]["roles"]
        if level is None:
            text = "\n".join(f"Level **{k}** → <@&{v}>" for k, v in sorted(roles.items(), key=lambda kv: int(kv[0]))) or "Nog geen level-rollen."
            return await ctx.send(embed=embed(text, title="Level-rollen"), allowed_mentions=discord.AllowedMentions.none())
        if not 1 <= level <= 500:
            return await ctx.send(embed=err("Kies een level tussen 1 en 500."))
        if role is None:
            if roles.pop(str(level), None) is None:
                return await ctx.send(embed=err(f"Level {level} heeft geen rol."))
            text = f"De rol bij level {level} is weggehaald."
        else:
            if role >= ctx.guild.me.top_role or role.managed:
                return await ctx.send(embed=err("Die rol kan ik niet geven (hij staat boven mij of is van een bot)."))
            roles[str(level)] = role.id
            text = f"Bij **level {level}** krijg je nu {role.mention}."
        await self.bot.db.save(ctx.guild.id, data)
        await ctx.send(embed=ok(text), allowed_mentions=discord.AllowedMentions.none())

    @commands.command()
    @commands.has_permissions(manage_guild=True)
    async def setxp(self, ctx, member: discord.Member, xp: int):
        """Zet iemands totale xp (admins)."""
        xp = max(0, min(xp, 50_000_000))
        await self.bot.db.execute(
            "INSERT INTO levels (guild_id, user_id, xp, level) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(guild_id, user_id) DO UPDATE SET xp = excluded.xp, level = excluded.level",
            ctx.guild.id, member.id, xp, level_of(xp)[0],
        )
        await ctx.send(embed=ok(f"**{member.display_name}** heeft nu {xp:,} xp (level {level_of(xp)[0]})."))


async def setup(bot):
    await bot.add_cog(Levels(bot))
