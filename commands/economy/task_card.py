"""The tasks pictures: one row per task, and the overall progress bar."""
from ..levels.cards import DRAW_SCALE, GOLD, MUTED, MUTED_THEMED, WHITE, Canvas, is_themed

MINT, VIOLET, BLUE = (76, 222, 172), (190, 158, 255), (108, 198, 255)
ORANGE, RED, PINK = (255, 156, 90), (240, 92, 100), (255, 122, 180)
ROW, GAP = 82, 8


def _icon(card, action, x, y):
    """A small drawing for each kind of task, on a 44 x 44 grid starting at (x, y)."""
    def points(*pairs):
        return [((x + px) * DRAW_SCALE, (y + py) * DRAW_SCALE) for px, py in pairs]

    def box(x1, y1, x2, y2):
        return [*points((x1, y1))[0], *points((x2, y2))[0]]

    def line(color, width, *pairs):
        card.draw.line(points(*pairs), fill=color, width=width * DRAW_SCALE, joint="curve")

    def bowl(top):
        card.draw.pieslice(box(4, top - 16, 40, top + 16), 0, 180, fill=RED)
        line(WHITE, 3, (4, top), (40, top))

    if action == "cook":  # a pot with steam
        for sx in (15, 22, 29):
            line(MUTED_THEMED, 2, (sx, 4), (sx + 3, 9), (sx, 14))
        card.draw.rounded_rectangle(box(8, 20, 36, 40), radius=6 * DRAW_SCALE, fill=BLUE)
        line(WHITE, 4, (3, 20), (41, 20))
    elif action == "deliver":  # a parcel
        card.draw.rounded_rectangle(box(6, 10, 38, 38), radius=4 * DRAW_SCALE, fill=ORANGE)
        line(WHITE, 5, (22, 10), (22, 38))
        line(WHITE, 3, (6, 21), (38, 21))
    elif action == "hunt":  # a target
        for radius, color in ((19, RED), (13, WHITE), (7, RED)):
            card.draw.ellipse(box(22 - radius, 22 - radius, 22 + radius, 22 + radius), fill=color)
    elif action == "daily":  # a bowl with chopsticks
        line(GOLD, 3, (20, 24), (34, 4))
        line(GOLD, 3, (27, 24), (41, 8))
        bowl(24)
    elif action == "social":  # a speech bubble
        card.draw.rounded_rectangle(box(4, 6, 40, 32), radius=10 * DRAW_SCALE, fill=VIOLET)
        card.draw.polygon(points((11, 30), (11, 41), (23, 30)), fill=VIOLET)
        for cx in (13, 22, 31):
            card.draw.ellipse(box(cx - 3, 16, cx + 3, 22), fill=WHITE)
    elif action == "rps":  # scissors
        line(MUTED_THEMED, 4, (14, 30), (34, 6))
        line(MUTED_THEMED, 4, (30, 30), (10, 6))
        for cx in (12, 32):
            card.draw.ellipse(box(cx - 7, 27, cx + 7, 41), outline=PINK, width=4 * DRAW_SCALE)
    elif action == "duel":  # crossed swords
        for start, end, guard in (((8, 6), (34, 34), ((24, 37), (37, 24))), ((36, 6), (10, 34), ((7, 24), (20, 37)))):
            line(MUTED_THEMED, 5, start, end)
            line(GOLD, 4, *guard)
            line(ORANGE, 5, end, (end[0] + (5 if end[0] > 22 else -5), 40))
    else:  # match: a heart
        card.draw.ellipse(box(4, 8, 24, 28), fill=PINK)
        card.draw.ellipse(box(20, 8, 40, 28), fill=PINK)
        card.draw.polygon(points((5.5, 23), (38.5, 23), (22, 41)), fill=PINK)


def render(items, background="default"):
    height = ROW * len(items) + GAP * (len(items) - 1)
    card = Canvas(600, height, background=False)
    boxes = [(0, index * (ROW + GAP), 600, index * (ROW + GAP) + ROW) for index in range(len(items))]
    # One background runs across all the rows.
    card.themed_box((0, 0, 600, height), 14, background, parts=boxes)
    muted = MUTED_THEMED if is_themed(background) else MUTED

    for item, row in zip(items, boxes):
        top = row[1]
        accent = VIOLET if item["kind"] == "fun" else BLUE
        count = f"{item['progress']}/{item['target']}"
        if item["claimed"]:
            count, accent = "Claimed", MINT
        elif item["ready"]:
            count, accent = "Ready", GOLD
        if is_themed(background):  # keep the picture sharp, like the progress bar's
            card.draw.rounded_rectangle(card._scaled(row), radius=14 * DRAW_SCALE, outline=(255, 255, 255, 64),
                                        width=DRAW_SCALE)
        else:
            card.glass(row, 14, shade=60)
        _icon(card, item["action"], 18, top + 19)
        card.text((78, top + 29), item["label"], 24, WHITE, True, "lm", max_width=350)
        card.text((78, top + 58), f"{item['coins']:,} coins + {item['xp']} XP", 18, muted, anchor="lm")
        card.text((580, top + 29), count, 22, accent if item["claimed"] or item["ready"] else WHITE, True, "rm")
        card.bar((450, top + 52, 580, top + 64), item["progress"] / item["target"], accent)
    return card.to_png()


def render_progress(title, items, background="default"):
    """How many tasks are done, as one bar with a noodle bowl riding along it."""
    done = sum(item["claimed"] or item["ready"] for item in items)
    share = done / len(items) if items else 0
    card = Canvas(600, 84, background=False)
    card.themed_box((0, 0, 600, 84), 14, background)
    card.text((20, 25), title, 22, MUTED_THEMED, True, "lm")
    card.text((580, 25), f"{done}/{len(items)}", 24, WHITE, True, "rm")
    card.bar((20, 55, 580, 69), share, MINT)
    _icon(card, "daily", 16 + round(520 * share), 36)
    return card.to_png()
