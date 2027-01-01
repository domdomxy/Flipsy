"""The owned gear, drawn with its stats in the corner of a hunt, cook or delivery picture."""
import io

from PIL import Image, ImageDraw, ImageFont

from . import games, item_art, kitchen

ROW, WIDTH = 44, 280
NAME, SMALL = ImageFont.load_default(14), ImageFont.load_default(12)


def effect_text(key, level):
    effect = kitchen.EFFECTS.get(key, key)
    return {"pot": f"+{15 * level}% pay", "knife": f"+{10 * level}% pay", "bag": f"+{10 * level}% pay",
            "stove": f"-{min(13 * level, 60)}% wait", "ride": f"-{min(8 * level, 60)}% wait",
            "chopsticks": f"+{35 * level}% rare odds", "wok": f"+{20 * level}% XP",
            "charm": f"{4 * level}% double pay", "tip": f"{5 * level}% double pay"}.get(effect, "")


def tool_rows(wallet, keys):
    """(category, key, level, title, stats) for each of these tools the member owns."""
    rows = []
    for key in keys:
        level = wallet["upgrades"].get(key, 0)
        if level:
            name, _, prices = kitchen.UPGRADES[key]
            total = kitchen.TOOL_USES[key][level - 1]
            left = min(kitchen.uses_left(wallet, key), total)
            rows.append(("kitchen", key, level, f"{name}  Lv {level}/{max(level, len(prices))}",
                         f"{left}/{total} uses | {effect_text(key, level)}"))
    return rows


def weapon_row(key, level, left):
    _, shots, _, _ = games.WEAPONS[key]
    top = max(level, len(games.WEAPON_UPGRADES.get(key, ())) + 1)
    uses = f"{left}/{games.durability(key, level)} uses" if key in games.DURABILITY else "never breaks"
    if left == 0:
        uses = "broke after this hunt"
    return ("weapons", key, level, f"{key.title()}  Lv {level}/{top}",
            f"{uses} | {games.accuracy_at(key, level):.0%} hit | {shots} shots")


def add(picture, rows):
    """A new PNG with the panel in the top right corner. No rows: the picture as it was."""
    if not rows:
        return picture
    base = Image.open(picture).convert("RGBA")
    fit = (base.height - 16) // ROW
    shown = rows if len(rows) <= fit else rows[:fit - 1]
    layer = Image.new("RGBA", base.size)
    d = ImageDraw.Draw(layer)
    left = base.width - WIDTH - 8
    height = ROW * (len(shown) + (len(shown) < len(rows))) + 8
    d.rounded_rectangle([left, 8, base.width - 8, 8 + height], 10, fill=(20, 16, 22, 205))
    for n, (category, key, level, title, stats) in enumerate(shown):
        top = 12 + n * ROW
        with Image.open(item_art.gear_card(category, key, level)) as card:
            layer.paste(card.convert("RGBA").crop((180, 20, 620, 320)).resize((56, 38)), (left + 6, top + 3))
        d.text((left + 70, top + 5), title, font=NAME, fill=(255, 255, 255))
        d.text((left + 70, top + 24), stats, font=SMALL, fill=(255, 214, 130))
    if len(shown) < len(rows):
        d.text((left + 12, 12 + len(shown) * ROW + 10), f"+{len(rows) - len(shown)} more in your inventory",
               font=SMALL, fill=(220, 220, 220))
    out = io.BytesIO()
    Image.alpha_composite(base, layer).convert("RGB").save(out, "PNG")
    out.seek(0)
    return out
