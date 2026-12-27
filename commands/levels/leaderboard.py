"""The leaderboard with Rank / Economy mode menu, period menu and Previous / Next buttons."""
import math

import discord

from .cards import create_economy_leaderboard_card, create_leaderboard_card

PAGE_SIZE = 10
MODES = (
    ("rank", "Rank Leaderboard"),
    ("economy", "Economy Leaderboard"),
)
RANK_CHOICES = (
    ("overall", "Overall Ranking"),
    ("monthly", "Monthly Ranking"),
    ("weekly", "Weekly Ranking"),
)
ECON_CHOICES = (
    ("coins", "Richest (Noodle Coins)"),
    ("econ_level", "Economy Level (XP)"),
)


class LeaderboardView(discord.ui.View):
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
        self.update_buttons()

    def _total_count(self):
        if self.mode == "rank":
            return self.store.ranked_count(self.guild.id, self.period)
        by = "coins" if self.period == "coins" else "xp"
        return self.wallets.economy_count(by)

    def update_buttons(self):
        count = self._total_count()
        last_page = max(0, math.ceil(count / PAGE_SIZE) - 1)
        for option in self.mode_menu.options:
            option.default = option.value == self.mode
        choices = RANK_CHOICES if self.mode == "rank" else ECON_CHOICES
        self.period_menu.options = [
            discord.SelectOption(label=label, value=value, default=(value == self.period))
            for value, label in choices
        ]
        self.previous_button.disabled = self.page <= 0
        self.next_button.disabled = self.page >= last_page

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

    async def show_page(self, interaction, page):
        self.page = max(0, page)
        self.update_buttons()
        # Drawing can take longer than Discord's 3 seconds, so acknowledge first.
        await interaction.response.defer()
        await interaction.edit_original_response(
            attachments=[await self.make_page_file()], view=self)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "Only the person who opened this leaderboard can use these controls.", ephemeral=True)
            return False
        return True

    @discord.ui.select(
        row=0, options=[discord.SelectOption(label=label, value=value) for value, label in MODES])
    async def mode_menu(self, interaction, menu):
        self.mode = menu.values[0]
        self.period = "overall" if self.mode == "rank" else "coins"
        await self.show_page(interaction, 0)

    @discord.ui.select(
        row=1, options=[discord.SelectOption(label=label, value=period) for period, label in RANK_CHOICES])
    async def period_menu(self, interaction, menu):
        self.period = menu.values[0]
        await self.show_page(interaction, 0)

    @discord.ui.button(label="Previous", style=discord.ButtonStyle.secondary, row=2)
    async def previous_button(self, interaction, button):
        await self.show_page(interaction, self.page - 1)

    @discord.ui.button(label="Next", style=discord.ButtonStyle.primary, row=2)
    async def next_button(self, interaction, button):
        await self.show_page(interaction, self.page + 1)

    async def on_timeout(self):
        for button in self.children:
            button.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass
