"""Announce new posts from followed accounts."""
import json
import logging

import discord
from discord.ext import commands, tasks

from core.ui import reply

from ..catalog import meta
from .follows_feed import MAX_FOLLOWS, PLATFORMS, FollowStore, latest, new_session, resolve

logger = logging.getLogger(__name__)


class Follows(commands.Cog):
    def __init__(self, bot):
        self.bot, self.store = bot, FollowStore()

    async def cog_load(self):
        self.check.start()

    async def cog_unload(self):
        self.check.cancel()

    async def add(self, guild, platform, text, channel, role):
        """Follow an account. Returns why it was refused, or None."""
        if platform not in PLATFORMS:
            return "That platform can't be followed."
        if channel is None:
            return "Choose a channel first."
        allowed = channel.permissions_for(guild.me)
        if not (allowed.view_channel and allowed.send_messages and allowed.embed_links):
            return f"Flipsy needs to view, send and embed links in #{channel.name}."
        if role and (role.is_default() or not (role.mentionable or allowed.mention_everyone)):
            return "Flipsy can't mention that role. Make it mentionable first."
        if len(self.store.all(guild.id)) >= MAX_FOLLOWS:
            return f"A server can follow up to {MAX_FOLLOWS} accounts."
        try:
            async with new_session() as session:
                account = await resolve(session, platform, text)
                _, posts = await latest(session, platform, account)
        except ValueError as error:
            return str(error)
        except Exception:
            logger.info("Could not follow %s %r", platform, text, exc_info=True)
            return "That account can't be read. Check the name and try again."
        # posts that already exist are not announced
        self.store.add(guild.id, platform, account, channel.id, role.id if role else 0, [p["id"] for p in posts])

    def listing(self, guild_id):
        return [{"id": f["id"], "platform": f["platform"], "account": f["account"],
                 "channel": str(f["channel_id"]), "role": str(f["role_id"] or "")} for f in self.store.all(guild_id)]

    @tasks.loop(minutes=5)
    async def check(self):
        async with new_session() as session:
            for follow in self.store.all():
                try:
                    await self.announce(session, follow)
                except Exception:  # one broken account must not stop the others
                    logger.warning("Follow %s failed", follow["id"], exc_info=True)

    async def announce(self, session, follow):
        channel = self.bot.get_channel(follow["channel_id"])
        if channel is None:
            return
        name, posts = await latest(session, follow["platform"], follow["account"])
        seen = json.loads(follow["seen"])
        if follow["platform"] == "github":  # its feed title doesn't name the account
            name = follow["account"]
        role = channel.guild.get_role(follow["role_id"])
        verb = "is live" if follow["platform"] == "twitch" else "posted something new"
        for post in [p for p in posts if p["id"] not in seen][-3:]:
            url = post["url"] if post["url"].startswith("http") else None
            color = {"youtube": 0xFF0033, "twitch": 0x9146FF, "github": 0x6E7681, "rss": 0xF26522}[follow["platform"]]
            embed = discord.Embed(title=post["title"][:256], url=url, color=color, timestamp=discord.utils.utcnow())
            embed.set_author(name=f"{name or PLATFORMS[follow['platform']]} {verb}"[:256])
            embed.set_footer(text=PLATFORMS[follow["platform"]])
            if follow["platform"] == "youtube":
                video = post["id"].rsplit(":", 1)[-1]
                embed.set_image(url=f"https://i.ytimg.com/vi/{video}/hqdefault.jpg")
            view = discord.utils.MISSING
            if url and len(url) <= 512:
                view = discord.ui.View(timeout=None)
                label = {"youtube": "Watch", "twitch": "Watch live"}.get(follow["platform"], "Open post")
                view.add_item(discord.ui.Button(label=label, url=url))
            await channel.send(content=role.mention if role else None, embed=embed, view=view,
                               allowed_mentions=discord.AllowedMentions(everyone=False, users=False, roles=[role] if role else False))
            seen.append(post["id"])
            self.store.saw(follow["id"], seen)

    @check.before_loop
    async def ready(self):
        await self.bot.wait_until_ready()

    @commands.hybrid_group(name="follow", fallback="list", **meta("follow"))
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def follow(self, ctx):
        lines = [f"`{f['id']}` {PLATFORMS[f['platform']]}: {f['account']} in <#{f['channel_id']}>"
                 for f in self.store.all(ctx.guild.id)]
        await reply(ctx, "Followed accounts", "\n".join(lines) or "This server follows no accounts yet.")

    @follow.command(name="add", **meta("follow add"))
    @commands.has_guild_permissions(manage_guild=True)
    async def follow_add(self, ctx, platform: str, account: str, channel: discord.TextChannel, role: discord.Role = None):
        await ctx.defer()
        problem = await self.add(ctx.guild, platform.lower(), account, channel, role)
        await reply(ctx, "Follow", problem or f"New posts will be announced in {channel.mention}.",
                    "warning" if problem else "success")

    @follow.command(name="remove", **meta("follow remove"))
    @commands.has_guild_permissions(manage_guild=True)
    async def follow_remove(self, ctx, number: int):
        found = self.store.remove(ctx.guild.id, number)
        await reply(ctx, "Follow", "Stopped following it." if found else "No followed account has that number.",
                    "success" if found else "warning")


async def setup(bot):
    await bot.add_cog(Follows(bot))
