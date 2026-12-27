"""Noodles: claim daily, cook dishes, fill the recipe book and upgrade your stall."""
import time
from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands

from core.ui import COLORS, make_embed, reply

from ..catalog import meta
from . import kitchen, kitchen_art, ranks
from .kitchen import coins
from .base import EconomyCog
from .confirm import confirm
from .games import check_bet
from .inventory import open_inventory
from .kitchen import MAX_BET, coins
from .profile import open_profile
from .shop import ShopView, offers, purchase
from .tabs import send_tabs
from .store import EconomyError
from .rules import RULES_VERSION, rules_embed


class LocationSelectView(discord.ui.View):
    """Select menu at the bottom of !cook / !deliver to switch unlocked locations."""

    def __init__(self, wallets, owner_id, field, options, active, locked=None):
        super().__init__(timeout=120)
        self.wallets = wallets
        self.owner_id = owner_id
        self.field = field
        self.locked = locked or {}  # label: economy level that unlocks it
        select = discord.ui.Select(
            placeholder="Switch location...",
            options=[
                discord.SelectOption(label=label, value=label, description=desc, default=(label == active))
                for label, desc in options
            ],
        )
        select.callback = self.on_select
        self.add_item(select)

    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Run your own command to change your location.", ephemeral=True)
        return False

    async def on_select(self, interaction: discord.Interaction):
        chosen = interaction.data["values"][0]
        if chosen in self.locked:
            await interaction.response.send_message(
                f"**{chosen}** unlocks at economy level {self.locked[chosen]}.", ephemeral=True)
            return
        self.wallets.set_choice(interaction.guild.id, self.owner_id, self.field, chosen)
        for item in self.children:
            if isinstance(item, discord.ui.Select):
                for opt in item.options:
                    opt.default = opt.value == chosen
        await interaction.response.edit_message(view=self)
        await interaction.followup.send(f"Location set to **{chosen}** for next time.", ephemeral=True)


def cook_embed(ctx, result):
    """The dish, what it paid and what's in the wallet. Extras only when they happen."""
    notes = [f"{result['rarity']} dish, made at your {result['kitchen']}."]
    if result["new"]:
        notes.append(f"New in your recipe book ({result['found']}/{len(kitchen.DISHES)}): "
                     f"{coins(result['bonus'])} extra")
    if result["goal"]:
        notes.append(f"Daily goal done: {coins(result['goal'])} extra")
    embed = make_embed(ctx, result["dish"], "\n".join(notes), "brand")
    embed.set_author(name=ctx.author.display_name, icon_url=ctx.author.display_avatar.url)
    embed.remove_footer()
    embed.timestamp = None
    embed.add_field(name="Earned", value=coins(result["pay"]))
    embed.add_field(name="Balance", value=coins(result["balance"]))
    return embed


class CoinflipView(discord.ui.View):
    """Interactive coin flip with Flip Heads, Flip Tails, and 2x Bet buttons."""

    def __init__(self, cog, ctx, bet):
        super().__init__(timeout=60)
        self.cog, self.ctx, self.bet = cog, ctx, bet
        self.message = None
        self._sync_buttons()

    def _sync_buttons(self):
        balance = self.cog.wallets.wallet(self.ctx.guild.id, self.ctx.author.id)["balance"]
        self.heads_btn.disabled = balance < self.bet
        self.tails_btn.disabled = balance < self.bet
        self.double_btn.disabled = not check_bet(self.bet * 2) or balance < self.bet * 2

    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.user.id == self.ctx.author.id:
            return True
        await interaction.response.send_message("Start your own with `/coinflip`.", ephemeral=True)
        return False

    async def _flip(self, interaction: discord.Interaction, guess: str, bet: int):
        if not check_bet(bet):
            await interaction.response.send_message(f"Bet between 1 and {MAX_BET:,}.", ephemeral=True)
            return
        try:
            side, won, balance = self.cog.wallets.coinflip(self.ctx.guild.id, self.ctx.author.id, bet, guess)
        except EconomyError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        self.bet = bet
        self._sync_buttons()
        embed = make_embed(
            self.ctx, "Coin flip",
            f"It's **{side}**! You {'won' if won else 'lost'} {coins(bet)} "
            f"and now have {coins(balance)}.",
            "success" if won else "error",
        )
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Flip Heads", style=discord.ButtonStyle.primary)
    async def heads_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._flip(interaction, "heads", self.bet)

    @discord.ui.button(label="Flip Tails", style=discord.ButtonStyle.primary)
    async def tails_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._flip(interaction, "tails", self.bet)

    @discord.ui.button(label="2x Bet (Heads)", style=discord.ButtonStyle.success)
    async def double_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._flip(interaction, "heads", self.bet * 2)

    async def on_timeout(self):
        if self.message:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


def balance_embed(member, wallet, place, prefix, now):
    """Coins first, three facts under them; the rest belongs to the profile."""
    embed = discord.Embed(description=f"## {coins(wallet['balance'])}", color=COLORS["brand"])
    embed.set_author(name=f"{member.display_name}'s balance", icon_url=member.display_avatar.url)
    ready = wallet["daily_at"] + kitchen.DAILY_WAIT
    streak = wallet["streak"]
    embed.add_field(name="Global rank", value=f"#{place:,}" if place else "Unranked")
    embed.add_field(name="Daily streak", value=f"{streak} day{'' if streak == 1 else 's'}")
    embed.add_field(name="Next daily", value="Ready now" if now >= ready else f"<t:{int(ready) + 1}:R>")
    embed.set_footer(text=f"{prefix}profile for upgrades, recipes and more")
    return embed


class Economy(EconomyCog):
    @commands.hybrid_command(name="economyrules", aliases=["erules"], **meta("economyrules"))
    @commands.guild_only()
    async def economyrules(self, ctx):
        if self.wallets.has_agreed(ctx.guild.id, ctx.author.id, RULES_VERSION):
            await ctx.send(embed=rules_embed(ctx.bot, ctx.guild))
        else:
            await self.ask_to_agree(ctx)

    @commands.hybrid_command(name="daily", **meta("daily"))
    @commands.guild_only()
    async def daily(self, ctx):
        now = time.time()
        result = await self.attempt(ctx, self.wallets.daily, ctx.author.id, now)
        if result is None:
            return
        reward, streak, balance = result
        to_bonus = 7 - streak % 7
        await reply(ctx, "Daily bowl",
                    f"You claimed {coins(reward)}.\n"
                    f"**Streak:** {streak} day(s), weekly bonus in {to_bonus}\n"
                    f"**Balance:** {coins(balance)}", "brand")
        self.record_task(ctx, "daily")
        await self.schedule_reminder(ctx, "daily", now + kitchen.DAILY_WAIT)

    @commands.hybrid_command(name="cook", **meta("cook"))
    @commands.guild_only()
    async def cook(self, ctx):
        result = await self.attempt(ctx, self.wallets.cook, ctx.author.id, time.time())
        if result is None:
            return
        level = self.economy_level(ctx) if hasattr(self, "bot") else 0
        choices, locked = [], {}
        for required, name, mult in kitchen.KITCHENS:  # every kitchen, so people see what's ahead
            detail = f"{mult}x pay"
            if level < required:
                locked[name] = required
                detail += f", unlocks at level {required}"
            choices.append((name, detail))
        view = LocationSelectView(
            self.wallets, ctx.author.id, "kitchen", choices, result["kitchen"], locked)
        embed = cook_embed(ctx, result)
        embed.set_image(url="attachment://kitchen.png")
        picture = discord.File(kitchen_art.render(result["kitchen"], result["rarity"]), "kitchen.png")
        await ctx.send(embed=embed, file=picture, view=view)
        self.record_task(ctx, "cook")
        await self.schedule_reminder(ctx, "cook", result["next"])

    @commands.hybrid_command(name="balance", aliases=["bal", "noodles"], **meta("balance"))
    @commands.guild_only()
    async def balance(self, ctx, member: discord.Member = None):
        member = member or ctx.author
        wallet = self.wallets.wallet(ctx.guild.id, member.id)
        place = self.wallets.place(ctx.guild.id, member.id)
        await ctx.send(embed=balance_embed(member, wallet, place, self.bot.prefixes.get(ctx.guild),
                                           time.time()))

    @commands.hybrid_command(name="profile", aliases=["me"], **meta("profile"))
    @commands.guild_only()
    @app_commands.describe(member="Whose profile (yours if empty)")
    async def profile(self, ctx, member: discord.Member = None):
        await open_profile(ctx, self.wallets, member or ctx.author)

    @commands.hybrid_command(name="inventory", aliases=["inv", "bag"], **meta("inventory"))
    @commands.guild_only()
    @app_commands.describe(member="Whose inventory (yours if empty)")
    async def inventory(self, ctx, member: discord.Member = None):
        await open_inventory(ctx, self.wallets, member or ctx.author)

    @commands.hybrid_command(name="recipes", aliases=["book"], **meta("recipes"))
    @commands.guild_only()
    async def recipes(self, ctx):
        await open_profile(ctx, self.wallets, ctx.author, "kitchen")

    @commands.hybrid_command(name="shop", **meta("shop"))
    @commands.guild_only()
    @app_commands.describe(category="Which shelf to open")
    async def shop(self, ctx, category: Literal["weapons", "kitchen", "backgrounds", "frames"] = "weapons"):
        view = ShopView(self.bot, self.wallets, ctx.guild, ctx.author.id, category)
        view.message = await ctx.send(embed=view.embed(), view=view)

    @commands.hybrid_command(name="buy", **meta("buy"))
    @commands.guild_only()
    @app_commands.describe(item="Weapon or kitchen tool to buy")
    async def buy(self, ctx, item: Literal["bow", "shotgun", "rifle", "pot", "stove", "chopsticks", "wok"]):
        category = "kitchen" if item in kitchen.UPGRADES else "weapons"
        if category == "weapons" and item in self.wallets.wallet(ctx.guild.id, ctx.author.id)["weapons"]:
            await reply(ctx, "Already yours", f"Use `{self.bot.prefixes.get(ctx.guild)}arm {item}` to equip it.",
                        "warning")
            return
        offer = offers(self.wallets.wallet(ctx.guild.id, ctx.author.id), category)[item]
        name = offer.name
        if offer.action == "buy" and not await confirm(
                ctx, "Confirm purchase", f"Buy **{name}** for {coins(offer.price)}?"):
            return
        if offers(self.wallets.wallet(ctx.guild.id, ctx.author.id), category)[item] != offer:
            await reply(ctx, "Noodles", "Your stall changed, so run the command again.", "warning")
            return
        try:
            purchase(self.wallets, ctx.guild.id, ctx.author.id, category, item)
        except EconomyError as error:
            await reply(ctx, "Noodles", str(error), "warning")
            return
        balance = self.wallets.wallet(ctx.guild.id, ctx.author.id)["balance"]
        await reply(ctx, "Bought", f"{name} is yours. You have {coins(balance)} left.", "success")

    @commands.hybrid_command(name="give", **meta("give"))
    @commands.guild_only()
    @app_commands.describe(member="Who gets the noodles", amount="How many")
    async def give(self, ctx, member: discord.Member, amount: int):
        if member.bot or member == ctx.author or amount < 1:
            await reply(ctx, "Noodles", "Give at least 1 noodle to another person, not a bot.", "warning")
            return
        if not self.wallets.has_agreed(ctx.guild.id, member.id, RULES_VERSION):
            await reply(ctx, "Noodles", f"{member.mention} hasn't agreed to the economy rules yet.", "warning")
            return
        have = self.wallets.wallet(ctx.guild.id, ctx.author.id)["balance"]
        if amount > have:
            await reply(ctx, "Noodles", f"You only have {coins(have)}.", "warning")
            return
        if not await confirm(ctx, "Confirm gift", f"Give {coins(amount)} to {member.mention}?\n"
                                                  f"You'll have {coins(have - amount)} left."):
            return
        balance = await self.attempt(ctx, self.wallets.give, ctx.author.id, member.id, amount)
        if balance is not None:
            await reply(ctx, "Noodles shared",
                        f"You gave {member.mention} {coins(amount)}. You have {coins(balance)} left.", "success")

    @commands.hybrid_command(name="rich", aliases=["richest"], **meta("rich"))
    @commands.guild_only()
    async def rich(self, ctx):
        def render(key):
            if key == "coins":
                rows = self.wallets.richest(ctx.guild.id)
                lines = [f"**{place}.** <@{user}>: {coins(balance)}" for place, (user, balance, _) in enumerate(rows, 1)]
                mine = self.wallets.place(ctx.guild.id, ctx.author.id)
                if mine and mine > len(rows):
                    lines.append(f"\nYou are **#{mine}**.")
                return make_embed(ctx, "Richest stalls", "\n".join(lines) or "No noodles yet.", "brand")
            rows = self.wallets.top_xp()
            lines = [f"**{place}.** <@{user}>: level {ranks.level_of(xp)} ({xp:,} XP)"
                     for place, (user, xp) in enumerate(rows, 1)]
            return make_embed(ctx, "Top economy levels", "\n".join(lines) or "No one has worked yet.", "brand")

        tabs = {"coins": ("Richest", "Most noodles"), "level": ("Economy level", "Most work done")}
        await send_tabs(ctx, tabs, render, "coins")

    @commands.hybrid_command(name="cooldowns", aliases=["cd"], **meta("cooldowns"))
    @commands.guild_only()
    async def cooldowns(self, ctx):
        await open_profile(ctx, self.wallets, ctx.author, "cooldowns")

    @commands.hybrid_command(name="deliver", **meta("deliver"))
    @commands.guild_only()
    async def deliver(self, ctx):
        now = time.time()
        result = await self.attempt(ctx, self.wallets.deliver, ctx.author.id, now)
        if result:
            pay, balance, place = result
            ready = now + kitchen.deliver_wait(place)
            embed = make_embed(ctx, place, "Order dropped off.", "brand")
            embed.set_author(name=ctx.author.display_name, icon_url=ctx.author.display_avatar.url)
            embed.remove_footer()
            embed.timestamp = None
            embed.add_field(name="Earned", value=coins(pay))
            embed.add_field(name="Balance", value=coins(balance))
            embed.add_field(name="Next order", value=f"<t:{int(ready) + 1}:R>")

            options = {}
            unlocked = kitchen.unlocked_places(self.economy_level(ctx) if hasattr(self, "bot") else 0)
            if len(unlocked) > 1:
                choices = [(name, f"{low}-{high} noodles, {kitchen.deliver_wait(name) // 60} min")
                           for _, name, (low, high) in unlocked]
                options["view"] = LocationSelectView(
                    self.wallets, ctx.author.id, "deliver_place", choices, place)
            await ctx.send(embed=embed, **options)
            self.record_task(ctx, "deliver")
            await self.schedule_reminder(ctx, "deliver", ready)

    @commands.hybrid_command(name="coinflip", aliases=["cf"], **meta("coinflip"))
    @commands.guild_only()
    @commands.cooldown(1, 5, commands.BucketType.user)
    @app_commands.describe(bet="How many noodles to bet", guess="Heads or tails")
    async def coinflip(self, ctx, bet: int, guess: Literal["heads", "tails"] = "heads"):
        result = await self.attempt(ctx, self.wallets.coinflip, ctx.author.id, bet, guess)
        if result:
            side, won, balance = result
            view = CoinflipView(self, ctx, bet)
            embed = make_embed(
                ctx, "Coin flip",
                f"It's **{side}**! You {'won' if won else 'lost'} {coins(bet)} "
                f"and now have {coins(balance)}.",
                "success" if won else "error",
            )
            view.message = await ctx.send(embed=embed, view=view)

    async def change_balance(self, ctx, member, amount, sign):
        if member.bot or not 1 <= amount <= 1_000_000_000:
            await reply(ctx, "Noodles", "Pick a person and an amount from 1 to 1,000,000,000.", "warning")
            return
        have = self.wallets.wallet(ctx.guild.id, member.id)["balance"]
        question = (f"Give {coins(amount)} to {member.mention}?" if sign > 0
                    else f"Take {coins(min(amount, have))} from {member.mention}?")
        if not await confirm(ctx, "Confirm balance change",
                             f"{question}\nTheir balance is {coins(have)}."):
            return
        balance = self.wallets.adjust(ctx.guild.id, member.id, sign * amount)
        action = f"Gave {coins(amount)} to" if sign > 0 else f"Took up to {coins(amount)} from"
        await reply(ctx, "Noodles", f"{action} {member.mention}. Balance: {coins(balance)}.", "success")

    @commands.hybrid_command(name="gift", hidden=True, **meta("gift"))
    @app_commands.default_permissions(administrator=True)
    @commands.guild_only()
    @commands.is_owner()
    async def gift(self, ctx, member: discord.Member, amount: int):
        await self.change_balance(ctx, member, amount, 1)

    @commands.hybrid_command(name="take", hidden=True, **meta("take"))
    @app_commands.default_permissions(administrator=True)
    @commands.guild_only()
    @commands.is_owner()
    async def take(self, ctx, member: discord.Member, amount: int):
        await self.change_balance(ctx, member, amount, -1)


async def setup(bot):
    await bot.add_cog(Economy(bot))
