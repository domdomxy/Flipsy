"""The Midnight Pot's numbers and rules, kept apart from Discord so they're easy to tune."""
import random

ENTRY = 100
MIN_PLAYERS = 2
LOBBY_LIMIT = 600                                # seconds before an unstarted pot is refunded
COOK_WAIT = 30                                   # seconds to tap an ingredient
COOLDOWN = 300                                   # seconds between pots, per member
CHOICES = 3                                      # ingredient buttons, only one of them right
PATIENCE = 2                                     # failed rounds before the customer storms out
GOAL = 3                                         # good rounds that satisfy the customer
ROUND_GROWTH, OWN_MATCH, SATISFIED = 1.15, 1.05, 1.2
FIRST_BONUS = 25                                 # noodles for the first right ingredient of a round
PERFECT_GROWTH = 1.1                             # extra growth when every cook is right
AFK_KEEP = 0.5                                   # share kept by someone who didn't cook
XP = 15
SHOWN = 15                                       # names listed before "and N more"

# craving: (what the customer asks for, {ingredient: icon})
CRAVINGS = {
    "sea": ("\U0001F30A something from the sea",
            {"Shrimp": "\U0001F364", "Squid": "\U0001F991", "Fish Cake": "\U0001F365", "Crab": "\U0001F980"}),
    "heat": ("\U0001F525 something spicy",
             {"Chili": "\U0001F336\uFE0F", "Wasabi": "\U0001F7E2", "Kimchi": "\U0001F96C", "Curry": "\U0001F35B"}),
    "crunch": ("\U0001F4A5 something crunchy",
               {"Peanuts": "\U0001F95C", "Carrot": "\U0001F955", "Crackers": "\U0001F358", "Cucumber": "\U0001F952"}),
    "sweet": ("\U0001F36C something sweet",
              {"Honey": "\U0001F36F", "Pineapple": "\U0001F34D", "Mango": "\U0001F96D", "Chocolate": "\U0001F36B"}),
}
INGREDIENTS = {name: icon for _, items in CRAVINGS.values() for name, icon in items.items()}

# name: (chance weight, rarity, noodles for satisfying them the first time)
GUESTS = {
    "Tired Salaryman": (30, "Common", 100),
    "Night Courier": (30, "Common", 100),
    "Food Critic": (17, "Rare", 250),
    "Hungry Ghost": (15, "Rare", 250),
    "The Emperor": (6, "Epic", 600),
    "Flipsy": (2, "Legendary", 1500),
}


def guest(rng=random):
    return rng.choices(list(GUESTS), weights=[weight for weight, _, _ in GUESTS.values()])[0]


def craving(previous=None, rng=random):
    """A craving, never the same one twice in a row."""
    return rng.choice([key for key in CRAVINGS if key != previous])


def choices(key, rng=random):
    """The buttons for a round: one ingredient that fits, the rest clearly from other cravings."""
    others = rng.sample([other for other in CRAVINGS if other != key], CHOICES - 1)
    picked = [rng.choice(list(CRAVINGS[name][1])) for name in (key, *others)]
    rng.shuffle(picked)
    return picked


def needed(cooks):
    """Right picks that make a good round: half the table, rounded up."""
    return max(1, (cooks + 1) // 2)


def judge(key, picks):
    """picks: {player: ingredient}. Returns (who got it right, was it a good round)."""
    landed = {player for player, item in picks.items() if item in CRAVINGS[key][1]}
    return landed, bool(picks) and len(landed) >= needed(len(picks))


def grow(bowl, landed, good):
    if good:
        bowl *= ROUND_GROWTH
    if landed:
        bowl *= OWN_MATCH
    return bowl


def names(users):
    """Mentions that stay within Discord's text limit however many are playing."""
    users = list(users)
    extra = len(users) - SHOWN
    return ", ".join(f"<@{user}>" for user in users[:SHOWN]) + (f" and {extra} more" if extra > 0 else "")
