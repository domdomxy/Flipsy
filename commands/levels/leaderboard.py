"""The leaderboard: one box with the ranking buttons, the picture and the page buttons."""
import math

import discord

from .cards import create_economy_leaderboard_card, create_leaderboard_card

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

    async def make_page_file(self):
        if self.mode == "rank":
            rows = self.store.leaderboard(self.guild.id, self.page, PAGE_SIZE, self.period)
            total = self.store.ranked_count(self.guild.id, self.period)
            styles = self._styles_for([uid for uid, _, _ in rows])
            image = await create_leaderboard_card(
                self.guild, rows, self.page, total, PAGE_SIZE, self.period, **styles)
        else:
            offset = self.page * PAGE_SIZE
            if self.period == "coins":
                rows = self.wallets.richest(self.guild.id, PAGE_SIZE, offset)
                total = self.wallets.economy_count("coins")
                by = "coins"
            else:
                raw = self.wallets.top_xp(PAGE_SIZE, offset)
                rows = [(uid, xp, xp) for uid, xp in raw]
                total = self.wallets.economy_count("xp")
                by = "econ_level"
            styles = self._styles_for([uid for uid, _, _ in rows])
            image = await create_economy_leaderboard_card(
                self.guild, rows, self.page, total, PAGE_SIZE, by=by, **styles)
        return discord.File(image, filename="leaderboard.png")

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
            discord.ui.ActionRow(*modes),
            discord.ui.ActionRow(*periods),
            discord.ui.MediaGallery(discord.MediaGalleryItem("attachment://leaderboard.png")),
            discord.ui.ActionRow(*pages),
            accent_colour=discord.Colour.blurple(),
        ))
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
