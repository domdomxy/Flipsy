"""Commands that act on channels: clear, lock, unlock and cooldown."""
import asyncio
import datetime
import logging
from collections import Counter
from typing import Literal, Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.durations import format_duration, parse_duration
from core.ui import build_embed, reply

from ..catalog import meta
from ..options import duration_suggestions, slowmode_suggestions
from .log_embeds import transcript
from .logs import announce, post_log

logger = logging.getLogger(__name__)

MAX_SLOWMODE = 6 * 3600  # Discord's limit
MAX_LOCK = 28 * 86400  # longest temporary lock or unlock


def require_on(ctx, channel, bot_permission):
    """Check permissions in the targeted channel, which may not be the one typed in."""
    if not channel.permissions_for(ctx.author).manage_channels:
        raise commands.MissingPermissions(["manage_channels"])
    if not getattr(channel.permissions_for(ctx.guild.me), bot_permission):
        raise commands.BotMissingPermissions([bot_permission])


def clear_fields(ctx, deleted):
    """Where, how many, and whose messages were removed."""
    if ctx.interaction is None:  # leave out the command message itself
        deleted = [message for message in deleted if message.id != ctx.message.id]
    authors = Counter(message.author.id for message in deleted).most_common(5)
    return [("Channel", ctx.channel.mention), ("Messages", len(deleted)),
            ("From", "\n".join(f"<@{author}> × {count}" for author, count in authors))]


def role_name(role):
    return "everyone" if role.is_default() else role.mention


def require_role(ctx, role):
    """Nobody may restrict a role at or above their own highest one."""
    if role and not role.is_default() and ctx.author != ctx.guild.owner and role >= ctx.author.top_role:
        raise commands.MissingPermissions(["a role higher than the one you picked"])


class Channels(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        # Temporary lock/unlock timers, and the permission to restore afterwards.
        self.restore_tasks = {}
        self.original_permissions = {}

    def cog_unload(self):
        for task in self.restore_tasks.values():
            task.cancel()

    # ---- Permission handling

    def cancel_timer(self, key):
        task = self.restore_tasks.pop(key, None)
        if task:
            task.cancel()

    async def set_send_permission(self, channel, role, allowed, reason):
        """Set whether a role can send messages (None removes the override)."""
        overwrite = channel.overwrites_for(role)
        overwrite.send_messages = allowed
        await channel.set_permissions(role, overwrite=overwrite, reason=reason)

    async def change_temporarily(self, channel, role, allowed, seconds):
        key = (channel.id, role.id)
        current = channel.overwrites_for(role).send_messages
        # Keep the value from before the first temporary change if timers overlap.
        original = self.original_permissions.setdefault(key, current)
        await self.set_send_permission(channel, role, allowed, "Temporary channel permission change")
        self.cancel_timer(key)
        self.restore_tasks[key] = asyncio.create_task(self.restore_later(channel, role, seconds, original))

    async def restore_later(self, channel, role, seconds, original):
        key = (channel.id, role.id)
        await asyncio.sleep(seconds)
        try:
            await self.set_send_permission(channel, role, original, "Temporary channel permission expired")
            state = "locked" if original is False else "unlocked"
            await channel.send(embed=build_embed(
                self.bot, channel.guild, "Temporary channel change expired",
                f"{channel.mention} has been **{state}** again for {role_name(role)}.",
            ))
            await post_log(self.bot, channel.guild, "lock" if original is False else "unlock",
                           f"Channel {state} again", skip_channel_id=channel.id,
                           moderator="Automatic", fields=[("Channel", channel.mention), ("Role", role_name(role))])
        except discord.HTTPException as error:
            logger.warning(f"Could not restore permissions in {channel.id}: {error}")
        finally:
            if self.restore_tasks.get(key) is asyncio.current_task():
                del self.restore_tasks[key]
                self.original_permissions.pop(key, None)

    def already(self, channel, role, locking, temporary):
        """Whether the channel is in the requested state, with no timer that would change it."""
        if (channel.id, role.id) in self.restore_tasks:  # the command replaces the pending timer
            return False
        current = channel.overwrites_for(role).send_messages
        if locking:
            return current is False
        if temporary:  # a temporary unlock explicitly allows messages
            return current is True or (current is None and channel.guild.default_role.permissions.send_messages)
        return current is not False

    async def apply_lock(self, ctx, channel, role, duration, locking):
        """Shared logic of lock and unlock."""
        channel = channel or ctx.channel
        verb = "lock" if locking else "unlock"
        role = role or ctx.guild.default_role
        who = role_name(role)
        allowed = False if locking else None
        if not isinstance(channel, discord.TextChannel):
            await reply(ctx, "Text channels only",
                        f"Pick a text channel to {verb}. Threads can't be {verb}ed this way.", "warning")
            return
        # Editing a channel's permission overrides needs Manage Roles, not Manage Channels.
        require_on(ctx, channel, "manage_roles")
        require_role(ctx, role)

        if self.already(channel, role, locking, temporary=bool(duration)):
            await reply(ctx, f"Already {verb}ed", f"{channel.mention} is already {verb}ed for {who}.", "warning")
            return

        if duration:
            seconds = parse_duration(duration)
            if seconds is None or seconds > MAX_LOCK:
                await reply(
                    ctx, "Invalid duration",
                    "Use a duration such as `30s`, `10m`, `1h30m` or `1d`, up to 28 days.\n"
                    f"Example: `{self.bot.prefixes.get(ctx.guild)}{verb} #general 5m`",
                    "warning",
                )
                return
            # A temporary unlock explicitly allows messages until it expires.
            await self.change_temporarily(channel, role, False if locking else True, seconds)
            ends = discord.utils.utcnow() + datetime.timedelta(seconds=seconds)
            await announce(
                ctx, f"Channel {verb}ed temporarily",
                f"{channel.mention} has been {verb}ed for {who} for {format_duration(seconds)}.",
                fields=[("Channel", channel.mention), ("Role", who), ("Duration", format_duration(seconds)),
                        ("Ends", discord.utils.format_dt(ends, "R"))],
            )
            return

        self.cancel_timer((channel.id, role.id))
        self.original_permissions.pop((channel.id, role.id), None)
        await self.set_send_permission(channel, role, allowed, f"Channel {verb}ed by {ctx.author}")
        await announce(ctx, f"Channel {verb}ed", f"{channel.mention} has been {verb}ed for {who}.",
                       fields=[("Channel", channel.mention), ("Role", who)])

    # ---- Commands

    @commands.hybrid_command(**meta("clear"))
    @app_commands.default_permissions(manage_messages=True)
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    @app_commands.describe(amount="Number of messages to delete (1-100)")
    async def clear(self, ctx, amount: int):
        if not 1 <= amount <= 100:
            await reply(
                ctx, "Invalid message amount",
                f"Choose a number between **1 and 100**.\nExample: `{self.bot.prefixes.get(ctx.guild)}clear 25`",
                "warning",
            )
            return

        # Purging can take longer than the 3 seconds Discord gives slash commands.
        await ctx.defer(ephemeral=True)
        # A prefix command adds its own message to the channel; a slash command does not.
        own_message = 0 if ctx.interaction else 1
        # Pinned messages are usually important, so a bulk delete leaves them.
        deleted = await ctx.channel.purge(limit=amount + own_message,
                                          check=lambda message: not message.pinned)
        if len(deleted) <= own_message:
            await reply(ctx, "Nothing to delete", "There are no unpinned messages to delete here.",
                        "warning", delete_after=6)
            return
        await announce(
            ctx, "Messages cleared",
            f"Successfully deleted **{max(0, len(deleted) - own_message)} message(s)** from {ctx.channel.mention}.",
            fields=clear_fields(ctx, deleted), delete_after=6,
            # The command itself isn't one of the cleared messages.
            extra_embeds=transcript([m for m in deleted if ctx.interaction or m.id != ctx.message.id]))

    @commands.hybrid_command(**meta("lock"))
    @app_commands.default_permissions(manage_channels=True)
    @commands.guild_only()
    @app_commands.describe(channel="Channel to lock (defaults to this one)", role="Who to lock it for (default: everyone)",
                           duration="Optional: how long, e.g. 10m or 2h")
    async def lock(self, ctx, channel: Optional[discord.TextChannel] = None,
                     role: Optional[discord.Role] = None, duration: str = None):
        await self.apply_lock(ctx, channel, role, duration, locking=True)

    @commands.hybrid_command(**meta("unlock"))
    @app_commands.default_permissions(manage_channels=True)
    @commands.guild_only()
    @app_commands.describe(channel="Channel to unlock (defaults to this one)", role="Who to unlock it for (default: everyone)",
                           duration="Optional: how long, e.g. 10m or 2h")
    async def unlock(self, ctx, channel: Optional[discord.TextChannel] = None,
                     role: Optional[discord.Role] = None, duration: str = None):
        await self.apply_lock(ctx, channel, role, duration, locking=False)

    @lock.autocomplete("duration")
    @unlock.autocomplete("duration")
    async def lock_duration_autocomplete(self, interaction, current: str):
        return await duration_suggestions(interaction, current)

    @commands.hybrid_command(**meta("cooldown"))
    @app_commands.default_permissions(manage_channels=True)
    @commands.guild_only()
    @app_commands.describe(action="What to do with slowmode", channel="Channel to edit (defaults to this one)", role="Role for bypass, or to remove its bypass",
                           duration="Slowmode duration for set, such as 30s or 5m")
    async def cooldown(self, ctx, action: Optional[Literal["status", "set", "bypass", "reset"]] = "status",
                       channel: Optional[discord.TextChannel] = None,
                       role: Optional[discord.Role] = None, duration: str = None):
        channel = channel or ctx.channel
        require_on(ctx, channel, "manage_channels")
        seconds = parse_duration(duration) if duration else None
        if role and not role.is_default() and action in ("bypass", "reset") and duration is None:
            require_role(ctx, role)
            await self.role_bypass(ctx, channel, role, allow=action == "bypass")
            return
        if role or action == "bypass":  # a role only goes with bypass or reset
            await self.cooldown_usage(ctx)
            return

        if action == "status" and duration is None:
            delay = channel.slowmode_delay
            current = format_duration(delay) if delay else "Disabled"
            skipping = [target.mention for target, overwrite in channel.overwrites.items()
                        if isinstance(target, discord.Role) and overwrite.bypass_slowmode]
            bypass = f"\n**Bypass in this channel:** {', '.join(skipping)}" if skipping else ""
            await reply(ctx, "Slowmode status",
                        f"**Channel:** {channel.mention}\n**Slowmode:** {current}{bypass}")
        elif action == "reset" and duration is None:
            if not channel.slowmode_delay:
                await reply(ctx, "Already disabled",
                            f"Slowmode is already disabled in {channel.mention}.", "warning")
                return
            was = format_duration(channel.slowmode_delay)
            await channel.edit(slowmode_delay=0)
            await announce(ctx, "Slowmode disabled", f"Slowmode has been disabled in {channel.mention}.",
                           fields=[("Channel", channel.mention), ("Was", was)])
        elif action == "set" and seconds and seconds <= MAX_SLOWMODE:
            if channel.slowmode_delay == seconds:
                await reply(ctx, "Already set", f"Slowmode in {channel.mention} is already "
                            f"{format_duration(seconds)}.", "warning")
                return
            was = format_duration(channel.slowmode_delay) if channel.slowmode_delay else "Off"
            await channel.edit(slowmode_delay=seconds)
            await announce(ctx, "Slowmode updated",
                        f"**Channel:** {channel.mention}\n**New slowmode:** {format_duration(seconds)}",
                           fields=[("Channel", channel.mention), ("Before", was),
                                   ("After", format_duration(seconds))])
        else:
            await self.cooldown_usage(ctx)

    async def cooldown_usage(self, ctx):
        prefix = self.bot.prefixes.get(ctx.guild)
        await reply(
            ctx, "Incorrect command usage",
            f"**Check slowmode:** `{prefix}cooldown [#channel]`\n"
            f"**Set slowmode:** `{prefix}cooldown set [#channel] 30s` (1 second to 6 hours)\n"
            f"**Let a role skip it:** `{prefix}cooldown bypass [#channel] @role`\n"
            f"**Turn slowmode off:** `{prefix}cooldown reset [#channel]`\n"
            f"**Remove a role's bypass:** `{prefix}cooldown reset [#channel] @role`",
            "warning",
        )

    async def role_bypass(self, ctx, channel, role, allow):
        """Discord's own Bypass Slowmode permission, set for one role in one channel."""
        # Discord only lets the bot hand out a permission that it holds itself.
        mine = channel.permissions_for(ctx.guild.me)
        missing = [name for name in ("manage_roles", "bypass_slowmode") if not getattr(mine, name)]
        if missing:
            raise commands.BotMissingPermissions(missing)
        overwrite = channel.overwrites_for(role)
        if allow == bool(overwrite.bypass_slowmode):
            text = "already skips" if allow else "has no bypass for"
            await reply(ctx, "Nothing to change", f"{role.mention} {text} slowmode in {channel.mention}.", "warning")
            return
        overwrite.bypass_slowmode = True if allow else None
        await channel.set_permissions(role, overwrite=None if overwrite.is_empty() else overwrite,
                                      reason=f"Slowmode bypass changed by {ctx.author}")
        if allow:
            title, text = "Slowmode bypass added", f"{role.mention} now skips slowmode in {channel.mention}."
        else:
            title, text = "Slowmode bypass removed", f"{role.mention} no longer has a bypass in {channel.mention}."
            if role.permissions.bypass_slowmode:
                text += "\nIt still skips slowmode because the role has Bypass Slowmode for the whole server."
        await announce(ctx, title, text, fields=[("Channel", channel.mention), ("Role", role.mention)])

    @cooldown.autocomplete("duration")
    async def cooldown_duration_autocomplete(self, interaction, current: str):
        return await slowmode_suggestions(interaction, current)


async def setup(bot):
    await bot.add_cog(Channels(bot))
