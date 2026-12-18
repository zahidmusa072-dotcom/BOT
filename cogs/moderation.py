import json
import time
from datetime import timedelta

import discord
from discord.ext import commands, tasks

from core.confirm import confirm
from core.utils import can_act_on, embed, err, fmt_duration, hierarchy_check, now, ok, parse_duration
from core.guard import keep_running




class Moderation(commands.Cog):
    """Moderatie commands (bleed-stijl)."""

    def __init__(self, bot):
        self.bot = bot
        self.snipes: dict[int, list[dict]] = {}
        self.editsnipes: dict[int, list[dict]] = {}
        self.unmuter.start()

    def cog_unload(self):
        self.unmuter.cancel()

    # commands die via de bot een actie doen die onder de rol limieten valt
    LIMITED = {"ban": "ban", "softban": "ban", "kick": "kick", "timeout": "timeout", "role": "role_give",
               "mute": "timeout"}

    async def cog_check(self, ctx):
        """Rol limieten gelden ook als iemand de bot gebruikt (anders ziet de audit log alleen de bot)."""
        return await self.check_limit(ctx, self.LIMITED.get(ctx.command.qualified_name)
                                      or self.LIMITED.get(ctx.command.root_parent.name if ctx.command.root_parent else ""))

    async def check_limit(self, ctx, key: str | None) -> bool:
        if not key or not ctx.guild or ctx.author.id == ctx.guild.owner_id:
            return True
        an = self.bot.get_cog("AntiNuke")
        if not an:
            return True
        data = await self.bot.db.get(ctx.guild.id)
        if ctx.author.id in data["antinuke"]["whitelist"]:
            return True
        an.history[(ctx.guild.id, ctx.author.id, key)].append(time.time())
        reason = an.role_limit_violation(ctx.author, key, data)
        if reason:
            raise commands.CheckFailure(f"Niet toegestaan: {reason}.")
        return True

    async def modlog(self, guild: discord.Guild, action: str, target, moderator, reason: str = None, extra: str = None):
        if hasattr(target, "id"):
            await self.bot.db.execute(
                "INSERT INTO cases (guild_id, user_id, mod_id, action, reason, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                guild.id, target.id, getattr(moderator, "id", 0), action, reason or "", now(),
            )
        s = await self.bot.db.get(guild.id)
        channel = guild.get_channel(s["modlog_channel"]) if s["modlog_channel"] else None
        if not channel:
            return
        e = embed(title=f"🔨 {action}")
        e.add_field(name="Gebruiker", value=f"{target} (`{target.id}`)" if hasattr(target, "id") else str(target))
        e.add_field(name="Moderator", value=f"{moderator} (`{moderator.id}`)")
        e.add_field(name="Reden", value=(reason or "Geen reden opgegeven")[:1024], inline=False)
        if extra:
            e.add_field(name="Info", value=extra[:1024], inline=False)
        e.timestamp = discord.utils.utcnow()
        try:
            await channel.send(embed=e)
        except discord.HTTPException:
            pass

    async def ask(self, ctx, text: str, *, delete: bool = False) -> bool:
        """Bevestiging (10 sec) voor zware acties, tenzij uitgezet met ,modconfirm off."""
        if not (await self.bot.db.get(ctx.guild.id)).get("mod_confirm", True):
            return True
        return await confirm(ctx, text, 10, delete=delete)

    @staticmethod
    def _reason(reason: str | None) -> str:
        return f"\nReden: {reason[:300]}" if reason else ""

    @commands.command(aliases=["modconfirmation"])
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def modconfirm(self, ctx, state: str = None):
        """Bevestiging voor ban/softban/kick/purge aan of uit: ,modconfirm on|off"""
        if state is None:
            cur = (await self.bot.db.get(ctx.guild.id)).get("mod_confirm", True)
            return await ctx.send(embed=embed(
                f"Bevestiging voor ban/softban/kick/purge staat **{'aan' if cur else 'uit'}**.\n"
                f"Wijzig met `{ctx.clean_prefix}modconfirm on|off`."
            ))
        value = {"on": True, "aan": True, "off": False, "uit": False}.get(state.lower())
        if value is None:
            return await ctx.send(embed=err(f"Gebruik `{ctx.clean_prefix}modconfirm on` of `{ctx.clean_prefix}modconfirm off`."))
        await self.bot.db.update(ctx.guild.id, mod_confirm=value)
        await ctx.send(embed=ok(f"Bevestiging voor moderatie-acties staat nu **{'aan' if value else 'uit'}**."))

    async def dm(self, user: discord.abc.User, guild: discord.Guild, action: str, reason: str | None):
        try:
            await user.send(embed=embed(f"Je bent **{action}** in **{guild.name}**.\nReden: {reason or 'Geen reden'}"))
        except discord.HTTPException:
            pass

    # ---------------- ban / kick ----------------
    @commands.command(aliases=["b"])
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def ban(self, ctx, user: discord.User, *, reason: str = None):
        """Ban een gebruiker (ook als die niet in de server is)."""
        member = ctx.guild.get_member(user.id)
        if member and not await hierarchy_check(ctx, member):
            return
        if not await self.ask(ctx, f"Weet je zeker dat je **{user}** (`{user.id}`) wilt **verbannen**?{self._reason(reason)}"):
            return
        await self.dm(user, ctx.guild, "verbannen", reason)
        await ctx.guild.ban(user, reason=f"{ctx.author}: {reason or 'geen reden'}", delete_message_seconds=0)
        await ctx.send(embed=ok(f"**{user}** has been banned."))
        await self.modlog(ctx.guild, "Ban", user, ctx.author, reason)

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def unban(self, ctx, user: discord.User, *, reason: str = None):
        """Unban een gebruiker."""
        try:
            await ctx.guild.unban(user, reason=f"{ctx.author}: {reason or 'geen reden'}")
        except discord.NotFound:
            return await ctx.send(embed=err("Deze gebruiker is niet verbannen."))
        await ctx.send(embed=ok(f"**{user}** has been unbanned."))
        await self.modlog(ctx.guild, "Unban", user, ctx.author, reason)

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def softban(self, ctx, member: discord.Member, *, reason: str = None):
        """Ban + direct unban om berichten te verwijderen."""
        if not await hierarchy_check(ctx, member):
            return
        if not await self.ask(ctx, f"Weet je zeker dat je **{member}** wilt **softbannen**? Hun berichten van de afgelopen 7 dagen worden verwijderd.{self._reason(reason)}"):
            return
        await ctx.guild.ban(member, reason=f"softban door {ctx.author}", delete_message_seconds=7 * 86400)
        await ctx.guild.unban(member, reason="softban")
        await ctx.send(embed=ok(f"**{member}** is gesoftbanned."))
        await self.modlog(ctx.guild, "Softban", member, ctx.author, reason)

    @commands.command(aliases=["k"])
    @commands.guild_only()
    @commands.has_permissions(kick_members=True)
    @commands.bot_has_permissions(kick_members=True)
    async def kick(self, ctx, member: discord.Member, *, reason: str = None):
        """Kick een lid."""
        if not await hierarchy_check(ctx, member):
            return
        if not await self.ask(ctx, f"Weet je zeker dat je **{member}** wilt **kicken**?{self._reason(reason)}"):
            return
        await self.dm(member, ctx.guild, "gekickt", reason)
        await member.kick(reason=f"{ctx.author}: {reason or 'geen reden'}")
        await ctx.send(embed=ok(f"**{member}** is gekickt."))
        await self.modlog(ctx.guild, "Kick", member, ctx.author, reason)

    # ---------------- timeout ----------------
    @commands.command(aliases=["to", "tm"])
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def timeout(self, ctx, member: discord.Member, duration: str = "10m", *, reason: str = None):
        """Geef iemand een timeout. Voorbeeld: .timeout @user 1h spam"""
        seconds = parse_duration(duration)
        if seconds is None:
            reason = f"{duration} {reason or ''}".strip()
            seconds = 600
        if seconds <= 0:
            return await ctx.send(embed=err("De duur moet langer dan 0 seconden zijn."))
        if seconds > 28 * 86400:
            return await ctx.send(embed=err("Maximaal 28 dagen."))
        if not await hierarchy_check(ctx, member):
            return
        await member.timeout(timedelta(seconds=seconds), reason=f"{ctx.author}: {reason or 'geen reden'}")
        await ctx.send(embed=ok(f"**{member}** heeft een timeout van **{fmt_duration(seconds)}**."))
        await self.modlog(ctx.guild, "Timeout", member, ctx.author, reason, f"Duur: {fmt_duration(seconds)}")

    @commands.command(aliases=["uto", "untm"])
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def untimeout(self, ctx, member: discord.Member, *, reason: str = None):
        """Haal een timeout weg."""
        if not await hierarchy_check(ctx, member):
            return
        await member.timeout(None, reason=f"{ctx.author}: {reason or 'geen reden'}")
        await ctx.send(embed=ok(f"Timeout van **{member}** is verwijderd."))
        await self.modlog(ctx.guild, "Untimeout", member, ctx.author, reason)

    # ---------------- mute (met de Muted rol van .setup mute) ----------------
    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def mute(self, ctx, member: discord.Member, duration: str = None, *, reason: str = None):
        """Mute iemand met de Muted rol. Voorbeeld: .mute @user 1h spam (zonder tijd = tot .unmute)"""
        s = await self.bot.db.get(ctx.guild.id)
        role = ctx.guild.get_role(s["mute_role"] or 0)
        if not role:
            return await ctx.send(embed=err(f"Mute is niet ingesteld. Gebruik `{ctx.clean_prefix}setup mute`."))
        seconds = parse_duration(duration) if duration else None
        if duration and seconds is None:
            reason = f"{duration} {reason or ''}".strip()
        if not await hierarchy_check(ctx, member):
            return
        await member.add_roles(role, reason=f"{ctx.author}: {reason or 'geen reden'}")
        until = now() + seconds if seconds else 0
        await self.bot.db.execute(
            "INSERT OR REPLACE INTO mutes (guild_id, user_id, until) VALUES (?, ?, ?)", ctx.guild.id, member.id, until
        )
        how = f"voor **{fmt_duration(seconds)}**" if seconds else "tot iemand hem unmute"
        await ctx.send(embed=ok(f"**{member}** is gemute {how}."))
        await self.modlog(ctx.guild, "Mute", member, ctx.author, reason, f"Duur: {fmt_duration(seconds)}" if seconds else "Duur: onbeperkt")

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def unmute(self, ctx, member: discord.Member, *, reason: str = None):
        """Haal de Muted rol weg (en een eventuele timeout)."""
        s = await self.bot.db.get(ctx.guild.id)
        role = ctx.guild.get_role(s["mute_role"] or 0)
        if role and role in member.roles:
            await member.remove_roles(role, reason=f"{ctx.author}: {reason or 'geen reden'}")
        if member.is_timed_out():
            await member.timeout(None, reason=f"{ctx.author}: {reason or 'geen reden'}")
        await self.bot.db.execute("DELETE FROM mutes WHERE guild_id = ? AND user_id = ?", ctx.guild.id, member.id)
        await ctx.send(embed=ok(f"**{member}** is niet meer gemute."))
        await self.modlog(ctx.guild, "Unmute", member, ctx.author, reason)

    @tasks.loop(seconds=30)
    @keep_running
    async def unmuter(self):
        rows = await self.bot.db.fetchall("SELECT guild_id, user_id FROM mutes WHERE until > 0 AND until <= ?", now())
        for row in rows:
            guild = self.bot.get_guild(row["guild_id"])
            await self.bot.db.execute("DELETE FROM mutes WHERE guild_id = ? AND user_id = ?", row["guild_id"], row["user_id"])
            if not guild:
                continue
            s = await self.bot.db.get(guild.id)
            role = guild.get_role(s["mute_role"] or 0)
            member = guild.get_member(row["user_id"])
            if role and member and role in member.roles:
                try:
                    await member.remove_roles(role, reason="Mute verlopen")
                except discord.HTTPException:
                    pass

    @unmuter.before_loop
    async def before_unmuter(self):
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        """Wie gemute de server verlaat en terugkomt, blijft gemute."""
        row = await self.bot.db.fetchone("SELECT until FROM mutes WHERE guild_id = ? AND user_id = ?", member.guild.id, member.id)
        if not row or (row["until"] and row["until"] <= now()):
            return
        s = await self.bot.db.get(member.guild.id)
        role = member.guild.get_role(s["mute_role"] or 0)
        if role:
            try:
                await member.add_roles(role, reason="Was nog gemute")
            except discord.HTTPException:
                pass

    @commands.Cog.listener("on_member_join")
    async def rejail_on_join(self, member: discord.Member):
        """Jail ontwijken door te leaven werkt niet: de jail-rol komt terug."""
        if not await self.bot.db.fetchone("SELECT 1 FROM jailed WHERE guild_id=? AND user_id=?", member.guild.id, member.id):
            return
        role = member.guild.get_role((await self.bot.db.get(member.guild.id))["jail_role"] or 0)
        if role and role < member.guild.me.top_role:
            try:
                await member.add_roles(role, reason="Was nog gejaild")
            except discord.HTTPException:
                pass

    # ---------------- warnings ----------------
    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def warn(self, ctx, member: discord.Member, *, reason: str = None):
        """Geef een waarschuwing."""
        if not await hierarchy_check(ctx, member):
            return
        await self.bot.db.execute(
            "INSERT INTO warnings (guild_id, user_id, mod_id, reason, created_at) VALUES (?,?,?,?,?)",
            ctx.guild.id, member.id, ctx.author.id, reason, now(),
        )
        row = await self.bot.db.fetchone(
            "SELECT COUNT(*) c FROM warnings WHERE guild_id=? AND user_id=?", ctx.guild.id, member.id
        )
        await self.dm(member, ctx.guild, "gewaarschuwd", reason)
        await ctx.send(embed=ok(f"**{member}** is gewaarschuwd. (totaal: {row['c']})"))
        await self.modlog(ctx.guild, "Warn", member, ctx.author, reason, f"Totaal warns: {row['c']}")

    @commands.command(aliases=["warns"])
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def warnings(self, ctx, member: discord.Member):
        """Bekijk de warnings van iemand."""
        rows = await self.bot.db.fetchall(
            "SELECT * FROM warnings WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT 15", ctx.guild.id, member.id
        )
        if not rows:
            return await ctx.send(embed=embed(f"**{member}** heeft geen warnings."))
        lines = [
            f"`#{r['id']}` <t:{r['created_at']}:d> door <@{r['mod_id']}> — {(r['reason'] or 'geen reden')[:200]}" for r in rows
        ]
        await ctx.send(embed=embed("\n".join(lines)[:4096], title=f"Warnings van {member}"))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def delwarn(self, ctx, warn_id: int):
        """Verwijder één warning via ID."""
        cur = await self.bot.db.execute("DELETE FROM warnings WHERE id=? AND guild_id=?", warn_id, ctx.guild.id)
        if cur.rowcount:
            await ctx.send(embed=ok(f"Warning `#{warn_id}` verwijderd."))
        else:
            await ctx.send(embed=err("Warning niet gevonden."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    async def clearwarns(self, ctx, member: discord.Member):
        """Verwijder alle warnings van iemand."""
        await self.bot.db.execute("DELETE FROM warnings WHERE guild_id=? AND user_id=?", ctx.guild.id, member.id)
        await ctx.send(embed=ok(f"Alle warnings van **{member}** zijn verwijderd."))

    # ---------------- purge ----------------
    @commands.group(aliases=["clear", "c"], invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True)
    async def purge(self, ctx, amount: int = 10, member: discord.Member = None):
        """Verwijder berichten. .purge 50 [@user]"""
        amount = max(1, min(amount, 1000))
        what = f"de laatste **{amount}** berichten van **{member}**" if member else f"de laatste **{amount}** berichten (behalve gepinde)"
        check = (lambda m: m.author.id == member.id) if member else (lambda m: not m.pinned)
        await self._purge(ctx, amount, check, what, "berichten")

    async def _purge(self, ctx, amount: int, check, what: str, noun: str):
        """Bevestig, verwijder prompt + command bericht en purge alleen berichten van vóór het command.

        Zo telt de bevestigingsprompt (of iets dat tijdens het wachten gestuurd wordt) niet mee in het aantal.
        """
        if not await self.ask(ctx, f"Weet je zeker dat je {what} in {ctx.channel.mention} wilt verwijderen?", delete=True):
            return
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass
        deleted = await ctx.channel.purge(limit=amount, check=check, before=ctx.message)
        await ctx.send(embed=ok(f"{len(deleted)} {noun} verwijderd."), delete_after=4)

    @purge.command(name="bots")
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True)
    async def purge_bots(self, ctx, amount: int = 50):
        """Verwijder berichten van bots."""
        amount = max(1, min(amount, 1000))
        await self._purge(ctx, amount, lambda m: m.author.bot, f"bot-berichten uit de laatste **{amount}** berichten", "bot-berichten")

    @purge.command(name="contains")
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True)
    async def purge_contains(self, ctx, amount: int, *, text: str):
        """Verwijder berichten die bepaalde tekst bevatten."""
        amount = max(1, min(amount, 1000))
        needle = text.lower()
        await self._purge(
            ctx, amount, lambda m: needle in m.content.lower(),
            f"berichten met \"{discord.utils.escape_markdown(text[:100])}\" uit de laatste **{amount}** berichten", "berichten",
        )

    # ---------------- channels ----------------
    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    async def lock(self, ctx, channel: discord.TextChannel = None, *, reason: str = None):
        """Lock een kanaal (niemand kan typen)."""
        channel = channel or ctx.channel
        ow = channel.overwrites_for(ctx.guild.default_role)
        ow.send_messages = False
        await channel.set_permissions(ctx.guild.default_role, overwrite=ow, reason=f"lock door {ctx.author}")
        await ctx.send(embed=ok(f"🔒 {channel.mention} is gelocked."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    async def unlock(self, ctx, channel: discord.TextChannel = None):
        """Unlock een kanaal."""
        channel = channel or ctx.channel
        ow = channel.overwrites_for(ctx.guild.default_role)
        ow.send_messages = None
        await channel.set_permissions(ctx.guild.default_role, overwrite=ow, reason=f"unlock door {ctx.author}")
        await ctx.send(embed=ok(f"🔓 {channel.mention} is unlocked."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    async def hide(self, ctx, channel: discord.TextChannel = None):
        """Verberg een kanaal voor @everyone."""
        channel = channel or ctx.channel
        ow = channel.overwrites_for(ctx.guild.default_role)
        ow.view_channel = False
        await channel.set_permissions(ctx.guild.default_role, overwrite=ow)
        await ctx.send(embed=ok(f"{channel.mention} is verborgen."))

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    async def unhide(self, ctx, channel: discord.TextChannel = None):
        """Maak een kanaal weer zichtbaar."""
        channel = channel or ctx.channel
        ow = channel.overwrites_for(ctx.guild.default_role)
        ow.view_channel = None
        await channel.set_permissions(ctx.guild.default_role, overwrite=ow)
        await ctx.send(embed=ok(f"{channel.mention} is weer zichtbaar."))

    @commands.command(aliases=["sm"])
    @commands.guild_only()
    @commands.has_permissions(manage_channels=True)
    async def slowmode(self, ctx, duration: str = "0s"):
        """Zet slowmode. .slowmode 5s (0 = uit)"""
        seconds = parse_duration(duration) if not duration.isdigit() else int(duration)
        if seconds is None or seconds > 21600:
            return await ctx.send(embed=err("Ongeldige duur (max 6u)."))
        await ctx.channel.edit(slowmode_delay=seconds)
        await ctx.send(embed=ok(f"Slowmode: **{fmt_duration(seconds) if seconds else 'uit'}**"))

    # ---------------- members ----------------
    @commands.command(aliases=["nickname"])
    @commands.guild_only()
    @commands.has_permissions(manage_nicknames=True)
    async def nick(self, ctx, member: discord.Member, *, nickname: str = None):
        """Wijzig iemands nickname (leeg = reset)."""
        if member != ctx.author and not await hierarchy_check(ctx, member):
            return
        await member.edit(nick=nickname)
        await ctx.send(embed=ok(f"Nickname van **{member}** {'gewijzigd naar ' + nickname if nickname else 'gereset'}."))

    @commands.command(aliases=["r"])
    @commands.guild_only()
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def role(self, ctx, member: discord.Member, *, role: discord.Role):
        """Geef of verwijder een rol (toggle)."""
        if role.is_default() or role.managed:
            return await ctx.send(embed=err("Deze rol kan niet handmatig gegeven of verwijderd worden."))
        if role >= ctx.guild.me.top_role:
            return await ctx.send(embed=err("Die rol staat boven mijn hoogste rol."))
        if role >= ctx.author.top_role and ctx.author.id != ctx.guild.owner_id:
            return await ctx.send(embed=err("Die rol staat boven jouw hoogste rol."))
        if role in member.roles:
            if member.id != ctx.author.id and not can_act_on(ctx.author, member):
                return await ctx.send(embed=err("Je kunt geen rollen afnemen van iemand met een gelijke of hogere rol."))
            await member.remove_roles(role, reason=f"door {ctx.author}")
            await ctx.send(embed=ok(f"{role.mention} verwijderd van **{member}**."))
        else:
            await member.add_roles(role, reason=f"door {ctx.author}")
            await ctx.send(embed=ok(f"{role.mention} gegeven aan **{member}**."))

    # ---------------- jail ----------------
    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def jail(self, ctx, member: discord.Member, *, reason: str = None):
        """Zet iemand in de jail (rollen worden opgeslagen)."""
        s = await self.bot.db.get(ctx.guild.id)
        role = ctx.guild.get_role(s["jail_role"] or 0)
        if not role:
            return await ctx.send(embed=err(f"Jail is niet ingesteld. Gebruik `{ctx.clean_prefix}setup jail`."))
        if role in member.roles:
            return await ctx.send(embed=err(f"**{member}** zit al in de jail."))
        if not await hierarchy_check(ctx, member):
            return
        keep = [r for r in member.roles if not r.is_default() and (r.managed or r.is_premium_subscriber())]
        removed = [r.id for r in member.roles if not r.is_default() and r not in keep]
        await self.bot.db.execute(
            "INSERT OR REPLACE INTO jailed (guild_id, user_id, roles) VALUES (?,?,?)",
            ctx.guild.id, member.id, json.dumps(removed),
        )
        await member.edit(roles=keep + [role], reason=f"jail door {ctx.author}")
        await ctx.send(embed=ok(f"**{member}** has been jailed."))
        await self.modlog(ctx.guild, "Jail", member, ctx.author, reason)

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def unjail(self, ctx, member: discord.Member):
        """Haal iemand uit de jail en geef de rollen terug."""
        row = await self.bot.db.fetchone("SELECT roles FROM jailed WHERE guild_id=? AND user_id=?", ctx.guild.id, member.id)
        s = await self.bot.db.get(ctx.guild.id)
        jail_role = ctx.guild.get_role(s["jail_role"] or 0)
        roles = [r for r in member.roles if r != jail_role and not r.is_default()]
        if row:
            for rid in json.loads(row["roles"]):
                r = ctx.guild.get_role(rid)
                if r and r < ctx.guild.me.top_role and r not in roles:
                    roles.append(r)
        await member.edit(roles=roles, reason=f"unjail door {ctx.author}")
        await self.bot.db.execute("DELETE FROM jailed WHERE guild_id=? AND user_id=?", ctx.guild.id, member.id)
        await ctx.send(embed=ok(f"**{member}** has been unjailed."))
        await self.modlog(ctx.guild, "Unjail", member, ctx.author)

    # ---------------- snipe ----------------
    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        lst = self.snipes.setdefault(message.channel.id, [])
        lst.insert(0, {
            "author": message.author, "content": message.content,
            "attachments": [a.proxy_url for a in message.attachments], "at": message.created_at,
        })
        del lst[10:]

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if before.author.bot or not before.guild or before.content == after.content:
            return
        lst = self.editsnipes.setdefault(before.channel.id, [])
        lst.insert(0, {"author": before.author, "before": before.content, "after": after.content, "at": before.created_at})
        del lst[10:]

    @commands.command(aliases=["s"])
    @commands.guild_only()
    async def snipe(self, ctx, index: int = 1):
        """Toon het laatst verwijderde bericht."""
        lst = self.snipes.get(ctx.channel.id, [])
        if not lst or index < 1 or index > len(lst):
            return await ctx.send(embed=err("Niets om te snipen."))
        d = lst[index - 1]
        e = embed(d["content"] or "*geen tekst*")
        e.set_author(name=str(d["author"]), icon_url=d["author"].display_avatar.url)
        if d["attachments"]:
            e.set_image(url=d["attachments"][0])
        e.set_footer(text=f"{index}/{len(lst)}")
        e.timestamp = d["at"]
        await ctx.send(embed=e)

    @commands.command(aliases=["es"])
    @commands.guild_only()
    async def editsnipe(self, ctx, index: int = 1):
        """Toon het laatst bewerkte bericht."""
        lst = self.editsnipes.get(ctx.channel.id, [])
        if not lst or index < 1 or index > len(lst):
            return await ctx.send(embed=err("Niets om te snipen."))
        d = lst[index - 1]
        e = embed()
        e.add_field(name="Voor", value=d["before"][:1024] or "-", inline=False)
        e.add_field(name="Na", value=d["after"][:1024] or "-", inline=False)
        e.set_author(name=str(d["author"]), icon_url=d["author"].display_avatar.url)
        await ctx.send(embed=e)

    @commands.command(aliases=["cs"])
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    async def clearsnipe(self, ctx):
        """Wis de snipe-geschiedenis van dit kanaal."""
        self.snipes.pop(ctx.channel.id, None)
        self.editsnipes.pop(ctx.channel.id, None)
        await ctx.message.add_reaction("✅")


async def setup(bot):
    await bot.add_cog(Moderation(bot))
