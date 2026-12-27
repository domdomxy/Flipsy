"""The Midnight Pot: members cook for one customer together, and choose when to walk away."""
import asyncio
import collections
import time
from typing import Literal

import discord
from discord.ext import commands

from core.box import NO_PINGS
from core.ui import COLORS, reply

from ..catalog import meta
from . import pot_rules as rules
from .base import EconomyCog
from .kitchen import coins
from .rules import RULES_VERSION
from .store import EconomyError


class Phase(discord.ui.LayoutView):
    """One step of a pot: a box with buttons, open until everyone has acted or time is up."""

    def __init__(self):
        super().__init__(timeout=None)
        self.done = asyncio.Event()
        self.message = None

    def show(self, title, *sections, buttons=(), kind="brand"):
        """A box: the heading, each section under its own divider, then the buttons."""
        items = [discord.ui.TextDisplay(f"### {title}")]
        for section in sections:
            items += [discord.ui.Separator(), discord.ui.TextDisplay(section)]
        if buttons:
            items += [discord.ui.Separator(), discord.ui.ActionRow(*buttons)]
        self.clear_items()
        self.add_item(discord.ui.Container(*items, accent_colour=COLORS[kind]))

    def button(self, label, style, callback):
        item = discord.ui.Button(label=label, style=style)

        async def pressed(interaction):
            if self.done.is_set():
                return await whisper(interaction, "Too late, that step is over.")
            await callback(interaction)
        item.callback = pressed
        return item

    async def wait_for(self, seconds):
        try:
            await asyncio.wait_for(self.done.wait(), seconds)
        except asyncio.TimeoutError:
            pass
        self.done.set()
        self.stop()


async def whisper(interaction, text):
    await interaction.response.send_message(text, ephemeral=True, allowed_mentions=NO_PINGS)


class Table:
    """One game in one channel. bowls holds what each member still cooking stands to take."""

    def __init__(self, cog, ctx):
        self.cog, self.ctx = cog, ctx
        self.bowls = {}
        self.guest = rules.guest()
        self.round = self.good = self.bad = 0
        self.perfect = collections.Counter()
        self.log = []
        self.started = False

    async def post(self, view):
        send = self.ctx.send if view.message is None and not self.round else self.ctx.channel.send
        view.message = await send(view=view, allowed_mentions=NO_PINGS)

    async def close(self, view, title, *sections, kind="brand"):
        view.show(title, *sections, kind=kind)
        try:
            await view.message.edit(view=view, allowed_mentions=NO_PINGS)
        except discord.HTTPException:
            pass

    # ---- Money

    def join(self, user_id):
        """Returns why they can't sit down, or None once their entry is paid."""
        guild_id = self.ctx.guild.id
        if user_id in self.bowls:
            return "You're already at the pot."
        if not self.cog.wallets.has_agreed(guild_id, user_id, RULES_VERSION):
            return "Agree to the economy rules first: run `/economyrules`."
        if user_id in self.cog.busy:
            return "You're already cooking in another channel."
        ready = self.cog.played.get(user_id, 0) + rules.COOLDOWN
        if time.time() < ready:
            return f"Your apron is still drying. Join again <t:{int(ready) + 1}:R>."
        try:
            self.cog.wallets.pay(guild_id, user_id, rules.ENTRY)
        except EconomyError as error:
            return str(error)
        self.bowls[user_id] = rules.ENTRY
        self.cog.busy.add(user_id)
        return None

    def leave(self, user_id, share=1.0, bonus=0, xp=0):
        """Pay a member their bowl and take them off the table."""
        amount = round(self.bowls.pop(user_id) * share) + bonus
        self.cog.wallets.grant_task_reward(self.ctx.guild.id, user_id, amount, xp)
        self.cog.busy.discard(user_id)
        self.cog.played[user_id] = time.time()
        return amount

    def refund(self):
        for user_id in list(self.bowls):
            del self.bowls[user_id]
            self.cog.wallets.adjust(self.ctx.guild.id, user_id, rules.ENTRY)
            self.cog.busy.discard(user_id)

    # ---- Steps

    async def lobby(self):
        view = Phase()

        def draw():
            view.show(
                "The Midnight Pot",
                f"A **{self.guest}** sits down at midnight.\n-# {rules.GUESTS[self.guest][1]} guest",
                f"**Cooks · {len(self.bowls)}**\n{rules.names(self.bowls) or 'Nobody yet'}",
                f"-# Entry {coins(rules.ENTRY)} · <@{self.ctx.author.id}> starts the pot",
                buttons=(view.button("Join", discord.ButtonStyle.success, join),
                         view.button("Start cooking", discord.ButtonStyle.primary, start),
                         view.button("Cancel", discord.ButtonStyle.secondary, cancel)))

        async def join(interaction):
            problem = self.join(interaction.user.id)
            if problem:
                return await whisper(interaction, problem)
            draw()
            await interaction.response.edit_message(view=view, allowed_mentions=NO_PINGS)

        async def start(interaction):
            if interaction.user.id != self.ctx.author.id:
                return await whisper(interaction, "Only the host can start the pot.")
            if len(self.bowls) < rules.MIN_PLAYERS:
                return await whisper(interaction, f"You need at least {rules.MIN_PLAYERS} cooks.")
            self.started = True
            view.done.set()
            await interaction.response.defer()

        async def cancel(interaction):
            if interaction.user.id != self.ctx.author.id:
                return await whisper(interaction, "Only the host can cancel the pot.")
            view.done.set()
            await interaction.response.defer()

        draw()
        await self.post(view)
        await view.wait_for(rules.LOBBY_LIMIT)
        if not self.started:
            await self.close(view, "The Midnight Pot",
                             "The pot was put away. Everyone got their noodles back.", kind="info")
            return False
        begins = int(time.time()) + rules.COUNTDOWN
        await self.close(view, "Get ready", f"## First riddle <t:{begins}:R>",
                         f"Cooking for the **{self.guest}**\n{rules.names(self.bowls)}")
        await asyncio.sleep(rules.COUNTDOWN)
        return True

    def status(self):
        """The customer's progress, then what each cook stands to take."""
        ranked = sorted(self.bowls.items(), key=lambda entry: -entry[1])
        bowls = "\n".join(f"<@{user}> · {round(bowl):,}" for user, bowl in ranked[:rules.SHOWN])
        if len(ranked) > rules.SHOWN:
            bowls += f"\n-# and {len(ranked) - rules.SHOWN} more"
        return (f"**Satisfaction** {self.good}/{rules.GOAL}\u2003"
                f"**Patience** {rules.PATIENCE - self.bad}/{rules.PATIENCE}",
                f"**Bowls**\n{bowls}")

    async def cook(self, key, riddle):
        view, picks, hands = Phase(), {}, {}
        closes = int(time.time()) + rules.COOK_WAIT

        drawn = 0

        def draw():
            cooks = len(self.bowls)
            progress, bowls = self.status()
            view.show(
                f"Round {self.round} · {self.guest}",
                f"## “{riddle}”",
                f"{progress}\n**Perfect picks needed** {rules.needed(cooks)}\u2003"
                f"**Same ingredient limit** {rules.crowd_limit(cooks)}",
                bowls,
                f"-# {len(picks)}/{cooks} added · closes <t:{closes}:R>",
                buttons=(view.button("Add an ingredient", discord.ButtonStyle.primary, open_hand),))

        async def open_hand(interaction):
            user = interaction.user.id
            if user not in self.bowls:
                return await whisper(interaction, "You're not cooking in this pot.")
            if user in picks:
                return await whisper(interaction, f"You already added **{picks[user]}**.")
            choices = discord.ui.View(timeout=rules.COOK_WAIT)
            for name in hands.setdefault(user, rules.hand()):
                button = discord.ui.Button(label=name, style=discord.ButtonStyle.secondary)

                async def pick(press, name=name):
                    if view.done.is_set() or user in picks:
                        return await press.response.edit_message(content="Too late.", view=None)
                    picks[user] = name
                    draw()
                    if len(picks) == len(self.bowls):
                        view.done.set()
                    await press.response.edit_message(content=f"You added **{name}**.", view=None)
                    nonlocal drawn
                    # Big tables pick all at once; don't redraw more than Discord allows.
                    if not view.done.is_set() and time.time() - drawn >= 2:
                        drawn = time.time()
                        await view.message.edit(view=view, allowed_mentions=NO_PINGS)
                button.callback = pick
                choices.add_item(button)
            await interaction.response.send_message("Your pantry:", view=choices, ephemeral=True)

        draw()
        await self.post(view)
        await view.wait_for(rules.COOK_WAIT)
        self.resolve(key, picks)
        good = self.good
        self.resolve(key, picks)
        verdict, *groups = self.log
        await self.close(view, f"Round {self.round} results", f"## “{riddle}”", verdict,
                         *(["\n".join(groups)] if groups else []),
                         kind="success" if self.good > good else "info")

    def resolve(self, key, picks):
        """Score a round into self.log."""
        landed, boiled, good = rules.judge(key, picks)
        afk = [user for user in self.bowls if user not in picks]
        for user in afk:
            self.leave(user, share=rules.AFK_KEEP)
        for user in self.bowls:
            self.bowls[user] = rules.grow(self.bowls[user], user in landed, good)
        self.perfect.update(landed)
        self.good += good
        self.bad += not good
        verdict = "They loved it. Every bowl grew." if good else "Not quite. Patience drops."
        self.log = [f"**{verdict}**\nThe craving was **{key}**: {', '.join(rules.CRAVINGS[key][0])}"]
        missed = [user for user in picks if user not in landed and user not in boiled]
        for label, users in (("Perfect", landed), ("Boiled over", boiled),
                             ("Missed", missed), ("Left with half", afk)):
            if users:
                self.log.append(f"**{label} · {len(users)}**  {rules.names(users)}")

    async def decide(self):
        view, staying = Phase(), set()
        closes = int(time.time()) + rules.LEAVE_WAIT

        def draw():
            progress, bowls = self.status()
            view.show(
                "Stay or go?", progress, bowls,
                f"-# Decide <t:{closes}:R> · silence means you stay",
                buttons=(view.button("Take my bowl", discord.ButtonStyle.success, take),
                         view.button("Stay", discord.ButtonStyle.danger, stay)))

        async def settle(interaction):
            draw()
            if len(staying) >= len(self.bowls):
                view.done.set()
            await interaction.response.edit_message(view=view, allowed_mentions=NO_PINGS)

        async def take(interaction):
            user = interaction.user.id
            if user not in self.bowls:
                return await whisper(interaction, "You have no bowl here.")
            amount = self.leave(user, xp=rules.XP)
            staying.discard(user)
            await settle(interaction)
            await interaction.followup.send(f"You left with {coins(amount)}.", ephemeral=True)

        async def stay(interaction):
            if interaction.user.id not in self.bowls:
                return await whisper(interaction, "You have no bowl here.")
            staying.add(interaction.user.id)
            await settle(interaction)

        draw()
        await self.post(view)
        await view.wait_for(rules.LEAVE_WAIT)
        await self.close(view, "Stay or go?", *(self.status() if self.bowls else ["Everyone took their bowl."]))

    async def finish(self):
        if self.good >= rules.GOAL:
            title, kind = f"The {self.guest} is satisfied", "success"
            best = max((self.perfect[user] for user in self.bowls), default=0)
            earned, chefs, new = {}, [], []
            for user in list(self.bowls):
                first = self.cog.wallets.meet_guest(self.ctx.guild.id, user, self.guest)
                chef = best and self.perfect[user] == best
                bonus = (rules.GUESTS[self.guest][2] if first else 0) + (rules.CHEF_BONUS if chef else 0)
                earned[user] = self.leave(user, share=rules.SATISFIED, bonus=bonus, xp=rules.XP * 2)
                chefs += [user] if chef else []
                new += [user] if first else []
            ranked = sorted(earned.items(), key=lambda entry: -entry[1])
            payout = "\n".join(f"<@{user}> · {coins(amount)}" for user, amount in ranked[:rules.SHOWN])
            if len(ranked) > rules.SHOWN:
                payout += f"\n-# and {len(ranked) - rules.SHOWN} more cooks were paid"
            sections = [f"**Payout**\n{payout}"]
            if chefs:
                sections.append(f"**Chef of the night** (+{rules.CHEF_BONUS})  {rules.names(chefs)}")
            if new:
                sections.append(f"**New in the guest book**  {rules.names(new)}")
        elif self.bowls:
            title, kind = f"The {self.guest} stormed out", "info"
            sections = [f"**Lost their bowls · {len(self.bowls)}**\n{rules.names(self.bowls)}"]
            for user in list(self.bowls):
                del self.bowls[user]
                self.cog.busy.discard(user)
                self.cog.played[user] = time.time()
        else:
            title, kind, sections = "The pot goes cold", "info", ["No cooks are left."]
        view = Phase()
        view.show(title, *sections, kind=kind)
        view.stop()
        await self.ctx.channel.send(view=view, allowed_mentions=NO_PINGS)

    async def play(self):
        try:
            if not await self.lobby():
                return
            key = None
            while self.bowls and self.good < rules.GOAL and self.bad < rules.PATIENCE:
                self.round += 1
                key, riddle = rules.craving(key)
                await self.cook(key, riddle)
                if self.bowls and self.good < rules.GOAL and self.bad < rules.PATIENCE:
                    await self.decide()
            await self.finish()
        finally:
            self.refund()  # empty after a finished game; otherwise entries go back


class Pot(EconomyCog):
    def __init__(self, bot):
        super().__init__(bot)
        self.tables = set()   # channels with a pot on
        self.busy = set()     # members at any pot
        self.played = {}      # member: when their last pot ended

    @commands.hybrid_command(name="pot", **meta("pot"))
    @commands.guild_only()
    async def pot(self, ctx, what: Literal["guide", "book"] = None):
        if what == "guide":
            view = Phase()
            view.show(
                "How the Midnight Pot works",
                f"**1. Sit down**\nRun `pot`, others press **Join**, and the host presses **Start cooking**. "
                f"Entry is {coins(rules.ENTRY)}, and that is your starting bowl.",
                "**2. Solve the riddle**\nIt hints at one craving: sea, heat, earth, crunch or sweet. "
                f"Press **Add an ingredient** and pick one of your {rules.HAND} that fits.",
                "**3. Avoid the crowd**\nIf too many pick the same ingredient it boils over and doesn't count. "
                "The round shows the limit and how many perfect picks are needed.",
                f"**4. Stay or go**\n**Take my bowl** banks it. **Stay** to grow it. "
                f"{rules.GOAL} good rounds satisfy the customer and pay a bonus. After {rules.PATIENCE} "
                "bad rounds, everyone still there loses their bowl.",
                f"-# Not cooking in a round sends you home with half. You can play again after "
                f"{rules.COOLDOWN // 60} minutes. `pot book` shows the customers you've served.")
            view.stop()
            return await ctx.send(view=view)
        if what == "book":
            met = self.wallets.wallet(ctx.guild.id, ctx.author.id).get("guests", [])
            lines = [f"**{name}** · {rarity}" if name in met else f"Not met yet · {rarity}"
                     for name, (_, rarity, _) in rules.GUESTS.items()]
            view = Phase()
            view.show("Guest book", "\n".join(lines), f"-# {len(met)} of {len(rules.GUESTS)} served")
            view.stop()
            return await ctx.send(view=view)
        if ctx.channel.id in self.tables:
            return await reply(ctx, "The Midnight Pot", "A pot is already on in this channel.", "warning")
        table = Table(self, ctx)
        problem = table.join(ctx.author.id)
        if problem:
            return await reply(ctx, "The Midnight Pot", problem, "warning")
        self.tables.add(ctx.channel.id)
        try:
            await table.play()
        finally:
            self.tables.discard(ctx.channel.id)


async def setup(bot):
    await bot.add_cog(Pot(bot))
