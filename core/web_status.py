"""The heartbeat behind the website's status page."""
import math
import platform
import time
from collections import deque

import discord

EVERY = 30  # seconds between heartbeats


class Status:
    def __init__(self):
        self.pings = deque(maxlen=60)  # (unix time, milliseconds): the last half hour, since this start
        self.next = 0

    def due(self):
        if time.monotonic() < self.next:
            return False
        self.next = time.monotonic() + EVERY
        return True

    def read(self, bot):
        now = int(time.time())
        # latency is nan or inf until Discord answers the first heartbeat
        ping = round(bot.latency * 1000) if math.isfinite(bot.latency) else None
        if ping is not None:
            self.pings.append((now, ping))
        return {
            "updated": now,
            "since": int(bot.launch_time.timestamp()),
            "ping": ping,
            "pings": list(self.pings),
            "servers": len(bot.guilds),
            "members": sum(guild.member_count or 0 for guild in bot.guilds),
            "commands": sum(not command.hidden for command in bot.commands),
            "voice": len(bot.voice_clients),
            "library": f"discord.py {discord.__version__}",
            "python": platform.python_version(),
        }
