"""Announce new posts from followed accounts."""
import json
import logging

import discord
from discord.ext import commands, tasks

from core.ui import reply

from ..catalog import meta
from .follows_feed import EXPECTED, MAX_FOLLOWS, PLATFORMS, explain, FollowStore, latest, new_session, resolve, needs_baseline, unannounced

logger = logging.getLogger(__name__)


def announcement(platform, name, post, url):
    """The embed that announces one new post."""
    name = post.get("name") or name
    if platform == "youtube":
        name = name[:100]
    who = f"**{discord.utils.escape_markdown(name[:100])}**"
    color, headline, line = {
        "youtube": (0xFF0033, "New video", f"{who} just uploaded a video on YouTube."),
        "twitch": (0x9146FF, "Live now", f"{who} is streaming on Twitch. Come say hi!"),
        "github": (0x6E7681, "New activity", f"{who} has something new on GitHub."),
        "rss": (0xF26522, "New post", f"{who} published a new article."),
        "kick": (0x53FC18, "Live now", f"{who} is streaming on Kick. Come say hi!"),
        "bluesky": (0x1185FE, "New post", f"{who} posted on Bluesky."),
        "mastodon": (0x6364FF, "New post", f"{who} posted on Mastodon."),
        "steam": (0x1B2838, "Game news", f"{who} has a new announcement."),
    }[platform]
    # GitHub and YouTube entry text is mostly markup or link lists
    summary = post.get("summary") if platform in ("youtube", "rss", "bluesky", "mastodon", "steam") else ""
    if post.get("sha"):
        headline = "New commit"
        line = f"{who} pushed to **{discord.utils.escape_markdown(post['repo'])}**."
    embed = discord.Embed(title=post["title"][:256], url=url, color=color, timestamp=discord.utils.utcnow(),
                          description=f"{line}\n\n>>> {summary}" if summary else line)
    embed.set_author(name=f"{headline} from {name}"[:256])
    embed.set_footer(text=f"{PLATFORMS[platform]} update")
    if post.get("sha"):
        embed.add_field(name="Commit", value=f"[`{post['sha']}`]({url})" if url else f"`{post['sha']}`")
    if post.get("game"):
        embed.add_field(name="Playing", value=post["game"][:1024])
    if post.get("viewers") is not None:
        embed.add_field(name="Watching", value=f"{post['viewers']:,}")
    if platform == "youtube":
        embed.set_image(url=f"https://i.ytimg.com/vi/{post['id'].rsplit(':', 1)[-1]}/hqdefault.jpg")
    elif post.get("image"):
        embed.set_image(url=post["image"])
    return embed


class Follows(commands.Cog):
    def __init__(self, bot):
        self.bot, self.store = bot, FollowStore()
        self.checked = {}  # follow id: what the last check found

    async def cog_load(self):
        self.check.start()

    async def cog_unload(self):
        self.check.cancel()

    async def add(self, guild, platform, text, channel, role, follow_id=None):
        """Follow an account, or change follow_id. Returns why it was refused, or None."""
        old = None
        if follow_id is not None:
            old = next((f for f in self.store.all(guild.id) if f["id"] == follow_id), None)
            if old is None:
                return "That follow no longer exists."
            platform = old["platform"]
        if platform not in PLATFORMS:
            return "That platform can't be followed."
        if channel is None:
            return "Choose a channel first."
        allowed = channel.permissions_for(guild.me)
        if not (allowed.view_channel and allowed.send_messages and allowed.embed_links):
            return f"Flipsy needs to view, send and embed links in #{channel.name}."
        if role and (role.is_default() or not (role.mentionable or allowed.mention_everyone)):
            return "Flipsy can't mention that role. Make it mentionable first."
        if old is None and len(self.store.all(guild.id)) >= MAX_FOLLOWS:
            return f"A server can follow up to {MAX_FOLLOWS} accounts."
        role_id = role.id if role else 0
        if old and text.strip() == old["account"]:  # same account: keep what was already announced
            self.store.change(follow_id, old["account"], channel.id, role_id, json.loads(old["seen"]))
            return None
        try:
            async with new_session() as session:
                account = await resolve(session, platform, text)
                _, posts = await latest(session, platform, account)
        except EXPECTED as error:
            logger.info("Could not follow %s %r: %s", platform, text, error)
            return explain(error, platform, text)
        except Exception:
            logger.warning("Could not follow %s %r", platform, text, exc_info=True)
            return "That account can't be read. Check the name and try again."
        # posts that already exist are not announced
        seen = [p["id"] for p in posts]
        if old:
            self.store.change(follow_id, account, channel.id, role_id, seen)
        else:
            self.store.add(guild.id, platform, account, channel.id, role_id, seen)

    def listing(self, guild_id):
        return [{"id": f["id"], "platform": f["platform"], "account": f["account"],
                 "channel": str(f["channel_id"]), "role": str(f["role_id"] or "")} for f in self.store.all(guild_id)]

    @tasks.loop(minutes=5)
    async def check(self):
        async with new_session() as session:
            for follow in self.store.all():
                try:
                    await self.announce(session, follow)
                except EXPECTED as error:  # deleted account or site down: one line is enough
                    logger.warning("Follow %s (%s %s) skipped: %s", follow["id"], follow["platform"], follow["account"], error)
                except Exception:  # one broken account must not stop the others
                    logger.warning("Follow %s failed", follow["id"], exc_info=True)

    async def announce(self, session, follow):
        channel = self.bot.get_channel(follow["channel_id"])
        if channel is None:
            logger.warning("Follow %s skipped: channel %s was not found", follow["id"], follow["channel_id"])
            return
        name, posts = await latest(session, follow["platform"], follow["account"])
        seen = json.loads(follow["seen"])
        # GitHub follows saved from the old profile feed: start from the current commits, post nothing old
        if follow["platform"] == "github" and seen and not any(key.startswith("github:") for key in seen):
            self.store.saw(follow["id"], [p["id"] for p in posts])
            return
        role = channel.guild.get_role(follow["role_id"])
        new = unannounced(follow["platform"], posts, seen)
        if follow["platform"] == "youtube":
            source = "Videos page" if posts and posts[0].get("fallback") else "feed"
            found = f"“{name}”: {len(posts)} video(s) in the {source}, {len(new)} new"
            if self.checked.get(follow["id"]) != found:  # said once, then only when it changes
                self.checked[follow["id"]] = found
                logger.info("YouTube %s %s", follow["account"], found)
        if needs_baseline(posts, seen):
            self.store.saw(follow["id"], seen + [p["id"] for p in posts])  # a starting point for next time
            return
        for post in new:
            url = post["url"] if post["url"].startswith("http") else None
            embed = announcement(follow["platform"], name or PLATFORMS[follow["platform"]], post, url)
            view = discord.utils.MISSING
            if url and len(url) <= 512:
                view = discord.ui.View(timeout=None)
                label = {"youtube": "Watch", "twitch": "Watch live", "kick": "Watch live"}.get(follow["platform"], "View commit" if post.get("sha") else "Open post")
                view.add_item(discord.ui.Button(label=label, url=url))
            await channel.send(content=role.mention if role else None, embed=embed, view=view,
                               allowed_mentions=discord.AllowedMentions(everyone=False, users=False, roles=[role] if role else False))
            seen.append(post["id"])
            self.store.saw(follow["id"], seen)
            logger.info("Announced %s from %s %s", post["id"], follow["platform"], follow["account"])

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
