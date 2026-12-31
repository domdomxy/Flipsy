"""The Boomer bot: startup, slash command sync and status rotation."""
import asyncio
import datetime
import logging
import time
from collections import Counter
from itertools import cycle

import discord
from discord.ext import commands, tasks

from .blacklist import Blacklist, BoomerTree
from .config import EXTENSIONS
from .prefixes import PrefixStore
from .ratelimit import RateLimit
from .visibility import is_private
from .website import suggest_website, browse_link, website_link, with_link

logger = logging.getLogger(__name__)

ACTIVITIES = (
    discord.Game(name="over your server"),
    discord.Activity(type=discord.ActivityType.watching, name="the community"),
    discord.Activity(type=discord.ActivityType.listening, name="your commands"),
    discord.Activity(type=discord.ActivityType.competing, name="for the best server"),
)


class BoomerContext(commands.Context):
    replied = False  # the website link goes on the first successful answer only

    async def send(self, *args, **kwargs):
        # Warnings and errors ask to be ephemeral; they shouldn't carry a link.
        if not self.replied and not kwargs.get("ephemeral"):
            link = website_link(self)
            if not link and (kwargs.get("embed") or isinstance(kwargs.get("view"), discord.ui.LayoutView)):
                link = browse_link(self)
            if link:
                args, kwargs = with_link(link, args, kwargs)
        self.replied = True
        # core.visibility decides which slash replies are private; prefix replies are always public.
        if self.interaction is not None:
            kwargs.setdefault("ephemeral", is_private(self.command))
        return await super().send(*args, **kwargs)

    async def defer(self, *, ephemeral=False):
        # A deferred reply keeps this visibility, so it follows the same rule as send.
        # Discord allows one acknowledgement, so a command and its helpers may both ask for it.
        if self.interaction is not None and self.interaction.response.is_done():
            return
        await super().defer(ephemeral=is_private(self.command))


class Boomer(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        super().__init__(
            command_prefix=lambda bot, message: bot.prefixes.get(message.guild),
            intents=intents,
            help_command=None,
            tree_cls=BoomerTree,
        )
        self.prefixes = PrefixStore()
        self.blacklist = Blacklist()
        self.rate_limit = RateLimit()
        # call_once: counted once per command, for prefix and slash alike
        self.add_check(self.check_rate, call_once=True)
        self.launch_time = datetime.datetime.now(datetime.timezone.utc)
        self._activities = cycle(ACTIVITIES)

    def check_rate(self, ctx):
        self.rate_limit.hit(ctx.author.id)
        return True

    async def process_commands(self, message):
        # Silent, so a blacklisted user can't use the bot to spam a channel.
        if not self.blacklist.blocks(message.author, message.guild):
            await super().process_commands(message)

    async def get_context(self, origin, *, cls=BoomerContext):
        return await super().get_context(origin, cls=cls)

    async def setup_hook(self):
        started = time.perf_counter()
        self.add_listener(suggest_website, "on_command_completion")
        for extension in EXTENSIONS:
            await self.load_extension(extension)
            logger.debug("Loaded %s", extension)
        groups = Counter(extension.split(".")[1] for extension in EXTENSIONS if extension.startswith("commands."))
        logger.info("Loaded %d extensions in %.1fs", len(EXTENSIONS), time.perf_counter() - started)
        logger.info("  %s", ", ".join(f"{group} {count}" for group, count in sorted(groups.items())))

        try:
            synced = await self.sync_commands()
            logger.info(f"Synced {len(synced)} slash command(s)")
        except discord.HTTPException as error:
            logger.warning(f"Slash command sync failed: {error}")

        self.rotate_activity.start()
        from .web_sync import WebSync  # imports the cogs' helpers, so only once they are loaded
        self.web_sync = asyncio.create_task(WebSync(self).run())
        self.prefix_sync = asyncio.create_task(self.prefixes.sync_forever())

    async def sync_commands(self):
        """Sync slash commands without deleting the Activity's "Launch" command.

        Enabling Activities adds that command, and Discord rejects a sync that leaves it out.
        """
        existing = await self.http.get_global_commands(self.application_id)
        entry_points = [
            {key: value for key, value in command.items()
             if key not in ("application_id", "version") and value is not None}
            for command in existing if command.get("type") == 4
        ]
        if not entry_points:
            return await self.tree.sync()
        payload = [command.to_dict(self.tree) for command in self.tree.get_commands()]
        return await self.http.bulk_upsert_global_commands(self.application_id, payload + entry_points)

    async def on_ready(self):
        logger.info(f"Online as {self.user} (ID {self.user.id}) in {len(self.guilds)} server(s). Ctrl+C to stop.")

    @tasks.loop(seconds=20)
    async def rotate_activity(self):
        await self.change_presence(activity=next(self._activities), status=discord.Status.online)

    @rotate_activity.before_loop
    async def before_rotate_activity(self):
        await self.wait_until_ready()
