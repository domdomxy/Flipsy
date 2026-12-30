"""Links to the website, placed inside the replies of the commands it covers."""
import discord

WEBSITE = "https://flipsy-website.vercel.app"

# command or group -> (path, link text, subcommands that get it; None means all)
# "{id}" is the server, so those links are left out of direct messages.
PAGES = {
    "help": ("/commands", "Browse the commands list", None),
    "ping": ("/status", "See Flipsy's live status", None),
    "daily": ("/dashboard/member/{id}", "You can also claim your daily bowl on the website", None),
    "balance": ("/dashboard/member/{id}", "See your profile on the website", None),
    "rank": ("/dashboard/member/{id}/backgrounds/rank", "Change your rank card background", None),
    "leaderboard": ("/dashboard/member/{id}/backgrounds/leaderboard", "Change your leaderboard background", None),
    "remind": ("/dashboard/member/{id}/reminders", "Manage your reminders on the website", None),
    "reminders": ("/dashboard/member/{id}/reminders", "Manage your reminders on the website", None),
    "prefix": ("/dashboard/{id}", "Change the prefix on the website", None),
    "command": ("/dashboard/{id}/commands", "Turn commands on or off on the website", None),
    "greeting": ("/dashboard/{id}/welcome/join", "Edit welcome messages on the website", None),
    "ticket": ("/dashboard/{id}/tickets/panels", "Design ticket panels on the website", {"setup", "panel"}),
    "tag": ("/dashboard/{id}/tags", "Manage tags on the website", {"create", "embed", "edit", "set", "delete"}),
    "trigger": ("/dashboard/{id}/triggers", "Manage triggers on the website", None),
    "modlog": ("/dashboard/{id}/moderation/logs", "Set up mod logs on the website", None),
    "antispam": ("/dashboard/{id}/moderation/antispam", "Adjust anti-spam on the website", None),
    "antiraid": ("/dashboard/{id}/moderation/antiraid", "Adjust anti-raid on the website", None),
}


def dashboard(page):
    return f"{WEBSITE}/dashboard/{page}"


def website_link(ctx):
    """The markdown link for this command, or None."""
    if ctx.command is None:
        return None
    root, _, sub = ctx.command.qualified_name.partition(" ")
    path, text, subcommands = PAGES.get(root, (None, None, None))
    if path is None or (subcommands is not None and sub.split(" ")[0] not in subcommands):
        return None
    if "{id}" in path:
        if ctx.guild is None:
            return None
        path = path.format(id=ctx.guild.id)
    return f"[{text}](<{WEBSITE}{path}>)"


def add_footer(view):
    """Views that redraw themselves call this so the link stays after a button press."""
    if getattr(view, "website_footer", None):
        view.add_item(discord.ui.TextDisplay(view.website_footer))


def with_link(link, args, kwargs):
    """The same send arguments with the link added to the box, embed or text."""
    view, embed = kwargs.get("view"), kwargs.get("embed")
    if isinstance(view, discord.ui.LayoutView):  # boxes can't have message text
        view.website_footer = f"-# {link}"
        add_footer(view)
    elif embed is not None:
        embed = embed.copy()
        embed.description = f"{embed.description}\n\n{link}" if embed.description else link
        kwargs["embed"] = embed
    else:
        text = args[0] if args else kwargs.pop("content", None)
        args = (f"{text}\n-# {link}" if text else f"-# {link}", *args[1:])
    return args, kwargs


async def suggest_website(ctx):
    """For commands that answered without ctx.send, such as by opening a form."""
    link = website_link(ctx)
    if link is None or getattr(ctx, "replied", False):
        return
    try:
        await ctx.send(f"-# {link}", ephemeral=True)
    except discord.HTTPException:
        pass
