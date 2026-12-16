"""Media: gif, pic en wallpaper zoeken. Alleen nette (SFW) resultaten.

- wallpaper: Wallhaven, werkt zonder sleutel
- pic: Openverse (vrij te gebruiken foto's), werkt zonder sleutel
- gif: Giphy, heeft een gratis GIPHY_API_KEY nodig in de .env
"""
import random

import aiohttp
import discord
from discord.ext import commands

from core import config
from core.utils import UserError

C_LIME = 0xC6F36B
HEADERS = {"User-Agent": "discord-bot"}


async def fetch_json(url: str, params: dict) -> dict:
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12), headers=HEADERS) as session:
            async with session.get(url, params=params) as r:
                if r.status == 429:
                    raise UserError("Te veel zoekopdrachten achter elkaar. Probeer het over een minuut opnieuw.")
                if r.status in (401, 403):
                    raise UserError("De sleutel voor deze dienst klopt niet. Controleer de .env.")
                if r.status != 200:
                    raise UserError("De zoekdienst gaf een fout. Probeer het zo nog eens.")
                return await r.json(content_type=None)
    except UserError:
        raise
    except Exception:
        raise UserError("De zoekdienst is even niet bereikbaar.")


# Elke zoekfunctie geeft een lijst van {"image": url, "link": pagina, "caption": tekst}.
async def search_wallpapers(query: str) -> list[dict]:
    data = await fetch_json("https://wallhaven.cc/api/v1/search", {
        "q": query, "purity": "100", "categories": "110", "sorting": "relevance", "atleast": "1920x1080",
    })
    return [
        {"image": w["path"], "link": w.get("url", ""), "caption": f"{w.get('resolution', '')} · Wallhaven"}
        for w in data.get("data", []) if w.get("path")
    ]


async def search_pics(query: str) -> list[dict]:
    data = await fetch_json("https://api.openverse.org/v1/images/", {"q": query, "page_size": "20", "mature": "false"})
    out = []
    for p in data.get("results", []):
        if not p.get("url"):
            continue
        by = f"door {p['creator']}" if p.get("creator") else ""
        lic = f"CC {p['license'].upper()}" if p.get("license") else ""
        out.append({"image": p["url"], "link": p.get("foreign_landing_url", ""), "caption": " · ".join(x for x in (by, lic, "Openverse") if x)})
    return out


async def search_gifs(query: str) -> list[dict]:
    if not config.GIPHY_API_KEY:
        raise UserError("GIFs staan niet aan: zet een gratis `GIPHY_API_KEY` in de .env (developers.giphy.com).")
    data = await fetch_json("https://api.giphy.com/v1/gifs/search", {
        "api_key": config.GIPHY_API_KEY, "q": query, "limit": "25", "rating": "pg", "lang": "nl",
    })
    out = []
    for g in data.get("data", []):
        url = g.get("images", {}).get("original", {}).get("url")
        if url:
            out.append({"image": url, "link": g.get("url", ""), "caption": "Powered by GIPHY"})
    return out


class MediaView(discord.ui.View):
    """Bladeren door de resultaten. Alleen degene die zocht kan klikken."""

    def __init__(self, author_id: int, title: str, results: list[dict]):
        super().__init__(timeout=120)
        self.author_id, self.title, self.results = author_id, title, results
        self.index = 0
        self.message: discord.Message | None = None
        if len(results) < 2:
            self.next.disabled = True

    def embed(self) -> discord.Embed:
        r = self.results[self.index]
        e = discord.Embed(title=self.title[:250], url=r["link"] or None, color=C_LIME)
        e.set_image(url=r["image"])
        e.set_footer(text=f"{self.index + 1}/{len(self.results)} · {r['caption']}"[:200])
        return e

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Zoek zelf iets met hetzelfde command.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Volgende", emoji="➡️", style=discord.ButtonStyle.secondary)
    async def next(self, interaction: discord.Interaction, _):
        self.index = (self.index + 1) % len(self.results)
        await interaction.response.edit_message(embed=self.embed(), view=self)

    async def on_timeout(self):
        self.next.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


class Media(commands.Cog):
    """Zoek een gif, een foto of een wallpaper."""

    def __init__(self, bot):
        self.bot = bot

    async def show(self, ctx, kind: str, query: str, search):
        async with ctx.typing():
            results = await search(query[:100])
        if not results:
            raise UserError(f"Niks gevonden voor **{query[:100]}**.")
        random.shuffle(results)  # elke keer een andere eerste
        view = MediaView(ctx.author.id, f"{kind}: {query}", results)
        view.message = await ctx.send(embed=view.embed(), view=view)

    @commands.command()
    @commands.cooldown(1, 4, commands.BucketType.user)
    async def gif(self, ctx, *, query: str):
        """Zoek een gif. Voorbeeld: gif blije kat"""
        await self.show(ctx, "GIF", query, search_gifs)

    @commands.command(aliases=["image", "img", "foto"])
    @commands.cooldown(1, 4, commands.BucketType.user)
    async def pic(self, ctx, *, query: str):
        """Zoek een foto. Voorbeeld: pic amsterdam"""
        await self.show(ctx, "Foto", query, search_pics)

    @commands.command(aliases=["wp", "achtergrond"])
    @commands.cooldown(1, 4, commands.BucketType.user)
    async def wallpaper(self, ctx, *, query: str):
        """Zoek een wallpaper (minstens 1920x1080). Voorbeeld: wallpaper bergen"""
        await self.show(ctx, "Wallpaper", query, search_wallpapers)


async def setup(bot):
    await bot.add_cog(Media(bot))
