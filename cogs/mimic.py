"""Mimic / ego / shapeshift: de bot praat als iemand anders (naam + profielfoto) via een webhook.

.mimic @user tekst        -> één bericht als die persoon
.shapeshift @user [min]   -> alles wat jij typt in dit kanaal komt een paar minuten als die persoon
.shapeshift off           -> stoppen

Pings worden nooit verstuurd en staff ziet in de modlog wie het echt was.
"""
import time

import discord
from discord.ext import commands

from core import config
from core.utils import embed, err, ok

WEBHOOK_NAME = f"{config.BOT_NAME} Mimic"
OLD_WEBHOOK_NAMES = ("Sensa Mimic",)
DEFAULT_MINUTES = 5
MAX_MINUTES = 15  # voor admins, de eigenaar en de antinuke admins/whitelist
MEMBER_MINUTES = 1  # voor alle andere leden


class Mimic(commands.Cog):
    """Doe iemand na: mimic, ego en shapeshift."""

    def __init__(self, bot):
        self.bot = bot
        self.hooks: dict[int, discord.Webhook] = {}
        # (guild_id, user_id) -> (target_id, channel_id, verloopt_om)
        self.shifts: dict[tuple[int, int], tuple[int, int, float]] = {}

    async def cog_check(self, ctx):
        if not ctx.guild:
            raise commands.NoPrivateMessage()
        return True

    # ---------------- helpers ----------------
    async def webhook(self, channel: discord.abc.GuildChannel) -> discord.Webhook:
        """Eén webhook per kanaal, die we hergebruiken."""
        parent = channel.parent if isinstance(channel, discord.Thread) else channel
        if parent.id in self.hooks:
            return self.hooks[parent.id]
        hook = discord.utils.find(
            lambda w: w.name in (WEBHOOK_NAME, *OLD_WEBHOOK_NAMES) and w.user and w.user.id == self.bot.user.id, await parent.webhooks()
        )
        if not hook:
            hook = await parent.create_webhook(name=WEBHOOK_NAME, reason="Mimic")
        self.hooks[parent.id] = hook
        return hook

    async def speak_as(self, channel, target: discord.Member, content: str, files=None) -> None:
        hook = await self.webhook(channel)
        kwargs = dict(
            content=content[:2000] or None, avatar_url=target.display_avatar.url, files=files or discord.utils.MISSING,
            allowed_mentions=discord.AllowedMentions.none(), wait=False,
        )
        if isinstance(channel, discord.Thread):
            kwargs["thread"] = channel
        try:
            await hook.send(username=target.display_name[:80], **kwargs)
        except discord.NotFound:  # webhook is weggehaald: opnieuw maken
            self.hooks.pop((channel.parent if isinstance(channel, discord.Thread) else channel).id, None)
            hook = await self.webhook(channel)
            await hook.send(username=target.display_name[:80], **kwargs)
        except discord.HTTPException:  # sommige namen (bv. met 'discord') weigert Discord
            await hook.send(username="Mimic", **kwargs)

    async def log(self, guild: discord.Guild, author: discord.Member, target: discord.Member, text: str, what: str):
        s = await self.bot.db.get(guild.id)
        channel = guild.get_channel(s["modlog_channel"] or 0)
        if not channel:
            return
        e = embed(text[:1000] or "*(geen tekst)*", title=f"🪞 {what}")
        e.add_field(name="Echt van", value=f"{author} (`{author.id}`)")
        e.add_field(name="Gedaan als", value=f"{target} (`{target.id}`)")
        try:
            await channel.send(embed=e)
        except discord.HTTPException:
            pass

    async def trusted(self, member: discord.Member) -> bool:
        """Admins, de eigenaar en de antinuke admins/whitelist mogen langer shapeshiften."""
        if member.id == member.guild.owner_id or member.id in config.OWNER_IDS or member.guild_permissions.administrator:
            return True
        an = (await self.bot.db.get(member.guild.id))["antinuke"]
        return member.id in an["admins"] or member.id in an["whitelist"]

    def check_target(self, ctx, target: discord.Member) -> str | None:
        if target.id == self.bot.user.id:
            return "Mij nadoen? Nice try."
        if not ctx.channel.permissions_for(ctx.guild.me).manage_webhooks:
            return "Ik heb **Manage Webhooks** nodig in dit kanaal."
        return None

    # ---------------- commands ----------------
    @commands.command(aliases=["imitate", "say_as", "sayas"])
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def mimic(self, ctx, member: discord.Member, *, text: str):
        """Stuur één bericht als iemand anders (naam + profielfoto). Pings worden niet verstuurd."""
        if problem := self.check_target(ctx, member):
            return await ctx.send(embed=err(problem), delete_after=6)
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass
        await self.speak_as(ctx.channel, member, text)
        await self.log(ctx.guild, ctx.author, member, text, "Mimic")

    @commands.group(aliases=["ego", "shift", "morph"], invoke_without_command=True)
    async def shapeshift(self, ctx, member: discord.Member = None, minutes: int = DEFAULT_MINUTES):
        """Word iemand anders: alles wat je in dit kanaal typt komt als die persoon. `.shapeshift off` om te stoppen.
        Iedereen mag 1 minuut; admins en de antinuke admins/whitelist tot 15 minuten."""
        key = (ctx.guild.id, ctx.author.id)
        if member is None:
            active = self.shifts.get(key)
            if active and active[2] > time.time():
                return await ctx.send(embed=ok(f"Je bent nu <@{active[0]}> in <#{active[1]}>. `{ctx.clean_prefix}shapeshift off` om te stoppen."))
            return await ctx.send(embed=err(f"Gebruik: `{ctx.clean_prefix}shapeshift @user [minuten]`"))
        if member.id == ctx.author.id:
            return await ctx.send(embed=err("Jezelf nadoen? Je bent al jij."))
        if problem := self.check_target(ctx, member):
            return await ctx.send(embed=err(problem))
        limit = MAX_MINUTES if await self.trusted(ctx.author) else MEMBER_MINUTES
        minutes = max(1, min(limit, minutes))
        self.shifts[key] = (member.id, ctx.channel.id, time.time() + minutes * 60)
        await ctx.send(embed=ok(
            f"🪞 Je bent nu **{member.display_name}** in dit kanaal, {minutes} min lang. "
            f"Stoppen: `{ctx.clean_prefix}shapeshift off`"
            + ("" if limit == MAX_MINUTES else "\n-# Leden mogen 1 minuut; langer kan alleen voor admins en de antinuke whitelist.")
        ), delete_after=8)
        await self.log(ctx.guild, ctx.author, member, f"Shapeshift gestart in {ctx.channel.mention} ({minutes} min)", "Shapeshift")

    @shapeshift.command(name="off", aliases=["stop", "uit"])
    async def shapeshift_off(self, ctx):
        """Stop met shapeshiften."""
        if self.shifts.pop((ctx.guild.id, ctx.author.id), None):
            return await ctx.send(embed=ok("Je bent weer jezelf."), delete_after=6)
        await ctx.send(embed=err("Je was niemand anders."), delete_after=6)

    @commands.command(aliases=["unego"])
    async def unshift(self, ctx):
        """Stop met shapeshiften (zelfde als .shapeshift off)."""
        await self.shapeshift_off(ctx)

    # ---------------- shapeshift: berichten omzetten ----------------
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or message.author.bot or message.webhook_id:
            return
        key = (message.guild.id, message.author.id)
        active = self.shifts.get(key)
        if not active:
            return
        target_id, channel_id, until = active
        if until < time.time():
            self.shifts.pop(key, None)
            return
        if message.channel.id != channel_id:
            return
        prefixes = await self.bot.get_prefix(message)
        prefixes = [prefixes] if isinstance(prefixes, str) else prefixes
        if any(message.content.startswith(p) for p in prefixes):
            return  # commands gewoon laten werken
        target = message.guild.get_member(target_id)
        if not target:
            self.shifts.pop(key, None)
            return
        files = []
        for a in message.attachments[:4]:
            if a.size <= 8 * 1024 * 1024:
                try:
                    files.append(await a.to_file())
                except discord.HTTPException:
                    pass
        try:
            await message.delete()
        except discord.HTTPException:
            return  # kan het origineel niet weghalen: dan ook niet nadoen
        try:
            await self.speak_as(message.channel, target, message.content, files)
        except discord.HTTPException:
            pass


async def setup(bot):
    await bot.add_cog(Mimic(bot))
