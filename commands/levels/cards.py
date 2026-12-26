"""Rank and leaderboard images.

Both cards use a 600-wide design grid so text stays readable when Discord
shrinks them to fit a phone. They are drawn at 3x and saved at 2x, which
smooths every edge. The accent colour follows the member's level tier.
"""
import asyncio
import math
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont, ImageOps

from commands.economy import ranks as econ_ranks
from commands.economy.cosmetics import BACKGROUNDS, FRAMES

from .progression import calculate_level, progress_for

WIDTH = 600
DRAW_SCALE = 3
OUTPUT_SCALE = 2

BACKGROUND = (34, 35, 39)
SURFACE = (45, 47, 53)
WELL = (25, 26, 29)  # inset behind the numbers in the rank card's side panels
TRACK = (58, 60, 67)
WHITE = (246, 247, 252)
MUTED = (150, 152, 160)
GOLD = (255, 200, 72)
SILVER = (200, 212, 236)
BRONZE = (230, 146, 96)
MEDALS = {1: GOLD, 2: SILVER, 3: BRONZE}
TIERS = (  # (first level, accent colour), highest first
    (35, (255, 146, 82)),   # orange
    (20, (255, 118, 184)),  # pink
    (10, (178, 142, 255)),  # violet
    (5, (86, 188, 255)),    # blue
    (0, (76, 222, 172)),    # mint
)

FONTS = {
    False: ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    True: ("C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf",
           "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
}


def _font(size, bold=False):
    for path in FONTS[bold]:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def tier_color(level):
    return next(color for first, color in TIERS if level >= first)


def short_number(value):
    """1234 -> 1,234 and 25400 -> 25.4K, so large totals still fit."""
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 10_000:
        return f"{value / 1_000:.1f}K"
    return f"{value:,}"


class Canvas:
    """A drawing surface that takes design-grid coordinates."""

    def __init__(self, width, height, background=True):
        self.width = width
        self.height = height
        self.image = Image.new("RGBA", (width * DRAW_SCALE, height * DRAW_SCALE))
        self.draw = ImageDraw.Draw(self.image)
        # Transparent corners sit well on both Discord themes.
        if background:  # the rank card draws separate panels instead
            self.box((0, 0, width, height), BACKGROUND, 20)

    @staticmethod
    def _scaled(values):
        return tuple(round(value * DRAW_SCALE) for value in values)

    def box(self, box, fill, radius=16):
        self.draw.rounded_rectangle(self._scaled(box), radius=radius * DRAW_SCALE, fill=fill)

    def themed_box(self, box, radius=16, bg_key="default"):
        if bg_key not in BACKGROUNDS or bg_key == "default":
            self.box(box, BACKGROUND, radius)
            return
        _, _, _, (c1, c2), pattern = BACKGROUNDS[bg_key]
        x1, y1, x2, y2 = self._scaled(box)
        w, h = x2 - x1, y2 - y1
        panel = Image.new("RGBA", (w, h))
        pdraw = ImageDraw.Draw(panel)
        for y in range(h):
            t = y / max(1, h - 1)
            r = round(c1[0] + (c2[0] - c1[0]) * t)
            g = round(c1[1] + (c2[1] - c1[1]) * t)
            b = round(c1[2] + (c2[2] - c1[2]) * t)
            pdraw.line([(0, y), (w, y)], fill=(r, g, b, 255))

        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        step = 24 * DRAW_SCALE
        if pattern == "dots":
            dot_r = 3 * DRAW_SCALE
            for gx in range(step // 2, w, step):
                for gy in range(step // 2, h, step):
                    odraw.ellipse((gx - dot_r, gy - dot_r, gx + dot_r, gy + dot_r), fill=(255, 255, 255, 26))
        elif pattern == "grid":
            for gx in range(0, w, step):
                odraw.line([(gx, 0), (gx, h)], fill=(255, 255, 255, 22), width=DRAW_SCALE)
            for gy in range(0, h, step):
                odraw.line([(0, gy), (w, gy)], fill=(255, 255, 255, 22), width=DRAW_SCALE)
        elif pattern == "waves":
            for base_y in range(step // 2, h + step, step):
                pts = [(x, base_y + round(math.sin(x / (18 * DRAW_SCALE)) * 6 * DRAW_SCALE))
                       for x in range(0, w + 1, 6 * DRAW_SCALE)]
                odraw.line(pts, fill=(255, 255, 255, 28), width=2 * DRAW_SCALE)
        elif pattern == "stars":
            for i in range(18):
                sx = ((i * 73 + 19) % max(1, w // DRAW_SCALE)) * DRAW_SCALE
                sy = ((i * 41 + 11) % max(1, h // DRAW_SCALE)) * DRAW_SCALE
                sr = (2 + (i % 3)) * DRAW_SCALE
                odraw.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=(255, 255, 255, 65))
        # Subtle dark wash so rank text stays high-contrast
        odraw.rectangle((0, 0, w, h), fill=(18, 19, 24, 95))
        panel = Image.alpha_composite(panel, overlay)

        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius * DRAW_SCALE, fill=255)
        self.image.paste(panel, (x1, y1), mask)

    def frame(self, center, diameter, frame_key="none"):
        if frame_key not in FRAMES or frame_key == "none":
            return
        cx, cy = self._scaled(center)
        r = round(diameter * DRAW_SCALE / 2)
        stroke = max(2, round(diameter * 0.06)) * DRAW_SCALE

        if frame_key == "gold_ring":
            self.draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=GOLD, width=stroke)
        elif frame_key == "neon_ring":
            self.draw.ellipse((cx - r - stroke // 2, cy - r - stroke // 2,
                               cx + r + stroke // 2, cy + r + stroke // 2),
                              outline=(64, 224, 255), width=stroke)
            self.draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(255, 76, 196), width=max(2, stroke // 2))
        elif frame_key == "flame":
            self.draw.ellipse((cx - r - stroke // 2, cy - r - stroke // 2,
                               cx + r + stroke // 2, cy + r + stroke // 2),
                              outline=(255, 96, 36), width=stroke)
            self.draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(255, 196, 60), width=max(2, stroke // 2))
        elif frame_key == "rainbow":
            colors = ((255, 82, 82), (255, 180, 60), (80, 220, 120), (64, 200, 255), (178, 120, 255), (255, 100, 180))
            box = (cx - r - stroke // 2, cy - r - stroke // 2, cx + r + stroke // 2, cy + r + stroke // 2)
            step = 360 / len(colors)
            for idx, col in enumerate(colors):
                self.draw.arc(box, start=idx * step, end=(idx + 1) * step + 2, fill=col, width=stroke)
        elif frame_key == "starlight":
            self.draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(178, 142, 255), width=stroke)
            for dx, dy in ((r * 0.78, -r * 0.78), (-r * 0.82, r * 0.72)):
                sx, sy = cx + dx, cy + dy
                sr = stroke * 1.4
                self.draw.polygon([(sx, sy - sr), (sx + sr * 0.35, sy - sr * 0.35),
                                   (sx + sr, sy), (sx + sr * 0.35, sy + sr * 0.35),
                                   (sx, sy + sr), (sx - sr * 0.35, sy + sr * 0.35),
                                   (sx - sr, sy), (sx - sr * 0.35, sy - sr * 0.35)], fill=WHITE)
        elif frame_key == "crown":
            self.draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=GOLD, width=stroke)
            cw = round(r * 0.55)
            ch = round(r * 0.32)
            top_y = cy - r - stroke // 2
            pts = [
                (cx - cw, top_y),
                (cx - cw, top_y - ch),
                (cx - cw * 0.45, top_y - ch * 0.45),
                (cx, top_y - ch * 1.15),
                (cx + cw * 0.45, top_y - ch * 0.45),
                (cx + cw, top_y - ch),
                (cx + cw, top_y),
            ]
            self.draw.polygon(pts, fill=GOLD)

    def text(self, position, value, size, fill=WHITE, bold=False, anchor="la", max_width=None):
        """Draw text, shortening it with an ellipsis if it exceeds max_width."""
        font = _font(size * DRAW_SCALE, bold)
        value = str(value)
        if max_width and font.getlength(value) > max_width * DRAW_SCALE:
            while value and font.getlength(value + "…") > max_width * DRAW_SCALE:
                value = value[:-1]
            value += "…"
        self.draw.text(self._scaled(position), value, font=font, fill=fill, anchor=anchor)

    def avatar(self, data, name, center, diameter):
        """A circular avatar, or the member's initial when there is no picture."""
        size = diameter * DRAW_SCALE
        try:
            picture = ImageOps.fit(Image.open(BytesIO(data)).convert("RGB"), (size, size))
        except (OSError, TypeError):
            picture = Image.new("RGB", (size, size), TRACK)
            ImageDraw.Draw(picture).text(
                (size / 2, size / 2), name[:1].upper() or "?", fill=WHITE,
                font=_font(size // 2, True), anchor="mm")

        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
        x, y = self._scaled(center)
        self.image.paste(picture, (x - size // 2, y - size // 2), mask)

    def circle(self, center, radius, fill):
        x, y = center
        self.draw.ellipse(self._scaled((x - radius, y - radius, x + radius, y + radius)), fill=fill)

    def bar(self, box, progress, color):
        """A rounded progress bar; any progress at all shows at least a dot."""
        left, top, right, bottom = box
        height = bottom - top
        self.box(box, TRACK, height / 2)
        if progress > 0:
            filled = max(height, (right - left) * min(progress, 1))
            self.box((left, top, left + filled, bottom), color, height / 2)

    def to_png(self):
        size = (round(self.width * OUTPUT_SCALE), round(self.height * OUTPUT_SCALE))
        output = BytesIO()
        self.image.resize(size, Image.Resampling.LANCZOS).save(output, "PNG")
        output.seek(0)
        return output


async def _avatar_data(member):
    if member is None:
        return None
    try:
        return await member.display_avatar.replace(size=256).read()
    except Exception:  # a missing picture must never break the card
        return None


# ---- Rank card

def _draw_rank(name, avatar, level, current_xp, needed_xp, standings, background="default", frame="none"):
    """A profile panel with the rankings, then Level and XP panels beside it."""
    card = Canvas(WIDTH, 176, background=False)
    accent = tier_color(level)
    position, weekly_position, weekly_xp = standings

    card.themed_box((0, 0, 418, 176), 18, background)
    card.avatar(avatar, name, (70, 82), 100)
    card.frame((70, 82), 100, frame)
    card.text((144, 54), name, 32, accent, True, "ls", max_width=258)

    columns = (
        (182, ("SERVER", "RANK"), f"#{short_number(position)}" if position else "-", MEDALS.get(position, WHITE)),
        (272, ("WEEKLY", "RANK"), f"#{short_number(weekly_position)}" if weekly_position else "-",
         MEDALS.get(weekly_position, WHITE)),
        (362, ("WEEKLY", "XP"), f"{weekly_xp:,}" if weekly_xp < 100_000 else short_number(weekly_xp), WHITE),
    )
    for center, (first, second), value, color in columns:
        card.text((center, 78), first, 15, MUTED, anchor="mm")
        card.text((center, 96), second, 15, MUTED, anchor="mm")
        card.text((center, 128), value, 27, color, anchor="mm", max_width=86)

    card.bar((18, 154, 400, 162), current_xp / needed_xp if needed_xp else 0, accent)

    for top, label in ((0, "LEVEL"), (92, "XP")):
        card.box((426, top, 600, top + 84), BACKGROUND, 18)
        card.text((513, top + 23), label, 16, MUTED, True, "mm")
        card.box((440, top + 40, 586, top + 72), WELL, 8)
    card.text((513, 56), level, 23, accent, True, "mm")

    # Current XP stands out; the amount needed follows it, and both stay centred.
    current, needed = short_number(current_xp), f" / {short_number(needed_xp)}"
    current_width = _font(21 * DRAW_SCALE, True).getlength(current) / DRAW_SCALE
    needed_width = _font(16 * DRAW_SCALE, True).getlength(needed) / DRAW_SCALE
    left = 513 - (current_width + needed_width) / 2
    card.text((left, 155), current, 21, bold=True, anchor="ls")
    card.text((left + current_width, 155), needed, 16, MUTED, True, "ls")
    return card.to_png()


async def create_rank_card(member, level, current_xp, needed_xp, standings, background="default", frame="none"):
    """standings is (server rank, weekly rank, weekly XP); a rank is None with no XP."""
    avatar = await _avatar_data(member)
    # Drawing is CPU work, so keep it off the bot's event loop.
    return await asyncio.to_thread(
        _draw_rank, member.display_name, avatar, level, current_xp, needed_xp, standings, background, frame)


# ---- Leaderboard card

HEADER = 72
ROW = 56


def _draw_row(card, top, place, name, avatar, xp, total_xp, frame="none"):
    level = calculate_level(total_xp)
    middle = top + ROW / 2
    medal = MEDALS.get(place)

    if medal:  # the top three get a raised row instead of a separate podium
        card.box((12, top + 2, 588, top + ROW - 2), SURFACE, 14)
    card.text((44, middle), place, 24, medal or MUTED, True, "mm", max_width=52)
    card.avatar(avatar, name, (98, middle), 40)
    card.frame((98, middle), 40, frame)
    card.text((130, middle), name, 25, bold=True, anchor="lm", max_width=228)
    card.text((442, middle), f"Level {level}", 20, tier_color(level), anchor="rm")
    card.text((570, middle), short_number(xp), 26, medal or WHITE, True, "rm")


TITLES = {"weekly": "This week", "monthly": "This month", "overall": "All time"}


def _draw_leaderboard(entries, page, page_count, first_place, period="overall"):
    height = HEADER + (len(entries) * ROW + 12 if entries else 96)
    card = Canvas(WIDTH, height)
    card.text((28, 38), TITLES[period], 32, bold=True, anchor="lm")
    if entries:  # names the number column once, so rows don't repeat "XP"
        card.text((570, 40), "XP", 20, MUTED, True, "rm")
    if page_count > 1:
        card.text((442, 40), f"Page {page + 1} of {page_count}", 20, MUTED, anchor="rm")

    if not entries:
        card.text((300, HEADER + 24), "No rankings yet", 28, bold=True, anchor="mm")
        card.text((300, HEADER + 60), "Send a message to earn your first XP.", 22, MUTED, anchor="mm")

    for index, entry in enumerate(entries):
        _draw_row(card, HEADER + index * ROW, first_place + index, *entry)
    return card.to_png()


async def create_leaderboard_card(guild, rows, page, total_members, page_size=10, period="overall", frames=None):
    frames = frames or {}
    members = [guild.get_member(user_id) for user_id, _, _ in rows]
    avatars = await asyncio.gather(*(_avatar_data(member) for member in members))
    entries = [
        (member.display_name if member else "Former member", avatar, xp, total_xp, frames.get(user_id, "none"))
        for member, avatar, (user_id, xp, total_xp) in zip(members, avatars, rows)
    ]
    page_count = max(1, -(-total_members // page_size))
    return await asyncio.to_thread(
        _draw_leaderboard, entries, page, page_count, page * page_size + 1, period)


def _draw_economy_leaderboard(entries, page, page_count, first_place, by="coins"):
    height = HEADER + (len(entries) * ROW + 12 if entries else 96)
    card = Canvas(WIDTH, height)
    title = "Richest Stalls" if by == "coins" else "Economy Levels"
    col_label = "NOODLES" if by == "coins" else "XP"
    card.text((28, 38), title, 32, bold=True, anchor="lm")
    if entries:
        card.text((570, 40), col_label, 20, MUTED, True, "rm")
    if page_count > 1:
        card.text((442, 40), f"Page {page + 1} of {page_count}", 20, MUTED, anchor="rm")

    if not entries:
        card.text((300, HEADER + 24), "No economy data yet", 28, bold=True, anchor="mm")
        card.text((300, HEADER + 60), "Use /daily or /cook to earn your first noodles.", 22, MUTED, anchor="mm")

    for index, (name, avatar, amount, econ_xp, frame_key) in enumerate(entries):
        top = HEADER + index * ROW
        middle = top + ROW / 2
        place = first_place + index
        medal = MEDALS.get(place)
        level = econ_ranks.level_of(econ_xp)
        if medal:
            card.box((12, top + 2, 588, top + ROW - 2), SURFACE, 14)
        card.text((44, middle), place, 24, medal or MUTED, True, "mm", max_width=52)
        card.avatar(avatar, name, (98, middle), 40)
        card.frame((98, middle), 40, frame_key)
        card.text((130, middle), name, 25, bold=True, anchor="lm", max_width=228)
        card.text((442, middle), f"Econ Lv {level}", 20, tier_color(level), anchor="rm")
        card.text((570, middle), short_number(amount), 26, medal or WHITE, True, "rm")
    return card.to_png()


async def create_economy_leaderboard_card(guild, rows, page, total_members, page_size=10, by="coins", frames=None):
    frames = frames or {}
    members = [guild.get_member(user_id) for user_id, _, _ in rows]
    avatars = await asyncio.gather(*(_avatar_data(member) for member in members))
    entries = [
        (member.display_name if member else f"User {user_id}", avatar, amount, econ_xp, frames.get(user_id, "none"))
        for member, avatar, (user_id, amount, econ_xp) in zip(members, avatars, rows)
    ]
    page_count = max(1, -(-total_members // page_size))
    return await asyncio.to_thread(
        _draw_economy_leaderboard, entries, page, page_count, page * page_size + 1, by)
