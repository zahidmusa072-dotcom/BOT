"""Reaction roles, starboard, sticky messages en tellers (kanalen die een aantal laten zien)."""
import asyncio

import discord
from discord.ext import commands, tasks

from core.utils import embed, err, ok
from core.guard import keep_running

STICKY_DELAY = 4  # zo lang wacht de bot na het laatste bericht voor hij de sticky opnieuw onderaan zet
COUNTER_KINDS = {"members": "Members", "humans": "Humans", "bots": "Bots", "boosts": "Boosts"}


def counter_value(guild: discord.Guild, kind: str) -> int:
    if kind == "members":
        return guild.member_count or 0
    if kind == "humans":
        return sum(1 for m in guild.members if not m.bot)
    if kind == "bots":
        return sum(1 for m in guild.members if m.bot)
    return guild.premium_subscription_count or 0


def star_text(emoji: str, count: int, channel_id: int) -> str:
    return f"{emoji} **{count}** · <#{channel_id}>"


class ServerTools(commands.Cog):
    """Reaction roles, starboard, sticky messages en tellers."""

    def __init__(self, bot):
        self.bot = bot
        self.sticky_tasks: dict[int, asyncio.Task] = {}
        self.star_locks: dict[int, asyncio.Lock] = {}
        self.counter_loop.start()

    def cog_unload(self):
        self.counter_loop.cancel()
        for task in self.sticky_tasks.values():
            task.cancel()

    async def cog_check(self, ctx):
        if not ctx.guild:
            raise commands.NoPrivateMessage()
        if not ctx.author.guild_permissions.manage_guild:
            raise commands.MissingPermissions(["manage_guild"])
        return True

    # ================= reaction roles =================
    @commands.group(name="reactionrole", aliases=["rr", "reactionroles"], invoke_without_command=True)
    async def reactionrole(self, ctx):
        """Rollen via een reactie. `rr add <bericht-link> <emoji> @rol`, `rr remove <bericht-link> <emoji>`."""
        rr = (await self.bot.db.get(ctx.guild.id))["reaction_roles"]
        lines = [f"Bericht `{mid}`: " + ", ".join(f"{e} → <@&{r}>" for e, r in pairs.items()) for mid, pairs in rr.items()]
        await ctx.send(embed=embed("\n".join(lines)[:4000] or "Nog geen reaction roles.", title="Reaction roles"), allowed_mentions=discord.AllowedMentions.none())

    @reactionrole.command(name="add")
    @commands.bot_has_permissions(manage_roles=True, add_reactions=True)
    async def rr_add(self, ctx, message: discord.Message, emoji: str, role: discord.Role):
        """Wie met deze emoji op het bericht reageert, krijgt de rol (en raakt hem kwijt als de reactie weggaat)."""
        if role >= ctx.guild.me.top_role or role.managed or role.is_default():
            return await ctx.send(embed=err("Die rol kan ik niet geven (hij staat boven mij of is van een bot)."))
        try:
            await message.add_reaction(emoji)
        except discord.HTTPException:
            return await ctx.send(embed=err("Die emoji kan ik niet gebruiken. Kies een standaard emoji of een emoji van deze server."))
        data = await self.bot.db.get(ctx.guild.id)
        data["reaction_roles"].setdefault(str(message.id), {})[emoji] = role.id
        await self.bot.db.save(ctx.guild.id, data)
        await ctx.send(embed=ok(f"Reageren met {emoji} op [dat bericht]({message.jump_url}) geeft nu {role.mention}."), allowed_mentions=discord.AllowedMentions.none())

    @reactionrole.command(name="remove", aliases=["del", "rm"])
    async def rr_remove(self, ctx, message: discord.Message, emoji: str):
        """Haal een reaction role weg."""
        data = await self.bot.db.get(ctx.guild.id)
        pairs = data["reaction_roles"].get(str(message.id), {})
        if pairs.pop(emoji, None) is None:
            return await ctx.send(embed=err("Die reaction role bestaat niet."))
        if not pairs:
            data["reaction_roles"].pop(str(message.id), None)
        await self.bot.db.save(ctx.guild.id, data)
        try:
            await message.clear_reaction(emoji)
        except discord.HTTPException:
            pass
        await ctx.send(embed=ok("Reaction role verwijderd."))

    async def reaction_role(self, payload: discord.RawReactionActionEvent, add: bool):
        if not payload.guild_id or payload.user_id == self.bot.user.id:
            return
        data = await self.bot.db.get(payload.guild_id)
        role_id = data["reaction_roles"].get(str(payload.message_id), {}).get(str(payload.emoji))
        guild = self.bot.get_guild(payload.guild_id)
        if not role_id or not guild:
            return
        role, member = guild.get_role(role_id), guild.get_member(payload.user_id)
        if not role or not member or member.bot or role >= guild.me.top_role:
            return
        try:
            await (member.add_roles if add else member.remove_roles)(role, reason="Reaction role")
        except discord.HTTPException:
            pass

    # ================= starboard =================
    @commands.group(name="starboard", aliases=["star"], invoke_without_command=True)
    async def starboard(self, ctx, channel: discord.TextChannel = None, threshold: int = None, emoji: str = None):
        """Berichten met genoeg sterren komen in een kanaal: starboard #kanaal [aantal] [emoji]. `starboard off` zet het uit."""
        data = await self.bot.db.get(ctx.guild.id)
        sb = data["starboard"]
        if channel is None:
            where = f"<#{sb['channel']}>" if sb["channel"] else "uit"
            return await ctx.send(embed=embed(f"Kanaal: {where}\nNodig: **{sb['threshold']}** × {sb['emoji']}", title="Starboard"))
        sb["channel"] = channel.id
        if threshold is not None:
            sb["threshold"] = max(1, min(threshold, 100))
        if emoji:
            sb["emoji"] = emoji
        await self.bot.db.save(ctx.guild.id, data)
        await ctx.send(embed=ok(f"Starboard in {channel.mention}: berichten met **{sb['threshold']}** × {sb['emoji']} komen daar."))

    @starboard.command(name="off", aliases=["uit"])
    async def starboard_off(self, ctx):
        """Zet de starboard uit."""
        await self.bot.db.update(ctx.guild.id, "starboard", channel=None)
        await ctx.send(embed=ok("Starboard uitgezet."))

    async def star(self, payload: discord.RawReactionActionEvent):
        if not payload.guild_id:
            return
        sb = (await self.bot.db.get(payload.guild_id))["starboard"]
        guild = self.bot.get_guild(payload.guild_id)
        if not guild or not sb["channel"] or str(payload.emoji) != sb["emoji"] or payload.channel_id == sb["channel"]:
            return
        board, source = guild.get_channel(sb["channel"]), guild.get_channel(payload.channel_id)
        if not board or not source:
            return
        async with self.star_locks.setdefault(payload.message_id, asyncio.Lock()):  # twee sterren tegelijk = één bericht
            try:
                message = await source.fetch_message(payload.message_id)
            except discord.HTTPException:
                return
            reaction = discord.utils.find(lambda r: str(r.emoji) == sb["emoji"], message.reactions)
            count = reaction.count if reaction else 0
            row = await self.bot.db.fetchone("SELECT star_message_id FROM starboard_posts WHERE message_id = ?", message.id)
            text = star_text(sb["emoji"], count, source.id)
            if row:
                try:
                    post = await board.fetch_message(row["star_message_id"])
                    if count < sb["threshold"]:
                        await post.delete()
                        await self.bot.db.execute("DELETE FROM starboard_posts WHERE message_id = ?", message.id)
                    else:
                        await post.edit(content=text)
                except discord.HTTPException:
                    pass
                return
            if count < sb["threshold"]:
                return
            e = discord.Embed(description=message.content[:3500] or None, color=0xF7C948, timestamp=message.created_at)
            e.set_author(name=message.author.display_name, icon_url=message.author.display_avatar.url)
            e.add_field(name="​", value=f"[Naar het bericht]({message.jump_url})")
            image = next((a for a in message.attachments if (a.content_type or "").startswith("image/")), None)
            if image:
                e.set_image(url=image.url)
            try:
                post = await board.send(content=text, embed=e, allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                return
            await self.bot.db.execute(
                "INSERT OR REPLACE INTO starboard_posts (message_id, guild_id, star_message_id) VALUES (?, ?, ?)",
                message.id, guild.id, post.id,
            )

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        await self.reaction_role(payload, True)
        await self.star(payload)

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent):
        await self.reaction_role(payload, False)
        await self.star(payload)

    # ================= sticky message =================
    @commands.group(name="stickymessage", aliases=["sticky", "stick"], invoke_without_command=True)
    async def stickymessage(self, ctx, channel: discord.TextChannel = None, *, text: str = ""):
        """Een bericht dat altijd onderaan het kanaal blijft staan: sticky #kanaal <tekst>. `sticky remove #kanaal` haalt het weg."""
        data = await self.bot.db.get(ctx.guild.id)
        if channel is None:
            lines = [f"<#{cid}>: {s['text'][:80]}" for cid, s in data["sticky"].items()]
            return await ctx.send(embed=embed("\n".join(lines) or "Nog geen sticky messages.", title="Sticky messages"))
        if not text:
            return await ctx.send(embed=err(f"Gebruik: `{ctx.clean_prefix}sticky #kanaal <tekst>`"))
        msg = await channel.send(embed=embed(text[:2000], title="📌 Sticky"))
        data["sticky"][str(channel.id)] = {"text": text[:2000], "last": msg.id}
        await self.bot.db.save(ctx.guild.id, data)
        await ctx.send(embed=ok(f"Sticky message ingesteld in {channel.mention}."))

    @stickymessage.command(name="remove", aliases=["del", "rm", "off"])
    async def sticky_remove(self, ctx, channel: discord.TextChannel):
        """Haal de sticky message uit een kanaal."""
        data = await self.bot.db.get(ctx.guild.id)
        sticky = data["sticky"].pop(str(channel.id), None)
        if sticky is None:
            return await ctx.send(embed=err("Dat kanaal heeft geen sticky message."))
        await self.bot.db.save(ctx.guild.id, data)
        try:
            await channel.get_partial_message(sticky["last"]).delete()
        except discord.HTTPException:
            pass
        await ctx.send(embed=ok(f"Sticky message verwijderd uit {channel.mention}."))

    async def resend_sticky(self, channel: discord.TextChannel):
        """Wacht tot het even stil is en zet de sticky dan opnieuw onderaan."""
        await asyncio.sleep(STICKY_DELAY)
        data = await self.bot.db.get(channel.guild.id)
        sticky = data["sticky"].get(str(channel.id))
        if not sticky:
            return
        try:
            await channel.get_partial_message(sticky["last"]).delete()
        except discord.HTTPException:
            pass
        try:
            msg = await channel.send(embed=embed(sticky["text"], title="📌 Sticky"))
        except discord.HTTPException:
            return
        sticky["last"] = msg.id
        await self.bot.db.save(channel.guild.id, data)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild:
            return
        sticky = (await self.bot.db.get(message.guild.id))["sticky"].get(str(message.channel.id))
        if not sticky or message.id == sticky["last"]:
            return
        if message.author.id == self.bot.user.id and message.embeds and message.embeds[0].title == "📌 Sticky":
            return  # onze eigen sticky
        old = self.sticky_tasks.get(message.channel.id)
        if old and not old.done():
            old.cancel()  # er wordt nog getypt: opnieuw wachten
        self.sticky_tasks[message.channel.id] = asyncio.create_task(self.resend_sticky(message.channel))

    # ================= tellers =================
    @commands.group(name="counter", aliases=["counters"], invoke_without_command=True)
    async def counter(self, ctx, kind: str = None):
        """Een kanaal dat een aantal laat zien: counter members, humans, bots of boosts. `counter remove <soort>` haalt het weg."""
        data = await self.bot.db.get(ctx.guild.id)
        if kind is None:
            lines = [f"<#{cid}>: {k}" for cid, k in data["counters"].items()]
            return await ctx.send(embed=embed("\n".join(lines) or "Nog geen tellers. Maak er een met `counter members`.", title="Tellers"))
        kind = kind.lower()
        if kind not in COUNTER_KINDS:
            return await ctx.send(embed=err("Kies uit: " + ", ".join(f"`{k}`" for k in COUNTER_KINDS)))
        if kind in data["counters"].values():
            return await ctx.send(embed=err(f"Er is al een teller voor `{kind}`."))
        if not ctx.guild.me.guild_permissions.manage_channels:
            return await ctx.send(embed=err("Ik mis de permissie **manage channels**."))
        overwrites = {
            ctx.guild.default_role: discord.PermissionOverwrite(connect=False),
            ctx.guild.me: discord.PermissionOverwrite(connect=True, manage_channels=True),
        }
        channel = await ctx.guild.create_voice_channel(
            f"{COUNTER_KINDS[kind]}: {counter_value(ctx.guild, kind):,}", overwrites=overwrites, position=0, reason="Teller",
        )
        data["counters"][str(channel.id)] = kind
        await self.bot.db.save(ctx.guild.id, data)
        await ctx.send(embed=ok(f"Teller gemaakt: {channel.mention}. Hij werkt zichzelf elke 10 minuten bij."))

    @counter.command(name="remove", aliases=["del", "rm"])
    async def counter_remove(self, ctx, kind: str):
        """Haal een teller weg (het kanaal wordt verwijderd)."""
        data = await self.bot.db.get(ctx.guild.id)
        cid = next((c for c, k in data["counters"].items() if k == kind.lower()), None)
        if cid is None:
            return await ctx.send(embed=err(f"Er is geen teller voor `{kind}`."))
        del data["counters"][cid]
        await self.bot.db.save(ctx.guild.id, data)
        channel = ctx.guild.get_channel(int(cid))
        if channel:
            try:
                await channel.delete(reason="Teller verwijderd")
            except discord.HTTPException:
                pass
        await ctx.send(embed=ok("Teller verwijderd."))

    @tasks.loop(minutes=10)  # Discord staat maar 2 naamswijzigingen per 10 minuten per kanaal toe
    @keep_running
    async def counter_loop(self):
        for guild in self.bot.guilds:
            data = await self.bot.db.get(guild.id)
            for cid, kind in list(data["counters"].items()):
                channel = guild.get_channel(int(cid))
                if not channel:
                    continue
                name = f"{COUNTER_KINDS[kind]}: {counter_value(guild, kind):,}"
                if channel.name != name:
                    try:
                        await channel.edit(name=name, reason="Teller bijwerken")
                    except discord.HTTPException:
                        pass

    @counter_loop.before_loop
    async def before_counter(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(ServerTools(bot))
