"""Last.fm: laat zien wat je luistert. Nodig: LASTFM_API_KEY in de .env (gratis via last.fm/api)."""
import aiohttp
import discord
from discord.ext import commands

from core import config
from core.utils import UserError, embed, ok

API = "https://ws.audioscrobbler.com/2.0/"
PERIODS = {"7d": "7day", "week": "7day", "1m": "1month", "maand": "1month", "month": "1month", "3m": "3month", "6m": "6month", "1y": "12month", "jaar": "12month", "year": "12month", "all": "overall", "alltime": "overall"}
C_LASTFM = 0xD51007


class LastFMError(UserError):
    pass


class LastFM(commands.Cog):
    """Last.fm: `lastfm set <naam>`, daarna `fm` voor wat je nu luistert."""

    def __init__(self, bot):
        self.bot = bot

    async def api(self, method: str, **params) -> dict:
        if not config.LASTFM_API_KEY:
            raise LastFMError("Last.fm staat niet aan: zet `LASTFM_API_KEY` in de .env (gratis key via last.fm/api).")
        params.update(method=method, api_key=config.LASTFM_API_KEY, format="json")
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
                async with session.get(API, params=params) as r:
                    data = await r.json(content_type=None)
        except Exception:
            raise LastFMError("Last.fm is even niet bereikbaar.")
        if not isinstance(data, dict) or "error" in data:
            raise LastFMError(str((data or {}).get("message", "Onbekende fout van Last.fm.")) if isinstance(data, dict) else "Onbekende fout van Last.fm.")
        return data

    async def username(self, ctx, member: discord.abc.User | None) -> str:
        user = member or ctx.author
        row = await self.bot.db.fetchone("SELECT username FROM lastfm WHERE user_id = ?", user.id)
        if not row:
            who = "Je hebt" if user.id == ctx.author.id else f"**{user.display_name}** heeft"
            raise LastFMError(f"{who} nog geen Last.fm-naam ingesteld. Gebruik `{ctx.clean_prefix}lastfm set <naam>`.")
        return row["username"]

    @commands.group(name="lastfm", aliases=["lf"], invoke_without_command=True)
    async def lastfm(self, ctx):
        """Last.fm koppelen: `lastfm set <naam>` en `lastfm unset`."""
        row = await self.bot.db.fetchone("SELECT username FROM lastfm WHERE user_id = ?", ctx.author.id)
        p = ctx.clean_prefix
        text = f"Gekoppeld aan **{row['username']}**." if row else "Nog niet gekoppeld."
        await ctx.send(embed=embed(f"{text}\n`{p}lastfm set <naam>` · `{p}fm` · `{p}topartists [7d|1m|1y|all]`", title="🎵 Last.fm"))

    @lastfm.command(name="set", aliases=["link"])
    async def lf_set(self, ctx, username: str):
        """Koppel je Last.fm-naam."""
        data = await self.api("user.getinfo", user=username)
        name = data.get("user", {}).get("name", username)
        await self.bot.db.execute("INSERT OR REPLACE INTO lastfm (user_id, username) VALUES (?, ?)", ctx.author.id, name)
        await ctx.send(embed=ok(f"Last.fm gekoppeld aan **{name}**."))

    @lastfm.command(name="unset", aliases=["unlink", "remove"])
    async def lf_unset(self, ctx):
        """Ontkoppel je Last.fm-naam."""
        await self.bot.db.execute("DELETE FROM lastfm WHERE user_id = ?", ctx.author.id)
        await ctx.send(embed=ok("Last.fm ontkoppeld."))

    @commands.command(aliases=["np", "nowplaying"])
    @commands.cooldown(1, 3, commands.BucketType.user)
    async def fm(self, ctx, member: discord.Member = None):
        """Wat je nu luistert (of je laatste nummer)."""
        name = await self.username(ctx, member)
        data = await self.api("user.getrecenttracks", user=name, limit=1)
        tracks = data.get("recenttracks", {}).get("track", [])
        if isinstance(tracks, dict):
            tracks = [tracks]
        if not tracks:
            raise LastFMError(f"**{name}** heeft nog niks geluisterd.")
        t = tracks[0]
        playing = t.get("@attr", {}).get("nowplaying") == "true"
        artist, album = t.get("artist", {}).get("#text", "?"), t.get("album", {}).get("#text", "")
        e = discord.Embed(color=C_LASTFM, description=f"**[{t.get('name', '?')}]({t.get('url', '')})**\n{artist}" + (f" · *{album}*" if album else ""))
        e.set_author(name=f"{'Luistert nu' if playing else 'Laatst geluisterd'} · {name}", icon_url=(member or ctx.author).display_avatar.url)
        image = next((i.get("#text") for i in reversed(t.get("image", [])) if i.get("#text")), None)
        if image:
            e.set_thumbnail(url=image)
        total = data.get("recenttracks", {}).get("@attr", {}).get("total")
        if total:
            e.set_footer(text=f"{int(total):,} scrobbles")
        await ctx.send(embed=e)

    @commands.command(aliases=["ta", "topartist"])
    @commands.cooldown(1, 3, commands.BucketType.user)
    async def topartists(self, ctx, period: str = "7d"):
        """Je meest geluisterde artiesten: topartists 7d, 1m, 3m, 6m, 1y of all."""
        api_period = PERIODS.get(period.lower())
        if not api_period:
            raise LastFMError("Kies een periode: `7d`, `1m`, `3m`, `6m`, `1y` of `all`.")
        name = await self.username(ctx, None)
        data = await self.api("user.gettopartists", user=name, period=api_period, limit=10)
        artists = data.get("topartists", {}).get("artist", [])
        lines = [f"`#{i}` **{a.get('name', '?')}** · {int(a.get('playcount', 0)):,} plays" for i, a in enumerate(artists, 1)]
        e = discord.Embed(color=C_LASTFM, title=f"Top artiesten van {name} ({period})", description="\n".join(lines) or "Geen gegevens voor deze periode.")
        await ctx.send(embed=e)


async def setup(bot):
    await bot.add_cog(LastFM(bot))
