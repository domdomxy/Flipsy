"""Finding songs with yt-dlp."""
import asyncio
import json
import logging
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from urllib.parse import urlparse

import yt_dlp

from .spotify import SpotifyError, is_spotify, parse_link, read_link

logger = logging.getLogger(__name__)

# Only these sites are opened as links. The bot runs on a home computer, so an
# arbitrary link could be used to make it reach devices on the local network.
ALLOWED_HOSTS = ("youtube.com", "youtu.be", "soundcloud.com")

OPTIONS = {
    "format": "bestaudio/best",
    "noplaylist": True,
    "quiet": True,
    "no_warnings": True,
    "socket_timeout": 15,
}


class SongError(Exception):
    """A message that is safe to show in Discord."""


@dataclass
class Track:
    title: str
    url: str
    duration: int
    requester: str
    info: dict = field(default=None, repr=False)  # saved lookup, reused to start faster
    search: str = None  # set for Spotify songs until they are found on YouTube

    @property
    def thumbnail(self):
        return (self.info or {}).get("thumbnail")

    @property
    def length(self):
        if not self.duration:
            return "live"
        minutes, seconds = divmod(int(self.duration), 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"

    @property
    def link(self):
        title = self.title[:80].replace("[", "(").replace("]", ")")
        return f"[{title}]({self.url})"


def _target(query):
    """A supported link as it is; anything else becomes a YouTube search."""
    query = query.strip().strip("<>")
    parsed = urlparse(query)
    if parsed.scheme not in ("http", "https"):
        return f"ytsearch1:{query}"
    host = (parsed.hostname or "").lower()
    if not any(host == site or host.endswith("." + site) for site in ALLOWED_HOSTS):
        raise SongError("Only YouTube, SoundCloud and Spotify links are supported.")
    return query


def _extract(target):
    try:
        with yt_dlp.YoutubeDL(OPTIONS) as ydl:
            info = ydl.extract_info(target, download=False)
    except yt_dlp.utils.DownloadError as error:
        logger.warning(f"yt-dlp: {error}")
        raise SongError("I couldn't load that song. Details are in the bot's terminal.") from error
    if "entries" in info:  # a search result
        entries = list(info["entries"])
        if not entries:
            raise SongError("No results found.")
        info = entries[0]
    if not info.get("url"):  # a playlist or channel page
        raise SongError("That link isn't a single playable song.")
    return yt_dlp.YoutubeDL.sanitize_info(info)


def _closest(search, duration):
    """The YouTube result whose length is nearest to the Spotify song's."""
    try:
        with yt_dlp.YoutubeDL({**OPTIONS, "extract_flat": True}) as ydl:
            results = ydl.extract_info(f"ytsearch5:{search}", download=False)
    except yt_dlp.utils.DownloadError as error:
        logger.warning(f"yt-dlp: {error}")
        raise SongError("I couldn't search YouTube. Details are in the bot's terminal.") from error
    entries = [entry for entry in results.get("entries") or [] if entry.get("duration")]
    if not entries:
        raise SongError("No results found.")
    # YouTube's order is the tie breaker; anything within 5 seconds counts as equal.
    best = min(entries, key=lambda entry: max(abs(entry["duration"] - duration), 5)
               if duration else 0)
    return best["url"]


async def resolve(track):
    """Find a Spotify song on YouTube, just before it is needed."""
    if not track.search:
        return
    address = await asyncio.to_thread(_closest, track.search, track.duration)
    info = await asyncio.to_thread(_extract, address)
    track.info, track.url = info, info["webpage_url"]
    track.duration = info.get("duration") or track.duration
    track.search = None


async def find_tracks(query, requester):
    """(playlist or album name, tracks). The name is None for a single song."""
    if not is_spotify(query):
        return None, [await find_track(query, requester)]
    try:
        kind, _ = parse_link(query)
        name, songs = await read_link(query)
    except SpotifyError as error:
        raise SongError(str(error)) from error
    tracks = []
    for song in songs:
        label = f"{song['artists']} - {song['title']}" if song["artists"] else song["title"]
        tracks.append(Track(label, song["url"], song["duration"], requester, search=label))
    if kind == "track":  # one song: look it up now so a failure shows in the reply
        await resolve(tracks[0])
        return None, tracks
    return name, tracks


async def find_track(query, requester):
    info = await asyncio.to_thread(_extract, _target(query))
    return Track(info.get("title") or "Unknown title", info["webpage_url"],
                 info.get("duration") or 0, requester, info)


def open_stream(track):
    """Have yt-dlp download the song to a pipe.

    YouTube rejects FFmpeg when it fetches the audio address itself (403), so
    yt-dlp does the download. Handing it the lookup made by find_track avoids a
    second one. If that address has expired, yt-dlp looks the song up again.
    """
    command = [sys.executable, "-m", "yt_dlp", "--format", OPTIONS["format"], "--no-playlist",
               "--quiet", "--no-warnings", "--output", "-"]
    path = None
    if track.info:
        with tempfile.NamedTemporaryFile("w", suffix=".info.json", delete=False) as file:
            json.dump(track.info, file)
            path = file.name
        command += ["--load-info-json", path]
    else:
        command += ["--", track.url]
    stream = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    stream.info_path = path
    return stream


def close_stream(stream):
    """Stop the download and delete its temporary file."""
    if stream.poll() is None:
        stream.kill()
        stream.wait()
    if getattr(stream, "info_path", None):
        try:
            os.remove(stream.info_path)
        except OSError as error:
            logger.warning(f"Could not delete {stream.info_path}: {error}")
