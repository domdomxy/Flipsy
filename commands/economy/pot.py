"""The Midnight Pot: members cook for one customer together, and choose when to walk away."""
import asyncio
import time
from typing import Literal

import discord
from discord.ext import commands

from core.box import NO_PINGS, container
from core.ui import make_embed, reply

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

    def show(self, embed, *buttons):
        self.clear_items()
        self.add_item(container(embed, bottom=[list(buttons)] if buttons else []))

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
        self.log = []
        self.started = False

    def embed(self, title, text, kind="brand"):
        return make_embed(self.ctx, title, text, kind)

    async def post(self, view):
        send = self.ctx.send if view.message is None and not self.round else self.ctx.channel.send
        view.message = await send(view=view, allowed_mentions=NO_PINGS)

    async def close(self, view, embed):
        view.show(embed)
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
        if len(self.bowls) >= rules.MAX_PLAYERS:
            return "The pot is full."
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
        closes = int(time.time()) + rules.LOBBY_WAIT

        def draw():
            seats = ", ".join(f"<@{user}>" for user in self.bowls) or "nobody yet"
            text = (f"A **{self.guest}** ({rules.GUESTS[self.guest][1]}) sits down at midnight.\n"
                    f"Entry: {coins(rules.ENTRY)} · Starts <t:{closes}:R>\n"
                    f"**At the pot ({len(self.bowls)}/{rules.MAX_PLAYERS}):** {seats}\n"
                    "-# Read the craving, add an ingredient, and try not to pick what others pick.")
            view.show(self.embed("The Midnight Pot", text),
                      view.button("Join", discord.ButtonStyle.success, join),
                      view.button("Start now", discord.ButtonStyle.secondary, start))

        async def join(interaction):
            problem = self.join(interaction.user.id)
            if problem:
                return await whisper(interaction, problem)
            draw()
            if len(self.bowls) >= rules.MAX_PLAYERS:
                view.done.set()
            await interaction.response.edit_message(view=view, allowed_mentions=NO_PINGS)

        async def start(interaction):
            if interaction.user.id != self.ctx.author.id:
                return await whisper(interaction, "Only the host can start early.")
            if len(self.bowls) < rules.MIN_PLAYERS:
                return await whisper(interaction, f"You need {rules.MIN_PLAYERS} cooks.")
            view.done.set()
            await interaction.response.defer()

        draw()
        await self.post(view)
        await view.wait_for(rules.LOBBY_WAIT)
        self.started = len(self.bowls) >= rules.MIN_PLAYERS
        seats = ", ".join(f"<@{user}>" for user in self.bowls)
        await self.close(view, self.embed(
            "The Midnight Pot",
            f"Cooking for the **{self.guest}**: {seats}" if self.started
            else "Not enough cooks. Everyone got their noodles back.",
            "brand" if self.started else "info"))
        return self.started

    def status(self):
        bowls = "\n".join(f"<@{user}> {coins(round(bowl))}" for user, bowl in self.bowls.items())
        return (f"Satisfied **{self.good}/{rules.GOAL}** · Patience "
                f"**{rules.PATIENCE - self.bad}/{rules.PATIENCE}**\n{bowls}")

    async def cook(self, key, riddle):
        view, picks, hands = Phase(), {}, {}
        closes = int(time.time()) + rules.COOK_WAIT

        def draw():
            size = rules.table_size(len(self.bowls))
            view.show(self.embed(
                f"Round {self.round}: the {self.guest} speaks",
                f"> *{riddle}*\nPerfect picks needed: **{size}** · "
                f"{'Never the same ingredient twice' if size == 1 else 'Two may share an ingredient'}\nCook <t:{closes}:R> · {len(picks)}/{len(self.bowls)} added\n{self.status()}"),
                view.button("Add an ingredient", discord.ButtonStyle.primary, open_hand))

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
                    if not view.done.is_set():
                        await view.message.edit(view=view, allowed_mentions=NO_PINGS)
                button.callback = pick
                choices.add_item(button)
            await interaction.response.send_message("Your pantry:", view=choices, ephemeral=True)

        draw()
        await self.post(view)
        await view.wait_for(rules.COOK_WAIT)
        self.resolve(key, picks)
        await self.close(view, self.embed(f"Round {self.round}: *{riddle}*", "\n".join(self.log),
                                          "success" if self.log[-1].startswith("The") else "info"))

    def resolve(self, key, picks):
        """Score a round; self.log ends with what the customer thought."""
        landed, boiled, good = rules.judge(key, picks)
        self.log = [f"<@{user}> added **{item}**"
                    + (" · boiled over" if user in boiled else " · perfect" if user in landed else "")
                    for user, item in picks.items()]
        for user in [user for user in self.bowls if user not in picks]:
            amount = self.leave(user, share=rules.AFK_KEEP)
            self.log.append(f"<@{user}> didn't cook and left with {coins(amount)}")
        for user in self.bowls:
            self.bowls[user] = rules.grow(self.bowls[user], user in landed, good)
        if good:
            self.good += 1
            self.log.append(f"The craving was **{key}**. They loved it, every bowl grew.")
        else:
            self.bad += 1
            self.log.append(f"Not quite. The craving was **{key}**.")

    async def decide(self):
        view, staying = Phase(), set()
        closes = int(time.time()) + rules.LEAVE_WAIT

        def draw():
            view.show(self.embed("Stay or go?", f"Decide <t:{closes}:R>. Silence means you stay.\n{self.status()}"),
                      view.button("Take my bowl", discord.ButtonStyle.success, take),
                      view.button("Stay", discord.ButtonStyle.danger, stay))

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
        await self.close(view, self.embed("Stay or go?", self.status() if self.bowls else "Everyone took their bowl."))

    async def finish(self):
        if self.good >= rules.GOAL:
            title, kind, lines = f"The {self.guest} is satisfied", "success", []
            for user in list(self.bowls):
                first = self.cog.wallets.meet_guest(self.ctx.guild.id, user, self.guest)
                bonus = rules.GUESTS[self.guest][2] if first else 0
                amount = self.leave(user, share=rules.SATISFIED, bonus=bonus, xp=rules.XP * 2)
                lines.append(f"<@{user}> earned {coins(amount)}" + (" · new in the guest book" if first else ""))
        elif self.bowls:
            title, kind = f"The {self.guest} stormed out", "info"
            lines = [f"<@{user}> lost a bowl worth {coins(round(bowl))}" for user, bowl in self.bowls.items()]
            for user in list(self.bowls):
                del self.bowls[user]
                self.cog.busy.discard(user)
                self.cog.played[user] = time.time()
        else:
            title, kind, lines = "The pot goes cold", "info", ["No cooks are left."]
        await self.ctx.channel.send(view=self.summary(title, lines, kind), allowed_mentions=NO_PINGS)

    def summary(self, title, lines, kind):
        view = Phase()
        view.show(self.embed(title, "\n".join(lines), kind))
        view.stop()
        return view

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
    async def pot(self, ctx, what: Literal["book"] = None):
        if what == "book":
            met = self.wallets.wallet(ctx.guild.id, ctx.author.id).get("guests", [])
            lines = [f"{'✅' if name in met else '▫️'} **{name if name in met else '???'}** · {rarity}"
                     for name, (_, rarity, _) in rules.GUESTS.items()]
            return await ctx.send(embed=make_embed(
                ctx, "Guest book", f"{len(met)} of {len(rules.GUESTS)} served\n" + "\n".join(lines), "brand"))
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
