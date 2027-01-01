"""Draws the kitchen a dish was cooked in, with the bowl on the counter."""
import io
import math

from PIL import Image, ImageDraw, ImageFilter

from . import world

from .hunt_art import INK, S, Pen, _blend

W, H = 800, 340
COUNTER = 232  # where the counter top starts
RIMS = {"Common": (232, 232, 226), "Rare": (80, 150, 230), "Epic": (176, 104, 228), "Legendary": (246, 196, 52)}


class KitchenPen(Pen):
    def pieslice(self, xy, start, end, **options):
        options["width"] = options.get("width", 1) * S
        self.d.pieslice([v * S for v in xy], start, end, **options)

    def arc(self, xy, start, end, fill, width):
        self.d.arc([v * S for v in xy], start, end, fill=fill, width=width * S)


def _gradient(d, top, bottom, y0, y1):
    for y in range(y0, y1, 2):
        d.rectangle([0, y, W, y + 2], fill=_blend(top, bottom, (y - y0) / (y1 - y0)))


def _soft(image, shape, box, colour, blur):
    """A blurred shape laid over the picture: glows, shadows and steam."""
    layer = Image.new("RGBA", image.size)
    draw = ImageDraw.Draw(layer)
    if shape == "ellipse":
        draw.ellipse([v * S for v in box], fill=colour)
    else:
        draw.line([(x * S, y * S) for x, y in box], fill=colour, width=7 * S, joint="curve")
    layer = layer.filter(ImageFilter.GaussianBlur(blur * S))
    image.paste(layer, (0, 0), layer)


def _window(d, box, frame, sky_top, sky_bottom):
    x0, y0, x1, y1 = box
    for y in range(y0, y1, 2):
        d.rectangle([x0, y, x1, y + 2], fill=_blend(sky_top, sky_bottom, (y - y0) / (y1 - y0)))
    for x, height in ((x0 + 8, 34), (x0 + 48, 58), (x0 + 96, 42), (x0 + 138, 66)):  # rooftops
        d.rectangle([x, y1 - height, min(x + 36, x1), y1], fill=_blend(sky_bottom, INK, 0.55))
    d.rectangle(box, outline=frame, width=9)
    d.line([((x0 + x1) // 2, y0), ((x0 + x1) // 2, y1)], fill=frame, width=5)
    d.rounded_rectangle([x0 - 8, y1, x1 + 8, y1 + 10], radius=4, fill=frame)


def _street_cart(image, d):
    _gradient(d, (18, 22, 52), (74, 58, 104), 0, COUNTER)
    for i in range(60):  # stars
        x, y = (i * 193) % W, (i * 71) % 130
        d.ellipse([x, y, x + 1 + i % 3, y + 1 + i % 3], fill=(226, 228, 246))
    for i in range(12):  # skyline
        x, height = i * 70, 40 + (i * 37) % 60
        d.rectangle([x, COUNTER - height, x + 60, COUNTER], fill=(34, 30, 62))
        for wy in range(COUNTER - height + 10, COUNTER - 10, 18):
            d.rectangle([x + 12, wy, x + 20, wy + 8], fill=(246, 204, 110))
    for x in (90, 710):  # posts
        d.rounded_rectangle([x - 9, 50, x + 9, COUNTER], radius=4, fill=(112, 74, 46), outline=INK)
    for i in range(10):  # striped awning
        x = 60 + i * 68
        colour = (202, 56, 52) if i % 2 == 0 else (242, 232, 210)
        d.pieslice([x, 46, x + 68, 96], 0, 180, fill=_blend(colour, INK, 0.12))
        d.rectangle([x, 28, x + 68, 71], fill=colour)
    d.rounded_rectangle([52, 18, 748, 34], radius=8, fill=(112, 74, 46))
    for x in (175, 625):  # paper lanterns
        _soft(image, "ellipse", [x - 70, 80, x + 70, 210], (255, 130, 60, 110), 22)
        d.line([(x, 90), (x, 112)], fill=INK, width=3)
        d.ellipse([x - 32, 110, x + 32, 182], fill=(228, 78, 48))
        d.ellipse([x - 17, 114, x + 17, 178], fill=(246, 116, 62))
        for y in (128, 146, 164):
            d.arc([x - 32, y - 14, x + 32, y + 6], 10, 170, fill=(160, 44, 34), width=2)
        for y in (106, 180):
            d.rounded_rectangle([x - 13, y, x + 13, y + 7], radius=2, fill=(60, 40, 30))
    _counter(d, (162, 108, 64), (112, 72, 42))


def _diner(image, d):
    _gradient(d, (250, 228, 188), (238, 200, 156), 0, COUNTER)
    _window(d, (56, 36, 252, 168), (160, 74, 58), (120, 186, 232), (250, 214, 168))
    d.rounded_rectangle([546, 46, 746, 156], radius=8, fill=(52, 70, 66), outline=(156, 104, 62), width=8)
    for y, length in ((72, 130), (94, 96), (116, 116), (136, 70)):  # chalk menu
        d.line([(570, y), (570 + length, y)], fill=(222, 230, 222), width=3)
        d.ellipse([716, y - 3, 722, y + 3], fill=(250, 214, 120))
    d.ellipse([368, 34, 432, 98], fill=(250, 246, 236), outline=(160, 74, 58), width=6)  # clock
    d.line([(400, 66), (400, 46)], fill=INK, width=3)
    d.line([(400, 66), (416, 72)], fill=INK, width=3)
    for i, x in enumerate(range(0, W, 24)):  # checkered trim
        for row in range(2):
            d.rectangle([x, 196 + row * 18, x + 24, 214 + row * 18],
                        fill=(200, 62, 56) if (i + row) % 2 else (250, 240, 222))
    _counter(d, (232, 238, 238), (188, 60, 56))


def _bistro(image, d):
    d.rectangle([0, 0, W, COUNTER], fill=(104, 50, 40))
    for row, y in enumerate(range(0, COUNTER, 26)):  # bricks
        for i, x in enumerate(range(row % 2 * 32 - 64, W, 64)):
            shade = _blend((150, 74, 56), (176, 94, 68), ((i * 7 + row * 3) % 5) / 5)
            d.rounded_rectangle([x + 2, y + 2, x + 62, y + 24], radius=3, fill=shade)
    for left in (40, 560):  # shelves of jars
        d.rectangle([left, 140, left + 200, 152], fill=(78, 50, 32))
        for i, colour in enumerate(((220, 184, 98), (126, 168, 92), (196, 92, 62), (226, 218, 198))):
            x = left + 14 + i * 46
            d.rounded_rectangle([x, 98, x + 32, 140], radius=8, fill=colour, outline=INK)
            d.rounded_rectangle([x + 6, 92, x + 26, 100], radius=3, fill=(84, 56, 36))
            d.line([(x + 7, 106), (x + 7, 130)], fill=(255, 250, 230), width=3)
    for x in (270, 400, 530):  # hanging lamps
        _soft(image, "ellipse", [x - 68, 46, x + 68, 170], (255, 206, 120, 120), 24)
        d.line([(x, 0), (x, 44)], fill=INK, width=3)
        d.ellipse([x - 24, 58, x + 24, 88], fill=(255, 236, 170))
        d.pieslice([x - 36, 40, x + 36, 104], 180, 360, fill=(48, 70, 64))
    _counter(d, (112, 72, 46), (70, 44, 28))


def _michelin(image, d):
    _gradient(d, (26, 30, 40), (58, 64, 78), 0, COUNTER)
    for x in range(0, W, 100):  # steel panels
        d.line([(x, 0), (x, COUNTER)], fill=(72, 80, 94), width=2)
    _soft(image, "ellipse", [260, -40, 540, 140], (255, 212, 130, 80), 36)
    d.rectangle([0, 112, W, 120], fill=(204, 166, 86))
    for x in (70, 165, 635, 730):  # copper pans
        d.line([(x, 120), (x, 148)], fill=(160, 100, 62), width=7)
        d.ellipse([x - 32, 142, x + 32, 200], fill=(198, 122, 76), outline=(122, 72, 46), width=4)
        d.arc([x - 22, 152, x + 22, 190], 190, 280, fill=(250, 204, 164), width=4)
    for x in (336, 400, 464):  # three stars
        points = [(x + math.sin(i * math.pi / 5) * (28 if i % 2 == 0 else 12),
                   56 - math.cos(i * math.pi / 5) * (28 if i % 2 == 0 else 12)) for i in range(10)]
        d.polygon(points, fill=(240, 200, 92), outline=(150, 112, 40))
    _counter(d, (226, 228, 234), (84, 90, 104))
    for x, y in ((120, 252), (300, 240), (610, 256), (700, 244)):  # marble veins
        d.line([(x, y), (x + 26, y + 6), (x + 54, y + 2)], fill=(184, 188, 200), width=2)


def _counter(d, top, front):
    d.rectangle([0, COUNTER, W, COUNTER + 40], fill=top)
    d.rectangle([0, COUNTER, W, COUNTER + 4], fill=_blend(top, (255, 255, 255), 0.45))
    d.rectangle([0, COUNTER + 40, W, H], fill=front)
    d.rectangle([0, COUNTER + 40, W, COUNTER + 50], fill=_blend(front, INK, 0.4))
    for x in range(40, W, 190):  # cupboard panels
        d.rounded_rectangle([x, COUNTER + 62, x + 160, H - 12], radius=8,
                            outline=_blend(front, (255, 255, 255), 0.18), width=3)


def _bowl(image, d, rim):
    _soft(image, "ellipse", [272, 252, 528, 290], (0, 0, 0, 130), 8)
    d.rounded_rectangle([366, 254, 434, 272], radius=5, fill=(132, 30, 34), outline=INK)  # foot
    d.pieslice([292, 130, 508, 268], 0, 180, fill=(184, 46, 46), outline=INK)
    d.arc([306, 134, 494, 256], 100, 150, fill=(232, 108, 96), width=7)  # glaze
    for x in range(326, 476, 30):  # painted band
        d.arc([x, 224, x + 24, 242], 180, 360, fill=(250, 230, 196), width=3)
    d.ellipse([292, 172, 508, 226], fill=rim, outline=INK)
    d.ellipse([302, 178, 498, 220], fill=(222, 158, 74))  # broth
    for i in range(7):  # noodles
        y = 186 + i * 4
        d.line([(x, y + math.sin(x / 11 + i) * 3) for x in range(330 + i * 2, 440 - i * 2, 6)],
               fill=(252, 226, 140), width=3)
    d.rounded_rectangle([452, 170, 478, 208], radius=3, fill=(34, 62, 46), outline=INK)  # nori
    d.ellipse([430, 186, 466, 214], fill=(252, 250, 242), outline=INK)  # egg
    d.ellipse([440, 192, 458, 208], fill=(248, 168, 36))
    d.ellipse([316, 186, 350, 212], fill=(250, 248, 244), outline=INK)  # fish cake
    d.arc([324, 190, 342, 208], 0, 300, fill=(232, 96, 130), width=3)
    for x, y in ((372, 186), (392, 206), (412, 188), (358, 208), (420, 212)):  # spring onion
        d.ellipse([x, y, x + 9, y + 6], fill=(120, 176, 70), outline=(60, 104, 40))
    for x0, y0 in ((418, 194), (434, 201)):  # chopsticks
        d.line([(x0, y0), (x0 + 118, y0 - 72)], fill=INK, width=9)
        d.line([(x0, y0), (x0 + 118, y0 - 72)], fill=(212, 164, 104), width=6)
    for x, alpha in ((358, 120), (398, 160), (440, 110)):  # steam
        _soft(image, "line", [(x, 168), (x - 12, 146), (x + 10, 122), (x - 6, 96), (x + 4, 76)],
              (255, 255, 255, alpha), 3)


SCENES = {"Street Cart": _street_cart, "Cozy Diner": _diner, "Noodle Bistro": _bistro,
          "Master Michelin Kitchen": _michelin}


def render(kitchen_name, rarity):
    """PNG of the kitchen, as a file-like object."""
    image = Image.new("RGB", (W * S, H * S))
    d = KitchenPen(image)
    if not world.backdrop("kitchen", kitchen_name, image):
        SCENES.get(kitchen_name, _street_cart)(image, d)
    _bowl(image, d, RIMS.get(rarity, RIMS["Common"]))
    image = image.resize((W, H), Image.LANCZOS)
    data = io.BytesIO()
    image.save(data, "PNG")
    data.seek(0)
    return data
