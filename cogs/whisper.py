"""Whisper: spraakberichten omzetten naar tekst + anoniem 'fluisteren' naar iemand."""
import asyncio
import io
import threading
import time

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from core import config
from core.utils import embed, err, ok

_local_model = None
_model_lock = threading.Lock()
MAX_AUDIO_BYTES = 25 * 1024 * 1024  # limiet van de OpenAI Whisper API


def _local_transcribe(data: bytes) -> str:
    global _local_model
    from faster_whisper import WhisperModel  # optioneel: pip install faster-whisper

    with _model_lock:
        if _local_model is None:
            _local_model = WhisperModel(config.WHISPER_LOCAL_MODEL, device="cpu", compute_type="int8")
    segments, _ = _local_model.transcribe(io.BytesIO(data))
    return " ".join(s.text.strip() for s in segments)


WHISPER_SCHEMA = """
CREATE TABLE IF NOT EXISTS whispers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER, from_id INTEGER, to_id INTEGER, origin_id INTEGER, created_at INTEGER
);
"""
REPLY_COOLDOWN = 10  # seconden tussen twee reacties


class ReplyModal(discord.ui.Modal, title="Reageer op de whisper"):
    text = discord.ui.TextInput(label="Je bericht", style=discord.TextStyle.paragraph, max_length=2000)

    def __init__(self, cog: "Whisper", row):
        super().__init__()
        self.cog, self.row = cog, row

    async def on_submit(self, interaction: discord.Interaction):
        problem = await self.cog.reply(interaction.user, self.row, self.text.value)
        await interaction.response.send_message(embed=err(problem) if problem else ok("Je reactie is verstuurd."), ephemeral=True)


class ReplyButton(discord.ui.DynamicItem[discord.ui.Button], template=r"whisper:reply:(?P<id>[0-9]+)"):
    """De knop 'Reageer' onder een whisper. Blijft werken na een herstart (het id zit in de knop)."""

    def __init__(self, whisper_id: int):
        super().__init__(discord.ui.Button(label="Reageer", emoji="💬", style=discord.ButtonStyle.secondary,
                                           custom_id=f"whisper:reply:{whisper_id}"))
        self.whisper_id = whisper_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["id"]))

    async def callback(self, interaction: discord.Interaction):
        cog = interaction.client.get_cog("Whisper")
        row = await interaction.client.db.fetchone("SELECT * FROM whispers WHERE id=?", self.whisper_id) if cog else None
        if not row:
            return await interaction.response.send_message(embed=err("Deze whisper bestaat niet meer."), ephemeral=True)
        if row["to_id"] != interaction.user.id:
            return await interaction.response.send_message(embed=err("Deze knop is niet voor jou."), ephemeral=True)
        await interaction.response.send_modal(ReplyModal(cog, row))


class Whisper(commands.Cog):
    """Spraakberichten transcriberen (Whisper) en anoniem fluisteren."""

    def __init__(self, bot):
        self.bot = bot
        self.last_reply: dict[int, float] = {}

    async def cog_load(self):
        await self.bot.db.conn.executescript(WHISPER_SCHEMA)
        await self.bot.db.conn.commit()
        self.bot.add_dynamic_items(ReplyButton)

    async def cog_unload(self):
        self.bot.remove_dynamic_items(ReplyButton)

    async def reply(self, user: discord.abc.User, row, message: str) -> str | None:
        """Iemand reageert (via de knop) op een whisper die hij kreeg."""
        if time.monotonic() - self.last_reply.get(user.id, 0) < REPLY_COOLDOWN:
            return "Rustig aan, wacht even met je volgende reactie."
        guild = self.bot.get_guild(row["guild_id"])
        if not guild:
            return "Die server kan ik niet meer vinden."
        bl = self.bot.get_cog("Blacklist")
        if bl and await bl.is_blacklisted(guild, user.id):
            return "Je staat op de blacklist en kunt de bot hier niet gebruiken."
        target = guild.get_member(row["from_id"])
        if not target:
            return "Die persoon zit niet meer in de server."
        problem = await self.send_whisper(guild, user, target, message, origin_id=row["origin_id"])
        if not problem:
            self.last_reply[user.id] = time.monotonic()
        return problem

    async def transcribe(self, attachment: discord.Attachment) -> str:
        if attachment.size > MAX_AUDIO_BYTES:
            raise RuntimeError("bestand is te groot (max 25 MB).")
        data = await attachment.read()
        if config.OPENAI_API_KEY:
            form = aiohttp.FormData()
            form.add_field("file", data, filename=attachment.filename or "voice.ogg", content_type=attachment.content_type or "audio/ogg")
            form.add_field("model", "whisper-1")
            async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=120)) as s:
                async with s.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    data=form,
                    headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
                    timeout=aiohttp.ClientTimeout(total=120),
                ) as r:
                    try:
                        body = await r.json(content_type=None)
                    except ValueError:
                        body = None
                    if not isinstance(body, dict):
                        raise RuntimeError(f"onverwacht antwoord van OpenAI (HTTP {r.status})")
                    if r.status != 200:
                        raise RuntimeError((body.get("error") or {}).get("message", f"HTTP {r.status}"))
                    return (body.get("text") or "").strip()
        try:
            return await asyncio.to_thread(_local_transcribe, data)
        except ImportError:
            raise RuntimeError("Geen Whisper beschikbaar: zet OPENAI_API_KEY in .env of installeer `faster-whisper`.")

    @staticmethod
    def find_audio(message: discord.Message) -> discord.Attachment | None:
        for a in message.attachments:
            if a.is_voice_message() or (a.content_type or "").startswith(("audio/", "video/")):
                return a
        return None

    async def reply_transcript(self, message: discord.Message, attachment: discord.Attachment):
        async with message.channel.typing():
            try:
                text = await self.transcribe(attachment)
            except Exception as e:
                return await message.reply(embed=err(f"Transcriberen mislukt: {e}"), mention_author=False)
        e = embed(text[:4000] or "*(geen spraak gehoord)*", title="🎙️ Transcriptie")
        e.set_author(name=message.author.display_name, icon_url=message.author.display_avatar.url)
        await message.reply(embed=e, mention_author=False)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or message.author.bot or not message.flags.voice:
            return
        s = (await self.bot.db.get(message.guild.id))["whisper"]
        if s["auto_transcribe"] and (a := self.find_audio(message)):
            await self.reply_transcript(message, a)

    @commands.command(name="transcribe", aliases=["tr", "stt"])
    async def transcribe_cmd(self, ctx):
        """Reply op een spraakbericht met .transcribe om het als tekst te zien."""
        target = ctx.message
        ref = ctx.message.reference
        if ref and ref.message_id:
            if isinstance(ref.resolved, discord.Message):
                target = ref.resolved
            else:
                try:
                    target = await ctx.channel.fetch_message(ref.message_id)
                except discord.HTTPException:
                    return await ctx.send(embed=err("Kon het bericht waarop je replyt niet vinden."))
        a = self.find_audio(target)
        if not a:
            return await ctx.send(embed=err("Reply op een spraakbericht of audiobestand."))
        await self.reply_transcript(target, a)

    @commands.command()
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def autotranscribe(self, ctx, state: bool = None):
        """Spraakberichten automatisch transcriberen (aan/uit)."""
        s = (await self.bot.db.get(ctx.guild.id))["whisper"]
        state = (not s["auto_transcribe"]) if state is None else state
        await self.bot.db.update(ctx.guild.id, "whisper", auto_transcribe=state)
        await ctx.send(embed=ok(f"Auto-transcriptie **{'aan' if state else 'uit'}**."))

    async def send_whisper(self, guild: discord.Guild, author: discord.abc.User, member: discord.Member, message: str,
                           origin_id: int | None = None) -> str | None:
        """Stuurt het bericht via DM met een knop 'Reageer', en logt het voor staff.
        origin_id = wie de whisper begon: die blijft anoniem, ook in de reacties heen en weer.
        Geeft een foutmelding terug als het niet lukt."""
        if member.bot:
            return "Je kunt niet fluisteren naar een bot."
        if member.id == author.id:
            return "Je kunt niet naar jezelf fluisteren."
        is_reply = origin_id is not None
        origin_id = origin_id or author.id
        anonymous = author.id == origin_id  # wie begon blijft anoniem
        cur = await self.bot.db.conn.execute(
            "INSERT INTO whispers (guild_id, from_id, to_id, origin_id, created_at) VALUES (?,?,?,?,?)",
            (guild.id, author.id, member.id, origin_id, int(time.time())),
        )
        await self.bot.db.conn.commit()
        whisper_id = cur.lastrowid
        if anonymous:
            e = embed(message[:2000], title=f"🤫 De fluisteraar reageert ({guild.name})" if is_reply
                      else f"🤫 Iemand fluistert je iets toe vanuit {guild.name}")
        else:
            e = embed(message[:2000], title=f"💬 {author.display_name} reageert op je whisper")
            e.set_author(name=f"{author.display_name} • {guild.name}", icon_url=author.display_avatar.url)
        e.set_footer(text="Druk op Reageer om terug te schrijven")
        view = discord.ui.View(timeout=None)
        view.add_item(ReplyButton(whisper_id))
        try:
            await member.send(embed=e, view=view)
        except discord.HTTPException:
            await self.bot.db.execute("DELETE FROM whispers WHERE id=?", whisper_id)
            return "Die persoon heeft DMs uit staan."
        s = await self.bot.db.get(guild.id)
        log = guild.get_channel(s["modlog_channel"] or 0)
        if log:
            le = embed(message[:1000], title="💬 Whisper reactie" if is_reply else "🤫 Whisper log")
            le.add_field(name="Van", value=f"{author} (`{author.id}`)")
            le.add_field(name="Naar", value=f"{member} (`{member.id}`)")
            try:
                await log.send(embed=le)
            except discord.HTTPException:
                pass
        return None

    @commands.command(aliases=["fluister", "w"])
    @commands.guild_only()
    @commands.cooldown(1, 30, commands.BucketType.user)
    async def whisper(self, ctx, member: discord.Member, *, message: str):
        """Stuur iemand anoniem een bericht via DM (staff kan dit in de modlog zien). Kan ook met /whisper."""
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass
        problem = await self.send_whisper(ctx.guild, ctx.author, member, message)
        if problem:
            return await ctx.send(embed=err(problem), delete_after=5)
        await ctx.send(embed=ok(f"Gefluisterd naar {member.display_name}."), delete_after=5)

    @app_commands.command(name="whisper", description="Stuur iemand anoniem een bericht via DM (staff kan zien van wie het komt)")
    @app_commands.describe(lid="Naar wie wil je fluisteren?", bericht="Wat wil je zeggen?")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 30)
    async def whisper_slash(self, interaction: discord.Interaction, lid: discord.Member, bericht: app_commands.Range[str, 1, 2000]):
        # Bij een /-command ziet niemand in het kanaal dat je iets stuurt: het antwoord is alleen voor jou.
        await interaction.response.defer(ephemeral=True)
        problem = await self.send_whisper(interaction.guild, interaction.user, lid, bericht)
        await interaction.followup.send(embed=err(problem) if problem else ok(f"Gefluisterd naar {lid.display_name}."), ephemeral=True)

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandOnCooldown):
            msg = f"Rustig aan! Probeer opnieuw over {error.retry_after:.0f}s."
            if interaction.response.is_done():
                return await interaction.followup.send(embed=err(msg), ephemeral=True)
            return await interaction.response.send_message(embed=err(msg), ephemeral=True)
        raise error


async def setup(bot):
    await bot.add_cog(Whisper(bot))
