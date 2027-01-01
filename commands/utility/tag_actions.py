"""{require}, {blacklist}, {dm}, {redirect}, {command} and {override}.

One rule keeps them safe: a tag or trigger can never do more than the person who last saved it could."""
import copy
import logging
import re

import discord

logger = logging.getLogger(__name__)
MAX_COMMANDS = 3
BLOCKED = {"tag", "trigger"}  # a tag that runs tags would loop


def matches(member, channel, wanted):
    """True when any entry is one of the member's roles or this channel, by name, ID or mention."""
    have = {str(channel.id), channel.name.lower()}
    for role in member.roles:
        have |= {str(role.id), role.name.lower()}
    return any(re.sub(r"^<(?:@&|#)(\d+)>$", r"\1", w.strip()).lstrip("#@").lower() in have for w in wanted)


def refusal(actions, member, channel):
    """The text to answer with when require or blacklist stops this member, else None."""
    for kind, needed in (("require", True), ("blacklist", False)):
        for wanted, message in actions.get(kind, []):
            if matches(member, channel, wanted) != needed:
                return message[:2000]
    return None


def redirect_target(actions, guild, editor):
    wanted = actions.get("redirect", "")
    found = re.fullmatch(r"<#(\d+)>|(\d+)", wanted)
    channel = (guild.get_channel(int(found[1] or found[2])) if found
               else discord.utils.get(guild.text_channels, name=wanted.lstrip("#").lower()))
    if channel is None or editor is None or not channel.permissions_for(editor).send_messages:
        return None
    return channel


async def run_commands(bot, message, actions, editor):
    if editor is None or not actions.get("commands"):
        return
    prefix = bot.prefixes.get(message.guild)
    prefix = prefix if isinstance(prefix, str) else prefix[-1]
    for text in actions["commands"][:MAX_COMMANDS]:
        fake = copy.copy(message)
        fake.content = prefix + text.lstrip("/")
        context = await bot.get_context(fake)
        if context.command is None or (context.command.root_parent or context.command).name in BLOCKED:
            continue
        as_editor = copy.copy(fake)
        as_editor.author = editor
        try:
            check = await bot.get_context(as_editor)
            if not await check.command.can_run(check):
                continue
        except Exception as error:  # the saver may not run it, so neither may their tag
            logger.info("Tag command %r refused: %s", text, error)
            continue
        try:
            if actions.get("override"):  # the saver's permission stands in for the member's
                await bot.can_run(context, call_once=True)
                await context.reinvoke(restart=True)
            else:
                await bot.invoke(context)  # the member's own permissions and error messages
        except Exception:
            logger.warning("Tag command %r failed", text, exc_info=True)


async def deliver(bot, message, answer, actions, *, member, channel, editor, send):
    """Send a tag's answer where its blocks say. Returns False when the member was refused."""
    denied = refusal(actions, member, channel)
    if denied is not None:
        if denied:
            await send(content=denied, allowed_mentions=discord.AllowedMentions.none(), ephemeral=True)
        return False
    # a tag made only of commands has nothing of its own to say
    silent = answer.get("content") in (None, "\u200b") and not answer.get("embed") and not answer.get("view")
    if not (silent and actions.get("commands")):
        if actions.get("dm"):
            try:
                await member.send(**answer)
            except discord.HTTPException:
                await send(content="I couldn't DM you. Check your privacy settings.", ephemeral=True)
        elif "redirect" in actions:
            target = redirect_target(actions, member.guild, editor)
            if target is None:
                await send(content="This tag's redirect channel isn't usable.", ephemeral=True)
            else:
                await target.send(**answer)
        else:
            await send(**answer)
    await run_commands(bot, message, actions, editor)
    return True
