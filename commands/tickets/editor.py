"""The staff's editors behind `ticket panel`. Every change redraws the message it was made from.

PanelEditor shows the panel (or the category picked from its menu) and its controls.
MessageEditor shows the message inside new tickets.
"""
import discord

from .message import TicketMessageForm, preview_embed
from .panel import PanelForm, panel_embed, refresh_panel
from .topics import MAX_TOPICS, StyleForm, TopicForm, answer_embed, topic_menu

PRIMARY, SECONDARY = discord.ButtonStyle.primary, discord.ButtonStyle.secondary
SUCCESS, DANGER = discord.ButtonStyle.success, discord.ButtonStyle.danger


class Editor(discord.ui.View):
    """One message showing one embed with its controls. Staff are checked on every use."""

    def __init__(self, service, guild):
        super().__init__(timeout=900)
        self.service, self.guild = service, guild
        self.message = None

    async def interaction_check(self, interaction):
        if self.service.is_staff(interaction.user):
            return True
        await interaction.response.send_message("Only ticket staff can do that.", ephemeral=True)
        return False

    def button(self, label, style, callback, row=0):
        item = discord.ui.Button(label=label, style=style, row=row)
        item.callback = callback
        self.add_item(item)

    async def send(self, ctx):
        self.message = await ctx.send(self.content(), embed=self.embed(), view=self, ephemeral=True)

    async def redraw(self, interaction):
        self.refresh()
        await interaction.response.edit_message(content=self.content(), embed=self.embed(), view=self)

    async def on_timeout(self):
        if self.message:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


class PanelEditor(Editor):
    def __init__(self, service, guild):
        super().__init__(service, guild)
        self.selected = None  # a category's ID, or None while the panel itself is shown
        self.confirming = False
        self.refresh()

    def current(self):
        return self.selected and self.service.store.topic(self.guild.id, self.selected)

    def content(self):
        topic = self.current()
        if topic:
            kind = ("Information and tickets" if topic["answer"] and topic["tickets"]
                    else "Information only" if topic["answer"] else "Tickets only")
            return f"**Category: {topic['name']}** ({kind.lower()})"
        posted = self.service.store.panel_location(self.guild.id)
        return "**Ticket panel**" if posted else "**Ticket panel** (not posted yet: run `ticket setup`)"

    def embed(self):
        topic = self.current()
        if topic:
            return answer_embed(self.service.bot, self.guild, topic)
        return panel_embed(self.service.bot, self.guild, self.service.store)

    def refresh(self):
        self.clear_items()
        topics = self.service.store.topics(self.guild.id)
        if not self.current():
            self.selected = None
        if self.selected is None:
            self.button("Edit panel", PRIMARY, self.edit_panel)
            self.button("Reset panel", SECONDARY, self.reset_panel)
            if len(topics) < MAX_TOPICS:
                self.button("Add category", SUCCESS, self.add_category)
        elif self.confirming:
            self.button("Confirm removal", DANGER, self.remove)
            self.button("Cancel", SECONDARY, self.cancel)
        else:
            self.button("Edit category", PRIMARY, self.edit_category)
            self.button("Appearance", PRIMARY, self.style)
            self.button("Remove", DANGER, self.ask_remove, row=1)
            self.button("Back to panel", SECONDARY, self.back, row=1)
        if topics:
            menu = topic_menu(topics, "Edit a category")
            menu.row = 2
            for option in menu.options:
                option.default = option.value == str(self.selected)

            async def select(interaction):
                self.selected, self.confirming = int(menu.values[0]), False
                await self.redraw(interaction)
            menu.callback = select
            self.add_item(menu)

    async def saved(self, interaction):
        """Redraw this message, then bring the posted panel up to date."""
        self.confirming = False
        await self.redraw(interaction)
        await refresh_panel(self.service, self.guild)

    async def edit_panel(self, interaction):
        await interaction.response.send_modal(PanelForm(self.service, self.guild.id, self.saved))

    async def reset_panel(self, interaction):
        self.service.store.save_panel_values(self.guild.id, {})
        await self.saved(interaction)

    async def add_category(self, interaction):
        await interaction.response.send_modal(TopicForm(self))

    async def edit_category(self, interaction):
        topic = self.current()
        if not topic:
            return await self.redraw(interaction)
        await interaction.response.send_modal(TopicForm(self, topic))

    async def style(self, interaction):
        topic = self.current()
        if not topic:
            return await self.redraw(interaction)
        await interaction.response.send_modal(StyleForm(self, topic))

    async def ask_remove(self, interaction):
        self.confirming = True
        await self.redraw(interaction)

    async def cancel(self, interaction):
        self.confirming = False
        await self.redraw(interaction)

    async def remove(self, interaction):
        self.service.store.remove_topic(self.guild.id, self.selected)
        self.selected = None
        await self.saved(interaction)

    async def back(self, interaction):
        self.selected = None
        await self.redraw(interaction)


class MessageEditor(Editor):
    def __init__(self, service, guild, member):
        super().__init__(service, guild)
        self.member = member  # stands in for the person opening the ticket
        self.button("Edit ticket message", PRIMARY, self.edit)
        self.button("Reset ticket message", SECONDARY, self.reset)

    def content(self):
        return "**Inside a new ticket**"

    def embed(self):
        return preview_embed(self.service.bot, self.guild, self.service.store, self.member)

    def refresh(self):
        pass  # the two buttons never change

    async def edit(self, interaction):
        await interaction.response.send_modal(TicketMessageForm(self.service, self.guild.id, self.redraw))

    async def reset(self, interaction):
        self.service.store.save_message_values(self.guild.id, {})
        await self.redraw(interaction)
