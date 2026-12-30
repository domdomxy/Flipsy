"""Links to the website, and the nudge towards it after a settings command."""
import discord

WEBSITE = "https://flipsy-website.vercel.app"

# command or group -> (dashboard page, subcommands that change something; None means any)
PAGES = {
    "prefix": ("{id}", None),
    "greeting": ("{id}/welcome/join", None),
    "command": ("{id}/commands", {"enable", "disable", "reset"}),
    "ticket": ("{id}/tickets/panels", {"setup", "panel"}),
    "tag": ("{id}/tags", {"create", "embed", "edit", "set", "delete"}),
    "trigger": ("{id}/triggers", None),
    "modlog": ("{id}/moderation/logs", None),
    "antispam": ("{id}/moderation/antispam", None),
    "antiraid": ("{id}/moderation/antiraid", None),
    "remind": ("member/{id}/reminders", None),
    "reminders": ("member/{id}/reminders", None),
}


def dashboard(page):
    return f"{WEBSITE}/dashboard/{page}"


async def suggest_website(ctx):
    if ctx.guild is None or ctx.command is None:
        return
    root, _, sub = ctx.command.qualified_name.partition(" ")
    page, subcommands = PAGES.get(root, (None, None))
    if page is None or (subcommands is not None and sub.split(" ")[0] not in subcommands):
        return
    try:
        await ctx.send(f"-# You can also manage this on the website: <{dashboard(page.format(id=ctx.guild.id))}>",
                       ephemeral=True)
    except discord.HTTPException:
        pass
