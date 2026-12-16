"""Social: cookies, pray/curse, trouwen en een profiel."""
import discord
from discord.ext import commands

from core.utils import embed, err, fmt_duration, now, ok

COOKIE_COOLDOWN = 24 * 3600
PRAY_COOLDOWN = 5 * 60
C_LIME = 0xC6F36B


class ProposalView(discord.ui.View):
    """Aanzoek: alleen degene die gevraagd wordt kan ja of nee zeggen."""

    def __init__(self, cog: "Community", ctx, target: discord.Member):
        super().__init__(timeout=120)
        self.cog, self.ctx, self.target = cog, ctx, target
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.target.id:
            await interaction.response.send_message("Dit aanzoek is niet voor jou.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Ja, ik wil", emoji="💍", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, _):
        self.stop()
        g, a, b = self.ctx.guild.id, self.ctx.author, self.target
        # in de tussentijd kan een van de twee al met iemand anders getrouwd zijn
        if await self.cog.partner(g, a.id) or await self.cog.partner(g, b.id):
            return await interaction.response.edit_message(embed=err("Een van jullie is intussen al getrouwd."), view=None)
        await self.cog.set_partner(g, a.id, b.id)
        await self.cog.set_partner(g, b.id, a.id)
        await interaction.response.edit_message(embed=ok(f"💍 **{a.display_name}** en **{b.display_name}** zijn getrouwd. Mashallah!"), view=None)

    @discord.ui.button(label="Nee", style=discord.ButtonStyle.secondary)
    async def decline(self, interaction: discord.Interaction, _):
        self.stop()
        await interaction.response.edit_message(embed=embed(f"💔 **{self.target.display_name}** zei nee."), view=None)

    async def on_timeout(self):
        if self.message:
            try:
                await self.message.edit(embed=embed("Het aanzoek is verlopen."), view=None)
            except discord.HTTPException:
                pass


class Community(commands.Cog):
    """Cookies geven, pray en curse, trouwen en je profiel."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_check(self, ctx):
        if not ctx.guild:
            raise commands.NoPrivateMessage()
        return True

    async def row(self, guild_id: int, user_id: int):
        row = await self.bot.db.fetchone("SELECT * FROM community WHERE guild_id = ? AND user_id = ?", guild_id, user_id)
        if row is None:
            await self.bot.db.execute("INSERT INTO community (guild_id, user_id) VALUES (?, ?)", guild_id, user_id)
            row = await self.bot.db.fetchone("SELECT * FROM community WHERE guild_id = ? AND user_id = ?", guild_id, user_id)
        return row

    async def partner(self, guild_id: int, user_id: int) -> int:
        return (await self.row(guild_id, user_id))["partner"]

    async def set_partner(self, guild_id: int, user_id: int, partner: int):
        await self.row(guild_id, user_id)
        await self.bot.db.execute(
            "UPDATE community SET partner = ?, married_at = ? WHERE guild_id = ? AND user_id = ?",
            partner, now() if partner else 0, guild_id, user_id,
        )

    # ---------------- cookies ----------------
    @commands.command()
    async def cookie(self, ctx, member: discord.Member = None):
        """Geef iemand een cookie (één per 24 uur). Zonder naam zie je hoeveel je er hebt."""
        me = await self.row(ctx.guild.id, ctx.author.id)
        if member is None:
            return await ctx.send(embed=embed(f"🍪 **{ctx.author.display_name}** heeft **{me['cookies']}** cookies."))
        if member.bot or member.id == ctx.author.id:
            return await ctx.send(embed=err("Geef je cookie aan iemand anders."))
        ready = me["last_cookie"] + COOKIE_COOLDOWN
        if now() < ready:
            return await ctx.send(embed=err(f"Je volgende cookie kun je geven <t:{ready}:R>."))
        await self.row(ctx.guild.id, member.id)
        await self.bot.db.execute("UPDATE community SET last_cookie = ? WHERE guild_id = ? AND user_id = ?", now(), ctx.guild.id, ctx.author.id)
        await self.bot.db.execute("UPDATE community SET cookies = cookies + 1 WHERE guild_id = ? AND user_id = ?", ctx.guild.id, member.id)
        total = (await self.row(ctx.guild.id, member.id))["cookies"]
        await ctx.send(embed=embed(f"🍪 **{ctx.author.display_name}** gaf een cookie aan **{member.display_name}** (nu {total})."))

    # ---------------- pray / curse ----------------
    async def luck(self, ctx, member, delta: int, verb: str, emoji: str):
        me = await self.row(ctx.guild.id, ctx.author.id)
        ready = me["last_pray"] + PRAY_COOLDOWN
        if now() < ready:
            return await ctx.send(embed=err(f"Rustig aan, probeer het over {fmt_duration(ready - now())} opnieuw."))
        target = member or ctx.author
        if target.bot:
            return await ctx.send(embed=err("Bots hebben geen geluk nodig."))
        await self.row(ctx.guild.id, target.id)
        await self.bot.db.execute("UPDATE community SET last_pray = ? WHERE guild_id = ? AND user_id = ?", now(), ctx.guild.id, ctx.author.id)
        await self.bot.db.execute("UPDATE community SET luck = luck + ? WHERE guild_id = ? AND user_id = ?", delta, ctx.guild.id, target.id)
        total = (await self.row(ctx.guild.id, target.id))["luck"]
        who = "zichzelf" if target.id == ctx.author.id else f"**{target.display_name}**"
        await ctx.send(embed=embed(f"{emoji} **{ctx.author.display_name}** {verb} {who}. Geluk: **{total}**"))

    @commands.command()
    async def pray(self, ctx, member: discord.Member = None):
        """Bid voor jezelf of iemand anders: +1 geluk. Geluk is voor de sier en verandert geen winkansen."""
        await self.luck(ctx, member, 1, "bidt voor", "🙏")

    @commands.command()
    async def curse(self, ctx, member: discord.Member):
        """Vervloek iemand (als grap): -1 geluk. Verandert geen winkansen."""
        if member.id == ctx.author.id:
            return await ctx.send(embed=err("Jezelf vervloeken? Doe normaal."))
        await self.luck(ctx, member, -1, "vervloekt", "👻")

    # ---------------- trouwen ----------------
    @commands.command(aliases=["propose"])
    async def marry(self, ctx, member: discord.Member):
        """Vraag iemand ten huwelijk. De ander moet ja zeggen."""
        if member.bot or member.id == ctx.author.id:
            return await ctx.send(embed=err("Kies iemand anders."))
        if await self.partner(ctx.guild.id, ctx.author.id):
            return await ctx.send(embed=err("Je bent al getrouwd. Eerst `divorce`."))
        if await self.partner(ctx.guild.id, member.id):
            return await ctx.send(embed=err(f"**{member.display_name}** is al getrouwd."))
        view = ProposalView(self, ctx, member)
        view.message = await ctx.send(
            content=member.mention,
            embed=embed(f"💍 **{ctx.author.display_name}** vraagt **{member.display_name}** ten huwelijk. Wat zeg je?"),
            view=view, allowed_mentions=discord.AllowedMentions(users=[member]),
        )

    @commands.command()
    async def divorce(self, ctx):
        """Scheid van je partner."""
        partner = await self.partner(ctx.guild.id, ctx.author.id)
        if not partner:
            return await ctx.send(embed=err("Je bent niet getrouwd."))
        await self.set_partner(ctx.guild.id, ctx.author.id, 0)
        await self.set_partner(ctx.guild.id, partner, 0)
        await ctx.send(embed=embed(f"💔 **{ctx.author.display_name}** en <@{partner}> zijn gescheiden."), allowed_mentions=discord.AllowedMentions.none())

    # ---------------- profiel ----------------
    @commands.command(aliases=["p"])
    async def profile(self, ctx, member: discord.Member = None):
        """Je profiel: cash, level, cookies, geluk en met wie je getrouwd bent."""
        member = member or ctx.author
        row = await self.row(ctx.guild.id, member.id)
        lines = []
        games = self.bot.get_cog("Games")
        if games:
            lines.append(f"{games.cash_emoji} Cash **{await games.get_balance(ctx.guild.id, member.id):,}**")
        lv = await self.bot.db.fetchone("SELECT level, xp FROM levels WHERE guild_id = ? AND user_id = ?", ctx.guild.id, member.id)
        if lv:
            lines.append(f"⭐ Level **{lv['level']}** · {lv['xp']:,} xp")
        lines.append(f"🍪 Cookies **{row['cookies']}**")
        lines.append(f"🍀 Geluk **{row['luck']}**")
        lines.append(f"💍 Getrouwd met <@{row['partner']}> sinds <t:{row['married_at']}:D>" if row["partner"] else "💍 Niet getrouwd")
        if member.joined_at:
            lines.append(f"📅 Lid sinds {discord.utils.format_dt(member.joined_at, 'D')}")
        e = discord.Embed(title=member.display_name, description="\n".join(lines), color=C_LIME)
        e.set_thumbnail(url=member.display_avatar.url)
        await ctx.send(embed=e, allowed_mentions=discord.AllowedMentions.none())


async def setup(bot):
    await bot.add_cog(Community(bot))
