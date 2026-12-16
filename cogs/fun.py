"""Fun: 8ball, roll, choose, ship, emoji, en define/translate via de AI van de bot."""
import hashlib
import random
import re

import discord
from discord.ext import commands

from core.utils import embed, err

# Antwoorden van de 8ball, in de stem van de bot.
EIGHTBALL = {
    "ja": ["wollah ja", "sws bro", "100%, no cap", "ja man, inshallah", "kzweer van wel", "zeker weten sahbi"],
    "nee": ["nah bro", "das cap", "wollah niet", "vergeet het maar", "nee man, tfoe", "geen kans akhi"],
    "misschien": ["kweet nie bro", "vraag later nog een keer", "kan alle kanten op", "inshallah, we zien wel", "50/50 eerlijk"],
}
CUSTOM_EMOJI = re.compile(r"<(a?):(\w+):(\d+)>")


def ship_score(a: int, b: int) -> int:
    """Altijd hetzelfde percentage voor hetzelfde stel, in welke volgorde je ze ook noemt."""
    lo, hi = sorted((a, b))
    return int(hashlib.sha256(f"{lo}:{hi}".encode()).hexdigest(), 16) % 101


def ship_line(score: int) -> str:
    for limit, text in ((20, "tfoe, dit wordt niks"), (45, "ewa, beetje moeizaam"), (70, "kan wat worden inshallah"), (90, "mashallah, mooi stel"), (101, "wollah, trouwen morgen")):
        if score < limit:
            return text
    return ""


def roll_dice(spec: str) -> tuple[list[int], int] | None:
    """'2d6', 'd20', '100' (= 1 tot 100) of '2d6+3' -> (worpen, totaal). None bij onzin."""
    m = re.fullmatch(r"(?:(\d{0,2})d)?(\d{1,6})([+-]\d{1,5})?", spec.lower().replace(" ", ""))
    if not m:
        return None
    count, sides, bonus = int(m.group(1) or 1), int(m.group(2)), int(m.group(3) or 0)
    if not 1 <= count <= 20 or sides < 2:
        return None
    rolls = [random.randint(1, sides) for _ in range(count)]
    return rolls, sum(rolls) + bonus


class Fun(commands.Cog):
    """8ball, dobbelen, kiezen, shippen, emoji vergroten, woorden opzoeken en vertalen."""

    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="8ball", aliases=["8b"])
    async def eightball(self, ctx, *, question: str):
        """Stel de 8ball een ja/nee-vraag."""
        kind = random.choices(["ja", "nee", "misschien"], weights=[4, 4, 2])[0]
        await ctx.send(embed=embed(f"🎱 **{question[:200]}**\n{random.choice(EIGHTBALL[kind])}"), allowed_mentions=discord.AllowedMentions.none())

    @commands.command(aliases=["dice"])
    async def roll(self, ctx, dice: str = "6"):
        """Gooi een dobbelsteen: roll (1-6), roll 100, roll 2d20 of roll 2d6+3."""
        result = roll_dice(dice)
        if not result:
            return await ctx.send(embed=err("Gebruik bijvoorbeeld `roll`, `roll 100`, `roll 2d20` of `roll 2d6+3` (max 20 dobbelstenen)."))
        rolls, total = result
        detail = f" ({' + '.join(map(str, rolls))})" if len(rolls) > 1 else ""
        await ctx.send(embed=embed(f"🎲 **{ctx.author.display_name}** gooit **{total}**{detail}"))

    @commands.command(aliases=["pick", "kies"])
    async def choose(self, ctx, *, options: str):
        """Laat de bot kiezen: choose pizza, shoarma, kapsalon"""
        items = [o.strip() for o in re.split(r",|\|| of ", options) if o.strip()]
        if len(items) < 2:
            return await ctx.send(embed=err("Geef minstens twee keuzes, gescheiden door een komma."))
        await ctx.send(embed=embed(f"🤔 Ik kies **{random.choice(items)[:200]}**"), allowed_mentions=discord.AllowedMentions.none())

    @commands.command()
    @commands.guild_only()
    async def ship(self, ctx, first: discord.Member, second: discord.Member = None):
        """Hoe goed passen twee mensen bij elkaar? ship @a @b (of ship @a voor jou en a)."""
        second = second or ctx.author
        if first.id == second.id:
            return await ctx.send(embed=err("Kies twee verschillende mensen."))
        score = ship_score(first.id, second.id)
        bar = "█" * round(score / 10) + "░" * (10 - round(score / 10))
        await ctx.send(embed=embed(f"💘 **{first.display_name}** × **{second.display_name}**\n`{bar}` **{score}%**\n{ship_line(score)}"))

    @commands.command(aliases=["e", "enlarge", "jumbo"])
    async def emoji(self, ctx, emoji: str):
        """Laat een eigen server-emoji groot zien."""
        m = CUSTOM_EMOJI.fullmatch(emoji.strip())
        if not m:
            return await ctx.send(embed=err("Dat werkt alleen met een eigen emoji van een server, niet met een standaard emoji."))
        animated, name, eid = m.groups()
        e = embed(title=f":{name}:")
        e.set_image(url=f"https://cdn.discordapp.com/emojis/{eid}.{'gif' if animated else 'png'}?size=512")
        await ctx.send(embed=e)

    # ---- via de AI van de bot ----
    async def ask_ai(self, ctx, system: str, user: str) -> str | None:
        ai = self.bot.get_cog("AIChat")
        if not ai or not ai.client:
            await ctx.send(embed=err("Dit command gebruikt de AI van de bot. Zet `ANTHROPIC_API_KEY` in de .env."))
            return None
        try:
            async with ctx.typing():
                return await ai.call(system, user, max_tokens=2000) or "Daar kan ik niks mee."
        except Exception:
            await ctx.send(embed=err("De AI is even niet bereikbaar, probeer het zo nog eens."))
            return None

    @commands.command(aliases=["def", "betekenis"])
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def define(self, ctx, *, word: str):
        """Wat betekent een woord? Werkt ook voor straattaal."""
        text = await self.ask_ai(
            ctx,
            "Je bent een beknopt woordenboek. Geef de betekenis van het woord of de uitdrukking in maximaal drie zinnen, "
            "in de taal van de vraag (standaard Nederlands). Is het straattaal of leenwoord, zeg dan kort uit welke taal het komt. "
            "Weet je het niet zeker, zeg dat eerlijk in plaats van te gokken. Geen opmaak, geen kopjes.",
            word[:200],
        )
        if text:
            await ctx.send(embed=embed(text[:2000], title=f"📖 {word[:100]}"), allowed_mentions=discord.AllowedMentions.none())

    @commands.command(aliases=["tr8", "vertaal"])
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def translate(self, ctx, language: str, *, text: str):
        """Vertaal een tekst: translate engels hoe gaat het met je"""
        out = await self.ask_ai(
            ctx,
            "Je bent een vertaler. Vertaal de tekst van de gebruiker naar de gevraagde taal. Geef alleen de vertaling, "
            "zonder uitleg of aanhalingstekens. Behoud de toon (informeel blijft informeel).",
            f"Doeltaal: {language[:40]}\nTekst: {text[:1500]}",
        )
        if out:
            await ctx.send(embed=embed(out[:2000], title=f"🌐 Naar {language[:40]}"), allowed_mentions=discord.AllowedMentions.none())


async def setup(bot):
    await bot.add_cog(Fun(bot))
