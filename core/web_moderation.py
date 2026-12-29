"""Moderation settings on the website. Uses each cog's own store so changes apply at once."""
from commands.moderation.logs import KINDS, MAX_LOG_CHANNELS, usable


def state(bot, guild):
    logs, spam, raid = (bot.get_cog(name) for name in ("ModLog", "AntiSpam", "Raid"))
    result = {}
    if logs:
        result["logs"] = {
            "targets": [{"channel": str(c), "shows": s} for c, s in logs.store.log_targets(guild.id).items()],
            "kinds": list(KINDS), "off": sorted(logs.store.disabled_logs(guild.id))}
    if spam:
        settings = spam.store.settings(guild.id)
        result["antispam"] = {key: settings[key] for key in ("enabled", "messages", "seconds", "timeout")}
    if raid:
        result["antiraid"] = {"days": (raid.store.min_age(guild.id) or 0) // 86400}
    return result


def number(text, low, high):
    return int(text) if text.isdecimal() and low <= int(text) <= high else None


def save(bot, guild, kind, data):
    """Returns a message if the change was refused."""
    cog = bot.get_cog({"modlog_save": "ModLog", "antispam_save": "AntiSpam", "antiraid_save": "Raid"}[kind])
    if cog is None:
        return "That feature isn't running."
    if kind == "antiraid_save":
        days = number(data.get("days", ""), 0, 365)
        if days is None:
            return "Use 0 to 365 days."
        cog.store.set_min_age(guild.id, days * 86400 or None)
    elif kind == "antispam_save":
        messages = number(data.get("messages", ""), 3, 20)
        seconds = number(data.get("seconds", ""), 2, 60)
        minutes = number(data.get("minutes", ""), 1, 40320)
        if None in (messages, seconds, minutes):
            return "Use 3 to 20 messages, 2 to 60 seconds and a timeout of 1 to 40320 minutes."
        cog.store.update(guild.id, enabled=data.get("enabled") == "on", messages=messages,
                         seconds=seconds, timeout=minutes * 60)
    else:
        targets = {}
        for slot in range(MAX_LOG_CHANNELS):
            chosen = data.get(f"channel{slot}")
            if not chosen:
                continue
            channel = guild.get_channel(int(chosen))
            shows = data.get(f"shows{slot}")
            if channel is None or not usable(channel, guild) or shows not in ("all", "public", "private"):
                return "Pick text channels where Flipsy can view, send messages and embed links."
            targets[channel.id] = shows
        cog.store.clear_log_channels(guild.id)
        for channel_id, shows in targets.items():
            cog.store.add_log_channel(guild.id, channel_id, shows)
        for name in KINDS:
            cog.store.set_log_enabled(guild.id, name, data.get(f"kind_{name}") == "on")
    return None
