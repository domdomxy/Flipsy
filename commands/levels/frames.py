"""Avatar decorations, painted large on their own layer and then shrunk so edges stay smooth."""
import math

from PIL import Image, ImageDraw, ImageFilter

SPAN = 1.4   # layer width compared with the avatar: room for crowns, ears and glows
SMOOTH = 3   # painted this many times larger

GOLD = ((255, 236, 150), (255, 190, 50), (196, 126, 20), (255, 214, 92))
PRISM = ((255, 82, 82), (255, 190, 60), (80, 224, 130), (64, 200, 255), (178, 120, 255), (255, 100, 190))


class Painter:
    """Coordinates are in avatar radii from the centre: (1, 0) is the right edge of the picture."""

    def __init__(self, size):
        self.side = round(size * SPAN) * SMOOTH
        self.centre = self.side / 2
        self.r = size * SMOOTH / 2
        self.layer = Image.new("RGBA", (self.side, self.side))

    def point(self, x, y):
        return self.centre + x * self.r, self.centre + y * self.r

    def at(self, degrees, radius):
        angle = math.radians(degrees)
        return radius * math.cos(angle), radius * math.sin(angle)

    def paint(self, shapes, glow=0):
        """shapes(draw) paints on a fresh sheet; glow adds a blurred copy underneath."""
        sheet = Image.new("RGBA", (self.side, self.side))
        shapes(ImageDraw.Draw(sheet))
        if glow:
            self.layer.alpha_composite(sheet.filter(ImageFilter.GaussianBlur(self.r * glow)))
        self.layer.alpha_composite(sheet)

    def circle(self, draw, x, y, radius, fill):
        cx, cy = self.point(x, y)
        r = radius * self.r
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)

    def polygon(self, draw, points, fill):
        draw.polygon([self.point(*p) for p in points], fill=fill)

    def line(self, draw, points, width, fill):
        draw.line([self.point(*p) for p in points], fill=fill, width=max(1, round(width * self.r)), joint="curve")

    def ring(self, colors, radius=1.03, width=0.12, glow=0, start=-90):
        """A ring whose colour flows through colors and back to the first."""
        def shapes(draw):
            steps = 180
            outer = radius + width / 2
            box = (*self.point(-outer, -outer), *self.point(outer, outer))
            for i in range(steps):
                place = i / steps * len(colors)
                a, b = colors[int(place) % len(colors)], colors[(int(place) + 1) % len(colors)]
                t = place % 1
                color = tuple(round(a[c] + (b[c] - a[c]) * t) for c in range(3))
                draw.arc(box, start + i * 2, start + i * 2 + 3, fill=color, width=round(width * self.r))
        self.paint(shapes, glow)
        if width >= 0.08:  # thick rings get a dark rim and a glint, so they read on any background
            self.paint(lambda draw: self.bevel(draw, radius, width))

    def bevel(self, draw, radius, width):
        for edge in (radius - width / 2, radius + width / 2):
            box = (*self.point(-edge, -edge), *self.point(edge, edge))
            draw.ellipse(box, outline=(20, 16, 30, 190), width=max(1, round(0.018 * self.r)))
        shine = radius + width / 5
        box = (*self.point(-shine, -shine), *self.point(shine, shine))
        for first, last in ((195, 255), (265, 275)):
            draw.arc(box, first, last, fill=(255, 255, 255, 220), width=max(1, round(width * 0.22 * self.r)))

    def sparkle(self, draw, x, y, size, fill=(255, 255, 255)):
        self.polygon(draw, [(x + size * math.cos(math.radians(a)) * (1 if a % 90 == 0 else 0.28),
                             y + size * math.sin(math.radians(a)) * (1 if a % 90 == 0 else 0.28))
                            for a in range(0, 360, 45)], fill)


def gold_ring(p):
    p.ring(GOLD, 1.05, 0.14, glow=0.06)
    p.ring(((255, 246, 200),), 0.99, 0.025)


def neon_ring(p):
    p.ring(((64, 224, 255), (150, 120, 255), (255, 76, 196), (150, 120, 255)), 1.07, 0.11, glow=0.12)
    p.ring(((255, 255, 255),), 1.07, 0.03)


def flame(p):
    def tongues(color, reach, offset):
        def shapes(draw):
            for i in range(14):
                angle = i * 360 / 14 + offset
                tall = reach if i % 2 else reach - 0.1
                p.polygon(draw, [p.at(angle - 13, 1.0), p.at(angle + 6, tall), p.at(angle + 14, 1.0)], color)
        return shapes
    p.paint(tongues((236, 64, 30), 1.36, 0), glow=0.1)
    p.paint(tongues((255, 150, 36), 1.25, 9))
    p.ring(((255, 224, 90), (255, 140, 30)), 1.02, 0.1)


def rainbow(p):
    p.ring(PRISM, 1.07, 0.15, glow=0.09)
    p.ring(((255, 255, 255),), 0.99, 0.025)


def starlight(p):
    p.ring(((110, 92, 230), (206, 170, 255)), 1.04, 0.1, glow=0.11)

    def stars(draw):
        for angle, radius, size in ((-42, 1.1, 0.27), (138, 1.12, 0.22), (200, 1.2, 0.11), (30, 1.22, 0.09)):
            p.sparkle(draw, *p.at(angle, radius), size)
    p.paint(stars, glow=0.07)


def crown(p):
    p.ring(GOLD, 1.03, 0.12, glow=0.05)

    def shapes(draw):
        p.polygon(draw, [(-0.55, -0.98), (-0.64, -1.34), (-0.27, -1.17), (0, -1.38), (0.27, -1.17),
                         (0.64, -1.34), (0.55, -0.98)], (255, 200, 60))
        p.line(draw, [(-0.55, -1.0), (0.55, -1.0)], 0.09, (214, 146, 24))
        for x, y in ((-0.64, -1.33), (0, -1.36), (0.64, -1.33)):
            p.circle(draw, x, y, 0.065, (255, 244, 190))
        p.circle(draw, 0, -1.11, 0.08, (232, 62, 90))
    p.paint(shapes, glow=0.05)


def noodle(p):
    """Two strands of ramen twisted round the picture."""
    def strand(phase, color):
        points = [p.at(a, 1.07 + 0.075 * math.sin(math.radians(a * 11 + phase))) for a in range(0, 363, 2)]
        return lambda draw: p.line(draw, points, 0.085, color)
    p.paint(strand(0, (236, 176, 62)))
    p.paint(strand(180, (255, 224, 130)))

    def chopsticks(draw):
        p.line(draw, [(0.42, -1.36), (1.25, -0.5)], 0.08, (176, 74, 52))
        p.line(draw, [(0.66, -1.38), (1.34, -0.66)], 0.08, (206, 96, 62))
    p.paint(chopsticks)


def narutomaki(p):
    p.ring(((255, 238, 225),), 1.05, 0.1)

    def cake(draw):
        for step in range(12):  # the scalloped edge
            x, y = p.at(step * 30, 0.27)
            p.circle(draw, 0.82 + x, 0.82 + y, 0.09, (255, 250, 244))
        p.circle(draw, 0.82, 0.82, 0.3, (255, 250, 244))
        swirl = [(0.82 + x, 0.82 + y) for x, y in (p.at(a, 0.025 + a / 3400) for a in range(0, 721, 10))]
        p.line(draw, swirl, 0.07, (240, 96, 150))
    p.paint(cake, glow=0.04)


def cat_ears(p):
    def ears(draw):
        for side in (-1, 1):
            p.polygon(draw, [(side * 0.92, -0.52), (side * 0.86, -1.38), (side * 0.3, -0.98)], (150, 134, 190))
            p.polygon(draw, [(side * 0.82, -0.74), (side * 0.79, -1.18), (side * 0.49, -0.96)], (255, 150, 180))
    p.paint(ears)
    p.ring(((150, 134, 190), (196, 182, 232)), 1.03, 0.11, glow=0.05)


def sakura(p):
    p.ring(((255, 160, 196), (255, 214, 228)), 1.04, 0.09, glow=0.08)

    def blossoms(draw):
        for angle, size in ((-135, 0.17), (-108, 0.11), (45, 0.17), (72, 0.11), (15, 0.09)):
            x, y = p.at(angle, 1.08)
            for petal in range(5):
                dx, dy = p.at(petal * 72 - 90, size * 0.7)
                p.circle(draw, x + dx, y + dy, size * 0.6, (255, 190, 214))
            p.circle(draw, x, y, size * 0.35, (255, 120, 160))
    p.paint(blossoms, glow=0.03)


def halo(p):
    p.ring(((255, 255, 255), (190, 225, 255)), 1.03, 0.08, glow=0.12)

    def shapes(draw):
        box = (*p.point(-0.62, -1.38), *p.point(0.62, -1.04))
        draw.ellipse(box, outline=(255, 226, 120), width=round(p.r * 0.1))
    p.paint(shapes, glow=0.09)


def frost(p):
    p.ring(((120, 200, 255), (232, 248, 255), (150, 180, 255)), 1.05, 0.11, glow=0.1)

    def crystals(draw):
        for angle, size in ((-45, 0.24), (-70, 0.11), (135, 0.2), (112, 0.1), (195, 0.09)):
            x, y = p.at(angle, 1.1)
            for arm in range(0, 360, 60):
                dx, dy = p.at(arm, size)
                p.line(draw, [(x, y), (x + dx, y + dy)], 0.04, (240, 251, 255))
            p.circle(draw, x, y, size * 0.25, (170, 220, 255))
    p.paint(crystals, glow=0.05)


def laurel(p):
    """A victor's wreath: two branches that meet at the bottom."""
    p.ring(GOLD, 1.01, 0.06)

    def leaves(draw):
        for side in (-1, 1):
            for step in range(8):
                angle = 90 + side * (12 + step * 18)
                for radius, lean in ((1.19, 16), (1.04, -6)):
                    tip = angle + side * 17
                    p.polygon(draw, [p.at(angle, 1.08), p.at(angle + side * (4 + lean / 4), radius + 0.07),
                                     p.at(tip, radius), p.at(angle + side * 11, radius - 0.07)],
                              GOLD[step % 2])
        p.circle(draw, 0, 1.1, 0.09, (232, 62, 90))
    p.paint(leaves, glow=0.03)


DESIGNS = {design.__name__: design for design in
           (gold_ring, neon_ring, flame, rainbow, starlight, crown, noodle, narutomaki, cat_ears, sakura, halo, frost, laurel)}


def decoration(key, size):
    """The layer for an avatar size pixels wide, to be centred on it."""
    painter = Painter(size)
    DESIGNS[key](painter)
    final = round(size * SPAN)
    return painter.layer.resize((final, final), Image.Resampling.LANCZOS)
