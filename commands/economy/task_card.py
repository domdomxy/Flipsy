"""The tasks picture: the member's shop background with frosted-glass panels."""
from ..levels.cards import GOLD, MUTED, MUTED_THEMED, WHITE, Canvas, is_themed

MINT, VIOLET, BLUE = (76, 222, 172), (190, 158, 255), (108, 198, 255)
HEADER, ROW = 112, 122


def render(name, title, items, background="default"):
    height = HEADER + ROW * len(items) + 4
    card = Canvas(600, height, background=False)
    card.themed_box((0, 0, 600, height), 20, background)
    muted = MUTED_THEMED if is_themed(background) else MUTED

    card.glass((12, 12, 588, HEADER - 10), 20)
    card.text((30, 43), title, 34, WHITE, True, "lm")
    card.text((30, 80), name, 21, muted, anchor="lm", max_width=380)
    done = sum(item["claimed"] or item["ready"] for item in items)
    card.text((570, 80), f"{done}/{len(items)} done", 21, muted, anchor="rm")

    for index, item in enumerate(items):
        top = HEADER + index * ROW
        accent = VIOLET if item["kind"] == "fun" else BLUE
        if item["claimed"]:
            status, accent = "Claimed", MINT
        elif item["ready"]:
            status, accent = "Ready", GOLD
        else:
            status = f"{item['progress']}/{item['target']}"
        card.glass((12, top, 588, top + ROW - 10), 20)
        card.text((30, top + 29), item["label"], 25, WHITE, True, "lm", max_width=420)
        card.text((570, top + 29), status, 24, accent, True, "rm")
        card.bar((30, top + 53, 570, top + 69), item["progress"] / item["target"], accent)
        card.text((30, top + 92), f"{item['coins']:,} coins + {item['xp']} XP", 21, muted, anchor="lm")
        card.text((570, top + 92), item["kind"].title(), 21, accent, anchor="rm")
    return card.to_png()
