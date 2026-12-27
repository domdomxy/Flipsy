"""Draws the kitchen a dish was cooked in, with the bowl on the counter."""
import io

from PIL import Image, ImageDraw

W, H = 800, 340
COUNTER = 230
RIMS = {"Common": (232, 232, 226), "Rare": (80, 150, 230), "Epic": (160, 96, 216), "Legendary": (240, 190, 50)}


def _street_cart(d):
    d.rectangle([0, 0, W, H], fill=(28, 34, 62))
    for i in range(40):  # stars
        x, y = (i * 193) % W, (i * 71) % 130
        d.ellipse([x, y, x + 3, y + 3], fill=(220, 224, 240))
    for x in (90, 710):  # posts
        d.rectangle([x - 8, 50, x + 8, COUNTER], fill=(104, 70, 44))
    for i in range(10):  # striped awning
        x = 60 + i * 68
        colour = (196, 54, 50) if i % 2 == 0 else (236, 226, 204)
        d.rectangle([x, 30, x + 68, 70], fill=colour)
        d.pieslice([x, 45, x + 68, 95], 0, 180, fill=colour)
    for x in (180, 620):  # paper lanterns
        d.line([(x, 90), (x, 112)], fill=(20, 16, 16), width=3)
        d.ellipse([x - 30, 110, x + 30, 182], fill=(224, 76, 48))
        for y in (128, 146, 164):
            d.line([(x - 28, y), (x + 28, y)], fill=(170, 46, 34), width=2)
    _counter(d, (148, 98, 58), (112, 72, 42))


def _diner(d):
    d.rectangle([0, 0, W, H], fill=(240, 214, 170))
    d.rectangle([60, 40, 250, 170], fill=(140, 196, 226), outline=(150, 70, 56), width=10)
    d.line([(155, 40), (155, 170)], fill=(150, 70, 56), width=6)
    d.rectangle([550, 50, 740, 150], fill=(62, 74, 70), outline=(150, 100, 60), width=8)
    for y, length in ((76, 130), (98, 100), (120, 140)):  # chalk menu
        d.line([(575, y), (575 + length, y)], fill=(226, 230, 224), width=4)
    for x in range(0, W, 40):  # checkered trim
        d.rectangle([x, 196, x + 20, 213], fill=(196, 64, 58))
        d.rectangle([x + 20, 213, x + 40, COUNTER], fill=(196, 64, 58))
    _counter(d, (226, 232, 232), (186, 62, 58))


def _bistro(d):
    d.rectangle([0, 0, W, H], fill=(146, 74, 56))
    for row, y in enumerate(range(0, COUNTER, 26)):  # bricks
        d.line([(0, y), (W, y)], fill=(112, 54, 42), width=3)
        for x in range(row % 2 * 32, W, 64):
            d.line([(x, y), (x, y + 26)], fill=(112, 54, 42), width=3)
    for left in (40, 560):  # shelves of jars
        d.rectangle([left, 140, left + 200, 152], fill=(70, 46, 30))
        for i, colour in enumerate(((214, 180, 96), (120, 160, 90), (190, 90, 60), (220, 214, 196))):
            x = left + 14 + i * 46
            d.rounded_rectangle([x, 100, x + 30, 140], radius=6, fill=colour, outline=(48, 30, 20), width=2)
    for x in (250, 400, 550):  # hanging lamps
        d.line([(x, 0), (x, 46)], fill=(28, 22, 20), width=3)
        d.ellipse([x - 26, 56, x + 26, 92], fill=(255, 224, 150))
        d.pieslice([x - 36, 40, x + 36, 104], 180, 360, fill=(46, 62, 58))
    _counter(d, (96, 62, 40), (66, 42, 28))


def _michelin(d):
    d.rectangle([0, 0, W, H], fill=(40, 44, 52))
    for x in range(0, W, 100):  # steel panels
        d.line([(x, 0), (x, COUNTER)], fill=(58, 64, 74), width=3)
    d.rectangle([0, 112, W, 120], fill=(198, 160, 82))
    for x in (70, 160, 640, 730):  # copper pans
        d.line([(x, 120), (x, 146)], fill=(150, 94, 60), width=7)
        d.ellipse([x - 30, 142, x + 30, 196], fill=(196, 122, 78), outline=(120, 72, 46), width=4)
    for x in (340, 400, 460):  # three stars
        points = [(x, 30), (x + 7, 49), (x + 27, 50), (x + 11, 62), (x + 17, 82),
                  (x, 70), (x - 17, 82), (x - 11, 62), (x - 27, 50), (x - 7, 49)]
        d.polygon(points, fill=(232, 192, 88))
    _counter(d, (222, 224, 230), (92, 98, 110))


def _counter(d, top, front):
    d.rectangle([0, COUNTER, W, COUNTER + 34], fill=top)
    d.rectangle([0, COUNTER + 34, W, H], fill=front)
    for x in range(100, W, 200):
        d.line([(x, COUNTER + 46), (x, H)], fill=tuple(int(c * 0.8) for c in front), width=3)


def _bowl(d, rim):
    d.ellipse([290, 250, 510, 276], fill=(40, 30, 26))  # shadow
    for x in (362, 400, 438):  # steam
        d.line([(x, 160), (x - 10, 142), (x + 8, 124), (x - 4, 106)], fill=(244, 244, 240), width=5, joint="curve")
    d.line([(420, 196), (520, 130)], fill=(196, 150, 92), width=7)  # chopsticks
    d.line([(436, 202), (536, 146)], fill=(196, 150, 92), width=7)
    d.pieslice([300, 130, 500, 266], 0, 180, fill=(176, 46, 46))
    d.ellipse([300, 176, 500, 220], fill=(236, 190, 110), outline=rim, width=8)
    for x in range(326, 440, 18):
        d.arc([x, 186, x + 34, 208], 200, 340, fill=(250, 224, 140), width=4)
    d.ellipse([440, 188, 470, 208], fill=(250, 250, 244))  # egg
    d.ellipse([449, 193, 461, 203], fill=(244, 160, 40))


SCENES = {"Street Cart": _street_cart, "Cozy Diner": _diner, "Noodle Bistro": _bistro,
          "Master Michelin Kitchen": _michelin}


def render(kitchen_name, rarity):
    """PNG of the kitchen, as a file-like object."""
    image = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(image)
    SCENES.get(kitchen_name, _street_cart)(d)
    _bowl(d, RIMS.get(rarity, RIMS["Common"]))
    data = io.BytesIO()
    image.save(data, "PNG")
    data.seek(0)
    return data
