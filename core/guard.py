"""Vangnetten zodat één fout de bot niet laat vastlopen.

- Knoppen/menu's/formulieren met een fout: de gebruiker krijgt een nette melding (in plaats van
  'Deze interactie is mislukt') en de fout komt in het logboek.
- /-commands met een fout: idem.
- ActiveSet: onthoudt wie een open spel heeft, maar vergeet dat vanzelf na een tijd. Loopt een spel
  vast (bericht weg, Discord-storing), dan kan de speler toch weer een nieuw spel starten.
"""
import functools
import logging
import time

import discord
from discord import app_commands

log = logging.getLogger("sensa.guard")
OOPS = "Er ging iets mis. Probeer het opnieuw."


async def _tell(interaction: discord.Interaction, text: str = OOPS):
    try:
        if interaction.response.is_done():
            await interaction.followup.send(text, ephemeral=True)
        else:
            await interaction.response.send_message(text, ephemeral=True)
    except discord.HTTPException:
        pass


async def _view_error(self, interaction: discord.Interaction, error: Exception, item) -> None:
    log.error("Fout in %s (%s)", type(self).__name__, type(item).__name__, exc_info=error)
    await _tell(interaction)


async def _modal_error(self, interaction: discord.Interaction, error: Exception) -> None:
    log.error("Fout in formulier %s", type(self).__name__, exc_info=error)
    await _tell(interaction)


def install(bot) -> None:
    """Zet de vangnetten aan (één keer, bij het opstarten)."""
    base = getattr(discord.ui.view, "BaseView", discord.ui.View)
    base.on_error = _view_error
    discord.ui.View.on_error = _view_error
    if hasattr(discord.ui, "LayoutView"):
        discord.ui.LayoutView.on_error = _view_error
    discord.ui.Modal.on_error = _modal_error

    @bot.tree.error
    async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandOnCooldown):
            return await _tell(interaction, f"Rustig aan! Probeer opnieuw over {error.retry_after:.0f}s.")
        if isinstance(error, (app_commands.MissingPermissions, app_commands.CheckFailure)):
            return await _tell(interaction, "Dat mag je hier niet doen.")
        log.error("Fout in /%s", getattr(interaction.command, "qualified_name", "?"), exc_info=error)
        await _tell(interaction)


def keep_running(func):
    """Voor @tasks.loop: een fout wordt gelogd en de loop draait de volgende ronde gewoon door.
    (Zonder dit stopt discord.py een loop voorgoed bij de eerste fout.)"""

    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        try:
            return await func(*args, **kwargs)
        except Exception:
            log.exception("Fout in achtergrondtaak %s (draait gewoon door)", func.__qualname__)

    return wrapper


class ActiveSet:
    """Zoals een set (add, discard, in), maar een speler telt na `ttl` seconden niet meer als 'bezig'."""

    def __init__(self, ttl: float = 600):
        self.ttl = ttl
        self._since: dict = {}

    def add(self, key) -> None:
        self._since[key] = time.monotonic()

    def discard(self, key) -> None:
        self._since.pop(key, None)

    def __contains__(self, key) -> bool:
        t = self._since.get(key)
        if t is None:
            return False
        if time.monotonic() - t > self.ttl:
            self._since.pop(key, None)
            return False
        return True

    def __len__(self) -> int:
        return sum(1 for k in list(self._since) if k in self)
