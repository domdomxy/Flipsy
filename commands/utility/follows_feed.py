"""Followed accounts: where they are stored and how their new posts are read."""
import asyncio
import html
import ipaddress
import json
import os
import re
import socket
import sqlite3
import xml.etree.ElementTree as ET
from contextlib import closing
from urllib.parse import urljoin, urlsplit

import aiohttp

from core.config import TAGS_DATABASE

PLATFORMS = {"youtube": "YouTube", "twitch": "Twitch", "github": "GitHub", "rss": "RSS feed"}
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
    async with session.get("https://api.twitch.tv/helix/streams", params={"user_login": login}, headers=headers) as response:
        response.raise_for_status()
        live = (await response.json())["data"]
    return login, [{"id": s["id"], "title": s["title"] or "Live now", "url": f"https://twitch.tv/{login}",
                    "name": s.get("user_name"), "game": s.get("game_name"), "viewers": s.get("viewer_count"),
                    "image": s.get("thumbnail_url", "").replace("{width}", "640").replace("{height}", "360")} for s in live]


async def resolve(session, platform, text):
    """Turn what someone typed into the account to store, or raise ValueError."""
    text = text.strip().rstrip("/")
    if platform == "rss":
        return text
    name = text.split("?")[0].split("/")[-1].lstrip("@")
    if platform == "youtube":
        if re.fullmatch(r"UC[\w-]{22}", name):
            return name
        if not re.fullmatch(r"[\w.-]{3,30}", name):
            raise ValueError("Enter a YouTube handle such as @name, or a channel ID.")
        page = await fetch(session, f"https://www.youtube.com/@{name}")
        found = re.search(r'channel_id=(UC[\w-]{22})|"externalId":"(UC[\w-]{22})"', page)
        if not found:
            raise ValueError("That YouTube channel wasn't found.")
        return found[1] or found[2]
    if not re.fullmatch(r"[\w-]{2,39}", name):
        raise ValueError(f"Enter a {PLATFORMS[platform]} username.")
    return name.lower()


async def latest(session, platform, account):
    if platform == "twitch":
        return await twitch(session, account)
    url = {"youtube": f"https://www.youtube.com/feeds/videos.xml?channel_id={account}",
           "github": f"https://github.com/{account}.atom"}.get(platform, account)
    return parse_feed(await fetch(session, url))


def new_session():
    return aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15),
                                 headers={"User-Agent": "Flipsy/1.0", "Cookie": "CONSENT=YES+1"})
