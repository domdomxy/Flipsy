"""Website links inside replies, only where the website adds something to the answer."""
import discord

WEBSITE = "https://flipsy-website.vercel.app"

# command or group -> (path, link text, subcommands that get it; None means all, "" is the command itself)
# "{id}" is the server, so those links are left out of direct messages.
PAGES = {
    "help": ("/commands", "Browse all commands on the website", None),
    "ping": ("/status", "View live status and ping history", None),
    "profile": ("/dashboard/member/{id}", "Open your profile on the website", None),
    "cooldowns": ("/dashboard/member/{id}/reminders", "Set reminders for these cooldowns", None),
    "shop": ("/dashboard/member/{id}/backgrounds/rank", "Preview and buy backgrounds", None),
    "leaderboard": ("/dashboard/member/{id}/backgrounds/leaderboard", "Pick your leaderboard background", None),
    "remind": ("/dashboard/member/{id}/reminders", "See or cancel reminders on the website", None),
    "reminders": ("/dashboard/member/{id}/reminders", "See or cancel reminders on the website", None),
    "prefix": ("/dashboard/{id}/prefix", "Change the prefix on the website", None),
    "command": ("/dashboard/{id}/commands", "Manage command switches on the website", None),
    "message": ("/dashboard/{id}/embeds", "Open the message builder with live preview", {""}),
    "ticket": ("/dashboard/{id}/tickets/setup", "Set up tickets on the website", {""}),
    "tag": ("/dashboard/{id}/tags", "Create or edit tags on the website", {"list"}),
    "trigger": ("/dashboard/{id}/triggers", "Add or edit triggers on the website", None),
    "follow": ("/dashboard/{id}/follows", "Manage followed accounts on the website", None),
    "modlog": ("/dashboard/{id}/moderation/logs", "Set up mod logs on the website", None),
    "antispam": ("/dashboard/{id}/moderation/antispam", "Fine-tune anti-spam on the website", None),
    "antiraid": ("/dashboard/{id}/moderation/antiraid", "Fine-tune anti-raid on the website", None),
}
# Their pages only open for people who can manage the server
ADMIN = {"prefix", "command", "message", "ticket", "tag", "trigger", "follow", "modlog", "antispam", "antiraid"}


def dashboard(page):
    return f"{WEBSITE}/dashboard/{page}"


def markdown(text, path):
    return f"[{text}](<{WEBSITE}{path}>)"


def help_link(category=None, command=None):
    """The commands page, opened on the command or category being read about."""
    if command:
        return markdown("Try this command on the website", f"/commands#{command.replace(' ', '-')}")
    if category and category != "welcome":
        return markdown(f"See all {category} commands on the website", f"/commands#{category}")
    return markdown(PAGES["help"][1], "/commands")


def website_link(ctx):
    """The markdown link for this reply, or None."""
    if ctx.command is None:
        return None
    root, _, sub = ctx.command.qualified_name.partition(" ")
    path, text, subcommands = PAGES.get(root, (None, None, None))
    if path is None or (subcommands is not None and sub.split(" ")[0] not in subcommands):
        return None
    asked = getattr(ctx, "kwargs", None) or {}
    if root == "help":
        topic = " ".join(str(asked.get("topic") or "").lower().split()).removeprefix("/")
        command = ctx.bot.get_command(topic) if topic else None
        return help_link(topic if command is None and topic.isalpha() else None,
                         command and command.qualified_name)
    if root == "profile" and asked.get("member") not in (None, ctx.author):
        return None  # the page shows your own profile, not theirs
    if "{id}" in path:
        if ctx.guild is None:
            return None
        if root in ADMIN and not getattr(getattr(ctx.author, "guild_permissions", None), "manage_guild", False):
            return None
        path = path.format(id=ctx.guild.id)
    return markdown(text, path)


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
