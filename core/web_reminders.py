"""Reminders shown and managed on the website."""
import sqlite3
import time
from contextlib import closing

from commands.economy.reminders import REMINDER_COMMANDS
from commands.utility.remind import MAX_TEXT, MAX_WAIT, MAX_WAITING
from core.durations import parse_duration


def state(bot):
    personal, games = bot.get_cog("Remind"), bot.get_cog("Reminders")
    users = {}

    def entry(user_id):
        return users.setdefault(str(user_id), {"personal": [], "off": [], "pending": {}})

    if personal:
        for number, user_id, text, due, dm in personal.store._run(
                "SELECT id, user_id, text, due, dm FROM reminders ORDER BY due"):
            entry(user_id)["personal"].append({"id": number, "text": text, "due": due, "dm": bool(dm)})
    if games:
        with closing(sqlite3.connect(games.store.path)) as db:
            for user_id, command in db.execute("SELECT user_id, command FROM reminder_prefs WHERE enabled = 0"):
                entry(user_id)["off"].append(command)
            for user_id, command, ready in db.execute("SELECT user_id, command, ready_at FROM pending_reminders"):
                entry(user_id)["pending"][command] = ready
    # Only channels everyone can see, so the website never reveals a private one
    channels = {str(guild.id): [{"id": str(c.id), "name": c.name} for c in guild.text_channels
                                if c.permissions_for(guild.default_role).view_channel
                                and c.permissions_for(guild.default_role).send_messages]
                for guild in bot.guilds}
    return {"users": users, "channels": channels}


def change(bot, guild, kind, data):
    """Make one change for the signed-in member. Returns a message for them."""
    member = guild.get_member(int(data["by"]))
    if member is None:
        return "You're no longer in this server."
    if kind == "reminder_pref":
        if data["command"] not in REMINDER_COMMANDS:
            return "Unknown reminder."
        bot.get_cog("Reminders").store.set_enabled(member.id, data["command"], data["enabled"] == "1")
        return "Saved."
    store = bot.get_cog("Remind").store
    if kind == "reminder_remove":
        return "Reminder cancelled." if store.remove(int(data["id"]), member.id) else "That reminder is gone."
    seconds, text = parse_duration(data["duration"].strip()), data["text"].strip()
    if seconds is None or seconds > MAX_WAIT:
        return "Use a duration such as 10m, 2h or 3d, up to 365 days."
    if not text:
        return "Write what to remind you of."
    if len(store.of(member.id)) >= MAX_WAITING:
        return f"You can have {MAX_WAITING} waiting. Cancel one first."
    channel = None
    if data["where"] != "dm":
        channel = guild.get_channel(int(data["where"]))
        if channel is None or not channel.permissions_for(member).send_messages:
            return "You can't post in that channel."
    number = store.add(member.id, channel.id if channel else 0, text[:MAX_TEXT], time.time() + seconds)
    if channel is None:
        store.set_dm(number, member.id, True)
    return "Reminder set."
