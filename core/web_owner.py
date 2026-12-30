"""The website's bot owner area: the same list and actions as !servers."""
import discord

from commands.moderation.logs import post_bot_ban
from commands.utility.blacklist import parse_id
from commands.utility.blacklist_notice import notify_server, notify_unblocked, notify_user
from commands.utility.servers import send_farewell, server_invite


async def owner_ids(bot):
    if bot.owner_ids or bot.owner_id:
        return [str(i) for i in (bot.owner_ids or [bot.owner_id])]
    app = await bot.application_info()
    people = [member.id for member in app.team.members] if app.team else [app.owner.id]
    return [str(i) for i in people]


def servers(bot):
    result = []
    for guild in bot.guilds:
        owner = guild.owner or bot.get_user(guild.owner_id)
        result.append({
            "id": str(guild.id), "name": guild.name, "icon": guild.icon.url if guild.icon else None,
            "members": guild.member_count or 0, "bots": sum(m.bot for m in guild.members),
            "owner": str(owner) if owner else "Unknown", "ownerId": str(guild.owner_id),
            "text": len(guild.text_channels), "voice": len(guild.voice_channels), "roles": len(guild.roles) - 1,
            "boosts": guild.premium_subscription_count, "created": int(guild.created_at.timestamp()),
            "joined": int(guild.me.joined_at.timestamp()) if guild.me.joined_at else 0})
    return result


async def act(bot, guild, user_id, action):
    """Returns the message for the owner, or None if the person isn't the owner."""
    if str(user_id) not in await owner_ids(bot):  # checked here too, never trust the website alone
        return None
    if action == "invite":
        link, note = await server_invite(guild)
        return f"{guild.name}: {link} {note}" if link else note
    if action not in ("leave", "blacklist"):
        return "Unknown action."
    name = discord.utils.escape_markdown(guild.name)
    if action == "blacklist":
        bot.blacklist.add(guild.id, "server", "", guild.name)
        await notify_server(bot, guild)
        await post_bot_ban(bot, "blacklist", "Server banned from the bot",
                           fields=[("Server", f"{name}\n`{guild.id}`")])
    else:
        await send_farewell(bot, guild)
    try:
        await guild.leave()
    except discord.HTTPException:
        return f"I couldn't leave {guild.name}."
    return f"Left {guild.name}" + (" and blacklisted it." if action == "blacklist" else ".")


def blacklist(bot):
    return [{"id": str(target), "kind": kind, "reason": reason or "", "name": bot.blacklist.names.get(target, "")}
            for target, (kind, reason) in bot.blacklist.entries.items()]


async def change_blacklist(bot, user_id, data, allowed=False):
    """Add or remove a user or server. Returns the message for whoever asked.

    allowed: the caller already checked this person, as report decisions do for moderators."""
    if not allowed and str(user_id) not in await owner_ids(bot):
        return None
    target, kind, action = parse_id(data.get("target", "")), data.get("kind"), data.get("do")
    if target is None or kind not in ("user", "server"):
        return "Enter a valid ID (15 to 20 digits)."
    entry = bot.blacklist.entries.get(target)
    if action == "remove":
        if not bot.blacklist.remove(target):
            return "That ID isn't blacklisted."
        if entry[0] == "user":
            await notify_unblocked(bot, target)
            details = {"target": bot.get_user(target) or discord.Object(target)}
        else:
            details = {"fields": [("Server", f"`{target}`")]}
        await post_bot_ban(bot, "unblacklist", "Bot ban lifted", **details)
        return "Removed from the blacklist."
    if action != "add":
        return "Unknown action."
    if entry:
        return "That ID is already blacklisted."
    if target == bot.user.id or str(target) in await owner_ids(bot):
        return "You can't blacklist the bot or its owner."
    reason = data.get("reason", "").strip()[:100]
    if kind == "user":
        try:
            name = str(bot.get_user(target) or await bot.fetch_user(target))
        except discord.HTTPException:
            return "No Discord user has that ID."
        bot.blacklist.add(target, kind, reason, name)
        await notify_user(bot, target)
        await post_bot_ban(bot, "blacklist", "User banned from the bot",
                           target=bot.get_user(target) or discord.Object(target), reason=reason)
        return f"{name} can no longer use the bot."
    guild = bot.get_guild(target)
    name = guild.name if guild else ""
    bot.blacklist.add(target, kind, reason, name)
    await post_bot_ban(bot, "blacklist", "Server banned from the bot",
                       fields=[("Server", f"{discord.utils.escape_markdown(name) or 'Unknown'}\n`{target}`")],
                       reason=reason)
    if guild:
        await notify_server(bot, guild)
        try:
            await guild.leave()
        except discord.HTTPException:
            return f"Blacklisted, but I couldn't leave {name}."
    return f"{name or target} is blacklisted."
