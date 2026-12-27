"""One place that turns command errors (prefix and slash) into friendly replies."""
import logging

from difflib import get_close_matches

import discord
from discord import app_commands
from discord.ext import commands

from .quiet import Quiet, ignore
from .ui import bot_name, reply

logger = logging.getLogger(__name__)


def _permission_names(permissions):
    return ", ".join(name.replace("_", " ").title() for name in permissions)


def _unwrap(error):
    """Peel off the wrappers discord.py adds around the real error."""
    while isinstance(error, (commands.HybridCommandError, commands.CommandInvokeError,
                             app_commands.CommandInvokeError)):
        error = error.original
    return error


def _usage(ctx):
    command = ctx.command
    return f"{ctx.bot.prefixes.get(ctx.guild)}{command.qualified_name} {command.usage or ''}".strip()


def _example_line(ctx, prefix):
    examples = ctx.command.extras.get("examples") if ctx.command else None
    if not examples:
        return ""
    return f"\n**Example:** `{examples[0].format(prefix=prefix)}`"


def _format_wait(seconds):
    total = max(1, round(seconds))
    minutes, secs = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes}m" if minutes else f"{hours}h"
    if minutes:
        return f"{minutes}m {secs}s" if secs else f"{minutes}m"
    return f"{total} second" if total == 1 else f"{total} seconds"


def _suggest_commands(bot, typed_name):
    names = set()
    for cmd in bot.commands:
        if cmd.hidden:
            continue
        names.add(cmd.name)
        names.update(cmd.aliases)
    return get_close_matches(typed_name.lower(), sorted(names), n=3, cutoff=0.55)


def _describe(ctx, error):
    """Return (title, description, kind) for an error."""
    prefix = ctx.bot.prefixes.get(ctx.guild)

    if isinstance(error, commands.CommandNotFound):
        # "!!!" or "! wow" is chat, not a mistyped command.
        typed = ctx.message.content[len(ctx.prefix):]
        if not typed[:1].isalnum():
            return None
        attempted = ctx.message.content.split()[0]
        raw_name = typed.split()[0]
        suggestions = _suggest_commands(ctx.bot, raw_name)
        did_you_mean = (
            f"\n**Did you mean:** {', '.join(f'`{prefix}{name}`' for name in suggestions)}?"
            if suggestions else ""
        )
        return ("Unknown command",
                f"I don't recognize `{attempted}`.{did_you_mean}\n"
                f"Use `{prefix}help` to see the commands available.",
                "error")
    if isinstance(error, commands.CommandOnCooldown):
        return ("Command on cooldown",
                f"Please wait **{_format_wait(error.retry_after)}** before using this command again.",
                "warning")
    if isinstance(error, commands.MissingPermissions):
        return ("Permission required",
                "You cannot use this command because you are missing:\n"
                f"**{_permission_names(error.missing_permissions)}**",
                "error")
    if isinstance(error, commands.BotMissingPermissions):
        return (f"{bot_name(ctx.bot, ctx.guild)} needs more permissions",
                "I need the following permission(s) to complete this action:\n"
                f"**{_permission_names(error.missing_permissions)}**\n\n"
                "Ask a server administrator to update my role permissions.",
                "error")
    if isinstance(error, commands.MissingRequiredArgument):
        return ("Missing information",
                f"You're missing `<{error.param.name}>`.\n\n"
                f"**How to use it:** `{_usage(ctx)}`"
                f"{_example_line(ctx, prefix)}\n"
                f"Use `{prefix}help {ctx.command.qualified_name}` for more details.",
                "warning")
    if isinstance(error, commands.MemberNotFound):
        return ("Member not found",
                "I couldn't find that member. Pick them from the list Discord shows when you type `@`.",
                "warning")
    if isinstance(error, commands.UserNotFound):
        return ("User not found",
                "I couldn't find that user. Try mentioning them (`@user`) or using their user ID.",
                "warning")
    if isinstance(error, commands.ChannelNotFound):
        return ("Channel not found",
                "I couldn't find that channel. Mention it with `#channel` or use its channel ID.",
                "warning")
    if isinstance(error, commands.RoleNotFound):
        return ("Role not found",
                "I couldn't find that role. Mention it with `@role` or type its exact name.",
                "warning")
    if isinstance(error, commands.EmojiNotFound):
        return ("Emoji not found",
                "I couldn't find that emoji. Use a standard emoji or a custom emoji from a server I'm in.",
                "warning")
    if isinstance(error, commands.MessageNotFound):
        return ("Message not found",
                "I couldn't find that message. Check the message link or ID and make sure I can see that channel.",
                "warning")
    if isinstance(error, commands.BadLiteralArgument):
        choices = ", ".join(f"`{choice}`" for choice in error.literals)
        return ("Invalid option",
                f"Expected one of: {choices}.\n\n"
                f"**Expected format:** `{_usage(ctx)}`"
                f"{_example_line(ctx, prefix)}\n"
                f"Use `{prefix}help {ctx.command.qualified_name}` for more details.",
                "warning")
    if isinstance(error, (commands.RangeError, app_commands.RangeError)):
        return ("Value out of range",
                f"Please pick a value between **{error.minimum}** and **{error.maximum}**.",
                "warning")
    if isinstance(error, (commands.BadArgument, commands.BadUnionArgument, commands.TooManyArguments,
                          app_commands.TransformerError)):
        return ("Invalid information",
                f"One or more arguments could not be understood.\n\n"
                f"**Expected format:** `{_usage(ctx)}`"
                f"{_example_line(ctx, prefix)}\n"
                f"Use `{prefix}help {ctx.command.qualified_name}` for more details.",
                "warning")
    if isinstance(error, commands.NotOwner):
        return ("Owner only", "Only the bot owner can use this command.", "error")
    if isinstance(error, commands.NoPrivateMessage):
        return ("Server only command", "This command can only be used inside a Discord server.", "warning")
    if isinstance(error, commands.DisabledCommand):
        return ("Command unavailable", "This command is currently disabled.", "warning")
    # Raised by commands.moderation.toggles; matched by name so core doesn't import a cog.
    if type(error).__name__ == "CommandOff":
        return ("Command turned off", "This command is turned off here.", "warning")
    if type(error).__name__ == "SlowDown":
        if not error.warn and ctx.interaction is None:
            return None  # stay quiet, so the warnings don't become spam
        return ("Slow down",
                f"You're using commands too fast. Wait **{int(error.retry_after) + 1} seconds**.", "warning")
    # The economy cog answers this one with its rules.
    if type(error).__name__ == "RulesPending":
        return None
    if isinstance(error, commands.CheckFailure):
        return ("You cannot use this command", "You don't meet the requirements to run this command.", "error")

    logger.warning(f"Command error in {ctx.command}: {type(error).__name__}: {error}")
    if isinstance(error, discord.Forbidden):
        description = "Discord blocked this action. Check my role position and channel/server permissions."
    elif isinstance(error, discord.NotFound):
        description = "The requested Discord item could not be found. It may have been deleted."
    elif isinstance(error, discord.HTTPException):
        description = "Discord could not complete the request. Please try again in a moment."
    else:
        description = "An unexpected error occurred while running this command. The issue has been logged."
    return ("Something went wrong", description, "error")


class ErrorHandler(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.quiet = Quiet()

    @commands.Cog.listener()
    async def on_command_error(self, ctx, error):
        answer = _describe(ctx, _unwrap(error))
        if answer:
            # "Wait N seconds" notices are removed once the wait is over.
            wait = getattr(_unwrap(error), "retry_after", None)
            options = {}
            if wait:
                # The spam limit covers every command; other cooldowns are per command.
                name = None if type(_unwrap(error)).__name__ == "SlowDown" else ctx.command.qualified_name
                if self.quiet.already_told((ctx.author.id, ctx.guild and ctx.guild.id, name), wait):
                    await ignore(ctx)
                    return
                options["delete_after"] = max(1, wait)
            await reply(ctx, *answer, **options)


async def setup(bot):
    await bot.add_cog(ErrorHandler(bot))
