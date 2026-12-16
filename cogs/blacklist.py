"""Blacklist: leden die de bot in deze server niet mogen gebruiken.

Wie op de blacklist staat wordt genegeerd bij prefix-commands, krijgt een privémelding bij
/-commands, en de AI praat niet met hem. Beheren kan met .blacklist of /blacklist (Manage Server).
"""
import discord
from discord import app_commands
from discord.ext import commands

from core import config
from core.utils import Blacklisted, embed, err, ok


class RemoveSelect(discord.ui.Select):
    """Menu onder de blacklist: kies wie eraf mag."""

    def __init__(self, cog: "Blacklist", guild: discord.Guild, ids: list[int]):
        options = []
        for i in ids[:25]:
            m = guild.get_member(i) or cog.bot.get_user(i)
            options.append(discord.SelectOption(label=(str(m) if m else f"Onbekend ({i})")[:100], value=str(i),
                                                description=f"ID {i}", emoji="🔓"))
        super().__init__(placeholder="Haal iemand van de blacklist…", min_values=1, max_values=len(options), options=options)
        self.cog = cog

    async def callback(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.manage_guild:
            return await interaction.response.send_message(embed=err("Je hebt Manage Server nodig."), ephemeral=True)
        current = set((await self.cog.bot.db.get(interaction.guild.id))["blacklist"])
        names = []
        for value in map(int, self.values):
            if value in current:  # kan al door iemand anders verwijderd zijn
                await self.cog.remove(interaction.guild, interaction.user, discord.Object(value))
                names.append(f"<@{value}>")
        e, view = await self.cog.listing_view(interaction.guild)
        await interaction.response.edit_message(embed=e, view=view)
        if names:
            await interaction.followup.send(embed=ok(f"{', '.join(names)} has been unblacklisted."), ephemeral=True)


class ListView(discord.ui.View):
    def __init__(self, cog: "Blacklist", guild: discord.Guild, ids: list[int]):
        super().__init__(timeout=300)
        self.add_item(RemoveSelect(cog, guild, ids))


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
        return ok(f"**{member}** has been blacklisted.")

    async def remove(self, guild: discord.Guild, actor: discord.Member, user: discord.abc.User) -> discord.Embed:
        data = await self.bot.db.get(guild.id)
        if isinstance(user, discord.Object):
            try:
                user = self.bot.get_user(user.id) or await self.bot.fetch_user(user.id)
            except discord.HTTPException:
                pass  # account bestaat niet meer: dan alleen het id
        if user.id not in data["blacklist"]:
            return err(f"**{user}** staat niet op de blacklist.")
        data["blacklist"].remove(user.id)
        await self.bot.db.save(guild.id, data)
        await self.log(guild, "Blacklist verwijderd", user, actor)
        return ok(f"**{user}** has been unblacklisted.")

    async def listing(self, guild: discord.Guild) -> discord.Embed:
        ids = (await self.bot.db.get(guild.id))["blacklist"]
        text = "\n".join(f"<@{i}> (`{i}`)" for i in ids) or "Niemand staat op de blacklist."
        return embed(text[:4000], title=f"⛔ Blacklist ({len(ids)})")

    async def listing_view(self, guild: discord.Guild) -> tuple[discord.Embed, discord.ui.View | None]:
        """De lijst + een menu om mensen eraf te halen (als er iemand op staat)."""
        ids = (await self.bot.db.get(guild.id))["blacklist"]
        return await self.listing(guild), (ListView(self, guild, ids) if ids else None)

    async def log(self, guild, action: str, target, actor):
        mod = self.bot.get_cog("Moderation")
        if mod:
            await mod.modlog(guild, action, target, actor)

    # ---------------- prefix: .blacklist ----------------
    @commands.group(name="blacklist", aliases=["bl"], invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def blacklist_cmd(self, ctx):
        """Bekijk de blacklist (met een menu om mensen eraf te halen). Subcommands: add @user, remove @user, list."""
        e, view = await self.listing_view(ctx.guild)
        await ctx.send(embed=e, view=view)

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
        """Wie staat er op de blacklist? Met een menu om mensen eraf te halen."""
        e, view = await self.listing_view(ctx.guild)
        await ctx.send(embed=e, view=view)

    @commands.command(name="unblacklist", aliases=["ubl", "unbl"])
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def unblacklist(self, ctx, user: discord.User):
        """Haal iemand van de blacklist (zelfde als .blacklist remove)."""
        await ctx.send(embed=await self.remove(ctx.guild, ctx.author, user))

    @app_commands.command(name="unblacklist", description="Haal iemand van de blacklist")
    @app_commands.describe(lid="Wie mag de bot weer gebruiken?")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def unblacklist_slash(self, interaction: discord.Interaction, lid: discord.User):
        await interaction.response.send_message(embed=await self.remove(interaction.guild, interaction.user, lid), ephemeral=True)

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
        e, view = await self.listing_view(interaction.guild)
        await interaction.response.send_message(embed=e, view=view or discord.utils.MISSING, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Blacklist(bot))
