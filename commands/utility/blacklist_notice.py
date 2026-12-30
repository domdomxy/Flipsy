"""Tell a server or user about the blacklist: added (with where to appeal) or removed."""
import logging
import discord

from core.config import SUPPORT_INVITE
from core.ui import bot_name

from ..general.welcome import welcome_channel

logger = logging.getLogger(__name__)

APPEAL = "If you think this is a mistake, you can appeal in the support server."
RED, GREEN = 0xE74C3C, 0x2ECC71


def build_notice(bot, title, text, color, *, reason="", footer=None):
    """A heading with the bot's picture beside it, the message, then the reason."""
    embed = discord.Embed(description=text, color=color, timestamp=discord.utils.utcnow())
    embed.set_author(name=title, icon_url=bot.user.display_avatar.url)
    if reason:
        embed.add_field(name="Reason", value=discord.utils.escape_markdown(reason)[:1024], inline=False)
    if footer:  # something to quote in an appeal
        embed.set_footer(text=footer)
    return embed


def appeal_button():
    view = discord.ui.View(timeout=None)  # a link button needs no handler
    view.add_item(discord.ui.Button(label="Appeal in the support server", url=SUPPORT_INVITE))
    return view


async def notify_server(bot, guild):
    """Post in the server before leaving. Never stops the bot from leaving."""
    channel = welcome_channel(guild)
    if channel is None:
        return
    reason = bot.blacklist.entries.get(guild.id, ("server", ""))[1]
    embed = build_notice(
        bot, "Server blacklisted",
        f"{bot_name(bot, guild)} can no longer be used here, so I'm leaving the server.\n\n{APPEAL}",
        RED, reason=reason, footer=f"Server ID: {guild.id}")
    try:
        await channel.send(embed=embed, view=appeal_button())
    except discord.HTTPException as error:
        logger.warning(f"Could not send the blacklist notice in {guild.id}: {error}")


async def send_dm(bot, user_id, **message):
    """Returns False if Discord wouldn't deliver it."""
    try:
        user = bot.get_user(user_id) or await bot.fetch_user(user_id)
        await user.send(**message)
    except discord.HTTPException as error:
        logger.warning(f"Could not DM user {user_id} about the blacklist: {error}")
        return False
    return True


def support_button():
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label="Open the support server", url=SUPPORT_INVITE))
    return view


async def notify_unblocked(bot, user_id, reason, previous=""):
    """DM the user that they're back. Returns False if Discord wouldn't deliver it."""
    embed = build_notice(
        bot, "Your blacklist has been lifted",
        f"**Welcome back.** You can use {bot_name(bot)} again, and every command works as before.\n"
        "Run `/help` to see what's available.",
        GREEN, footer=f"Your ID: {user_id}")
    embed.add_field(name="Why it was lifted", value=discord.utils.escape_markdown(reason)[:1024], inline=False)
    if previous:
        embed.add_field(name="Original blacklist reason",
                        value=discord.utils.escape_markdown(previous)[:1024], inline=False)
    embed.add_field(name="Lifted on", value=discord.utils.format_dt(discord.utils.utcnow(), "F"), inline=False)
    return await send_dm(bot, user_id, embed=embed, view=support_button())


async def notify_user(bot, user_id):
    """DM the user. Returns False if Discord wouldn't deliver it."""
    reason = bot.blacklist.entries.get(user_id, ("user", ""))[1]
    embed = build_notice(
        bot, "You have been blacklisted",
        f"You can no longer use {bot_name(bot)}.\n\n{APPEAL}",
        RED, reason=reason, footer=f"Your ID: {user_id}")
    return await send_dm(bot, user_id, embed=embed, view=appeal_button())
