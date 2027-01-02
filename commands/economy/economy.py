"""Noodles: claim daily, cook dishes, fill the recipe book and upgrade your stall."""
import asyncio
import time
from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands

from core.amounts import Amount
from core.box import box, container, disable
from core.ui import COLORS, make_embed, reply

from . import gear_hud
from .icons import named
from ..catalog import meta
from . import delivery_art, hunt_art, item_art, kitchen, kitchen_art, ranks
from .base import EconomyCog
from .confirm import confirm
from .games import check_bet
from .inventory import open_inventory
from .item_ids import CODES
from .item_info import WHERE, animal_card, card as item_card, find, find_animal, home_of
from .kitchen import MAX_BET, coins
from .profile import open_profile
from .shop import ShopView, offers, purchase
from .tabs import send_tabs
from .store import EconomyError
from . import custom_items
from .rules import RULES_VERSION, rules_embed


class LocationSelectView(discord.ui.LayoutView):
    """The !cook / !deliver box, with a menu to switch between unlocked locations."""

    def __init__(self, embed, wallets, owner_id, field, options, active, locked=None):
        super().__init__(timeout=120)
        self.wallets = wallets
        self.owner_id = owner_id
        self.field = field
        self.locked = locked or {}  # label: economy level that unlocks it
        self.select = discord.ui.Select(
            placeholder="Switch location...",
            options=[
                discord.SelectOption(label=label, value=label, description=desc, default=(label == active))
                for label, desc in options
            ],
        )
        self.select.callback = self.on_select
        self.add_item(container(embed, bottom=[[self.select]]))

    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Run your own command to change your location.", ephemeral=True)
        return False

    async def on_select(self, interaction: discord.Interaction):
        chosen = interaction.data["values"][0]
        if chosen in self.locked:
            await interaction.response.send_message(
                f"**{chosen}** needs level {self.locked[chosen]}.", ephemeral=True)
            return
        self.wallets.set_choice(interaction.guild.id, self.owner_id, self.field, chosen)
        for opt in self.select.options:
            opt.default = opt.value == chosen
        await interaction.response.edit_message(view=self)
        await interaction.followup.send(f"Location set to **{chosen}** for next time.", ephemeral=True)


def cook_embed(ctx, result):
    """The dish, what it paid and what's in the wallet. Extras only when they happen."""
    notes = [f"{result['rarity']} dish, made at your {result['kitchen']}."]
    if result["new"]:
        notes.append(f"New in your recipe book ({result['found']}/{len(kitchen.DISHES)}): "
                     f"{coins(result['bonus'])} extra")
    for name, level in result.get("broken", ()):
        notes.append(f"Your {name.lower()} broke" + (f" and is now level {level}." if level else "."))
    if result["goal"]:
        notes.append(f"Daily goal done: {coins(result['goal'])} extra")
    embed = make_embed(ctx, named(result["dish"]), "\n".join(notes), "brand")
    embed.set_author(name=ctx.author.display_name, icon_url=ctx.author.display_avatar.url)
    embed.add_field(name="Earned", value=coins(result["pay"]))
    embed.add_field(name="Balance", value=coins(result["balance"]))
    return embed


class CoinflipView(discord.ui.LayoutView):
    """The coin flip box, with Flip Heads, Flip Tails and 2x Bet buttons."""

    def __init__(self, cog, ctx, bet, embed):
        super().__init__(timeout=60)
        self.cog, self.ctx, self.bet = cog, ctx, bet
        self.message = None
        self.draw(embed)

    def draw(self, embed):
        balance = self.cog.wallets.wallet(self.ctx.guild.id, self.ctx.author.id)["balance"]
        short = balance < self.bet
        buttons = []
        for label, guess, factor, style, disabled in (
                ("Heads", "heads", 1, discord.ButtonStyle.primary, short),
                ("Tails", "tails", 1, discord.ButtonStyle.primary, short),
                ("2x Heads", "heads", 2, discord.ButtonStyle.success,
                 not check_bet(self.bet * 2) or balance < self.bet * 2)):
            button = discord.ui.Button(label=label, style=style, disabled=disabled)
            button.callback = self._chooser(guess, factor)
            buttons.append(button)
        self.clear_items()
        self.add_item(container(embed, bottom=[buttons]))

    def _chooser(self, guess, factor):
        async def choose(interaction):
            await self._flip(interaction, guess, self.bet * factor)
        return choose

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
        self.draw(coinflip_embed(self.ctx, side, won, bet, balance))
        await interaction.response.edit_message(view=self)

    async def on_timeout(self):
        disable(self)
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


def coinflip_embed(ctx, side, won, bet, balance):
    return make_embed(
        ctx, "Coin flip",
        f"It's **{side}**! You {'won' if won else 'lost'} {coins(bet)} and now have {coins(balance)}.",
        "success" if won else "error")


def balance_embed(member, wallet, place, prefix, now):
    """Coins first, three facts under them; the rest belongs to the profile."""
    embed = discord.Embed(description=f"## {coins(wallet['balance'])}", color=COLORS["brand"])
    embed.set_author(name=f"{member.display_name}'s balance", icon_url=member.display_avatar.url)
    ready = kitchen.daily_ready(wallet["daily_at"])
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

    @commands.hybrid_command(name="daily", aliases=["d"], **meta("daily"))
    @commands.guild_only()
    async def daily(self, ctx):
        now = time.time()
        result = await self.attempt(ctx, self.wallets.daily, ctx.author.id, now)
        if result is None:
            return
        reward, streak, balance = result
        to_bonus = 7 - streak % 7
        embed = make_embed(ctx, "Daily bowl", f"You claimed {coins(reward)}.", "brand")
        embed.add_field(name="Streak", value=f"{streak} day(s), weekly bonus in {to_bonus}")
        embed.add_field(name="Balance", value=coins(balance))
        await ctx.send(view=box(embed))
        self.record_task(ctx, "daily")
        await self.schedule_reminder(ctx, "daily", kitchen.daily_ready(now))

    @commands.hybrid_command(name="cook", aliases=["c"], **meta("cook"))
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
                detail += f", level {required}"
            choices.append((name, detail))
        embed = cook_embed(ctx, result)
        embed.set_image(url="attachment://kitchen.png")
        wallet = self.wallets.wallet(ctx.guild.id, ctx.author.id)
        drawn = await asyncio.to_thread(  # drawing must not freeze the rest of the bot
            lambda: gear_hud.add(kitchen_art.render(result["kitchen"], result["rarity"]),
                                 gear_hud.tool_rows(wallet, kitchen.COOKING_TOOLS)))
        picture = discord.File(drawn, "kitchen.png")
        view = LocationSelectView(
            embed, self.wallets, ctx.author.id, "kitchen", choices, result["kitchen"], locked)
        await ctx.send(file=picture, view=view)
        self.record_task(ctx, "cook")
        await self.schedule_reminder(ctx, "cook", result["next"])

    @commands.hybrid_command(name="balance", aliases=["bal", "noodles"], **meta("balance"))
    @commands.guild_only()
    async def balance(self, ctx, member: discord.Member = None):
        member = member or ctx.author
        wallet = self.wallets.wallet(ctx.guild.id, member.id)
        place = self.wallets.place(ctx.guild.id, member.id)
        await ctx.send(view=box(balance_embed(member, wallet, place, self.bot.prefixes.get(ctx.guild),
                                              time.time())))

    @commands.hybrid_command(name="profile", aliases=["me", "pf"], **meta("profile"))
    @commands.guild_only()
    @app_commands.describe(member="Whose profile (yours if empty)")
    async def profile(self, ctx, member: discord.Member = None):
        await open_profile(ctx, self.wallets, member or ctx.author)

    @commands.hybrid_command(name="inventory", aliases=["inv", "bag"], **meta("inventory"))
    @commands.guild_only()
    @app_commands.describe(member="Whose inventory (yours if empty)")
    async def inventory(self, ctx, member: discord.Member = None):
        await open_inventory(ctx, self.wallets, member or ctx.author)

    @commands.hybrid_command(name="recipes", aliases=["book", "rc"], **meta("recipes"))
    @commands.guild_only()
    async def recipes(self, ctx):
        await open_profile(ctx, self.wallets, ctx.author, "kitchen")

    @commands.hybrid_command(name="shop", aliases=["sh"], **meta("shop"))
    @commands.guild_only()
    @app_commands.describe(category="Which shelf to open")
    async def shop(self, ctx, category: Literal["weapons", "kitchen", "backgrounds", "boards", "frames"] = "weapons"):
        view = ShopView(self.bot, self.wallets, ctx.guild, ctx.author.id, category)
        view.message = await ctx.send(view=view)

    @commands.hybrid_command(name="use", aliases=["equip", "eq"], **meta("use"))
    @commands.guild_only()
    @app_commands.describe(item="An item's ID or name")
    async def use(self, ctx, *, item: str):
        found = await self.one_item(ctx, "Equip", item)
        if found is None:
            return
        category, key, offer = found
        prefix = self.bot.prefixes.get(ctx.guild)
        if category == "kitchen":
            await reply(ctx, "Equip", f"{offer.name} works as soon as you own it, there's nothing to equip.", "info")
        elif offer.status.startswith("Equipped"):
            await reply(ctx, "Equip", f"{offer.name} is already equipped.", "info")
        elif offer.action != "equip":  # equipping never spends noodles
            await reply(ctx, "Not yours yet", f"Buy it first: `{prefix}buy {CODES[category, key]}`", "warning")
        else:
            purchase(self.wallets, ctx.guild.id, ctx.author.id, category, key)
            await self.show_item(ctx, category, key, "Equipped")

    async def one_item(self, ctx, title, text):
        """(category, key, offer) for an ID or name, or None after saying what's wrong."""
        matches = find(text)
        if not matches:
            prefix = self.bot.prefixes.get(ctx.guild)
            await reply(ctx, title, f"I don't know that item. Names and IDs are in `{prefix}shop`.", "warning")
            return None
        if len(matches) > 1:
            choices = " or ".join(f"`{CODES[match]}` ({WHERE[match[0]].lower()})" for match in matches)
            await reply(ctx, title, f"That name is sold twice. Use {choices}.", "warning")
            return None
        category, key = matches[0]
        return category, key, offers(self.wallets.wallet(ctx.guild.id, ctx.author.id), category)[key]

    async def show_item(self, ctx, category, key, notice=None):
        await ctx.defer()  # a preview can take longer than Discord's 3 seconds
        wallet = self.wallets.wallet(ctx.guild.id, ctx.author.id)
        embed = item_card(ctx, wallet, offers(wallet, category)[key], category)
        if notice:
            embed.title = f"{notice}: {embed.title}"
        embed.set_image(url="attachment://item.png")
        image = await item_art.picture(category, key, ctx.author, ctx.guild, wallet)
        await ctx.send(embed=embed, file=discord.File(image, "item.png"))

    @commands.hybrid_command(name="item", aliases=["it"], **meta("item"))
    @commands.guild_only()
    @app_commands.describe(item="An item's ID or name")
    async def item(self, ctx, *, item: str):
        animal = find_animal(item)
        if animal:
            wallet = self.wallets.wallet(ctx.guild.id, ctx.author.id)
            picture = discord.File(hunt_art.render_habitat(home_of(animal)[1], animal), "habitat.png")
            await ctx.send(embed=animal_card(ctx, wallet, animal), file=picture)
            return
        found = await self.one_item(ctx, "Item", item)
        if found:
            await self.show_item(ctx, found[0], found[1])

    @commands.hybrid_command(name="buy", aliases=["by"], **meta("buy"))
    @commands.guild_only()
    @app_commands.describe(item="An item's ID or name")
    async def buy(self, ctx, *, item: str):
        found = await self.one_item(ctx, "Buy", item)
        if found is None:
            return
        category, key, offer = found
        if offer.action != "buy":
            await reply(ctx, "Buy", f"{offer.name}: {offer.status}.", "info")
            return
        if not await confirm(ctx, "Confirm purchase", f"Buy **{offer.name}** for {coins(offer.price)}?"):
            return
        # Things may have changed while the question was open.
        if offers(self.wallets.wallet(ctx.guild.id, ctx.author.id), category)[key] != offer:
            await reply(ctx, "Buy", "That item changed while you were deciding. Try again.", "warning")
            return
        try:
            purchase(self.wallets, ctx.guild.id, ctx.author.id, category, key)
        except EconomyError as error:
            await reply(ctx, "Buy", str(error), "warning")
            return
        await self.show_item(ctx, category, key, "Bought")

    @commands.hybrid_command(name="give", aliases=["gv"], **meta("give"))
    @commands.guild_only()
    @app_commands.describe(member="Who gets the noodles", amount="How many")
    async def give(self, ctx, member: discord.Member, amount: Amount):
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

    @commands.hybrid_command(name="deliver", aliases=["dl"], **meta("deliver"))
    @commands.guild_only()
    async def deliver(self, ctx):
        now = time.time()
        result = await self.attempt(ctx, self.wallets.deliver, ctx.author.id, now)
        if result:
            pay, balance, place = result
            ready = now + kitchen.deliver_wait(place, self.wallets.wallet(ctx.guild.id, ctx.author.id)["upgrades"])
            embed = make_embed(ctx, place, "Order dropped off.", "brand")
            embed.set_author(name=ctx.author.display_name, icon_url=ctx.author.display_avatar.url)
            embed.add_field(name="Earned", value=coins(pay))
            embed.add_field(name="Balance", value=coins(balance))
            embed.add_field(name="Next order", value=f"<t:{int(ready) + 1}:R>")

            embed.set_image(url="attachment://delivery.png")
            wallet = self.wallets.wallet(ctx.guild.id, ctx.author.id)
            drawn = await asyncio.to_thread(
                lambda: gear_hud.add(delivery_art.render(place, wallet["upgrades"]),
                                     gear_hud.tool_rows(wallet, kitchen.delivery_tools())))
            picture = discord.File(drawn, "delivery.png")

            unlocked = kitchen.unlocked_places(self.economy_level(ctx) if hasattr(self, "bot") else 0)
            if len(unlocked) > 1:
                choices = [(name, f"{low}-{high} noodles, {kitchen.deliver_wait(name) // 60} min")
                           for _, name, (low, high) in unlocked]
                view = LocationSelectView(embed, self.wallets, ctx.author.id, "deliver_place", choices, place)
            else:
                view = box(embed)
            await ctx.send(file=picture, view=view)
            self.record_task(ctx, "deliver")
            await self.schedule_reminder(ctx, "deliver", ready)

    @commands.hybrid_command(name="coinflip", aliases=["cf"], **meta("coinflip"))
    @commands.guild_only()
    @commands.cooldown(1, 5, commands.BucketType.user)
    @app_commands.describe(bet="How many noodles to bet", guess="Heads or tails")
    async def coinflip(self, ctx, bet: Amount, guess: Literal["heads", "tails"] = "heads"):
        result = await self.attempt(ctx, self.wallets.coinflip, ctx.author.id, bet, guess)
        if result:
            side, won, balance = result
            view = CoinflipView(self, ctx, bet, coinflip_embed(ctx, side, won, bet, balance))
            view.message = await ctx.send(view=view)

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
    async def gift(self, ctx, member: discord.Member, amount: Amount):
        await self.change_balance(ctx, member, amount, 1)

    @commands.hybrid_command(name="take", hidden=True, **meta("take"))
    @app_commands.default_permissions(administrator=True)
    @commands.guild_only()
    @commands.is_owner()
    async def take(self, ctx, member: discord.Member, amount: Amount):
        await self.change_balance(ctx, member, amount, -1)


async def setup(bot):
    custom_items.load()
    await bot.add_cog(Economy(bot))
