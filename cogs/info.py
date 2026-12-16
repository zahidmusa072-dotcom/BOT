"""Info-commands: banner, serveravatar, roleinfo, inrole, boosters en AFK."""
import discord
from discord.ext import commands

from core.utils import embed, err, fmt_duration, now, ok


class Info(commands.Cog):
    """Banner, server-avatar, rol-info, wie heeft een rol, boosters en AFK."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_check(self, ctx):
        if not ctx.guild:
            raise commands.NoPrivateMessage()
        return True

    @commands.command(aliases=["userbanner"])
    async def banner(self, ctx, user: discord.User = None):
        """De banner van iemand (of van jezelf)."""
        user = await self.bot.fetch_user((user or ctx.author).id)  # de banner zit alleen in een verse fetch
        if not user.banner:
            return await ctx.send(embed=err(f"**{user}** heeft geen banner."))
        e = embed(title=f"Banner van {user.display_name}")
        e.set_image(url=user.banner.url)
        await ctx.send(embed=e)

    @commands.command(aliases=["sav", "savatar", "serverpfp"])
    async def serveravatar(self, ctx, member: discord.Member = None):
        """De avatar die iemand speciaal voor deze server heeft ingesteld."""
        member = member or ctx.author
        if not member.guild_avatar:
            return await ctx.send(embed=err(f"**{member}** heeft geen eigen server-avatar."))
        e = embed(title=f"Server-avatar van {member.display_name}")
        e.set_image(url=member.guild_avatar.url)
        await ctx.send(embed=e)

    @commands.command(aliases=["ri", "rinfo"])
    async def roleinfo(self, ctx, *, role: discord.Role):
        """Informatie over een rol."""
        perms = [p.replace("_", " ") for p, v in role.permissions if v]
        e = discord.Embed(title=f"@{role.name}", color=role.color if role.color.value else 0x2B2D31)
        e.add_field(name="ID", value=f"`{role.id}`")
        e.add_field(name="Leden", value=len(role.members))
        e.add_field(name="Kleur", value=str(role.color))
        e.add_field(name="Positie", value=role.position)
        e.add_field(name="Apart getoond", value="ja" if role.hoist else "nee")
        e.add_field(name="Mentionable", value="ja" if role.mentionable else "nee")
        e.add_field(name="Gemaakt", value=discord.utils.format_dt(role.created_at, "R"))
        key = [p for p in perms if p in ("administrator", "ban members", "kick members", "manage guild", "manage roles", "manage channels", "manage messages", "moderate members", "mention everyone")]
        e.add_field(name="Belangrijke rechten", value=", ".join(key) or "geen", inline=False)
        await ctx.send(embed=e)

    @commands.command(aliases=["members"])
    async def inrole(self, ctx, *, role: discord.Role):
        """Wie heeft deze rol?"""
        names = [m.mention for m in role.members[:60]]
        more = len(role.members) - len(names)
        text = " ".join(names) or "Niemand heeft deze rol."
        e = embed(text[:3900] + (f"\n… en nog {more}" if more > 0 else ""), title=f"@{role.name} ({len(role.members)})")
        await ctx.send(embed=e, allowed_mentions=discord.AllowedMentions.none())

    @commands.command(aliases=["boosts"])
    async def boosters(self, ctx):
        """Wie boost de server?"""
        subs = sorted(ctx.guild.premium_subscribers, key=lambda m: m.premium_since or discord.utils.utcnow())
        lines = [f"{m.mention} · {discord.utils.format_dt(m.premium_since, 'R')}" for m in subs[:40] if m.premium_since]
        e = embed("\n".join(lines) or "Nog niemand boost de server.", title=f"Boosters ({ctx.guild.premium_subscription_count} boosts, level {ctx.guild.premium_tier})")
        await ctx.send(embed=e, allowed_mentions=discord.AllowedMentions.none())

    # ---------------- AFK ----------------
    @commands.command()
    async def afk(self, ctx, *, message: str = "AFK"):
        """Zet jezelf op AFK. Wie je mentiont ziet je bericht; zodra je typt ben je er weer."""
        await self.bot.db.execute(
            "INSERT OR REPLACE INTO afk (guild_id, user_id, message, since) VALUES (?, ?, ?, ?)",
            ctx.guild.id, ctx.author.id, message[:200], now(),
        )
        await ctx.send(embed=ok(f"**{ctx.author.display_name}** is nu AFK: {message[:200]}"), allowed_mentions=discord.AllowedMentions.none())

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or message.author.bot:
            return
        ctx = await self.bot.get_context(message)
        is_afk_cmd = ctx.command is not None and ctx.command.name == "afk"
        row = await self.bot.db.fetchone("SELECT since FROM afk WHERE guild_id = ? AND user_id = ?", message.guild.id, message.author.id)
        if row and not is_afk_cmd:  # terug van weggeweest
            await self.bot.db.execute("DELETE FROM afk WHERE guild_id = ? AND user_id = ?", message.guild.id, message.author.id)
            try:
                await message.channel.send(
                    embed=embed(f"👋 Welkom terug **{message.author.display_name}**, je was **{fmt_duration(now() - row['since'])}** weg."),
                    delete_after=8,
                )
            except discord.HTTPException:
                pass
        for user in message.mentions[:3]:
            if user.id == message.author.id:
                continue
            away = await self.bot.db.fetchone("SELECT message, since FROM afk WHERE guild_id = ? AND user_id = ?", message.guild.id, user.id)
            if away:
                try:
                    await message.channel.send(
                        embed=embed(f"💤 **{user.display_name}** is AFK: {away['message']} · <t:{away['since']}:R>"),
                        allowed_mentions=discord.AllowedMentions.none(), delete_after=10,
                    )
                except discord.HTTPException:
                    pass


async def setup(bot):
    await bot.add_cog(Info(bot))
