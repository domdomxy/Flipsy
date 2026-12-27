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
    """(label, value) pairs about an item: three short ones to a row."""
    if category == "weapons":
        _, shots, accuracy, spread = games.WEAPONS[key]
        lasts = games.DURABILITY.get(key)
        durability = f"{lasts} hunts" if lasts else "Never breaks"
        if key in wallet["weapons"] and lasts:
            durability = f"{wallet['uses'].get(key, lasts)} of {lasts} hunts left"
        return [("Shots per hunt", str(shots)), ("Hit chance on target", f"{accuracy:.0%}"),
                ("Aim", "Also the squares beside it" if spread else "Your square only"),
                ("Durability", durability)]
    if category == "kitchen":
        _, effect, prices = kitchen.UPGRADES[key]
        level = wallet["upgrades"].get(key, 0)
        unit = kitchen.TOOL_UNIT.get(key, "cooks")
        lasts = (f"{kitchen.uses_left(wallet, key)} {unit} until it drops a level" if level else
                 " / ".join(map(str, kitchen.TOOL_USES[key])) + f" {unit} at levels 1 / 2 / 3")
        return [("Each level gives", effect[0].upper() + effect[1:]),
                ("Your level", f"{level} of {len(prices)}"), ("Durability", lasts)]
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
    embed.set_footer(text=f"ID {code} · {name_of(category, key)}")
    return embed


def find_animal(text):
    """The animal an ID, name or trade name points to, or None."""
    wanted = " ".join(text.strip().strip("`").lower().split())
    if wanted in ANIMAL_IDS:
        return ANIMAL_IDS[wanted]
    return wanted if wanted in games.ANIMALS else ANIMAL_ITEMS.get(wanted)


def home_of(key):
    """(level needed, map name, pay multiplier, animals there) for an animal."""
    return next(area for area in games.HUNT_AREAS if key in area[3])


def animal_card(ctx, wallet, key):
    """Where an animal lives, how often it shows up and what it pays.

    The picture is attached separately as habitat.png.
    """
    _, pay, moves = games.ANIMALS[key]
    level, area, multiplier, pool = home_of(key)
    chance = games.ANIMALS[key][0] / sum(games.ANIMALS[name][0] for name in pool)
    rarity = "Common" if chance >= 0.35 else "Uncommon" if chance >= 0.2 else "Rare" if chance >= 0.1 else "Very rare"
    embed = make_embed(ctx, named(key, key.title()),
                       f"{rarity} animal that lives in **{area}**.", "brand")
    for label, value in (
            ("Map", area),
            ("Unlocks at", f"Economy level {level}" if level else "Open to all"),
            ("Appears in", f"{chance:.0%} of hunts there"),
            ("Reward", f"{kitchen.coins(round(pay * multiplier * games.LOWEST_BONUS))} to "
                       f"{kitchen.coins(round(pay * multiplier * games.CLEAN_BONUS))}"),
            ("Moves", f"{moves:.0%} chance per turn"),
            (f"{ctx.author.display_name} owns", str(wallet["trophies"].get(key, 0)))):
        embed.add_field(name=label, value=value)
    embed.set_image(url="attachment://habitat.png")
    embed.set_footer(text=f"ID {ANIMAL_CODES[key]} · Fewer shots and moves pay more")
    return embed
