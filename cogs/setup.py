"""Makkelijke setup: één paneel met knoppen, plus .setup logs, .setup mute, .setup jail, .setup autorole en .setup template.

Setup maakt alleen dingen aan die nog niet bestaan (op naam) en verwijdert nooit iets.
"""
import asyncio

import discord
from discord.ext import commands

from core import config
from core.utils import embed

C_LIME = 0xC6F36B
C_OK = 0x248046
C_RED = 0xE5484D
REASON = f"{config.BOT_NAME} setup"

LOG_CATEGORY = f"{config.BOT_NAME} logs"
OLD_LOG_CATEGORIES = ("Sensa logs",)  # bestaande servers: die categorie blijft gewoon gebruikt
LOG_CHANNELS = {"mod": "mod-logs", "message": "message-logs", "member": "member-logs", "ticket": "ticket-logs"}
MUTE_ROLE = "Muted"
HIDE_WORDS = ("senora", "señora")  # kanalen die de Manager rol standaard niet ziet

# Server template: (categorie, [(kanaal, soort, alleen-lezen)], alleen staff)
TEMPLATE = [
    ("Info", [("welcome", "text", True), ("rules", "text", True), ("announcements", "text", True)], False),
    ("Chat", [("general", "text", False), ("media", "text", False), ("commands", "text", False)], False),
    ("Casino", [("casino", "text", False)], False),
    ("Voice", [("General", "voice", False), ("Gaming", "voice", False)], False),
    ("Staff", [("staff-chat", "text", False)], True),
]
STAFF_PERMS = discord.Permissions(
    manage_messages=True, kick_members=True, moderate_members=True, manage_nicknames=True,
    view_audit_log=True, mute_members=True, move_members=True, deafen_members=True,
)


def _find(items, name: str):
    name = name.lower()
    return discord.utils.find(lambda x: x.name.lower() == name, items)


class Setup(commands.Cog):
    """Setup in één keer: logs, mute, jail en een complete server template."""

    def __init__(self, bot):
        self.bot = bot
        self._tasks: set[asyncio.Task] = set()

    # ================= de echte setup-stappen =================
    async def setup_logs(self, guild: discord.Guild) -> str:
        data = await self.bot.db.get(guild.id)
        made = []
        staff = _find(guild.roles, "Staff")
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, embed_links=True, attach_files=True),
        }
        if staff:
            overwrites[staff] = discord.PermissionOverwrite(view_channel=True, send_messages=False)
        category = _find(guild.categories, LOG_CATEGORY) or next(
            (c for n in OLD_LOG_CATEGORIES if (c := _find(guild.categories, n))), None
        )
        if not category:
            category = await guild.create_category(LOG_CATEGORY, overwrites=overwrites, reason=REASON)
            made.append(f"categorie **{LOG_CATEGORY}**")
        channels = {}
        for key, name in LOG_CHANNELS.items():
            ch = _find(category.text_channels, name)
            if not ch:
                ch = await guild.create_text_channel(name, category=category, reason=REASON)
                made.append(f"#{name}")
            channels[key] = ch

        data["modlog_channel"] = channels["mod"].id
        data["logs"]["message"] = channels["message"].id
        data["logs"]["member"] = channels["member"].id
        for section, key in (("antinuke", "mod"), ("staff", "mod"), ("tickets", "ticket"), ("verify", "member")):
            if not data[section].get("log_channel"):
                data[section]["log_channel"] = channels[key].id
        await self.bot.db.save(guild.id, data)
        mentions = " ".join(ch.mention for ch in channels.values())
        return f"**Logs** klaar: {mentions}" + (f"\n-# Nieuw: {', '.join(made)}" if made else "\n-# Alles bestond al, instellingen bijgewerkt.")

    async def setup_mute(self, guild: discord.Guild) -> str:
        data = await self.bot.db.get(guild.id)
        role = guild.get_role(data["mute_role"] or 0) or _find(guild.roles, MUTE_ROLE)
        new = role is None
        if new:
            role = await guild.create_role(name=MUTE_ROLE, colour=discord.Colour(0x5A5D66), reason=REASON)
            try:  # zo hoog mogelijk onder de bot, zodat de rol voorrang krijgt
                await role.edit(position=max(1, guild.me.top_role.position - 1), reason=REASON)
            except discord.HTTPException:
                pass
        done = 0
        for ch in guild.channels:
            if not isinstance(ch, discord.CategoryChannel) and ch.category and ch.permissions_synced:
                continue  # neemt de rechten van de categorie over
            try:
                await ch.set_permissions(role, overwrite=self.mute_overwrite(), reason=REASON)
                done += 1
            except discord.HTTPException:
                pass
        await self.bot.db.update(guild.id, mute_role=role.id)
        return f"**Mute** klaar: {role.mention} op {done} categorieën/kanalen." + ("" if new else "\n-# De rol bestond al, rechten bijgewerkt.")

    @staticmethod
    def mute_overwrite() -> discord.PermissionOverwrite:
        return discord.PermissionOverwrite(
            send_messages=False, add_reactions=False, speak=False, stream=False,
            create_public_threads=False, create_private_threads=False, send_messages_in_threads=False,
        )

    async def setup_jail(self, guild: discord.Guild) -> str:
        data = await self.bot.db.get(guild.id)
        role = guild.get_role(data["jail_role"] or 0) or _find(guild.roles, "jailed")
        if not role:
            role = await guild.create_role(name="jailed", reason=REASON)
        for ch in guild.channels:
            if not isinstance(ch, discord.CategoryChannel) and ch.category and ch.permissions_synced:
                continue
            if ch.id == data["jail_channel"]:
                continue
            try:
                await ch.set_permissions(role, view_channel=False, reason=REASON)
            except discord.HTTPException:
                pass
        channel = guild.get_channel(data["jail_channel"] or 0) or _find(guild.text_channels, "jail")
        if not channel:
            channel = await guild.create_text_channel(
                "jail",
                overwrites={
                    guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    role: discord.PermissionOverwrite(view_channel=True, send_messages=True),
                    guild.me: discord.PermissionOverwrite(view_channel=True),
                },
                reason=REASON,
            )
        await self.bot.db.update(guild.id, jail_role=role.id, jail_channel=channel.id)
        return f"**Jail** klaar: {role.mention} en {channel.mention}"

    async def setup_autorole(self, guild: discord.Guild) -> str:
        """Zet autorole aan met de @Member rol (maakt hem aan als hij nog niet bestaat)
        en geeft hem ook aan de leden die er al zijn."""
        data = await self.bot.db.get(guild.id)
        role = _find(guild.roles, "Member")
        new = role is None
        if new:
            role = await guild.create_role(name="Member", reason=REASON)
        if role >= guild.me.top_role:
            return f"❌ **Autorole**: {role.mention} staat boven mijn rol. Zet mijn rol hoger en probeer opnieuw."
        if role.id not in data["autoroles"]:
            data["autoroles"].append(role.id)
            await self.bot.db.save(guild.id, data)
        missing = [m for m in guild.members if not m.bot and role not in m.roles]
        if missing:  # op de achtergrond, dan blijft het paneel snel
            task = asyncio.create_task(self._give_role(missing, role))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        return (
            f"**Autorole** aan: nieuwe leden krijgen meteen {role.mention}."
            + (f"\n-# {len(missing)} leden die er al zijn krijgen hem nu ook (op de achtergrond)." if missing else "")
            + ("\n-# De rol is nieuw aangemaakt." if new else "")
        )

    @staticmethod
    async def _give_role(members: list[discord.Member], role: discord.Role):
        for m in members:
            try:
                await m.add_roles(role, reason="Autorole (setup)")
            except discord.HTTPException:
                pass
            await asyncio.sleep(0.5)  # rustig aan voor de rate limit

    async def setup_manager(self, guild: discord.Guild, hidden: list | None = None, name: str = "Manager") -> str:
        """Een rol die alles mag wat een admin mag, maar zonder de Administrator permissie.
        Hij ziet de opgegeven kanalen niet (standaard alles met 'senora' in de naam) en kan
        gesloten VoiceMaster calls niet joinen."""
        data = await self.bot.db.get(guild.id)
        perms = discord.Permissions(guild.me.guild_permissions.value)  # alles wat de bot zelf mag geven
        perms.administrator = False
        role = guild.get_role(data["manager"]["role"] or 0) or _find(guild.roles, name)
        new = role is None
        if new:
            role = await guild.create_role(name=name, permissions=perms, colour=discord.Colour(0xF5A524), hoist=True, reason=REASON)
        else:
            await role.edit(permissions=perms, reason=REASON)
        try:  # direct onder de bot: hoger dan alle andere staff
            await role.edit(position=max(1, guild.me.top_role.position - 1), reason=REASON)
        except discord.HTTPException:
            pass

        if not hidden:
            hidden = [c for c in guild.channels if any(w in c.name.lower() for w in HIDE_WORDS)]
        done = []
        for ch in hidden:
            try:
                await ch.set_permissions(role, overwrite=self.hide_overwrite(ch), reason=REASON)
                done.append(ch)
            except discord.HTTPException:
                pass
        data = await self.bot.db.get(guild.id)
        data["manager"] = {"role": role.id, "hidden": sorted({*data["manager"].get("hidden", []), *(c.id for c in done)})}
        await self.bot.db.save(guild.id, data)

        vm = self.bot.get_cog("VoiceMaster")
        calls = await vm.sync_all_managers(guild) if vm else 0
        hidden_ids = data["manager"]["hidden"]
        hidden_text = " ".join(f"<#{i}>" for i in hidden_ids) or (
            "nog geen kanaal gevonden met 'senora' in de naam. Geef het kanaal op: `setup manager #kanaal`"
        )
        return (
            f"**Manager** {'aangemaakt' if new else 'bijgewerkt'}: {role.mention}\n"
            f"Alle permissies behalve **Administrator**.\n"
            f"Ziet niet: {hidden_text}\n"
            f"VoiceMaster: kan gesloten calls niet joinen en geen calls aanpassen"
            + (f" ({calls} open calls bijgewerkt)." if calls else ".")
        )

    @staticmethod
    def hide_overwrite(channel) -> discord.PermissionOverwrite:
        ow = discord.PermissionOverwrite(view_channel=False, manage_channels=False, manage_roles=False)
        if isinstance(channel, (discord.VoiceChannel, discord.StageChannel, discord.CategoryChannel)):
            ow.connect = False
        if not isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
            ow.send_messages = False
            ow.read_message_history = False
        return ow

    async def setup_template(self, guild: discord.Guild) -> str:
        made = []
        staff = _find(guild.roles, "Staff")
        if not staff:
            staff = await guild.create_role(name="Staff", permissions=STAFF_PERMS, colour=discord.Colour(C_LIME), hoist=True, reason=REASON)
            made.append("@Staff")
        if not _find(guild.roles, "Member"):
            await guild.create_role(name="Member", reason=REASON)
            made.append("@Member")

        for cat_name, channels, staff_only in TEMPLATE:
            overwrites = {}
            if staff_only:
                overwrites = {
                    guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    staff: discord.PermissionOverwrite(view_channel=True),
                    guild.me: discord.PermissionOverwrite(view_channel=True),
                }
            category = _find(guild.categories, cat_name)
            if not category:
                category = await guild.create_category(cat_name, overwrites=overwrites, reason=REASON)
                made.append(f"categorie **{cat_name}**")
            for name, kind, read_only in channels:
                pool = category.voice_channels if kind == "voice" else category.text_channels
                if _find(pool, name):
                    continue
                if kind == "voice":
                    await guild.create_voice_channel(name, category=category, reason=REASON)
                else:
                    ch = await guild.create_text_channel(name, category=category, reason=REASON)
                    if read_only:
                        await ch.set_permissions(guild.default_role, send_messages=False, add_reactions=True, reason=REASON)
                        await ch.set_permissions(staff, send_messages=True, reason=REASON)
                made.append(f"#{name}" if kind == "text" else f"🔊 {name}")

        lines = ["**Template** klaar" + (f": {', '.join(made)}" if made else ": alles bestond al.")]
        lines.append(await self.setup_logs(guild))
        lines.append(await self.setup_mute(guild))
        lines.append(await self.setup_autorole(guild))
        return "\n\n".join(lines)

    # ================= paneel =================
    async def status_lines(self, guild: discord.Guild) -> str:
        data = await self.bot.db.get(guild.id)

        def mark(ok: bool) -> str:
            return "✅" if ok else "➖"

        logs_ok = bool(guild.get_channel(data["modlog_channel"] or 0) and guild.get_channel(data["logs"]["message"] or 0))
        mute_ok = bool(guild.get_role(data["mute_role"] or 0))
        jail_ok = bool(guild.get_role(data["jail_role"] or 0))
        tpl_ok = all(_find(guild.categories, c) for c, _, _ in TEMPLATE)
        auto = [guild.get_role(i) for i in data["autoroles"]]
        auto = [r for r in auto if r]
        manager = guild.get_role(data["manager"]["role"] or 0)
        return (
            f"{mark(logs_ok)} **Logs** · categorie met mod-, message-, member- en ticket-logs\n"
            f"{mark(mute_ok)} **Mute** · Muted rol op alle kanalen, voor `mute`\n"
            f"{mark(jail_ok)} **Jail** · jailed rol en een #jail kanaal\n"
            f"{mark(bool(auto))} **Autorole** · nieuwe leden krijgen meteen "
            + (" ".join(r.mention for r in auto) if auto else "@Member") + "\n"
            f"{mark(bool(manager))} **Manager** · alles behalve Administrator, ziet de senora chat niet: `setup manager`\n"
            f"{mark(tpl_ok)} **Template** · rollen, categorieën en kanalen, plus logs, mute en autorole"
        )

    async def panel(self, ctx) -> "SetupPanel":
        return SetupPanel(self, ctx, await self.status_lines(ctx.guild))

    @commands.group(name="setup", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(manage_roles=True, manage_channels=True)
    async def setup_cmd(self, ctx):
        """Open het setup-paneel: logs, mute, jail en template met één klik."""
        view = await self.panel(ctx)
        view.message = await ctx.send(view=view)

    async def run_and_reply(self, ctx, func, label: str):
        async with ctx.typing():
            try:
                text = await func(ctx.guild)
                color = C_OK
            except discord.Forbidden:
                text, color = f"**{label}** mislukt: ik mis rechten. Zet mijn rol hoger en geef me Manage Roles en Manage Channels.", C_RED
        await ctx.send(view=ResultView(text, color))

    @setup_cmd.command(name="logs")
    async def setup_logs_cmd(self, ctx):
        """Maak een log-categorie met mod-, message-, member- en ticket-logs."""
        await self.run_and_reply(ctx, self.setup_logs, "Logs")

    @setup_cmd.command(name="mute")
    async def setup_mute_cmd(self, ctx):
        """Maak de Muted rol en zet hem op alle kanalen."""
        await self.run_and_reply(ctx, self.setup_mute, "Mute")

    @setup_cmd.command(name="jail")
    async def setup_jail_cmd(self, ctx):
        """Maak de jailed rol en een #jail kanaal."""
        await self.run_and_reply(ctx, self.setup_jail, "Jail")

    @setup_cmd.command(name="autorole", aliases=["autoroll", "member"])
    async def setup_autorole_cmd(self, ctx):
        """Zet autorole aan: iedereen krijgt automatisch de @Member rol."""
        await self.run_and_reply(ctx, self.setup_autorole, "Autorole")

    @setup_cmd.command(name="manager", aliases=["adminrol", "adminrole", "headstaff"])
    async def setup_manager_cmd(self, ctx, *kanalen: discord.abc.GuildChannel):
        """Maak een Manager rol: alles wat een admin kan, zonder Administrator.
        Ziet de senora chat niet (of de kanalen die je opgeeft) en kan gesloten VoiceMaster calls niet joinen.
        Voorbeeld: setup manager #senora-chat"""
        async with ctx.typing():
            try:
                text, color = await self.setup_manager(ctx.guild, list(kanalen)), C_OK
            except discord.Forbidden:
                text, color = "**Manager** mislukt: ik mis rechten. Zet mijn rol bovenaan en geef me Administrator of Manage Roles.", C_RED
        await ctx.send(view=ResultView(text, color))

    @setup_cmd.command(name="template")
    async def setup_template_cmd(self, ctx):
        """Bouw de server op: rollen, categorieën en kanalen (vraagt eerst om bevestiging)."""
        view = ConfirmTemplate(self, ctx)
        view.message = await ctx.send(view=view)

    # ================= logs =================
    async def log_channel(self, guild: discord.Guild, key: str):
        data = await self.bot.db.get(guild.id)
        return guild.get_channel(data["logs"].get(key) or 0)

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if not message.guild or message.author.bot:
            return
        ch = await self.log_channel(message.guild, "message")
        if not ch:
            return
        e = embed(message.content[:1500] or "*geen tekst*", title="Bericht verwijderd", color=C_RED)
        e.set_author(name=str(message.author), icon_url=message.author.display_avatar.url)
        e.add_field(name="Kanaal", value=message.channel.mention)
        if message.attachments:
            e.add_field(name="Bijlagen", value="\n".join(a.filename for a in message.attachments)[:1000])
        e.set_footer(text=f"User ID {message.author.id}")
        e.timestamp = discord.utils.utcnow()
        await self._send(ch, e)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if not before.guild or before.author.bot or before.content == after.content:
            return
        ch = await self.log_channel(before.guild, "message")
        if not ch:
            return
        e = embed(title="Bericht bewerkt", color=C_LIME)
        e.set_author(name=str(before.author), icon_url=before.author.display_avatar.url)
        e.add_field(name="Voor", value=before.content[:1000] or "*leeg*", inline=False)
        e.add_field(name="Na", value=after.content[:1000] or "*leeg*", inline=False)
        e.add_field(name="Kanaal", value=f"{before.channel.mention} · [naar bericht]({after.jump_url})")
        e.timestamp = discord.utils.utcnow()
        await self._send(ch, e)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        ch = await self.log_channel(member.guild, "member")
        if not ch:
            return
        e = embed(f"{member.mention} is binnengekomen.", title="Lid erbij", color=C_OK)
        e.set_thumbnail(url=member.display_avatar.url)
        e.add_field(name="Account gemaakt", value=discord.utils.format_dt(member.created_at, "R"))
        e.add_field(name="Leden", value=str(member.guild.member_count))
        e.set_footer(text=f"User ID {member.id}")
        await self._send(ch, e)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        ch = await self.log_channel(member.guild, "member")
        if not ch:
            return
        roles = ", ".join(r.mention for r in reversed(member.roles) if not r.is_default())[:1000] or "geen"
        e = embed(f"**{member}** is vertrokken.", title="Lid weg", color=C_RED)
        e.set_thumbnail(url=member.display_avatar.url)
        e.add_field(name="Rollen", value=roles, inline=False)
        e.set_footer(text=f"User ID {member.id}")
        await self._send(ch, e)

    @commands.Cog.listener()
    async def on_guild_channel_update(self, before, after: discord.abc.GuildChannel):
        """Haalt iemand de blokkade voor de Manager rol weg van een verborgen kanaal? Dan zet de bot hem terug."""
        data = await self.bot.db.get(after.guild.id)
        if after.id not in data["manager"]["hidden"]:
            return
        role = after.guild.get_role(data["manager"]["role"] or 0)
        if role and after.overwrites_for(role).view_channel is not False:
            try:
                await after.set_permissions(role, overwrite=self.hide_overwrite(after), reason=f"{config.BOT_NAME}: Manager mag dit kanaal niet zien")
            except discord.HTTPException:
                pass

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel):
        """Nieuwe kanalen krijgen meteen de mute- en jail-rechten."""
        if not isinstance(channel, discord.CategoryChannel) and channel.category and channel.permissions_synced:
            return
        data = await self.bot.db.get(channel.guild.id)
        mute = channel.guild.get_role(data["mute_role"] or 0)
        jail = channel.guild.get_role(data["jail_role"] or 0)
        try:
            if mute:
                await channel.set_permissions(mute, overwrite=self.mute_overwrite(), reason=REASON)
            if jail and channel.id != data["jail_channel"]:
                await channel.set_permissions(jail, view_channel=False, reason=REASON)
        except discord.HTTPException:
            pass

    @staticmethod
    async def _send(channel, e):
        try:
            await channel.send(embed=e)
        except discord.HTTPException:
            pass


# ================= views =================
class ResultView(discord.ui.LayoutView):
    def __init__(self, text: str, color: int):
        super().__init__(timeout=None)
        self.add_item(discord.ui.Container(discord.ui.TextDisplay(text), accent_colour=color))


class SetupPanel(discord.ui.LayoutView):
    STEPS = (("Logs", "📜", "setup_logs"), ("Mute", "🔇", "setup_mute"), ("Jail", "⛓️", "setup_jail"),
             ("Autorole", "👤", "setup_autorole"))

    def __init__(self, cog: Setup, ctx, status: str, note: str | None = None, busy: bool = False):
        super().__init__(timeout=300)
        self.cog, self.ctx = cog, ctx
        self.message: discord.Message | None = None
        box = discord.ui.Container(accent_colour=C_LIME)
        box.add_item(discord.ui.TextDisplay(f"## {config.BOT_NAME} setup\n-# {ctx.guild.name} · alles met één klik, er wordt nooit iets verwijderd"))
        box.add_item(discord.ui.Separator())
        box.add_item(discord.ui.TextDisplay(status))
        if note:
            box.add_item(discord.ui.Separator())
            box.add_item(discord.ui.TextDisplay(note))
        row = discord.ui.ActionRow()
        for label, emoji, func in self.STEPS:
            b = discord.ui.Button(label=label, emoji=emoji, style=discord.ButtonStyle.secondary, disabled=busy)
            b.callback = self.make_step(label, func)
            row.add_item(b)
        tpl = discord.ui.Button(label="Template", emoji="🏗️", style=discord.ButtonStyle.success, disabled=busy)
        tpl.callback = self.template
        row.add_item(tpl)
        box.add_item(row)
        box.add_item(discord.ui.TextDisplay(f"-# Ook als command: `{ctx.clean_prefix}setup logs`, `mute`, `jail`, `autorole` of `template`"))
        self.add_item(box)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("Alleen admins kunnen de setup gebruiken.", ephemeral=True)
            return False
        return True

    def make_step(self, label: str, func: str):
        async def run(interaction: discord.Interaction):
            # Direct reageren: knoppen uit en "bezig", daarna pas het echte werk
            await interaction.response.edit_message(
                view=SetupPanel(self.cog, self.ctx, await self.cog.status_lines(self.ctx.guild), f"⏳ **{label}** wordt ingesteld…", busy=True)
            )
            try:
                note = await getattr(self.cog, func)(self.ctx.guild)
            except discord.Forbidden:
                note = f"❌ **{label}** mislukt: ik mis rechten. Zet mijn rol hoger en geef me Manage Roles en Manage Channels."
            new = SetupPanel(self.cog, self.ctx, await self.cog.status_lines(self.ctx.guild), note)
            new.message = interaction.message
            await interaction.edit_original_response(view=new)
            self.stop()

        return run

    async def template(self, interaction: discord.Interaction):
        view = ConfirmTemplate(self.cog, self.ctx)
        view.message = interaction.message
        await interaction.response.edit_message(view=view)
        self.stop()


class ConfirmTemplate(discord.ui.LayoutView):
    def __init__(self, cog: Setup, ctx):
        super().__init__(timeout=120)
        self.cog, self.ctx = cog, ctx
        self.message: discord.Message | None = None
        plan = "\n".join(
            f"**{cat}**{' (alleen staff)' if staff else ''}: " + ", ".join(("#" if k == "text" else "🔊 ") + n for n, k, _ in chs)
            for cat, chs, staff in TEMPLATE
        )
        box = discord.ui.Container(accent_colour=C_LIME)
        box.add_item(discord.ui.TextDisplay("## Server template\nDit wordt aangemaakt. Wat al bestaat (zelfde naam) wordt overgeslagen, er wordt niets verwijderd."))
        box.add_item(discord.ui.Separator())
        box.add_item(discord.ui.TextDisplay(f"**Rollen**: @Staff, @Member (autorole: nieuwe leden krijgen hem meteen), @Muted\n{plan}\n**{LOG_CATEGORY}** (alleen staff): #mod-logs, #message-logs, #member-logs, #ticket-logs"))
        go = discord.ui.Button(label="Aanmaken", emoji="🏗️", style=discord.ButtonStyle.success)
        go.callback = self.go
        cancel = discord.ui.Button(label="Annuleren", style=discord.ButtonStyle.secondary)
        cancel.callback = self.cancel
        box.add_item(discord.ui.ActionRow(go, cancel))
        self.add_item(box)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("Alleen admins kunnen de setup gebruiken.", ephemeral=True)
            return False
        return True

    async def go(self, interaction: discord.Interaction):
        self.stop()
        await interaction.response.edit_message(view=ResultView("⏳ **Template** wordt gebouwd… dit duurt even.", C_LIME))
        try:
            text, color = await self.cog.setup_template(self.ctx.guild), C_OK
        except discord.Forbidden:
            text, color = "❌ **Template** mislukt: ik mis rechten. Zet mijn rol hoger en geef me Manage Roles en Manage Channels.", C_RED
        await interaction.edit_original_response(view=ResultView(text, color))

    async def cancel(self, interaction: discord.Interaction):
        self.stop()
        await interaction.response.edit_message(view=ResultView("Template geannuleerd.", 0x5A5D66))


async def setup(bot):
    await bot.add_cog(Setup(bot))
