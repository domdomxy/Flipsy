"""!remind: a message to yourself, delivered later, here or by DM."""
import logging
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from core.blacklist import allow_interaction
from core.durations import parse_duration
from core.reminderstore import ReminderStore
from core.ui import notice, reply

from ..catalog import meta

logger = logging.getLogger(__name__)

MAX_WAIT = 365 * 86400
MAX_WAITING = 10  # per person
MAX_TEXT = 500


class DeliveryView(discord.ui.View):
    """Buttons under a new reminder: send it in this channel (the default) or by DM."""

    def __init__(self, store, owner_id, number):
        super().__init__(timeout=600)  # under the 15 minutes a slash reply stays editable
        self.store, self.owner_id, self.number = store, owner_id, number
        self.message = None

    async def interaction_check(self, interaction):
        if not await allow_interaction(interaction):
            return False
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("This reminder isn't yours.", ephemeral=True)
        return False

    async def _set(self, interaction, dm):
        if not self.store.set_dm(self.number, self.owner_id, dm):
            await interaction.response.send_message("That reminder is no longer waiting.", ephemeral=True)
            return
        self.here.style = discord.ButtonStyle.secondary if dm else discord.ButtonStyle.success
        self.by_dm.style = discord.ButtonStyle.success if dm else discord.ButtonStyle.secondary
        await interaction.response.edit_message(view=self)

    @discord.ui.button(label="Send here", style=discord.ButtonStyle.success)
    async def here(self, interaction, button):
        await self._set(interaction, False)

    @discord.ui.button(label="Send in DM", style=discord.ButtonStyle.secondary)
    async def by_dm(self, interaction, button):
        await self._set(interaction, True)

    async def on_timeout(self):
        if self.message:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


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
        view = DeliveryView(self.store, ctx.author.id, number)
        view.message = await ctx.send(
            f"⏰ Reminder was set for <t:{int(due)}:f> (<t:{int(due)}:R>). Number: **#{number}**.\n"
            "Where should I send it?", view=view)

    @remind.command(name="list", **meta("remind list"))
    async def waiting(self, ctx):
        lines = [f"**#{number}** <t:{int(due)}:R> ({'DM' if dm else 'channel'}): {text[:80]}"
                 for number, text, due, dm in self.store.of(ctx.author.id)]
        await reply(ctx, "Your reminders", "\n".join(lines) or "Nothing is waiting.")

    @remind.command(name="cancel", **meta("remind cancel"))
    async def cancel(self, ctx, number: int):
        if 0 < number < 2**63 and self.store.remove(number, ctx.author.id):
            await reply(ctx, "Reminder cancelled", f"Reminder #{number} won't be sent.", "success")
        else:
            await reply(ctx, "Not found", f"You have no reminder #{number}.", "warning")

    async def send(self, user_id, channel_id, text, dm=False, created=None):
        """By DM or in the channel it was set in, using the other if that's no longer possible."""
        # when it was asked for, as small text under the reminder itself
        when = f"\n\n-# Reminder was set <t:{int(created)}:R> (<t:{int(created)}:f>)" if created else ""
        ping, embed = f"<@{user_id}>", notice(text[:4000] + when, "brand", "\u23F0 Reminder")
        only_them = discord.AllowedMentions(everyone=False, roles=False, users=[discord.Object(user_id)])
        channel = self.bot.get_channel(channel_id)
        if channel and not dm:
            try:
                await channel.send(ping, embed=embed, allowed_mentions=only_them)
                return
            except (discord.Forbidden, discord.NotFound):
                pass
        try:
            user = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
            await user.send(embed=embed)
        except discord.Forbidden:
            if not (dm and channel):
                raise
            # They asked for privacy, so hide the text behind a spoiler.
            hidden = notice(f"||{text.replace('|', '')[:4000]}||{when}", "brand", "\u23F0 Reminder", "I couldn't DM you, so it's hidden here.")
            await channel.send(ping, embed=hidden,
                               allowed_mentions=only_them)

    @tasks.loop(seconds=10)
    async def deliver_due(self):
        for number, user_id, channel_id, text, dm, created in self.store.due(time.time()):
            try:
                await self.send(user_id, channel_id, text, bool(dm), created)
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
