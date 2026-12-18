"""Alle commands ook als / command.

Elk onderdeel (cog) wordt een /-groep: /games cf, /casino blackjack, /mod ban, /vm lock ...
Een /-command voert precies hetzelfde prefix-command uit, dus alle checks (blacklist, restricties,
permissies, cooldowns) en foutmeldingen werken hetzelfde. Het antwoord komt als gewoon bericht in het
kanaal, net als bij een .-command; zo blijven knoppen en giveaways ook na 15 minuten werken.

Opties per command:
  lid    een persoon kiezen (alleen als het command met een persoon begint)
  tekst  de rest, net als na het .-command (bv. "10k red" of "set #kanaal Welkom {user}")
"""
import logging
import re
import types
from typing import Optional, Union, get_args, get_origin

import discord
from discord import app_commands
from discord.ext import commands
from discord.ext.commands.view import StringView

from core import config

log = logging.getLogger(__name__)

# cog -> naam van de /-groep. Cogs die hier niet staan krijgen hun eigen naam in kleine letters.
GROUP_NAMES = {
    "AIChat": "ai", "AntiNuke": "antinuke", "Casino": "casino", "Community": "social", "Core": "algemeen",
    "Fun": "fun", "Games": "games", "Giveaways": "giveaway", "Greet": "welkom", "Info": "info", "LastFM": "lastfm",
    "Levels": "levels", "Media": "media", "Mimic": "mimic", "ModPlus": "modplus", "Moderation": "mod",
    "Restrictions": "restrict", "ServerTools": "tools", "Setup": "setup", "Social": "socials", "Staff": "staff",
    "Stats": "stats", "Tickets": "ticket", "Verify": "verify", "VoiceMaster": "vm", "Whisper": "spraak",
}
SKIP_COGS = {"Blacklist", "Slash"}  # /blacklist en /unblacklist bestaan al als echte slash commands
SKIP_COMMANDS = {"whisper"}  # /whisper bestaat al
MOVE = {"modconfirm": "modplus"}  # /mod zit anders over de 25 subcommands
MAX_SUB = 25  # Discord: max 25 subcommands per groep


def _first_param_is_member(cmd: commands.Command) -> bool:
    params = list(cmd.clean_params.values())
    if not params:
        return False
    ann = params[0].annotation
    options = get_args(ann) if get_origin(ann) in (Union, types.UnionType) else (ann,)
    return any(o in (discord.Member, discord.User) for o in options)


def _clean(text: str) -> str:
    """'@naam' -> 'naam' (zo vindt de converter het lid of de rol op naam); echte mentions <@id> blijven."""
    return re.sub(r"(?<![<\w])@(?!everyone|here)", "", text or "").strip()


class Route:
    """Wat een /-subcommand uitvoert: een prefix-command, met optioneel vaste tekst ervoor (de subcommand)."""

    def __init__(self, target: commands.Command, lead: str, name: str, description: str, member: bool, text: bool, usage: str):
        self.target, self.lead, self.name = target, lead, name
        self.description, self.member, self.text, self.usage = description, member, text, usage


class Slash(commands.Cog):
    """Alle commands ook met / (per onderdeel een groep)."""

    def __init__(self, bot):
        self.bot = bot
        self.groups: list[app_commands.Group] = []

    async def cog_load(self):
        self.build()

    async def cog_unload(self):
        for g in self.groups:
            self.bot.tree.remove_command(g.name)

    # ---------------- opbouwen ----------------
    def routes_for(self, cog: commands.Cog) -> list[Route]:
        top = [c for c in cog.get_commands() if c.name not in SKIP_COMMANDS]
        routes = []
        # Een cog met maar één groep (setup, vm, ticket, verify, staff): de subcommands direct in de /-groep.
        if len(top) == 1 and isinstance(top[0], commands.Group):
            group = top[0]
            routes.append(Route(group, "", "menu", (group.short_doc or group.name)[:100], False, True, group.signature))
            for sub in sorted(group.commands, key=lambda c: c.name):
                routes.append(Route(group, sub.name, sub.name, (sub.short_doc or sub.name)[:100],
                                    _first_param_is_member(sub), bool(sub.clean_params) or isinstance(sub, commands.Group),
                                    sub.signature))
            return routes
        for cmd in sorted(top, key=lambda c: c.name):
            is_group = isinstance(cmd, commands.Group)
            routes.append(Route(cmd, "", cmd.name, (cmd.short_doc or cmd.name)[:100],
                                not is_group and _first_param_is_member(cmd), is_group or bool(cmd.clean_params),
                                ("subcommand ... " if is_group else "") + cmd.signature))
        return routes

    def build(self):
        existing = {c.name for c in self.bot.tree.get_commands()}
        buckets: dict[str, list[Route]] = {}
        labels: dict[str, str] = {}
        for cog_name, cog in sorted(self.bot.cogs.items()):
            if cog_name in SKIP_COGS:
                continue
            gname = GROUP_NAMES.get(cog_name, cog_name.lower())
            labels.setdefault(gname, (cog.description or cog_name).split("\n")[0][:100])
            for r in self.routes_for(cog):
                buckets.setdefault(MOVE.get(r.target.name, gname), []).append(r)
        for gname, routes in buckets.items():
            chunks = [routes[i:i + MAX_SUB] for i in range(0, len(routes), MAX_SUB)]
            for n, chunk in enumerate(chunks):
                name = gname if n == 0 else f"{gname}{n + 1}"
                if name in existing:
                    log.warning("Slash groep /%s bestaat al, overgeslagen", name)
                    continue
                group = app_commands.Group(name=name, description=labels.get(gname, name) or name, guild_only=True)
                for r in chunk:
                    try:
                        group.add_command(self.make(r, group))
                    except Exception:
                        log.exception("Kon /%s %s niet maken", name, r.name)
                self.bot.tree.add_command(group)
                self.groups.append(group)
                existing.add(name)

    def make(self, r: Route, group: app_commands.Group) -> app_commands.Command:
        cog = self
        usage = f"Na het command: {r.usage}".strip()[:100] if r.usage else "Extra tekst"

        if r.member and r.text:
            async def callback(interaction: discord.Interaction, lid: Optional[discord.Member] = None, tekst: Optional[str] = None):
                await cog.run(interaction, r, lid, tekst)
            callback = app_commands.describe(lid="Kies een persoon", tekst=usage)(callback)
        elif r.member:
            async def callback(interaction: discord.Interaction, lid: Optional[discord.Member] = None):
                await cog.run(interaction, r, lid, None)
            callback = app_commands.describe(lid="Kies een persoon")(callback)
        elif r.text:
            async def callback(interaction: discord.Interaction, tekst: Optional[str] = None):
                await cog.run(interaction, r, None, tekst)
            callback = app_commands.describe(tekst=usage)(callback)
        else:
            async def callback(interaction: discord.Interaction):
                await cog.run(interaction, r, None, None)

        return app_commands.Command(name=r.name, description=r.description or r.name, callback=callback, parent=group)

    # ---------------- uitvoeren ----------------
    async def run(self, interaction: discord.Interaction, r: Route, member: discord.Member | None, text: str | None):
        """Voert het prefix-command uit alsof iemand het in het kanaal typte."""
        await interaction.response.defer(ephemeral=True, thinking=True)
        args = " ".join(p for p in (r.lead, member.mention if member else "", _clean(text or "")) if p)
        try:
            ctx = await commands.Context.from_interaction(interaction)
        except Exception:
            log.exception("Kon geen context maken voor /%s", r.name)
            return await self.answer(interaction, "Er ging iets mis, probeer het opnieuw.")
        # Antwoorden als gewoon bericht in het kanaal (geen interactie-antwoord dat na 15 min verloopt).
        ctx.interaction = None
        ctx.command = r.target
        ctx.invoked_with = r.target.name
        ctx.prefix = config.DEFAULT_PREFIX
        ctx.view = StringView(args)
        try:
            await self.bot.invoke(ctx)
        except Exception:  # invoke vangt command-fouten zelf; dit is voor de rest
            log.exception("Fout bij /%s", r.name)
            return await self.answer(interaction, "Er ging iets mis, probeer het opnieuw.")
        try:
            await interaction.delete_original_response()  # het 'Sensa denkt na...' weghalen
        except discord.HTTPException:
            pass

    @staticmethod
    async def answer(interaction: discord.Interaction, text: str):
        try:
            await interaction.edit_original_response(content=text)
        except discord.HTTPException:
            pass


async def setup(bot):
    await bot.add_cog(Slash(bot))
