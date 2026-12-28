"""What a song looks like in chat: the same text and picture for every music message."""
import discord

from core.box import box
from core.ui import build_embed


def details(track):
    """"3:45 · added by name", for under a song's link."""
    return f"`{track.length}` · added by {discord.utils.escape_markdown(track.requester)}"


def song_card(bot, guild, title, track, footer=None, kind="brand"):
    """A box about one song, with its thumbnail as the image."""
    embed = build_embed(bot, guild, title, f"**{track.link}**\n{details(track)}", kind)
    if track.thumbnail:
        embed.set_image(url=track.thumbnail)
    if footer:
        embed.set_footer(text=footer)
    return box(embed)


def total_length(tracks):
    """How long the listed songs run together, or None if any of them is live."""
    if not tracks or any(not track.duration for track in tracks):
        return None
    minutes, seconds = divmod(int(sum(track.duration for track in tracks)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"
