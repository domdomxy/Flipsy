"""Daily, weekly, and monthly economy tasks with noodle and XP rewards."""
import datetime
import sqlite3
from contextlib import closing
from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands

from core.config import ECONOMY_DATABASE
from core.ui import build_embed

from ..catalog import meta
from . import ranks
from .base import EconomyCog
from .kitchen import coins

# period -> list of (action, label, target, coin_reward, xp_reward)
TASK_DEFS = {
    "daily": (
        ("cook", "Cook 3 dishes", 3, 150, 30),
        ("deliver", "Complete 2 deliveries", 2, 200, 35),
        ("hunt", "Go hunting 2 times", 2, 180, 35),
    ),
    "weekly": (
        ("cook", "Cook 15 dishes", 15, 900, 150),
        ("deliver", "Complete 10 deliveries", 10, 1100, 175),
        ("hunt", "Go hunting 10 times", 10, 1000, 175),
        ("daily", "Claim daily bowl 4 times", 4, 800, 150),
    ),
    "monthly": (
        ("cook", "Cook 50 dishes", 50, 3500, 500),
        ("deliver", "Complete 30 deliveries", 30, 4000, 600),
        ("hunt", "Go hunting 30 times", 30, 3800, 600),
        ("daily", "Claim daily bowl 15 times", 15, 4500, 750),
    ),
}

PERIOD_LABELS = {"daily": "Daily", "weekly": "Weekly", "monthly": "Monthly"}


def current_keys(now=None):
    """Return {period: period_key} in UTC."""
    dt = datetime.datetime.fromtimestamp(now, datetime.timezone.utc) if now else datetime.datetime.now(
        datetime.timezone.utc
    )
    iso_year, iso_week, _ = dt.isocalendar()
    return {
        "daily": dt.strftime("%Y-%m-%d"),
        "weekly": f"{iso_year}-W{iso_week:02d}",
        "monthly": dt.strftime("%Y-%m"),
    }


class TaskStore:
    """SQLite storage for daily, weekly, and monthly task progress."""

    def __init__(self, path=ECONOMY_DATABASE):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            with db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS task_progress "
                    "(user_id INTEGER, period TEXT, period_key TEXT, action TEXT, "
                    "progress INTEGER NOT NULL, claimed INTEGER NOT NULL DEFAULT 0, "
                    "PRIMARY KEY (user_id, period, period_key, action))"
                )

    def record(self, user_id: int, action: str, amount: int = 1, now=None):
        keys = current_keys(now)
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                for period, defs in TASK_DEFS.items():
                    if any(item[0] == action for item in defs):
                        db.execute(
                            "INSERT INTO task_progress (user_id, period, period_key, action, progress, claimed) "
                            "VALUES (?, ?, ?, ?, ?, 0) "
                            "ON CONFLICT(user_id, period, period_key, action) "
                            "DO UPDATE SET progress = progress + excluded.progress",
                            (user_id, period, keys[period], action, amount),
                        )

    def snapshot(self, user_id: int, period: str, now=None):
        key = current_keys(now)[period]
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                "SELECT action, progress, claimed FROM task_progress "
                "WHERE user_id = ? AND period = ? AND period_key = ?",
                (user_id, period, key),
            ).fetchall()
        state = {action: (progress, bool(claimed)) for action, progress, claimed in rows}
        items = []
        for action, label, target, reward_coins, reward_xp in TASK_DEFS[period]:
            progress, claimed = state.get(action, (0, False))
            items.append({
                "action": action,
                "label": label,
                "progress": min(progress, target),
                "target": target,
                "coins": reward_coins,
                "xp": reward_xp,
                "ready": progress >= target and not claimed,
                "claimed": claimed,
            })
        return items

    def claim_all(self, user_id: int, now=None):
        """Claim every completed unclaimed task across daily/weekly/monthly. Returns (coins, xp, count)."""
        keys = current_keys(now)
        total_coins = 0
        total_xp = 0
        claimed_count = 0
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                for period, defs in TASK_DEFS.items():
                    key = keys[period]
                    rows = db.execute(
                        "SELECT action, progress, claimed FROM task_progress "
                        "WHERE user_id = ? AND period = ? AND period_key = ?",
                        (user_id, period, key),
                    ).fetchall()
                    state = {action: (progress, bool(claimed)) for action, progress, claimed in rows}
                    for action, _, target, reward_coins, reward_xp in defs:
                        progress, claimed = state.get(action, (0, False))
                        if progress >= target and not claimed:
                            db.execute(
                                "UPDATE task_progress SET claimed = 1 "
                                "WHERE user_id = ? AND period = ? AND period_key = ? AND action = ?",
                                (user_id, period, key, action),
                            )
                            total_coins += reward_coins
                            total_xp += reward_xp
                            claimed_count += 1
        return total_coins, total_xp, claimed_count


def _tasks_embed(bot, guild, user, store, period, notice=None):
    items = store.snapshot(user.id, period)
    lines = []
    for item in items:
        if item["claimed"]:
            status = "Claimed"
        elif item["ready"]:
            status = "Ready to claim!"
        else:
            status = f"{item['progress']}/{item['target']}"
        lines.append(
            f"**{item['label']}** — `{status}`\n"
            f"Reward: {coins(item['coins'])} + **{item['xp']} XP**"
        )
    body = "\n\n".join(lines)
    if notice:
        body = f"{notice}\n\n{body}"
    return build_embed(
        bot, guild,
        f"{user.display_name}'s {PERIOD_LABELS[period]} Tasks",
        body,
        "brand",
    )


class TasksView(discord.ui.View):
    """Switch between Daily, Weekly, and Monthly tasks and claim rewards."""

    def __init__(self, cog, user, period="daily"):
        super().__init__(timeout=180)
        self.cog = cog
        self.user = user
        self.period = period
        self._sync_buttons()

    def _sync_buttons(self):
        tabs = {
            "daily": self.daily_btn,
            "weekly": self.weekly_btn,
            "monthly": self.monthly_btn,
        }
        for key, button in tabs.items():
            button.style = discord.ButtonStyle.primary if key == self.period else discord.ButtonStyle.secondary
        has_ready = any(
            item["ready"]
            for p in TASK_DEFS
            for item in self.cog.tasks.snapshot(self.user.id, p)
        )
        self.claim_btn.disabled = not has_ready

    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.user.id == self.user.id:
            return True
        await interaction.response.send_message("Run `/tasks` to view your own tasks.", ephemeral=True)
        return False

    async def _switch(self, interaction: discord.Interaction, period: str):
        self.period = period
        self._sync_buttons()
        embed = _tasks_embed(interaction.client, interaction.guild, self.user, self.cog.tasks, period)
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Daily", row=0)
    async def daily_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._switch(interaction, "daily")

    @discord.ui.button(label="Weekly", row=0)
    async def weekly_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._switch(interaction, "weekly")

    @discord.ui.button(label="Monthly", row=0)
    async def monthly_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._switch(interaction, "monthly")

    @discord.ui.button(label="Claim Rewards", row=1, style=discord.ButtonStyle.success)
    async def claim_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        reward_coins, reward_xp, count = self.cog.tasks.claim_all(self.user.id)
        if count == 0:
            await interaction.response.send_message("No completed tasks to claim yet.", ephemeral=True)
            return
        before_level = ranks.level_of(self.cog.wallets.wallet(interaction.guild.id, self.user.id)["xp"])
        self.cog.wallets.grant_task_reward(interaction.guild.id, self.user.id, reward_coins, reward_xp)
        after_level = ranks.level_of(self.cog.wallets.wallet(interaction.guild.id, self.user.id)["xp"])
        notice = f"Claimed **{count}** task(s): {coins(reward_coins)} and **{reward_xp} XP**!"
        if after_level > before_level:
            notice += f" You reached **economy level {after_level}**!"
        self._sync_buttons()
        embed = _tasks_embed(
            interaction.client, interaction.guild, self.user, self.cog.tasks, self.period, notice=notice
        )
        await interaction.response.edit_message(embed=embed, view=self)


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
        view = TasksView(self, ctx.author, period)
        embed = _tasks_embed(ctx.bot, ctx.guild, ctx.author, self.tasks, period)
        await ctx.send(embed=embed, view=view)


async def setup(bot):
    await bot.add_cog(Tasks(bot))
