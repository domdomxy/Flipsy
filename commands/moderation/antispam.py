"""Anti-spam: delete floods, repeats and mass mentions, and time out the sender."""
import datetime
import logging
import time
from collections import defaultdict, deque
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.durations import format_duration, parse_duration
from core.spamstore import SpamStore
from core.ui import notice, reply

from ..catalog import meta
from .log_embeds import spam_log
from .logs import announce, post_log

logger = logging.getLogger(__name__)

REPEATS = 4            # the same message this many times...
REPEAT_WINDOW = 30     # ...within this many seconds
MAX_MENTIONS = 6       # different people and roles in one message
MAX_TIMEOUT = 28 * 86400  # Discord's limit
GRACE = 10             # messages still arriving after a timeout are just deleted


class SpamTracker:
    """Remembers each member's recent messages and says when they are spamming."""

    def __init__(self):
        self.history = defaultdict(deque)  # (guild, user) -> (time, text, message)
        self.swept = 0

    def add(self, key, message, settings, now):
        """(reason, messages to delete), or None."""
        keep = max(settings["seconds"], REPEAT_WINDOW)
        self.sweep(now)
        mentions = len(set(message.raw_mentions)) + len(set(message.raw_role_mentions))
        text = " ".join(message.content.lower().split())  # empty for files and stickers
        history = self.history[key]
        history.append((now, text, message))
        while history and now - history[0][0] > keep:
            history.popleft()

        recent = [m for t, _, m in history if now - t <= settings["seconds"]]
        repeats = [m for t, old, m in history if text and old == text and now - t <= REPEAT_WINDOW]
        if mentions >= MAX_MENTIONS:
            found = "Mass mentions", [message]
        elif len(recent) >= settings["messages"]:
            found = "Sending messages too fast", recent
        elif len(repeats) >= REPEATS:
            found = "Repeating the same message", repeats
        else:
            return None
        del self.history[key]
        return found

    def sweep(self, now):
        """Drop quiet members so memory doesn't grow forever."""
        if now - self.swept < 300:
            return
        self.swept = now
        for key in [k for k, h in self.history.items() if not h or now - h[-1][0] > 120]:
            del self.history[key]


async def delete(messages):
    by_channel = defaultdict(list)
    for message in messages:
        by_channel[message.channel].append(message)
    for channel, batch in by_channel.items():
        try:
            await channel.delete_messages(batch[-100:])
        except discord.HTTPException as error:
            logger.warning(f"Anti-spam could not delete messages in {channel.id}: {error}")


class AntiSpam(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = SpamStore()
        self.tracker = SpamTracker()
        self.punished = {}  # (guild, user) -> when the grace period ends

    def ignored(self, message, settings):
        channel = message.channel
        return (message.author.guild_permissions.manage_messages
                or channel.id in settings["channels"]
                or getattr(channel, "parent_id", None) in settings["channels"]  # threads
                or any(role.id in settings["roles"] for role in message.author.roles))

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.guild is None or message.author.bot or not isinstance(message.author, discord.Member):
            return
        settings = self.store.settings(message.guild.id)
        if not settings["enabled"] or self.ignored(message, settings):
            return
        key = (message.guild.id, message.author.id)
        now = time.monotonic()
        if now < self.punished.get(key, 0):
            await delete([message])
            return
        found = self.tracker.add(key, message, settings, now)
        if found is None:
            return
        reason, messages = found
        self.punished[key] = now + GRACE  # set before awaiting, so a burst is punished once
        await self.punish(message, reason, messages, settings["timeout"])

    async def punish(self, message, reason, messages, seconds):
        member = message.author
        try:
            await member.timeout(datetime.timedelta(seconds=seconds), reason=f"Anti-spam: {reason}")
            timed_out = True
        except discord.HTTPException as error:
            logger.warning(f"Anti-spam could not time out {member.id}: {error}")
            timed_out = False
        await delete(messages)
        try:
            await message.channel.send(
                member.mention, embed=notice(f"Please don't spam. Reason: {reason.lower()}.", "warning"), delete_after=8,
                allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=[member]))
        except discord.HTTPException as error:
            logger.warning(f"Anti-spam could not post a warning: {error}")
        await self.log(message, member, reason, len(messages), seconds if timed_out else None)

    async def log(self, message, member, reason, count, seconds):
        """Staff get the details; public channels only hear about a timeout that happened."""
        span = format_duration(seconds) if seconds else None
        action = (f"was timed out for **{span}**" if span else
                  "had messages deleted, but I couldn't time them out")
        await post_log(self.bot, message.guild, "antispam", "Spam stopped", embed=spam_log(
            member, "Spam stopped", action, reason,
            extra=f"{count} message{'' if count == 1 else 's'} caught in {message.channel.mention}"))
        if span:
            # If spam entries are switched off, "all" channels still need to hear of the timeout.
            modlog = self.bot.get_cog("ModLog")
            detailed = modlog and "antispam" not in modlog.store.disabled_logs(message.guild.id)
            await post_log(self.bot, message.guild, "timeout", "Member timed out", public_only=detailed,
                           target=member,  # tags them above the public entry
                           embed=spam_log(member, "Member timed out", action, "Spamming"))

    # ---- Commands

    async def show(self, ctx):
        s = self.store.settings(ctx.guild.id)
        ignored = [f"<#{c}>" for c in s["channels"]] + [f"<@&{r}>" for r in s["roles"]]
        await reply(ctx, "Anti-spam", "\n".join((
            f"**Status:** {'on' if s['enabled'] else 'off'}",
            f"**Flood:** {s['messages']} messages in {s['seconds']}s",
            f"**Repeats:** the same message {REPEATS} times in {REPEAT_WINDOW}s",
            f"**Mentions:** {MAX_MENTIONS} or more in one message",
            f"**Timeout:** {format_duration(s['timeout'])}",
            f"**Ignored:** {', '.join(ignored[:30]) or 'Nothing (staff are always ignored)'}",
        )))

    @commands.hybrid_group(fallback="status", invoke_without_command=True, **meta("antispam"))
    @app_commands.default_permissions(manage_guild=True)
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def antispam(self, ctx):
        await self.show(ctx)

    @antispam.command(name="on", **meta("antispam on"))
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    @commands.bot_has_guild_permissions(manage_messages=True, moderate_members=True)
    async def antispam_on(self, ctx):
        self.store.update(ctx.guild.id, enabled=True)
        await announce(ctx, "Anti-spam enabled", "Spam will now be deleted and the sender timed out.")

    @antispam.command(name="off", **meta("antispam off"))
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def antispam_off(self, ctx):
        if not self.store.settings(ctx.guild.id)["enabled"]:
            await reply(ctx, "Already off", "Anti-spam is already off.", "warning")
            return
        self.store.update(ctx.guild.id, enabled=False)
        await announce(ctx, "Anti-spam disabled", "Anti-spam is now off.")

    @antispam.command(name="limit", **meta("antispam limit"))
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    @app_commands.describe(messages="Messages allowed before it counts as spam (3 to 20)",
                           seconds="Time window in seconds (2 to 60)")
    async def antispam_limit(self, ctx, messages: int, seconds: int):
        if not (3 <= messages <= 20 and 2 <= seconds <= 60):
            await reply(ctx, "Invalid limit", "Use 3 to 20 messages in 2 to 60 seconds.", "warning")
            return
        self.store.update(ctx.guild.id, messages=messages, seconds=seconds)
        await announce(ctx, "Anti-spam limit changed", f"The limit is now {messages} messages in {seconds}s.")

    @antispam.command(name="timeout", **meta("antispam timeout"))
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    @app_commands.describe(duration="How long spammers are timed out, such as 30s, 5m or 1h")
    async def antispam_timeout(self, ctx, duration: str):
        seconds = parse_duration(duration)
        if seconds is None or seconds > MAX_TIMEOUT:
            await reply(ctx, "Invalid duration", "Use a duration such as `30s`, `5m` or `1h`, up to 28 days.",
                        "warning")
            return
        self.store.update(ctx.guild.id, timeout=seconds)
        await announce(ctx, "Anti-spam timeout changed",
                       f"Spammers are now timed out for {format_duration(seconds)}.")

    @antispam.command(name="ignore", **meta("antispam ignore"))
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    @app_commands.describe(channel="Channel to ignore or watch again", role="Role to ignore or watch again")
    async def antispam_ignore(self, ctx, channel: Optional[discord.TextChannel] = None,
                              role: Optional[discord.Role] = None):
        if channel is None and role is None:
            await reply(ctx, "Nothing chosen", "Give a text channel or a role.", "warning")
            return
        settings = self.store.settings(ctx.guild.id)
        changes, done = {}, []
        for key, item in (("channels", channel), ("roles", role)):
            if item is None:
                continue
            ids = set(settings[key]) ^ {item.id}  # add it, or remove it if already there
            changes[key] = sorted(ids)
            done.append(f"{item.mention} is now {'ignored' if item.id in ids else 'watched'}")
        self.store.update(ctx.guild.id, **changes)
        await announce(ctx, "Anti-spam exceptions changed", f"{' and '.join(done)}.")


async def setup(bot):
    await bot.add_cog(AntiSpam(bot))
