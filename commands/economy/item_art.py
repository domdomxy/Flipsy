"""The picture shown for each shop item: weapons and tools are drawn, cosmetics are previewed."""
import io
import math

from PIL import Image

from .hunt_art import INK, S
from .kitchen_art import H, W, KitchenPen, _gradient, _soft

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


# ---- Kitchen tools

def _pot(d):
    for x in (262, 502):
        d.rounded_rectangle([x, 148, x + 36, 172], radius=10, fill=EDGE, outline=INK)
    d.rounded_rectangle([290, 132, 510, 276], radius=24, fill=STEEL, outline=INK)
    d.rectangle([292, 160, 508, 172], fill=RED)
    d.ellipse([284, 112, 516, 150], fill=EDGE, outline=INK)
    d.ellipse([304, 108, 496, 136], fill=STEEL, outline=INK)
    d.ellipse([382, 88, 418, 116], fill=(64, 52, 48), outline=INK)
    d.line([(316, 190), (316, 250)], fill=(240, 244, 252), width=9)


def _stove(d):
    d.rounded_rectangle([268, 150, 532, 292], radius=14, fill=STEEL, outline=INK)
    d.rectangle([258, 134, 542, 158], fill=(58, 60, 70), outline=INK)
    for x in (300, 370, 440, 500):
        d.ellipse([x - 14, 172, x + 14, 200], fill=(62, 64, 76), outline=INK)
        d.line([(x, 176), (x, 186)], fill=(240, 240, 244), width=4)
    d.rounded_rectangle([294, 214, 506, 274], radius=10, fill=(70, 58, 66), outline=INK)
    for x in range(318, 490, 30):  # flames under the pot
        d.polygon([(x, 134), (x + 10, 106), (x + 20, 134)], fill=(244, 132, 44))
        d.polygon([(x + 5, 134), (x + 10, 120), (x + 15, 134)], fill=(252, 214, 90))
    d.rounded_rectangle([330, 66, 470, 112], radius=10, fill=EDGE, outline=INK)


def _chopsticks(d):
    for x0, x1 in ((300, 438), (362, 500)):
        _stick(d, [(x0, 290), (x1, 60)], (196, 64, 54), 13)
        _stick(d, [(x1 - 34, 116), (x1, 60)], GOLD, 13)
    for x, y, r in ((300, 90, 18), (520, 180, 14), (266, 190, 10)):  # sparkles
        d.polygon([(x, y - r), (x + r / 4, y - r / 4), (x + r, y), (x + r / 4, y + r / 4), (x, y + r),
                   (x - r / 4, y + r / 4), (x - r, y), (x - r / 4, y - r / 4)], fill=(255, 236, 150))


def _wok(d):
    _stick(d, [(496, 170), (624, 130)], DARK_WOOD, 20)
    d.pieslice([272, 82, 512, 262], 0, 180, fill=(66, 68, 80), outline=INK)
    d.ellipse([272, 150, 512, 194], fill=(104, 108, 122), outline=INK)
    for x, y, colour in ((330, 120, (110, 170, 70)), (378, 90, RED), (420, 126, GOLD), (452, 96, (110, 170, 70)),
                         (362, 142, (240, 150, 60))):
        d.ellipse([x, y, x + 26, y + 18], fill=colour, outline=INK)
    for x in (330, 400, 462):
        d.polygon([(x, 290), (x + 16, 252), (x + 32, 290)], fill=(244, 132, 44))


def _knife(d):
    d.polygon([(330, 148), (590, 132), (556, 184), (480, 208), (330, 208)], fill=STEEL, outline=INK)
    d.line([(344, 162), (560, 148)], fill=(246, 248, 255), width=7)
    d.rounded_rectangle([200, 162, 336, 206], radius=18, fill=DARK_WOOD, outline=INK)
    for x in (232, 268, 304):
        d.ellipse([x - 6, 178, x + 6, 190], fill=GOLD, outline=INK)


def _bag(d):
    d.arc([330, 56, 470, 170], 180, 360, fill=INK, width=18)
    d.arc([334, 60, 466, 166], 180, 360, fill=DARK_WOOD, width=10)
    d.rounded_rectangle([296, 110, 504, 286], radius=22, fill=GOLD, outline=INK)
    d.rectangle([298, 140, 502, 156], fill=(196, 134, 34))
    d.pieslice([356, 164, 444, 252], 0, 180, fill=RED, outline=INK)
    for x in (382, 400, 418):
        d.line([(x, 200), (x - 7, 189), (x, 178)], fill=INK, width=4)


def _charm(d):
    white = (250, 246, 238)
    for x in (330, 424):
        d.polygon([(x, 120), (x + 14, 62), (x + 52, 100)], fill=white, outline=INK)
        d.polygon([(x + 13, 108), (x + 20, 80), (x + 39, 100)], fill=(236, 130, 140))
    d.ellipse([318, 180, 482, 300], fill=white, outline=INK)
    d.ellipse([322, 82, 478, 208], fill=white, outline=INK)
    for x in (366, 434):
        d.arc([x - 16, 130, x + 16, 154], 200, 340, fill=INK, width=5)
    d.polygon([(392, 158), (408, 158), (400, 168)], fill=(236, 130, 140))
    d.rounded_rectangle([340, 194, 460, 208], radius=6, fill=RED, outline=INK)
    d.ellipse([388, 200, 412, 224], fill=GOLD, outline=INK)
    d.ellipse([464, 108, 510, 190], fill=white, outline=INK)  # raised paw
    d.ellipse([370, 228, 430, 288], fill=GOLD, outline=INK)   # coin


DRAWINGS = {
    "weapons": {"slingshot": _slingshot, "bow": _bow, "shotgun": _shotgun, "rifle": _rifle},
    "kitchen": {"pot": _pot, "stove": _stove, "chopsticks": _chopsticks, "wok": _wok, "knife": _knife,
                "bag": _bag, "charm": _charm},
}
BACKDROPS = {"weapons": ((44, 74, 66), (22, 36, 40)), "kitchen": ((104, 54, 56), (44, 28, 40))}


def draw_gear(category, key):
    """PNG of a weapon or kitchen tool on its display stand."""
    image = Image.new("RGB", (W * S, H * S))
    d = KitchenPen(image)
    _gradient(d, *BACKDROPS[category], 0, H)
    _soft(image, "ellipse", [220, 10, 580, 330], (255, 236, 190, 70), 40)
    _soft(image, "ellipse", [250, 286, 550, 318], (0, 0, 0, 130), 8)
    DRAWINGS[category][key](d)
    data = io.BytesIO()
    image.resize((W, H), Image.LANCZOS).save(data, "PNG")
    data.seek(0)
    return data


async def picture(category, key, member, guild, wallet):
    """PNG for any shop item. Cosmetics show the member's own card wearing them."""
    if category in DRAWINGS:
        return draw_gear(category, key)
    from commands.levels.cards import create_leaderboard_card, create_rank_card  # cards imports this package
    if category == "boards":
        return await create_leaderboard_card(guild, [(member.id, 250, 250)], 0, board=key)
    look = {"background": wallet.get("background", "default"), "frame": wallet.get("frame", "none")}
    look["background" if category == "backgrounds" else "frame"] = key
    return await create_rank_card(member, 5, 60, 100, (1, 1, 250), **look)
