"""Looking an item up by ID or name, and the card that describes it."""
from core.ui import make_embed

from . import cosmetics, games, kitchen, pictures
from .icons import look, named
from .item_ids import ANIMAL_CODES, ANIMAL_IDS, CODES, IDS
from .store import ANIMAL_ITEMS

WHERE = {"backgrounds": "Rank card background", "boards": "Leaderboard background", "frames": "Avatar frame"}


def name_of(category, key):
    if category == "weapons":
        return key.title()
    if category == "kitchen":
        return kitchen.UPGRADES[key][0]
    return cosmetics.KINDS[category][0][key][0]


def title_of(category, key):
    return (look if category in cosmetics.KINDS else named)(key, name_of(category, key))


def find(text):
    """Every (category, key) an ID or name points to. Some pictures are sold twice under one name."""
    wanted = " ".join(text.strip().strip("`").lower().split())
    if wanted in IDS:
        return [IDS[wanted]]
    return [item for item in IDS.values() if name_of(*item).lower() == wanted]


def facts(wallet, category, key):
    """(label, value) lines about an item."""
    if category == "weapons":
        _, shots, accuracy, spread = games.WEAPONS[key]
        lasts = games.DURABILITY.get(key)
        rows = [("Shots per hunt", str(shots)), ("Hit chance", f"{accuracy:.0%}"),
                ("Reach", "Your square and the ones beside it" if spread else "Your square only"),
                ("Durability", f"{lasts} hunts" if lasts else "Never breaks")]
        if key in wallet["weapons"] and lasts:
            rows.append(("Hunts left", str(wallet["uses"].get(key, lasts))))
        return rows
    if category == "kitchen":
        _, effect, prices = kitchen.UPGRADES[key]
        level = wallet["upgrades"].get(key, 0)
        unit = kitchen.TOOL_UNIT.get(key, "cooks")
        rows = [("Effect per level", effect), ("Your level", f"{level}/{len(prices)}"),
                ("Durability", " / ".join(map(str, kitchen.TOOL_USES[key])) + f" {unit} at levels 1 / 2 / 3")]
        if level:
            rows.append(("Before it loses a level", f"{kitchen.uses_left(wallet, key)} {unit}"))
        return rows
    return [("Type", WHERE[category])]


def card(ctx, wallet, offer, category):
    """The embed for !item, and for what was just bought or equipped."""
    key = offer.key
    code = CODES[category, key]
    if category == "weapons":
        about = offer.detail.split("\n")[0]
    elif category == "kitchen":
        about = "A kitchen tool. It works as soon as you own it and wears out with use."
    else:
        about = offer.detail
    if category in ("backgrounds", "boards") and key in pictures.PICTURES:
        about += f"\n[About the picture]({pictures.page_url(key)})"
    embed = make_embed(ctx, title_of(category, key), about, "brand")
    for label, value in facts(wallet, category, key):
        embed.add_field(name=label, value=value)
    status = f"Buy for {kitchen.coins(offer.price)}" if offer.action == "buy" else offer.status
    embed.add_field(name="Status", value=status)
    embed.add_field(name="ID and name", value=f"`{code}` · `{name_of(category, key)}`")
    return embed


def find_animal(text):
    """The animal an ID, name or trade name points to, or None."""
    wanted = " ".join(text.strip().strip("`").lower().split())
    if wanted in ANIMAL_IDS:
        return ANIMAL_IDS[wanted]
    return wanted if wanted in games.ANIMALS else ANIMAL_ITEMS.get(wanted)


def animal_card(ctx, wallet, key):
    """Where an animal lives, how often it shows up, what it pays and how to trade it."""
    _, pay, moves = games.ANIMALS[key]
    level, area, multiplier, pool = next(area for area in games.HUNT_AREAS if key in area[3])
    chance = games.ANIMALS[key][0] / sum(games.ANIMALS[name][0] for name in pool)
    rarity = "Common" if chance >= 0.35 else "Uncommon" if chance >= 0.2 else "Rare" if chance >= 0.1 else "Very rare"
    trade_name = next(name for name, stored in ANIMAL_ITEMS.items() if stored == key)
    embed = make_embed(ctx, named(key, key.title()), f"{rarity} animal of {area}.", "brand")
    for label, value in (
            ("Appears", f"{chance:.0%} of hunts there"),
            ("Area", f"{area}, level {level}" if level else f"{area}, open to all"),
            ("Hunting reward", kitchen.coins(round(pay * multiplier))),
            ("Moves", f"{moves:.0%} chance each turn"),
            ("Trade price", "Set by the seller"),
            ("You own", str(wallet["trophies"].get(key, 0))),
            ("Sell it", f"`{ctx.clean_prefix}trade @member {trade_name} <price>`"),
            ("ID and name", f"`{ANIMAL_CODES[key]}` · `{key.title()}`")):
        embed.add_field(name=label, value=value)
    return embed
