"""Moderation settings on the website. Uses each cog's own store so changes apply at once."""
from commands.moderation.logs import KINDS, PUBLIC_KINDS, MAX_LOG_CHANNELS, usable


def state(bot, guild):
    logs, spam, raid = (bot.get_cog(name) for name in ("ModLog", "AntiSpam", "Raid"))
    result = {}
    if logs:
        off = logs.store.disabled_logs(guild.id)
        targets = []
        for channel, shows in logs.store.log_targets(guild.id).items():
            skipped = off | logs.store.channel_off(guild.id, channel)
            if shows != "all":
                skipped |= {kind for kind in KINDS if (kind in PUBLIC_KINDS) != (shows == "public")}
            targets.append({"channel": str(channel), "off": sorted(skipped)})
        result["logs"] = {"targets": targets, "kinds": list(KINDS)}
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
            if channel is None or not usable(channel, guild):
                return "Pick text channels where Flipsy can view, send messages and embed links."
            if channel.id in targets:
                return "Each log channel can only be listed once."
            targets[channel.id] = [name for name in KINDS if data.get(f"kind{slot}_{name}") == "on"]
            if not targets[channel.id]:
                return f"Pick at least one thing to send to #{channel.name}."
        cog.store.clear_log_channels(guild.id)
        for channel_id, chosen in targets.items():
            public = [name in PUBLIC_KINDS for name in chosen]
            cog.store.add_log_channel(guild.id, channel_id,
                                      "public" if all(public) else "all" if any(public) else "private")
            for name in KINDS:
                if name not in chosen:
                    cog.store.skip_in_channel(guild.id, channel_id, name)
        if targets:  # the choices are per channel now, so lift any server-wide switch
            for name in KINDS:
                cog.store.set_log_enabled(guild.id, name, True)
    return None
