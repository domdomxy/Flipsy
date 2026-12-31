"""Time zone images, drawn in the same style as the rank and leaderboard cards."""
import asyncio

import discord

from ..levels.cards import (MUTED, MUTED_THEMED, SURFACE, TIERS, WIDTH, Canvas,
                            _avatar_data, is_themed, pictures)

ACCENT = TIERS[-1][1]  # mint
HEADER = 72
ROW = 64


def _draw_member(name, avatar, location, zone, time, day, offset, background="default"):
    card = Canvas(WIDTH, 176, background=False)
    # The member's rank card background, with one gradient across all three panels
    card.themed_box((0, 0, WIDTH, 176), 18, background,
                    parts=((0, 0, 418, 176), (426, 0, 600, 84), (426, 92, 600, 176)))
    muted = MUTED_THEMED if is_themed(background) else MUTED
    card.avatar(avatar, name, (70, 88), 100)
    card.text((144, 60), name, 32, ACCENT, True, "ls", max_width=258)
    card.text((144, 100), location, 23, bold=True, anchor="ls", max_width=258)
    card.text((144, 134), zone, 19, muted, anchor="ls", max_width=258)

    for top, label, value in ((0, "LOCAL TIME", time), (92, day.upper(), offset)):
        card.text((513, top + 23), label, 16, muted, True, "mm")
        card.glass((440, top + 40, 586, top + 72), 8)
        card.text((513, top + 56), value, 23 if top == 0 else 20, bold=True, anchor="mm")
    return card.to_png()


def _draw_list(entries, page, page_count):
    card = Canvas(WIDTH, HEADER + len(entries) * ROW + 12)
    card.text((28, 38), "Time zones", 32, bold=True, anchor="lm")
    if page_count > 1:
        card.text((570, 40), f"Page {page + 1} of {page_count}", 20, MUTED, anchor="rm")

    for index, (name, avatar, location, time, day, offset) in enumerate(entries):
        top = HEADER + index * ROW
        middle = top + ROW / 2
        card.box((12, top + 2, 588, top + ROW - 2), SURFACE, 14)
        card.avatar(avatar, name, (48, middle), 44)
        card.text((82, middle - 11), name, 23, bold=True, anchor="lm", max_width=330)
        card.text((82, middle + 15), location, 17, MUTED, anchor="lm", max_width=330)
        card.text((570, middle - 11), time, 26, ACCENT, True, "rm")
        card.text((570, middle + 15), f"{day[:3]} · {offset}", 16, MUTED, anchor="rm")
    return card.to_png()


def _clock(now):
    """(14:05, Saturday, UTC+01:00) for an aware datetime."""
    offset = now.strftime("%z")
    return f"{now:%H:%M}", f"{now:%A}", f"UTC{offset[:3]}:{offset[3:5]}"


async def create_member_card(member, location, zone, now, background="default"):
    avatar = await _avatar_data(member)
    await pictures.ensure(background)
    image = await asyncio.to_thread(
        _draw_member, member.display_name, avatar, location, zone, *_clock(now), background)
    return discord.File(image, filename="timezone.png")


async def create_list_card(entries, page, page_count):
    """entries is a list of (member, location, now) for one page."""
    avatars = await asyncio.gather(*(_avatar_data(member) for member, _, _ in entries))
    rows = [(member.display_name, avatar, location, *_clock(now))
            for (member, location, now), avatar in zip(entries, avatars)]
    image = await asyncio.to_thread(_draw_list, rows, page, page_count)
    return discord.File(image, filename="timezones.png")
