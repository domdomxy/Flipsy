"""Slots, blackjack and roulette. (Coin flip lives with the main economy commands.)"""
import asyncio
import random

import discord
from discord import app_commands
from discord.ext import commands

from core.amounts import Amount
from core.ui import make_embed, reply

from ..catalog import meta
from .base import EconomyCog
from .games import RED, SLOTS, Blackjack, check_bet, roulette, spin, total
from .kitchen import MAX_BET, coins
from .store import EconomyError

SLOT_TABLE = "  ".join(f"{symbol * 3} x{pays}" for symbol, pays in SLOTS.items())


class BlackjackView(discord.ui.View):
    def __init__(self, cog, ctx, game):
        super().__init__(timeout=60)
        self.cog, self.ctx, self.game = cog, ctx, game
        self.message = None
        self.result = None
        self._sync_buttons()

    def _sync_buttons(self):
        self.clear_items()
        if self.result is None:
            self.add_item(self.hit_btn)
            self.add_item(self.stand_btn)
            can_double = len(self.game.player) == 2 and not self.game.done
            if can_double:
                balance = self.cog.wallets.wallet(self.ctx.guild.id, self.ctx.author.id)["balance"]
                self.double_btn.disabled = balance < self.game.bet
                self.add_item(self.double_btn)
        else:
            balance = self.cog.wallets.wallet(self.ctx.guild.id, self.ctx.author.id)["balance"]
            self.again_btn.disabled = balance < self.game.bet
            double_bet = self.game.bet * 2
            self.double_again_btn.disabled = not check_bet(double_bet) or balance < double_bet
            self.add_item(self.again_btn)
            self.add_item(self.double_again_btn)

    def settle(self):
        """Pay once, before any await."""
        self.cog.playing.discard(self.ctx.author.id)
        text, payout = self.game.settle()
        balance = self.cog.wallets.adjust(self.ctx.guild.id, self.ctx.author.id, payout)
        self.result = f"**{text}** Returned {coins(payout)}, balance {coins(balance)}."
        self._sync_buttons()

    def page(self):
        game = self.game
        dealer = game.dealer if self.result else [game.dealer[0], "?"]
        lines = [f"**Your hand:** {' '.join(game.player)} ({total(game.player)})",
                 f"**Dealer:** {' '.join(dealer)}" + (f" ({total(dealer)})" if self.result else ""),
                 f"**Bet:** {coins(game.bet)}"]
        if self.result:
            lines.append(self.result)
        return make_embed(self.ctx, "Blackjack", "\n".join(lines), "brand")

    async def interaction_check(self, interaction):
        if interaction.user.id == self.ctx.author.id:
            return True
        await interaction.response.send_message("Start your own with `/blackjack`.", ephemeral=True)
        return False

    async def act(self, interaction, action):
        if self.result is not None:
            return await interaction.response.defer()
        action()
        if self.game.done:
            self.settle()
        await interaction.response.edit_message(embed=self.page(), view=self)

    @discord.ui.button(label="Hit", style=discord.ButtonStyle.primary)
    async def hit_btn(self, interaction, button):
        await self.act(interaction, self.game.hit)

    @discord.ui.button(label="Stand", style=discord.ButtonStyle.secondary)
    async def stand_btn(self, interaction, button):
        await self.act(interaction, self.game.stand)

    @discord.ui.button(label="Double Down", style=discord.ButtonStyle.success)
    async def double_btn(self, interaction, button):
        if self.result is not None or len(self.game.player) != 2:
            return await interaction.response.defer()
        try:
            self.cog.wallets.pay(self.ctx.guild.id, self.ctx.author.id, self.game.bet)
        except EconomyError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        await self.act(interaction, self.game.double_down)

    async def _restart(self, interaction, bet):
        if self.ctx.author.id in self.cog.playing:
            await interaction.response.send_message("Finish your current hand first.", ephemeral=True)
            return
        if not check_bet(bet):
            await interaction.response.send_message(f"Bet between 1 and {MAX_BET:,}.", ephemeral=True)
            return
        try:
            self.cog.wallets.pay(self.ctx.guild.id, self.ctx.author.id, bet)
        except EconomyError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        self.stop()
        self.cog.playing.add(self.ctx.author.id)
        view = BlackjackView(self.cog, self.ctx, Blackjack(bet))
        if view.game.done:
            view.settle()
        view.message = interaction.message
        await interaction.response.edit_message(embed=view.page(), view=view)

    @discord.ui.button(label="Play Again", style=discord.ButtonStyle.primary)
    async def again_btn(self, interaction, button):
        await self._restart(interaction, self.game.bet)

    @discord.ui.button(label="2x Bet", style=discord.ButtonStyle.success)
    async def double_again_btn(self, interaction, button):
        await self._restart(interaction, self.game.bet * 2)

    async def on_timeout(self):
        if self.result is None:
            self.game.stand()
            self.settle()
        if self.message:
            try:
                await self.message.edit(embed=self.page(), view=None)
            except discord.HTTPException:
                pass


class SlotsView(discord.ui.View):
    """Animated slots with Spin Again and 2x Bet buttons."""

    def __init__(self, cog, ctx, bet):
        super().__init__(timeout=60)
        self.cog, self.ctx, self.bet = cog, ctx, bet
        self.message = None
        self.spinning = False
        self._sync_buttons()

    def _sync_buttons(self):
        balance = self.cog.wallets.wallet(self.ctx.guild.id, self.ctx.author.id)["balance"]
        self.spin_again.disabled = self.spinning or balance < self.bet
        self.double_bet.disabled = self.spinning or not check_bet(self.bet * 2) or balance < self.bet * 2

    async def interaction_check(self, interaction):
        if interaction.user.id == self.ctx.author.id:
            return True
        await interaction.response.send_message("Start your own with `/slots`.", ephemeral=True)
        return False

    async def run_spin(self, interaction=None, bet=None):
        if bet is not None:
            self.bet = bet
        self.spinning = True
        self._sync_buttons()
        reels, multiplier = spin()
        balance = self.cog.wallets.adjust(self.ctx.guild.id, self.ctx.author.id, self.bet * multiplier)

        frames = (
            f"## ? | ? | ?\nSpinning the reels...\n-# Bet: {coins(self.bet)}",
            f"## {reels[0]} | ? | ?\nSpinning...\n-# Bet: {coins(self.bet)}",
            f"## {reels[0]} | {reels[1]} | ?\nAlmost there...\n-# Bet: {coins(self.bet)}",
        )
        if interaction is not None:
            await interaction.response.edit_message(
                embed=make_embed(self.ctx, "Slots", frames[0], "brand"), view=self)
        else:
            self.message = await self.ctx.send(
                embed=make_embed(self.ctx, "Slots", frames[0], "brand"), view=self)

        for frame in frames[1:]:
            await asyncio.sleep(0.45)
            try:
                await self.message.edit(embed=make_embed(self.ctx, "Slots", frame, "brand"), view=self)
            except discord.HTTPException:
                break

        await asyncio.sleep(0.45)
        outcome = ("Three of a kind!" if multiplier > 1 else
                   "A pair, your bet is returned." if multiplier else "No match.")
        kind = "success" if multiplier > 1 else "brand" if multiplier else "error"
        self.spinning = False
        self._sync_buttons()
        final = (f"## {' | '.join(reels)}\n{outcome}\n"
                 f"Returned {coins(self.bet * multiplier)}, balance {coins(balance)}.\n-# {SLOT_TABLE}")
        try:
            await self.message.edit(embed=make_embed(self.ctx, "Slots", final, kind), view=self)
        except discord.HTTPException:
            pass

    async def _replay(self, interaction, bet):
        if self.spinning:
            return await interaction.response.defer()
        if not check_bet(bet):
            await interaction.response.send_message(f"Bet between 1 and {MAX_BET:,}.", ephemeral=True)
            return
        try:
            self.cog.wallets.pay(self.ctx.guild.id, self.ctx.author.id, bet)
        except EconomyError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        await self.run_spin(interaction=interaction, bet=bet)

    @discord.ui.button(label="Spin Again", style=discord.ButtonStyle.primary)
    async def spin_again(self, interaction, button):
        await self._replay(interaction, self.bet)

    @discord.ui.button(label="2x Bet", style=discord.ButtonStyle.success)
    async def double_bet(self, interaction, button):
        await self._replay(interaction, self.bet * 2)

    async def on_timeout(self):
        if self.message:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


class RouletteView(discord.ui.View):
    """Animated roulette wheel with Bet Again, 2x Bet, and quick bet switching."""

    def __init__(self, cog, ctx, bet, pick):
        super().__init__(timeout=60)
        self.cog, self.ctx, self.bet, self.pick = cog, ctx, bet, pick
        self.message = None
        self.spinning = False
        self._sync_buttons()

    def _sync_buttons(self):
        balance = self.cog.wallets.wallet(self.ctx.guild.id, self.ctx.author.id)["balance"]
        self.again_btn.disabled = self.spinning or balance < self.bet
        self.double_btn.disabled = self.spinning or not check_bet(self.bet * 2) or balance < self.bet * 2
        self.switch_select.disabled = self.spinning

    async def interaction_check(self, interaction):
        if interaction.user.id == self.ctx.author.id:
            return True
        await interaction.response.send_message("Start your own with `/roulette`.", ephemeral=True)
        return False

    async def run_wheel(self, interaction=None, bet=None, pick=None):
        if bet is not None:
            self.bet = bet
        if pick is not None:
            self.pick = pick
        self.spinning = True
        self._sync_buttons()
        number, colour, multiplier = roulette(self.pick)
        balance = self.cog.wallets.adjust(self.ctx.guild.id, self.ctx.author.id, self.bet * multiplier)

        preview_num = random.randrange(37)
        preview_colour = "green" if preview_num == 0 else "red" if preview_num in RED else "black"
        spin_embed = make_embed(
            self.ctx, "Roulette",
            f"## {preview_num} {preview_colour}\nSpinning the wheel for **{self.pick}** ({coins(self.bet)})...",
            "brand",
        )
        if interaction is not None:
            await interaction.response.edit_message(embed=spin_embed, view=self)
        else:
            self.message = await self.ctx.send(embed=spin_embed, view=self)

        await asyncio.sleep(0.75)
        outcome = "You win!" if multiplier else "You lose."
        kind = "success" if multiplier else "error"
        self.spinning = False
        self._sync_buttons()
        final = make_embed(
            self.ctx, "Roulette",
            f"## {number} {colour}\n{outcome} You bet on **{self.pick}**.\n"
            f"Returned {coins(self.bet * multiplier)}, balance {coins(balance)}.",
            kind,
        )
        try:
            await self.message.edit(embed=final, view=self)
        except discord.HTTPException:
            pass

    async def _replay(self, interaction, bet, pick):
        if self.spinning:
            return await interaction.response.defer()
        if not check_bet(bet):
            await interaction.response.send_message(f"Bet between 1 and {MAX_BET:,}.", ephemeral=True)
            return
        try:
            self.cog.wallets.pay(self.ctx.guild.id, self.ctx.author.id, bet)
        except EconomyError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        await self.run_wheel(interaction=interaction, bet=bet, pick=pick)

    @discord.ui.button(label="Bet Again", row=0, style=discord.ButtonStyle.primary)
    async def again_btn(self, interaction, button):
        await self._replay(interaction, self.bet, self.pick)

    @discord.ui.button(label="2x Bet", row=0, style=discord.ButtonStyle.success)
    async def double_btn(self, interaction, button):
        await self._replay(interaction, self.bet * 2, self.pick)

    @discord.ui.select(
        row=1,
        placeholder="Switch bet & spin...",
        options=[
            discord.SelectOption(label="Red (2x)", value="red"),
            discord.SelectOption(label="Black (2x)", value="black"),
            discord.SelectOption(label="Even (2x)", value="even"),
            discord.SelectOption(label="Odd (2x)", value="odd"),
            discord.SelectOption(label="Lucky 0 (36x)", value="0"),
        ],
    )
    async def switch_select(self, interaction, select):
        await self._replay(interaction, self.bet, select.values[0])

    async def on_timeout(self):
        if self.message:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


class Casino(EconomyCog):
    def __init__(self, bot):
        super().__init__(bot)
        self.playing = set()

    async def take_bet(self, ctx, bet):
        if not check_bet(bet):
            await reply(ctx, "Casino", f"Bet between 1 and {MAX_BET:,}.", "warning")
            return False
        return await self.attempt(ctx, self.wallets.pay, ctx.author.id, bet) is not None

    @commands.hybrid_command(name="slots", aliases=["sl"], **meta("slots"))
    @commands.guild_only()
    @app_commands.describe(bet="How many noodles to bet")
    async def slots(self, ctx, bet: Amount):
        if not await self.take_bet(ctx, bet):
            return
        view = SlotsView(self, ctx, bet)
        await view.run_spin()

    @commands.hybrid_command(name="blackjack", aliases=["bj"], **meta("blackjack"))
    @commands.guild_only()
    @app_commands.describe(bet="How many noodles to bet")
    async def blackjack(self, ctx, bet: Amount):
        key = ctx.author.id
        if key in self.playing:
            await reply(ctx, "Blackjack", "Finish your current hand first.", "warning")
            return
        self.playing.add(key)
        if not await self.take_bet(ctx, bet):
            self.playing.discard(key)
            return
        view = BlackjackView(self, ctx, Blackjack(bet))
        if view.game.done:
            view.settle()
        try:
            view.message = await ctx.send(embed=view.page(), view=view)
        except Exception:
            self.playing.discard(key)
            raise

    @commands.hybrid_command(name="roulette", aliases=["rl"], **meta("roulette"))
    @commands.guild_only()
    @app_commands.describe(bet="How many noodles to bet", pick="red, black, even, odd or a number from 0 to 36")
    async def roulette(self, ctx, bet: Amount, pick: str):
        pick = pick.lower()
        if pick not in ("red", "black", "even", "odd", *map(str, range(37))):
            await reply(ctx, "Roulette", "Pick red, black, even, odd or a number from 0 to 36.", "warning")
            return
        if not await self.take_bet(ctx, bet):
            return
        view = RouletteView(self, ctx, bet, pick)
        await view.run_wheel()


async def setup(bot):
    await bot.add_cog(Casino(bot))
