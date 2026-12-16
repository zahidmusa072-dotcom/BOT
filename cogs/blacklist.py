"""Blacklist: leden die de bot in deze server niet mogen gebruiken.

Wie op de blacklist staat wordt genegeerd bij prefix-commands, krijgt een privémelding bij
/-commands, en de AI praat niet met hem. Beheren kan met .blacklist of /blacklist (Manage Server).
"""
import discord
from discord import app_commands
from discord.ext import commands

from core import config
from core.utils import Blacklisted, embed, err, ok


class Blacklist(commands.Cog):
    """Blokkeer leden voor de bot: .blacklist of /blacklist add, remove en list."""

    def __init__(self, bot):
        self.bot = bot
        self._old_tree_check = None

    async def cog_load(self):
        self.bot.add_check(self.prefix_check)
        self._old_tree_check = self.bot.tree.interaction_check
        self.bot.tree.interaction_check = self.slash_check

    async def cog_unload(self):
        self.bot.remove_check(self.prefix_check)
        self.bot.tree.interaction_check = self._old_tree_check

    # ---------------- controles ----------------
    async def is_blacklisted(self, guild: discord.Guild | None, user_id: int) -> bool:
        if guild is None or user_id in config.OWNER_IDS or user_id == guild.owner_id:
            return False
        return user_id in (await self.bot.db.get(guild.id))["blacklist"]

    async def prefix_check(self, ctx: commands.Context) -> bool:
        if await self.is_blacklisted(ctx.guild, ctx.author.id):
            raise Blacklisted()
        return True

    async def slash_check(self, interaction: discord.Interaction) -> bool:
        if await self.is_blacklisted(interaction.guild, interaction.user.id):
            await interaction.response.send_message("Je staat op de blacklist en kunt de bot hier niet gebruiken.", ephemeral=True)
            return False
        return True

    # ---------------- gedeelde logica ----------------
    async def add(self, guild: discord.Guild, actor: discord.Member, member: discord.Member) -> discord.Embed:
        if member.id == actor.id:
            return err("Je kunt jezelf niet blacklisten.")
        if member.bot:
            return err("Een bot kun je niet blacklisten.")
        if member.id == guild.owner_id or member.id in config.OWNER_IDS:
            return err("De eigenaar kun je niet blacklisten.")
        if actor.id != guild.owner_id and member.top_role >= actor.top_role:
            return err("Je kunt niemand blacklisten met een gelijke of hogere rol.")
        data = await self.bot.db.get(guild.id)
        if member.id in data["blacklist"]:
            return err(f"**{member}** staat al op de blacklist.")
        data["blacklist"].append(member.id)
        await self.bot.db.save(guild.id, data)
        await self.log(guild, "Blacklist", member, actor)
        return ok(f"**{member}** staat op de blacklist en kan de bot hier niet meer gebruiken.")

    async def remove(self, guild: discord.Guild, actor: discord.Member, user: discord.abc.User) -> discord.Embed:
        data = await self.bot.db.get(guild.id)
        if user.id not in data["blacklist"]:
            return err(f"**{user}** staat niet op de blacklist.")
        data["blacklist"].remove(user.id)
        await self.bot.db.save(guild.id, data)
        await self.log(guild, "Blacklist verwijderd", user, actor)
        return ok(f"**{user}** is van de blacklist gehaald.")

    async def listing(self, guild: discord.Guild) -> discord.Embed:
        ids = (await self.bot.db.get(guild.id))["blacklist"]
        text = "\n".join(f"<@{i}> (`{i}`)" for i in ids) or "Niemand staat op de blacklist."
        return embed(text[:4000], title=f"⛔ Blacklist ({len(ids)})")

    async def log(self, guild, action: str, target, actor):
        mod = self.bot.get_cog("Moderation")
        if mod:
            await mod.modlog(guild, action, target, actor)

    # ---------------- prefix: .blacklist ----------------
    @commands.group(name="blacklist", aliases=["bl"], invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def blacklist_cmd(self, ctx):
        """Bekijk de blacklist. Subcommands: add @user, remove @user, list."""
        await ctx.send(embed=await self.listing(ctx.guild))

    @blacklist_cmd.command(name="add")
    @commands.has_permissions(manage_guild=True)
    async def bl_add(self, ctx, member: discord.Member):
        """Zet iemand op de blacklist: de bot negeert hem in deze server."""
        await ctx.send(embed=await self.add(ctx.guild, ctx.author, member))

    @blacklist_cmd.command(name="remove", aliases=["del", "rm"])
    @commands.has_permissions(manage_guild=True)
    async def bl_remove(self, ctx, user: discord.User):
        """Haal iemand van de blacklist."""
        await ctx.send(embed=await self.remove(ctx.guild, ctx.author, user))

    @blacklist_cmd.command(name="list")
    @commands.has_permissions(manage_guild=True)
    async def bl_list(self, ctx):
        """Wie staat er op de blacklist?"""
        await ctx.send(embed=await self.listing(ctx.guild))

    # ---------------- slash: /blacklist ----------------
    slash = app_commands.Group(
        name="blacklist",
        description="Blokkeer leden voor de bot in deze server",
        guild_only=True,
        default_permissions=discord.Permissions(manage_guild=True),
    )

    @slash.command(name="add", description="Zet iemand op de blacklist: de bot negeert hem in deze server")
    @app_commands.describe(lid="Wie mag de bot niet meer gebruiken?")
    async def slash_add(self, interaction: discord.Interaction, lid: discord.Member):
        await interaction.response.send_message(embed=await self.add(interaction.guild, interaction.user, lid), ephemeral=True)

    @slash.command(name="remove", description="Haal iemand van de blacklist")
    @app_commands.describe(lid="Wie mag de bot weer gebruiken?")
    async def slash_remove(self, interaction: discord.Interaction, lid: discord.User):
        await interaction.response.send_message(embed=await self.remove(interaction.guild, interaction.user, lid), ephemeral=True)

    @slash.command(name="list", description="Bekijk wie er op de blacklist staat")
    async def slash_list(self, interaction: discord.Interaction):
        await interaction.response.send_message(embed=await self.listing(interaction.guild), ephemeral=True)


async def setup(bot):
    await bot.add_cog(Blacklist(bot))
