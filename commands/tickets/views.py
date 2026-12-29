"""Ticket buttons. Fixed custom IDs keep them working after a restart."""
import discord

from core.blacklist import allow_interaction

from .service import TicketError
from .topics import TopicPicker, show_topic, topic_menu


async def run(interaction, action):
    """Run a ticket action for a button or form and answer privately."""
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        answer = await action
    except TicketError as error:
        answer = str(error)
    except discord.Forbidden:
        answer = "I couldn't do that. Please ask an administrator to give me Manage Channels and Manage Roles."
    if answer:
        try:
            await interaction.followup.send(answer, ephemeral=True)
        except discord.NotFound:  # the ticket channel was just deleted
            pass


class SubjectForm(discord.ui.Modal, title="Open a ticket"):
    subject = discord.ui.TextInput(label="What do you need help with?", max_length=200)
    details = discord.ui.TextInput(label="More details (optional)", style=discord.TextStyle.paragraph,
                                   required=False, max_length=1000)

    def __init__(self, service, topic=None):
        super().__init__(title=f"Open a ticket: {topic}"[:45] if topic else "Open a ticket")
        self.service, self.topic = service, topic

    async def on_submit(self, interaction):
        subject = f"{self.topic}: {self.subject.value}" if self.topic else self.subject.value
        await run(interaction, self.service.open(interaction.user, subject, self.details.value))


class PanelView(discord.ui.View):
    """The posted panel: a category menu when staff set categories up, otherwise a button.

    persistent: both, so presses on any posted panel are still heard after a restart.
    """

    def __init__(self, service, label=None, topics=(), persistent=False):
        super().__init__(timeout=None)
        self.service = service
        if label:
            self.open_ticket.label = label
        self.menu = None
        if topics or persistent:
            # The placeholder option only exists so the menu can be registered at startup.
            self.menu = (topic_menu(topics, "Choose a category") if topics else discord.ui.Select(
                options=[discord.SelectOption(label="Category", value="0")]))
            self.menu.custom_id = "ticket:topic"
            self.menu.callback = self.pick
            self.add_item(self.menu)
        if topics and not persistent:
            self.remove_item(self.open_ticket)

    async def interaction_check(self, interaction):
        return await allow_interaction(interaction)

    async def pick(self, interaction):
        await show_topic(self.service, interaction, int(self.menu.values[0]), SubjectForm)
        try:  # clear the choice, so the same category can be picked again
            guild_id = interaction.guild.id
            slot = next((n for n in (2, 3) if (self.service.store.panel_location(guild_id, n) or (0, 0))[1]
                         == interaction.message.id), 1)
            await interaction.message.edit(view=self.service.make_panel(guild_id, slot))
        except discord.HTTPException:
            pass

    @discord.ui.button(label="Open a ticket", style=discord.ButtonStyle.primary, custom_id="ticket:open")
    async def open_ticket(self, interaction, button):
        if not self.service.store.topics(interaction.guild.id):
            return await interaction.response.send_modal(SubjectForm(self.service))
        await interaction.response.send_message(
            "What can we help you with?",
            view=TopicPicker(self.service, interaction.guild.id, SubjectForm), ephemeral=True)


class ConfirmClose(discord.ui.View):
    """Private "are you sure" step, so one stray click doesn't close a ticket."""

    def __init__(self, service):
        super().__init__(timeout=60)
        self.service = service

    @discord.ui.button(label="Close ticket", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        await run(interaction, self.service.close(interaction.channel, interaction.user))


class TicketControls(discord.ui.View):
    def __init__(self, service):
        super().__init__(timeout=None)
        self.service = service

    async def interaction_check(self, interaction):
        return await allow_interaction(interaction)

    @discord.ui.button(label="Claim", style=discord.ButtonStyle.secondary, custom_id="ticket:claim")
    async def claim(self, interaction, button):
        await run(interaction, self.service.claim(interaction.channel, interaction.user))

    @discord.ui.button(label="Close", style=discord.ButtonStyle.danger, custom_id="ticket:close")
    async def close(self, interaction, button):
        try:
            self.service.check_close(interaction.channel, interaction.user)
        except TicketError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        await interaction.response.send_message(
            "Close this ticket? The person who opened it will no longer see it.", view=ConfirmClose(self.service), ephemeral=True)


class ClosedControls(discord.ui.View):
    def __init__(self, service):
        super().__init__(timeout=None)
        self.service = service

    async def interaction_check(self, interaction):
        return await allow_interaction(interaction)

    @discord.ui.button(label="Reopen", style=discord.ButtonStyle.secondary, custom_id="ticket:reopen")
    async def reopen(self, interaction, button):
        await run(interaction, self.service.reopen(interaction.channel, interaction.user))

    @discord.ui.button(label="Delete", style=discord.ButtonStyle.danger, custom_id="ticket:delete")
    async def delete(self, interaction, button):
        await run(interaction, self.service.delete(interaction.channel, interaction.user))
