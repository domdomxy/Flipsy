"""Anti-raid (kick very new accounts) and server-wide lockdown."""
import asyncio
import datetime
import logging
from collections import defaultdict

import discord
from discord import app_commands
from discord.ext import commands

from core.durations import format_duration, parse_duration
from core.raidstore import RaidStore
from core.ui import make_embed, reply

from ..catalog import meta
from .lockdown import is_ignored, is_public, plan_lock, plan_unlock
from .logs import announce, post_log

logger = logging.getLogger(__name__)

DEFAULT_AGE = "7d"
MAX_AGE = 365 * 86400


class Raid(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = RaidStore()
        self.locks = defaultdict(asyncio.Lock)  # one lockdown change per server at a time

    # ---- Anti-raid

    @commands.Cog.listener()
    async def on_member_join(self, member):
        min_age = self.store.min_age(member.guild.id)
        if min_age is None or member.bot:  # bots are added by an administrator
            return
        if discord.utils.utcnow() - member.created_at >= datetime.timedelta(seconds=min_age):
            return
        reason = f"Anti-raid: account younger than {format_duration(min_age)}"
        try:
            message = await member.send(
                f"You were kicked from **{discord.utils.escape_markdown(member.guild.name)}** because your "
                f"account is too new. You can join once it is {format_duration(min_age)} old.")
        except discord.HTTPException:
            message = None
        try:
            await member.kick(reason=reason)
        except discord.HTTPException as error:
            logger.warning(f"Anti-raid could not kick {member.id} in {member.guild.id}: {error}")
            if message:  # it didn't happen, so take the notice back
                await message.delete()
            return
        await post_log(self.bot, member.guild, "kick", "Member kicked", target=member, reason=reason)

    async def show_antiraid(self, ctx):
        min_age = self.store.min_age(ctx.guild.id)
        text = "Anti-raid is **off**." if min_age is None else (
            f"Anti-raid is **on**: accounts younger than {format_duration(min_age)} are kicked when they join.")
        await reply(ctx, "Anti-raid", text)

    @commands.hybrid_group(fallback="status", invoke_without_command=True, **meta("antiraid"))
    @app_commands.default_permissions(manage_guild=True)
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def antiraid(self, ctx):
        await self.show_antiraid(ctx)

    @antiraid.command(name="on", **meta("antiraid on"))
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    @commands.bot_has_guild_permissions(kick_members=True)
    @app_commands.describe(age="Minimum account age, such as 12h, 7d or 30d")
    async def antiraid_on(self, ctx, age: str = DEFAULT_AGE):
        seconds = parse_duration(age)
        if seconds is None or seconds > MAX_AGE:
            await reply(ctx, "Invalid age", "Use an age such as `12h`, `7d` or `30d`, up to 365 days.", "warning")
            return
        self.store.set_min_age(ctx.guild.id, seconds)
        await announce(ctx, "Anti-raid enabled",
                       f"Accounts younger than {format_duration(seconds)} will be kicked when they join.",
                       fields=[("Minimum account age", format_duration(seconds))])

    @antiraid.command(name="off", **meta("antiraid off"))
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def antiraid_off(self, ctx):
        if self.store.min_age(ctx.guild.id) is None:
            await reply(ctx, "Already off", "Anti-raid is already off.", "warning")
            return
        self.store.set_min_age(ctx.guild.id, None)
        await announce(ctx, "Anti-raid disabled", "Anti-raid is now off.")

    # ---- Lockdown

    async def lock_channel(self, channel, by):
        """True if locked, False if Discord refused, None if there was nothing to change."""
        overwrites, changes = plan_lock(channel)
        if not changes:
            return None
        # Save first: if the bot stops halfway, "lockdown end" still knows what to undo.
        self.store.save_channel(channel.guild.id, channel.id, changes)
        try:
            await channel.edit(overwrites=overwrites, reason=f"Lockdown by {by}")
        except discord.HTTPException as error:
            self.store.forget_channel(channel.guild.id, channel.id)
            logger.warning(f"Lockdown failed in {channel.id}: {error}")
            return False
        return True

    async def unlock_channel(self, channel, changes, by):
        """False if Discord refused; the record is then kept so it can be retried."""
        try:
            await channel.edit(overwrites=plan_unlock(channel, changes), reason=f"Lockdown ended by {by}")
        except discord.HTTPException as error:
            logger.warning(f"Could not unlock {channel.id}: {error}")
            return False
        self.store.forget_channel(channel.guild.id, channel.id)
        return True

    @commands.hybrid_group(fallback="start", invoke_without_command=True, **meta("lockdown"))
    @app_commands.default_permissions(administrator=True)
    @commands.guild_only()
    @commands.has_guild_permissions(administrator=True)
    @commands.bot_has_guild_permissions(manage_roles=True)
    @app_commands.describe(reason="Why the server is being locked")
    async def lockdown(self, ctx, *, reason: str = None):
        async with self.locks[ctx.guild.id]:
            if self.store.locked_channels(ctx.guild.id):
                await reply(ctx, "Already locked", f"The server is already locked down. Use "
                            f"`{self.bot.prefixes.get(ctx.guild)}lockdown end`.", "warning")
                return
            await ctx.defer()
            locked, failed = 0, 0
            ignored = self.store.ignored_channels(ctx.guild.id)
            for channel in ctx.guild.channels:
                if (isinstance(channel, discord.CategoryChannel) or is_ignored(channel, ignored)
                        or not is_public(channel)):
                    continue
                result = await self.lock_channel(channel, ctx.author)
                locked += result is True
                failed += result is False
        note = f" I couldn't lock {failed}; check my permissions." if failed else ""
        if not locked:
            await reply(ctx, "Nothing locked", f"No channels were locked.{note}", "warning")
            return
        await announce(ctx, "Server locked down", f"The server is locked down ({locked} channels).{note}",
                       reason=reason, fields=[("Channels", locked)])

    @lockdown.command(name="end", **meta("lockdown end"))
    @commands.guild_only()
    @commands.has_guild_permissions(administrator=True)
    @commands.bot_has_guild_permissions(manage_roles=True)
    async def lockdown_end(self, ctx):
        async with self.locks[ctx.guild.id]:
            saved = self.store.locked_channels(ctx.guild.id)
            if not saved:
                await reply(ctx, "Not locked", "The server isn't locked down.", "warning")
                return
            await ctx.defer()
            restored, failed = 0, 0
            for channel_id, changes in saved.items():
                channel = ctx.guild.get_channel(channel_id)
                if channel is None:  # deleted during the lockdown
                    self.store.forget_channel(ctx.guild.id, channel_id)
                    continue
                if await self.unlock_channel(channel, changes, ctx.author):
                    restored += 1
                else:
                    failed += 1
        note = f" {failed} failed; fix my permissions and run it again." if failed else ""
        await announce(ctx, "Lockdown ended", f"The lockdown is over ({restored} channels restored).{note}",
                       fields=[("Channels", restored)])

    @lockdown.command(name="ignore", ignore_extra=False, **meta("lockdown ignore"))
    @commands.guild_only()
    @commands.has_guild_permissions(administrator=True)
    @commands.bot_has_guild_permissions(manage_roles=True)
    @app_commands.describe(channels="Channels or categories to leave unlocked, or to lock again")
    async def lockdown_ignore(self, ctx, channels: commands.Greedy[discord.abc.GuildChannel] = None):
        if not channels:
            listed = [found.mention for found in map(ctx.guild.get_channel, self.store.ignored_channels(ctx.guild.id))
                      if found]
            await ctx.send(embed=make_embed(
                ctx, "Lockdown exceptions",
                "**Left unlocked**\n" + "\n".join(listed) if listed else "No channels are ignored.", "brand"))
            return
        async with self.locks[ctx.guild.id]:
            await ctx.defer()
            active = self.store.locked_channels(ctx.guild.id)
            added, removed, failed = [], [], 0
            for channel in dict.fromkeys(channels):  # naming one twice mustn't undo it
                (added if self.store.toggle_ignored(ctx.guild.id, channel.id) else removed).append(channel)
            if active:  # apply it to the lockdown that is running
                ignored = self.store.ignored_channels(ctx.guild.id)
                targets = {}
                for channel in (*added, *removed):
                    inside = channel.channels if isinstance(channel, discord.CategoryChannel) else [channel]
                    targets.update((target.id, target) for target in inside)
                for target in targets.values():
                    if is_ignored(target, ignored):
                        if target.id in active:
                            failed += not await self.unlock_channel(target, active[target.id], ctx.author)
                    elif target.id not in active and is_public(target):
                        failed += await self.lock_channel(target, ctx.author) is False
        sections = [f"**{heading}**\n" + "\n".join(channel.mention for channel in group)
                    for heading, group in (("Stay unlocked in lockdowns", added),
                                           ("Locked by lockdowns again", removed)) if group]
        if failed:
            sections.append(f"I couldn't update {failed}; check my permissions.")
        # Sent here rather than through announce, which puts short answers in plain text.
        await ctx.send(embed=make_embed(ctx, "Lockdown exceptions changed", "\n\n".join(sections), "success"))
        await post_log(self.bot, ctx.guild, "lockdown", "Lockdown exceptions changed", moderator=ctx.author,
                       skip_channel_id=None if ctx.interaction else ctx.channel.id,
                       fields=[(heading, ", ".join(channel.mention for channel in group))
                               for heading, group in (("Ignored", added), ("No longer ignored", removed)) if group])


async def setup(bot):
    await bot.add_cog(Raid(bot))
