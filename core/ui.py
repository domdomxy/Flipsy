"""Consistent embeds for every message."""
import discord

COLORS = {
    "success": discord.Color.from_rgb(46, 204, 113),
    "error": discord.Color.from_rgb(231, 76, 60),
    "warning": discord.Color.from_rgb(241, 196, 15),
    "info": discord.Color.from_rgb(52, 152, 219),
    "brand": discord.Color.from_rgb(88, 101, 242),
}


def bot_name(bot, guild=None):
    """The name members see: the server nickname if set, otherwise the bot's username."""
    if guild:
        return guild.me.display_name
    return bot.user.display_name if bot.user else "Bot"


ICONS = {"success": "\u2705", "error": "\u274C", "warning": "\u26A0\uFE0F"}


def notice(text, kind="info", title=None, note=None):
    """A small embed for a short message. `note` is a quiet line under it."""
    if title is None and kind in ICONS:
        text = f"{ICONS[kind]} {text}"
    if note:
        text = f"{text}\n-# {note}"
    return discord.Embed(title=title, description=text, color=COLORS[kind])


def build_embed(bot, guild, title, description, kind="info"):
    """The one look for the bot's embeds. Use this when there is no command context.

    No author, footer or timestamp: Discord already shows who sent a message and when.
    Add them only where they tell the reader something.
    """
    return discord.Embed(title=title, description=description, color=COLORS[kind])


def make_embed(ctx, title, description, kind="info"):
    return build_embed(ctx.bot, ctx.guild, title, description, kind)


async def reply(ctx, title, description, kind="info", **send_options):
    """Answer a command with an embed: compact for a short notice, titled for anything longer.

    The title only shows on the longer ones, so a short description must make sense without it.
    """
    if kind in ("warning", "error"):  # nobody else needs to see a mistake
        send_options.setdefault("ephemeral", True)
    if kind != "brand" and description.count("\n") <= 1:
        embed = notice(description, kind)
    else:
        embed = make_embed(ctx, title, description, kind)
    await ctx.send(embed=embed, **send_options)
