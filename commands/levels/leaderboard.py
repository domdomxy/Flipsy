"""The leaderboard: a box with a title, the ranking and its buttons, and the page buttons under it."""
import datetime
import math

import discord

from commands.economy import ranks
from core.website import add_footer
from commands.economy.kitchen import coins

from .cards import create_economy_leaderboard_card, create_leaderboard_card
from .storage import period_start

PAGE_SIZE = 10
MODES = (("rank", "Rank"), ("economy", "Economy"))
RANK_CHOICES = (("weekly", "Weekly"), ("monthly", "Monthly"), ("overall", "Overall"))
ECON_CHOICES = (("coins", "Richest"), ("econ_level", "Economy level"))


class LeaderboardView(discord.ui.LayoutView):
    def __init__(self, store, wallets, guild, owner_id, period="overall", mode="rank"):
        super().__init__(timeout=120)
        self.store = store
        self.wallets = wallets
        self.guild = guild
        self.owner_id = owner_id
        self.mode = mode
        self.period = period if mode == "rank" else "coins"
        self.page = 0
        self.message = None

    def _total_count(self):
        if self.mode == "rank":
            return self.store.ranked_count(self.guild.id, self.period)
        by = "coins" if self.period == "coins" else "xp"
        return self.wallets.economy_count(by)

    def _styles_for(self, user_ids):
        """Each member's equipped frame and background, as the card functions take them."""
        wallets = {uid: self.wallets.wallet(self.guild.id, uid) for uid in user_ids}
        return {
            "frames": {uid: wallet.get("frame", "none") for uid, wallet in wallets.items()},
            "backgrounds": {uid: wallet.get("background", "default") for uid, wallet in wallets.items()},
        }

    def _board(self):
        """The leaderboard background of whoever opened it."""
        return self.wallets.wallet(self.guild.id, self.owner_id).get("board", "default")

    async def make_page_file(self):
        if self.mode == "rank":
            rows = self.store.leaderboard(self.guild.id, self.page, PAGE_SIZE, self.period)
            styles = self._styles_for([uid for uid, _, _ in rows])
            image = await create_leaderboard_card(
                self.guild, rows, self.page, PAGE_SIZE, board=self._board(), **styles)
        else:
            offset = self.page * PAGE_SIZE
            if self.period == "coins":
                rows = self.wallets.richest(self.guild.id, PAGE_SIZE, offset)
            else:
                raw = self.wallets.top_xp(PAGE_SIZE, offset)
                rows = [(uid, xp, xp) for uid, xp in raw]
            styles = self._styles_for([uid for uid, _, _ in rows])
            image = await create_economy_leaderboard_card(
                self.guild, rows, self.page, PAGE_SIZE, board=self._board(), **styles)
        return discord.File(image, filename="leaderboard.png")

    def _header(self):
        """The title, and where the person who opened it stands."""
        if self.mode == "rank":
            title = {"weekly": "Weekly", "monthly": "Monthly", "overall": "All-time"}[self.period] + " Rank"
            place, xp = self.store.standing(self.guild.id, self.owner_id, self.period)
            standing = f"Your place: **#{place}** with **{xp:,} XP**" if place else "You're not ranked yet."
            about = "Ranked by XP earned from chatting."
        elif self.period == "coins":
            title, about = "Richest Stalls", "Ranked by coin balance."
            place = self.wallets.place(self.guild.id, self.owner_id)
            balance = coins(self.wallets.wallet(self.guild.id, self.owner_id)["balance"])
            standing = f"Your place: **#{place}** with {balance}" if place else "You're not ranked yet."
        else:
            title, about = "Economy Level", "Ranked by economy XP."
            level = ranks.level_of(self.wallets.wallet(self.guild.id, self.owner_id)["xp"])
            standing = f"Your economy level: **{level}**"
        return f"### \U0001F3C6 {title} Leaderboard\n{about}\n{standing}"

    def _footer(self, pages):
        text = f"-# Page {self.page + 1} of {pages}"
        if self.mode != "rank" or self.period == "overall":
            return text
        # The same calendar, on the host's clock, that the XP is counted with.
        start = period_start(self.period)
        if self.period == "weekly":
            end = start + datetime.timedelta(days=7)
        else:
            end = (start + datetime.timedelta(days=32)).replace(day=1)
        midnight = datetime.datetime.combine(end, datetime.time())
        return f"\u23F0 {self.period.title()} ranking resets <t:{int(midnight.timestamp())}:R>\n{text}"

    def _button(self, label, callback, active=False, disabled=False):
        style = discord.ButtonStyle.primary if active else discord.ButtonStyle.secondary
        button = discord.ui.Button(label=label, style=style, disabled=disabled)
        button.callback = callback
        return button

    def _chooser(self, mode, period, page=0):
        async def choose(interaction):
            self.mode, self.period, self.page = mode, period, page
            # Drawing can take longer than Discord's 3 seconds, so acknowledge first.
            await interaction.response.defer()
            file = await self.build()
            await interaction.edit_original_response(view=self, attachments=[file])
        return choose

    async def build(self):
        """Lay out the box for the current page and return its picture."""
        last_page = max(0, math.ceil(self._total_count() / PAGE_SIZE) - 1)
        self.page = max(0, min(self.page, last_page))
        file = await self.make_page_file()

        modes = [self._button(label, self._chooser(mode, "overall" if mode == "rank" else "coins"),
                              active=mode == self.mode)
                 for mode, label in MODES]
        choices = RANK_CHOICES if self.mode == "rank" else ECON_CHOICES
        periods = [self._button(label, self._chooser(self.mode, period), active=period == self.period)
                   for period, label in choices]
        pages = [
            self._button("Previous", self._chooser(self.mode, self.period, self.page - 1),
                         disabled=self.page <= 0),
            self._button("Next", self._chooser(self.mode, self.period, self.page + 1),
                         disabled=self.page >= last_page),
        ]
        self.clear_items()
        self.add_item(discord.ui.Container(
            discord.ui.ActionRow(*periods),
            discord.ui.Separator(),
            discord.ui.TextDisplay(self._header()),
            discord.ui.MediaGallery(discord.MediaGalleryItem("attachment://leaderboard.png")),
            discord.ui.TextDisplay(self._footer(last_page + 1)),
            discord.ui.Separator(),
            discord.ui.ActionRow(*modes),
            accent_colour=discord.Colour.blurple(),
        ))
        self.add_item(discord.ui.ActionRow(*pages))  # outside the box, under it
        add_footer(self)
        return file

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "Only the person who opened this leaderboard can use these controls.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for item in self.walk_children():
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass
