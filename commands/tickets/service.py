"""What can be done with a ticket. Commands and buttons both come through here.

Each action returns the text to show the person who asked. A refused action raises TicketError.
"""
import asyncio
import io
import logging
import re
from collections import defaultdict

import discord

from core.ui import build_embed, notice

from .message import ticket_embed

logger = logging.getLogger(__name__)

ACCESS = dict(view_channel=True, send_messages=True, read_message_history=True,
              attach_files=True, embed_links=True)


class TicketError(Exception):
    pass


class TicketService:
    def __init__(self, bot, store):
        self.bot = bot
        self.store = store
        self.locks = defaultdict(asyncio.Lock)  # stops a double click opening two tickets
        self.controls = self.closed_controls = None  # button views, set by the cog

    # ---- Checks

    def is_staff(self, member):
        if member.guild_permissions.manage_guild:
            return True
        settings = self.store.settings(member.guild.id)
        return bool(settings) and any(role.id == settings["staff_role_id"] for role in member.roles)

    def _ticket(self, channel):
        ticket = self.store.get(channel.id)
        if ticket is None:
            raise TicketError("This only works inside a ticket channel.")
        return ticket

    def _require_staff(self, member):
        if not self.is_staff(member):
            raise TicketError("Only ticket staff can do that.")

    async def _post(self, channel, title, description, view=None):
        embed = build_embed(self.bot, channel.guild, title, description, "brand")
        extra = {"view": view} if view else {}
        await channel.send(embed=embed, **extra)

    # ---- Actions

    async def open(self, member, subject, details=""):
        guild = member.guild
        async with self.locks[(guild.id, member.id)]:
            settings = self.store.settings(guild.id)
            category = settings and guild.get_channel(settings["category_id"] or 0)
            role = settings and guild.get_role(settings["staff_role_id"] or 0)
            if category is None or role is None:
                raise TicketError("Tickets aren't available right now. Please ask an administrator to turn them on from the website.")

            existing = self.store.open_ticket(guild.id, member.id)
            if existing:
                if guild.get_channel(existing["channel_id"]):
                    raise TicketError(f"You already have an open ticket. Continue in <#{existing['channel_id']}>.")
                self.store.remove(existing["channel_id"])  # deleted while the bot was offline

            if len(category.channels) >= 50:  # Discord's limit per category
                raise TicketError("We can't open a new ticket because the queue is full. Please let the staff know.")
            number = self.store.next_number(guild.id)
            name = re.sub(r"[^a-z0-9]+", "-", member.name.lower()).strip("-")
            channel = await category.create_text_channel(
                f"ticket-{number:04d}-{name}".rstrip("-")[:100],
                overwrites={
                    guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    member: discord.PermissionOverwrite(**ACCESS),
                    role: discord.PermissionOverwrite(**ACCESS),
                    guild.me: discord.PermissionOverwrite(**ACCESS),
                },
                reason=f"Ticket opened by {member}")
            subject = subject.strip()[:200] or "No subject"
            self.store.add(channel.id, guild.id, number, member.id, subject)

        details = details.strip()[:1000]
        embed = ticket_embed(self.bot, guild, self.store, member, number, subject, details, channel, role)
        # Only the opener and the staff role are pinged, never anything typed in the subject.
        await channel.send(f"{member.mention} {role.mention}", embed=embed, view=self.controls,
                           allowed_mentions=discord.AllowedMentions(users=[member], roles=[role]))
        return f"Your ticket is open: {channel.mention}. Our staff will reply there."

    async def claim(self, channel, member):
        ticket = self._ticket(channel)
        self._require_staff(member)
        if ticket["closed"]:
            raise TicketError("This ticket is closed. Reopen it first.")
        if ticket["claimer_id"] == member.id:
            raise TicketError("You're already handling this ticket.")
        claimer = ticket["claimer_id"] and channel.guild.get_member(ticket["claimer_id"])
        if claimer and self.is_staff(claimer) and not member.guild_permissions.manage_guild:
            raise TicketError(f"{claimer.mention} is already handling this ticket.")
        self.store.claim(channel.id, member.id)
        await self._post(channel, "Ticket claimed", f"{member.mention} will be helping you from here.")
        return "You're now handling this ticket."

    async def unclaim(self, channel, member):
        ticket = self._ticket(channel)
        self._require_staff(member)
        if not ticket["claimer_id"]:
            raise TicketError("Nobody is handling this ticket yet.")
        if ticket["claimer_id"] != member.id and not member.guild_permissions.manage_guild:
            raise TicketError("Only the assigned staff member or a server manager can release it.")
        self.store.claim(channel.id, None)
        await self._post(channel, "Ticket released", f"{member.mention} is no longer assigned. Another staff member can pick it up.")
        return "You released this ticket."

    def check_close(self, channel, member):
        """Raise TicketError unless this member can close the ticket now."""
        ticket = self._ticket(channel)
        if member.id != ticket["opener_id"]:
            self._require_staff(member)
        if ticket["closed"]:
            raise TicketError("This ticket is already closed.")
        return ticket

    async def hide_from(self, channel, member):
        await channel.set_permissions(member, view_channel=False, reason="Ticket closed")

    async def close(self, channel, member, reason=""):
        ticket = self.check_close(channel, member)
        opener = channel.guild.get_member(ticket["opener_id"])
        if opener:
            await self.hide_from(channel, opener)
        self.store.set_closed(channel.id, True)
        details = f"Closed by {member.mention}. Staff can reopen or delete it below." + (f"\n**Reason:** {reason[:500]}" if reason else "")
        await self._post(channel, "Ticket closed", details, self.closed_controls)
        if opener and opener.id != member.id:
            note = f"Your ticket #{ticket['number']:04d} in **{channel.guild.name}** has been closed."
            try:
                embed = notice(note, "info", "\U0001F512 Ticket closed", "If you still need help, you can open a new one.")
                if reason:
                    embed.add_field(name="Reason", value=reason[:500], inline=False)
                await opener.send(embed=embed)
            except discord.HTTPException:  # their DMs are closed
                pass
        return "Ticket closed."

    async def reopen(self, channel, member):
        ticket = self._ticket(channel)
        self._require_staff(member)
        if not ticket["closed"]:
            raise TicketError("This ticket is already open.")
        other = self.store.open_ticket(channel.guild.id, ticket["opener_id"])
        if other and channel.guild.get_channel(other["channel_id"]):
            raise TicketError(f"That member already has an open ticket: <#{other['channel_id']}>")
        opener = channel.guild.get_member(ticket["opener_id"])
        if opener is None:
            raise TicketError("The person who opened this ticket is no longer in the server.")
        await channel.set_permissions(opener, **ACCESS, reason="Ticket reopened")
        self.store.set_closed(channel.id, False)
        await self._post(channel, "Ticket reopened", f"{member.mention} reopened this ticket. You can continue the conversation here.", self.controls)
        return "Ticket reopened."

    async def set_member(self, channel, staff, member, allowed):
        ticket = self._ticket(channel)
        self._require_staff(staff)
        if not allowed and (member.id in (ticket["opener_id"], channel.guild.me.id) or self.is_staff(member)):
            raise TicketError("The ticket opener, staff and bot can't be removed.")
        if allowed:
            await channel.set_permissions(member, **ACCESS, reason=f"Added by {staff}")
            return f"{member.mention} can now see and reply in this ticket."
        await channel.set_permissions(member, overwrite=None, reason=f"Removed by {staff}")
        return f"{member.mention} no longer has access to this ticket."

    async def delete(self, channel, member):
        ticket = self._ticket(channel)
        self._require_staff(member)
        if not ticket["closed"]:
            raise TicketError("Close this ticket before deleting it.")
        await self._save_transcript(channel, ticket, member)
        self.store.remove(channel.id)
        await channel.delete(reason=f"Ticket deleted by {member}")

    async def _save_transcript(self, channel, ticket, member):
        """Send the history to the transcript channel. A failure stops the deletion."""
        settings = self.store.settings(channel.guild.id)
        target = settings and channel.guild.get_channel(settings["transcript_channel_id"] or 0)
        if target is None:
            return
        lines = []
        async for message in channel.history(limit=None, oldest_first=True):
            parts = [message.clean_content]
            parts += [attachment.url for attachment in message.attachments]
            parts += [f"[{embed.title}] {embed.description or ''}" for embed in message.embeds if embed.title]
            lines.append(f"{message.created_at:%Y-%m-%d %H:%M} UTC | {message.author} ({message.author.id}): "
                         + " ".join(part for part in parts if part))
        data = io.BytesIO("\n".join(lines).encode("utf-8"))
        embed = build_embed(self.bot, channel.guild, f"Ticket #{ticket['number']:04d} deleted",
                            f"**Opened by:** <@{ticket['opener_id']}>\n**Subject:** {ticket['subject']}\n"
                            f"**Deleted by:** {member.mention}", "brand")
        try:
            await target.send(embed=embed, file=discord.File(data, f"ticket-{ticket['number']:04d}.txt"))
        except discord.HTTPException as error:
            logger.warning(f"Could not save the transcript of {channel.id}: {error}")
            raise TicketError("I couldn't save the transcript, so the ticket was not deleted. "
                              "Check my permissions in the transcript channel.") from error
