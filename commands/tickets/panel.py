"""The "Open a ticket" panel: its text and look, and the editor staff use to change them."""
import logging
import discord

from core.placeholders import fill, words

from core.placeholders import fill_embed
from core.ui import build_embed

from .footer import FOOTER_HINT_LIMIT, apply_extras, apply_footer, footer_default, read_footer

logger = logging.getLogger(__name__)

DEFAULTS = {
    "title": "Need help?",
    "description": ("Open a private ticket to talk with our staff. Only you and the team can see it.\n\n"
                    "Tell us what happened so we can help you faster."),
    "button": "Open a ticket",
    "color": "",
    "image": "",
}


def check_look(color, image):
    """Clean up a typed color and image link. Returns (color, image, problem or None)."""
    color, image = color.strip().lstrip("#"), image.strip()
    problem = None
    if color and (len(color) != 6 or any(c not in "0123456789abcdefABCDEF" for c in color)):
        problem = "The color must be 6 hex digits, such as `#5865F2`."
    elif image and (not image.startswith("https://") or " " in image):
        problem = "The image must be a link starting with `https://`."
    return color, image, problem


def read_look(typed):
    """(color, image, problem) from one field holding a color, an image link or both."""
    words = typed.split()
    links = [word for word in words if word.lower().startswith("http")]
    colors = [word for word in words if word not in links]
    if len(links) > 1 or len(colors) > 1:
        return "", "", "Give at most one color and one image link."
    return check_look("".join(colors), "".join(links))


# Used instead of the default text while the panel shows a category menu.
MENU_DESCRIPTION = ("Choose a category from the menu below.\n\n"
                    "You'll either get the answer right away or be able to open a private ticket with our staff.")


def panel_above(guild, store, channel=None, slot=1):
    """The plain text over a panel's embed, or None."""
    text = store.panel_values(guild.id, slot).get("above", "")
    return fill(text, words(guild, channel=channel))[:2000] or None


def panel_embed(bot, guild, store, channel=None, slot=1):
    saved = store.panel_values(guild.id, slot)
    values = {**DEFAULTS, **saved}
    # The edit form saves the default text unchanged, so that counts as not customised.
    if store.topics(guild.id) and values["description"] == DEFAULTS["description"]:
        values["description"] = MENU_DESCRIPTION
    embed = build_embed(bot, guild, values["title"], values["description"], "brand")
    if values["color"]:
        embed.color = discord.Color(int(values["color"], 16))
    if values["image"]:
        embed.set_image(url=values["image"])
    if values.get("thumbnail"):
        embed.set_thumbnail(url=values["thumbnail"])
    apply_extras(embed, values)
    apply_footer(embed, values)
    embed = fill_embed(embed, guild, channel=channel)
    embed.timestamp = None  # the panel stays up, so a posting time means nothing
    return embed


def button_label(store, guild_id, slot=1):
    return store.panel_values(guild_id, slot).get("button") or DEFAULTS["button"]


async def refresh_panel(service, guild, only=None):
    """Apply the saved looks to the posted panels. Returns False if one can't be updated."""
    updated = True
    for slot in (only,) if only else (1, 2, 3):
        location = service.store.panel_location(guild.id, slot)
        if location is None:
            continue
        channel = guild.get_channel(location[0])
        if channel is None:
            updated = False
            continue
        try:
            await channel.get_partial_message(location[1]).edit(
                content=panel_above(guild, service.store, channel, slot),
                allowed_mentions=discord.AllowedMentions.none(),
                embed=panel_embed(service.bot, guild, service.store, channel, slot),
                view=service.make_panel(guild.id, slot))
        except discord.NotFound:  # deleted while the bot was offline
            service.store.save_panel_location(guild.id, None, None, slot)
            updated = False
        except discord.HTTPException as error:
            logger.warning(f"Could not update the ticket panel in {channel.id}: {error}")
            updated = False
    return updated


class PanelForm(discord.ui.Modal, title="Edit the ticket panel"):
    def __init__(self, service, guild_id, done):
        super().__init__()
        self.service, self.done = service, done
        values = {**DEFAULTS, **service.store.panel_values(guild_id)}
        self.heading = discord.ui.TextInput(label="Title", default=values["title"], max_length=256)
        self.body = discord.ui.TextInput(label="Message", default=values["description"],
                                         style=discord.TextStyle.paragraph, max_length=2000)
        self.button = discord.ui.TextInput(label="Button text", default=values["button"], max_length=80)
        color = values["color"] and f"#{values['color']}"
        self.footer = discord.ui.TextInput(label="Footer | icon link (or none)", required=False,
                                           default=footer_default(values), max_length=FOOTER_HINT_LIMIT)
        self.look = discord.ui.TextInput(label="Color and/or image link (optional)", required=False,
                                         default=f"{color} {values['image']}".strip(),
                                         placeholder="#5865F2 https://...", max_length=520)
        for item in (self.heading, self.body, self.button, self.footer, self.look):
            self.add_item(item)

    async def on_submit(self, interaction):
        color, image, problem = read_look(self.look.value)
        footer, footer_problem = read_footer(self.footer.value)
        problem = problem or footer_problem
        if problem:
            await interaction.response.send_message(f"{problem} Nothing was saved.", ephemeral=True)
            return
        self.service.store.save_panel_values(interaction.guild.id, {
            **self.service.store.panel_values(interaction.guild.id),  # keep what only the website sets
            "title": self.heading.value, "description": self.body.value,
            "button": self.button.value, "color": color, "image": image, **footer})
        await self.done(interaction)
