"""The noodle economy's numbers and rules, kept apart from Discord so they're easy to tune."""
import random
from datetime import date, datetime, time, timedelta

from core.config import COIN

DAILY_BASE, STREAK_STEP, STREAK_CAP, WEEK_BONUS = 200, 25, 14, 500
COOK_WAIT = 30              # seconds; the faster stove brings it down to 18
# Minutes before the next order, by where the last one went: further away takes longer.
DELIVER_MINUTES = {"Neighborhood Alley": 20, "Downtown Office": 30,
                   "Neon Night Market": 40, "Royal Penthouse": 50}
DEFAULT_DELIVER_MINUTES = 30
MAX_BET = 5000
GOAL_COOKS, GOAL_BONUS = 5, 300   # cook this many times in a day (UTC) for a bonus
BOOK_BONUS = 5000

# rarity: (chance weight, lowest pay, highest pay, bonus the first time)
RARITIES = {
    "Common": (60, 20, 40, 50),
    "Rare": (28, 50, 90, 150),
    "Epic": (10, 120, 200, 400),
    "Legendary": (2, 400, 600, 1500),
}
DISHES = {
    "Plain Ramen": "Common", "Miso Bowl": "Common", "Cup Noodles": "Common",
    "Egg Noodles": "Common", "Veggie Udon": "Common",
    "Spicy Tantanmen": "Rare", "Shrimp Pad Thai": "Rare", "Beef Pho": "Rare", "Cold Soba": "Rare",
    "Black Garlic Tonkotsu": "Epic", "Lobster Laksa": "Epic", "Truffle Wagyu Ramen": "Epic",
    "Flipsy's Special": "Legendary", "Golden Dragon Bowl": "Legendary",
}
DISH_LEVELS = {
    "Spicy Tantanmen": 2, "Shrimp Pad Thai": 2,
    "Black Garlic Tonkotsu": 4, "Lobster Laksa": 4,
    "Truffle Wagyu Ramen": 6, "Flipsy's Special": 6, "Golden Dragon Bowl": 8,
}
KITCHENS = (
    (0, "Street Cart", 1.0),
    (2, "Cozy Diner", 1.2),
    (5, "Noodle Bistro", 1.45),
    (8, "Master Michelin Kitchen", 1.8),
)
DELIVER_PLACES = (
    (0, "Neighborhood Alley", (100, 180)),
    (2, "Downtown Office", (160, 280)),
    (4, "Neon Night Market", (250, 420)),
    (7, "Royal Penthouse", (400, 650)),
)
# key: (name, what each level does, price of level 1, 2, 3)
UPGRADES = {
    "pot": ("Bigger pot", "+15% cooking pay", (800, 2500, 7000)),
    "stove": ("Faster stove", "13% shorter cooldown", (1000, 3000, 8000)),
    "chopsticks": ("Lucky chopsticks", "better chance of rare dishes", (1500, 4000, 10000)),
    "wok": ("Master wok", "+20% cooking XP", (2000, 5000, 12000)),
    "knife": ("Chef's knife", "+10% cooking pay", (3000, 7000, 15000)),
    "bag": ("Insulated bag", "+10% delivery pay", (4000, 9000, 18000)),
    "charm": ("Lucky cat", "+4% chance of double cooking pay", (6000, 14000, 28000)),
    "bicycle": ("Bicycle", "8% shorter delivery wait", (600, 1800, 4500)),
    "scooter": ("Scooter", "8% shorter delivery wait", (3000, 7500, 15000)),
    "gps": ("Phone GPS", "+5% chance of double delivery pay", (5000, 11000, 22000)),
    "car": ("Delivery car", "+10% delivery pay", (12000, 25000, 50000)),
}
# How long each level lasts. Deliveries are far rarer than cooks, so the bag counts in smaller numbers.
TOOL_USES = {key: (150, 250, 400) for key in UPGRADES} | {key: (30, 50, 80) for key in ("bag", "bicycle", "scooter", "gps", "car")}
TOOL_UNIT = {key: "deliveries" for key in ("bag", "bicycle", "scooter", "gps", "car")}
DELIVERY_EFFECTS = ("bag", "ride", "tip")
COOKING_TOOLS = ("pot", "stove", "chopsticks", "wok", "knife", "charm")
UPGRADE_LEVELS = {"pot": 0, "stove": 1, "chopsticks": 2, "wok": 4, "knife": 6, "bag": 8, "charm": 10, "bicycle": 0, "scooter": 2, "gps": 4, "car": 7}


def unlocked_kitchens(level):
    """All (req_level, kitchen name, pay multiplier) unlocked at this economy level."""
    return [entry for entry in KITCHENS if level >= entry[0]]


def kitchen_for(level, chosen=None):
    """(kitchen name, pay multiplier) for chosen kitchen if unlocked, else highest unlocked."""
    unlocked = unlocked_kitchens(level)
    if chosen:
        for _, name, mult in unlocked:
            if name == chosen:
                return name, mult
    _, name, mult = unlocked[-1]
    return name, mult


def deliver_wait(place, levels=None):
    """Seconds of rest after delivering to this place."""
    faster = max(0.4, 1 - 0.08 * power(levels or {}, "ride"))  # never under 40% of the wait
    return round(60 * DELIVER_MINUTES.get(place, DEFAULT_DELIVER_MINUTES) * faster)


def unlocked_places(level):
    """All (req_level, place name, pay_range) unlocked at this economy level."""
    return [entry for entry in DELIVER_PLACES if level >= entry[0]]


def deliver_place(level, rng=random, chosen=None):
    """(place name, pay) for chosen place if unlocked, else a random unlocked place."""
    unlocked = unlocked_places(level)
    if chosen:
        for _, name, (low, high) in unlocked:
            if name == chosen:
                return name, rng.randint(low, high)
    _, name, (low, high) = rng.choice(unlocked[-2:])
    return name, rng.randint(low, high)


def uses_left(wallet, key):
    """Uses before the tool drops a level. Tools bought before wear existed start full."""
    return wallet.get("tool_uses", {}).get(key, TOOL_USES[key][wallet["upgrades"][key] - 1])


def wear(wallet, keys):
    """Use each owned tool once. Returns (name, level left) for those that just broke."""
    broken = []
    for key in keys:
        level = wallet["upgrades"].get(key, 0)
        if not level:
            continue
        left = uses_left(wallet, key) - 1
        if left <= 0:
            level -= 1
            broken.append((UPGRADES[key][0], level))
            left = TOOL_USES[key][level - 1] if level else 0
        wallet["upgrades"][key] = level
        wallet.setdefault("tool_uses", {})[key] = left
    return broken


def coins(amount):
    """An amount with the coin icon. Embed titles and footers can't show it."""
    return f"{COIN} **{amount:,}**"


def cook_wait(levels):
    return round(COOK_WAIT * max(0.4, 1 - 0.13 * power(levels, "stove")))


def cook(levels, rng=random, level=0, kitchen_name=None):
    """(dish, rarity, pay) for one go at the stove."""
    available = {name: kind for name, kind in DISHES.items() if DISH_LEVELS.get(name, 0) <= level}
    available_rarities = [r for r in RARITIES if any(kind == r for kind in available.values())]
    boost = 1 + 0.35 * power(levels, "chopsticks")
    weights = [RARITIES[name][0] if name == "Common" else RARITIES[name][0] * boost
               for name in available_rarities]
    rarity = rng.choices(available_rarities, weights)[0]
    dish = rng.choice([name for name, kind in available.items() if kind == rarity])
    _, low, high, _ = RARITIES[rarity]
    _, kitchen_mult = kitchen_for(level, kitchen_name)
    pay = round(rng.randint(low, high) * (1 + 0.15 * power(levels, "pot"))
                * (1 + 0.10 * power(levels, "knife")) * kitchen_mult)
    if rng.random() < 0.04 * power(levels, "charm"):
        pay *= 2
    return dish, rarity, pay


def goal_progress(wallet, now):
    """Dishes cooked today."""
    return wallet["goal_count"] if wallet["goal_day"] == int(now // 86400) else 0


def daily_ready(last_claim):
    """When daily can be claimed again: the midnight after the last claim.

    Midnight is by the clock of the computer running the bot.
    """
    if not last_claim:
        return 0
    tomorrow = date.fromtimestamp(last_claim) + timedelta(days=1)
    return datetime.combine(tomorrow, time()).timestamp()


def daily_reward(last_claim, streak, now):
    """(new streak, noodles). The caller checks the wait first."""
    # The streak holds if the last claim was yesterday.
    kept = last_claim and date.fromtimestamp(now) - date.fromtimestamp(last_claim) == timedelta(days=1)
    streak = streak + 1 if kept else 1
    reward = DAILY_BASE + STREAK_STEP * min(streak - 1, STREAK_CAP)
    if streak % 7 == 0:
        reward += WEEK_BONUS
    return streak, reward


# tool: the effect it adds to (a built-in tool's key, "ride" or "tip")
EFFECTS = {"bicycle": "ride", "scooter": "ride", "gps": "tip", "car": "bag"}


def delivery_tools():
    return ("bag", *(key for key, effect in EFFECTS.items() if effect in DELIVERY_EFFECTS))


def power(levels, base):
    """A built-in tool's level, plus every staff tool with the same effect."""
    return levels.get(base, 0) + sum(levels.get(key, 0) for key, effect in EFFECTS.items() if effect == base)
