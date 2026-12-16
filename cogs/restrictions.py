"""Restricties: bepaal wat gewone leden met de bot mogen. Admins (Administrator) zijn altijd vrij.

Alles staat standaard UIT. De regels gelden pas na `restrict on` (een regel toevoegen zet het vanzelf aan):
- disablecommand / enablecommand: een command uitzetten, overal of in één kanaal
- restrictcommand: een command alleen voor bepaalde rollen
- restrict channel: leden mogen alleen in de gekozen kanalen commands gebruiken
- ignore: de bot negeert leden in een kanaal helemaal (ook de AI)
"""
import discord
from discord.ext import commands

from core import config
from core.utils import Restricted, embed, err, ok

# Deze commands kun je niet uitzetten, anders sluit je jezelf buiten.
PROTECTED = {"restrict", "disablecommand", "enablecommand", "restrictcommand", "ignore", "help"}


class Restrictions(commands.Cog):
    """Restricties voor leden: commands uitzetten, aan rollen of kanalen koppelen, kanalen negeren."""

    def __init__(self, bot):
        self.bot = bot
        self._prev_tree_check = None

    async def cog_load(self):
        self.bot.add_check(self.prefix_check)
        self._prev_tree_check = self.bot.tree.interaction_check
        self.bot.tree.interaction_check = self.slash_check

    async def cog_unload(self):
        self.bot.remove_check(self.prefix_check)
        self.bot.tree.interaction_check = self._prev_tree_check

    # ---------------- de controle ----------------
    @staticmethod
    def exempt(guild: discord.Guild, member) -> bool:
        perms = getattr(member, "guild_permissions", None)
        return member.id == guild.owner_id or member.id in config.OWNER_IDS or bool(perms and perms.administrator)

    async def verdict(self, guild, member, channel, command: str) -> tuple[bool, str]:
        """(mag het?, hint). command is de volledige naam, bv. 'blacklist add'; de regel op 'blacklist' geldt ook."""
        if guild is None or self.exempt(guild, member):
            return True, ""
        r = (await self.bot.db.get(guild.id))["restrictions"]
        if not r["enabled"]:
            return True, ""
        root = command.split()[0]
        if channel.id in r["ignored"]:
            return False, ""
        if r["channels"] and channel.id not in r["channels"] and root not in PROTECTED:
            where = " ".join(f"<#{c}>" for c in r["channels"][:5])
            return False, f"Commands gebruik je in {where}."
        for name in ("all", root, command):
            if name in r["disabled"] and root not in PROTECTED:
                where = r["disabled"][name]
                if not where or channel.id in where:
                    return False, ""
        for name in (root, command):
            roles = r["roles"].get(name)
            if roles and not any(role.id in roles for role in getattr(member, "roles", [])):
                return False, "Je hebt de juiste rol niet voor dit command."
        return True, ""

    async def prefix_check(self, ctx: commands.Context) -> bool:
        if ctx.command is None:
            return True
        allowed, hint = await self.verdict(ctx.guild, ctx.author, ctx.channel, ctx.command.qualified_name)
        if not allowed:
            raise Restricted(hint)
        return True

    async def slash_check(self, interaction: discord.Interaction) -> bool:
        if self._prev_tree_check and not await self._prev_tree_check(interaction):  # eerst de blacklist
            return False
        if interaction.command is None:
            return True
        allowed, hint = await self.verdict(interaction.guild, interaction.user, interaction.channel, interaction.command.qualified_name)
        if not allowed:
            await interaction.response.send_message(hint or "Dit command kun je hier niet gebruiken.", ephemeral=True)
        return allowed

    async def ignores(self, message: discord.Message) -> bool:
        """Voor de AI en autoresponders: moet de bot dit bericht negeren?"""
        if not message.guild or self.exempt(message.guild, message.author):
            return False
        r = (await self.bot.db.get(message.guild.id))["restrictions"]
        return r["enabled"] and message.channel.id in r["ignored"]

    # ---------------- helpers ----------------
    def resolve(self, name: str) -> str | None:
        """Naam of alias -> echte command-naam ('all' = alles)."""
        name = name.lower().strip()
        if name == "all":
            return "all"
        cmd = self.bot.get_command(name)
        return cmd.qualified_name if cmd else None

    async def edit(self, guild_id: int, change) -> dict:
        data = await self.bot.db.get(guild_id)
        r = data["restrictions"]
        turned_on = not r["enabled"]
        change(r)
        r["enabled"] = True  # een regel toevoegen zet de restricties aan
        await self.bot.db.save(guild_id, data)
        return {"on": turned_on}

    @staticmethod
    def note(result: dict) -> str:
        return "\n-# Restricties stonden uit en zijn nu aangezet." if result["on"] else ""

    async def cog_check(self, ctx):
        if not ctx.guild:
            raise commands.NoPrivateMessage()
        if not ctx.author.guild_permissions.manage_guild:
            raise commands.MissingPermissions(["manage_guild"])
        return True

    # ---------------- commands ----------------
    @commands.group(name="restrict", aliases=["restricties", "restrictions"], invoke_without_command=True)
    async def restrict(self, ctx, state: str = None):
        """Bekijk de restricties, of zet ze aan/uit: restrict on / restrict off."""
        data = await self.bot.db.get(ctx.guild.id)
        r = data["restrictions"]
        if state and state.lower() in ("on", "aan", "off", "uit"):
            r["enabled"] = state.lower() in ("on", "aan")
            await self.bot.db.save(ctx.guild.id, data)
            return await ctx.send(embed=ok(f"Restricties **{'aan' if r['enabled'] else 'uit'}**." + ("" if r["enabled"] else " Leden kunnen weer alles gebruiken wat hun rechten toelaten.")))
        p = ctx.clean_prefix

        def where(ids):
            return "overal" if not ids else " ".join(f"<#{c}>" for c in ids)

        disabled = "\n".join(f"`{c}` · {where(ch)}" for c, ch in sorted(r["disabled"].items())) or "geen"
        roles = "\n".join(f"`{c}` · " + " ".join(f"<@&{x}>" for x in ids) for c, ids in sorted(r["roles"].items())) or "geen"
        e = embed(title="🚧 Restricties voor leden")
        e.description = ("🟢 **Aan**" if r["enabled"] else "🔴 **Uit** (er wordt niets beperkt)") + " · admins zijn altijd vrij"
        e.add_field(name="Uitgezette commands", value=disabled[:1000], inline=False)
        e.add_field(name="Alleen voor rollen", value=roles[:1000], inline=False)
        e.add_field(name="Commands-kanalen", value=where(r["channels"]) if r["channels"] else "alle kanalen", inline=False)
        e.add_field(name="Genegeerde kanalen", value=" ".join(f"<#{c}>" for c in r["ignored"]) or "geen", inline=False)
        e.set_footer(text=f"{p}restrict on/off • {p}disablecommand <cmd|all> [#kanaal] • {p}enablecommand • {p}restrictcommand <cmd> @rol • {p}restrict channel #kanaal • {p}ignore #kanaal")
        await ctx.send(embed=e)

    @restrict.command(name="channel", aliases=["kanaal"])
    async def restrict_channel(self, ctx, channel: discord.TextChannel):
        """Leden mogen alleen in dit kanaal commands gebruiken (nog een keer = weer weghalen)."""
        def change(r):
            r["channels"].remove(channel.id) if channel.id in r["channels"] else r["channels"].append(channel.id)
        res = await self.edit(ctx.guild.id, change)
        ch = (await self.bot.db.get(ctx.guild.id))["restrictions"]["channels"]
        text = "Leden kunnen commands alleen gebruiken in: " + " ".join(f"<#{c}>" for c in ch) if ch else "Leden kunnen weer in alle kanalen commands gebruiken."
        await ctx.send(embed=ok(text + self.note(res)))

    @restrict.command(name="reset")
    async def restrict_reset(self, ctx):
        """Wis alle restricties en zet ze uit."""
        data = await self.bot.db.get(ctx.guild.id)
        data["restrictions"] = {"enabled": False, "disabled": {}, "roles": {}, "channels": [], "ignored": []}
        await self.bot.db.save(ctx.guild.id, data)
        await ctx.send(embed=ok("Alle restricties gewist."))

    @commands.command(name="disablecommand", aliases=["disablecmd", "dcmd"])
    async def disablecommand(self, ctx, command: str, channel: discord.TextChannel = None):
        """Zet een command uit voor leden, overal of in één kanaal. `all` = alle commands."""
        name = self.resolve(command)
        if not name:
            return await ctx.send(embed=err(f"Command `{command}` bestaat niet."))
        if name.split()[0] in PROTECTED:
            return await ctx.send(embed=err("Dit command kun je niet uitzetten."))

        def change(r):
            cur = r["disabled"].get(name)
            if channel is None:
                r["disabled"][name] = []
            elif cur != []:  # stond het al overal uit, dan blijft dat zo
                r["disabled"][name] = sorted(set(cur or []) | {channel.id})
        res = await self.edit(ctx.guild.id, change)
        await ctx.send(embed=ok(f"`{name}` is uitgezet voor leden {'in ' + channel.mention if channel else 'in alle kanalen'}." + self.note(res)))

    @commands.command(name="enablecommand", aliases=["enablecmd", "ecmd"])
    async def enablecommand(self, ctx, command: str, channel: discord.TextChannel = None):
        """Zet een uitgezet command weer aan (overal, of alleen in één kanaal)."""
        name = self.resolve(command)
        data = await self.bot.db.get(ctx.guild.id)
        dis = data["restrictions"]["disabled"]
        if not name or name not in dis:
            return await ctx.send(embed=err(f"`{command}` staat niet uit."))
        if channel and dis[name]:
            dis[name] = [c for c in dis[name] if c != channel.id]
            if not dis[name]:
                del dis[name]
        else:
            del dis[name]
        await self.bot.db.save(ctx.guild.id, data)
        await ctx.send(embed=ok(f"`{name}` staat weer aan {'in ' + channel.mention if channel else ''}".strip() + "."))

    @commands.command(name="restrictcommand", aliases=["restrictcmd", "rcmd"])
    async def restrictcommand(self, ctx, command: str, role: discord.Role):
        """Alleen leden met deze rol mogen het command gebruiken (nog een keer = rol weer weghalen)."""
        name = self.resolve(command)
        if not name or name == "all":
            return await ctx.send(embed=err(f"Command `{command}` bestaat niet."))
        if name.split()[0] in PROTECTED:
            return await ctx.send(embed=err("Dit command kun je niet beperken."))
        state = {}

        def change(r):
            ids = r["roles"].setdefault(name, [])
            if role.id in ids:
                ids.remove(role.id)
                state["added"] = False
            else:
                ids.append(role.id)
                state["added"] = True
            if not ids:
                del r["roles"][name]
        res = await self.edit(ctx.guild.id, change)
        text = f"`{name}` is nu alleen voor {role.mention} (en andere gekozen rollen)." if state["added"] else f"{role.mention} is weggehaald bij `{name}`."
        await ctx.send(embed=ok(text + self.note(res)), allowed_mentions=discord.AllowedMentions.none())

    @commands.command(name="ignore")
    async def ignore(self, ctx, channel: discord.TextChannel):
        """De bot negeert leden in dit kanaal helemaal: commands en AI (nog een keer = weer luisteren)."""
        state = {}

        def change(r):
            if channel.id in r["ignored"]:
                r["ignored"].remove(channel.id)
                state["on"] = False
            else:
                r["ignored"].append(channel.id)
                state["on"] = True
        res = await self.edit(ctx.guild.id, change)
        await ctx.send(embed=ok((f"Ik negeer leden nu in {channel.mention}." if state["on"] else f"Ik luister weer in {channel.mention}.") + self.note(res)))


async def setup(bot):
    await bot.add_cog(Restrictions(bot))
