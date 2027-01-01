import os
from commands.levels import cards
from PIL import Image, ImageDraw
import logging
import io
import asyncio
"""Backgrounds and frames on the website: what is for sale, who owns what, and buying."""
import base64
import time
from functools import lru_cache
from io import BytesIO

from commands.economy import cosmetics, kitchen, pictures
from commands.economy.rules import RULES_VERSION
from commands.economy.store import EconomyError, Wallets
from commands.levels import frames
from commands.levels.progression import calculate_level, progress_for
from core.gates import SERVER, command_keys, is_enabled


@lru_cache
def _frame_art(key):
    buffer = BytesIO()
    frames.decoration(key, 96).save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def catalog():
    # not cached: staff add and change items while the bot runs
    result = {}
    for kind, (items, *_) in cosmetics.KINDS.items():
        result[kind] = []
        for key, item in items.items():
            entry = {"key": key, "name": item[0], "about": item[1], "price": item[2]}
            entry["starts"], entry["until"] = cosmetics.SALES.get((kind, key), (None, None))
            if kind == "backgrounds":
                entry["colors"] = item[3]
            if kind == "frames" and key in frames.DESIGNS:
                entry["image"], entry["span"] = _frame_art(key), frames.SPAN  # size next to the avatar
            elif key in pictures.PICTURES:
                page = pictures.page_url(key)
                entry["image"] = page.replace("/wiki/File:", "/wiki/Special:FilePath/") + "?width=480"
            result[kind].append(entry)
    return result


_ART = {}  # background: (catalog entry, drawn card)


logger = logging.getLogger(__name__)

def _thumbnail(key, avatar):
    card = cards._draw_rank("Your name", avatar, 5, 160, 280, (3, 2, 120), key, "none")
    card.seek(0)
    with Image.open(card) as image:
        image.thumbnail((480, 480))
        small = io.BytesIO()
        image.save(small, "WEBP", quality=80)
    return "data:image/webp;base64," + base64.b64encode(small.getvalue()).decode()


async def card_art():
    """(rank card per background, whether any changed): exactly what /rank draws."""
    face = Image.new("RGBA", (256, 256), (94, 106, 210, 255))
    draw = ImageDraw.Draw(face)
    draw.ellipse((78, 50, 178, 150), fill="white")
    draw.ellipse((48, 165, 208, 330), fill="white")
    avatar = io.BytesIO()
    face.save(avatar, "PNG")
    changed = False
    for key, entry in list(cosmetics.BACKGROUNDS.items()):
        drawn = (entry, pictures.CUSTOM.get(key))  # a new upload draws again
        if key in _ART and _ART[key][0] == drawn:
            continue
        try:
            await pictures.ensure(key)
            if key in pictures.PICTURES and not os.path.exists(pictures.path(key)):
                continue  # picture not downloaded yet: try again next round
            _ART[key] = drawn, await asyncio.to_thread(_thumbnail, key, avatar.getvalue())
            changed = True
        except Exception:  # one card that won't draw must not stop the others
            logger.warning("Could not draw the %s card", key, exc_info=True)
    return {key: art for key, (_, art) in _ART.items()}, changed


def standings(guild, levels):
    """Level, XP and server rank of everyone ranked, from one query."""
    result = {}
    for position, (user_id, _, total) in enumerate(levels.store.leaderboard(guild.id, 0, 1_000_000), 1):
        level = calculate_level(total)
        current, needed = progress_for(total, level)
        result[user_id] = {"level": level, "xp": current, "needed": needed, "position": position}
    weekly = levels.store.leaderboard(guild.id, 0, 1_000_000, "weekly")
    for position, (user_id, xp, _) in enumerate(weekly, 1):
        if user_id in result:
            result[user_id].update(weeklyXp=xp, weeklyPosition=position)
    return result


def owners(guild, levels=None):
    """What each member of the server has, keyed by user id."""
    wallets, result = Wallets(), {}
    ranked = standings(guild, levels) if levels else {}
    for member in guild.members:
        if member.bot:
            continue
        wallet = wallets.wallet(guild.id, member.id)
        result[str(member.id)] = {"balance": wallet["balance"], "rank": ranked.get(member.id),
            "daily": {"ready": int(kitchen.daily_ready(wallet["daily_at"])), "streak": wallet["streak"]}, **{
            kind: {"owned": wallet.get(owned, [free]), "active": wallet.get(active, free)}
            for kind, (_, owned, active, free) in cosmetics.KINDS.items()}}
    return result


def claim_daily(bot, guild, user_id, now=None):
    """The daily bowl from the website, refused for the same reasons as the command."""
    member = guild.get_member(user_id)
    if member is None or bot.blacklist.blocks(member, guild):
        return "That can't be done."
    toggles = bot.get_cog("Toggles")
    if toggles and not is_enabled(toggles.store.rules(guild.id), command_keys("daily", "economy"), [SERVER]):
        return "The daily command is turned off in this server, so it can't be claimed."
    wallets, now = Wallets(), now or time.time()
    if not wallets.has_agreed(guild.id, user_id, RULES_VERSION):
        return "Run the daily command in Discord and agree to the economy rules first."
    try:
        reward, streak, _ = wallets.daily(guild.id, user_id, now)
    except EconomyError as error:
        minutes = max(1, int((error.until - now) // 60) + 1)
        return f"You already claimed it. Come back in {minutes // 60}h {minutes % 60}m."
    tasks = bot.get_cog("Tasks")
    if tasks:
        tasks.record(user_id, "daily")
    return f"You claimed {reward:,} coins. Streak: {streak}."


def choose(guild, user_id, kind, key):
    """Buy or equip for a member. Returns the message to show them."""
    if guild.get_member(user_id) is None or kind not in cosmetics.KINDS or key not in cosmetics.KINDS[kind][0]:
        return "That can't be changed."
    try:
        name, price, _ = Wallets().buy_cosmetic(guild.id, user_id, kind, key)
    except EconomyError as error:
        return str(error)
    return f"Bought and equipped {name}." if price else f"Equipped {name}."
