"""!remind: a message to yourself, delivered later."""
import logging
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from core.durations import format_duration, parse_duration
from core.reminderstore import ReminderStore
from core.ui import reply

from ..catalog import meta

logger = logging.getLogger(__name__)

MAX_WAIT = 365 * 86400
MAX_WAITING = 10  # per person
MAX_TEXT = 500


class Remind(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = ReminderStore()

    async def cog_load(self):
        self.deliver_due.start()

    async def cog_unload(self):
        self.deliver_due.cancel()

    @commands.hybrid_group(fallback="me", invoke_without_command=True, **meta("remind"))
    @app_commands.describe(duration="How long from now, e.g. 10m, 2h or 3d", text="What to remind you of")
    async def remind(self, ctx, duration: str, *, text: str):
        seconds = parse_duration(duration)
        if seconds is None or seconds > MAX_WAIT:
            await reply(ctx, "Invalid duration", "Use a duration such as `10m`, `2h` or `3d`, up to 365 days.",
                        "warning")
            return
        if len(self.store.of(ctx.author.id)) >= MAX_WAITING:
            await reply(ctx, "Too many reminders", f"You can have {MAX_WAITING} waiting. Cancel one first.",
                        "warning")
            return
        due = time.time() + seconds
        number = self.store.add(ctx.author.id, ctx.channel.id, text[:MAX_TEXT], due)
        await reply(ctx, "Reminder set",
                    f"I'll remind you in {format_duration(seconds)} (<t:{int(due)}:f>). Number: **#{number}**.",
                    "success")

    @remind.command(name="list", **meta("remind list"))
    async def waiting(self, ctx):
        lines = [f"**#{number}** <t:{int(due)}:R>: {text[:80]}" for number, text, due in self.store.of(ctx.author.id)]
        await reply(ctx, "Your reminders", "\n".join(lines) or "Nothing is waiting.")

    @remind.command(name="cancel", **meta("remind cancel"))
    async def cancel(self, ctx, number: int):
        if 0 < number < 2**63 and self.store.remove(number, ctx.author.id):
            await reply(ctx, "Reminder cancelled", f"Reminder #{number} won't be sent.", "success")
        else:
            await reply(ctx, "Not found", f"You have no reminder #{number}.", "warning")

    async def send(self, user_id, channel_id, text):
        """In the channel it was set in, or by DM if that's no longer possible."""
        message = f"<@{user_id}> \u23F0 Reminder: {text}"
        only_them = discord.AllowedMentions(everyone=False, roles=False, users=[discord.Object(user_id)])
        channel = self.bot.get_channel(channel_id)
        if channel:
            try:
                await channel.send(message, allowed_mentions=only_them)
                return
            except (discord.Forbidden, discord.NotFound):
                pass
        user = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
        await user.send(message, allowed_mentions=only_them)

    @tasks.loop(seconds=10)
    async def deliver_due(self):
        for number, user_id, channel_id, text in self.store.due(time.time()):
            try:
                await self.send(user_id, channel_id, text)
            except (discord.Forbidden, discord.NotFound):
                pass  # nowhere left to send it
            except discord.HTTPException as error:  # keep it and try again
                logger.warning(f"Could not send reminder {number}: {error}")
                continue
            self.store.remove(number)

    @deliver_due.before_loop
    async def before_deliver(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(Remind(bot))
