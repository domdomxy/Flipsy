"""Rank and leaderboard images.

Both cards use a 600-wide design grid so text stays readable when Discord
shrinks them to fit a phone. They are drawn at 3x and saved at 2x, which
smooths every edge. The accent colour follows the member's level tier.
"""
import asyncio
import math
from io import BytesIO

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from commands.economy import pictures
from commands.economy import ranks as econ_ranks
from commands.economy.cosmetics import BACKGROUNDS, BOARDS, FRAMES

from . import frames
from .progression import calculate_level, progress_for

WIDTH = 600
DRAW_SCALE = 3
OUTPUT_SCALE = 2

BACKGROUND = (34, 35, 39)
SURFACE = (45, 47, 53)
WELL = (25, 26, 29)  # inset behind the numbers in other cards' side panels
TRACK = (58, 60, 67)
WHITE = (246, 247, 252)
MUTED = (150, 152, 160)
MUTED_THEMED = (212, 214, 224)  # grey labels are hard to read on a colour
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


def is_themed(bg_key):
    return bg_key in BACKGROUNDS and bg_key != "default"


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

    def themed_box(self, box, radius=16, bg_key="default", parts=None):
        """A panel in the member's background. parts are smaller boxes inside it that
        share one gradient; without them the whole box is filled."""
        parts = parts or (box,)
        if not is_themed(bg_key):
            for part in parts:
                self.box(part, BACKGROUND, radius)
            return
        _, _, _, (c1, c2), pattern = BACKGROUNDS[bg_key]
        x1, y1, x2, y2 = self._scaled(box)
        w, h = x2 - x1, y2 - y1
        panel = Image.new("RGBA", (w, h))
        pdraw = ImageDraw.Draw(panel)
        picture = None
        if pattern == "image":
            try:
                with Image.open(pictures.path(bg_key)) as source:
                    picture = ImageOps.fit(source.convert("RGBA"), (w, h), Image.Resampling.LANCZOS,
                                           centering=(0.5, pictures.PICTURES[bg_key][1]))
            except OSError:  # not downloaded: keep the gradient
                pass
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
        elif pattern == "noodles":
            for row, base_y in enumerate(range(0, h + step, step * 2 // 3)):
                pts = [(x, base_y + round(math.sin(x / (9 * DRAW_SCALE) + row * 2) * 5 * DRAW_SCALE))
                       for x in range(0, w + 1, 2 * DRAW_SCALE)]
                odraw.line(pts, fill=(255, 214, 110, 85), width=4 * DRAW_SCALE, joint="curve")
        elif pattern == "naruto":
            for row, gy in enumerate(range(step // 2, h + step, step * 2)):
                for gx in range(step + (row % 2) * step * 3 // 2, w + step, step * 3):
                    pts = [(gx + math.cos(t / 3) * t * 0.55 * DRAW_SCALE, gy + math.sin(t / 3) * t * 0.55 * DRAW_SCALE)
                           for t in range(0, 34)]
                    odraw.ellipse((gx - 22 * DRAW_SCALE, gy - 22 * DRAW_SCALE, gx + 22 * DRAW_SCALE,
                                   gy + 22 * DRAW_SCALE), fill=(255, 246, 240, 30))
                    odraw.line(pts, fill=(255, 110, 165, 110), width=3 * DRAW_SCALE, joint="curve")
        elif pattern == "bowls":
            d = DRAW_SCALE
            for row, gy in enumerate(range(step, h + step, step * 2)):
                for gx in range(step + (row % 2) * step * 3 // 2, w + step, step * 3):
                    odraw.pieslice((gx - 18 * d, gy - 16 * d, gx + 18 * d, gy + 16 * d), 0, 180,
                                   fill=(255, 255, 255, 60))
                    odraw.line([(gx - 2 * d, gy - 3 * d), (gx + 17 * d, gy - 20 * d)], fill=(255, 196, 140, 110),
                               width=2 * d)
                    odraw.line([(gx + 4 * d, gy - 3 * d), (gx + 22 * d, gy - 17 * d)], fill=(255, 196, 140, 110),
                               width=2 * d)
        elif pattern == "stars":
            for i in range(18):
                sx = ((i * 73 + 19) % max(1, w // DRAW_SCALE)) * DRAW_SCALE
                sy = ((i * 41 + 11) % max(1, h // DRAW_SCALE)) * DRAW_SCALE
                sr = (2 + (i % 3)) * DRAW_SCALE
                odraw.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=(255, 255, 255, 65))
        # Subtle dark wash so rank text stays high-contrast (pictures need more)
        if picture:
            panel = picture
        wash = Image.new("RGBA", (w, h), (18, 19, 24, 130 if picture else 70))
        panel = Image.alpha_composite(panel, wash)
        panel = Image.alpha_composite(panel, overlay)

        mask = Image.new("L", (w, h), 0)
        for part in parts:
            left, top, right, bottom = self._scaled(part)
            ImageDraw.Draw(mask).rounded_rectangle(
                (left - x1, top - y1, right - x1 - 1, bottom - y1 - 1), radius=radius * DRAW_SCALE, fill=255)
        self.image.paste(panel, (x1, y1), mask)

    def glass(self, box, radius=16, edge=(255, 255, 255, 64), shade=96):
        """Frosted glass: blur what's behind the box, tint it and give it a thin light edge."""
        left, top, right, bottom = self._scaled(box)
        size, radius = (right - left, bottom - top), radius * DRAW_SCALE
        shape = (0, 0, size[0] - 1, size[1] - 1)
        pane = self.image.crop((left, top, right, bottom)).filter(ImageFilter.GaussianBlur(7 * DRAW_SCALE))
        for tint in ((255, 255, 255, 22), (10, 12, 20, shade)):
            pane = Image.alpha_composite(pane, Image.new("RGBA", size, tint))
        line = Image.new("RGBA", size)
        ImageDraw.Draw(line).rounded_rectangle(shape, radius=radius, outline=edge, width=DRAW_SCALE)
        pane = Image.alpha_composite(pane, line)
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).rounded_rectangle(shape, radius=radius, fill=255)
        self.image.paste(pane, (left, top), mask)

    def frame(self, center, diameter, frame_key="none"):
        if frame_key not in FRAMES or frame_key not in frames.DESIGNS:
            return
        layer = frames.decoration(frame_key, diameter * DRAW_SCALE)
        x, y = self._scaled(center)
        self.image.alpha_composite(layer, (x - layer.width // 2, y - layer.height // 2))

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

    # One gradient runs across the profile panel and the two panels beside it.
    card.themed_box((0, 0, WIDTH, 176), 18, background,
                    parts=((0, 0, 418, 176), (426, 0, 600, 84), (426, 92, 600, 176)))
    muted = MUTED_THEMED if is_themed(background) else MUTED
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
        card.text((center, 78), first, 15, muted, anchor="mm")
        card.text((center, 96), second, 15, muted, anchor="mm")
        card.text((center, 128), value, 27, color, anchor="mm", max_width=86)

    card.bar((18, 154, 400, 162), current_xp / needed_xp if needed_xp else 0, accent)

    for top, label in ((0, "LEVEL"), (92, "XP")):
        card.text((513, top + 23), label, 16, muted, True, "mm")
        card.glass((440, top + 40, 586, top + 72), 8)  # only the box behind the number
    card.text((513, 56), level, 23, accent, True, "mm")

    # Current XP stands out; the amount needed follows it, and both stay centred.
    current, needed = short_number(current_xp), f" / {short_number(needed_xp)}"
    current_width = _font(21 * DRAW_SCALE, True).getlength(current) / DRAW_SCALE
    needed_width = _font(16 * DRAW_SCALE, True).getlength(needed) / DRAW_SCALE
    left = 513 - (current_width + needed_width) / 2
    card.text((left, 155), current, 21, bold=True, anchor="ls")
    card.text((left + current_width, 155), needed, 16, muted, True, "ls")
    return card.to_png()


async def create_rank_card(member, level, current_xp, needed_xp, standings, background="default", frame="none"):
    """standings is (server rank, weekly rank, weekly XP); a rank is None with no XP."""
    avatar = await _avatar_data(member)
    await pictures.ensure(background)
    # Drawing is CPU work, so keep it off the bot's event loop.
    return await asyncio.to_thread(
        _draw_rank, member.display_name, avatar, level, current_xp, needed_xp, standings, background, frame)


# ---- Leaderboard card

TOP = 12
ROW = 72


def _picture_backdrop(key, size):
    """A bought leaderboard picture, darkened so the text stays readable. None if unavailable."""
    if key not in BOARDS or key not in pictures.PICTURES:
        return None
    try:
        with Image.open(pictures.path(key)) as source:
            picture = ImageOps.fit(source.convert("RGBA"), size, Image.Resampling.LANCZOS,
                                   centering=(0.5, pictures.PICTURES[key][1]))
    except OSError:  # not downloaded: keep the standard background
        return None
    return Image.alpha_composite(picture, Image.new("RGBA", size, (10, 12, 20, 70)))


def _night_backdrop(size):
    """The standard background: a night gradient with soft pools of colour."""
    width, height = size
    ramp = Image.new("RGBA", (1, height))
    top, bottom = (34, 32, 66), (16, 20, 34)
    for y in range(height):
        t = y / max(1, height - 1)
        ramp.putpixel((0, y), (*(round(a + (b - a) * t) for a, b in zip(top, bottom)), 255))
    panel = ramp.resize((width, height))
    glows = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(glows)
    for x, y, radius, color in ((0.08, 0.04, 190, (76, 222, 172, 120)), (0.98, 0.30, 230, (178, 142, 255, 130)),
                                (0.10, 0.72, 220, (255, 118, 184, 90)), (0.85, 0.98, 200, (86, 188, 255, 100))):
        cx, cy, reach = x * width, y * height, radius * DRAW_SCALE
        draw.ellipse((cx - reach, cy - reach, cx + reach, cy + reach), fill=color)
    panel = Image.alpha_composite(panel, glows.filter(ImageFilter.GaussianBlur(70 * DRAW_SCALE)))
    return panel


def _backdrop(card, board="default"):
    width, height = card.image.size
    panel = _picture_backdrop(board, (width, height)) or _night_backdrop((width, height))
    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, height - 1), radius=22 * DRAW_SCALE, fill=255)
    card.image.paste(panel, (0, 0), mask)


def _draw_board(rows, first_place, empty, board="default"):
    """rows: (name, avatar, amount, level label, level, progress, frame, background)."""
    height = TOP + (len(rows) * ROW + 4 if rows else 112)
    card = Canvas(WIDTH, height, background=False)
    _backdrop(card, board)

    if not rows:
        card.glass((12, TOP, 588, TOP + 100), 18)
        card.text((300, TOP + 32), empty[0], 28, bold=True, anchor="mm")
        card.text((300, TOP + 70), empty[1], 20, MUTED_THEMED, anchor="mm")

    for index, (name, avatar, amount, label, level, progress, frame, background) in enumerate(rows):
        top = TOP + index * ROW
        middle, place = top + 32, first_place + index
        medal = MEDALS.get(place)
        box = (12, top, 588, top + 64)
        edge = (*medal, 230) if medal else (255, 255, 255, 56)
        if is_themed(background):  # the member's own background, with the same edge as glass
            card.themed_box(box, 18, background)
            card.draw.rounded_rectangle(card._scaled(box), radius=18 * DRAW_SCALE, outline=edge,
                                        width=DRAW_SCALE * (2 if medal else 1))
        else:
            card.glass(box, 18, edge=edge, shade=70)

        if medal:
            card.circle((44, middle), 18, medal)
        card.text((44, middle), place, 19 if place > 99 else 23, BACKGROUND if medal else MUTED_THEMED,
                  True, "mm", max_width=46)
        card.avatar(avatar, name, (100, middle), 44)
        card.frame((100, middle), 44, frame)
        card.text((136, top + 22), name, 25, bold=True, anchor="lm", max_width=290)
        color = tier_color(level)
        card.text((136, top + 47), f"{label} {level}", 18, color, True, "lm")
        card.bar((292, top + 43, 432, top + 51), progress, color)
        card.text((568, middle), short_number(amount), 29, medal or WHITE, True, "rm", max_width=130)
    return card.to_png()


def _draw_leaderboard(entries, first_place, board="default"):
    rows = []
    for name, avatar, xp, total_xp, frame, background in entries:
        level = calculate_level(total_xp)
        current, needed = progress_for(total_xp, level)
        rows.append((name, avatar, xp, "Level", level, current / needed, frame, background))
    return _draw_board(rows, first_place, ("No rankings yet", "Send a message to earn your first XP."), board)


async def create_leaderboard_card(guild, rows, page, page_size=10, frames=None, backgrounds=None,
                                  board="default"):
    frames, backgrounds = frames or {}, backgrounds or {}
    await pictures.ensure(board, *backgrounds.values())
    members = [guild.get_member(user_id) for user_id, _, _ in rows]
    avatars = await asyncio.gather(*(_avatar_data(member) for member in members))
    entries = [
        (member.display_name if member else "Former member", avatar, xp, total_xp, frames.get(user_id, "none"),
         backgrounds.get(user_id, "default"))
        for member, avatar, (user_id, xp, total_xp) in zip(members, avatars, rows)
    ]
    return await asyncio.to_thread(_draw_leaderboard, entries, page * page_size + 1, board)


def _draw_economy_leaderboard(entries, first_place, board="default"):
    rows = []
    for name, avatar, amount, econ_xp, frame, background in entries:
        level, into, takes = econ_ranks.progress(econ_xp)
        rows.append((name, avatar, amount, "Econ level", level, into / takes, frame, background))
    return _draw_board(rows, first_place,
                       ("No economy data yet", "Use /daily or /cook to earn your first noodles."), board)


async def create_economy_leaderboard_card(guild, rows, page, page_size=10, frames=None, backgrounds=None,
                                          board="default"):
    frames, backgrounds = frames or {}, backgrounds or {}
    await pictures.ensure(board, *backgrounds.values())
    members = [guild.get_member(user_id) for user_id, _, _ in rows]
    avatars = await asyncio.gather(*(_avatar_data(member) for member in members))
    entries = [
        (member.display_name if member else f"User {user_id}", avatar, amount, econ_xp, frames.get(user_id, "none"),
         backgrounds.get(user_id, "default"))
        for member, avatar, (user_id, amount, econ_xp) in zip(members, avatars, rows)
    ]
    return await asyncio.to_thread(_draw_economy_leaderboard, entries, page * page_size + 1, board)
