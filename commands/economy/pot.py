"""The Midnight Pot: members cook for one customer together, and choose when to walk away."""
import asyncio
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
        self.bowls = {}
        self.tips = {}      # chef's touch bonuses, paid only on a win
        self.guest = rules.guest()
        self.round = self.good = self.bad = 0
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
        self.bowls[user_id] = rules.ENTRY
        self.cog.wallets.hold(guild_id, user_id, rules.ENTRY)
        self.cog.busy.add(user_id)
        return None

    def leave(self, user_id, share=1.0, bonus=0, xp=0):
        """Pay a member their bowl and take them off the table."""
        amount = round(self.bowls.pop(user_id) * share) + bonus
        self.cog.wallets.grant_task_reward(self.ctx.guild.id, user_id, amount, xp)
        self.cog.wallets.release(self.ctx.guild.id, user_id)
        self.cog.busy.discard(user_id)
        self.cog.played[user_id] = time.time()
        return amount

    def refund(self):
        for user_id in list(self.bowls):
            del self.bowls[user_id]
            self.cog.wallets.adjust(self.ctx.guild.id, user_id, rules.ENTRY)
            self.cog.wallets.release(self.ctx.guild.id, user_id)
            self.cog.busy.discard(user_id)

    def stand_up(self, user_id):
        """Leave before the cooking starts, with the entry back and no wait."""
        del self.bowls[user_id]
        self.cog.wallets.adjust(self.ctx.guild.id, user_id, rules.ENTRY)
        self.cog.wallets.release(self.ctx.guild.id, user_id)
        self.cog.busy.discard(user_id)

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

    def status(self):
        """The customer's progress in two meters."""
        happy = "\U0001F7E9" * self.good + "\u2B1C" * (rules.GOAL - self.good)
        calm = "\u2764\uFE0F" * (rules.PATIENCE - self.bad) + "\U0001F5A4" * self.bad
        return f"**Happy** {happy}\u2003**Patience** {calm}"

    async def cook(self, key):
        """One round: everyone taps one of the ingredients, and picks stay hidden until the end."""
        view, picks = Phase(), {}
        closes = int(time.time()) + rules.COOK_WAIT
        options = rules.choices(key)

        def draw():
            buttons = []
            for name in options:
                button = view.button(name, discord.ButtonStyle.secondary, picker(name))
                button.emoji = rules.INGREDIENTS[name]
                buttons.append(button)
            view.show(
                f"\U0001F372 Round {self.round} · {self.guest}",
                *([self.last] if self.last else []),
                f"The customer wants **{rules.CRAVINGS[key][0]}**\nTap the ingredient that fits.",
                f"{self.status()}\n-# {len(picks)}/{len(self.bowls)} cooked · closes <t:{closes}:R>",
                buttons=buttons)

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
        await view.wait_for(rules.COOK_WAIT)
        self.resolve(key, picks)

    def resolve(self, key, picks):
        """Score a round into self.last, a short recap shown on the next screen."""
        landed, good = rules.judge(key, picks)
        afk = [user for user in self.bowls if user not in picks]
        for user in afk:
            self.leave(user, share=rules.AFK_KEEP)
        for user in self.bowls:
            self.bowls[user] = rules.grow(self.bowls[user], user in landed, good)
        perfect = bool(self.bowls) and len(landed) == len(self.bowls)
        first = next((user for user in picks if user in landed and user in self.bowls), None)
        if first:
            self.tips[first] = self.tips.get(first, 0) + rules.FIRST_BONUS
        if perfect and len(self.bowls) > 1:
            for user in self.bowls:
                self.bowls[user] *= rules.PERFECT_GROWTH
        self.good += good
        self.bad += not good
        right = ", ".join(name for name in picks.values() if name in rules.CRAVINGS[key][1])
        lines = [f"**{'\u2705 They loved it!' if good else '\u274C Not quite.'}** "
                 f"{len(landed)}/{len(picks)} got it right" + (f" ({right.split(', ')[0]})" if right else "")]
        for item in dict.fromkeys(picks.values()):  # who added what, now that it can be told
            mark = "\u2705" if item in rules.CRAVINGS[key][1] else "\u274C"
            lines.append(f"{mark} {rules.INGREDIENTS[item]} {item}: {rules.names(u for u in picks if picks[u] == item)}")
        if first:
            lines.append(f"-# \U0001F468\u200D\U0001F373 Chef's touch: <@{first}> was quickest (+{rules.FIRST_BONUS} on a win)")
        if perfect and len(self.bowls) > 1:
            lines.append("-# \u2728 Perfect round! Every bowl grew extra.")
        if afk:
            lines.append(f"-# \U0001F4A4 Didn't cook, left with half: {rules.names(afk)}")
        self.last = "\n".join(lines)

    async def finish(self):
        if self.good >= rules.GOAL:
            title, kind = f"\U0001F389 You won! The {self.guest} is happy", "success"
            earned, new = {}, []
            for user in list(self.bowls):
                first = self.cog.wallets.meet_guest(self.ctx.guild.id, user, self.guest)
                bonus = (rules.GUESTS[self.guest][2] if first else 0) + self.tips.get(user, 0)
                earned[user] = self.leave(user, share=rules.SATISFIED, bonus=bonus, xp=rules.XP * 3)
                new += [user] if first else []
            ranked = sorted(earned.items(), key=lambda entry: -entry[1])
            payout = "\n".join(f"<@{user}> · {coins(amount)}" for user, amount in ranked[:rules.SHOWN])
            if len(ranked) > rules.SHOWN:
                payout += f"\n-# and {len(ranked) - rules.SHOWN} more cooks were paid"
            sections = [f"**You paid {coins(rules.ENTRY)} and got back**\n{payout}"]
            if new:
                sections.append(f"\U0001F4D6 New in the guest book: {rules.names(new)}")
        elif self.bowls:
            title, kind = f"The {self.guest} left hungry", "info"
            sections = [f"No luck this time. {rules.names(self.bowls)} lost the {coins(rules.ENTRY)} entry."]
            for user in list(self.bowls):
                del self.bowls[user]
                self.cog.wallets.release(self.ctx.guild.id, user)
                self.cog.busy.discard(user)
                self.cog.played[user] = time.time()
        else:
            title, kind, sections = "The pot goes cold", "info", ["No cooks are left."]
        view = Phase()
        view.show(title, *([self.last] if self.last else []), *sections, kind=kind)
        view.stop()
        await self.post(view)

    async def play(self):
        try:
            if not await self.lobby():
                return
            key = None
            while self.bowls and self.good < rules.GOAL and self.bad < rules.PATIENCE:
                self.round += 1
                key = rules.craving(key)
                await self.cook(key)
            await self.finish()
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
                f"**1.** Run `pot`, friends press **Join** ({coins(rules.ENTRY)} each), the host starts.\n"
                "**2.** The customer asks for something. Tap the ingredient that fits.\n"
                f"**3.** If at least half the table is right, you fill one 🟩. Get {rules.GOAL} to win; "
                f"miss {rules.PATIENCE} and the customer leaves.\n"
                f"-# The quickest right cook earns {coins(rules.FIRST_BONUS)}, and a round where everyone is right "
                "grows every bowl extra.\n"
                f"-# Skip a round and you leave with half your entry. Wait {rules.COOLDOWN // 60} minutes "
                "between games.")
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
