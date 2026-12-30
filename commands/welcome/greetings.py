"""Welcome, farewell and welcome DM messages, edited on the website."""
import logging

import discord
from discord.ext import commands

from core.gates import command_keys, is_enabled
from core.placeholders import fill, fill_embed, words
from core.ui import reply
from core.website import dashboard

from ..catalog import meta
from .store import KINDS, GreetingStore

logger = logging.getLogger(__name__)

TITLES = {"join": "Welcome message", "leave": "Farewell message", "dm": "Welcome DM"}


def render(data, member, channel=None):
    """Keyword arguments for send(), with the variables filled in."""
    mentions = discord.AllowedMentions(everyone=False, roles=False, users=True)
    if data.get("mode") != "embed":
        found = words(member.guild, member, channel)
        return {"content": fill(data.get("content", ""), found)[:2000], "allowed_mentions": mentions}
    look = data.get("options", {})
    embed = discord.Embed(title=data.get("title") or None, description=data.get("content") or None,
                          url=look.get("url"), color=int(look.get("color", "5865F2").lstrip("#"), 16))
    if look.get("author"):
        embed.set_author(name=look["author"], icon_url=look.get("authoricon"))
    if look.get("footer") or look.get("footericon"):
        embed.set_footer(text=look.get("footer") or "\u200b", icon_url=look.get("footericon"))
    for field in look.get("fields", []):
        embed.add_field(name=field["name"] or "\u200b", value=field["value"] or "\u200b",
                        inline=field["inline"])
    if look.get("image"):
        embed.set_image(url=look["image"])
    if look.get("thumbnail"):
        embed.set_thumbnail(url=look["thumbnail"])
    return {"embed": fill_embed(embed, member.guild, member, channel), "allowed_mentions": mentions}


class Greetings(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = GreetingStore()

    def enabled(self, guild, kind, channel=None):
        """The command switches also switch the messages themselves."""
        toggles = self.bot.get_cog("Toggles")
        if toggles is None:
            return True
        name = f"greeting {KINDS[kind]}"
        if channel:
            return toggles.allows(channel, name, "welcome")
        return is_enabled(toggles.store.rules(guild.id), command_keys(name, "welcome"), ())

    async def deliver(self, member, kind):
        data = self.store.all(member.guild.id).get(kind)
        if not data or self.bot.blacklist.blocks(guild=member.guild):
            return
        channel = None
        if kind != "dm":
            channel = member.guild.get_channel(int(data.get("channel") or 0))
            if channel is None:
                return
        if not self.enabled(member.guild, kind, channel):
            return
        try:
            await (channel or member).send(**render(data, member, channel))
        except discord.Forbidden:
            logger.debug("Could not send the %s message in %s", kind, member.guild.id)
        except discord.HTTPException as error:
            logger.warning("Could not send the %s message in %s: %s", kind, member.guild.id, error)

    @commands.Cog.listener()
    async def on_member_join(self, member):
        await self.deliver(member, "join")
        if not member.bot:
            await self.deliver(member, "dm")

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        if member.id != self.bot.user.id:
            await self.deliver(member, "leave")

    async def show(self, ctx, kinds):
        saved = self.store.all(ctx.guild.id)
        link = f"<{dashboard(f'{ctx.guild.id}/welcome/join')}>"
        if not any(kind in saved for kind in kinds):
            await reply(ctx, "No messages yet", f"Nothing is set up. Create it on the website: {link}", "warning")
            return
        await ctx.defer()
        for kind in kinds:
            data = saved.get(kind)
            if data is None:
                await ctx.send(f"**{TITLES[kind]}**: not set.")
                continue
            channel = ctx.guild.get_channel(int(data.get("channel") or 0))
            where = "sent as a DM" if kind == "dm" else channel.mention if channel else "channel missing"
            state = "on" if self.enabled(ctx.guild, kind, channel) else "off"
            await ctx.send(f"**{TITLES[kind]}** · {where} · {state}")
            message = render(data, ctx.author, channel)
            message["allowed_mentions"] = discord.AllowedMentions.none()
            await ctx.send(**message)

    @commands.hybrid_group(name="greeting", aliases=["greetings"], invoke_without_command=True, **meta("greeting"))
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def greeting(self, ctx):
        await self.show(ctx, list(KINDS))

    @greeting.command(name="welcome", **meta("greeting welcome"))
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def greeting_welcome(self, ctx):
        await self.show(ctx, ["join"])

    @greeting.command(name="farewell", **meta("greeting farewell"))
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def greeting_farewell(self, ctx):
        await self.show(ctx, ["leave"])

    @greeting.command(name="dm", **meta("greeting dm"))
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def greeting_dm(self, ctx):
        await self.show(ctx, ["dm"])


async def setup(bot):
    await bot.add_cog(Greetings(bot))
