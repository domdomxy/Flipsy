"""Economy cooldown reminders: ping users when non-gambling cooldowns end."""
import sqlite3
import time
from contextlib import closing
from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands, tasks

from core.config import ECONOMY_DATABASE
from core.ui import make_embed, reply

from ..catalog import meta

REMINDER_COMMANDS = ("daily", "cook", "deliver", "hunt")

COMMAND_LABELS = {
    "daily": "Daily",
    "cook": "Cook",
    "deliver": "Deliver",
    "hunt": "Hunt",
}


class ReminderStore:
    """SQLite storage for per-user reminder preferences and pending pings."""

    def __init__(self, path=ECONOMY_DATABASE):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            with db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS reminder_prefs "
                    "(user_id INTEGER, command TEXT, enabled INTEGER NOT NULL, "
                    "PRIMARY KEY (user_id, command))"
                )
                db.execute(
                    "CREATE TABLE IF NOT EXISTS pending_reminders "
                    "(user_id INTEGER, command TEXT, channel_id INTEGER NOT NULL, "
                    "guild_id INTEGER NOT NULL, ready_at REAL NOT NULL, message_id INTEGER, "
                    "PRIMARY KEY (user_id, command))"
                )
                columns = [row[1] for row in db.execute("PRAGMA table_info(pending_reminders)").fetchall()]
                if "message_id" not in columns:
                    db.execute("ALTER TABLE pending_reminders ADD COLUMN message_id INTEGER")

    def prefs(self, user_id):
        """Return {command: bool} for all reminder-capable economy commands."""
        state = {cmd: True for cmd in REMINDER_COMMANDS}
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                "SELECT command, enabled FROM reminder_prefs WHERE user_id = ?",
                (user_id,),
            ).fetchall()
        for cmd, enabled in rows:
            if cmd in state:
                state[cmd] = bool(enabled)
        return state

    def is_enabled(self, user_id, command):
        return self.prefs(user_id).get(command, False)

    def set_enabled(self, user_id, command, enabled):
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute(
                    "INSERT OR REPLACE INTO reminder_prefs (user_id, command, enabled) VALUES (?, ?, ?)",
                    (user_id, command, int(enabled)),
                )
                if not enabled:
                    db.execute(
                        "DELETE FROM pending_reminders WHERE user_id = ? AND command = ?",
                        (user_id, command),
                    )

    def set_all(self, user_id, enabled):
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                for cmd in REMINDER_COMMANDS:
                    db.execute(
                        "INSERT OR REPLACE INTO reminder_prefs (user_id, command, enabled) VALUES (?, ?, ?)",
                        (user_id, cmd, int(enabled)),
                    )
                if not enabled:
                    db.execute("DELETE FROM pending_reminders WHERE user_id = ?", (user_id,))

    def schedule(self, user_id, command, channel_id, guild_id, ready_at, message_id=None):
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute(
                    "INSERT OR REPLACE INTO pending_reminders "
                    "(user_id, command, channel_id, guild_id, ready_at, message_id) VALUES (?, ?, ?, ?, ?, ?)",
                    (user_id, command, channel_id, guild_id, ready_at, message_id),
                )

    def pop_due(self, now):
        """Return and remove all reminders whose cooldown has ended."""
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                rows = db.execute(
                    "SELECT user_id, command, channel_id, guild_id, message_id "
                    "FROM pending_reminders WHERE ready_at <= ?",
                    (now,),
                ).fetchall()
                if rows:
                    db.execute("DELETE FROM pending_reminders WHERE ready_at <= ?", (now,))
                return rows


def _settings_embed(bot, guild, user, prefs):
    from core.ui import build_embed
    lines = [
        f"**{COMMAND_LABELS[cmd]}** (`{cmd}`): {'Enabled' if prefs[cmd] else 'Disabled'}"
        for cmd in REMINDER_COMMANDS
    ]
    embed = build_embed(
        bot, guild,
        f"{user.display_name}'s Economy Reminders",
        "Choose which cooldown reminders ping you when ready:\n\n" + "\n".join(lines),
        "brand",
    )
    return embed


class ReminderView(discord.ui.View):
    """Buttons to toggle individual economy reminders or all at once."""

    def __init__(self, store, user):
        super().__init__(timeout=180)
        self.store = store
        self.user = user
        self._sync_buttons()

    def _sync_buttons(self):
        prefs = self.store.prefs(self.user.id)
        buttons = {
            "daily": self.toggle_daily,
            "cook": self.toggle_cook,
            "deliver": self.toggle_deliver,
            "hunt": self.toggle_hunt,
        }
        for cmd, button in buttons.items():
            on = prefs[cmd]
            button.label = f"{COMMAND_LABELS[cmd]}: {'ON' if on else 'OFF'}"
            button.style = discord.ButtonStyle.success if on else discord.ButtonStyle.secondary

    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.user.id == self.user.id:
            return True
        await interaction.response.send_message("Run `/reminders` to manage your own reminders.", ephemeral=True)
        return False

    async def _toggle(self, interaction: discord.Interaction, command: str):
        current = self.store.is_enabled(self.user.id, command)
        self.store.set_enabled(self.user.id, command, not current)
        self._sync_buttons()
        embed = _settings_embed(interaction.client, interaction.guild, self.user, self.store.prefs(self.user.id))
        await interaction.response.edit_message(embed=embed, view=self)

    async def _set_all(self, interaction: discord.Interaction, enabled: bool):
        self.store.set_all(self.user.id, enabled)
        self._sync_buttons()
        embed = _settings_embed(interaction.client, interaction.guild, self.user, self.store.prefs(self.user.id))
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Daily", row=0)
    async def toggle_daily(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._toggle(interaction, "daily")

    @discord.ui.button(label="Cook", row=0)
    async def toggle_cook(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._toggle(interaction, "cook")

    @discord.ui.button(label="Deliver", row=0)
    async def toggle_deliver(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._toggle(interaction, "deliver")

    @discord.ui.button(label="Hunt", row=0)
    async def toggle_hunt(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._toggle(interaction, "hunt")

    @discord.ui.button(label="Enable All", row=1, style=discord.ButtonStyle.primary)
    async def enable_all(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._set_all(interaction, True)

    @discord.ui.button(label="Disable All", row=1, style=discord.ButtonStyle.danger)
    async def disable_all(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._set_all(interaction, False)


class Reminders(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = ReminderStore()

    async def cog_load(self):
        self.check_reminders.start()

    async def cog_unload(self):
        self.check_reminders.cancel()

    async def schedule_for(self, ctx, command: str, ready_at: float, message=None):
        if command not in REMINDER_COMMANDS or not ctx.guild:
            return
        if not self.store.is_enabled(ctx.author.id, command):
            return
        message_id = None
        if ctx.interaction is None and getattr(ctx, "message", None) is not None:
            message_id = ctx.message.id
        elif message is not None:
            message_id = message.id
        elif ctx.interaction is not None:
            try:
                orig = await ctx.interaction.original_response()
                message_id = orig.id
            except discord.HTTPException:
                pass
        self.store.schedule(ctx.author.id, command, ctx.channel.id, ctx.guild.id, ready_at, message_id)

    @tasks.loop(seconds=5)
    async def check_reminders(self):
        due = self.store.pop_due(time.time())
        for user_id, command, channel_id, guild_id, message_id in due:
            channel = self.bot.get_channel(channel_id)
            if channel is None:
                try:
                    channel = await self.bot.fetch_channel(channel_id)
                except discord.HTTPException:
                    continue
            guild = self.bot.get_guild(guild_id)
            prefix = self.bot.prefixes.get(guild)
            kwargs = {
                "allowed_mentions": discord.AllowedMentions(
                    users=[discord.Object(id=user_id)], replied_user=True
                )
            }
            if message_id:
                kwargs["reference"] = discord.MessageReference(
                    message_id=message_id, channel_id=channel_id, fail_if_not_exists=False
                )
            try:
                await channel.send(
                    f"<@{user_id}> Your **{command}** cooldown is over! Use `{prefix}{command}` again.",
                    **kwargs,
                )
            except discord.HTTPException:
                continue

    @check_reminders.before_loop
    async def before_check_reminders(self):
        await self.bot.wait_until_ready()

    @commands.hybrid_command(name="reminders", **meta("reminders"))
    @commands.guild_only()
    @app_commands.describe(
        command="Which reminder to change (leave empty to open the menu)",
        state="Turn the reminder on or off",
    )
    async def reminders(
        self,
        ctx,
        command: Literal["daily", "cook", "deliver", "hunt", "all"] = None,
        state: Literal["on", "off"] = None,
    ):
        if command is None:
            prefs = self.store.prefs(ctx.author.id)
            embed = _settings_embed(ctx.bot, ctx.guild, ctx.author, prefs)
            await ctx.send(embed=embed, view=ReminderView(self.store, ctx.author))
            return

        if state is None:
            if command == "all":
                prefs = self.store.prefs(ctx.author.id)
                embed = _settings_embed(ctx.bot, ctx.guild, ctx.author, prefs)
                await ctx.send(embed=embed, view=ReminderView(self.store, ctx.author))
                return
            enabled = not self.store.is_enabled(ctx.author.id, command)
        else:
            enabled = state == "on"

        if command == "all":
            self.store.set_all(ctx.author.id, enabled)
            label = "All economy reminders"
        else:
            self.store.set_enabled(ctx.author.id, command, enabled)
            label = f"Your **{command}** reminder"

        await reply(
            ctx,
            "Reminders updated",
            f"{label} {'enabled' if enabled else 'disabled'}.",
            "success",
        )


async def setup(bot):
    await bot.add_cog(Reminders(bot))
