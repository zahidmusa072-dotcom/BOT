"""Extra moderatie: tempban, hardban, nuke, lockdown, stripstaff, forcenickname, imute, rmute en history."""
import discord
from discord.ext import commands, tasks

from core import config
from core.utils import embed, err, fmt_duration, has_dangerous_perms, hierarchy_check, now, ok, parse_duration
from core.guard import keep_running

REASON = f"{config.BOT_NAME} moderatie"


class ConfirmView(discord.ui.View):
    """Ja/nee-knoppen voor acties die je niet terug kunt draaien."""

    def __init__(self, author_id: int):
        super().__init__(timeout=30)
        self.author_id = author_id
        self.value: bool | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Alleen degene die het command gaf kan dit bevestigen.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Ja, doe het", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, _):
        self.value = True
        await interaction.response.defer()
        self.stop()

    @discord.ui.button(label="Annuleren", style=discord.ButtonStyle.secondary)
    async def no(self, interaction: discord.Interaction, _):
        self.value = False
        await interaction.response.defer()
        self.stop()


class ModPlus(commands.Cog):
    """Tempban, hardban, nuke, lockdown, stripstaff, forcenickname, image- en reaction-mute, history."""

    def __init__(self, bot):
        self.bot = bot
        self.unbanner.start()

    def cog_unload(self):
        self.unbanner.cancel()

    async def cog_check(self, ctx):
        if not ctx.guild:
            raise commands.NoPrivateMessage()
        return True

    async def log(self, guild, action, target, moderator, reason=None, extra=None):
        mod = self.bot.get_cog("Moderation")
        if mod:
            await mod.modlog(guild, action, target, moderator, reason, extra)

    # ---------------- tempban ----------------
    @commands.command()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def tempban(self, ctx, member: discord.Member, duration: str, *, reason: str = None):
        """Ban iemand voor een bepaalde tijd. Voorbeeld: tempban @user 7d spam"""
        seconds = parse_duration(duration)
        if not seconds:
            return await ctx.send(embed=err("Geef een tijd op, zoals `30m`, `12h` of `7d`."))
        if not await hierarchy_check(ctx, member):
            return
        await member.ban(reason=f"{ctx.author}: {reason or 'geen reden'} (tempban {fmt_duration(seconds)})", delete_message_seconds=0)
        await self.bot.db.execute("INSERT OR REPLACE INTO tempbans (guild_id, user_id, until) VALUES (?, ?, ?)", ctx.guild.id, member.id, now() + seconds)
        await ctx.send(embed=ok(f"**{member}** has been banned for **{fmt_duration(seconds)}**."))
        await self.log(ctx.guild, "Tempban", member, ctx.author, reason, f"Duur: {fmt_duration(seconds)}")

    @tasks.loop(seconds=60)
    @keep_running
    async def unbanner(self):
        rows = await self.bot.db.fetchall("SELECT guild_id, user_id FROM tempbans WHERE until <= ?", now())
        for row in rows:
            await self.bot.db.execute("DELETE FROM tempbans WHERE guild_id = ? AND user_id = ?", row["guild_id"], row["user_id"])
            guild = self.bot.get_guild(row["guild_id"])
            if guild:
                try:
                    await guild.unban(discord.Object(id=row["user_id"]), reason="Tempban verlopen")
                except discord.HTTPException:
                    pass

    @unbanner.before_loop
    async def before_unbanner(self):
        await self.bot.wait_until_ready()

    # ---------------- hardban ----------------
    @commands.command()
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(ban_members=True)
    async def hardban(self, ctx, user: discord.User, *, reason: str = None):
        """Ban iemand permanent: wie hem unbant, ziet hem meteen opnieuw verbannen. Alleen de eigenaar kan dit opheffen."""
        member = ctx.guild.get_member(user.id)
        if member and not await hierarchy_check(ctx, member):
            return
        data = await self.bot.db.get(ctx.guild.id)
        if user.id not in data["hardbans"]:
            data["hardbans"].append(user.id)
            await self.bot.db.save(ctx.guild.id, data)
        await ctx.guild.ban(user, reason=f"{ctx.author}: {reason or 'geen reden'} (hardban)", delete_message_seconds=0)
        await ctx.send(embed=ok(f"**{user}** has been hardbanned."))
        await self.log(ctx.guild, "Hardban", user, ctx.author, reason)

    @commands.command()
    @commands.bot_has_permissions(ban_members=True)
    async def unhardban(self, ctx, user: discord.User):
        """Hef een hardban op. Alleen de server eigenaar."""
        if ctx.author.id != ctx.guild.owner_id:
            return await ctx.send(embed=err("Alleen de server eigenaar kan een hardban opheffen."))
        data = await self.bot.db.get(ctx.guild.id)
        if user.id not in data["hardbans"]:
            return await ctx.send(embed=err(f"**{user}** is niet gehardband."))
        data["hardbans"].remove(user.id)
        await self.bot.db.save(ctx.guild.id, data)
        try:
            await ctx.guild.unban(user, reason=f"Hardban opgeheven door {ctx.author}")
        except discord.HTTPException:
            pass
        await ctx.send(embed=ok(f"**{user}** has been unhardbanned."))
        await self.log(ctx.guild, "Unhardban", user, ctx.author)

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User):
        if user.id in (await self.bot.db.get(guild.id))["hardbans"]:
            try:
                await guild.ban(user, reason="Hardban: opnieuw verbannen na een unban", delete_message_seconds=0)
            except discord.HTTPException:
                pass

    # ---------------- nuke ----------------
    @commands.command()
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def nuke(self, ctx):
        """Maak dit kanaal helemaal leeg: het wordt gekopieerd en het oude wordt verwijderd. Vraagt eerst om bevestiging."""
        view = ConfirmView(ctx.author.id)
        msg = await ctx.send(embed=embed(f"⚠️ Alle berichten in {ctx.channel.mention} verdwijnen voorgoed. Doorgaan?"), view=view)
        await view.wait()
        if not view.value:
            return await msg.edit(embed=embed("Nuke geannuleerd."), view=None)
        position = ctx.channel.position
        new = await ctx.channel.clone(reason=f"Nuke door {ctx.author}")
        await ctx.channel.delete(reason=f"Nuke door {ctx.author}")
        await new.edit(position=position)
        # instellingen die naar het oude kanaal wezen, wijzen nu naar het nieuwe
        data = await self.bot.db.get(ctx.guild.id)
        old = ctx.channel.id

        def swap(obj):
            for k, v in (obj.items() if isinstance(obj, dict) else enumerate(obj)):
                if v == old and (isinstance(obj, list) or "channel" in str(k)):
                    obj[k] = new.id
                elif isinstance(v, (dict, list)):
                    swap(v)
        swap(data)
        await self.bot.db.save(ctx.guild.id, data)
        await new.send(embed=ok(f"Channel has been nuked by **{ctx.author}**."))
        await self.log(ctx.guild, "Nuke", ctx.author, ctx.author, None, f"Kanaal: #{new.name}")

    # ---------------- lockdown ----------------
    async def set_lock(self, ctx, locked: bool, everything: bool) -> int:
        channels = ctx.guild.text_channels if everything else [ctx.channel]
        done = 0
        for ch in channels:
            ow = ch.overwrites_for(ctx.guild.default_role)
            if ow.send_messages is (False if locked else None):
                continue
            ow.send_messages = False if locked else None
            try:
                await ch.set_permissions(ctx.guild.default_role, overwrite=ow, reason=f"Lockdown door {ctx.author}")
                done += 1
            except discord.HTTPException:
                pass
        return done

    @commands.command()
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def lockdown(self, ctx, scope: str = None):
        """Zet dit kanaal op slot, of alle tekstkanalen met `lockdown all`."""
        everything = (scope or "").lower() == "all"
        async with ctx.typing():
            n = await self.set_lock(ctx, True, everything)
        await ctx.send(embed=ok(f"🔒 {'Server' if everything else ctx.channel.mention} has been locked down ({n} kanalen)."))
        await self.log(ctx.guild, "Lockdown", ctx.author, ctx.author, None, "Alle kanalen" if everything else f"#{ctx.channel.name}")

    @commands.command(aliases=["unlockall"])
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def unlockdown(self, ctx, scope: str = None):
        """Haal de lockdown eraf (dit kanaal, of alles met `unlockdown all`)."""
        everything = (scope or "").lower() == "all"
        async with ctx.typing():
            n = await self.set_lock(ctx, False, everything)
        await ctx.send(embed=ok(f"🔓 Lockdown has been lifted ({n} kanalen)."))

    # ---------------- stripstaff ----------------
    @commands.command(aliases=["strip"])
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def stripstaff(self, ctx, member: discord.Member, *, reason: str = None):
        """Haal alle rollen met gevaarlijke rechten (admin, ban, kick, manage …) bij iemand weg."""
        if not await hierarchy_check(ctx, member):
            return
        remove = [r for r in member.roles if not r.is_default() and not r.managed and has_dangerous_perms(r.permissions) and r < ctx.guild.me.top_role]
        if not remove:
            return await ctx.send(embed=err(f"**{member}** heeft geen staff-rollen die ik kan weghalen."))
        await member.remove_roles(*remove, reason=f"{ctx.author}: {reason or 'stripstaff'}")
        await ctx.send(embed=ok(f"**{member}** has been stripped of {len(remove)} staff role(s)."))
        await self.log(ctx.guild, "Stripstaff", member, ctx.author, reason, "Rollen: " + ", ".join(r.name for r in remove))

    # ---------------- forcenickname ----------------
    @commands.command(aliases=["fn", "forcenick"])
    @commands.has_permissions(manage_nicknames=True)
    @commands.bot_has_permissions(manage_nicknames=True)
    async def forcenickname(self, ctx, member: discord.Member, *, nickname: str = None):
        """Dwing een nickname af: verandert hij hem, dan zet de bot hem terug. Zonder naam = opheffen."""
        if not await hierarchy_check(ctx, member):
            return
        data = await self.bot.db.get(ctx.guild.id)
        if not nickname:
            if data["forcenick"].pop(str(member.id), None) is None:
                return await ctx.send(embed=err(f"**{member}** heeft geen afgedwongen nickname."))
            await self.bot.db.save(ctx.guild.id, data)
            return await ctx.send(embed=ok(f"Forced nickname of **{member}** has been removed."))
        data["forcenick"][str(member.id)] = nickname[:32]
        await self.bot.db.save(ctx.guild.id, data)
        await member.edit(nick=nickname[:32], reason=f"Forcenickname door {ctx.author}")
        await ctx.send(embed=ok(f"**{member}** has been forced to the nickname **{nickname[:32]}**."))
        await self.log(ctx.guild, "Forcenickname", member, ctx.author, None, f"Naam: {nickname[:32]}")

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        if before.nick == after.nick:
            return
        forced = (await self.bot.db.get(after.guild.id))["forcenick"].get(str(after.id))
        if forced and after.nick != forced:
            try:
                await after.edit(nick=forced, reason="Afgedwongen nickname")
            except discord.HTTPException:
                pass

    # ---------------- image mute / reaction mute ----------------
    async def mute_role(self, guild: discord.Guild, key: str, name: str, overwrite: discord.PermissionOverwrite) -> discord.Role:
        data = await self.bot.db.get(guild.id)
        role = guild.get_role(data[key] or 0) or discord.utils.get(guild.roles, name=name)
        if role is None:
            role = await guild.create_role(name=name, reason=REASON)
            for ch in guild.channels:
                if not isinstance(ch, discord.CategoryChannel) and ch.category and ch.permissions_synced:
                    continue
                try:
                    await ch.set_permissions(role, overwrite=overwrite, reason=REASON)
                except discord.HTTPException:
                    pass
        if data[key] != role.id:
            await self.bot.db.update(guild.id, **{key: role.id})
        return role

    async def toggle_mute(self, ctx, member, key, name, overwrite, on: bool, done: str, undone: str, action: str, reason):
        if not await hierarchy_check(ctx, member):
            return
        async with ctx.typing():
            role = await self.mute_role(ctx.guild, key, name, overwrite)
        if on:
            await member.add_roles(role, reason=f"{ctx.author}: {reason or 'geen reden'}")
        else:
            await member.remove_roles(role, reason=f"{ctx.author}")
        await ctx.send(embed=ok(f"**{member}** {done if on else undone}."))
        await self.log(ctx.guild, action if on else f"Un{action.lower()}", member, ctx.author, reason)

    IMG = discord.PermissionOverwrite(attach_files=False, embed_links=False)
    REACT = discord.PermissionOverwrite(add_reactions=False, use_external_emojis=False)

    @commands.command(aliases=["imagemute"])
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def imute(self, ctx, member: discord.Member, *, reason: str = None):
        """Iemand mag geen afbeeldingen, bestanden en link-previews meer sturen."""
        await self.toggle_mute(ctx, member, "imute_role", "Image Muted", self.IMG, True, "has been image muted", "", "Imute", reason)

    @commands.command(aliases=["imageunmute"])
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def iunmute(self, ctx, member: discord.Member):
        """Hef de image mute op."""
        await self.toggle_mute(ctx, member, "imute_role", "Image Muted", self.IMG, False, "", "has been image unmuted", "Imute", None)

    @commands.command(aliases=["reactionmute"])
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def rmute(self, ctx, member: discord.Member, *, reason: str = None):
        """Iemand mag geen reacties meer plaatsen."""
        await self.toggle_mute(ctx, member, "rmute_role", "Reaction Muted", self.REACT, True, "has been reaction muted", "", "Rmute", reason)

    @commands.command(aliases=["reactionunmute"])
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def runmute(self, ctx, member: discord.Member):
        """Hef de reaction mute op."""
        await self.toggle_mute(ctx, member, "rmute_role", "Reaction Muted", self.REACT, False, "", "has been reaction unmuted", "Rmute", None)

    # ---------------- history ----------------
    @commands.command(aliases=["cases", "modhistory"])
    @commands.has_permissions(moderate_members=True)
    async def history(self, ctx, user: discord.User):
        """Alles wat staff bij iemand heeft gedaan (bans, mutes, warns, jail …), nieuwste eerst."""
        rows = await self.bot.db.fetchall(
            "SELECT id, action, reason, mod_id, created_at FROM cases WHERE guild_id = ? AND user_id = ? ORDER BY id DESC LIMIT 15",
            ctx.guild.id, user.id,
        )
        if not rows:
            return await ctx.send(embed=embed(f"**{user}** heeft een schone lei."))
        lines = [f"`#{r['id']}` **{r['action']}** · <t:{r['created_at']}:R> door <@{r['mod_id']}>" + (f"\n> {r['reason'][:120]}" if r["reason"] else "") for r in rows]
        await ctx.send(embed=embed("\n".join(lines)[:4000], title=f"History van {user}"), allowed_mentions=discord.AllowedMentions.none())


async def setup(bot):
    await bot.add_cog(ModPlus(bot))
