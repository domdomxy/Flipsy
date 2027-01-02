"""The tasks command: one box with period buttons, a checklist, its progress bar, Claim and Reroll.

Reroll opens a menu to pick which task to swap.
"""
import asyncio
from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands

from ..catalog import meta
from . import pictures, ranks, task_card
from .base import EconomyCog
from .kitchen import coins
from .task_store import BONUS, PERIODS, TaskStore, resets_at


class TasksView(discord.ui.LayoutView):
    def __init__(self, cog, guild, user, period):
        super().__init__(timeout=180)
        self.cog, self.guild, self.user, self.period = cog, guild, user, period
        self.message = None
        self.picking = False  # whether the "which task?" menu is open

    async def build(self, notice=None):
        """Lay out the box for the current period and return its two pictures."""
        tasks, user_id = self.cog.tasks, self.user.id
        items = tasks.snapshot(user_id, self.period)
        wallet = self.cog.wallets.wallet(self.guild.id, user_id)
        background = wallet.get("background", "default")
        await pictures.ensure(background)
        image = await asyncio.to_thread(
            task_card.render, items, background)
        progress = await asyncio.to_thread(task_card.render_progress, f"{self.period.title()} progress", items, background)

        periods = []
        for period in PERIODS:
            style = discord.ButtonStyle.primary if period == self.period else discord.ButtonStyle.secondary
            button = discord.ui.Button(label=period.title(), style=style)
            button.callback = self.chooser(period)
            periods.append(button)
        claim = discord.ui.Button(label="Claim rewards", style=discord.ButtonStyle.success,
                                  disabled=not tasks.has_ready(user_id))
        claim.callback = self.claim
        swappable = [item for item in items if item["can_reroll"]]
        reroll = discord.ui.Button(
            label="Cancel reroll" if self.picking else "Reroll",
            style=discord.ButtonStyle.secondary, disabled=not swappable)
        reroll.callback = self.toggle_reroll

        rows = [discord.ui.ActionRow(claim, reroll)]
        if self.picking and swappable:
            menu = discord.ui.Select(placeholder="Which task do you want to reroll?", options=[
                discord.SelectOption(label=item["label"], value=str(item["position"]),
                                     description=f"{item['progress']}/{item['target']} done, progress is dropped")
                for item in swappable])
            menu.callback = self.reroll
            rows.append(discord.ui.ActionRow(menu))

        header = (f"### \U0001F4CB {self.user.mention}'s {self.period.title()} Checklist\n"
                  f"Finish the whole list for a bonus of {coins(BONUS[self.period][0])} and {BONUS[self.period][1]} XP.\n"
                  f"Balance: {coins(wallet['balance'])}")
        footer = f"\u23F0 {self.period.title()} checklist resets <t:{resets_at(self.period)}:R>\n-# Each task can be rerolled once."
        if notice:
            footer = f"{notice}\n{footer}"
        self.clear_items()
        self.add_item(discord.ui.Container(
            discord.ui.ActionRow(*periods),
            discord.ui.Separator(),
            discord.ui.TextDisplay(header),
            discord.ui.MediaGallery(discord.MediaGalleryItem("attachment://tasks.png")),
            discord.ui.Separator(),
            discord.ui.MediaGallery(discord.MediaGalleryItem("attachment://progress.png")),
            discord.ui.TextDisplay(footer),
            discord.ui.Separator(),
            *rows,
            accent_colour=discord.Colour.blurple(),
        ))
        return [discord.File(image, filename="tasks.png"), discord.File(progress, filename="progress.png")]

    async def interaction_check(self, interaction):
        if interaction.user.id == self.user.id:
            return True
        await interaction.response.send_message("Run `/tasks` to see your own.", ephemeral=True)
        return False

    async def update(self, interaction, notice=None):
        await interaction.response.defer()  # drawing can outlast Discord's 3 seconds
        files = await self.build(notice)
        # The mention only names the member; it shouldn't ping them.
        await interaction.edit_original_response(
            view=self, attachments=files, allowed_mentions=discord.AllowedMentions.none())

    def chooser(self, period):
        async def choose(interaction):
            self.period, self.picking = period, False
            await self.update(interaction)
        return choose

    async def claim(self, interaction):
        # No await between claiming and paying, so nothing can slip in between.
        reward, xp, count = self.cog.tasks.claim_all(self.user.id)
        if not count:
            await self.update(interaction, "Nothing to claim yet.")
            return
        wallets = self.cog.wallets
        before = ranks.level_of(wallets.wallet(self.guild.id, self.user.id)["xp"])
        bonus, bonus_xp, completed = self.cog.tasks.claim_bonus(self.user.id)
        wallets.grant_task_reward(self.guild.id, self.user.id, reward + bonus, xp + bonus_xp)
        after = ranks.level_of(wallets.wallet(self.guild.id, self.user.id)["xp"])
        notice = f"Claimed **{count}** task(s): {coins(reward)} and **{xp} XP**."
        if completed:
            notice += (f"\n\U0001F389 {' and '.join(completed).capitalize()} list complete! "
                       f"Bonus: {coins(bonus)} and **{bonus_xp} XP**.")
        if after > before:
            notice += f" You reached **economy level {after}**."
        await self.update(interaction, notice)

    async def toggle_reroll(self, interaction):
        self.picking = not self.picking
        await self.update(interaction)

    async def reroll(self, interaction):
        position = int(interaction.data["values"][0])
        label = self.cog.tasks.reroll(self.user.id, self.period, position)
        self.picking = False
        await self.update(interaction, f"New task: **{label}**." if label else "That task can't be rerolled.")

    async def on_timeout(self):
        for item in self.walk_children():
            if isinstance(item, (discord.ui.Button, discord.ui.Select)):
                item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self, allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass


class TaskDone(discord.ui.LayoutView):
    """One line saying a task is finished, with a button that opens the checklist."""

    def __init__(self, cog, user_id, finished):
        super().__init__(timeout=3600)
        self.cog, self.user_id, self.period = cog, user_id, finished[0][0]
        self.message = None
        self.opening = False
        self.open = discord.ui.Button(emoji="\U0001F50D", style=discord.ButtonStyle.secondary)
        self.open.callback = self.show_tasks
        labels = ", ".join(f"`{label}`" for _, label in finished)
        noun = "a task" if len(finished) == 1 else f"{len(finished)} tasks"
        self.add_item(discord.ui.Container(
            discord.ui.Section(f"\U0001F389 **|** <@{user_id}>, you completed {noun}: {labels}!",
                               accessory=self.open),
            accent_colour=discord.Colour(0x7CC0F0)))

    async def show_tasks(self, interaction):
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message("These aren't your tasks.", ephemeral=True)
        if self.opening:
            return await interaction.response.defer()
        self.opening = True
        try:
            await interaction.response.defer()
            view = TasksView(self.cog, interaction.guild, interaction.user, self.period)
            files = await view.build()
            # the notice itself turns into the checklist
            view.message = await interaction.edit_original_response(
                view=view, attachments=files, allowed_mentions=discord.AllowedMentions.none())
        except discord.NotFound:
            self.opening = False  # Discord stopped waiting, or the notice was deleted
            return
        self.stop()  # so this view's timeout can't overwrite the checklist

    async def on_timeout(self):
        self.open.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self, allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass


class Tasks(EconomyCog):
    def __init__(self, bot):
        super().__init__(bot)
        self.tasks = TaskStore()
        self.notices = set()  # messages still being sent

    def record(self, user_id: int, action: str, amount: int = 1, channel=None):
        finished = self.tasks.record(user_id, action, amount)
        if finished and channel is not None:
            notice = asyncio.create_task(self.announce(channel, user_id, finished))
            self.notices.add(notice)
            notice.add_done_callback(self.notices.discard)

    async def announce(self, channel, user_id, finished):
        """Tell someone there's a reward waiting."""
        view = TaskDone(self, user_id, finished)
        try:
            view.message = await channel.send(view=view, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            pass  # no permission to post here; the reward still waits in !tasks

    @commands.hybrid_command(name="tasks", **meta("tasks"))
    @commands.guild_only()
    @app_commands.describe(period="Which task list to open")
    async def tasks_command(self, ctx, period: Literal["daily", "weekly", "monthly"] = "daily"):
        await ctx.defer()
        view = TasksView(self, ctx.guild, ctx.author, period)
        files = await view.build()
        view.message = await ctx.send(view=view, files=files, allowed_mentions=discord.AllowedMentions.none())


async def setup(bot):
    await bot.add_cog(Tasks(bot))
