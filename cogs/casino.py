"""Meer casinospellen met cash: slots, blackjack, highlow en lottery.

Gebruikt het saldo, de cash-emoji en de regels (max inzet 250,000) van cogs/games.py.
Werkt ook met de game-prefix: wslots all, wbj 10k, whl 5k, wlottery 3.
"""
import asyncio
import logging
import random
from types import SimpleNamespace

import discord
from discord.ext import commands, tasks

from core.cards import render_blackjack, render_highlow
from cogs.games import C_GREEN, C_LIME, C_RED, HOUSE_EDGE, MAX_BET, Stage, TextView, change_bet_button, fmt, parse_bet
from core import config
from core.guard import ActiveSet, keep_running
from core.utils import now

log = logging.getLogger(__name__)
C_GREY = 0x5A5D66
REEL_SECONDS = 0.6  # tijd tussen het stoppen van twee slots-rollen
DEAL_SECONDS = 0.7  # tijd per kaart die de dealer omdraait of pakt
FLIP_SECONDS = 0.7  # zo lang draait de kaart bij high low
DRAW_SECONDS = 2.5  # zo lang duurt de lottery-trekking

# ---------------- slots ----------------
# (symbool = sleutel van een eigen emoji, gewicht, uitbetaling bij drie gelijke).
# Twee gelijke betaalt PAIR_PAY. Terugbetaling ~97%.
REELS = [("s_cherry", 30, 4), ("s_lemon", 25, 6), ("s_grape", 20, 10), ("s_bell", 13, 20), ("s_gem", 8, 50), ("s_seven", 4, 100)]
PAIR_PAY = 1.25


def spin_reels() -> list[str]:
    symbols = [s for s, _, _ in REELS]
    weights = [w for _, w, _ in REELS]
    return random.choices(symbols, weights=weights, k=3)


def slots_payout(reels: list[str]) -> float:
    a, b, c = reels
    if a == b == c:
        return next(p for s, _, p in REELS if s == a)
    if a == b or b == c or a == c:
        return PAIR_PAY
    return 0.0


# ---------------- kaarten ----------------
SUITS = ["♠", "♥", "♦", "♣"]
RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]


def new_deck(decks: int = 4) -> list[tuple[str, str]]:
    deck = [(r, s) for _ in range(decks) for s in SUITS for r in RANKS]
    random.shuffle(deck)
    return deck


def card_str(card) -> str:
    return f"`{card[0]}{card[1]}`"


def hand_value(cards) -> int:
    total, aces = 0, 0
    for r, _ in cards:
        if r == "A":
            total, aces = total + 11, aces + 1
        elif r in ("J", "Q", "K"):
            total += 10
        else:
            total += int(r)
    while total > 21 and aces:
        total, aces = total - 10, aces - 1
    return total


def is_blackjack(cards) -> bool:
    return len(cards) == 2 and hand_value(cards) == 21


# ---------------- views ----------------
class CasinoView(discord.ui.LayoutView):
    """Basis: alleen de speler mag klikken, na de timeout gaan de knoppen uit."""

    def __init__(self, cog: "Casino", ctx, timeout: float = 120):
        super().__init__(timeout=timeout)
        self.cog, self.ctx = cog, ctx
        self.message: discord.Message | None = None

    @property
    def games(self):
        return self.cog.games

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.ctx.author.id:
            await interaction.response.send_message("This is not your game. Start your own one.", ephemeral=True)
            return False
        return True

    def button(self, label: str, style=discord.ButtonStyle.secondary, emoji=None, disabled=False, callback=None):
        b = discord.ui.Button(label=label, style=style, emoji=emoji, disabled=disabled)
        if callback:
            b.callback = callback
        return b

    async def disable_all(self, file: discord.File | None = None):
        for item in self.walk_children():
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self, **({"attachments": [file]} if file else {}))
            except discord.HTTPException:
                pass


class SlotsView(CasinoView):
    def __init__(self, cog, ctx, bet: int, reels: list[str], mult: float, balance: int | None = None):
        super().__init__(cog, ctx, timeout=60)
        self.bet = bet
        e = self.games.cash_emoji
        won = int(bet * mult)
        a, b, c = reels
        em = self.games.a
        box = discord.ui.Container(accent_colour=C_GREEN if mult >= 1 else C_RED)
        box.add_item(discord.ui.TextDisplay(f"## Slots\n-# {ctx.author.display_name} · bet {e} {fmt(bet)}"))
        box.add_item(discord.ui.TextDisplay(f"# ┃ {em(a)} ┃ {em(b)} ┃ {em(c)} ┃"))
        if mult >= 1:
            what = "Three of a kind" if a == b == c else "A pair"
            result = f"{what}! **x{mult:g}** and you won {self.games.a('cashwin')} **{fmt(won)}**"
        else:
            result = "No match... you lost it all :c"
        if balance is not None:
            result += f"\n{self.games.balance_line(balance)}"
        box.add_item(discord.ui.TextDisplay(result))
        box.add_item(discord.ui.ActionRow(
            self.button("Spin again", discord.ButtonStyle.success, emoji="🎰", callback=self.again),
            self.button(f"Double ({fmt(min(bet * 2, MAX_BET))})", discord.ButtonStyle.primary,
                        emoji=self.games.cash_partial(), disabled=bet >= MAX_BET, callback=self.double),
            change_bet_button(self.games, ctx, "slots", self),
        ))
        box.add_item(discord.ui.TextDisplay("-# 2 alike x1.25 · " + " · ".join(f"{em(s)} x{p}" for s, _, p in REELS)))
        self.add_item(box)

    async def again(self, interaction):
        self.stop()
        await self.cog.play_slots(self.ctx, self.bet, interaction)

    async def double(self, interaction):
        self.stop()
        await self.cog.play_slots(self.ctx, min(self.bet * 2, MAX_BET), interaction)

    async def on_timeout(self):
        await self.disable_all()


class BlackjackView(CasinoView):
    def __init__(self, cog, ctx, bet: int):
        super().__init__(cog, ctx, timeout=120)
        self.bet = bet
        self.deck = new_deck()
        self.player = [self.deck.pop(), self.deck.pop()]
        self.dealer = [self.deck.pop(), self.deck.pop()]
        self.state = "play"  # play | win | blackjack | lose | push
        self.balance: int | None = None  # saldo na afloop
        self.doubled = False
        if is_blackjack(self.player) or is_blackjack(self.dealer):
            self.settle()
        self.build()

    def settle(self):
        """Einde van de ronde: dealer speelt (staat op 17) en de uitslag wordt bepaald."""
        p, d = hand_value(self.player), hand_value(self.dealer)
        if is_blackjack(self.player) and not is_blackjack(self.dealer):
            self.state = "blackjack"
            return
        if is_blackjack(self.dealer):
            self.state = "push" if is_blackjack(self.player) else "lose"
            return
        if p > 21:
            self.state = "lose"
            return
        while hand_value(self.dealer) < 17:
            self.dealer.append(self.deck.pop())
        d = hand_value(self.dealer)
        self.state = "win" if d > 21 or p > d else ("push" if p == d else "lose")

    @property
    def payout(self) -> int:
        return {"blackjack": int(self.bet * 2.5), "win": self.bet * 2, "push": self.bet}.get(self.state, 0)

    def file(self, dealing: int | None = None) -> discord.File:
        """De tafel met de kaarten. dealing=n: de dealer laat zijn eerste n kaarten zien."""
        done = self.state != "play" and dealing is None
        if dealing is not None:
            dealer, dval = self.dealer[:dealing], hand_value(self.dealer[:dealing])
        elif done:
            dealer, dval = self.dealer, hand_value(self.dealer)
        else:  # tweede kaart van de dealer ligt nog dicht
            dealer, dval = [self.dealer[0], None], "?"
        state = "play" if dealing is not None else self.state
        img = render_blackjack(dealer, self.player, dval, str(hand_value(self.player)), self.ctx.author.display_name, state)
        return discord.File(img, "blackjack.png")

    def build(self, dealing: int | None = None):
        """dealing=n: tussenstap van de animatie waarin de dealer zijn eerste n kaarten laat zien."""
        e, win = self.games.cash_emoji, self.games.a("cashwin")
        done = self.state != "play" and dealing is None
        color = {"play": C_LIME, "win": C_GREEN, "blackjack": C_GREEN, "push": C_GREY, "lose": C_RED}[self.state]
        if dealing is not None:
            color = C_LIME
            dealer_val = hand_value(self.dealer[:dealing])
        elif done:
            dealer_val = hand_value(self.dealer)
        else:  # de tweede kaart van de dealer ligt nog dicht
            dealer_val = "?"
        result = {
            "play": "-# Hit or stand · blackjack pays 3:2 · dealer stands on 17",
            "win": f"You win {win} **{fmt(self.payout)}**!",
            "blackjack": f"Blackjack! You win {win} **{fmt(self.payout)}** (3:2)",
            "push": f"Push. You get your {e} **{fmt(self.bet)}** back.",
            "lose": "Bust! You lost it all... :c" if hand_value(self.player) > 21 else "The dealer wins. You lost it all... :c",
        }[self.state]
        if dealing is not None:
            result = f"{self.games.a('card')} The dealer plays..."
        self.clear_items()
        box = discord.ui.Container(accent_colour=color)
        box.add_item(discord.ui.TextDisplay(
            f"## Blackjack\n-# {self.ctx.author.display_name} · bet {e} {fmt(self.bet)}{' (doubled)' if self.doubled else ''}"
        ))
        box.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem("attachment://blackjack.png")))
        if done and self.balance is not None:
            result += f"\n{self.games.balance_line(self.balance)}"
        box.add_item(discord.ui.TextDisplay(result))
        if done:
            box.add_item(discord.ui.ActionRow(
                self.button("Play again", discord.ButtonStyle.success, emoji="🃏", callback=self.again),
                change_bet_button(self.games, self.ctx, "bj", self),
            ))
        elif dealing is None:
            can_double = len(self.player) == 2 and self.bet * 2 <= MAX_BET
            box.add_item(discord.ui.ActionRow(
                self.button("Hit", discord.ButtonStyle.primary, callback=self.hit),
                self.button("Stand", discord.ButtonStyle.success, callback=self.stand),
                self.button("Double", emoji=self.games.cash_partial(), disabled=not can_double, callback=self.double),
            ))
        self.add_item(box)

    async def finish(self, interaction):
        """De ronde is beslist: uitbetalen en de uitslag tonen. De dealer speelt zijn hand kaart voor kaart uit."""
        self.cog.active_bj.discard((self.ctx.guild.id, self.ctx.author.id))
        # eerst uitbetalen, dan pas de show (add_balance geeft het nieuwe saldo terug)
        self.balance = await self.games.add_balance(self.ctx.guild.id, self.ctx.author.id, self.payout)
        stage = Stage(self.ctx, interaction)
        bust = hand_value(self.player) > 21
        if config.GAME_ANIMATIONS and not bust:
            for shown in range(2, len(self.dealer) + 1):  # eerst de dichte kaart, dan elke kaart die hij pakt
                self.build(dealing=shown)
                await stage.show(self, await asyncio.to_thread(self.file, dealing=shown))
                await stage.wait(DEAL_SECONDS)
        self.build()
        await stage.show(self, await asyncio.to_thread(self.file))
        self.timeout = 60

    async def hit(self, interaction):
        if self.state != "play":
            return await interaction.response.defer()
        self.player.append(self.deck.pop())
        if hand_value(self.player) >= 21:
            self.settle()
            return await self.finish(interaction)
        self.build()
        await interaction.response.edit_message(view=self, attachments=[await asyncio.to_thread(self.file)])

    async def stand(self, interaction):
        if self.state != "play":
            return await interaction.response.defer()
        self.settle()
        await self.finish(interaction)

    async def double(self, interaction):
        if self.state != "play" or len(self.player) != 2:
            return await interaction.response.defer()
        if not await self.games.charge(self.ctx, self.bet, interaction):
            return
        self.bet *= 2
        self.doubled = True
        self.player.append(self.deck.pop())
        self.settle()
        await self.finish(interaction)

    async def again(self, interaction):
        self.stop()
        await self.cog.start_blackjack(self.ctx, self.bet // 2 if self.doubled else self.bet, interaction)

    async def on_timeout(self):
        if self.state == "play":  # niets gedaan: automatisch stand
            self.settle()
            self.balance = await self.games.add_balance(self.ctx.guild.id, self.ctx.author.id, self.payout)
            self.build()
            self.cog.active_bj.discard((self.ctx.guild.id, self.ctx.author.id))
            return await self.disable_all(await asyncio.to_thread(self.file))
        await self.disable_all()


class HighLowView(CasinoView):
    def __init__(self, cog, ctx, bet: int):
        super().__init__(cog, ctx, timeout=120)
        self.bet = bet
        self.card = self.draw_card()  # (waarde, kleur); 1 = A (laagste) ... 13 = K (hoogste)
        self.mult = 1.0
        self.streak = 0
        self.state = "play"  # play | lost | won
        self.last: tuple[int, str] | None = None
        self.balance: int | None = None  # saldo na afloop
        self.trail: list[tuple[int, str]] = []  # alle eerdere kaarten
        self.busy = False
        self.build()

    @staticmethod
    def draw_card() -> tuple[int, str]:
        return random.randint(1, 13), random.choice(SUITS)

    @staticmethod
    def name(card: tuple[int, str]) -> str:
        return f"`{RANKS[card[0] - 1]}{card[1]}`"

    def chance(self, higher: bool) -> float:
        v = self.card[0]
        return (13 - v) / 13 if higher else (v - 1) / 13

    def next_mult(self, higher: bool) -> float:
        p = self.chance(higher)
        return self.mult * HOUSE_EDGE / p if p else 0

    @property
    def payout(self) -> int:
        return int(self.bet * self.mult)

    @staticmethod
    def face(card: tuple[int, str]) -> tuple[str, str]:
        return RANKS[card[0] - 1], card[1]

    def options(self, card=None, mult=None):
        """Per keuze: (naam, multiplier, kans, wat je dan hebt)."""
        card, mult = card or self.card, self.mult if mult is None else mult
        out = []
        for higher in (True, False):
            p = (13 - card[0]) / 13 if higher else (card[0] - 1) / 13
            m = mult * HOUSE_EDGE / p if p else 0
            out.append(("Higher" if higher else "Lower", m, p, int(self.bet * m)))
        return out

    def file(self, flipping: tuple | None = None) -> discord.File:
        """flipping=(oude kaart, oude multiplier): de nieuwe kaart ligt nog dicht."""
        if flipping:
            old, mult = flipping
            img = render_highlow([self.face(c) for c in self.trail], None, self.bet, mult,
                                 self.options(old, mult), "play", fmt)
        else:
            img = render_highlow([self.face(c) for c in self.trail], self.face(self.card), self.bet,
                                 self.mult if self.state != "lost" else 0, self.options(), self.state, fmt)
        return discord.File(img, "highlow.png")

    def build_flip(self, old_card, old_streak: int):
        """Tussenstap van de animatie: de nieuwe kaart draait nog, de uitslag is nog niet te zien."""
        e = self.games.cash_emoji
        return TextView(
            f"## High Low\n-# {self.ctx.author.display_name} · bet {e} {fmt(self.bet)} · streak {old_streak}",
            image="attachment://highlow.png",
        )

    def build(self):
        e = self.games.cash_emoji
        color = {"play": C_LIME, "lost": C_RED, "won": C_GREEN}[self.state]
        self.clear_items()
        box = discord.ui.Container(accent_colour=color)
        box.add_item(discord.ui.TextDisplay(
            f"## High Low\n-# {self.ctx.author.display_name} · bet {e} {fmt(self.bet)} · streak {self.streak}"
        ))
        box.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem("attachment://highlow.png")))
        if self.state == "play":
            (_, hi, hp, hpay), (_, lo, lp, lpay) = self.options()
            box.add_item(discord.ui.ActionRow(
                self.button(f"Higher · {fmt(hpay)}" if hi else "Higher", discord.ButtonStyle.primary, "⬆️", disabled=not hi, callback=self.higher),
                self.button(f"Lower · {fmt(lpay)}" if lo else "Lower", discord.ButtonStyle.primary, "⬇️", disabled=not lo, callback=self.lower),
                self.button(f"Cash out {fmt(self.payout)}", discord.ButtonStyle.success, self.games.cash_partial(),
                            disabled=self.streak == 0, callback=self.cash_out),
            ))
            box.add_item(discord.ui.TextDisplay("-# A is low, K is high, equal loses."))
        else:
            text = (
                f"Paid out {self.games.a('cashwin')} **{fmt(self.payout)}** after {self.streak} right."
                if self.state == "won" else "Wrong guess. You lost it all... :c"
            )
            if self.balance is not None:
                text += f"\n{self.games.balance_line(self.balance)}"
            box.add_item(discord.ui.TextDisplay(text))
            box.add_item(discord.ui.ActionRow(
                self.button("Play again", discord.ButtonStyle.success, emoji="🔁", callback=self.again),
                change_bet_button(self.games, self.ctx, "hl", self),
            ))
        self.add_item(box)

    async def guess(self, interaction, higher: bool):
        if self.state != "play" or self.busy:
            return await interaction.response.defer()
        self.busy = True  # geen tweede gok terwijl de kaart nog draait
        old_card, old_streak, old_mult = self.card, self.streak, self.mult
        new = self.draw_card()
        right = new[0] > self.card[0] if higher else new[0] < self.card[0]
        self.mult = self.next_mult(higher) if right else 0
        self.last, self.card = self.card, new
        self.trail.append(old_card)
        if right:
            self.streak += 1
        else:
            self.state = "lost"
            self.cog.active_hl.discard((self.ctx.guild.id, self.ctx.author.id))
            self.balance = await self.games.get_balance(self.ctx.guild.id, self.ctx.author.id)
            self.timeout = 60
        stage = Stage(self.ctx, interaction)
        if config.GAME_ANIMATIONS:
            await stage.show(self.build_flip(old_card, old_streak), await asyncio.to_thread(self.file, flipping=(old_card, old_mult)))
            await stage.wait(FLIP_SECONDS)
        self.build()
        await stage.show(self, await asyncio.to_thread(self.file))
        self.busy = False

    async def higher(self, interaction):
        await self.guess(interaction, True)

    async def lower(self, interaction):
        await self.guess(interaction, False)

    async def cash_out(self, interaction):
        if self.state != "play" or self.streak == 0 or self.busy:
            return await interaction.response.defer()
        self.state = "won"
        self.balance = await self.games.add_balance(self.ctx.guild.id, self.ctx.author.id, self.payout)
        self.build()
        await interaction.response.edit_message(view=self, attachments=[await asyncio.to_thread(self.file)])
        self.cog.active_hl.discard((self.ctx.guild.id, self.ctx.author.id))
        self.timeout = 60

    async def again(self, interaction):
        self.stop()
        await self.cog.start_highlow(self.ctx, self.bet, interaction)

    async def on_timeout(self):
        if self.state == "play":  # na de tijd uitbetalen wat er staat (x1.00 = inzet terug)
            self.state = "won"
            self.balance = await self.games.add_balance(self.ctx.guild.id, self.ctx.author.id, self.payout)
            self.build()
            self.cog.active_hl.discard((self.ctx.guild.id, self.ctx.author.id))
            return await self.disable_all(await asyncio.to_thread(self.file))
        await self.disable_all()


# ---------------- cog ----------------
LOTTERY_TICKET = 1_000
LOTTERY_MAX_TICKETS = 250  # per persoon per ronde (= 250,000 cash)
LOTTERY_DURATION = 24 * 3600

SCHEMA = """
CREATE TABLE IF NOT EXISTS lottery (
    guild_id INTEGER PRIMARY KEY, ends_at INTEGER, channel_id INTEGER
);
CREATE TABLE IF NOT EXISTS lottery_tickets (
    guild_id INTEGER, user_id INTEGER, tickets INTEGER DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
"""


class LotteryView(discord.ui.LayoutView):
    """De pot, de grootste kopers en knoppen waarmee iedereen tickets voor zichzelf koopt."""

    def __init__(self, cog: "Casino", info, rows, note: str | None = None):
        super().__init__(timeout=600)
        self.cog = cog
        self.message: discord.Message | None = None
        e = cog.games.cash_emoji
        total = sum(r["tickets"] for r in rows)
        box = discord.ui.Container(accent_colour=C_LIME)
        box.add_item(discord.ui.TextDisplay(
            "## 🎟️ Lottery\n-# One ticket wins the whole pot every 24 hours. More tickets = more chance."
        ))
        box.add_item(discord.ui.Separator())
        if info and total:
            top = sorted(rows, key=lambda r: r["tickets"], reverse=True)[:5]
            box.add_item(discord.ui.TextDisplay(
                f"Pot {e} **{fmt(total * LOTTERY_TICKET)}** · {total} tickets · draw <t:{info['ends_at']}:R>\n"
                + "\n".join(f"`{r['tickets'] / total * 100:5.1f}%` <@{r['user_id']}> · {r['tickets']} tickets" for r in top)
            ))
        else:
            box.add_item(discord.ui.TextDisplay("No lottery running. Buy the first ticket to start one!"))
        if note:
            box.add_item(discord.ui.TextDisplay(note))
        buttons = []
        for count in (1, 5, 25):
            b = discord.ui.Button(label=f"Buy {count} ({fmt(count * LOTTERY_TICKET)})", emoji="🎟️",
                                  style=discord.ButtonStyle.success if count == 1 else discord.ButtonStyle.primary)
            b.callback = self.buy(count)
            buttons.append(b)
        box.add_item(discord.ui.ActionRow(*buttons))
        box.add_item(discord.ui.TextDisplay(
            f"-# {fmt(LOTTERY_TICKET)} cash per ticket · max {LOTTERY_MAX_TICKETS} per player · anyone can buy with the buttons"
        ))
        self.add_item(box)

    def buy(self, count: int):
        async def run(interaction: discord.Interaction):
            # de knoppen zijn voor iedereen: elke klikker koopt voor zichzelf
            who = SimpleNamespace(guild=interaction.guild, author=interaction.user, channel=interaction.channel,
                                  clean_prefix=config.DEFAULT_PREFIX)
            async with self.cog.draw_lock:
                bought, problem = await self.cog.buy_tickets(who, count, interaction)
            if problem:
                if problem != "charged":
                    await interaction.response.send_message(self.cog.games.line(problem), ephemeral=True)
                return
            note = f"**{interaction.user.display_name}** bought **{bought}** ticket{'s' if bought != 1 else ''}."
            view = await self.cog.lottery_view(interaction.guild, note)
            view.message = interaction.message
            self.stop()
            await interaction.response.edit_message(view=view, allowed_mentions=discord.AllowedMentions.none())
        return run

    async def on_timeout(self):
        for item in self.walk_children():
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


class Casino(commands.Cog):
    """Slots, blackjack, highlow en lottery. Prefix . of w (bv. wslots all)."""

    def __init__(self, bot):
        self.bot = bot
        self.active_bj = ActiveSet(600)  # vergeet een vastgelopen spel na 10 minuten
        self.active_hl = ActiveSet(600)
        self.draw_lock = asyncio.Lock()

    @property
    def games(self):
        return self.bot.get_cog("Games")

    async def cog_load(self):
        await self.bot.db.conn.executescript(SCHEMA)
        await self.bot.db.conn.commit()
        self.lottery_loop.start()

    def cog_unload(self):
        self.lottery_loop.cancel()

    async def cog_check(self, ctx):
        if not ctx.guild:
            raise commands.NoPrivateMessage()
        return True

    async def read_bet(self, ctx, amount: str) -> int | None:
        bet = parse_bet(amount, await self.games.get_balance(ctx.guild.id, ctx.author.id))
        if bet is None:
            await self.games.say(ctx, f"**{ctx.author.display_name}**, that is not a valid amount. Try `1000`, `10k`, `half` or `all`.")
        return bet

    async def show(self, ctx, view, interaction=None):
        file = await asyncio.to_thread(view.file) if hasattr(view, "file") else None  # blackjack en high low hebben een tafel-afbeelding
        if interaction:
            await interaction.response.edit_message(view=view, **({"attachments": [file]} if file else {}))
            view.message = interaction.message
        else:
            view.message = await ctx.send(view=view, allowed_mentions=discord.AllowedMentions.none(),
                                          **({"file": file} if file else {}))

    # ---- slots ----
    async def play_slots(self, ctx, bet: int, interaction=None):
        if not await self.games.charge(ctx, bet, interaction):
            return
        reels = spin_reels()
        mult = slots_payout(reels)
        if mult:  # eerst uitbetalen, dan pas de show: zo raakt niemand geld kwijt als er iets misgaat
            balance = await self.games.add_balance(ctx.guild.id, ctx.author.id, int(bet * mult))
        else:
            balance = await self.games.get_balance(ctx.guild.id, ctx.author.id)
        stage = Stage(ctx, interaction)
        if config.GAME_ANIMATIONS:
            # alle rollen draaien, daarna stoppen ze één voor één van links naar rechts
            g, spin = self.games, self.games.a("reel")
            head = f"## Slots\n-# {ctx.author.display_name} · bet {g.cash_emoji} {fmt(bet)}"
            for stopped in range(3):
                shown = [g.a(r) for r in reels[:stopped]] + [spin] * (3 - stopped)
                await stage.show(TextView(f"{head}\n# ┃ {' ┃ '.join(shown)} ┃\nSpinning..."))
                await stage.wait(REEL_SECONDS)
        await stage.show(SlotsView(self, ctx, bet, reels, mult, balance))

    @commands.command(name="slots", aliases=["slot"])
    @commands.cooldown(1, 1, commands.BucketType.user)
    async def slots(self, ctx, amount: str = None):
        """Draai de slots. Voorbeeld: slots 10k of slots all

        Twee gelijke x1.25, drie gelijke: kers x4, citroen x6, druif x10, bel x20, diamant x50, zeven x100."""
        if amount is None:  # geen bedrag: knoppen om te kiezen
            return await self.games.open_bet(ctx, "slots")
        bet = await self.read_bet(ctx, amount)
        if bet is not None:
            await self.play_slots(ctx, bet)

    # ---- blackjack ----
    async def start_blackjack(self, ctx, bet: int, interaction=None):
        key = (ctx.guild.id, ctx.author.id)
        if key in self.active_bj:
            msg = self.games.line(f"**{ctx.author.display_name}**, finish your open blackjack game first.")
            return await (interaction.response.send_message(msg, ephemeral=True) if interaction else ctx.send(msg))
        if not await self.games.charge(ctx, bet, interaction):
            return
        view = BlackjackView(self, ctx, bet)
        if view.state == "play":
            self.active_bj.add(key)
        else:  # meteen blackjack of push: eerst uitbetalen, zodat het saldo in het bericht klopt
            view.balance = await self.games.add_balance(ctx.guild.id, ctx.author.id, view.payout)
            view.build()
        await self.show(ctx, view, interaction)

    @commands.command(name="blackjack", aliases=["bj", "21"])
    async def blackjack(self, ctx, amount: str = None):
        """Speel blackjack tegen de dealer. Voorbeeld: bj 10k

        Hit, Stand of Double. Blackjack betaalt 3:2, de dealer staat op 17."""
        if amount is None:  # geen bedrag: knoppen om te kiezen
            return await self.games.open_bet(ctx, "bj")
        bet = await self.read_bet(ctx, amount)
        if bet is not None:
            await self.start_blackjack(ctx, bet)

    # ---- highlow ----
    async def start_highlow(self, ctx, bet: int, interaction=None):
        key = (ctx.guild.id, ctx.author.id)
        if key in self.active_hl:
            msg = self.games.line(f"**{ctx.author.display_name}**, finish your open high low game first.")
            return await (interaction.response.send_message(msg, ephemeral=True) if interaction else ctx.send(msg))
        if not await self.games.charge(ctx, bet, interaction):
            return
        self.active_hl.add(key)
        await self.show(ctx, HighLowView(self, ctx, bet), interaction)

    @commands.command(name="highlow", aliases=["hl", "hilo"])
    async def highlow(self, ctx, amount: str = None):
        """Raad of de volgende kaart hoger of lager is. Voorbeeld: hl 10k

        Elke goede gok verhoogt je multiplier. Cash op tijd uit; een foute gok kost je inzet."""
        if amount is None:  # geen bedrag: knoppen om te kiezen
            return await self.games.open_bet(ctx, "hl")
        bet = await self.read_bet(ctx, amount)
        if bet is not None:
            await self.start_highlow(ctx, bet)

    # ---- lottery ----
    async def lottery_state(self, guild_id: int):
        info = await self.bot.db.fetchone("SELECT ends_at, channel_id FROM lottery WHERE guild_id = ?", guild_id)
        rows = await self.bot.db.fetchall("SELECT user_id, tickets FROM lottery_tickets WHERE guild_id = ?", guild_id)
        return info, rows

    @commands.command(name="lottery", aliases=["lotto", "lot"])
    async def lottery(self, ctx, tickets: str = None):
        """Koop lottery tickets (1,000 per stuk) of bekijk de pot. Voorbeeld: lottery 5

        Elke 24 uur wint één ticket de hele pot. Meer tickets = meer kans. Kopen kan ook met de knoppen."""
        name = ctx.author.display_name
        note = None
        if tickets:
            if tickets.lower() in ("all", "max"):
                count = LOTTERY_MAX_TICKETS
            elif tickets.isdigit() and int(tickets) > 0:
                count = int(tickets)
            else:
                return await self.games.say(ctx, f"**{name}**, how many tickets? Try `lottery 5`.")
            bought, problem = await self.buy_tickets(ctx, count)
            if problem:
                return await self.games.say(ctx, problem) if problem != "charged" else None
            note = f"**{name}** bought **{bought}** ticket{'s' if bought != 1 else ''}."
        view = await self.lottery_view(ctx.guild, note)
        view.message = await ctx.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    async def buy_tickets(self, ctx, count: int, interaction=None) -> tuple[int, str | None]:
        """Koopt tickets voor ctx.author. Geeft (aantal, probleem); probleem 'charged' = melding is al gestuurd."""
        _, rows = await self.lottery_state(ctx.guild.id)
        mine = next((r["tickets"] for r in rows if r["user_id"] == ctx.author.id), 0)
        count = min(count, LOTTERY_MAX_TICKETS - mine)
        if count <= 0:
            return 0, f"**{ctx.author.display_name}**, you already have the max of **{LOTTERY_MAX_TICKETS}** tickets this round."
        if not await self.games.charge(ctx, count * LOTTERY_TICKET, interaction):
            return 0, "charged"
        info, _ = await self.lottery_state(ctx.guild.id)
        if not info:
            await self.bot.db.execute(
                "INSERT INTO lottery (guild_id, ends_at, channel_id) VALUES (?, ?, ?)",
                ctx.guild.id, now() + LOTTERY_DURATION, ctx.channel.id,
            )
        await self.bot.db.execute(
            "INSERT INTO lottery_tickets (guild_id, user_id, tickets) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, user_id) DO UPDATE SET tickets = tickets + excluded.tickets",
            ctx.guild.id, ctx.author.id, count,
        )
        return count, None

    async def lottery_view(self, guild, note: str | None = None) -> "LotteryView":
        info, rows = await self.lottery_state(guild.id)
        return LotteryView(self, info, rows, note)

    @tasks.loop(seconds=60)
    @keep_running
    async def lottery_loop(self):
        async with self.draw_lock:
            due = await self.bot.db.fetchall("SELECT guild_id, channel_id FROM lottery WHERE ends_at <= ?", now())
            for row in due:
                try:  # één mislukte trekking mag de loop niet stoppen
                    await self.draw(row["guild_id"], row["channel_id"])
                except Exception:
                    log.exception("Lottery trekking mislukt in guild %s", row["guild_id"])

    @lottery_loop.before_loop
    async def before_lottery(self):
        await self.bot.wait_until_ready()

    async def draw(self, guild_id: int, channel_id: int):
        rows = await self.bot.db.fetchall("SELECT user_id, tickets FROM lottery_tickets WHERE guild_id = ?", guild_id)
        await self.bot.db.execute("DELETE FROM lottery WHERE guild_id = ?", guild_id)
        await self.bot.db.execute("DELETE FROM lottery_tickets WHERE guild_id = ?", guild_id)
        if not rows:
            return
        total = sum(r["tickets"] for r in rows)
        winner = random.choices([r["user_id"] for r in rows], weights=[r["tickets"] for r in rows])[0]
        pot = total * LOTTERY_TICKET
        await self.games.add_balance(guild_id, winner, pot)
        channel = self.bot.get_channel(channel_id)
        if channel:
            g = self.games
            final = TextView(
                f"## Lottery winner\n<@{winner}> won the pot of {g.a('cashwin')} **{fmt(pot)}**! ({total} tickets in the draw)",
                C_GREEN,
            )
            try:
                if config.GAME_ANIMATIONS:  # eerst de draaiende ballen, dan de winnaar
                    msg = await channel.send(view=TextView(f"## Lottery\n{g.a('draw')} Drawing the winner from **{total}** tickets..."))
                    await asyncio.sleep(DRAW_SECONDS)
                    await msg.edit(view=final, allowed_mentions=discord.AllowedMentions(users=True))
                else:
                    await channel.send(view=final, allowed_mentions=discord.AllowedMentions(users=True))
            except discord.HTTPException:
                pass


async def setup(bot):
    await bot.add_cog(Casino(bot))
