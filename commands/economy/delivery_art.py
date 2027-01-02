"""Draws the place an order was delivered to, with the scooter parked outside."""
import io

from PIL import Image

from . import world

from .hunt_art import INK, S, _blend
from .kitchen_art import H, W, KitchenPen, _gradient, _soft

GROUND = 250  # where the pavement starts


def _ground(d, pavement, road):
    d.rectangle([0, GROUND, W, GROUND + 30], fill=pavement)
    d.rectangle([0, GROUND + 30, W, H], fill=road)
    for x in range(20, W, 120):  # lane markings
        d.rounded_rectangle([x, 318, x + 60, 326], radius=3, fill=_blend(road, (255, 240, 190), 0.6))


def _windows(d, x0, y0, x1, y1, lit, dark, step_x=34, step_y=34):
    for row, y in enumerate(range(y0, y1 - 18, step_y)):
        for column, x in enumerate(range(x0, x1 - 16, step_x)):
            d.rounded_rectangle([x, y, x + 18, y + 20], radius=2, fill=lit if (row * 3 + column) % 4 else dark)


def _alley(image, d):
    _gradient(d, (246, 164, 110), (250, 212, 160), 0, GROUND)
    for i, (x, width, height, colour) in enumerate((
            (0, 170, 190, (176, 104, 82)), (170, 130, 150, (206, 160, 112)), (300, 190, 210, (140, 92, 96)),
            (490, 140, 165, (188, 130, 90)), (630, 170, 200, (128, 110, 112)))):
        top = GROUND - height
        d.rectangle([x, top, x + width, GROUND], fill=colour, outline=INK)
        d.rectangle([x - 4, top - 10, x + width + 4, top], fill=_blend(colour, INK, 0.4))
        _windows(d, x + 18, top + 20, x + width, GROUND - 76, (255, 226, 150), (80, 70, 84), 40, 40)
        door = x + width // 2 - 20
        d.rounded_rectangle([door, GROUND - 62, door + 40, GROUND], radius=6, fill=(92, 60, 44), outline=INK)
        d.ellipse([door + 30, GROUND - 32, door + 35, GROUND - 27], fill=(240, 200, 90))
    d.line([(20, 96), (200, 128), (420, 92), (640, 122), (790, 94)], fill=INK, width=2)  # washing line
    for x, y, colour in ((110, 112, (220, 80, 70)), (260, 120, (90, 150, 200)), (540, 108, (250, 246, 230))):
        d.polygon([(x, y), (x + 34, y + 3), (x + 30, y + 34), (x + 3, y + 31)], fill=colour, outline=INK)
    _ground(d, (182, 160, 140), (98, 90, 92))


def _office(image, d):
    _gradient(d, (132, 192, 238), (216, 238, 250), 0, GROUND)
    for x, y in ((90, 50), (620, 34), (420, 66)):  # clouds
        for dx, radius in ((0, 18), (26, 26), (54, 18)):
            d.ellipse([x + dx - radius, y - radius, x + dx + radius, y + radius * 0.6], fill=(255, 255, 255))
    for x, height, colour in ((20, 150, (150, 170, 196)), (640, 170, (142, 164, 190))):
        d.rectangle([x, GROUND - height, x + 140, GROUND], fill=colour)
        _windows(d, x + 14, GROUND - height + 14, x + 140, GROUND, (196, 222, 244), (112, 134, 166))
    d.rectangle([250, 24, 560, GROUND], fill=(74, 104, 142), outline=INK)  # the tower
    for x in range(264, 540, 42):
        for y in range(40, 170, 30):
            d.rectangle([x, y, x + 34, y + 22], fill=(160, 206, 236))
            d.line([(x + 4, y + 18), (x + 18, y + 4)], fill=(226, 244, 255), width=2)
    d.rectangle([330, 178, 480, 192], fill=(236, 240, 244), outline=INK)  # entrance canopy
    d.rectangle([350, 192, 460, GROUND], fill=(188, 224, 244), outline=INK)
    d.line([(405, 192), (405, GROUND)], fill=INK, width=3)
    for x in (300, 510):  # planters
        d.ellipse([x - 26, 196, x + 26, 236], fill=(82, 152, 88), outline=INK)
        d.rectangle([x - 16, 228, x + 16, GROUND], fill=(150, 108, 80), outline=INK)
    _ground(d, (204, 206, 212), (92, 98, 110))


def _market(image, d):
    _gradient(d, (22, 14, 48), (80, 34, 100), 0, GROUND)
    for x, height in zip(range(0, W, 90), (130, 180, 110, 200, 140, 170, 120, 190, 150)):
        d.rectangle([x, GROUND - height, x + 76, GROUND], fill=(36, 22, 66))
        _windows(d, x + 10, GROUND - height + 12, x + 76, GROUND - 110, (246, 120, 200), (58, 40, 92), 24, 28)
    for x, colour in ((70, (240, 70, 140)), (300, (50, 210, 220)), (530, (250, 190, 60))):
        _soft(image, "ellipse", [x - 30, 90, x + 210, 220], (*colour, 90), 22)
        d.rectangle([x + 14, 160, x + 22, GROUND], fill=INK)
        d.rectangle([x + 158, 160, x + 166, GROUND], fill=INK)
        for i in range(6):  # striped awning
            left = x + i * 30
            fill = colour if i % 2 == 0 else (250, 244, 235)
            d.pieslice([left, 134, left + 30, 176], 0, 180, fill=fill)
            d.rectangle([left, 134, left + 30, 156], fill=fill)
        d.rounded_rectangle([x + 8, 204, x + 172, GROUND], radius=6, fill=(64, 40, 60), outline=colour, width=3)
        for i in range(4):  # goods on the counter
            d.ellipse([x + 28 + i * 34, 188, x + 52 + i * 34, 208], fill=colour, outline=INK)
    d.line([(0, 70), (200, 104), (400, 68), (600, 104), (800, 70)], fill=(20, 16, 30), width=2)
    for i in range(1, 16):  # string of bulbs
        x = i * 50
        y = 70 + 34 * (1 - abs((x % 400) - 200) / 200)
        _soft(image, "ellipse", [x - 14, y - 8, x + 14, y + 20], (255, 220, 120, 130), 6)
        d.ellipse([x - 5, y, x + 5, y + 12], fill=(255, 234, 160))
    _ground(d, (84, 62, 104), (36, 28, 56))


def _penthouse(image, d):
    _gradient(d, (20, 24, 56), (96, 74, 124), 0, GROUND)
    for i in range(50):  # stars
        x, y = (i * 191) % W, (i * 53) % 110
        d.ellipse([x, y, x + 2, y + 2], fill=(236, 236, 250))
    _soft(image, "ellipse", [640, 10, 760, 130], (255, 236, 180, 110), 16)
    d.ellipse([672, 40, 728, 96], fill=(250, 238, 196))  # moon
    for x, height in zip(range(0, W, 70), (60, 96, 74, 110, 66, 90, 58, 104, 78, 92, 64, 88)):
        d.rectangle([x, GROUND - height, x + 58, GROUND], fill=(40, 38, 74))
        _windows(d, x + 8, GROUND - height + 10, x + 58, GROUND, (246, 206, 120), (40, 38, 74), 22, 26)
    d.rectangle([250, 60, 560, 76], fill=(212, 172, 84), outline=INK)  # roof
    d.rectangle([266, 76, 544, GROUND], fill=(48, 40, 62), outline=INK)
    for x in (282, 414):  # tall windows, warm inside
        d.rectangle([x, 94, x + 114, GROUND - 14], fill=(250, 214, 140), outline=(212, 172, 84), width=5)
        d.line([(x + 57, 94), (x + 57, GROUND - 14)], fill=(212, 172, 84), width=3)
    for x in (282, 528):  # curtains
        d.polygon([(x, 98), (x + 30, 98), (x + 8, GROUND - 18), (x, GROUND - 18)], fill=(150, 40, 70))
    d.line([(405, 76), (405, 100)], fill=(212, 172, 84), width=3)  # chandelier
    d.polygon([(385, 112), (405, 96), (425, 112)], fill=(255, 240, 190), outline=(212, 172, 84))
    _ground(d, (228, 220, 214), (60, 52, 76))
    for x in range(0, W, 46):  # balcony rail
        d.rectangle([x, 232, x + 6, GROUND], fill=(212, 172, 84))
    d.rectangle([0, 228, W, 235], fill=(212, 172, 84), outline=INK)


def _scooter(image, d, paint):
    _soft(image, "ellipse", [70, 298, 280, 326], (0, 0, 0, 130), 6)
    for x in (112, 236):  # wheels
        d.ellipse([x - 27, 265, x + 27, 319], fill=(34, 30, 34), outline=INK)
        d.ellipse([x - 11, 281, x + 11, 303], fill=(196, 200, 210), outline=INK)
    d.polygon([(96, 270), (112, 244), (172, 244), (188, 286), (214, 286), (226, 222), (242, 222),
               (250, 274), (226, 270), (206, 298), (138, 298), (130, 270)], fill=paint, outline=INK)
    d.rounded_rectangle([122, 232, 176, 246], radius=6, fill=(48, 36, 34), outline=INK)  # seat
    d.line([(234, 224), (228, 200), (212, 198)], fill=INK, width=6)  # handlebar
    d.ellipse([238, 228, 254, 244], fill=(255, 232, 150), outline=INK)


def _wheels(d, xs, radius):
    for x in xs:
        d.ellipse([x - radius, 319 - 2 * radius, x + radius, 319], fill=(34, 30, 34), outline=INK)
        d.ellipse([x - radius + 8, 327 - 2 * radius, x + radius - 8, 311], fill=(196, 200, 210), outline=INK)


def _bicycle(image, d, paint):
    _soft(image, "ellipse", [70, 298, 280, 326], (0, 0, 0, 130), 6)
    _wheels(d, (108, 244), 32)
    for line in ([(108, 287), (150, 240), (214, 240), (178, 287), (108, 287)], [(178, 287), (140, 222)],
                 [(244, 287), (208, 214), (232, 208)]):
        d.line(line, fill=paint, width=8)
    d.rounded_rectangle([124, 214, 158, 224], radius=5, fill=(48, 36, 34), outline=INK)


def _car(image, d, paint):
    _soft(image, "ellipse", [50, 298, 310, 328], (0, 0, 0, 130), 6)
    d.polygon([(110, 252), (140, 206), (232, 206), (270, 252)], fill=paint, outline=INK)
    for window in ([(126, 250), (148, 216), (180, 216), (180, 250)], [(192, 250), (192, 216), (224, 216), (252, 250)]):
        d.polygon(window, fill=(186, 222, 240), outline=INK)
    d.rounded_rectangle([58, 248, 314, 300], radius=20, fill=paint, outline=INK)
    d.ellipse([296, 260, 312, 276], fill=(255, 232, 150), outline=INK)
    _wheels(d, (112, 258), 25)


def _walker(image, d, paint):
    _soft(image, "ellipse", [110, 304, 210, 326], (0, 0, 0, 130), 5)
    d.line([(158, 270), (140, 316)], fill=INK, width=12)
    d.line([(166, 270), (188, 316)], fill=INK, width=12)
    d.rounded_rectangle([140, 206, 180, 276], radius=14, fill=paint, outline=INK)
    d.ellipse([144, 168, 180, 204], fill=(232, 184, 148), outline=INK)
    d.pieslice([142, 164, 182, 200], 180, 360, fill=paint, outline=INK)


def _bag(d, x, y):
    """The delivery bag with a bowl on it, its top left corner at x, y."""
    d.rounded_rectangle([x, y, x + 64, y + 56], radius=8, fill=(246, 184, 52), outline=INK)
    d.rectangle([x, y + 14, x + 64, y + 20], fill=(190, 130, 30))
    d.pieslice([x + 16, y + 20, x + 48, y + 50], 0, 180, fill=(214, 58, 52), outline=INK)
    for left in (x + 24, x + 32, x + 40):
        d.line([(left, y + 32), (left - 3, y + 27), (left, y + 23)], fill=INK, width=2)


# best first: (upgrade key, drawing, where the bag sits)
VEHICLES = (("car", _car, (74, 150)), ("scooter", _scooter, (60, 190)), ("bicycle", _bicycle, (66, 170)))
PAINT = {1: (214, 58, 52), 2: (44, 148, 150), 3: (232, 178, 40)}  # changes with the vehicle's level


def _ride(image, d, upgrades):
    for key, drawing, spot in VEHICLES:
        level = upgrades.get(key, 0)
        if level:
            drawing(image, d, PAINT[min(level, 3)])
            return _bag(d, *spot)
    _walker(image, d, PAINT[1])
    _bag(d, 90, 206)


SCENES = {"Neighborhood Alley": _alley, "Downtown Office": _office,
          "Neon Night Market": _market, "Royal Penthouse": _penthouse}


def render(place, upgrades=None):
    """PNG of the delivery, as a file-like object."""
    image = Image.new("RGB", (W * S, H * S))
    d = KitchenPen(image)
    if not world.backdrop("place", place, image):
        SCENES.get(place, _alley)(image, d)
    _ride(image, d, upgrades or {})
    data = io.BytesIO()
    image.resize((W, H), Image.LANCZOS).save(data, "PNG")
    data.seek(0)
    return data
