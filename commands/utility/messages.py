"""Send and edit messages as Flipsy, the Discord side of the dashboard's Send a message page."""
import io
import json

import discord
from discord import app_commands
from discord.ext import commands

from core import web_posts
from core.ui import reply

from ..catalog import meta
from .tags import split_embed

admin = commands.has_guild_permissions(manage_guild=True)


class Messages(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def answer(self, ctx, problem, done):
        await reply(ctx, "Not sent" if problem else done, problem or f"{done}.", "warning" if problem else "success")

    @commands.hybrid_group(name="message", invoke_without_command=True, **meta("message"))
    @app_commands.default_permissions(manage_guild=True)
    @commands.guild_only()
    @admin
    async def message(self, ctx):
        prefix = ctx.clean_prefix
        await reply(ctx, "Messages", f"`{prefix}message send #channel Hello`\n"
                    f"`{prefix}message embed #channel Title | Text`\n"
                    f"`{prefix}message edit <message link> New text`\n"
                    f"`{prefix}message source <message link>`", "brand")

    @message.command(name="send", **meta("message send"))
    @commands.guild_only()
    @admin
    async def send(self, ctx, channel: discord.TextChannel, *, text: str):
        text = text.replace("\\n", "\n")  # slash options can't hold real line breaks
        problem = await web_posts.deliver(ctx.guild, ctx.author, channel, None, "text", text)
        await self.answer(ctx, problem, "Message sent")

    @message.command(name="embed", **meta("message embed"))
    @commands.guild_only()
    @admin
    async def embed(self, ctx, channel: discord.TextChannel, *, text: str):
        text = text.replace("\\n", "\n")
        title, body = split_embed(text) or ("", text)
        problem = await web_posts.deliver(ctx.guild, ctx.author, channel, None, "embed", body, title,
                                          {"color": "5865f2"})
        await self.answer(ctx, problem, "Embed sent")

    @message.command(name="edit", **meta("message edit"))
    @commands.guild_only()
    @admin
    async def edit(self, ctx, link: str, *, text: str):
        """Changes the words and keeps the rest of an embed as it was."""
        await ctx.defer(ephemeral=True)  # a bare ID means searching the channels
        channel = None
        parts = link.split("/")
        if len(parts) > 2 and parts[-2].isdigit():
            channel = ctx.guild.get_channel(int(parts[-2]))
        channel, old, problem = await web_posts.find(ctx.guild, ctx.author, channel, link)
        if not problem:
            now, text = web_posts.draft_of(old), text.replace("\\n", "\n")
            title = now["title"]
            if now["mode"] == "embed":
                title, text = split_embed(text) or (title, text)
            problem = await web_posts.deliver(ctx.guild, ctx.author, channel, old, now["mode"], text, title,
                                              now["options"])
        await self.answer(ctx, problem, "Message updated")


    @message.command(name="source", **meta("message source"))
    @commands.guild_only()
    @admin
    async def source(self, ctx, link: str = None):
        await ctx.defer(ephemeral=True)
        replied = ctx.message.reference if ctx.interaction is None else None
        if not link and replied:
            link = f"{replied.channel_id}-{replied.message_id}"
        if not link:
            return await reply(ctx, "Message source", "Give a message link or ID, or reply to the message.", "warning")
        try:
            found = await commands.MessageConverter().convert(ctx, link)
        except commands.BadArgument:
            found = None
        # Only this server, and only what the member can read themselves
        allowed = found and found.guild == ctx.guild and found.channel.permissions_for(ctx.author)
        if not allowed or not (allowed.view_channel and allowed.read_message_history):
            return await reply(ctx, "Message source", "I can't find that message in a channel you can read.", "warning")
        if not found.embeds:
            return await reply(ctx, "Message source", "That message has no embed.", "warning")

        text = json.dumps(source_of(found), indent=2, ensure_ascii=False)
        if len(text) <= 1900 and "```" not in text:
            await ctx.send(f"```json\n{text}\n```", ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
        else:  # too long for one message, or it would break out of the code block
            file = discord.File(io.BytesIO(text.encode()), filename=f"message-{found.id}.json")
            await ctx.send(file=file, ephemeral=True)


def source_of(message):
    """The message as Discord message JSON, without what Discord adds by itself."""
    embeds = []
    for embed in message.embeds:
        data = embed.to_dict()
        for key in ("type", "flags", "content_scan_version"):
            data.pop(key, None)
        for key in ("author", "footer", "image", "thumbnail"):
            if key in data:
                data[key] = {k: v for k, v in data[key].items() if k in ("name", "url", "icon_url", "text")}
        embeds.append(data)
    return {**({"content": message.content} if message.content else {}), "embeds": embeds}


async def setup(bot):
    await bot.add_cog(Messages(bot))
