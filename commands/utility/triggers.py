"""Triggers: react or reply when a message contains a phrase."""
import json
import logging
import re
import time

import discord
from discord import app_commands
from discord.ext import commands

from core.placeholders import fill, words
from core.ui import reply

from ..catalog import meta
from .tags import NO_PINGS, clean_name, may_use, tag_message
from .tags_store import TagStore

logger = logging.getLogger(__name__)

MAX_TRIGGERS = 100
MAX_REACTIONS = 3  # per message
REPLY_COOLDOWN = 5  # seconds per channel, so a repeated phrase can't flood it
CUSTOM_EMOJI = re.compile(r"<a?:\w+:\d+>")


def normalize(phrase):
    return " ".join(phrase.lower().split())


def contains(text, phrase):
    """Whole words only: "hi" doesn't match inside "this"."""
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text) is not None


def is_usable_emoji(emoji):
    emoji = emoji.strip()
    return bool(CUSTOM_EMOJI.fullmatch(emoji)) or (bool(emoji) and not emoji.isascii())


class Triggers(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = TagStore()
        self.cache = {}  # guild -> trigger rows, read on every message
        self.last_reply = {}  # channel -> time

    @commands.Cog.listener()
    async def on_triggers_changed(self, guild_id):
        self.cache.pop(guild_id, None)

    def rows(self, guild_id):
        if guild_id not in self.cache:
            self.cache[guild_id] = self.store.triggers(guild_id)
        return self.cache[guild_id]

    @commands.Cog.listener()
    async def on_message(self, message):
        if (message.guild is None or message.author.bot or not message.content
                or self.bot.blacklist.blocks(message.author, message.guild)):
            return
        rows = self.rows(message.guild.id)
        if not rows or (await self.bot.get_context(message)).valid:  # commands don't trigger
            return

        text = normalize(message.content)
        matches = [row for row in rows if contains(text, row[0])]
        for _, _, _, emoji in [row for row in matches if row[1] == "react"][:MAX_REACTIONS]:
            try:
                await message.add_reaction(emoji)
            except discord.HTTPException as error:
                logger.warning(f"Trigger reaction failed: {error}")

        response = next((row for row in matches if row[1] == "respond"), None)
        now = time.monotonic()
        if response is None or now - self.last_reply.get(message.channel.id, -REPLY_COOLDOWN) < REPLY_COOLDOWN:
            return
        _, _, kind, value = response
        here = {"guild": message.guild, "member": message.author, "channel": message.channel}
        if kind == "tag":
            tag = self.store.tag(message.guild.id, value)
            if tag is None or not may_use(message.author, tag[2]):
                return
            answer = tag_message(*tag, **here)
        elif kind == "embed":
            answer = tag_message(**json.loads(value), **here)
        else:
            answer = {"content": fill(value, words(**here))[:2000], "allowed_mentions": NO_PINGS}
        self.last_reply[message.channel.id] = now
        try:
            await message.reply(mention_author=False, **answer)
        except discord.HTTPException as error:
            logger.warning(f"Trigger reply failed: {error}")

    async def add(self, ctx, phrase, action, kind, value):
        phrase = normalize(phrase)
        if not 2 <= len(phrase) <= 100:
            await reply(ctx, "Trigger not saved", "A trigger phrase needs 2 to 100 characters.", "warning")
            return
        rows = self.store.triggers(ctx.guild.id)
        if len(rows) >= MAX_TRIGGERS and not any(row[:2] == (phrase, action) for row in rows):
            await reply(ctx, "Trigger not saved", f"This server already has {MAX_TRIGGERS} triggers.", "warning")
            return
        self.store.save_trigger(ctx.guild.id, phrase, action, kind, value, by=ctx.author.id)
        await self.on_triggers_changed(ctx.guild.id)
        shown = discord.utils.escape_markdown(phrase)
        await reply(ctx, "Trigger saved", f"Trigger saved for “{shown}”.", "success")

    def build_list_embed(self, bot, guild, filter_by="all"):
        from core.ui import build_embed
        rows = sorted(self.store.triggers(guild.id))
        if filter_by != "all":
            rows = [row for row in rows if row[1] == filter_by]
        lines = []
        for phrase, action, kind, value in rows:
            what = {"emoji": f"reacts {value}", "tag": f"sends tag `{value}`",
                    "text": f"replies “{value[:60]}”", "embed": "replies with an embed"}[kind]
            lines.append(f"**{discord.utils.escape_markdown(phrase)}** {what}")
        text = "\n".join(lines)
        if len(text) > 4000:
            text = text[:4000].rsplit("\n", 1)[0] + "\n…"
        titles = {"all": "Triggers", "react": "Triggers (React)", "respond": "Triggers (Reply)"}
        empty = {"all": "No triggers yet.", "react": "No react triggers yet.", "respond": "No reply triggers yet."}
        body = text or empty[filter_by]
        return build_embed(bot, guild, titles[filter_by], body, "brand")

    @commands.hybrid_command(**meta("trigger"))
    @app_commands.default_permissions(manage_guild=True)
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def trigger(self, ctx):
        embed = self.build_list_embed(ctx.bot, ctx.guild)
        await ctx.send(embed=embed)

async def setup(bot):
    await bot.add_cog(Triggers(bot))
