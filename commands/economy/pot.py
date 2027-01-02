"""The Midnight Pot: members cook for one customer together, and choose when to walk away."""
import asyncio
import random
import time

import discord
from discord.ext import commands

from core.box import NO_PINGS, disable
from core.ui import COLORS, reply

from ..catalog import meta
from ..moderation.toggles import staff_only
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
            items.append(discord.ui.Separator())
            items += [discord.ui.ActionRow(*buttons[start:start + 3]) for start in range(0, len(buttons), 3)]
        self.clear_items()
        self.add_item(discord.ui.Container(*items, accent_colour=COLORS[kind]))

    def button(self, label, style, callback, disabled=False):
        item = discord.ui.Button(label=label, style=style, disabled=disabled)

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
        self.bowls = {}     # member still at the pot: right courses so far
        self.extra = {}     # quick and rush bonuses riding on their bowl
        self.misses = {}
        self.results = []   # what became of everyone, for the last screen
        self.guest = rules.guest()
        self.course = 0
        self.cooled = False
        self.last = ""
        self.started = False
        self.message = None  # the latest step, to point latecomers at

    async def post(self, view):
        """Show a step. The whole game lives in one message."""
        if self.message:
            try:
                await self.message.edit(view=view, allowed_mentions=NO_PINGS)
                view.message = self.message
                return
            except discord.NotFound:  # someone deleted it: carry on in a new one
                pass
        send = self.ctx.channel.send if self.message else self.ctx.send
        view.message = self.message = await send(view=view, allowed_mentions=NO_PINGS)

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
        self.bowls[user_id] = self.extra[user_id] = self.misses[user_id] = 0
        self.cog.wallets.hold(guild_id, user_id, rules.ENTRY)
        self.cog.busy.add(user_id)
        return None

    def value(self, user_id):
        return rules.VALUES[self.bowls[user_id]] + self.extra[user_id]

    def _clear(self, user_id):
        del self.bowls[user_id]
        self.cog.wallets.release(self.ctx.guild.id, user_id)
        self.cog.busy.discard(user_id)

    def serve(self, user_id):
        """Bank a bowl: pay it, and the guest book bonus if it was good enough."""
        amount, right, first = self.value(user_id), self.bowls[user_id], False
        if right >= rules.GUEST_COURSES:
            first = self.cog.wallets.meet_guest(self.ctx.guild.id, user_id, self.guest)
        bonus = rules.GUESTS[self.guest][2] if first else 0
        xp = rules.XP_SERVED if right else 0  # sitting at the table earns nothing
        self.cog.wallets.grant_task_reward(self.ctx.guild.id, user_id, amount + bonus, xp)
        self._clear(user_id)
        self.cog.played[user_id] = time.time()
        book = f" (+{coins(bonus)} new in the guest book)" if first else ""
        self.results.append((amount + bonus, f"\U0001F963 <@{user_id}> served {coins(amount)}{book}"))

    def bust(self, user_id, why):
        self.cog.wallets.grant_task_reward(self.ctx.guild.id, user_id, 0, rules.XP_BUSTED)
        self._clear(user_id)
        self.cog.played[user_id] = time.time()
        self.results.append((0, f"\U0001F4A8 <@{user_id}> {why}"))

    def refund(self):
        for user_id in list(self.bowls):
            self.cog.wallets.adjust(self.ctx.guild.id, user_id, rules.ENTRY)
            self._clear(user_id)

    def stand_up(self, user_id):
        """Leave before the cooking starts, with the entry back and no wait."""
        self.cog.wallets.adjust(self.ctx.guild.id, user_id, rules.ENTRY)
        self._clear(user_id)

    # ---- Steps

    async def lobby(self):
        view = Phase()
        closes = int(time.time()) + rules.LOBBY_LIMIT

        def draw():
            waiting = max(0, rules.MIN_PLAYERS - len(self.bowls))
            view.show(
                "\U0001F372 The Midnight Pot",
                f"A **{self.guest}** sits down at midnight.\n"
                f"-# {rules.GUESTS[self.guest][1]} guest · {coins(rules.GUESTS[self.guest][2])} "
                "the first time you satisfy them",
                f"**Cooks · {len(self.bowls)}**\n{rules.names(self.bowls) or 'Nobody yet'}",
                f"-# Entry {coins(rules.ENTRY)} · <@{self.ctx.author.id}> starts the pot · "
                + (f"{waiting} more needed" if waiting else "ready to cook")
                + f" · closes <t:{closes}:R>",
                buttons=(view.button("Join", discord.ButtonStyle.success, join),
                         view.button("Leave", discord.ButtonStyle.secondary, leave),
                         view.button("Start cooking", discord.ButtonStyle.primary, start, disabled=bool(waiting)),
                         view.button("How to play", discord.ButtonStyle.secondary, explain),
                         view.button("Cancel", discord.ButtonStyle.danger, cancel)))

        async def join(interaction):
            problem = self.join(interaction.user.id)
            if problem:
                return await whisper(interaction, problem)
            draw()
            await interaction.response.edit_message(view=view, allowed_mentions=NO_PINGS)

        async def leave(interaction):
            user = interaction.user.id
            if user == self.ctx.author.id:
                return await whisper(interaction, "You're the host. Press **Cancel** to close the pot.")
            if user not in self.bowls:
                return await whisper(interaction, "You're not at this pot.")
            self.stand_up(user)
            draw()
            await interaction.response.edit_message(view=view, allowed_mentions=NO_PINGS)

        async def explain(interaction):
            await interaction.response.send_message(
                view=Book(self.cog, self.ctx.guild.id, interaction.user.id, "play"), ephemeral=True)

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
        return True

    def heat(self, course):
        cooled = rules.PERFECT_COOLS if self.cooled else 0
        return max(0, rules.HEAT[course - 1] - cooled)

    def table_text(self):
        """Every cook still in: lives and what their bowl is worth."""
        lines = [f"{chr(0x2764) * (rules.HEARTS - self.misses[user])} <@{user}> · {coins(self.value(user))}"
                 for user in list(self.bowls)[:rules.SHOWN]]
        if len(self.bowls) > rules.SHOWN:
            lines.append(f"-# and {len(self.bowls) - rules.SHOWN} more")
        return "\n".join(lines)

    def title(self):
        return f"\U0001F372 Course {self.course}/{rules.COURSES} · {self.guest}"

    async def cook(self, key):
        """One course: everyone taps an ingredient, and picks stay hidden until the end."""
        view, picks = Phase(), {}
        rush = self.course > 1 and random.random() < rules.RUSH_CHANCE
        wait = rules.RUSH_WAIT if rush else rules.COOK_WAIT
        closes = int(time.time()) + wait
        wants, options = rules.order(key, self.course), rules.choices(key)

        def draw():
            buttons = []
            for name in options:
                button = view.button(name, discord.ButtonStyle.secondary, picker(name))
                button.emoji = rules.INGREDIENTS[name]
                buttons.append(button)
            ask = f"## {wants}\nTap the ingredient that fits."
            if rush:
                ask = f"\u26A1 **Rush order!** Right cooks get +{rules.RUSH_BONUS}\n{ask}"
            view.show(self.title(), *([self.last] if self.last else []), ask,
                      f"{self.table_text()}\n-# {len(picks)}/{len(self.bowls)} cooked · closes <t:{closes}:R>",
                      buttons=buttons, kind="warning" if rush else "brand")

        def picker(name):
            async def pick(interaction):
                user = interaction.user.id
                if user not in self.bowls:
                    return await whisper(interaction, "You're not cooking in this pot.")
                if user in picks:
                    return await whisper(interaction, f"You already added **{picks[user]}**.")
                picks[user] = name
                draw()
                if len(picks) == len(self.bowls):
                    view.done.set()
                    await interaction.response.defer()  # the result replaces this screen
                else:
                    await interaction.response.edit_message(view=view, allowed_mentions=NO_PINGS)
            return pick

        draw()
        await self.post(view)
        await view.wait_for(wait)
        self.resolve(key, picks, rush)

    def resolve(self, key, picks, rush=False):
        """Score a course into self.last, a short recap shown on the next screen."""
        fits = rules.CRAVINGS[key][1]
        right = [user for user, item in picks.items() if item in fits and user in self.bowls]
        wrong = [user for user in self.bowls if user not in right]
        self.cooled = not wrong
        for user in right:
            self.bowls[user] += 1
            self.extra[user] += rules.RUSH_BONUS if rush else 0
        if right:
            self.extra[right[0]] += rules.QUICK_BONUS
        answer = next(name for name in fits if name in picks.values()) if right else next(iter(fits))
        lines = [f"**It was {rules.INGREDIENTS[answer]} {answer}**"]
        if right:
            lines.append(f"\u2705 {rules.names(right)}\n-# \u26A1 <@{right[0]}> was quickest (+{rules.QUICK_BONUS})")
        if wrong:
            lines.append(f"\u274C {rules.names(wrong)} lost a \u2764")
        elif len(right) > 1:
            lines.append(f"-# \u2728 Perfect course! The pot cools by {rules.PERFECT_COOLS}%.")
        for user in wrong:
            self.misses[user] += 1
            if self.misses[user] >= rules.HEARTS:
                lines.append(f"-# <@{user}> is out of hearts.")
                self.bust(user, "ran out of hearts")
        self.last = "\n".join(lines)

    async def decide(self):
        """Serve now and keep the bowl, or stay for a bigger one. Silence serves."""
        view, staying = Phase(), set()
        chosen = set()
        closes = int(time.time()) + rules.DECIDE_WAIT
        heat = self.heat(self.course + 1)

        def draw():
            view.show(
                self.title(), self.last,
                f"## Serve or stay?\n\U0001F525 **{heat}%** chance the pot boils over before the next course.\n"
                "-# Serve: the bowl is yours. Stay: cook on for a bigger one, or lose it.",
                f"{self.table_text()}\n-# {len(chosen)}/{len(self.bowls) + len(chosen - staying)} decided · "
                f"no answer means serve · closes <t:{closes}:R>",
                buttons=(view.button("Serve my bowl", discord.ButtonStyle.success, choose(False)),
                         view.button("Stay", discord.ButtonStyle.danger, choose(True))))

        def choose(stay):
            async def pressed(interaction):
                user = interaction.user.id
                if user not in self.bowls or user in chosen:
                    return await whisper(interaction, "You've already chosen, or you're not in this pot.")
                chosen.add(user)
                if stay:
                    staying.add(user)
                else:
                    self.serve(user)
                draw()
                if set(self.bowls) <= chosen:
                    view.done.set()
                    await interaction.response.defer()
                else:
                    await interaction.response.edit_message(view=view, allowed_mentions=NO_PINGS)
            return pressed

        draw()
        await self.post(view)
        await view.wait_for(rules.DECIDE_WAIT)
        for user in [user for user in self.bowls if user not in staying]:
            self.serve(user)

    async def bubble(self):
        """The suspense before a risky course. True if the pot boiled over."""
        heat = self.heat(self.course)
        view = Phase()
        view.show(self.title(), f"## \U0001FAE7 The pot is bubbling...\n{heat}% to boil over.", kind="warning")
        view.stop()
        await self.post(view)
        await asyncio.sleep(2.5)
        if not rules.boils(heat):
            self.last = f"\U0001F60C The pot held at {heat}%."
            return False
        for user in list(self.bowls):
            self.bust(user, f"lost {coins(self.value(user))} to the boil-over")
        return True

    async def finish(self, boiled):
        if boiled:
            title, kind = "\U0001F30B The pot boiled over!", "error"
        elif self.course >= rules.COURSES:
            title, kind = f"\U0001F389 The {self.guest} finished the feast!", "success"
        else:
            title, kind = "\U0001F372 The pot is empty", "info"
        ranked = [line for _, line in sorted(self.results, key=lambda result: -result[0])]
        board = "\n".join(ranked[:rules.SHOWN])
        if len(ranked) > rules.SHOWN:
            board += f"\n-# and {len(ranked) - rules.SHOWN} more"
        view = Phase()
        view.show(title, board or "No cooks are left.",
                  f"-# Entry was {coins(rules.ENTRY)} · {self.course} course{'s' if self.course != 1 else ''} cooked",
                  kind=kind)
        view.stop()
        await self.post(view)

    async def play(self):
        try:
            if not await self.lobby():
                return
            key, boiled = None, False
            for course in range(1, rules.COURSES + 1):
                if not self.bowls:
                    break
                self.course = course
                if self.heat(course) and (boiled := await self.bubble()):
                    self.course -= 1  # this one was never cooked
                    break
                key = rules.craving(key)
                await self.cook(key)
                if self.bowls and course < rules.COURSES:
                    await self.decide()
            for user in list(self.bowls):  # stayed to the very end
                self.serve(user)
            await self.finish(boiled)
        finally:
            self.refund()  # empty after a finished game; otherwise entries go back


PAGES = {"play": "How to play", "pantry": "Pantry", "book": "Guest book"}


class Book(discord.ui.LayoutView):
    """The pot's handbook: the rules, what fits each craving, and who you've served."""

    def __init__(self, cog, guild_id, user_id, page):
        super().__init__(timeout=180)
        self.cog, self.guild_id, self.user_id, self.page = cog, guild_id, user_id, page
        self.message = None
        self.draw()

    def text(self):
        if self.page == "play":
            return (
                "### How the Midnight Pot works\n"
                f"**1. Join** for {coins(rules.ENTRY)}. The host starts.\n"
                "**2. Cook.** Tap the ingredient the customer wants. Right answers grow your bowl.\n"
                f"-# No right answer and you only get {rules.VALUES[0]} back.\n"
                "**3. Serve or stay.** Serve to keep your bowl, or stay for a bigger one.\n"
                f"Bowls: {' → '.join(f'{value:,}' for value in rules.VALUES[1:])}\n"
                f"-# \U0001F525 The longer you stay, the likelier the pot boils over and takes your bowl.\n"
                f"-# \u2764 You have {rules.HEARTS} hearts. A wrong or missed answer costs one.\n"
                f"-# \u26A1 Be quickest for +{rules.QUICK_BONUS}. Rush orders pay +{rules.RUSH_BONUS}.\n"
                f"-# From course 3 the customer only gives hints. Serve after {rules.GUEST_COURSES} right "
                f"answers to add them to your guest book. {rules.COOLDOWN // 60} minutes between games.")
        if self.page == "pantry":
            return "### Pantry\n" + "\n".join(
                f"**{wants.capitalize() if wants[0].isalpha() else wants}**\n"
                + " · ".join(f"{icon} {name}" for name, icon in items.items())
                for wants, items in rules.CRAVINGS.values())
        met = self.cog.wallets.wallet(self.guild_id, self.user_id).get("guests", [])
        lines = [f"{chr(0x2705) if name in met else chr(0x274C)} **{name if name in met else '???'}** · "
                 f"{rarity} · {coins(bonus)}" for name, (_, rarity, bonus) in rules.GUESTS.items()]
        return "### Guest book\n" + "\n".join(lines) + f"\n-# {len(met)} of {len(rules.GUESTS)} served"

    def draw(self):
        tabs = []
        for key, label in PAGES.items():
            style = discord.ButtonStyle.primary if key == self.page else discord.ButtonStyle.secondary
            button = discord.ui.Button(label=label, style=style)
            button.callback = self.turn_to(key)
            tabs.append(button)
        self.clear_items()
        self.add_item(discord.ui.Container(
            discord.ui.ActionRow(*tabs), discord.ui.Separator(), discord.ui.TextDisplay(self.text()),
            accent_colour=COLORS["brand"]))

    def turn_to(self, page):
        async def turn(interaction):
            self.page = page
            self.draw()
            await interaction.response.edit_message(view=self)
        return turn

    async def interaction_check(self, interaction):
        if interaction.user.id == self.user_id:
            return True
        await whisper(interaction, "Open your own with `pot guide`.")
        return False

    async def on_timeout(self):
        disable(self)
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


class Pot(EconomyCog):
    def __init__(self, bot):
        super().__init__(bot)
        self.tables = {}      # channel: the pot on there
        self.busy = set()     # members at any pot
        self.played = {}      # member: when their last pot ended

    async def cog_load(self):
        self.wallets.refund_held()

    async def open_book(self, ctx, page):
        view = Book(self, ctx.guild.id, ctx.author.id, page)
        view.message = await ctx.send(view=view)

    @commands.hybrid_group(name="pot", fallback="play", invoke_without_command=True, **meta("pot"))
    @commands.guild_only()
    @staff_only()  # starting a pot; anyone can join one or read the guide
    async def pot(self, ctx):
        running = self.tables.get(ctx.channel.id)
        if running:
            where = f" [Go to it]({running.message.jump_url})." if running.message else ""
            return await reply(ctx, "The Midnight Pot", f"A pot is already on in this channel.{where}", "warning")
        table = Table(self, ctx)
        problem = table.join(ctx.author.id)
        if problem:
            return await reply(ctx, "The Midnight Pot", problem, "warning")
        self.tables[ctx.channel.id] = table
        try:
            await table.play()
        finally:
            self.tables.pop(ctx.channel.id, None)

    @pot.command(name="guide", **meta("pot guide"))
    @commands.guild_only()
    async def guide(self, ctx):
        await self.open_book(ctx, "play")

    @pot.command(name="pantry", **meta("pot pantry"))
    @commands.guild_only()
    async def pantry(self, ctx):
        await self.open_book(ctx, "pantry")

    @pot.command(name="book", **meta("pot book"))
    @commands.guild_only()
    async def book(self, ctx):
        await self.open_book(ctx, "book")


async def setup(bot):
    await bot.add_cog(Pot(bot))
