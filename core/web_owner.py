"""The website's bot owner area: the same list and actions as !servers."""
import discord

from commands.moderation.logs import post_bot_ban
from commands.utility.blacklist_notice import notify_server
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
