"""Followed accounts: where they are stored and how their new posts are read."""
import asyncio
import html
import ipaddress
import json
import logging
import os
import re
import socket
import sqlite3
import xml.etree.ElementTree as ET
from contextlib import closing
from urllib.parse import urljoin, urlsplit

import aiohttp

from core.config import TAGS_DATABASE

logger = logging.getLogger(__name__)

PLATFORMS = {"youtube": "YouTube", "twitch": "Twitch", "github": "GitHub", "rss": "RSS feed",
             "kick": "Kick", "bluesky": "Bluesky", "mastodon": "Mastodon", "steam": "Steam news"}
MAX_FOLLOWS = 15


class FollowStore:
    def __init__(self, path=TAGS_DATABASE):
        self.path = path
        self.run("CREATE TABLE IF NOT EXISTS follows (id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER,"
                 " platform TEXT, account TEXT, channel_id INTEGER, role_id INTEGER, seen TEXT)")

    def run(self, query, values=()):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(query, values).fetchall()]

    def all(self, guild_id=None):
        if guild_id is None:
            return self.run("SELECT * FROM follows")
        return self.run("SELECT * FROM follows WHERE guild_id=? ORDER BY id", (guild_id,))

    def add(self, guild_id, platform, account, channel_id, role_id, seen):
        self.run("INSERT INTO follows (guild_id, platform, account, channel_id, role_id, seen) VALUES (?,?,?,?,?,?)",
                 (guild_id, platform, account, channel_id, role_id, json.dumps(seen)))

    def change(self, follow_id, account, channel_id, role_id, seen):
        self.run("UPDATE follows SET account=?, channel_id=?, role_id=?, seen=? WHERE id=?",
                 (account, channel_id, role_id, json.dumps(seen[-60:]), follow_id))

    def remove(self, guild_id, follow_id):
        found = any(f["id"] == follow_id for f in self.all(guild_id))
        self.run("DELETE FROM follows WHERE guild_id=? AND id=?", (guild_id, follow_id))
        return found

    def saw(self, follow_id, seen):
        self.run("UPDATE follows SET seen=? WHERE id=?", (json.dumps(seen[-60:]), follow_id))


async def fetch(session, url, **options):
    """Download a public page. Anyone who manages a server can type an address,
    so anything on the computer's own network is refused, redirects included."""
    for _ in range(4):
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("Use an https address.")
        found = await asyncio.get_running_loop().getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
        if not all(ipaddress.ip_address(item[4][0]).is_global for item in found):
            raise ValueError("That address isn't on the public internet.")
        async with session.get(url, allow_redirects=False, **options) as response:
            if response.status in (301, 302, 303, 307, 308):
                url = urljoin(url, response.headers.get("Location", ""))
                continue
            response.raise_for_status()
            body = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                body += chunk
                if len(body) > 3_000_000:
                    raise ValueError("That page is too big.")
            return body.decode(response.charset or "utf-8", "replace")
    raise ValueError("Too many redirects.")


def excerpt(text, limit=240):
    """Plain, short preview of a feed entry's own text."""
    text = " ".join(html.unescape(re.sub(r"<[^>]*>", " ", text or "")).split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def parse_feed(text):
    """(feed name, posts oldest first) from RSS or Atom."""
    if "<!DOCTYPE" in text[:2000] or "<!ENTITY" in text:
        raise ValueError("That feed isn't supported.")
    root = ET.fromstring(text.lstrip("\ufeff \r\n\t"))
    for node in root.iter():
        node.tag = node.tag.rsplit("}", 1)[-1]
    channel = root.find("channel")
    feed = channel if channel is not None else root
    entries = [node for node in root.iter() if node.tag in ("item", "entry")]
    if root.tag not in ("rss", "feed", "RDF"):
        raise ValueError("That address isn't an RSS or Atom feed.")
    posts = []
    for entry in entries[:30]:
        link = entry.find("link")
        url = "" if link is None else (link.get("href") or link.text or "").strip()
        key = entry.findtext("guid") or entry.findtext("id") or url
        if key:
            text = next((node.text for node in entry.iter()
                         if node.tag in ("description", "summary", "content") and (node.text or "").strip()), "")
            posts.append({"id": key, "title": (entry.findtext("title") or "New post").strip(), "url": url,
                          "summary": excerpt(text)})
    return (feed.findtext("title") or "").strip(), posts[::-1]


async def twitch(session, login):
    client, secret = os.getenv("TWITCH_CLIENT_ID"), os.getenv("TWITCH_CLIENT_SECRET")
    if not client or not secret:
        raise ValueError("Twitch needs TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET in the bot's .env file.")
    async with session.post("https://id.twitch.tv/oauth2/token", data={
            "client_id": client, "client_secret": secret, "grant_type": "client_credentials"}) as response:
        response.raise_for_status()
        token = (await response.json())["access_token"]
    headers = {"Client-Id": client, "Authorization": f"Bearer {token}"}
    async with session.get("https://api.twitch.tv/helix/users", params={"login": login}, headers=headers) as response:
        response.raise_for_status()
        if not (await response.json())["data"]:
            raise ValueError("That Twitch channel was not found. Check the spelling.")
    async with session.get("https://api.twitch.tv/helix/streams", params={"user_login": login}, headers=headers) as response:
        response.raise_for_status()
        live = (await response.json())["data"]
    return login, [{"id": s["id"], "title": s["title"] or "Live now", "url": f"https://twitch.tv/{login}",
                    "name": s.get("user_name"), "game": s.get("game_name"), "viewers": s.get("viewer_count"),
                    "image": s.get("thumbnail_url", "").replace("{width}", "640").replace("{height}", "360")} for s in live]


async def kick(session, slug):
    client, secret = os.getenv("KICK_CLIENT_ID"), os.getenv("KICK_CLIENT_SECRET")
    if not client or not secret:
        raise ValueError("Kick needs KICK_CLIENT_ID and KICK_CLIENT_SECRET in the bot's .env file.")
    async with session.post("https://id.kick.com/oauth/token", data={
            "client_id": client, "client_secret": secret, "grant_type": "client_credentials"}) as response:
        response.raise_for_status()
        token = (await response.json())["access_token"]
    async with session.get("https://api.kick.com/public/v1/channels", params={"slug": slug},
                           headers={"Authorization": f"Bearer {token}"}) as response:
        response.raise_for_status()
        found = (await response.json()).get("data") or []
    if not found:
        raise ValueError("That Kick channel was not found. Check the spelling.")
    channel = found[0]
    stream = channel.get("stream") or {}
    if not stream.get("is_live"):
        return slug, []
    return slug, [{"id": stream.get("start_time") or "live", "title": channel.get("stream_title") or "Live now",
                   "url": f"https://kick.com/{slug}", "game": (channel.get("category") or {}).get("name"),
                   "viewers": stream.get("viewer_count"), "image": stream.get("thumbnail")}]


async def github(session, user):
    """The newest commit of each recently pushed repository, oldest push first.

    GitHub's profile feed (github.com/name.atom) can be hours behind, so the
    repository list and each repository's commit feed are read instead."""
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    async with session.get(f"https://api.github.com/users/{user}/repos",
                           params={"sort": "pushed", "per_page": "5"}, headers=headers) as response:
        response.raise_for_status()
        repos = await response.json()
    posts = []
    for repo in repos[::-1]:
        try:
            _, commits = parse_feed(await fetch(session, f"https://github.com/{repo['full_name']}/commits.atom"))
        except aiohttp.ClientResponseError as error:
            if error.status in (404, 409):  # empty repository
                continue
            raise
        if commits:
            head = commits[-1]
            posts.append({"id": f"github:{repo['full_name']}:{head['id'].rsplit('/', 1)[-1]}",
                          "title": head["title"], "url": head["url"], "repo": repo["name"],
                          "sha": head["id"].rsplit("/", 1)[-1][:7]})
    return user, posts


async def resolve(session, platform, text):
    """Turn what someone typed into the account to store, or raise ValueError."""
    text = text.strip().rstrip("/")
    if platform == "rss":
        return text
    if platform == "steam":
        found = re.search(r"(?:app/|^)(\d{1,10})(?:/|$)", text)
        if not found:
            raise ValueError("That's not a Steam app ID or store link.")
        return found[1]
    if platform == "mastodon":
        found = (re.fullmatch(r"(?:https://)?([\w.-]+\.\w+)/@(\w+)", text)
                 or re.fullmatch(r"@?(\w+)@([\w.-]+\.\w+)", text))
        if not found:
            raise ValueError("That's not a Mastodon address. Use @name@server or the profile link.")
        server, user = (found[1], found[2]) if "/@" in text else (found[2], found[1])
        return f"{server.lower()}/@{user}"
    name = text.split("?")[0].split("/")[-1].lstrip("@")
    if platform == "bluesky":
        name = name if "." in name or name.startswith("did:") else f"{name}.bsky.social"
        if not re.fullmatch(r"[\w.:-]{3,253}", name):
            raise ValueError("That's not a Bluesky handle.")
        return name.lower()
    if platform == "youtube":
        if re.fullmatch(r"UC[\w-]{22}", name):
            return name
        if not re.fullmatch(r"[\w.-]{3,30}", name):
            raise ValueError("That's not a YouTube handle. Use @name, a channel ID or the channel link.")
        page = await fetch(session, f"https://www.youtube.com/@{name}")
        found = re.search(r'channel_id=(UC[\w-]{22})|"externalId":"(UC[\w-]{22})"', page)
        if not found:
            raise ValueError("That YouTube channel wasn't found.")
        return found[1] or found[2]
    if not re.fullmatch(r"[\w-]{2,39}", name):
        raise ValueError(f"That's not a {PLATFORMS[platform]} username.")
    return name.lower()


def parse_videos_page(text):
    """(channel name, long videos oldest first) from a channel's Videos tab."""
    found = re.search(r"ytInitialData\s*=\s*", text)
    if not found:
        raise ValueError("YouTube's video list couldn't be read.")
    data, _ = json.JSONDecoder().raw_decode(text, found.end())
    videos = {}

    def walk(node):
        if isinstance(node, list):
            for item in node:
                walk(item)
        if not isinstance(node, dict):
            return
        new, old = node.get("lockupViewModel"), node.get("videoRenderer") or node.get("gridVideoRenderer")
        if new and new.get("contentType") == "LOCKUP_CONTENT_TYPE_VIDEO":
            title = new.get("metadata", {}).get("lockupMetadataViewModel", {}).get("title", {}).get("content")
            videos.setdefault(new["contentId"], title)
        elif old and old.get("videoId"):
            videos.setdefault(old["videoId"], old.get("title", {}).get("simpleText") or "".join(
                run.get("text", "") for run in old.get("title", {}).get("runs", [])))
        for value in node.values():
            walk(value)

    walk(data.get("contents", {}))
    channel = data.get("metadata", {}).get("channelMetadataRenderer")
    if not videos and not channel:  # a real channel with no videos yet is fine
        raise ValueError("YouTube's video list couldn't be read.")
    name = (channel or {}).get("title", "")
    return name, [{"id": f"yt:video:{key}", "title": title or "New video", "summary": "", "fallback": True,
                   "url": f"https://www.youtube.com/watch?v={key}"} for key, title in list(videos.items())[:15]][::-1]


async def youtube(session, account):
    async def videos_page():
        return parse_videos_page(await fetch(session, f"https://www.youtube.com/channel/{account}/videos"))

    try:
        name, posts = parse_feed(await fetch(session, f"https://www.youtube.com/feeds/videos.xml?channel_id={account}"))
    except aiohttp.ClientResponseError as error:
        if error.status != 404 and error.status < 500:
            raise
        # YouTube's feed fails for hours at a time, so read the channel page instead
        logger.info("YouTube feed for %s answered %s, reading the Videos page", account, error.status)
        return await videos_page()
    if posts:
        return name, posts
    try:  # the feed can stay empty for a new upload that the channel page already shows
        page_name, page_posts = await videos_page()
    except EXPECTED as error:
        logger.info("YouTube Videos page for %s couldn't be read: %s", account, error)
        return name, posts
    return page_name or name, page_posts


def needs_baseline(posts, seen):
    """The Videos page shares nothing with what was known, so old and new can't be told apart.
    Nothing known at all means the channel had no videos, so every video is new."""
    return bool(seen and posts and posts[0].get("fallback")) and not any(post["id"] in seen for post in posts)


def unannounced(platform, posts, seen):
    """The posts (oldest first) to announce."""
    if platform == "youtube":
        # Only what is newer than the newest known video: the feed and the Videos page list different old ones
        known = [i for i, post in enumerate(posts) if post["id"] in seen]
        if known:
            posts = posts[known[-1] + 1:]
        elif needs_baseline(posts, seen):
            return []
    return [post for post in posts if post["id"] not in seen][-3:]


async def latest(session, platform, account):
    if platform == "youtube":
        return await youtube(session, account)
    if platform == "twitch":
        return await twitch(session, account)
    if platform == "kick":
        return await kick(session, account)
    if platform == "github":
        return await github(session, account)
    url = {"bluesky": f"https://bsky.app/profile/{account}/rss",
           "mastodon": f"https://{account}.rss",
           "steam": f"https://store.steampowered.com/feeds/news/app/{account}/"}.get(platform, account)
    name, posts = parse_feed(await fetch(session, url))
    if platform == "steam" and not posts:
        raise ValueError("No news was found there, so that app ID is not usable. Check it.")
    return name, posts


# Problems with the account or the site, not with the bot
EXPECTED = (ValueError, aiohttp.ClientError, asyncio.TimeoutError, OSError, ET.ParseError)


def explain(error, platform, text):
    """What to tell the person when an account can't be read."""
    what = f"{PLATFORMS[platform]} account “{text.strip()[:80]}”"
    if isinstance(error, ET.ParseError):
        return "That address isn't a readable feed. Check the link."
    if isinstance(error, ValueError):
        return str(error)
    status = getattr(error, "status", None)
    if status in (400, 404, 410):
        return f"The {what} was not found. Check the spelling or paste the profile link."
    if status in (403, 429):
        return f"{PLATFORMS[platform]} is not accepting requests right now. Try again in a few minutes."
    return f"The {what} can't be reached right now. Try again later."


def new_session():
    return aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15),
                                 headers={"User-Agent": "Flipsy/1.0", "Cookie": "CONSENT=YES+1"})
