"""Finding songs with yt-dlp."""
import asyncio
import json
import logging
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

import yt_dlp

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


MAX_PLAYLIST = 500  # entries read from one playlist
UNAVAILABLE = ("[Deleted video]", "[Private video]")


class SongError(Exception):
    """A message that is safe to show in Discord."""


@dataclass
class Track:
    title: str
    url: str
    duration: int
    requester: str
    info: dict = field(default=None, repr=False)  # saved lookup, reused to start faster

    @property
    def length(self):
        if not self.duration:
            return "live" if self.info else "?"  # playlists don't always give lengths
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
        raise SongError("Only YouTube and SoundCloud links are supported.")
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


async def find_track(query, requester):
    info = await asyncio.to_thread(_extract, _target(query))
    return Track(info.get("title") or "Unknown title", info["webpage_url"],
                 info.get("duration") or 0, requester, info)


def _playlist(url):
    """(playlist link, ID of the video it was opened on or None), or None for a single song."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return None
    if (parsed.hostname or "").lower().endswith("soundcloud.com"):
        return (url, None) if "/sets/" in parsed.path else None
    params = parse_qs(parsed.query)
    listed = params.get("list", [""])[0]
    if not listed:
        return None
    video = params.get("v", [None])[0]
    if parsed.hostname == "youtu.be":
        video = parsed.path.strip("/") or None
    if video and listed.startswith("RD"):  # an endless "mix": just play the song
        return None
    return f"https://www.youtube.com/playlist?list={listed}", video


def _extract_playlist(url):
    """The playlist's name and entries, without looking up each song."""
    options = {**OPTIONS, "noplaylist": False, "extract_flat": "in_playlist",
               "playlistend": MAX_PLAYLIST}
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as error:
        logger.warning(f"yt-dlp: {error}")
        raise SongError("I couldn't load that playlist. Is it public?") from error
    return info.get("title") or "Playlist", list(info.get("entries") or [])


def _entry_track(entry, requester):
    """A Track still to be looked up, or None if the entry can't be played."""
    url = entry.get("webpage_url") or entry.get("url") or ""
    title = entry.get("title") or urlparse(url).path.rstrip("/").split("/")[-1].replace("-", " ")
    if title in UNAVAILABLE or not url.startswith("http"):
        return None
    return Track(title or "Unknown title", url, entry.get("duration") or 0, requester)


async def find_tracks(query, requester):
    """(tracks, playlist name). The name is None when the query is a single song."""
    target = _target(query)
    playlist = _playlist(target)
    if not playlist:
        return [await find_track(query, requester)], None
    url, video = playlist
    name, entries = await asyncio.to_thread(_extract_playlist, url)
    if video:  # start from the song the link was copied on
        start = next((i for i, entry in enumerate(entries) if entry.get("id") == video), 0)
        entries = entries[start:]
    tracks = [track for entry in entries if (track := _entry_track(entry, requester))]
    if not tracks:
        raise SongError("That playlist has no playable songs.")
    return tracks, name


async def load(track):
    """Fill in the details of a song that came from a playlist."""
    if track.info is None:
        found = await find_track(track.url, track.requester)
        track.title, track.duration, track.info = found.title, found.duration, found.info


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
