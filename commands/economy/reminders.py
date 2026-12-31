"""Economy cooldown reminders: tell users when non-gambling cooldowns end.

Daily and deliver reminders go to DMs; cook and hunt ping in the channel.
"""
import logging
import sqlite3
import time
from contextlib import closing
from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands, tasks

from core.website import add_footer
from core.ui import COLORS, notice

from core.config import ECONOMY_DATABASE
from core.ui import reply

from ..catalog import meta

logger = logging.getLogger(__name__)

REMINDER_COMMANDS = ("daily", "cook", "deliver", "hunt")
DM_COMMANDS = ("daily", "deliver")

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

    def set_all(self, user_id, enabled):
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                for cmd in REMINDER_COMMANDS:
                    db.execute(
                        "INSERT OR REPLACE INTO reminder_prefs (user_id, command, enabled) VALUES (?, ?, ?)",
                        (user_id, cmd, int(enabled)),
                    )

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


class ReminderView(discord.ui.LayoutView):
    """Your cooldown reminders in a box, with a button to switch each one."""

    def __init__(self, store, user):
        super().__init__(timeout=180)
        self.store = store
        self.user = user
        self.draw()

    def _button(self, label, style, callback):
        button = discord.ui.Button(label=label, style=style)
        button.callback = callback
        return button

    def draw(self):
        prefs = self.store.prefs(self.user.id)
        lines = "\n".join(f"{'\u2705' if prefs[cmd] else '\u274C'} {COMMAND_LABELS[cmd]} "
                          f"({'DM' if cmd in DM_COMMANDS else 'channel'})" for cmd in REMINDER_COMMANDS)
        switches = [self._button(COMMAND_LABELS[cmd], discord.ButtonStyle.success if prefs[cmd]
                                 else discord.ButtonStyle.secondary, self._toggle(cmd))
                    for cmd in REMINDER_COMMANDS]
        everything = [self._button("All on", discord.ButtonStyle.primary, self._set_all(True)),
                      self._button("All off", discord.ButtonStyle.danger, self._set_all(False))]
        self.clear_items()
        self.add_item(discord.ui.Container(
            discord.ui.TextDisplay(f"### \u23F0 Cooldown reminders\nI'll tell you when these are ready.\n{lines}"),
            discord.ui.Separator(),
            # two to a row, which fits a phone
            *(discord.ui.ActionRow(*switches[start:start + 2]) for start in range(0, len(switches), 2)),
            discord.ui.ActionRow(*everything),
            accent_colour=COLORS["brand"]))
        add_footer(self)

    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.user.id == self.user.id:
            return True
        await interaction.response.send_message("Run `/reminders` to manage your own reminders.", ephemeral=True)
        return False

    async def _redraw(self, interaction):
        self.draw()
        await interaction.response.edit_message(view=self)

    def _toggle(self, command):
        async def toggle(interaction):
            current = self.store.is_enabled(self.user.id, command)
            self.store.set_enabled(self.user.id, command, not current)
            await self._redraw(interaction)
        return toggle

    def _set_all(self, enabled):
        async def set_all(interaction):
            self.store.set_all(self.user.id, enabled)
            await self._redraw(interaction)
        return set_all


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
        # Saved even when switched off: the preference is checked when the reminder is due.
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
            if not self.store.is_enabled(user_id, command):
                continue
            try:
                if command in DM_COMMANDS:
                    await self.send_dm(user_id, command, channel_id, message_id)
                else:
                    await self.send_channel(user_id, command, channel_id, message_id)
            except discord.HTTPException as error:
                logger.warning(f"Could not send the {command} reminder to {user_id}: {error}")

    async def send_dm(self, user_id, command, channel_id, message_id):
        user = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
        prefix = self.bot.prefixes.get(None)
        try:
            await user.send(embed=notice(f"Your **{command}** is ready to use again.", "brand", f"\u23F0 {command.title()} is ready",
                                         f"Turn this off with `{prefix}reminders {command} off`."))
        except discord.Forbidden:  # DMs closed: say so where they used the command
            await self.send_channel(user_id, command, channel_id, message_id,
                                    note=" I couldn't DM you, so check your privacy settings.")

    async def send_channel(self, user_id, command, channel_id, message_id, note=""):
        channel = self.bot.get_channel(channel_id) or await self.bot.fetch_channel(channel_id)
        kwargs = {
            "allowed_mentions": discord.AllowedMentions(
                users=[discord.Object(id=user_id)], replied_user=True
            )
        }
        if message_id:
            kwargs["reference"] = discord.MessageReference(
                message_id=message_id, channel_id=channel_id, fail_if_not_exists=False
            )
        # the mention stays outside the embed, or it would not ping
        await channel.send(f"<@{user_id}>", embed=notice(f"Your **{command}** cooldown is over!", "brand", note=note.strip() or None), **kwargs)

    @check_reminders.before_loop
    async def before_check_reminders(self):
        await self.bot.wait_until_ready()

    @commands.hybrid_command(name="reminders", **meta("reminders"))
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
            await ctx.send(view=ReminderView(self.store, ctx.author))
            return

        if state is None:
            if command == "all":
                await ctx.send(view=ReminderView(self.store, ctx.author))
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
