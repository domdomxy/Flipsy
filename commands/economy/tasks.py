"""The tasks command: one box with period buttons, the picture, Claim and Reroll.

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
from .task_store import PERIODS, TaskStore, resets_at


class TasksView(discord.ui.LayoutView):
    def __init__(self, cog, guild, user, period):
        super().__init__(timeout=180)
        self.cog, self.guild, self.user, self.period = cog, guild, user, period
        self.message = None
        self.picking = False  # whether the "which task?" menu is open

    async def build(self, notice=None):
        """Lay out the box for the current period and return its picture."""
        tasks, user_id = self.cog.tasks, self.user.id
        items = tasks.snapshot(user_id, self.period)
        background = self.cog.wallets.wallet(self.guild.id, user_id).get("background", "default")
        await pictures.ensure(background)
        image = await asyncio.to_thread(
            task_card.render, self.user.display_name, f"{self.period.title()} tasks", items, background)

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

        footer = f"-# Resets <t:{resets_at(self.period)}:R>. Each task can be rerolled once."
        self.clear_items()
        self.add_item(discord.ui.Container(
            discord.ui.ActionRow(*periods),
            discord.ui.MediaGallery(discord.MediaGalleryItem("attachment://tasks.png")),
            discord.ui.TextDisplay(f"{notice}\n{footer}" if notice else footer),
            *rows,
            accent_colour=discord.Colour.blurple(),
        ))
        return discord.File(image, filename="tasks.png")

    async def interaction_check(self, interaction):
        if interaction.user.id == self.user.id:
            return True
        await interaction.response.send_message("Run `/tasks` to see your own.", ephemeral=True)
        return False

    async def update(self, interaction, notice=None):
        await interaction.response.defer()  # drawing can outlast Discord's 3 seconds
        file = await self.build(notice)
        await interaction.edit_original_response(view=self, attachments=[file])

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
        wallets.grant_task_reward(self.guild.id, self.user.id, reward, xp)
        after = ranks.level_of(wallets.wallet(self.guild.id, self.user.id)["xp"])
        notice = f"Claimed **{count}** task(s): {coins(reward)} and **{xp} XP**."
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
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


class Tasks(EconomyCog):
    def __init__(self, bot):
        super().__init__(bot)
        self.tasks = TaskStore()

    def record(self, user_id: int, action: str, amount: int = 1):
        self.tasks.record(user_id, action, amount)

    @commands.hybrid_command(name="tasks", **meta("tasks"))
    @commands.guild_only()
    @app_commands.describe(period="Which task list to open")
    async def tasks_command(self, ctx, period: Literal["daily", "weekly", "monthly"] = "daily"):
        await ctx.defer()
        view = TasksView(self, ctx.guild, ctx.author, period)
        file = await view.build()
        view.message = await ctx.send(view=view, file=file)


async def setup(bot):
    await bot.add_cog(Tasks(bot))
