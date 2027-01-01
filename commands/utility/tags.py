"""Tags: saved messages that anyone can send and moderators manage."""
from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands

from core.placeholders import apply_blocks, fill_embed, words
from core.tagscript import Script
from core.ui import COLORS, reply

from ..catalog import meta
from ..tickets.panel import check_look
from .tag_actions import deliver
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
    return bool(title or set(options) - {"staff", "buttons"})


def link_view(buttons):
    """Link buttons shown under a message."""
    view = discord.ui.View(timeout=None)
    for button in buttons[:5]:
        view.add_item(discord.ui.Button(label=button["label"], url=button["url"]))
    return view


def tag_message(title, content, options, *args, **kwargs):
    """Keyword arguments that send a tag, with its link buttons."""
    message = tag_body(title, content, options, *args, **kwargs)
    if options.get("buttons"):
        message["view"] = link_view(options["buttons"])
    return message


def tag_body(title, content, options, guild=None, member=None, channel=None, args="", actions=None,
             target=None, uses=1):
    """Keyword arguments that send a tag. Pass a dict as actions to collect react and delete blocks."""
    found = words(guild, member, channel, target=target)
    found["args"] = found["message"] = args
    found.update({str(n): word for n, word in enumerate(args.split()[:20], 1)})
    found["uses"] = str(uses)
    script = Script(found, {} if actions is None else actions)
    content = script.run(content or "")
    if not is_embed(title, options):
        extra = script.actions.get("embed")
        if not extra:
            return {"content": content[:2000] or "\u200b", "allowed_mentions": NO_PINGS}
        return {"content": content[:2000] or None, "embed": script_embed(extra), "allowed_mentions": NO_PINGS}
    embed = discord.Embed(title=title or None, description=content[:4096], url=options.get("url"),
                          color=int(options["color"].lstrip("#"), 16) if "color" in options else COLORS["brand"])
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
    above = script.run(options.get("above") or "")[:2000]
    embed = fill_embed(embed, guild, member, channel, script=script, description=False)
    message = {"embed": embed, "allowed_mentions": NO_PINGS}
    if above:
        message["content"] = above
    return message


def script_embed(data):
    """The embed built only by {embed(...)} blocks."""
    embed = apply_blocks(discord.Embed(color=COLORS["brand"]), data)
    if not (embed.title or embed.description or embed.fields or embed.image):
        embed.description = "\u200b"
    return embed


async def run_actions(message, actions):
    """{react:…} and {delete} on the message that set the tag off."""
    try:
        for emoji in actions.get("react", []):
            await message.add_reaction(emoji)
        if actions.get("delete"):
            await message.delete()
    except discord.HTTPException:  # unknown emoji or missing permission
        pass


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
    async def tag(self, ctx, name: str, *, args: str = ""):
        tag = self.store.tag(ctx.guild.id, clean_name(name))
        if tag is None:
            await self.missing(ctx, name)
            return
        if not may_use(ctx.author, tag[2]):
            await reply(ctx, "Staff only", "Only staff can use this tag.", "warning")
            return
        name, actions = clean_name(name), {"runnable": True}
        answer = tag_message(*tag, guild=ctx.guild, member=ctx.author, channel=ctx.channel,
                             args=args[:1000], actions=actions, uses=self.store.uses(ctx.guild.id, name) + 1,
                             target=next(iter(ctx.message.mentions), None) if ctx.message else None)
        editor = ctx.guild.get_member(self.store.tag_editor(ctx.guild.id, name) or 0)

        async def send(ephemeral=False, **kwargs):
            await ctx.send(ephemeral=ephemeral, **kwargs)

        if not await deliver(self.bot, ctx.message, answer, actions, member=ctx.author, channel=ctx.channel,
                             editor=editor, send=send):
            return
        self.store.count_use(ctx.guild.id, name)
        if ctx.interaction is not None and not ctx.interaction.response.is_done():
            await ctx.send("Done.", ephemeral=True)
        if ctx.interaction is None:  # there is no message to react to after a slash command
            await run_actions(ctx.message, actions)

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
