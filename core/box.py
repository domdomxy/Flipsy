"""Embeds shown as boxes (components), with their controls inside, like !tasks and !leaderboard."""
import discord

NO_PINGS = discord.AllowedMentions.none()  # boxes may name people; they shouldn't ping them


def _field(field):
    joiner = "\n" if "\n" in field.value else " "
    name = f"**{field.name}**" if "\n" in field.value else f"**{field.name}:**"
    return f"{name}{joiner}{field.value}"


def container(embed, top=(), bottom=()):
    """The embed's text and picture as a box. top and bottom are lists of rows of buttons or menus."""
    heading = embed.title or embed.author.name
    if embed.title and embed.author.name:
        heading = f"{embed.author.name}: {embed.title}"
    text = "\n".join(part for part in (heading and f"### {heading}", embed.description) if part)
    icon = embed.thumbnail.url or embed.author.icon_url

    items = []
    for row in top:
        items.append(discord.ui.ActionRow(*row))
    if top:
        items.append(discord.ui.Separator())
    if icon:
        items.append(discord.ui.Section(text or "\u200b", accessory=discord.ui.Thumbnail(icon)))
    elif text:
        items.append(discord.ui.TextDisplay(text))
    if embed.fields:
        if items:
            items.append(discord.ui.Separator())
        items.append(discord.ui.TextDisplay("\n".join(_field(field) for field in embed.fields)))
    if embed.image.url:
        items.append(discord.ui.MediaGallery(discord.MediaGalleryItem(embed.image.url)))
    if embed.footer.text:
        items.append(discord.ui.TextDisplay(f"-# {embed.footer.text}"))
    if bottom:
        items.append(discord.ui.Separator())
    for row in bottom:
        items.append(discord.ui.ActionRow(*row))
    return discord.ui.Container(*items, accent_colour=embed.colour)


def box(embed):
    """A box with nothing to press, ready to send."""
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(container(embed))
    view.stop()  # nothing to listen for
    return view


def disable(view):
    for item in view.walk_children():
        if isinstance(item, (discord.ui.Button, discord.ui.Select)):
            item.disabled = True
