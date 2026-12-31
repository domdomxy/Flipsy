"""Categories staff set up for the ticket button: an answer to read, a ticket to open, or both.

They're called topics in the code, because "category" already means the Discord channel category.
"""
import json

import discord

from core.placeholders import fill, words

from core.blacklist import allow_interaction
from core.placeholders import fill_embed
from core.ui import build_embed

from .footer import FOOTER_HINT_LIMIT, apply_extras, apply_footer, footer_default, read_footer
from .panel import check_look

MAX_TOPICS = 25  # as many as one menu can hold


def topic_menu(topics, placeholder):
    return discord.ui.Select(placeholder=placeholder, options=[
        discord.SelectOption(label=topic["name"], value=str(topic["id"]),
                             description=topic["summary"] or None)
        for topic in topics[:MAX_TOPICS]])


def answer_above(guild, topic, member=None, channel=None):
    text = json.loads(topic["look"]).get("above", "")
    return fill(text, words(guild, member, channel))[:2000] or None


def answer_embed(bot, guild, topic, member=None, channel=None):
    look = json.loads(topic["look"])
    text = topic["answer"] or topic["summary"] or "No information has been added yet."
    embed = build_embed(bot, guild, look.get("title") or topic["name"], text, "brand")
    if look.get("color"):
        embed.color = discord.Color(int(look["color"], 16))
    if look.get("image"):
        embed.set_image(url=look["image"])
    if look.get("thumbnail"):
        embed.set_thumbnail(url=look["thumbnail"])
    apply_extras(embed, look)
    apply_footer(embed, look)
    return fill_embed(embed, guild, member, channel)


class StyleForm(discord.ui.Modal, title="Category appearance"):
    """How one category's embed looks. An empty field keeps the default."""

    def __init__(self, manager, topic):
        super().__init__()
        self.manager, self.topic_id = manager, topic["id"]
        look = self.saved_look = json.loads(topic["look"])

        def field(label, value, limit):
            item = discord.ui.TextInput(label=label, default=value or None, max_length=limit, required=False)
            self.add_item(item)
            return item

        self.heading = field("Embed title (empty uses the name)", look.get("title"), 200)
        self.color = field("Color, e.g. #5865F2", look.get("color") and f"#{look['color']}", 7)
        self.image = field("Large image link", look.get("image"), 500)
        self.thumbnail = field("Small corner image link", look.get("thumbnail"), 500)
        self.footer = field("Footer | icon link", footer_default(look), FOOTER_HINT_LIMIT)

    async def on_submit(self, interaction):
        if not await self.manager.interaction_check(interaction):
            return
        color, image, problem = check_look(self.color.value, self.image.value)
        _, thumbnail, thumbnail_problem = check_look("", self.thumbnail.value)
        footer, footer_problem = read_footer(self.footer.value)
        problem = problem or thumbnail_problem or footer_problem
        if problem:
            return await interaction.response.send_message(f"{problem} Nothing was saved.", ephemeral=True)
        store, guild = self.manager.service.store, interaction.guild
        store.save_topic_look(guild.id, self.topic_id, {
            **self.saved_look, "title": self.heading.value.strip(), "color": color, "image": image,
            "thumbnail": thumbnail, **footer})
        await self.manager.saved(interaction)


class TopicPicker(discord.ui.View):
    """What a member sees before a ticket: pick a category, read it, then open one if needed."""

    def __init__(self, service, guild_id, open_form):
        super().__init__(timeout=300)
        self.service, self.open_form = service, open_form
        self.menu = topic_menu(service.store.topics(guild_id), "Choose a category")
        self.menu.callback = self.pick
        self.add_item(self.menu)

    async def interaction_check(self, interaction):
        return await allow_interaction(interaction)

    async def pick(self, interaction):
        await show_topic(self.service, interaction, int(self.menu.values[0]), self.open_form)


async def show_topic(service, interaction, topic_id, open_form):
    """Answer a picked category: its information, the ticket form, or both."""
    topic = service.store.topic(interaction.guild.id, topic_id)
    if topic is None:
        return await interaction.response.send_message(
            "That category is no longer available. Please choose another.", ephemeral=True)
    if topic["tickets"] and not topic["answer"]:  # nothing to read first
        return await interaction.response.send_modal(open_form(service, topic["name"]))
    # A private reply, so a shared menu never changes under someone else.
    view = OpenTicket(service, topic, open_form) if topic["tickets"] else discord.utils.MISSING
    await interaction.response.send_message(
        content=answer_above(interaction.guild, topic, interaction.user, interaction.channel),
        allowed_mentions=discord.AllowedMentions.none(),
        embed=answer_embed(service.bot, interaction.guild, topic, interaction.user, interaction.channel), view=view, ephemeral=True)


class OpenTicket(discord.ui.View):
    def __init__(self, service, topic, open_form):
        super().__init__(timeout=600)
        self.service, self.name, self.open_form = service, topic["name"], open_form

    async def interaction_check(self, interaction):
        return await allow_interaction(interaction)

    @discord.ui.button(label="I still need help", style=discord.ButtonStyle.primary)
    async def open_ticket(self, interaction, button):
        await interaction.response.send_modal(self.open_form(self.service, self.name))


class TopicForm(discord.ui.Modal):
    def __init__(self, manager, topic=None):
        super().__init__(title="Edit category" if topic else "New category")
        self.manager, self.topic = manager, topic

        def field(label, value, **options):
            item = discord.ui.TextInput(label=label, default=value or None, **options)
            self.add_item(item)
            return item

        self.name = field("Name, such as FAQ or Billing", topic and topic["name"], max_length=80)
        self.summary = field("Short description shown in the menu", topic and topic["summary"],
                             max_length=100, required=False)
        self.answer = field("Information shown when picked (FAQ text)", topic and topic["answer"],
                            style=discord.TextStyle.paragraph, max_length=4000, required=False)
        self.tickets = field("Can members open a ticket? (yes or no)",
                             "no" if topic and not topic["tickets"] else "yes", max_length=3)

    async def on_submit(self, interaction):
        if not await self.manager.interaction_check(interaction):
            return
        store, guild_id = self.manager.service.store, interaction.guild.id
        name, answer = self.name.value.strip(), self.answer.value.strip()
        choice = self.tickets.value.strip().lower()
        problem = None
        if not name:
            problem = "Give the category a name."
        elif choice not in ("yes", "no"):
            problem = "Answer yes or no to whether members can open a ticket."
        elif choice == "no" and not answer:
            problem = "Without tickets, the category needs some information to show."
        elif self.topic is None and len(store.topics(guild_id)) >= MAX_TOPICS:
            problem = f"You can have up to {MAX_TOPICS} categories."
        if problem:
            return await interaction.response.send_message(problem, ephemeral=True)
        self.manager.selected = store.save_topic(
            guild_id, name, self.summary.value.strip(), answer, choice == "yes",
            self.topic and self.topic["id"])
        await self.manager.saved(interaction)
