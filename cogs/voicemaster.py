"""Eigen VoiceMaster: join-to-create kanalen met een knoppen-paneel en commands."""
import asyncio
import functools
import io
import logging
import os

import discord
from discord.ext import commands
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from core.utils import err, ok

log = logging.getLogger(__name__)


async def set_everyone(channel: discord.abc.GuildChannel, **perms):
    """Pas de @everyone overwrite aan zonder de andere instellingen (lock/ghost/music) te wissen."""
    everyone = channel.guild.default_role
    ow = channel.overwrites_for(everyone)
    ow.update(**perms)
    await channel.set_permissions(everyone, overwrite=ow)


class RenameModal(discord.ui.Modal, title="Kanaal hernoemen"):
    name = discord.ui.TextInput(label="Nieuwe naam", max_length=90)

    def __init__(self, channel: discord.VoiceChannel):
        super().__init__()
        self.channel = channel

    async def on_submit(self, interaction: discord.Interaction):
        await self.channel.edit(name=self.name.value)
        await interaction.response.send_message(embed=ok(f"Hernoemd naar **{self.name.value}**."), ephemeral=True)


class LimitModal(discord.ui.Modal, title="Gebruikerslimiet"):
    limit = discord.ui.TextInput(label="Limiet (0 = geen)", max_length=2)

    def __init__(self, channel: discord.VoiceChannel):
        super().__init__()
        self.channel = channel

    async def on_submit(self, interaction: discord.Interaction):
        try:
            n = max(0, min(99, int(self.limit.value)))
        except ValueError:
            return await interaction.response.send_message(embed=err("Geef een getal."), ephemeral=True)
        await self.channel.edit(user_limit=n)
        await interaction.response.send_message(embed=ok(f"Limiet: **{n or 'geen'}**."), ephemeral=True)


class MemberSelectView(discord.ui.View):
    def __init__(self, cog: "VoiceMaster", channel: discord.VoiceChannel, mode: str):
        super().__init__(timeout=60)
        self.cog, self.channel, self.mode = cog, channel, mode
        select = discord.ui.UserSelect(placeholder="Kies gebruiker(s)…", max_values=10)
        select.callback = self.on_select
        self.add_item(select)
        self.select = select

    async def on_select(self, interaction: discord.Interaction):
        done = []
        for user in self.select.values:
            member = interaction.guild.get_member(user.id)
            if not member or member.id in (interaction.user.id, interaction.guild.me.id):
                continue
            if self.mode == "permit":
                await self.channel.set_permissions(member, connect=True, view_channel=True)
            elif self.mode == "reject":
                await self.channel.set_permissions(member, connect=False)
                if member.voice and member.voice.channel == self.channel:
                    await member.move_to(None)
            elif self.mode == "transfer":
                await self.cog.set_owner(self.channel, member, interaction.user)
                done.append(member.mention)
                break
            done.append(member.mention)
        label = {"permit": "toegelaten", "reject": "geweigerd", "transfer": "is nu eigenaar"}[self.mode]
        await interaction.response.edit_message(content=None, embed=ok(f"{', '.join(done) or 'niemand'} {label}."), view=None)


# ---------------- eigen design ----------------
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_DIR = os.path.join(ROOT, "assets", "fonts")
ICON_DIR = os.path.join(ROOT, "assets", "emoji", "static")
LIME = 0xC6F36B
RED = 0xE5484D

# knop -> (label, uitleg, gewone emoji als de app-emoji niet lukt)
BUTTONS = {
    "lock": ("Lock", "niemand kan er meer in", "🔒"),
    "unlock": ("Unlock", "iedereen mag weer joinen", "🔓"),
    "ghost": ("Ghost", "verberg je kanaal", "👻"),
    "reveal": ("Reveal", "maak het weer zichtbaar", "👁️"),
    "claim": ("Claim", "word eigenaar als de owner weg is", "👑"),
    "disconnect": ("Kick", "gooi iemand eruit", "🔌"),
    "music": ("Music", "alleen jij + bots praten", "🎵"),
    "info": ("Info", "status van je kanaal", "ℹ️"),
    "increase": ("Limit +", "één plek erbij", "➕"),
    "decrease": ("Limit −", "één plek eraf", "➖"),
}
ROWS = (("lock", "unlock", "ghost", "reveal", "claim"), ("disconnect", "music", "info", "increase", "decrease"))


def _font(size: int, bold: bool = True):
    names = ["SpaceGrotesk-Bold.ttf", "DejaVuSans-Bold.ttf"] if bold else ["SpaceGrotesk-Medium.ttf", "DejaVuSans.ttf"]
    for name in names:
        for path in (os.path.join(FONT_DIR, name), name):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


@functools.lru_cache(maxsize=64)
def render_header(guild_name: str) -> bytes:
    """De banner bovenaan het paneel: inktzwart, limoen accent, geluidsgolf en de tien iconen."""
    W, H = 1200, 400
    img = Image.new("RGBA", (W, H), (11, 12, 15, 255))
    d = ImageDraw.Draw(img)
    for x in range(0, W, 40):  # zacht raster
        d.line([(x, 0), (x, H)], fill=(20, 22, 27))
    for y in range(0, H, 40):
        d.line([(0, y), (W, y)], fill=(20, 22, 27))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([780, 20, 1140, 280], fill=(198, 243, 107, 70))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(90)))
    d = ImageDraw.Draw(img)

    # geluidsgolf rechts
    bars = [30, 62, 104, 150, 118, 182, 136, 90, 160, 120, 74, 44, 22]
    x0 = 760
    for n, h in enumerate(bars):
        x = x0 + n * 30
        d.rounded_rectangle([x, 150 - h // 2, x + 16, 150 + h // 2], radius=8,
                            fill=(198, 243, 107) if n % 3 else (236, 255, 190))

    # tekst links
    d.rounded_rectangle([64, 56, 64 + 150, 56 + 42], radius=21, fill=(198, 243, 107))
    d.text((64 + 75, 56 + 21), "SENSA", font=_font(24), fill=(11, 12, 15), anchor="mm")
    d.text((64, 120), "VoiceMaster", font=_font(96), fill=(240, 242, 245))
    sub = guild_name if len(guild_name) <= 34 else guild_name[:33] + "…"
    d.text((66, 236), f"Jouw kanaal, jouw regels  ·  {sub}", font=_font(30, bold=False), fill=(163, 166, 175))

    # strook met de tien iconen onderaan
    d.rounded_rectangle([48, 300, W - 48, 376], radius=22, fill=(18, 19, 24), outline=(42, 45, 53), width=2)
    step = (W - 96) / len(BUTTONS)
    for n, key in enumerate(BUTTONS):
        try:
            icon = Image.open(os.path.join(ICON_DIR, f"sensa_vm_{key}.png")).convert("RGBA").resize((52, 52), Image.LANCZOS)
            img.alpha_composite(icon, (int(48 + step * n + step / 2 - 26), 312))
        except OSError:
            pass
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "PNG", optimize=True)
    return buf.getvalue()


class Panel:
    """Wat elke knop doet. Wordt gebruikt door het nieuwe paneel én door oude panelen (zelfde custom_id)."""

    def __init__(self, cog: "VoiceMaster"):
        self.cog = cog

    async def _owned(self, interaction: discord.Interaction, require_owner: bool = True):
        channel = await self.cog.user_channel(interaction.user)
        if not channel:
            await interaction.response.send_message(view=Card("Je zit niet in een VoiceMaster kanaal.", RED), ephemeral=True)
            return None
        if require_owner and await self.cog.owner_id(channel) != interaction.user.id:
            await interaction.response.send_message(view=Card("Je bent niet de eigenaar van dit kanaal.", RED), ephemeral=True)
            return None
        return channel

    async def done(self, i: discord.Interaction, key: str, text: str, color: int = LIME):
        await i.response.send_message(view=Card(f"{self.cog.e(key)}  {text}", color), ephemeral=True)

    async def lock(self, i: discord.Interaction):
        if ch := await self._owned(i):
            await set_everyone(ch, connect=False)
            await self.done(i, "lock", f"{ch.mention} is **gelocked**.")

    async def unlock(self, i: discord.Interaction):
        if ch := await self._owned(i):
            await set_everyone(ch, connect=None)
            await self.done(i, "unlock", f"{ch.mention} is **unlocked**.")

    async def ghost(self, i: discord.Interaction):
        if ch := await self._owned(i):
            await set_everyone(ch, view_channel=False)
            await self.done(i, "ghost", f"{ch.mention} is **verborgen**.")

    async def reveal(self, i: discord.Interaction):
        if ch := await self._owned(i):
            await set_everyone(ch, view_channel=None)
            await self.done(i, "reveal", f"{ch.mention} is weer **zichtbaar**.")

    async def claim(self, i: discord.Interaction):
        ch = await self._owned(i, require_owner=False)
        if not ch:
            return
        owner = i.guild.get_member(await self.cog.owner_id(ch) or 0)
        if owner and owner in ch.members:
            return await self.done(i, "claim", f"{owner.mention} zit nog in het kanaal.", RED)
        await self.cog.set_owner(ch, i.user, owner)
        await self.done(i, "claim", "Je bent nu de **eigenaar** van dit kanaal.")

    async def disconnect(self, i: discord.Interaction):
        if ch := await self._owned(i):
            await i.response.send_message(
                f"{self.cog.e('disconnect')} Wie wil je eruit gooien?", view=MemberSelectView(self.cog, ch, "reject"), ephemeral=True
            )

    async def music(self, i: discord.Interaction):
        """Music mode: alleen eigenaar + bots praten, maximale bitrate."""
        ch = await self._owned(i)
        if not ch:
            return
        ow = ch.overwrites_for(i.guild.default_role)
        if ow.speak is False:
            ow.speak = None
            await ch.set_permissions(i.guild.default_role, overwrite=ow)
            await ch.edit(bitrate=min(64000, int(i.guild.bitrate_limit)))
            return await self.done(i, "music", "Music mode **uit**.")
        ow.speak = False
        await ch.set_permissions(i.guild.default_role, overwrite=ow)
        for m in ch.members:
            if m.bot:
                await ch.set_permissions(m, speak=True, connect=True)
        await ch.edit(bitrate=int(i.guild.bitrate_limit))
        await self.done(i, "music", "Music mode **aan**: alleen jij en bots praten, bitrate op max.")

    async def info(self, i: discord.Interaction):
        ch = await self._owned(i, require_owner=False)
        if ch:
            await i.response.send_message(view=InfoCard(self.cog, ch, await self.cog.owner_id(ch)), ephemeral=True)

    async def increase(self, i: discord.Interaction):
        if ch := await self._owned(i):
            new = min(99, (ch.user_limit or len(ch.members)) + 1)
            await ch.edit(user_limit=new)
            await self.done(i, "increase", f"Limiet is nu **{new}**.")

    async def decrease(self, i: discord.Interaction):
        if ch := await self._owned(i):
            if not ch.user_limit:
                return await self.done(i, "decrease", "Er is geen limiet om te verlagen.", RED)
            new = ch.user_limit - 1
            await ch.edit(user_limit=new)
            await self.done(i, "decrease", f"Limiet is nu **{new or 'geen'}**.")


class Card(discord.ui.LayoutView):
    """Kort antwoord in een kader (alleen zichtbaar voor jou)."""

    def __init__(self, text: str, color: int = LIME):
        super().__init__(timeout=None)
        self.add_item(discord.ui.Container(discord.ui.TextDisplay(text), accent_colour=color))


class InfoCard(discord.ui.LayoutView):
    def __init__(self, cog: "VoiceMaster", ch: discord.VoiceChannel, owner: int | None):
        super().__init__(timeout=None)
        ow = ch.overwrites_for(ch.guild.default_role)

        def state(on: bool, yes: str, no: str) -> str:
            return f"`{yes}`" if on else f"`{no}`"

        box = discord.ui.Container(accent_colour=LIME)
        box.add_item(discord.ui.TextDisplay(f"### {cog.e('info')}  {ch.name}\n-# aangemaakt {discord.utils.format_dt(ch.created_at, 'R')}"))
        box.add_item(discord.ui.Separator())
        box.add_item(discord.ui.TextDisplay(
            f"{cog.e('claim')} **Eigenaar** <@{owner}>\n"
            f"{cog.e('increase')} **Leden** {len(ch.members)}/{ch.user_limit or '∞'}  ·  **Bitrate** {ch.bitrate // 1000}kbps\n"
            f"{cog.e('lock')} **Toegang** {state(ow.connect is False, 'gelocked', 'open')}\n"
            f"{cog.e('ghost')} **Zichtbaar** {state(ow.view_channel is False, 'verborgen', 'zichtbaar')}\n"
            f"{cog.e('music')} **Music mode** {state(ow.speak is False, 'aan', 'uit')}"
        ))
        self.add_item(box)


def _button(cog: "VoiceMaster", panel: Panel, key: str) -> discord.ui.Button:
    style = discord.ButtonStyle.danger if key == "disconnect" else discord.ButtonStyle.secondary
    btn = discord.ui.Button(emoji=cog.e(key), style=style, custom_id=f"vm:{key}")

    async def callback(interaction: discord.Interaction):
        await getattr(panel, key)(interaction)

    btn.callback = callback
    return btn


class Interface(discord.ui.LayoutView):
    """Het VoiceMaster paneel in Sensa-stijl: banner, korte uitleg en 2 rijen van 5 knoppen.
    De custom_id's (vm:lock ...) zijn gelijk aan het oude paneel, dus oude panelen blijven werken."""

    def __init__(self, cog: "VoiceMaster", join: discord.abc.GuildChannel | None = None, banner: bool = True):
        super().__init__(timeout=None)
        panel = Panel(cog)
        box = discord.ui.Container(accent_colour=LIME)
        if banner:
            box.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem("attachment://voicemaster.png")))
        start = f"Join {join.mention} en je krijgt meteen je eigen kanaal." if join else "Join het **Join to Create** kanaal voor je eigen kanaal."
        box.add_item(discord.ui.TextDisplay(f"### Bedien je voice kanaal\n{start}\n-# Alleen de eigenaar kan de knoppen gebruiken, behalve Claim en Info."))
        box.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.large))
        for row in ROWS:
            box.add_item(discord.ui.TextDisplay("\n".join(f"{cog.e(k)}  **{BUTTONS[k][0]}** — {BUTTONS[k][1]}" for k in row)))
            box.add_item(discord.ui.ActionRow(*(_button(cog, panel, k) for k in row)))
        box.add_item(discord.ui.Separator())
        box.add_item(discord.ui.TextDisplay("-# Sensa VoiceMaster  ·  `.vm` voor alle commands"))
        self.add_item(box)


class VoiceMaster(commands.Cog):
    """Join-to-create voice kanalen met eigen beheer."""

    def __init__(self, bot):
        self.bot = bot
        self.emoji: dict[str, str] = {key: fb for key, (_, _, fb) in BUTTONS.items()}

    def e(self, key: str) -> str:
        return self.emoji.get(key, "")

    async def cog_load(self):
        self.bot.add_view(Interface(self, banner=False))  # knoppen blijven werken na een herstart
        self._emoji_task = asyncio.create_task(self.setup_emoji())

    async def setup_emoji(self):
        """Eigen iconen als app-emoji (sensa_vm_lock ...). Lukt het niet, dan blijven de gewone emoji."""
        try:
            await self.bot.wait_until_ready()
            existing = {e.name: e for e in await self.bot.fetch_application_emojis()}
        except Exception as e:
            return log.warning("Kon de app-emoji niet ophalen: %s", e)
        for key in BUTTONS:
            name = f"sensa_vm_{key}"
            if name in existing:
                self.emoji[key] = str(existing[name])
                continue
            try:
                with open(os.path.join(ICON_DIR, f"{name}.png"), "rb") as f:
                    self.emoji[key] = str(await self.bot.create_application_emoji(name=name, image=f.read()))
            except Exception as e:
                log.warning("Kon de emoji %s niet instellen: %s", name, e)

    async def cog_check(self, ctx):
        # Subcommands erven de guild_only van de group niet (invoke_without_command=True).
        if not ctx.guild:
            raise commands.NoPrivateMessage()
        return True

    # ---------------- helpers ----------------
    async def owner_id(self, channel: discord.abc.GuildChannel) -> int | None:
        row = await self.bot.db.fetchone("SELECT owner_id FROM vm_channels WHERE channel_id=?", channel.id)
        return row["owner_id"] if row else None

    async def user_channel(self, member: discord.Member) -> discord.VoiceChannel | None:
        if not member.voice or not member.voice.channel:
            return None
        ch = member.voice.channel
        return ch if await self.owner_id(ch) is not None else None

    async def set_owner(self, channel: discord.VoiceChannel, new: discord.Member, old: discord.Member | None):
        if old:
            await channel.set_permissions(old, overwrite=None)
        await channel.set_permissions(new, connect=True, view_channel=True, manage_channels=True, move_members=True, speak=True)
        await self.bot.db.execute("UPDATE vm_channels SET owner_id=? WHERE channel_id=?", new.id, channel.id)

    async def setup_guild(self, guild: discord.Guild) -> tuple[discord.VoiceChannel, discord.TextChannel]:
        category = await guild.create_category("Voice Channels", reason="VoiceMaster setup")
        join = await guild.create_voice_channel("➕ Join to Create", category=category)
        interface = await guild.create_text_channel(
            "interface", category=category,
            overwrites={guild.default_role: discord.PermissionOverwrite(send_messages=False)},
        )
        await self.bot.db.update(guild.id, "voicemaster", category=category.id, join_channel=join.id, interface_channel=interface.id)
        await self.send_interface(interface)
        return join, interface

    async def send_interface(self, channel: discord.TextChannel):
        s = (await self.bot.db.get(channel.guild.id))["voicemaster"]
        join = channel.guild.get_channel(s.get("join_channel") or 0)
        data = await asyncio.to_thread(render_header, channel.guild.name)
        await channel.send(
            view=Interface(self, join), file=discord.File(io.BytesIO(data), "voicemaster.png"),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    # ---------------- listener ----------------
    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        s = (await self.bot.db.get(member.guild.id))["voicemaster"]
        if not member.bot and after.channel and after.channel.id == s["join_channel"]:
            ch = None
            for row in await self.bot.db.fetchall(
                "SELECT channel_id FROM vm_channels WHERE guild_id=? AND owner_id=?", member.guild.id, member.id
            ):
                ch = member.guild.get_channel(row["channel_id"])
                if ch:
                    break
                # kanaal bestaat niet meer (bv. verwijderd terwijl de bot offline was)
                await self.bot.db.execute("DELETE FROM vm_channels WHERE channel_id=?", row["channel_id"])
            if ch:
                try:
                    await member.move_to(ch)
                except discord.HTTPException:
                    pass
            else:
                category = member.guild.get_channel(s["category"] or 0) or after.channel.category
                name = s["default_name"].replace("{user}", member.display_name)[:95]
                try:
                    ch = await member.guild.create_voice_channel(
                        name, category=category, user_limit=int(s["default_limit"] or 0),
                        overwrites={
                            **(category.overwrites if category else {}),
                            member: discord.PermissionOverwrite(connect=True, view_channel=True, manage_channels=True, move_members=True, speak=True),
                            member.guild.me: discord.PermissionOverwrite(connect=True, view_channel=True, manage_channels=True, move_members=True),
                        },
                        reason="VoiceMaster",
                    )
                    await self.bot.db.execute(
                        "INSERT OR REPLACE INTO vm_channels (channel_id, guild_id, owner_id) VALUES (?,?,?)", ch.id, member.guild.id, member.id
                    )
                except discord.HTTPException:
                    ch = None
                if ch:
                    try:
                        await member.move_to(ch)
                    except discord.HTTPException:
                        # lid was al weg (of verplaatsen mislukte): geen leeg kanaal laten staan
                        try:
                            await ch.delete(reason="VoiceMaster: leeg")
                        except discord.HTTPException:
                            pass
                        await self.bot.db.execute("DELETE FROM vm_channels WHERE channel_id=?", ch.id)
        if before.channel and before.channel != after.channel and not before.channel.members:
            if await self.owner_id(before.channel) is not None:
                try:
                    await before.channel.delete(reason="VoiceMaster: leeg")
                except discord.HTTPException:
                    pass
                await self.bot.db.execute("DELETE FROM vm_channels WHERE channel_id=?", before.channel.id)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        await self.bot.db.execute("DELETE FROM vm_channels WHERE channel_id=?", channel.id)

    # ---------------- commands ----------------
    async def _require(self, ctx, owner: bool = True) -> discord.VoiceChannel | None:
        ch = await self.user_channel(ctx.author)
        if not ch:
            await ctx.send(embed=err("Je zit niet in een VoiceMaster kanaal."))
            return None
        if owner and await self.owner_id(ch) != ctx.author.id:
            await ctx.send(embed=err("Je bent niet de eigenaar van dit kanaal."))
            return None
        return ch

    @commands.group(aliases=["vm", "voice"], invoke_without_command=True)
    @commands.guild_only()
    async def voicemaster(self, ctx):
        """VoiceMaster commands."""
        await ctx.invoke(self.bot.get_command("help"), command="voicemaster")

    @voicemaster.command(name="setup")
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(manage_channels=True, move_members=True)
    async def vm_setup(self, ctx):
        """Maak de join-to-create kanalen + interface aan."""
        join, interface = await self.setup_guild(ctx.guild)
        await ctx.send(embed=ok(f"VoiceMaster klaar! Join {join.mention} om een kanaal te maken. Paneel: {interface.mention}"))

    @voicemaster.command(name="reset")
    @commands.has_permissions(administrator=True)
    async def vm_reset(self, ctx):
        """Verwijder de VoiceMaster configuratie."""
        await self.bot.db.update(ctx.guild.id, "voicemaster", category=None, join_channel=None, interface_channel=None)
        await ctx.send(embed=ok("VoiceMaster gereset. (Kanalen kun je handmatig verwijderen.)"))

    @voicemaster.command(name="defaultname")
    @commands.has_permissions(administrator=True)
    async def vm_defaultname(self, ctx, *, name: str):
        """Standaard kanaalnaam, gebruik {user}."""
        await self.bot.db.update(ctx.guild.id, "voicemaster", default_name=name)
        await ctx.send(embed=ok(f"Standaard naam: `{name}`"))

    @voicemaster.command(name="defaultlimit")
    @commands.has_permissions(administrator=True)
    async def vm_defaultlimit(self, ctx, limit: int):
        """Standaard gebruikerslimiet (0 = geen)."""
        limit = max(0, min(99, limit))
        await self.bot.db.update(ctx.guild.id, "voicemaster", default_limit=limit)
        await ctx.send(embed=ok(f"Standaard limiet: **{limit}**"))

    @voicemaster.command(name="lock")
    async def vm_lock(self, ctx):
        """Lock je kanaal."""
        if ch := await self._require(ctx):
            await set_everyone(ch, connect=False)
            await ctx.send(embed=ok("🔒 Gelocked."))

    @voicemaster.command(name="unlock")
    async def vm_unlock(self, ctx):
        """Unlock je kanaal."""
        if ch := await self._require(ctx):
            await set_everyone(ch, connect=None)
            await ctx.send(embed=ok("🔓 Unlocked."))

    @voicemaster.command(name="hide", aliases=["ghost"])
    async def vm_hide(self, ctx):
        """Verberg je kanaal."""
        if ch := await self._require(ctx):
            await set_everyone(ch, view_channel=False)
            await ctx.send(embed=ok("👻 Verborgen."))

    @voicemaster.command(name="reveal", aliases=["unhide", "unghost"])
    async def vm_reveal(self, ctx):
        """Maak je kanaal zichtbaar."""
        if ch := await self._require(ctx):
            await set_everyone(ch, view_channel=None)
            await ctx.send(embed=ok("👁️ Zichtbaar."))

    @voicemaster.command(name="name", aliases=["rename"])
    async def vm_name(self, ctx, *, name: str):
        """Hernoem je kanaal."""
        if ch := await self._require(ctx):
            await ch.edit(name=name[:95])
            await ctx.send(embed=ok(f"Hernoemd naar **{name[:95]}**."))

    @voicemaster.command(name="limit")
    async def vm_limit(self, ctx, limit: int):
        """Zet een gebruikerslimiet (0 = geen)."""
        if ch := await self._require(ctx):
            limit = max(0, min(99, limit))
            await ch.edit(user_limit=limit)
            await ctx.send(embed=ok(f"Limiet: **{limit or 'geen'}**"))

    @voicemaster.command(name="bitrate")
    async def vm_bitrate(self, ctx, kbps: int):
        """Wijzig de bitrate (kbps)."""
        if ch := await self._require(ctx):
            br = max(8000, min(kbps * 1000, int(ctx.guild.bitrate_limit)))
            await ch.edit(bitrate=br)
            await ctx.send(embed=ok(f"Bitrate: **{br // 1000}kbps**"))

    @voicemaster.command(name="permit", aliases=["allow"])
    async def vm_permit(self, ctx, member: discord.Member):
        """Laat iemand toe in je kanaal."""
        if member.id in (ctx.author.id, ctx.guild.me.id):
            return await ctx.send(embed=err("Dat kan niet bij jezelf of bij mij."))
        if ch := await self._require(ctx):
            await ch.set_permissions(member, connect=True, view_channel=True)
            await ctx.send(embed=ok(f"{member.mention} mag erin."))

    @voicemaster.command(name="reject", aliases=["deny", "kick"])
    async def vm_reject(self, ctx, member: discord.Member):
        """Weiger iemand (en kick uit je kanaal)."""
        if member.id in (ctx.author.id, ctx.guild.me.id):
            return await ctx.send(embed=err("Dat kan niet bij jezelf of bij mij."))
        if ch := await self._require(ctx):
            await ch.set_permissions(member, connect=False)
            if member.voice and member.voice.channel == ch:
                await member.move_to(None)
            await ctx.send(embed=ok(f"{member.mention} is geweigerd."))

    @voicemaster.command(name="claim")
    async def vm_claim(self, ctx):
        """Claim een kanaal als de eigenaar weg is."""
        ch = await self._require(ctx, owner=False)
        if not ch:
            return
        owner = ctx.guild.get_member(await self.owner_id(ch) or 0)
        if owner and owner in ch.members:
            return await ctx.send(embed=err(f"{owner.mention} zit nog in het kanaal."))
        await self.set_owner(ch, ctx.author, owner)
        await ctx.send(embed=ok("👑 Je bent nu de eigenaar."))

    @voicemaster.command(name="transfer")
    async def vm_transfer(self, ctx, member: discord.Member):
        """Geef je kanaal aan iemand anders."""
        if ch := await self._require(ctx):
            if member not in ch.members:
                return await ctx.send(embed=err("Die persoon zit niet in je kanaal."))
            await self.set_owner(ch, member, ctx.author)
            await ctx.send(embed=ok(f"{member.mention} is nu eigenaar."))

    @voicemaster.command(name="interface")
    @commands.has_permissions(administrator=True)
    async def vm_interface(self, ctx, channel: discord.TextChannel = None):
        """Stuur het knoppenpaneel opnieuw."""
        await self.send_interface(channel or ctx.channel)


async def setup(bot):
    await bot.add_cog(VoiceMaster(bot))
