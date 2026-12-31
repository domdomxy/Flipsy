"""Tags: saved messages that anyone can send and moderators manage."""
import re
from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands

from core.placeholders import fill, fill_embed, words
from core.ui import COLORS, reply

from ..catalog import meta
from ..tickets.panel import check_look
from .tags_store import TagStore

MAX_TAGS = 200
MAX_TEXT = 2000  # Discord's limit for a plain message
RESERVED = {"send", "create", "embed", "edit", "delete", "list", "set"}
NO_PINGS = discord.AllowedMentions.none()


def clean_name(name):
    return name.strip().lower()


def is_staff(member):
    permissions = member.guild_permissions
    return (permissions.administrator or permissions.manage_guild
            or permissions.manage_messages or permissions.moderate_members)


def may_use(member, options):
    return not options.get("staff") or is_staff(member)


def is_embed(title, options):
    return bool(title or set(options) - {"staff"})


def tag_message(title, content, options, guild=None, member=None, channel=None):
    """Keyword arguments that send a tag."""
    if not is_embed(title, options):
        return {"content": fill(content, words(guild, member, channel))[:2000], "allowed_mentions": NO_PINGS}
    embed = discord.Embed(title=title or None, description=content, url=options.get("url"),
                          color=int(options["color"], 16) if "color" in options else COLORS["brand"])
    if "author" in options or "authoricon" in options:
        embed.set_author(name=options.get("author", "\u200b"), icon_url=options.get("authoricon"))
    if "footer" in options or "footericon" in options:
        embed.set_footer(text=options.get("footer", "\u200b"), icon_url=options.get("footericon"))
    if "image" in options:
        embed.set_image(url=options["image"])
    if "thumbnail" in options:
        embed.set_thumbnail(url=options["thumbnail"])
    for field in options.get("fields", []):
        embed.add_field(name=field["name"] or "\u200b", value=field["value"] or "\u200b", inline=field["inline"])
    return {"embed": fill_embed(embed, guild, member, channel), "allowed_mentions": NO_PINGS}


def split_embed(text):
    """("Title", "Body") from "Title | Body", or None when it isn't written that way."""
    title, separator, body = text.partition("|")
    title, body = title.strip(), body.strip()
    if not separator or not title or not body or len(title) > 256:
        return None
    return title, body


class Tags(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = TagStore()

    async def missing(self, ctx, name):
        await reply(ctx, "Tag not found", f"There is no tag called `{discord.utils.escape_markdown(name)}`.",
                    "warning")

    @commands.hybrid_group(fallback="send", invoke_without_command=True, **meta("tag"))
    @commands.guild_only()
    @app_commands.describe(name="Tag to send")
    async def tag(self, ctx, name: str):
        tag = self.store.tag(ctx.guild.id, clean_name(name))
        if tag is None:
            await self.missing(ctx, name)
            return
        if not may_use(ctx.author, tag[2]):
            await reply(ctx, "Staff only", "Only staff can use this tag.", "warning")
            return
        await ctx.send(**tag_message(*tag, guild=ctx.guild, member=ctx.author, channel=ctx.channel))

    @tag.command(name="list", **meta("tag list"))
    @commands.guild_only()
    async def tag_list(self, ctx):
        names = self.store.tag_names(ctx.guild.id)
        text = "  ".join(f"`{name}`" for name in names)
        if len(text) > 4000:
            text = text[:4000].rsplit("  ", 1)[0] + " …"
        await reply(ctx, "Tags", text or "No tags yet.", "brand")

    @tag.autocomplete("name")
    async def name_autocomplete(self, interaction, current: str):
        names = self.store.tag_names(interaction.guild_id)
        return [app_commands.Choice(name=n, value=n) for n in names if current.lower() in n][:25]


async def setup(bot):
    await bot.add_cog(Tags(bot))
