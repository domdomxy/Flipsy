"""The picture shown for each shop item: weapons and tools are drawn, cosmetics are previewed."""
import io
import math

from PIL import Image, ImageDraw

from . import world

from . import item_ids, pictures
from .hunt_art import INK, S
from .kitchen_art import H, W, KitchenPen, _gradient, _soft
from .tool_art import draw_tool

STEEL, EDGE = (198, 204, 216), (132, 140, 156)
WOOD, DARK_WOOD = (164, 106, 60), (112, 70, 40)
RED, GOLD = (210, 58, 52), (244, 188, 56)


def _stick(d, points, colour, width):
    """A thick outlined line."""
    d.line(points, fill=INK, width=width + 5)
    d.line(points, fill=colour, width=width)


# ---- Weapons

def _slingshot(d):
    _stick(d, [(400, 290), (400, 190)], WOOD, 26)
    for x in (322, 478):
        _stick(d, [(400, 195), (x, 120), (x, 76)], WOOD, 22)
        d.rounded_rectangle([x - 15, 82, x + 15, 102], radius=4, fill=DARK_WOOD, outline=INK)
    d.line([(322, 80), (400, 168), (478, 80)], fill=(214, 74, 62), width=7)
    d.ellipse([382, 154, 418, 184], fill=(92, 62, 44), outline=INK)
    for y in (232, 248, 264):  # grip
        d.line([(387, y), (413, y + 6)], fill=(230, 196, 140), width=4)


def _bow(d):
    curve = [(360 + 105 * math.sin(math.pi * i / 30), 50 + 240 * i / 30) for i in range(31)]
    d.line([(360, 50), (360, 290)], fill=(236, 232, 220), width=3)
    _stick(d, curve, WOOD, 16)
    d.rounded_rectangle([450, 146, 476, 194], radius=8, fill=DARK_WOOD, outline=INK)
    _stick(d, [(270, 170), (540, 170)], (214, 170, 112), 7)  # arrow
    d.polygon([(574, 170), (532, 150), (540, 170), (532, 190)], fill=STEEL, outline=INK)
    for x in (274, 296):
        d.polygon([(x, 170), (x - 24, 148), (x + 4, 150), (x + 28, 170), (x + 4, 190), (x - 24, 192)],
                  fill=RED, outline=INK)


def _shotgun(d):
    d.polygon([(170, 188), (300, 156), (338, 162), (330, 204), (292, 204), (186, 250)], fill=WOOD, outline=INK)
    d.rounded_rectangle([318, 148, 418, 204], radius=8, fill=EDGE, outline=INK)
    for top in (150, 172):
        d.rounded_rectangle([414, top, 640, top + 20], radius=5, fill=STEEL, outline=INK)
    d.rounded_rectangle([450, 192, 560, 222], radius=10, fill=DARK_WOOD, outline=INK)  # pump
    for x in range(466, 550, 18):
        d.line([(x, 197), (x, 217)], fill=(196, 150, 100), width=4)
    d.arc([330, 188, 382, 234], 0, 180, fill=INK, width=5)


def _rifle(d):
    d.polygon([(140, 196), (268, 162), (330, 168), (322, 204), (268, 204), (156, 256)], fill=DARK_WOOD, outline=INK)
    d.rounded_rectangle([310, 164, 450, 200], radius=6, fill=EDGE, outline=INK)
    d.rounded_rectangle([446, 172, 680, 188], radius=4, fill=STEEL, outline=INK)
    d.rounded_rectangle([446, 188, 540, 204], radius=6, fill=WOOD, outline=INK)
    d.rounded_rectangle([366, 198, 398, 246], radius=5, fill=(70, 74, 86), outline=INK)  # magazine
    for x in (350, 420):
        d.rectangle([x - 6, 140, x + 6, 166], fill=EDGE, outline=INK)
    d.rounded_rectangle([318, 118, 458, 146], radius=13, fill=(56, 60, 74), outline=INK)  # scope
    for x in (322, 454):
        d.ellipse([x - 13, 112, x + 13, 152], fill=(96, 176, 220), outline=INK)
    d.arc([330, 184, 368, 228], 0, 180, fill=INK, width=5)


DRAWINGS = {
    "weapons": {"slingshot": _slingshot, "bow": _bow, "shotgun": _shotgun, "rifle": _rifle},
}
BACKDROPS = {"weapons": ((44, 74, 66), (22, 36, 40))}


def draw_gear(category, key, level=1):
    """PNG of a weapon on its display stand."""
    image = Image.new("RGB", (W * S, H * S))
    d = KitchenPen(image)
    if not world.backdrop("gear", key, image):
        _gradient(d, *{2: ((120, 70, 48), (40, 24, 24)), 3: ((112, 40, 92), (30, 14, 40))}.get(min(level, 3), BACKDROPS[category]), 0, H)
        _soft(image, "ellipse", [220, 10, 580, 330], (255, 236, 190, 70), 40)
    _soft(image, "ellipse", [250, 286, 550, 318], (0, 0, 0, 130), 8)
    DRAWINGS[category][key](d)
    image = image.resize((W, H), Image.LANCZOS)
    if level > 1:  # a copper, then gold, frame with one pip for each level
        d = ImageDraw.Draw(image)
        trim = (214, 132, 80) if level == 2 else (244, 188, 56)
        d.rectangle([6, 6, W - 7, H - 7], outline=trim, width=8)
        for n in range(level):
            d.ellipse([24 + n * 30, H - 42, 44 + n * 30, H - 22], fill=trim, outline=INK)
    data = io.BytesIO()
    image.save(data, "PNG")
    data.seek(0)
    return data


def gear_card(category, key, level):
    """PNG of a tool or weapon as it looks at this level."""
    code = item_ids.CODES.get((category, key), "")
    art = pictures.GEAR.get((category, key))
    if not art and code.startswith(("ck", "cw")):
        art = pictures.path("x" + code[2:])
    if art:  # cut this level's card out of the stacked upload
        data = io.BytesIO()
        with Image.open(art) as source:
            top = H * (min(level, source.height // H) - 1)
            source.crop((0, top, W, top + H)).save(data, "PNG")
        data.seek(0)
        return data
    return draw_tool(key, level) if category == "kitchen" else draw_gear(category, key, level)


async def picture(category, key, member, guild, wallet, level=None):
    """PNG for any shop item. Cosmetics show the member's own card wearing them.

    Tools show the level owned, or `level` to preview another one.
    """
    code = item_ids.CODES.get((category, key), "")
    if category in ("kitchen", "weapons"):
        owned = wallet.get("upgrades" if category == "kitchen" else "weapon_levels", {}).get(key)
        return gear_card(category, key, level or owned or 1)
    if category in DRAWINGS:
        return draw_gear(category, key)
    if category == "collectibles" and key in pictures.CUSTOM:
        data = io.BytesIO()
        with Image.open(pictures.path(key)) as source:
            source.save(data, "PNG")
        data.seek(0)
        return data
    from commands.levels.cards import create_leaderboard_card, create_rank_card  # cards imports this package
    if category == "boards":
        return await create_leaderboard_card(guild, [(member.id, 250, 250)], 0, board=key)
    look = {"background": wallet.get("background", "default"), "frame": wallet.get("frame", "none")}
    look["background" if category == "backgrounds" else "frame"] = key
    return await create_rank_card(member, 5, 60, 100, (1, 1, 250), **look)
