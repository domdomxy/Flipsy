"""Kitchen tool pictures, one for each upgrade level.

Level 1 is plain metal and wood, level 2 is copper with extra fittings, and level 3 is
gold with a glow. Drawn on an 800x340 grid at twice the size, then scaled down.
"""
import functools
import io
import math

from PIL import Image, ImageDraw, ImageFilter

W, H, K = 800, 340, 2
INK = (38, 28, 34)
# level: (metal light, metal dark, trim, handle, backdrop top, backdrop bottom, glow)
TIERS = {
    1: ((214, 220, 230), (122, 130, 146), (150, 90, 66), (140, 92, 58), (62, 70, 88), (26, 30, 42), (200, 215, 255, 60)),
    2: ((252, 190, 138), (164, 88, 52), (54, 128, 132), (104, 58, 44), (34, 92, 96), (16, 34, 44), (150, 255, 230, 80)),
    3: ((255, 236, 150), (196, 138, 28), (184, 40, 62), (70, 30, 52), (112, 40, 92), (30, 14, 40), (255, 214, 110, 125)),
}


def _big(values):
    return [v * K for v in values]


class Art:
    def __init__(self, level):
        self.level = level
        self.light, self.dark, self.trim, self.wood, top, bottom, self.glow = TIERS[level]
        self.image = Image.new("RGBA", (W * K, H * K))
        d = ImageDraw.Draw(self.image)
        for y in range(H * K):
            t = y / (H * K)
            d.line([(0, y), (W * K, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)) + (255,))
        self.soft("ellipse", (210, 0, 590, 330), self.glow, 45)
        if level == 3:
            rays = Image.new("RGBA", self.image.size)
            draw = ImageDraw.Draw(rays)
            for i in range(14):
                a = i * math.tau / 14
                draw.polygon([(400 * K, 170 * K)] + [(int((400 + 420 * math.cos(a + e)) * K),
                                                      int((170 + 420 * math.sin(a + e)) * K)) for e in (-0.07, 0.07)],
                             fill=(255, 220, 130, 26))
            self.image.alpha_composite(rays)
        self.soft("ellipse", (240, 282, 560, 318), (0, 0, 0, 150), 9)
        self.d = ImageDraw.Draw(self.image)

    def soft(self, shape, box, colour, blur):
        layer = Image.new("RGBA", self.image.size)
        getattr(ImageDraw.Draw(layer), shape)(_big(box), fill=colour)
        self.image.alpha_composite(layer.filter(ImageFilter.GaussianBlur(blur * K)))
        self.d = ImageDraw.Draw(self.image)

    def shaded(self, draw_shape, colours=None):
        """Fill a shape with a top-to-bottom gradient and an ink outline."""
        top, bottom = colours or (self.light, self.dark)
        mask = Image.new("L", self.image.size)
        draw_shape(ImageDraw.Draw(mask), 255)
        box = mask.getbbox()
        ramp = Image.new("RGBA", (1, box[3] - box[1]))
        for y in range(ramp.height):
            t = y / max(1, ramp.height - 1)
            ramp.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)) + (255,))
        fill = Image.new("RGBA", self.image.size)
        fill.paste(ramp.resize((box[2] - box[0], ramp.height)), (box[0], box[1]))
        # outline only the shape's own area: filtering the whole canvas took seconds for each tool
        pad = 2 * K + 1
        area = (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad)
        edge = mask.crop(area).filter(ImageFilter.MaxFilter(4 * K + 1))
        self.image.paste(INK + (255,), area, edge)
        self.image.paste(fill, (0, 0), mask)
        self.d = ImageDraw.Draw(self.image)

    def box(self, xy, radius=12, colours=None):
        self.shaded(lambda d, c: d.rounded_rectangle(_big(xy), radius=radius * K, fill=c), colours)

    def oval(self, xy, colours=None):
        self.shaded(lambda d, c: d.ellipse(_big(xy), fill=c), colours)

    def poly(self, points, colours=None):
        self.shaded(lambda d, c: d.polygon([(x * K, y * K) for x, y in points], fill=c), colours)

    def line(self, points, colour, width):
        self.d.line([(x * K, y * K) for x, y in points], fill=colour, width=width * K, joint="curve")

    def gem(self, x, y, r=10):
        self.poly([(x, y - r), (x + r, y), (x, y + r), (x - r, y)], ((255, 160, 190), (150, 20, 80)))

    def spark(self, x, y, r):
        q = r / 4
        self.d.polygon([(a * K, b * K) for a, b in ((x, y - r), (x + q, y - q), (x + r, y), (x + q, y + q),
                                                    (x, y + r), (x - q, y + q), (x - r, y), (x - q, y - q))],
                       fill=(255, 246, 190, 255))

    def flame(self, x, base, height):
        for scale, colour in ((1, (244, 110, 40)), (0.6, (255, 206, 80))):
            h, w = height * scale, 13 * scale
            self.poly([(x - w, base), (x, base - h), (x + w, base)], (colour, colour))

    def png(self):
        if self.level == 3:
            for x, y, r in ((252, 80, 17), (566, 108, 12), (286, 232, 9), (532, 250, 15), (478, 44, 8)):
                self.spark(x, y, r)
        for i in range(3):  # level markers
            x = 370 + i * 30
            on = i < self.level
            self.oval((x - 8, 318, x + 8, 334), ((255, 232, 140), (214, 150, 40)) if on else ((90, 94, 110), (50, 54, 66)))
        data = io.BytesIO()
        self.image.resize((W, H), Image.Resampling.LANCZOS).convert("RGB").save(data, "PNG")
        data.seek(0)
        return data


def pot(a):
    half = 92 + 16 * a.level  # the pot grows with each level
    left, right, top = 400 - half, 400 + half, 168 - 16 * a.level
    for x in (left - 30, right - 6):
        a.box((x, top + 30, x + 36, top + 56))
    a.box((left, top, right, 292), 30)
    a.box((left + 3, top + 34, right - 3, top + 50), 4, (a.trim, a.trim))
    a.oval((left - 8, top - 24, right + 8, top + 20))
    a.oval((382, top - 46, 418, top - 14), (a.wood, INK))
    a.line([(left + 24, top + 64), (left + 24, 262)], (255, 255, 255, 190), 8)
    if a.level >= 2:
        for x in range(left + 26, right - 20, 32):
            a.oval((x, 262, x + 10, 272))
    if a.level == 3:
        a.gem(400, top + 100, 22)


def stove(a):
    a.box((262, 152, 538, 296), 18)
    a.box((250, 132, 550, 160), 6, ((82, 84, 98), (36, 38, 48)))
    for x in (300, 362, 438, 500)[:2 + a.level]:
        a.oval((x - 15, 168, x + 15, 198), ((90, 92, 108), INK))
        a.line([(x, 173), (x, 183)], (255, 255, 255), 4)
    a.box((292, 212, 508, 278), 14, ((60, 34, 40), (120, 52, 40)))
    a.line([(310, 222), (490, 222)], a.light, 6)
    burners = {1: (400,), 2: (340, 460), 3: (320, 400, 480)}[a.level]
    for x in burners:
        for off, height in ((-20, 26), (0, 40), (20, 26)):
            a.flame(x + off, 132, height + 6 * a.level)
    if a.level == 3:
        a.gem(400, 252, 16)


def chopsticks(a):
    colours = {1: ((206, 160, 104), (128, 86, 52)), 2: ((228, 90, 74), (130, 34, 38)), 3: (a.light, a.dark)}[a.level]
    for bottom, tip in ((300, 438), (366, 504)):
        a.poly([(bottom - 9, 292), (bottom + 9, 298), (tip + 4, 56), (tip - 4, 54)], colours)
        if a.level >= 2:
            for t in (0.74, 0.86):
                x, y = bottom + (tip - bottom) * t, 295 - 240 * t
                a.line([(x - 9, y - 2), (x + 9, y + 3)], a.light if a.level == 2 else a.trim, 8)
    a.box((276, 262, 446, 290), 14, (a.light, a.dark))  # rest
    if a.level == 3:
        a.gem(361, 276, 11)


def wok(a):
    a.poly([(504, 166), (636, 122), (646, 144), (512, 190)], (a.wood, INK))
    a.shaded(lambda d, c: d.pieslice(_big((262, 72, 522, 272)), 0, 180, fill=c),
             {1: ((110, 114, 128), (40, 42, 52)), 2: (a.light, a.dark), 3: (a.light, a.dark)}[a.level])
    a.oval((262, 148, 522, 196), ((60, 62, 74), (110, 112, 128)))
    foods = ((318, 118, (120, 190, 80)), (372, 82, (224, 66, 54)), (424, 112, (250, 196, 60)),
             (460, 78, (120, 190, 80)), (348, 140, (244, 150, 60)), (406, 142, (224, 66, 54)),
             (300, 74, (250, 196, 60)), (432, 42, (244, 150, 60)))
    for x, y, colour in foods[:2 + 2 * a.level]:
        a.oval((x, y, x + 30, y + 20), (colour, tuple(c // 2 for c in colour)))
    for x, height in ((322, 30), (368, 46), (414, 46), (460, 30))[:2 + a.level]:
        a.flame(x + 8, 300, height + 4 * a.level)
    if a.level >= 2:
        for x in (290, 494):
            a.oval((x - 6, 196, x + 6, 208))


def knife(a):
    tip = 560 + 20 * a.level
    a.poly([(336, 134), (tip, 130), (tip - 40, 188), (tip - 130, 222), (336, 222)],
           ((246, 249, 255), (138, 148, 168)) if a.level < 3 else ((255, 250, 222), (212, 166, 62)))
    a.line([(352, 150), (tip - 44, 146)], (255, 255, 255), 8)
    a.box((188, 162, 344, 214), 22, (a.wood, INK))
    a.box((324, 146, 350, 226), 6)
    for x in (222, 260, 298)[:a.level]:
        a.oval((x - 9, 179, x + 9, 197))
    if a.level >= 2:  # folded steel pattern
        a.line([(360 + i * 18, 196 + (9 if i % 2 else -3)) for i in range(int((tip - 520) / 18) + 7)], a.dark, 4)
    if a.level == 3:
        a.gem(337, 186, 12)


def bag(a):
    colours = {1: ((126, 160, 190), (60, 86, 120)), 2: ((236, 110, 70), (150, 48, 40)), 3: (a.light, a.dark)}[a.level]
    a.shaded(lambda d, c: d.arc(_big((328, 48, 472, 184)), 180, 360, fill=c, width=16 * K), (a.wood, INK))
    half = 92 + 12 * a.level
    a.box((400 - half, 112, 400 + half, 294), 28, colours)
    a.box((400 - half + 3, 138, 400 + half - 3, 162), 4, ((74, 62, 72), INK))
    a.oval((356, 178, 444, 266), ((255, 250, 240), (214, 206, 196)))
    a.shaded(lambda d, c: d.pieslice(_big((370, 188, 430, 248)), 0, 180, fill=c), (a.trim, a.trim))
    for x in (388, 402, 416)[:a.level]:
        a.line([(x, 214), (x - 6, 204), (x, 195)], INK, 4)
    if a.level >= 2:
        for x in (400 - half + 14, 400 + half - 46):
            a.box((x, 222, x + 32, 272), 8, colours)
    if a.level == 3:
        a.gem(400, 150, 14)


def charm(a):
    body = {1: ((255, 252, 246), (206, 198, 192)), 2: ((255, 196, 124), (208, 112, 60)), 3: (a.light, a.dark)}[a.level]
    for x in (326, 422):
        a.poly([(x, 122), (x + 12, 58), (x + 54, 100)], body)
        a.poly([(x + 14, 104), (x + 19, 80), (x + 37, 98)], ((246, 150, 160), (220, 100, 120)))
    a.oval((312, 172, 488, 302), body)
    a.oval((460, 96, 510, 196), body)  # raised paw
    a.oval((318, 78, 482, 212), body)
    for x in (366, 434):
        a.d.arc(_big((x - 16, 128, x + 16, 156)), 200, 340, fill=INK, width=5 * K)
    a.poly([(391, 158), (409, 158), (400, 169)], ((246, 130, 150), (200, 80, 110)))
    a.box((340, 196, 460, 214), 8, (a.trim, a.trim))
    a.oval((386, 204, 414, 232), ((255, 232, 140), (200, 140, 30)))
    if a.level >= 2:  # lucky coin in its paws
        a.oval((358, 232, 442, 298), ((255, 232, 140), (200, 140, 30)))
        a.box((390, 248, 410, 282), 3, ((150, 100, 20), (110, 70, 10)))
    if a.level == 3:
        a.gem(400, 96, 13)


def _wheel(a, x, y, r):
    a.oval((x - r, y - r, x + r, y + r), (INK, INK))
    a.oval((x - r + 9, y - r + 9, x + r - 9, y + r - 9), (a.light, a.dark))


def bicycle(a):
    for x in (300, 500):
        _wheel(a, x, 228, 58)
    a.line([(300, 228), (362, 150), (452, 150), (400, 228), (300, 228)], a.trim, 10)
    a.line([(400, 228), (350, 128)], a.trim, 10)
    a.line([(500, 228), (444, 118), (480, 108)], a.trim, 10)
    a.box((326, 116, 376, 132), 8, (a.wood, INK))


def scooter(a):
    a.box((290, 170, 420, 240), 30, (a.light, a.dark))
    a.box((380, 214, 490, 236), 8, (a.light, a.dark))
    a.line([(492, 232), (458, 110), (428, 104)], a.dark, 14)
    a.box((300, 148, 392, 174), 10, (a.wood, INK))
    for x in (320, 500):
        _wheel(a, x, 248, 38)


def gps(a):
    a.box((338, 62, 462, 292), 20, (a.light, a.dark))
    a.box((350, 84, 450, 262), 6, ((214, 236, 220), (160, 200, 176)))
    a.line([(366, 246), (366, 200), (420, 180), (408, 132)], a.trim, 9)
    a.oval((386, 100, 430, 144), (a.trim, a.trim))
    a.oval((400, 114, 416, 130), ((255, 250, 240), (214, 206, 196)))


def car(a):
    a.poly([(326, 170), (356, 112), (456, 112), (500, 170)], (a.light, a.dark))
    a.poly([(352, 166), (372, 128), (408, 128), (408, 166)], ((200, 230, 245), (130, 170, 200)))
    a.poly([(422, 166), (422, 128), (446, 128), (474, 166)], ((200, 230, 245), (130, 170, 200)))
    a.box((268, 164, 536, 236), 26, (a.light, a.dark))
    a.box((506, 180, 532, 198), 5, ((255, 240, 170), (220, 170, 60)))
    for x in (330, 474):
        _wheel(a, x, 238, 36)


TOOLS = {"bicycle": bicycle, "scooter": scooter, "gps": gps, "car": car, "pot": pot, "stove": stove, "chopsticks": chopsticks, "wok": wok, "knife": knife,
         "bag": bag, "charm": charm}


@functools.lru_cache(maxsize=None)  # the same tool and level always look the same
def _tool_png(key, level):
    art = Art(level)
    TOOLS[key](art)
    return art.png().getvalue()


def draw_tool(key, level):
    return io.BytesIO(_tool_png(key, min(max(level, 1), 3)))
