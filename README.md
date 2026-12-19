# Discord bot + dashboard

Alles-in-één bot met prefix `.` en een eigen web dashboard.

| Module | Wat het doet |
|---|---|
| 🔨 Moderatie | ban, unban, softban, kick, timeout, warn/warnings, purge, lock/unlock, hide, slowmode, nick, role, jail, snipe/editsnipe, mod-log |
| ✅ Verificatie | ✅ reactie (standaard, zoals je voorbeeld), knop, captcha-afbeelding of rekensom; eigen tekst/kleur, min. accountleeftijd, unverified-rol, log, welkomst-DM |
| 🎫 Tickets | paneel met knop, onderwerpen, claimen, sluiten met bevestiging, transcript naar logkanaal + DM, add/remove/rename |
| 📊 Call & chat | `.vc` wie zit er in call (per kanaal), `.chat` actieve chatters + online status, `.activity` alles in één |
| 📈 Staff levels | ladder van rollen; punten voor berichten en voice-minuten; promotie bij genoeg punten, demotie bij te weinig punten of inactiviteit; leaderboard, geschiedenis, handmatig promoten/demoten |
| 🎉 Giveaways | meedoen met 🎉 (zoals je voorbeeld), "This giveaway has ended"-embed, reroll, vereiste rol, manager-rol |
| 📱 Socials | TikTok/Instagram/YouTube Shorts/X/Reddit links worden automatisch als video gerepost; `.snap`, `.tiktok`, `.ig`, `.yt` tonen profielen |
| 🛡️ AntiNuke | drempels per actie, bot-toevoegen blokkeren, vanity-bescherming, gevaarlijke rollen, acties terugdraaien, straf: strip/kick/ban, whitelist + antinuke admins |
| 🚫 Rol limieten | limiteer een rol, ook met **Administrator**: max X bans/kicks/… per uur of een actie helemaal blokkeren |
| 🔊 VoiceMaster | join-to-create met het paneel uit je voorbeeld (lock, unlock, ghost, reveal, claim, disconnect, music mode, info, +/−) en `.vm` commands |
| 🎙️ Whisper | spraakberichten → tekst (`.transcribe` of automatisch) + `.whisper @user tekst` anoniem fluisteren (staff ziet het in de mod-log) Fluisteren kan ook met **`/whisper`**: dan ziet niemand in het kanaal dat je iets stuurt |
| 🧠 AI chat | beantwoordt vragen (ook huiswerk, code en alles over de bot en de spellen), praat mee bij een mention of reply en (optioneel) uit zichzelf in gekozen kanalen. Praat **straattaal** met een ingebouwd woordenboek met context (bro, wollah, ewa, hmar, hshoem …) , antwoordt kort (max 5 woorden, alleen vragen krijgen een volledig antwoord), mag plagend ragebaiten (max 10 woorden) en wordt vanzelf serieus bij een serieus bericht. `.ai straat on/off`, eigen woorden met `.ai woord <woord> <betekenis>`. Leest mee en leert de stijl van je server |
| 🎰 Spellen | **`.games`** opent het spellenmenu met een knop per spel. Typ je een spel zonder bedrag (`.cf`, `.bj`, `.roulette` …), dan kies je je inzet met knoppen (1k, 10k, 50k, Half, All); na elk spel staat je saldo erbij en kun je met **Change bet** een andere inzet kiezen. `.lottery` heeft koop-knoppen voor iedereen. Alles met **cash** (de stapel biljetten als emoji), in moderne berichten die direct reageren. Prefix `.` of `w` (bv. `wcf all`, `w cf all`). `.cf all` (max inzet 250,000, winst 2x = 500,000) met **Flip again** / **Double**, `.roulette all black` met wiel-afbeelding en **Spin again** / **Double**, `.mines all 3` met **Cash out** en **Play again**. `.cash`, `.daily` (met streak), `.give`, `.addmoney`, `.slots`, `.blackjack` (`.bj`), `.highlow` (`.hl`), `.lottery`, en `.claim` (eenmalig 1,000,000,000,000 cash voor de eerste 10 mensen per server). Max inzet 250,000; `all` zet dat in. De bot maakt zelf de emoji `sensa_cash` aan (of `CASH_EMOJI` in `.env`) Elk spel heeft een animatie (draaiende munt, rollende slots, een roulettewiel dat uitdraait, de dealer die kaart voor kaart legt); uitzetten kan met `GAME_ANIMATIONS=false`. Alle emoji zijn eigen ontwerp (diamant, mijn, munt, kaart, slots-symbolen), getekend door `tools/make_animations.py`; ze staan in `assets/emoji/` |
| ⌨️ Slash | Alle commands werken ook met `/`, per onderdeel een groep: `/games cf`, `/casino blackjack`, `/mod ban`, `/vm lock`, `/setup manager` … Kies een **lid** en vul bij **tekst** de rest in, net als na het `.`-command. |
| 🧰 Setup | `.setup` opent een paneel: **Logs** (categorie met mod-, message-, member- en ticket-logs), **Mute** (Muted rol op alle kanalen, voor `.mute @user 1h`), **Jail**, **Autorole**, **Template** (rollen, categorieën en kanalen in één klik) en `.setup manager` (rol met alles behalve Administrator, ziet de senora chat niet, kan gesloten VoiceMaster calls niet joinen). Maakt alleen aan wat ontbreekt, verwijdert nooit iets |
| ⛔ Blacklist | `.blacklist add/remove/list` of **`/blacklist`**: wie erop staat kan de bot in deze server niet gebruiken (commands, spellen, AI, whisper). De eigenaar en hogere rollen zijn beschermd |
| 🚧 Restricties | Bepaal wat gewone leden mogen (admins zijn vrij). Standaard **uit**; een regel toevoegen zet het aan. `.disablecommand <cmd/all> [#kanaal]`, `.enablecommand`, `.restrictcommand <cmd> @rol`, `.restrict channel #kanaal` (commands alleen daar), `.ignore #kanaal`, `.restrict on/off/reset` |
| 🔨 Moderatie extra | `.tempban @user 7d`, `.hardban` (blijft verbannen, alleen de eigenaar heft op), `.nuke` (kanaal leegmaken, met bevestiging), `.lockdown [all]`, `.stripstaff`, `.forcenickname`, `.imute`, `.rmute`, `.history @user` (alle acties van staff) |
| 👋 Welkom & automatisch | `.autorole @rol`, `.welcome`/`.goodbye`/`.boost #kanaal <bericht>` met variabelen als `{user.mention}` en `{guild.count}`, `.autoresponder add trigger, antwoord` |
| ℹ️ Info | `.banner`, `.serveravatar`, `.roleinfo`, `.inrole`, `.boosters`, `.afk` |
| 🎱 Fun | `.8ball`, `.roll 2d20`, `.choose a, b, c`, `.ship @a @b`, `.emoji` (emoji vergroten), `.define <woord>` en `.translate <taal> <tekst>` (via de AI van de bot) |
| 🎭 Social | `.cookie @user`, `.pray`, `.curse`, `.marry @user` (de ander zegt ja of nee), `.divorce`, `.profile` |
| ⭐ Levels | Standaard uit: `.levels on`. Xp voor berichten (één keer per minuut), `.rank` met een eigen kaart, `.levels` voor de top 10, `.levelrole 5 @rol` |
| 🧩 Server tools | `.reactionrole add <bericht-link> <emoji> @rol`, `.starboard #kanaal [aantal]`, `.sticky #kanaal <tekst>`, `.counter members/humans/bots/boosts` |
| 🎵 Last.fm | `.lastfm set <naam>`, `.fm` (wat je nu luistert), `.topartists [7d/1m/1y/all]`. Nodig: `LASTFM_API_KEY` in de .env |
| 🖼️ Media | `.wallpaper bergen` (Wallhaven) en `.pic amsterdam` (Openverse) werken zonder sleutel, `.gif blije kat` met een gratis `GIPHY_API_KEY`. Alleen nette resultaten, met een knop **Volgende** |
| 🌐 Dashboard | login met Discord, alle modules instellen, panelen versturen, giveaways starten, staff leaderboard |

---

## Snelste manier: op je eigen Windows pc

1. Installeer Python via <https://www.python.org/downloads/>. Vink onderaan **"Add python.exe to PATH"** aan.
2. Download deze bot als ZIP en pak hem uit (rechtermuisknop → **Alles uitpakken**).
3. Dubbelklik op **`start.bat`**.
4. De eerste keer installeert hij alles en vraagt hij je bot token en je Discord user ID. Plak ze (rechtermuisknop = plakken) en druk op Enter. Ze worden opgeslagen in `sensa/.env`.
5. Laat het zwarte venster open: zolang dat openstaat, is Sensa online.

Verkeerde token ingevuld? Verwijder het bestand `sensa/.env` en start `start.bat` opnieuw.

**Updaten (deploy):** sluit het bot-venster en dubbelklik opnieuw op `start.bat`. Hij haalt zelf de nieuwste versie van GitHub op (`git pull`), installeert nieuwe pakketten en start de bot. Crasht de bot, dan herstart hij vanzelf (max 5 keer).

## 1. Bot aanmaken: token + OAuth (5 minuten)

Een token kan niemand anders voor je maken: die hoort bij **jouw** Discord-account. Zo haal je hem op:

1. Ga naar <https://discord.com/developers/applications> → **New Application** → geef een naam.
2. Tab **Bot**:
   - **Reset Token** → kopieer → dit is `DISCORD_TOKEN`. Deel hem met niemand en zet hem nooit in een chat of op GitHub.
   - Zet alle drie de **Privileged Gateway Intents** aan: *Presence*, *Server Members*, *Message Content*.
3. Tab **OAuth2**:
   - Kopieer **Client ID** → `DISCORD_CLIENT_ID`
   - **Reset Secret** → kopieer → `DISCORD_CLIENT_SECRET`
   - Bij **Redirects** → **Add Redirect**: `http://localhost:8080/callback` (of `https://jouwdomein.nl/callback` als je hem online zet). Dit moet exact gelijk zijn aan `DASHBOARD_URL` + `/callback`.
4. Bot in je server zetten (vervang `CLIENT_ID`):
   ```
   https://discord.com/oauth2/authorize?client_id=CLIENT_ID&permissions=8&scope=bot%20applications.commands
   ```
   De bot print deze link ook in de console zodra hij opstart.
5. Zet in je server de rol van de bot **helemaal bovenaan**. Anders kan anti-nuke admins niet straffen.

## 2. Installeren en starten

Je hebt Python 3.11 of nieuwer nodig, plus `ffmpeg` (voor de video-reposter).

```bash
cd discord-bot
```

```bash
python -m venv venv
```

```bash
source venv/bin/activate
```

```bash
pip install -r requirements.txt
```

```bash
cp .env.example .env
```

Vul `.env` in (token, client id/secret, `DASHBOARD_SECRET`, `OWNER_IDS` = jouw eigen user ID). Start daarna de bot:

```bash
python bot.py
```

Het dashboard staat dan op `http://localhost:8080`.

### Met Docker

```bash
docker build -t mijnbot .
```

```bash
docker run -d --name mijnbot --env-file .env -p 8080:8080 -v $(pwd)/data:/app/data --restart unless-stopped mijnbot
```

### Online zetten (VPS)

- Zet de bot op een VPS (Hetzner, Contabo, Oracle free tier…) met Docker of systemd.
- Zet een domein ervoor met HTTPS (Caddy is het makkelijkst: `jouwdomein.nl { reverse_proxy localhost:8080 }`).
- Zet `DASHBOARD_URL=https://jouwdomein.nl` en voeg `https://jouwdomein.nl/callback` toe als redirect in de Developer Portal.

## 3. Optioneel

- **AI chat**: maak een API key aan op <https://console.anthropic.com> en zet hem als `ANTHROPIC_API_KEY`. Standaardmodel: `claude-opus-5-5`; goedkoper is `AI_MODEL=claude-sonnet-5-5` of `claude-haiku-5-5`. Zuinig ingesteld: alleen de laatste 12 chatberichten als context en max `AI_MAX_PER_HOUR` (standaard 60) antwoorden per server per uur. Server-side refusal fallback staat aan voor modellen die dat ondersteunen.

## Overige instellingen

- **Prefixes:** naast de hoofdprefix (`.`) kun je extra prefixes toevoegen met `.prefix add !` (max 5). Commands zijn niet hoofdlettergevoelig en `. help` (met spatie) werkt ook.
- **Bevestiging:** `.ban`, `.kick`, `.softban` en `.purge` vragen 10 seconden om bevestiging. Uitzetten met `.modconfirm off`.
- **Rol limieten** gelden ook als iemand de bot gebruikt om te bannen, kicken, timeouten of een rol te geven.
- **Verify:** een captcha of rekensom moet binnen 10 seconden worden beantwoord. De laatste 10 seconden van een giveaway tellen live af.
- **Kaart-ontwerp (experimenteel):** met `MODERN_UI=true` in de `.env` wordt elk embed-bericht een Components V2-kaart. Standaard staat het uit.
- **Whisper**: zet `OPENAI_API_KEY` (Whisper API), of draai lokaal met `pip install faster-whisper`.
- **Instagram reposts**: Instagram vraagt soms om in te loggen. Exporteer dan je cookies als `cookies.txt` en zet het pad in `YTDLP_COOKIES`.

## 4. Snel instellen in Discord

```
.verify setup #verify @Member            → ✅ reactie-verificatie (of: button / captcha / math)
.ticket setup #tickets [Categorie]       → ticket paneel
.ticket supportrole @Staff
.vm setup                                → VoiceMaster kanalen + paneel
.an enable                               → anti-nuke aan (alleen eigenaar/antinuke admins)
.an whitelist @vertrouwdeBot
.rl set @Admin ban 3                     → @Admin max 3 bans per uur
.rl block @Admin channel_delete          → @Admin mag geen kanalen verwijderen
.staff rank add @Trial / @Mod / @Admin   → ladder van laag naar hoog
.staff enable
.gstart 1d 1 3x nitro --role @Booster
.ai channel #general   .ai chance 3
.help                                    → alles
```

Alles hierboven kun je ook via het dashboard doen.

## Hoe "admins limiteren" werkt

Discord laat geen enkele bot een administrator vooraf tegenhouden. Deze bot leest daarom live de **audit log**. Zodra iemand met een gelimiteerde rol een geblokkeerde actie doet, of over zijn limiet per uur gaat, gebeurt dit binnen een seconde:

1. de actie wordt teruggedraaid waar dat kan (unban, kanaal/rol herstellen, webhook/bot verwijderen, rollen terugzetten);
2. de dader wordt gestraft (`strip` = alle rollen eraf + 1 uur timeout, of kick/ban);
3. er komt een melding in het log-kanaal (of als DM naar de eigenaar).

Alleen de server-eigenaar, de bot-owner (`OWNER_IDS`) en de gewhiteliste users ontsnappen hieraan.

## Projectstructuur

```
bot.py               start de bot + dashboard
core/                config, database (SQLite), helpers
cogs/                één bestand per module
dashboard/           webserver, templates, css
data/bot.db          wordt automatisch aangemaakt
```
