"""The Midnight Pot: members cook for one customer together, and choose when to walk away."""
import asyncio
import random
import time

import discord
from discord.ext import commands

from core.amounts import Amount
from core.blacklist import allow_interaction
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

    def __init__(self, done=None):
        super().__init__(timeout=None)
        self.done = done or asyncio.Event()  # private hands close with their course
        self.message = None

    async def interaction_check(self, interaction):
        return await allow_interaction(interaction)

    def show(self, title, *sections, buttons=(), below=(), kind="brand"):
        """A box: the heading, each section under its own divider, then the buttons. below: rows under the box."""
        items = [discord.ui.TextDisplay(f"### {title}")] if title else []
        for section in sections:
            items += [discord.ui.Separator()] if items else []
            items.append(discord.ui.TextDisplay(section))
        if buttons:
            items.append(discord.ui.Separator())
            items += [discord.ui.ActionRow(*buttons[start:start + 3]) for start in range(0, len(buttons), 3)]
        self.clear_items()
        self.add_item(discord.ui.Container(*items, accent_colour=COLORS[kind]))
        for row in below:
            self.add_item(discord.ui.ActionRow(*row))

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


class EntryModal(discord.ui.Modal, title="Your entry"):
    def __init__(self, current, low, high, submit):
        super().__init__(timeout=rules.LOBBY_LIMIT)
        self.submit = submit
        self.amount = discord.ui.TextInput(
            label=f"Noodles ({low:,} to {high:,})", default=str(current), max_length=6)
        self.add_item(self.amount)

    async def interaction_check(self, interaction):
        return await allow_interaction(interaction)

    async def on_submit(self, interaction):
        await self.submit(interaction, self.amount.value)


class Table:
    """One game in one channel. bowls holds what each member still cooking stands to take."""

    def __init__(self, cog, ctx, low=rules.MIN_ENTRY, high=rules.MAX_ENTRY):
        self.cog, self.ctx = cog, ctx
        self.low, self.high = low, high  # the entry range the host chose
        self.bowls = {}     # member still cooking: right courses so far
        self.entries = {}   # everyone who paid in, until the pot is paid out
        self.earned = {}    # coins each cook has banked from their bowl
        self.risks = {}     # times each cook risked it and the pot held
        self.extra = {}     # quick and rush bonuses riding on their bowl
        self.misses = {}
        self.results = []   # what became of everyone, for the last screen
        self.scores = {}    # member who can still win: (coins served, bowl reached)
        self.guest = rules.guest()
        self.course = 0
        self.cooled = False
        self.last = ""
        self.started = False
        self.chosen = None  # the customer the host picked, or None for a random one
        self.message = None  # the latest step, to point latecomers at
        self.taps = {}      # member: their last button press, which lets us message them privately
        self.lock = asyncio.Lock()  # one edit of the shared message at a time
        self.tasks = set()

    async def post(self, view):
        """Show a step. The lobby has one message and the game another."""
        async with self.lock:
            if self.message:
                try:
                    await self.message.edit(view=view, allowed_mentions=NO_PINGS)
                    view.message = self.message
                    return
                except discord.HTTPException:  # deleted or refused: carry on in a new one
                    pass
            send = self.ctx.channel.send if self.message or self.started else self.ctx.send
            sent = await send(view=view, allowed_mentions=NO_PINGS)
            # Edit as the bot: a slash reply's own handle stops working after 15 minutes.
            view.message = self.message = self.ctx.channel.get_partial_message(sent.id)

    async def refresh(self, view, draw):
        """Redraw an open step. Never after it has closed, so an old screen can't come back."""
        async with self.lock:
            if view.done.is_set():
                return
            draw()
            try:
                await view.message.edit(view=view, allowed_mentions=NO_PINGS)
            except discord.HTTPException:
                pass

    async def close(self, view, title, *sections, kind="brand"):
        view.show(title, *sections, kind=kind)
        async with self.lock:
            try:
                await view.message.edit(view=view, allowed_mentions=NO_PINGS)
            except discord.HTTPException:
                pass

    def background(self, job):
        """Run a private message job without holding up the game."""
        async def quietly():
            try:
                await job
            except discord.HTTPException:  # dismissed, or the press is too old
                pass
        task = asyncio.create_task(quietly())
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    # ---- Money

    def join(self, user_id, amount=None):
        """Sit down or change the entry. Returns why not, or None once it is paid."""
        guild_id = self.ctx.guild.id
        amount = self.low if amount is None else amount
        if not self.low <= amount <= self.high:
            return f"The entry is from {coins(self.low)} to {coins(self.high)}."
        if user_id not in self.entries:
            if not self.cog.wallets.has_agreed(guild_id, user_id, RULES_VERSION):
                return "Agree to the economy rules first: run `/economyrules`."
            if user_id in self.cog.busy:
                return "You're already cooking in another channel."
            ready = self.cog.played.get(user_id, 0) + rules.COOLDOWN
            if time.time() < ready:
                return f"Your apron is still drying. Join again <t:{int(ready) + 1}:R>."
        try:
            self.cog.wallets.stake(guild_id, user_id, amount)
        except EconomyError as error:
            return str(error)
        self.entries[user_id] = amount
        self.bowls.setdefault(user_id, 0)
        self.extra.setdefault(user_id, 0)
        self.misses.setdefault(user_id, 0)
        self.cog.busy.add(user_id)
        return None

    def multiplier(self, user_id):
        return rules.MULTIPLIERS[self.risks.get(user_id, 0)]

    def bonus(self):
        """What the multipliers add on top of the entries."""
        return sum(round(amount * (self.multiplier(user) - 1)) for user, amount in self.entries.items())

    def pot_total(self):
        return sum(self.entries.values()) + self.bonus()

    def value(self, user_id):
        """The coins this cook's bowl has earned so far."""
        return rules.VALUES[self.bowls[user_id]] - rules.VALUES[0] + self.extra[user_id]

    def serve(self, user_id):
        """Bank a bowl: pay what it earned, and the guest book bonus if it was good enough."""
        amount, right, first = self.value(user_id), self.bowls[user_id], False
        if right >= rules.GUEST_COURSES:
            first = self.cog.wallets.meet_guest(self.ctx.guild.id, user_id, self.guest)
        bonus = rules.GUESTS[self.guest][2] if first else 0
        xp = rules.XP_SERVED if right else 0  # sitting at the table earns nothing
        del self.bowls[user_id]
        self.cog.wallets.grant_task_reward(self.ctx.guild.id, user_id, amount + bonus, xp)
        self.earned[user_id] = amount + bonus
        self.scores[user_id] = (amount, amount)
        book = f" (+{coins(bonus)} new in the guest book)" if first else ""
        multi = f" · entry ×{self.multiplier(user_id):g}" if self.risks.get(user_id) else ""
        self.results.append((amount, f"\U0001F963 <@{user_id}> served {coins(amount)}{multi}{book}"))

    def bust(self, user_id, why):
        del self.bowls[user_id]
        self.risks.pop(user_id, None)  # the multiplier is lost with the bowl
        self.cog.wallets.grant_task_reward(self.ctx.guild.id, user_id, 0, rules.XP_BUSTED)
        self.results.append((0, f"\U0001F4A8 <@{user_id}> {why}"))

    def winners(self):
        """The biggest served bowl wins; if nobody served, the biggest one lost to the boil-over."""
        best = max(self.scores.values(), default=None)
        return [user for user, score in self.scores.items() if score == best]

    def pay_out(self):
        """Hand the entries to the winners, or back to everyone if nobody won. Returns {winner: share}."""
        winners = self.winners()
        shares = self.cog.wallets.award(self.ctx.guild.id, self.entries, winners, self.bonus()) if winners else {}
        for user_id in self.entries:
            self.cog.played[user_id] = time.time()
        return shares

    def refund(self):
        """Return any entry still held and free everyone. Does nothing to entries already paid out."""
        for user_id in list(self.entries):
            self.stand_up(user_id)

    def stand_up(self, user_id):
        self.cog.wallets.unstake(self.ctx.guild.id, user_id)
        self.entries.pop(user_id, None)
        self.bowls.pop(user_id, None)
        self.cog.busy.discard(user_id)

    # ---- Steps

    async def lobby(self):
        view = Phase()
        closes = int(time.time()) + rules.LOBBY_LIMIT

        rolled = self.guest  # "random" goes back to this one, so it can't be rerolled

        def customer_menu():
            book = self.cog.wallets.wallet(self.ctx.guild.id, self.ctx.author.id).get("guests", [])
            options = [discord.SelectOption(label="Random customer", value="random", emoji="\U0001F3B2",
                                            default=self.chosen is None)]
            options += [discord.SelectOption(label=f"{name} · {rarity}", value=name, default=self.chosen == name)
                        for name, (_, rarity, _) in rules.GUESTS.items() if name in book]
            menu = discord.ui.Select(placeholder="Host: choose the customer", options=options)

            async def choose(interaction):
                if view.done.is_set():
                    return await whisper(interaction, "Too late, that step is over.")
                if interaction.user.id != self.ctx.author.id:
                    return await whisper(interaction, "Only the host can choose the customer.")
                value = menu.values[0]
                self.chosen = value if value in book else None
                self.guest = self.chosen or rolled
                await interaction.response.defer()
                await self.refresh(view, draw)
            menu.callback = choose
            return menu

        def cooks():
            lines = [f"<@{user}> · {coins(amount)}" for user, amount in list(self.entries.items())[:rules.SHOWN]]
            if len(self.entries) > rules.SHOWN:
                lines.append(f"-# and {len(self.entries) - rules.SHOWN} more")
            return "\n".join(lines) or "Nobody yet"

        def draw():
            waiting = max(0, rules.MIN_PLAYERS - len(self.entries))
            view.show(
                "\U0001F372 The Midnight Pot",
                f"A **{self.guest}** sits down at midnight.\n"
                f"-# {rules.GUESTS[self.guest][1]} guest · {coins(rules.GUESTS[self.guest][2])} "
                "the first time you satisfy them",
                f"**Cooks · {len(self.entries)}**\n{cooks()}\nPot: {coins(self.pot_total())} · winner takes all",
                f"-# Entry {self.low:,} to {self.high:,} · <@{self.ctx.author.id}> starts the pot · "
                + (f"{waiting} more needed" if waiting else "ready to cook")
                + f" · closes <t:{closes}:R>",
                buttons=(view.button("Join / set entry", discord.ButtonStyle.success, join),
                         view.button("Leave", discord.ButtonStyle.secondary, leave)),
                below=([customer_menu()],
                       [view.button("Start cooking", discord.ButtonStyle.primary, start, disabled=bool(waiting)),
                        view.button("How to play", discord.ButtonStyle.secondary, explain),
                        view.button("Cancel", discord.ButtonStyle.danger, cancel)]))

        async def join(interaction):
            current = self.entries.get(interaction.user.id, self.low)
            await interaction.response.send_modal(EntryModal(current, self.low, self.high, paid))

        async def paid(interaction, text):
            if view.done.is_set():
                return await whisper(interaction, "Too late, the lobby is closed.")
            digits = text.replace(",", "").strip()
            if not (digits.isascii() and digits.isdigit()):
                return await whisper(interaction, "Type the entry as a whole number.")
            problem = self.join(interaction.user.id, int(digits))
            if problem:
                return await whisper(interaction, problem)
            self.taps[interaction.user.id] = interaction
            await interaction.response.defer()
            await self.refresh(view, draw)

        async def leave(interaction):
            user = interaction.user.id
            if user == self.ctx.author.id:
                return await whisper(interaction, "You're the host. Press **Cancel** to close the pot.")
            if user not in self.entries:
                return await whisper(interaction, "You're not at this pot.")
            self.stand_up(user)
            self.taps.pop(user, None)
            await interaction.response.defer()
            await self.refresh(view, draw)

        async def explain(interaction):
            await interaction.response.send_message(
                view=Book(self.cog, self.ctx.guild.id, interaction.user.id, "play"), ephemeral=True)

        async def start(interaction):
            if interaction.user.id != self.ctx.author.id:
                return await whisper(interaction, "Only the host can start the pot.")
            if len(self.entries) < rules.MIN_PLAYERS:
                return await whisper(interaction, f"You need at least {rules.MIN_PLAYERS} cooks.")
            self.started = True
            self.taps[interaction.user.id] = interaction  # a prefix host has pressed nothing else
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
        await self.close(view, "\U0001F372 The Midnight Pot",
                         "Cooking has started below.")
        self.message = None  # the game gets a message of its own
        return True

    def heat(self, course):
        cooled = rules.PERFECT_COOLS if self.cooled else 0
        return max(0, rules.HEAT[course - 1] - cooled)

    def table_text(self):
        """Every cook still in: lives and what their bowl is worth."""
        lines = [f"{chr(0x2764) * (rules.HEARTS - self.misses[user])} <@{user}> · {coins(self.value(user))}"
                 f" · ×{self.multiplier(user):g}"
                 for user in list(self.bowls)[:rules.SHOWN]]
        if len(self.bowls) > rules.SHOWN:
            lines.append(f"-# and {len(self.bowls) - rules.SHOWN} more")
        return "\n".join(lines)

    def title(self):
        return f"\U0001F372 Course {self.course}/{rules.COURSES} · {self.guest}"

    async def cook(self, key):
        """One course: each cook is privately dealt their own ingredients and taps one."""
        view, picks, hands, open_hands = Phase(), {}, rules.deal(key, self.bowls), []
        rush = self.course > 1 and random.random() < rules.RUSH_CHANCE
        wait = rules.RUSH_WAIT if rush else rules.COOK_WAIT
        closes = int(time.time()) + wait
        wants = rules.order(key, self.course)
        ask = f"## {wants}"  # shown only on the private screens, beside the buttons
        if rush:
            ask = f"\u26A1 **Rush order!** Right cooks get +{rules.RUSH_BONUS}\n{ask}"
        kind = "warning" if rush else "brand"

        def draw():
            view.show(self.title(), *([self.last] if self.last else []),
                      "**Your order is in your private message.**",
                      f"{self.table_text()}\n-# Pot {coins(self.pot_total())} · {len(picks)}/{len(self.bowls)} cooked"
                      f" · closes <t:{closes}:R>",
                      buttons=(view.button("My ingredients", discord.ButtonStyle.primary, mine),), kind=kind)

        def hand(user):
            """One cook's private screen."""
            private = Phase(view.done)
            if user in picks:
                private.show("", f"\u2705 You added **{picks[user]}**.", kind="info")
                private.stop()
            else:
                buttons = []
                for name in hands[user]:
                    button = private.button(name, discord.ButtonStyle.secondary, picker(user, name, private))
                    button.emoji = rules.INGREDIENTS[name]
                    buttons.append(button)
                private.show("", ask, below=(buttons,), kind=kind)
                open_hands.append(private)
            return private

        def picker(user, name, private):
            async def pick(interaction):
                if user in picks:
                    return await whisper(interaction, f"You already added **{picks[user]}**.")
                picks[user] = name
                self.taps[user] = interaction
                private.show("", f"\u2705 You added **{name}**.", kind="info")
                private.stop()
                try:
                    await interaction.response.edit_message(view=private)
                finally:  # the pick counts even if that edit fails
                    if len(picks) == len(self.bowls):
                        view.done.set()
                await self.refresh(view, draw)
            return pick

        async def remove_if_closed(delete):
            """Tidy a private screen away once its course ends."""
            async def later():
                await view.done.wait()
                await delete()
            self.background(later())

        async def push(user, tap):
            sent = await tap.followup.send(view=hand(user), ephemeral=True, wait=True)
            await remove_if_closed(sent.delete)

        async def mine(interaction):
            user = interaction.user.id
            if user not in self.bowls:
                return await whisper(interaction, "You're not cooking in this pot.")
            self.taps[user] = interaction
            await interaction.response.send_message(view=hand(user), ephemeral=True)
            await remove_if_closed(interaction.delete_original_response)

        draw()
        await self.post(view)
        for user in self.bowls:
            if user in self.taps:
                self.background(push(user, self.taps[user]))
        await view.wait_for(wait)
        for private in open_hands:
            private.stop()
        self.resolve(key, picks, rush, hands)

    def resolve(self, key, picks, rush=False, hands=None):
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
        dealt = [name for name in fits if any(name in hand for hand in (hands or {}).values())] or list(fits)[:1]
        answers = " · ".join(f"{rules.INGREDIENTS[name]} {name}" for name in dealt)
        lines = [f"**Answer:** {answers}"]
        if right:
            lines.append(f"\u2705 {rules.names(right)}")
        if wrong:
            lines.append(f"\u274C {rules.names(wrong)}")
        out = []
        for user in wrong:
            self.misses[user] += 1
            if self.misses[user] >= rules.HEARTS:
                out.append(user)
                self.bust(user, "ran out of hearts")
        if out:  # one line, so a crowd can't overflow the box
            lines.append(f"-# Out of hearts: {rules.names(out)}")
        self.last = "\n".join(lines)

    async def decide(self):
        """The boil-over warning: serve now and keep the bowl, or risk it. Silence serves."""
        view, staying = Phase(), set()
        chosen = set()
        closes = int(time.time()) + rules.DECIDE_WAIT
        heat = self.heat(self.course + 1)

        def draw():
            view.show(
                self.title(), self.last,
                f"## \u26A0\uFE0F {heat}% boil-over risk\n"
                "Risk it to raise your multiplier. A boil-over takes your bowl and multiplier.",
                f"{self.table_text()}\n-# Pot {coins(self.pot_total())} · "
                f"{len(chosen)}/{len(self.bowls) + len(chosen - staying)} decided · "
                f"no answer serves · closes <t:{closes}:R>",
                buttons=(view.button("Serve my bowl", discord.ButtonStyle.success, choose(False)),
                         view.button("Risk it", discord.ButtonStyle.danger, choose(True))), kind="warning")

        def choose(stay):
            async def pressed(interaction):
                user = interaction.user.id
                if user not in self.bowls or user in chosen:
                    return await whisper(interaction, "You've already chosen, or you're not in this pot.")
                chosen.add(user)
                self.taps[user] = interaction
                if stay:
                    staying.add(user)
                else:
                    self.serve(user)
                await interaction.response.defer()
                if set(self.bowls) <= chosen:
                    view.done.set()
                await self.refresh(view, draw)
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
            for user in self.bowls:  # only cooks who risked it are still here
                self.risks[user] = self.risks.get(user, 0) + 1
            self.last = f"\U0001F60C The pot held at {heat}%."
            return False
        for user in list(self.bowls):
            self.scores[user] = (0, self.value(user))
            self.bust(user, f"lost {coins(self.value(user))} to the boil-over")
        return True

    async def finish(self, boiled):
        if boiled:
            title, kind = "\U0001F30B The pot boiled over!", "error"
        elif self.course >= rules.COURSES:
            title, kind = f"\U0001F389 The {self.guest} finished the feast!", "success"
        else:
            title, kind = "\U0001F372 The pot is empty", "info"
        total = self.pot_total()
        ranked = [line for _, line in sorted(self.results, key=lambda result: -result[0])]
        board = "\n".join(ranked[:rules.SHOWN])
        if len(ranked) > rules.SHOWN:
            board += f"\n-# and {len(ranked) - rules.SHOWN} more"
        shares = self.pay_out()
        lines = [f"<@{user}> won {coins(share + self.earned.get(user, 0))} (pot + cooking)"
                 for user, share in list(shares.items())[:rules.SHOWN]]
        if len(shares) > rules.SHOWN:
            lines.append(f"-# and {len(shares) - rules.SHOWN} more winners")
        crown = (f"## \U0001F3C6 {'Winners' if len(shares) > 1 else 'Winner'}\n" + "\n".join(lines)
                 if shares else "Everyone ran out of hearts, so nobody wins. Entries go back.")
        view = Phase()
        view.show(title, crown, board or "No cooks are left.",
                  f"-# Pot was {coins(total)} · {self.course} course{'s' if self.course != 1 else ''} cooked",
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
                f"**1. Join** with {coins(rules.MIN_ENTRY)} to {coins(rules.MAX_ENTRY)}. The host picks the customer and starts.\n"
                "-# Hosts can narrow the range: `pot 3000 6000`.\n"
                "**2. Cook.** You get your own ingredients in a private message. Tap the one the customer wants.\n"
                "-# Everyone's are different. Right answers grow your bowl.\n"
                "**3. Serve or risk it.** A warning shows the boil-over chance before each new course.\n"
                f"-# Each risk that holds multiplies your entry in the pot: {' → '.join(f'×{m:g}' for m in rules.MULTIPLIERS[1:])}\n"
                f"Bowls: {' → '.join(f'{value - rules.VALUES[0]:,}' for value in rules.VALUES[1:])}\n"
                f"-# \U0001F525 The longer you risk it, the likelier the pot boils over and takes your bowl.\n"
                f"-# \u2764 You have {rules.HEARTS} hearts. A wrong or missed answer costs one.\n"
                f"-# \U0001F3C6 The biggest served bowl takes every entry. If nobody served, the biggest lost bowl does.\n"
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
    async def pot(self, ctx, minimum: Amount = None, maximum: Amount = None):
        low = rules.MIN_ENTRY if minimum is None else minimum
        high = rules.MAX_ENTRY if maximum is None else maximum
        if not rules.MIN_ENTRY <= low <= high <= rules.MAX_ENTRY:
            return await reply(ctx, "The Midnight Pot",
                               f"Give a minimum and a maximum between {coins(rules.MIN_ENTRY)} and "
                               f"{coins(rules.MAX_ENTRY)}, smallest first.", "warning")
        running = self.tables.get(ctx.channel.id)
        if running:
            where = f" [Go to it]({running.message.jump_url})." if running.message else ""
            return await reply(ctx, "The Midnight Pot", f"A pot is already on in this channel.{where}", "warning")
        allowed = ctx.channel.permissions_for(ctx.guild.me)
        can_send = (allowed.send_messages_in_threads if isinstance(ctx.channel, discord.Thread)
                    else allowed.send_messages)
        if not (allowed.view_channel and can_send):
            return await reply(ctx, "The Midnight Pot", "I need to see and send messages in this channel.", "warning")
        table = Table(self, ctx, low, high)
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
