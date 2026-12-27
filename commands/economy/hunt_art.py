"""Draws the hunting scene."""
import io

from PIL import Image, ImageDraw

from .games import COLUMNS, ROWS

W, H = 800, 480
TOP = 180  # where the meadow starts
CELL_W, CELL_H = W // COLUMNS, (H - TOP) // ROWS


def _ground(d, colour, tuft):
    d.rectangle([0, TOP, W, H], fill=colour)
    for i in range(260):
        x, y = (i * 137) % W, TOP + (i * 89) % (H - TOP)
        d.line([(x, y), (x + 3, y - 8), (x + 6, y)], fill=tuft, width=2)


def _sky(d, top, bottom):
    for y in range(TOP):
        t = y / TOP
        d.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))


def _woods(d):
    _sky(d, (90, 130, 200), (250, 200, 140))
    d.ellipse([620, 30, 690, 100], fill=(255, 232, 160))
    for i in range(17):
        x, height = i * 50, 75 + (i * 37) % 70
        d.polygon([(x - 36, TOP + 6), (x, TOP - height), (x + 36, TOP + 6)], fill=(30, 74 + (i % 3) * 9, 52))
    _ground(d, (104, 150, 72), (76, 122, 56))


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
        d.ellipse([x + 20, y + 9, x + 52, y + 21], fill=(86, 148, 74))
    for i in range(30):  # reeds
        x = (i * 83) % W
        d.line([(x, TOP + 14), (x + 4, TOP - 24)], fill=(88, 104, 58), width=3)
        d.ellipse([x + 1, TOP - 38, x + 8, TOP - 20], fill=(116, 82, 48))


def _ridge(d):
    _sky(d, (70, 118, 190), (196, 222, 244))
    for left, peak, right, high in ((-60, 130, 330, 40), (210, 430, 660, 18), (520, 700, 900, 62)):
        d.polygon([(left, TOP), (peak, high), (right, TOP)], fill=(96, 108, 136))
        d.polygon([(peak - (peak - left) * 0.3, high + (TOP - high) * 0.3), (peak, high),
                   (peak + (right - peak) * 0.3, high + (TOP - high) * 0.3)], fill=(244, 248, 252))
    _ground(d, (150, 150, 146), (120, 122, 118))
    for x, y in ((60, 230), (350, 420), (560, 260), (740, 450), (210, 330)):
        d.ellipse([x, y, x + 60, y + 28], fill=(118, 116, 116))
        d.ellipse([x + 8, y, x + 42, y + 10], fill=(232, 238, 244))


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
        d.line([(x, y), (x + 26, y + 10), (x + 40, y + 4), (x + 72, y + 18)], fill=(255, 128, 36), width=4)


SCENES = {"Whispering Woods": (_woods, (128, 172, 94)), "Misty Marsh": (_marsh, (116, 140, 104)),
          "Highland Ridge": (_ridge, (176, 176, 172)), "Dragon's Hollow": (_hollow, (112, 92, 92))}


def _animal(d, name, x, y, shadow=(72, 112, 54)):
    def oval(a, b, c, e, fill):
        d.ellipse([x + a, y + b, x + c, y + e], fill=fill, outline=(35, 25, 20), width=2)

    def line(*points, fill, width=5):
        d.line([(x + a, y + b) for a, b in points], fill=fill, width=width, joint="curve")

    eye = (20, 15, 10)
    d.ellipse([x - 36, y + 24, x + 36, y + 38], fill=shadow)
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


def render(hunt):
    """PNG of the current state, as a file-like object."""
    image = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(image)
    scenery, grid = SCENES.get(hunt.area, SCENES["Whispering Woods"])
    scenery(d)
    for column in range(1, COLUMNS):
        d.line([(column * CELL_W, TOP), (column * CELL_W, H)], fill=grid)
    for row in range(1, ROWS):
        d.line([(0, TOP + row * CELL_H), (W, TOP + row * CELL_H)], fill=grid)

    def centre(cell):
        return cell[0] * CELL_W + CELL_W // 2, TOP + cell[1] * CELL_H + CELL_H // 2

    tx, ty = centre(hunt.target)
    if hunt.state != "escaped":
        _animal(d, hunt.animal, tx, ty, tuple(int(c * 0.62) for c in grid))
    ax, ay = centre(hunt.aim)
    red = (225, 45, 45)
    d.ellipse([ax - 46, ay - 46, ax + 46, ay + 46], outline=red, width=4)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        d.line([(ax + dx * 30, ay + dy * 30), (ax + dx * 62, ay + dy * 62)], fill=red, width=4)
    if hunt.state == "hit":
        for a, b in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            d.line([(tx + a * 20, ty + b * 20), (tx + a * 56, ty + b * 56)], fill=(255, 240, 90), width=7)
    for shot in range(hunt.shots):  # remaining ammunition
        x = 18 + shot * 24
        d.rounded_rectangle([x, 20, x + 14, 56], radius=6, fill=(240, 196, 70), outline=(60, 45, 20), width=2)

    data = io.BytesIO()
    image.save(data, "PNG")
    data.seek(0)
    return data
