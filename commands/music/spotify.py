"""Reading song names from Spotify links.

Spotify audio can't be downloaded, so this only reads the names from Spotify's
public embed page (no account or API key) and the songs are played from YouTube.
"""
import asyncio
import json
import re
from urllib.parse import urlparse

import aiohttp

LINK_PATH = re.compile(r"^/(?:intl-[\w-]+/)?(?:embed/)?(track|album|playlist)/([A-Za-z0-9]+)/?$")
URI = re.compile(r"^spotify:(track|album|playlist):([A-Za-z0-9]+)$")
DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


class SpotifyError(Exception):
    """A message that is safe to show in Discord."""


def is_spotify(query):
    query = query.strip().strip("<>")
    host = (urlparse(query).hostname or "").lower()
    return query.startswith("spotify:") or host in ("open.spotify.com", "spotify.link")


def parse_link(query):
    """(kind, id) for a track, album or playlist link."""
    query = query.strip().strip("<>")
    parsed = urlparse(query)
    if parsed.scheme == "spotify":
        match = URI.match(query)
    else:
        match = LINK_PATH.match(parsed.path) if parsed.hostname == "open.spotify.com" else None
    if not match:
        raise SpotifyError("Send a Spotify song, album or playlist link from open.spotify.com.")
    return match.group(1), match.group(2)


def _song(title, artists, milliseconds, song_id):
    artists = " ".join((artists or "").split())  # Spotify uses non-breaking spaces
    return {"title": title, "artists": artists, "duration": (milliseconds or 0) // 1000,
            "url": f"https://open.spotify.com/track/{song_id}"}


def parse_page(html, kind, spotify_id):
    """(name, songs) from the embed page."""
    try:
        data = json.loads(DATA.search(html).group(1))
        entity = data["props"]["pageProps"]["state"]["data"]["entity"]
        if kind == "track":
            artists = ", ".join(artist["name"] for artist in entity.get("artists", []))
            name = entity.get("name") or entity["title"]
            songs = [_song(name, artists, entity.get("duration"), spotify_id)]
        else:
            name = entity.get("name") or entity["title"]
            songs = [_song(item["title"], item.get("subtitle"), item.get("duration"),
                           item["uri"].rsplit(":", 1)[-1])
                     for item in entity["trackList"]
                     if item.get("uri", "").startswith("spotify:track:") and item.get("title")]
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise SpotifyError("I couldn't read that Spotify link. It may be private, "
                           "or Spotify changed its page.") from error
    if not songs:
        raise SpotifyError("I found no songs there.")
    return name, songs


async def read_link(query):
    kind, spotify_id = parse_link(query)
    # The address is rebuilt from the checked parts, never taken from the user.
    address = f"https://open.spotify.com/embed/{kind}/{spotify_id}"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15),
                                         headers={"User-Agent": "Mozilla/5.0"}) as session:
            async with session.get(address) as response:
                response.raise_for_status()
                html = await response.text()
    except (aiohttp.ClientError, asyncio.TimeoutError) as error:
        raise SpotifyError("I couldn't reach Spotify, or that link doesn't exist.") from error
    return parse_page(html, kind, spotify_id)
