"""The website link shown by `help <command>`."""
import discord

WEBSITE = "https://flipsy-website.vercel.app"

def dashboard(page):
    return f"{WEBSITE}/dashboard/{page}"


def markdown(text, path):
    return f"[{text}](<{WEBSITE}{path}>)"


def help_link(command):
    """The commands page, opened on the command being read about."""
    return markdown("Try this command on the website", f"/commands#{command.replace(' ', '-')}")


def website_link(ctx):
    """Only `help <command>` carries a website link; other replies have none."""
    if ctx.command is None or ctx.command.qualified_name != "help":
        return None
    asked = getattr(ctx, "kwargs", None) or {}
    topic = " ".join(str(asked.get("topic") or "").lower().split()).removeprefix("/")
    command = ctx.bot.get_command(topic) if topic else None
    return help_link(command.qualified_name) if command else None


def place(text, link):
    """Near the top: under a one-line intro, or above a list so it isn't buried."""
    if not text:
        return link
    heading, _, body = text.partition("\n") if text.startswith("### ") else ("", "", text)
    order = (link, body) if "\n" in body.strip() else (body, link)
    return "\n".join(part for part in (heading, *order) if part)


def add_footer(view):
    """Put the view's link under its heading. Views that redraw themselves call this again."""
    link = getattr(view, "website_footer", None)
    if not link:
        return
    box = next((item for item in view.children if isinstance(item, discord.ui.Container)), None)
    text = box and next((item for item in box.walk_children() if isinstance(item, discord.ui.TextDisplay)), None)
    if text is None:
        (box or view).add_item(discord.ui.TextDisplay(link))
    elif link not in text.content:
        text.content = place(text.content, link)


def with_link(link, args, kwargs):
    """The same send arguments with the link added to the box, embed or text."""
    view, embed = kwargs.get("view"), kwargs.get("embed")
    if isinstance(view, discord.ui.LayoutView):  # boxes can't have message text
        view.website_footer = link
        add_footer(view)
    elif embed is not None:
        embed = embed.copy()
        embed.description = place(embed.description, link)
        kwargs["embed"] = embed
    else:  # plain text becomes an embed, so the link sits inside it
        text = args[0] if args else kwargs.pop("content", None)
        args = args[1:]
        kwargs.pop("suppress_embeds", None)  # it would hide the embed
        kwargs["embed"] = discord.Embed(description=place(text, link), color=discord.Color.from_rgb(88, 101, 242))
    return args, kwargs


async def suggest_website(ctx):
    """For commands that answered without ctx.send, such as by opening a form."""
    link = website_link(ctx)
    if link is None or getattr(ctx, "replied", False):
        return
    try:
        await ctx.send(link, ephemeral=True)
    except discord.HTTPException:
        pass
