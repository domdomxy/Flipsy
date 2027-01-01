"""Draws the hunting scene."""
import io

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import world

from .games import COLUMNS, ROWS

W, H = 800, 480
TOP = 180  # where the meadow starts
CELL_W, CELL_H = W // COLUMNS, (H - TOP) // ROWS
S = 2  # drawn at twice the size then shrunk, which smooths every edge
INK = (38, 28, 24)


class Pen:
    """ImageDraw in scene coordinates, at S times the resolution."""

    def __init__(self, image):
        self.d = ImageDraw.Draw(image, "RGBA" if image.mode == "RGB" else None)

    def _draw(self, shape, xy, **options):
        if isinstance(xy[0], (tuple, list)):
            xy = [(x * S, y * S) for x, y in xy]
        else:
            xy = [value * S for value in xy]
        for key in ("width", "radius"):
            if key in options:
                options[key] *= S
        getattr(self.d, shape)(xy, **options)

    def ellipse(self, xy, **options):
        self._draw("ellipse", xy, **options)

    def line(self, xy, **options):
        self._draw("line", xy, **options)

    def polygon(self, xy, **options):
        self._draw("polygon", xy, **options)

    def rectangle(self, xy, **options):
        self._draw("rectangle", xy, **options)

    def rounded_rectangle(self, xy, **options):
        self._draw("rounded_rectangle", xy, **options)


def _blend(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def _ground(d, colour, tuft):
    light, dark = _blend(colour, (255, 255, 220), 0.12), _blend(colour, (0, 0, 20), 0.28)
    for y in range(TOP, H, 3):  # paler at the horizon, deeper up close
        d.rectangle([0, y, W, y + 3], fill=_blend(light, dark, (y - TOP) / (H - TOP)))
    for i in range(320):
        x, y = (i * 137 + i // 7 * 31) % W, TOP + 8 + (i * 89) % (H - TOP - 8)
        size = 4 + 6 * (y - TOP) // (H - TOP)  # nearer tufts are bigger
        d.line([(x, y), (x + size // 2, y - size), (x + size, y)], fill=tuft, width=2)


def _cloud(d, x, y, colour=(255, 255, 255, 150)):
    for a, b, r in ((0, 8, 18), (24, 0, 26), (52, 8, 19)):
        d.ellipse([x + a - r, y + b - r, x + a + r, y + b + r * 0.7], fill=colour)


def _hills(d, colour, height, phase):
    points = [(x, TOP - height - ((x + phase) % 260 - 130) ** 2 // -500 - 30) for x in range(0, W + 20, 20)]
    d.polygon([(0, TOP), *points, (W, TOP)], fill=colour)


def _sky(d, top, bottom):
    for y in range(TOP):
        d.rectangle([0, y, W, y + 1], fill=_blend(top, bottom, y / TOP))


def _woods(d):
    _sky(d, (90, 130, 200), (250, 200, 140))
    for r, alpha in ((60, 40), (47, 70)):
        d.ellipse([655 - r, 65 - r, 655 + r, 65 + r], fill=(255, 232, 160, alpha))
    d.ellipse([620, 30, 690, 100], fill=(255, 236, 170))
    _cloud(d, 120, 45)
    _cloud(d, 390, 30)
    for offset, base, colour in ((25, 40, (82, 126, 112)), (0, 0, (30, 78, 52))):  # far trees, near trees
        for i in range(18):
            x, height = i * 50 + offset, 60 + (i * 37) % 70 + base // 2
            for step in range(3):  # tiers make a pine
                top = TOP - height + step * height * 0.25
                wide = 18 + step * 10
                d.polygon([(x - wide, top + height * 0.45), (x, top), (x + wide, top + height * 0.45)],
                          fill=_blend(colour, (0, 0, 0), step * 0.08))
            d.rectangle([x - 4, TOP - height * 0.3, x + 4, TOP + 6], fill=(66, 48, 34))
    _ground(d, (108, 158, 74), (70, 118, 52))
    for i in range(22):  # flowers and mushrooms
        x, y = (i * 211 + 40) % W, TOP + 30 + (i * 97) % (H - TOP - 40)
        if i % 4:
            for a, b in ((-4, 0), (4, 0), (0, -4), (0, 4)):
                d.ellipse([x + a - 3, y + b - 3, x + a + 3, y + b + 3], fill=(250, 244, 230))
            d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(240, 190, 60))
        else:
            d.rectangle([x - 3, y, x + 3, y + 9], fill=(238, 228, 208))
            d.ellipse([x - 10, y - 8, x + 10, y + 4], fill=(196, 66, 54))


def _marsh(d):
    _sky(d, (108, 136, 140), (188, 202, 180))
    for x in (60, 300, 690):  # dead trees in the mist
        d.line([(x, TOP), (x + 8, 60)], fill=(82, 86, 78), width=10)
        d.line([(x + 6, 100), (x - 34, 62)], fill=(82, 86, 78), width=6)
        d.line([(x + 7, 90), (x + 42, 56)], fill=(82, 86, 78), width=5)
    for y in (128, 152):
        for x in range(-60, W, 190):
            d.ellipse([x, y, x + 240, y + 22], fill=(196, 208, 192))
    _ground(d, (92, 116, 82), (64, 92, 58))
    for x, y in ((40, 200), (330, 440), (600, 210), (700, 400), (120, 390)):
        d.ellipse([x, y, x + 110, y + 34], fill=(70, 112, 118))
        d.ellipse([x + 12, y + 5, x + 86, y + 17], fill=(120, 170, 170, 110))
        d.ellipse([x + 20, y + 9, x + 52, y + 21], fill=(86, 148, 74))
        d.ellipse([x + 62, y + 14, x + 84, y + 24], fill=(86, 148, 74))
    for i in range(30):  # reeds
        x = (i * 83) % W
        d.line([(x, TOP + 14), (x + 4, TOP - 24)], fill=(88, 104, 58), width=3)
        d.ellipse([x + 1, TOP - 38, x + 8, TOP - 20], fill=(116, 82, 48))
    for i in range(24):  # fireflies
        x, y = (i * 191 + i * i * 37) % W, 60 + (i * 73 + i * i * 11) % 300
        d.ellipse([x - 6, y - 6, x + 6, y + 6], fill=(230, 255, 150, 50))
        d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(240, 255, 170))


def _ridge(d):
    _sky(d, (70, 118, 190), (196, 222, 244))
    _cloud(d, 60, 40)
    _cloud(d, 640, 34)
    _hills(d, (138, 160, 190), 20, 90)
    for left, peak, right, high in ((-60, 130, 330, 40), (210, 430, 660, 18), (520, 700, 900, 62)):
        d.polygon([(left, TOP), (peak, high), (right, TOP)], fill=(96, 108, 136))
        d.polygon([(peak - (peak - left) * 0.3, high + (TOP - high) * 0.3), (peak, high),
                   (peak + (right - peak) * 0.3, high + (TOP - high) * 0.3)], fill=(244, 248, 252))
    _ground(d, (150, 150, 146), (120, 122, 118))
    for x, y in ((60, 230), (350, 420), (560, 260), (740, 450), (210, 330)):
        d.ellipse([x, y, x + 60, y + 28], fill=(118, 116, 116))
        d.ellipse([x + 8, y, x + 42, y + 10], fill=(232, 238, 244))
    for x in (20, 130, 640, 770):  # snowy shrubs
        for step in range(3):
            y = TOP - 8 + step * 14
            d.polygon([(x - 14 - step * 6, y + 20), (x, y - 6), (x + 14 + step * 6, y + 20)], fill=(52, 92, 82))
            d.polygon([(x - 7, y + 4), (x, y - 6), (x + 7, y + 4)], fill=(240, 246, 250))
    for i in range(90):  # falling snow
        x, y = (i * 173) % W, (i * 67) % H
        d.ellipse([x, y, x + 3, y + 3], fill=(255, 255, 255, 190))


def _hollow(d):
    _sky(d, (30, 14, 36), (150, 50, 40))
    d.ellipse([90, 26, 160, 96], fill=(232, 120, 90))
    d.polygon([(330, TOP), (470, 45), (520, 45), (660, TOP)], fill=(48, 34, 44))
    d.line([(495, 48), (486, 100), (505, 140), (496, TOP)], fill=(255, 140, 40), width=8)
    for i in range(12):  # jagged rocks
        x, height = i * 72, 30 + (i * 53) % 60
        d.polygon([(x - 30, TOP), (x + 6, TOP - height), (x + 34, TOP)], fill=(38, 28, 38))
    _ground(d, (82, 66, 68), (60, 46, 52))
    for x, y in ((50, 420), (270, 230), (520, 350), (690, 200)):
        crack = [(x, y), (x + 26, y + 10), (x + 40, y + 4), (x + 72, y + 18)]
        d.line(crack, fill=(255, 90, 30, 80), width=14)
        d.line(crack, fill=(255, 150, 50), width=4)
    for i in range(45):  # embers
        x, y = (i * 157) % W, 20 + (i * 101) % 430
        d.ellipse([x, y, x + 4, y + 4], fill=(255, 150 + i % 80, 60, 200))


SCENES = {"Whispering Woods": (_woods, (128, 172, 94)), "Misty Marsh": (_marsh, (116, 140, 104)),
          "Highland Ridge": (_ridge, (176, 176, 172)), "Dragon's Hollow": (_hollow, (112, 92, 92))}


def _animal(d, name, x, y, shadow=(72, 112, 54)):
    def oval(a, b, c, e, fill):
        d.ellipse([x + a, y + b, x + c, y + e], fill=fill, outline=INK, width=1)
        if fill == eye:  # a glint brings the face to life
            d.ellipse([x + a + 1, y + b + 1, x + a + 3, y + b + 3], fill=(255, 255, 255))

    def line(*points, fill, width=5):
        d.line([(x + a, y + b) for a, b in points], fill=fill, width=width, joint="curve")

    eye = (20, 15, 10)
    if name == "rabbit":
        fur = (190, 180, 170)
        oval(8, -42, 19, -6, fur)
        oval(22, -40, 33, -4, fur)
        oval(-30, -4, 18, 30, fur)
        oval(2, -16, 36, 16, fur)
        oval(-38, 4, -22, 20, (250, 250, 245))
        oval(22, -6, 27, -1, eye)
    elif name == "duck":
        line((-4, 22), (-4, 34), fill=(230, 140, 40))
        line((10, 22), (10, 34), fill=(230, 140, 40))
        oval(-34, -4, 22, 28, (140, 100, 70))
        oval(4, -26, 32, 2, (40, 120, 80))
        d.polygon([(x + 29, y - 15), (x + 47, y - 10), (x + 29, y - 5)], fill=(240, 180, 40))
        oval(-22, 4, 10, 20, (110, 78, 55))
        oval(20, -18, 25, -13, eye)
    elif name == "boar":
        fur = (92, 66, 52)
        for a in (-24, -10, 10, 22):
            line((a, 14), (a, 34), fill=(60, 42, 34), width=7)
        oval(-38, -18, 24, 24, fur)
        oval(8, -14, 46, 22, fur)
        d.polygon([(x + 14, y - 10), (x + 18, y - 28), (x + 28, y - 12)], fill=fur)
        oval(36, 0, 52, 16, (180, 130, 115))
        line((36, 16), (44, 22), (46, 12), fill=(245, 240, 220), width=3)
        oval(28, -4, 33, 1, eye)
    elif name == "squirrel":
        fur, tail = (176, 92, 46), (196, 112, 58)
        oval(-42, -34, -10, 24, tail)
        oval(-18, -6, 20, 30, fur)
        d.polygon([(x + 10, y - 22), (x + 14, y - 38), (x + 21, y - 22)], fill=fur)
        oval(2, -26, 32, 2, fur)
        oval(22, -18, 27, -13, eye)
        oval(14, 10, 28, 22, (130, 88, 46))
    elif name == "frog":
        skin = (78, 164, 66)
        oval(-38, 10, -10, 30, skin)
        oval(10, 10, 38, 30, skin)
        oval(-28, -8, 28, 28, skin)
        for a in (-20, 6):
            oval(a, -22, a + 16, -4, skin)
            oval(a + 5, -18, a + 11, -10, eye)
        line((-14, 10), (0, 16), (14, 10), fill=(34, 70, 34), width=3)
    elif name == "crocodile":
        skin = (62, 108, 58)
        d.polygon([(x - 56, y + 14), (x - 18, y - 4), (x - 18, y + 22)], fill=skin)
        for a in (-18, 8):
            line((a, 16), (a - 4, 32), fill=skin, width=8)
        oval(-30, -8, 22, 24, skin)
        oval(10, -2, 54, 18, skin)
        oval(10, -16, 26, 0, skin)
        oval(17, -12, 21, -7, eye)
        for a in range(28, 52, 7):
            d.polygon([(x + a, y + 12), (x + a + 3, y + 19), (x + a + 6, y + 12)], fill=(245, 240, 220))
        for a in (-24, -12, 0):
            d.polygon([(x + a, y - 6), (x + a + 6, y - 16), (x + a + 12, y - 6)], fill=(44, 82, 42))
    elif name == "goat":
        fur = (236, 232, 222)
        for a in (-24, -12, 6, 16):
            line((a, 10), (a, 34), fill=(150, 142, 130), width=6)
        oval(-34, -12, 22, 20, fur)
        oval(10, -34, 38, -6, fur)
        line((18, -30), (6, -48), (-6, -44), fill=(130, 110, 82), width=5)
        line((26, -32), (20, -52), (8, -54), fill=(130, 110, 82), width=5)
        d.polygon([(x + 28, y - 8), (x + 34, y + 8), (x + 36, y - 10)], fill=fur)
        oval(26, -26, 31, -21, eye)
    elif name == "eagle":
        brown = (98, 66, 40)
        for side in (-1, 1):
            d.polygon([(x, y - 6), (x + side * 56, y - 34), (x + side * 44, y - 12),
                       (x + side * 50, y - 4), (x + side * 30, y + 2), (x, y + 12)],
                      fill=brown, outline=(35, 25, 20))
        d.polygon([(x - 12, y + 16), (x, y + 36), (x + 12, y + 16)], fill=brown)
        oval(-15, -10, 15, 24, brown)
        oval(-12, -30, 12, -6, (248, 246, 238))
        d.polygon([(x + 8, y - 22), (x + 24, y - 15), (x + 9, y - 11)], fill=(244, 188, 40))
        oval(2, -23, 7, -18, eye)
    elif name == "bear":
        fur = (112, 76, 52)
        for a in (-24, -8, 10, 22):
            line((a, 12), (a, 34), fill=(84, 56, 38), width=11)
        oval(-40, -22, 22, 26, fur)
        oval(8, -40, 22, -26, fur)
        oval(34, -40, 48, -26, fur)
        oval(10, -34, 48, 4, fur)
        oval(28, -18, 50, 0, (182, 148, 112))
        oval(44, -14, 50, -8, eye)
        oval(25, -24, 30, -19, eye)
    elif name == "wolf":
        fur = (122, 126, 138)
        d.polygon([(x - 26, y - 2), (x - 54, y - 20), (x - 44, y + 10), (x - 28, y + 10)],
                  fill=fur, outline=(35, 25, 20))
        for a in (-24, -12, 6, 16):
            line((a, 8), (a, 35), fill=(96, 100, 112), width=7)
        oval(-34, -12, 22, 18, fur)
        d.polygon([(x + 12, y - 24), (x + 14, y - 46), (x + 26, y - 30)], fill=fur)
        d.polygon([(x + 28, y - 30), (x + 38, y - 45), (x + 40, y - 24)], fill=fur)
        oval(10, -34, 42, -4, fur)
        d.polygon([(x + 34, y - 24), (x + 58, y - 12), (x + 36, y - 6)], fill=(200, 202, 210))
        oval(54, -15, 60, -9, eye)
        oval(29, -23, 34, -18, (250, 200, 50))
    elif name == "drake":
        scale, wing = (178, 46, 54), (110, 30, 62)
        line((-20, 16), (-42, 26), (-56, 12), fill=scale, width=10)
        d.polygon([(x - 6, y - 4), (x - 46, y - 46), (x - 24, y - 34), (x - 20, y - 52),
                   (x - 4, y - 34), (x + 8, y - 48), (x + 10, y - 6)], fill=wing, outline=(35, 20, 25))
        for a in (-18, 10):
            line((a, 18), (a, 34), fill=scale, width=8)
        oval(-28, -8, 22, 26, scale)
        line((14, 2), (28, -20), fill=scale, width=14)
        oval(18, -34, 48, -12, scale)
        line((24, -32), (16, -48), fill=(238, 214, 150), width=5)
        line((32, -34), (30, -50), fill=(238, 214, 150), width=5)
        oval(34, -28, 40, -22, (255, 214, 60))
        oval(-12, 6, 12, 22, (232, 160, 96))
    else:  # deer and golden stag
        gold = name == "golden stag"
        fur = (232, 184, 48) if gold else (166, 112, 66)
        horn = (255, 236, 150) if gold else (222, 205, 170)
        for a in (-24, -12, 8, 18):
            line((a, 8), (a, 36), fill=fur, width=6)
        oval(-34, -12, 22, 18, fur)
        line((14, 2), (26, -26), fill=fur, width=14)
        oval(16, -40, 44, -20, fur)
        line((24, -36), (16, -56), (6, -62), fill=horn, width=4)
        line((30, -38), (36, -58), (48, -64), fill=horn, width=4)
        line((17, -54), (22, -66), fill=horn, width=4)
        line((35, -54), (30, -66), fill=horn, width=4)
        oval(32, -34, 36, -30, eye)
        if gold:
            for a, b in ((-42, -34), (50, -8), (-6, -44)):
                line((a - 6, b), (a + 6, b), fill=(255, 250, 200), width=2)
                line((a, b - 6), (a, b + 6), fill=(255, 250, 200), width=2)


def _sprite(name):
    """The animal on its own layer: shaded from above, then outlined like a sticker."""
    if name in world.SPRITES:  # a staff picture, cut to a circle like a sticker
        side = int(110 * S * 1.3)
        with Image.open(io.BytesIO(world.SPRITES[name])) as source:
            picture = source.convert("RGBA").resize((side, side), Image.LANCZOS)
        mask = Image.new("L", picture.size)
        ImageDraw.Draw(mask).ellipse([0, 0, side - 1, side - 1], fill=255)
        picture.putalpha(mask)
        return picture
    size = 160
    layer = Image.new("RGBA", (size * S, size * S))
    _animal(Pen(layer), name, size // 2, size // 2 + 12)
    alpha = layer.getchannel("A")
    shade = Image.linear_gradient("L").resize(layer.size).point(lambda v: 285 - v // 2)
    layer = Image.merge("RGBA", [ImageChops.multiply(channel, shade) for channel in layer.split()[:3]] + [alpha])
    dark = alpha.filter(ImageFilter.MaxFilter(5))
    rim = dark.filter(ImageFilter.MaxFilter(9))
    sticker = Image.new("RGBA", layer.size)
    sticker.paste((255, 250, 235, 235), mask=rim)
    sticker.paste((*INK, 255), mask=dark)
    sticker.alpha_composite(layer)
    return sticker.resize((int(size * S * 1.3),) * 2, Image.LANCZOS)


def render(hunt):
    """PNG of the current state, as a file-like object."""
    image = Image.new("RGB", (W * S, H * S))
    d = Pen(image)
    scenery, grid = SCENES.get(hunt.area, SCENES["Whispering Woods"])
    if not world.backdrop("area", hunt.area, image):
        scenery(d)

    def centre(cell):
        return cell[0] * CELL_W + CELL_W // 2, TOP + cell[1] * CELL_H + CELL_H // 2

    for column in range(COLUMNS):  # the squares you can aim at
        for row in range(ROWS):
            x, y = column * CELL_W, TOP + row * CELL_H
            d.rounded_rectangle([x + 5, y + 5, x + CELL_W - 5, y + CELL_H - 5], radius=14,
                                fill=(255, 255, 255, 14), outline=(255, 255, 255, 46), width=1)
    ax, ay = centre(hunt.aim)
    d.rounded_rectangle([ax - CELL_W // 2 + 5, ay - CELL_H // 2 + 5, ax + CELL_W // 2 - 5, ay + CELL_H // 2 - 5],
                        radius=14, fill=(255, 70, 60, 45), outline=(255, 235, 220, 220), width=3)
    tx, ty = centre(hunt.target)
    if hunt.state != "escaped":
        d.ellipse([tx - 48, ty + 30, tx + 48, ty + 48], fill=(0, 0, 0, 70))
        sprite = _sprite(hunt.animal)
        image.paste(sprite, (tx * S - sprite.width // 2, ty * S - sprite.height // 2 - 18 * S), sprite)
    if hunt.state == "hit":
        for a, b in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            d.line([(tx + a * 34, ty + b * 28), (tx + a * 66, ty + b * 52)], fill=(255, 236, 80), width=7)
    for colour, width in (((255, 255, 255), 8), ((225, 45, 45), 4)):  # white rim keeps it visible anywhere
        d.ellipse([ax - 40, ay - 40, ax + 40, ay + 40], outline=colour, width=width)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            d.line([(ax + dx * 26, ay + dy * 26), (ax + dx * 56, ay + dy * 56)], fill=colour, width=width)
    d.ellipse([ax - 4, ay - 4, ax + 4, ay + 4], fill=(225, 45, 45))
    if hunt.shots:  # remaining ammunition
        d.rounded_rectangle([12, 12, 22 + hunt.shots * 24, 62], radius=14, fill=(20, 18, 24, 150))
    for shot in range(hunt.shots):
        x = 22 + shot * 24
        d.rounded_rectangle([x, 22, x + 14, 52], radius=6, fill=(240, 196, 70), outline=(60, 45, 20), width=2)
        d.rectangle([x, 42, x + 14, 45], fill=(150, 108, 40))
    image = image.resize((W, H), Image.LANCZOS)

    data = io.BytesIO()
    image.save(data, "PNG")
    data.seek(0)
    return data


def render_habitat(area, animal):
    """The map an animal lives on, with the animal standing in it. Used by !item."""
    image = Image.new("RGB", (W * S, H * S))
    d = Pen(image)
    if not world.backdrop("area", area, image):
        SCENES.get(area, SCENES["Whispering Woods"])[0](d)
    x, y = W // 2, TOP + 115
    d.ellipse([x - 90, y + 50, x + 90, y + 82], fill=(0, 0, 0, 70))
    sprite = _sprite(animal)
    sprite = sprite.resize((round(sprite.width * 1.5), round(sprite.height * 1.5)), Image.LANCZOS)
    image.paste(sprite, (x * S - sprite.width // 2, y * S - sprite.height // 2), sprite)
    data = io.BytesIO()
    image.resize((W, H), Image.LANCZOS).crop((0, 60, W, 440)).save(data, "PNG")
    data.seek(0)
    return data
