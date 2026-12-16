"""Whisper: spraakberichten omzetten naar tekst + anoniem 'fluisteren' naar iemand."""
import asyncio
import io

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from core import config
from core.utils import embed, err, ok

_local_model = None


def _local_transcribe(data: bytes) -> str:
    global _local_model
    from faster_whisper import WhisperModel  # optioneel: pip install faster-whisper

    if _local_model is None:
        _local_model = WhisperModel(config.WHISPER_LOCAL_MODEL, device="cpu", compute_type="int8")
    segments, _ = _local_model.transcribe(io.BytesIO(data))
    return " ".join(s.text.strip() for s in segments)


class Whisper(commands.Cog):
    """Spraakberichten transcriberen (Whisper) en anoniem fluisteren."""

    def __init__(self, bot):
        self.bot = bot

    async def transcribe(self, attachment: discord.Attachment) -> str:
        data = await attachment.read()
        if config.OPENAI_API_KEY:
            form = aiohttp.FormData()
            form.add_field("file", data, filename=attachment.filename or "voice.ogg", content_type=attachment.content_type or "audio/ogg")
            form.add_field("model", "whisper-1")
            async with aiohttp.ClientSession() as s:
                async with s.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    data=form,
                    headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
                    timeout=aiohttp.ClientTimeout(total=120),
                ) as r:
                    body = await r.json(content_type=None)
                    if r.status != 200:
                        raise RuntimeError(body.get("error", {}).get("message", f"HTTP {r.status}"))
                    return body.get("text", "").strip()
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
        if ctx.message.reference:
            target = ctx.message.reference.resolved or await ctx.channel.fetch_message(ctx.message.reference.message_id)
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

    async def send_whisper(self, guild: discord.Guild, author: discord.abc.User, member: discord.Member, message: str) -> str | None:
        """Stuurt het anonieme bericht via DM en logt het voor staff. Geeft een foutmelding terug als het niet lukt."""
        if member.bot:
            return "Je kunt niet fluisteren naar een bot."
        if member.id == author.id:
            return "Je kunt niet naar jezelf fluisteren."
        e = embed(message[:2000], title=f"🤫 Iemand fluistert je iets toe vanuit {guild.name}")
        try:
            await member.send(embed=e)
        except discord.HTTPException:
            return "Die persoon heeft DMs uit staan."
        s = await self.bot.db.get(guild.id)
        log = guild.get_channel(s["modlog_channel"] or 0)
        if log:
            le = embed(message[:1000], title="🤫 Whisper log")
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
