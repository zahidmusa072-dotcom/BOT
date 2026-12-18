# SECURE (Discord-bot, voorheen Sensa)

Discord-bot in Python (discord.py 2.6+) voor de server Rwina. Zichtbare naam: `BOT_NAME` in `core/config.py` (standaard SECURE); mappen en bestanden heten nog `sensa`. Prefix `.` (spellen ook `w`), plus een paar slash commands.
Draait 24/7 op een Oracle Cloud-server (Ubuntu 24.04) als systemd-service `sensa`.

## Opbouw
- `sensa/bot.py`: start de bot met de instellingen uit `sensa/.env` en de database `data/sensa.db`.
- `bot.py`: de bot zelf, met de lijst `COGS` (elke cog wordt geladen bij de start).
- `cogs/*.py`: alle commands, per onderdeel (games, casino, voicemaster, setup, moderation, ...). Een nieuwe cog moet ook in `COGS` in `bot.py` (vóór `cogs.slash`).
- `cogs/slash.py`: maakt van elk prefix-command automatisch ook een /-command (per cog een groep, bv. `/games cf`). Nieuwe commands krijgen dus vanzelf een /-versie; staat een cog nog niet in `GROUP_NAMES`, dan wordt de groepsnaam de cognaam. Max 25 subcommands per groep (anders komt er een groep `naam2`).
- `core/guard.py`: vangnetten. Gebruik `@keep_running` onder elke `@tasks.loop`, en `ActiveSet` voor "heeft al een open spel".
- `core/`: database (`database.py`, met `DEFAULT_SETTINGS` per server), config, helpers (`utils.py`: `ok()`, `err()`, `embed()`), kaarten (`cards.py`).
- `assets/`: fonts en eigen emoji (getekend door `tools/make_animations.py`).
- Tekst in de bot is Nederlands. Spellen gebruiken Components V2 (`discord.ui.LayoutView`, `Container`, `TextDisplay`).

## Server
- IP: staat in `deploy/server-ip.txt` (wordt gemaakt door `upload.bat`).
- SSH: `ssh -i %USERPROFILE%\.ssh\oracle.key ubuntu@<IP>`
- Botmap op de server: `~/sensa-bot` (venv in `.venv`, database in `data/`).
- Logs: `logs.bat`, of `journalctl -u sensa -n 50 --no-pager` op de server.

## Een update live zetten
1. Controleer de code lokaal: `python -m py_compile bot.py sensa/bot.py cogs/*.py core/*.py`
2. Voer `upload.bat` uit (pakt alles in, uploadt het, installeert nieuwe pakketten en herstart de service).
3. Controleer daarna de logs (`logs.bat`) op fouten.

## Regels
- Lees, toon of wijzig `sensa/.env` en `.env` nooit; daar staat het bot-token.
- Lees nooit `*.key` bestanden; gebruik de SSH-sleutel alleen via het pad.
- Zet nooit tokens, sleutels of wachtwoorden in de code of in de chat.
- Overschrijf of verwijder nooit `data/sensa.db` op de server (cash, levels en instellingen van iedereen) zonder het eerst te vragen.
- Vraag het eerst als iets op de server verwijderd of overschreven moet worden.
- Draai de bot niet tegelijk op de pc (`start.bat`) en op de server: dan reageert hij dubbel.
