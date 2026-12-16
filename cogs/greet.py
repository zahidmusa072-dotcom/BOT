"""Welkom & automatisch: autorole, welkom-, afscheid- en boostberichten, en autoresponders."""
import discord
from discord.ext import commands

from core.utils import embed, err, ok

KINDS = {"welcome": "Welkom", "goodbye": "Afscheid", "boost": "Boost"}
VARS = "`{user}` naam · `{user.mention}` mention · `{user.name}` gebruikersnaam · `{guild.name}` server · `{guild.count}` aantal leden"


def render(template: str, member: discord.Member) -> str:
    """Vult de variabelen in. Onbekende {dingen} blijven gewoon staan."""
    values = {
        "{user.mention}": member.mention,
        "{user.name}": member.name,
        "{user}": member.display_name,
        "{guild.name}": member.guild.name,
        "{guild.count}": str(member.guild.member_count),
    }
    for key, value in values.items():
        template = template.replace(key, value)
    return template[:2000]


def match_trigger(triggers: dict, content: str) -> str | None:
    """Het antwoord bij een bericht: exact gelijk aan de trigger, of bij een *trigger ook ergens in het bericht."""
    text = content.lower().strip()
    for trigger, response in triggers.items():
        if trigger.startswith("*"):
            if trigger[1:] in text:
                return response
        elif text == trigger:
            return response
    return None


class Greet(commands.Cog):
    """Autorole, welkom/afscheid/boost-berichten en autoresponders."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_check(self, ctx):
        if not ctx.guild:
            raise commands.NoPrivateMessage()
        if not ctx.author.guild_permissions.manage_guild:
            raise commands.MissingPermissions(["manage_guild"])
        return True

    # ---------------- autorole ----------------
    @commands.group(name="autorole", invoke_without_command=True)
    async def autorole(self, ctx, role: discord.Role = None):
        """Rollen die nieuwe leden meteen krijgen. `autorole @rol` voegt toe of haalt weg, zonder rol zie je de lijst."""
        data = await self.bot.db.get(ctx.guild.id)
        if role is None:
            text = " ".join(f"<@&{r}>" for r in data["autoroles"]) or "Geen autoroles ingesteld."
            return await ctx.send(embed=embed(text, title="Autoroles"), allowed_mentions=discord.AllowedMentions.none())
        if role >= ctx.guild.me.top_role or role.managed or role.is_default():
            return await ctx.send(embed=err("Die rol kan ik niet geven (hij staat boven mij of is van een bot)."))
        if role.id in data["autoroles"]:
            data["autoroles"].remove(role.id)
            text = f"{role.mention} is geen autorole meer."
        else:
            data["autoroles"].append(role.id)
            text = f"Nieuwe leden krijgen nu {role.mention}."
        await self.bot.db.save(ctx.guild.id, data)
        await ctx.send(embed=ok(text), allowed_mentions=discord.AllowedMentions.none())

    # ---------------- berichten ----------------
    async def configure(self, ctx, kind: str, channel, message: str):
        data = await self.bot.db.get(ctx.guild.id)
        g = data["greet"][kind]
        label = KINDS[kind]
        if channel is None and not message:
            where = f"<#{g['channel']}>" if g["channel"] else "uit"
            e = embed(title=f"{label}bericht")
            e.add_field(name="Kanaal", value=where)
            e.add_field(name="Bericht", value=g["message"] or "-", inline=False)
            e.add_field(name="Variabelen", value=VARS, inline=False)
            e.set_footer(text=f"{ctx.clean_prefix}{kind} #kanaal <bericht> • {ctx.clean_prefix}{kind} off • {ctx.clean_prefix}{kind} test")
            return await ctx.send(embed=e)
        if channel is None:
            return await ctx.send(embed=err(f"Gebruik: `{ctx.clean_prefix}{kind} #kanaal <bericht>`"))
        if not message:
            return await ctx.send(embed=err("Geef ook het bericht mee. " + VARS))
        g["channel"], g["message"] = channel.id, message[:1500]
        await self.bot.db.save(ctx.guild.id, data)
        await ctx.send(embed=ok(f"{label}bericht ingesteld in {channel.mention}. Voorbeeld:\n{render(g['message'], ctx.author)}"), allowed_mentions=discord.AllowedMentions.none())

    async def turn_off(self, ctx, kind: str):
        data = await self.bot.db.get(ctx.guild.id)
        data["greet"][kind] = {"channel": None, "message": ""}
        await self.bot.db.save(ctx.guild.id, data)
        await ctx.send(embed=ok(f"{KINDS[kind]}bericht uitgezet."))

    async def send_kind(self, member: discord.Member, kind: str) -> bool:
        g = (await self.bot.db.get(member.guild.id))["greet"][kind]
        channel = member.guild.get_channel(g["channel"] or 0)
        if not channel or not g["message"]:
            return False
        try:
            await channel.send(render(g["message"], member), allowed_mentions=discord.AllowedMentions(users=[member]))
        except discord.HTTPException:
            return False
        return True

    def _make(kind: str):  # noqa: N805  (hulpje dat de drie groepen bouwt)
        @commands.group(name=kind, invoke_without_command=True)
        async def group(self, ctx, channel: discord.TextChannel = None, *, message: str = ""):
            await self.configure(ctx, kind, channel, message)

        group.help = f"{KINDS[kind]}bericht instellen: {kind} #kanaal <bericht>. Ook: {kind} off en {kind} test."

        @group.command(name="off", aliases=["uit"])
        async def off(self, ctx):
            await self.turn_off(ctx, kind)

        off.help = f"Zet het {KINDS[kind].lower()}bericht uit."

        @group.command(name="test")
        async def test(self, ctx):
            if not await self.send_kind(ctx.author, kind):
                await ctx.send(embed=err("Nog niet ingesteld."))

        test.help = "Stuur het bericht als test, met jou als lid."
        return group, off, test

    # Ook de subcommands moeten als attribuut op de class staan, anders koppelt discord.py ze niet aan dit onderdeel.
    welcome, welcome_off, welcome_test = _make("welcome")
    goodbye, goodbye_off, goodbye_test = _make("goodbye")
    boost, boost_off, boost_test = _make("boost")
    del _make

    # ---------------- autoresponder ----------------
    @commands.group(name="autoresponder", aliases=["ar"], invoke_without_command=True)
    async def autoresponder(self, ctx):
        """Automatische antwoorden. `ar add trigger, antwoord`, `ar remove trigger`. Een trigger met * ervoor matcht ook midden in een bericht."""
        ars = (await self.bot.db.get(ctx.guild.id))["autoresponders"]
        text = "\n".join(f"`{t}` → {r[:80]}" for t, r in sorted(ars.items())) or "Nog geen autoresponders."
        await ctx.send(embed=embed(text[:4000], title=f"Autoresponders ({len(ars)})"))

    @autoresponder.command(name="add")
    async def ar_add(self, ctx, *, text: str):
        """Voeg toe: ar add trigger, antwoord"""
        if "," not in text:
            return await ctx.send(embed=err(f"Gebruik: `{ctx.clean_prefix}ar add trigger, antwoord`"))
        trigger, response = (part.strip() for part in text.split(",", 1))
        trigger = trigger.lower()[:60]
        if not trigger.strip("*") or not response:
            return await ctx.send(embed=err("De trigger en het antwoord mogen niet leeg zijn."))
        data = await self.bot.db.get(ctx.guild.id)
        if trigger not in data["autoresponders"] and len(data["autoresponders"]) >= 50:
            return await ctx.send(embed=err("Maximaal 50 autoresponders."))
        data["autoresponders"][trigger] = response[:500]
        await self.bot.db.save(ctx.guild.id, data)
        await ctx.send(embed=ok(f"Autoresponder toegevoegd: `{trigger}`"))

    @autoresponder.command(name="remove", aliases=["del", "rm"])
    async def ar_remove(self, ctx, *, trigger: str):
        """Haal een autoresponder weg."""
        data = await self.bot.db.get(ctx.guild.id)
        if data["autoresponders"].pop(trigger.lower().strip(), None) is None:
            return await ctx.send(embed=err(f"`{trigger}` bestaat niet."))
        await self.bot.db.save(ctx.guild.id, data)
        await ctx.send(embed=ok(f"Autoresponder `{trigger}` verwijderd."))

    # ---------------- listeners ----------------
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        data = await self.bot.db.get(member.guild.id)
        if not member.bot:
            roles = [r for r in (member.guild.get_role(i) for i in data["autoroles"]) if r and r < member.guild.me.top_role]
            if roles:
                try:
                    await member.add_roles(*roles, reason="Autorole")
                except discord.HTTPException:
                    pass
        await self.send_kind(member, "welcome")

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        await self.send_kind(member, "goodbye")

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        if before.premium_since is None and after.premium_since is not None:
            await self.send_kind(after, "boost")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or message.author.bot or not message.content:
            return
        data = await self.bot.db.get(message.guild.id)
        if not data["autoresponders"] or message.author.id in data["blacklist"]:
            return
        restrictions = self.bot.get_cog("Restrictions")
        if restrictions and await restrictions.ignores(message):
            return
        response = match_trigger(data["autoresponders"], message.content)
        if response:
            try:
                await message.channel.send(render(response, message.author), allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass


async def setup(bot):
    await bot.add_cog(Greet(bot))
