# Sensa bot

Deze map start de bot als **Sensa**. De code (cogs, dashboard) is dezelfde als de hoofdbot; alleen de instellingen en de database zijn apart.

| Bestand | Wat het is |
|---|---|
| `bot.py` | Startbestand: laadt `sensa/.env` en start de bot |
| `.env.example` | Voorbeeld van de instellingen, met de Client ID van Sensa al ingevuld |
| `.env` | Jouw echte instellingen met de token. Staat in `.gitignore`, komt nooit op GitHub |

## Starten

Vanuit de hoofdmap van de repo:

```bash
pip install -r requirements.txt
```

```bash
cp sensa/.env.example sensa/.env
```

Zet je token in `sensa/.env` bij `DISCORD_TOKEN=`, en start:

```bash
python sensa/bot.py
```

De gegevens van Sensa komen in `data/sensa.db`, los van andere bots.
Draai je ook nog een andere bot met deze code tegelijk, geef Sensa dan een andere `DASHBOARD_PORT` (bijvoorbeeld `8081`).

## Uitnodigen

```
https://discord.com/oauth2/authorize?client_id=1582510907978809346&permissions=8&scope=bot%20applications.commands
```

De naam en het profielfoto van de bot stel je in via het [Discord Developer Portal](https://discord.com/developers/applications) → **Bot**.
