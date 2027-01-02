"""The Midnight Pot's numbers and rules, kept apart from Discord so they're easy to tune."""
import random

ENTRY = 2500               # what the host starts with
MIN_ENTRY, MAX_ENTRY = 2500, 10000
# What a cook's entry is worth in the pot after risking it 0, 1, 2 ... times without a boil-over.
MULTIPLIERS = (1, 1.1, 1.2, 1.35, 1.5)
MIN_PLAYERS = 2
LOBBY_LIMIT = 600          # seconds before an unstarted pot is refunded
COOK_WAIT = 30             # seconds to tap an ingredient
RUSH_WAIT = 20             # seconds in a rush order
DECIDE_WAIT = 20           # seconds to choose between serving and staying
COOLDOWN = 300             # seconds between pots, per member
CHOICES = 4                # ingredient buttons, only one of them right
HEARTS = 2                 # wrong or missed courses before a cook is out
# A cook earns their bowl's value above the first one, after 0, 1, 2 ... right courses.
VALUES = (80, 120, 150, 200, 280, 420)
# Chance (%) that the pot boils over before each course, taking the bowl of everyone who stayed.
HEAT = (0, 10, 20, 30, 40)
COURSES = len(HEAT)
PERFECT_COOLS = 5          # points off the next heat when every cook is right
QUICK_BONUS = 10           # added to the bowl of the first right cook of a course
RUSH_CHANCE, RUSH_BONUS = 0.25, 30
GUEST_COURSES = 3          # right courses in a served bowl to win over the guest
XP_SERVED, XP_BUSTED = 20, 5
SHOWN = 15                 # names listed before "and N more"

# From course 3 the customer only hints at what they want.
HINTS = {
    "sea": ("\u201cI miss the smell of the harbour.\u201d", "\u201cWhat did the fishermen bring in?\u201d"),
    "heat": ("\u201cI want to feel my ears burn.\u201d", "\u201cWake me up. Make me sweat.\u201d"),
    "crunch": ("\u201cI want to hear every bite.\u201d", "\u201cNothing soft, please.\u201d"),
    "sweet": ("\u201cBring me dessert early.\u201d", "\u201cMy day was bitter. Fix that.\u201d"),
}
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
    """The buttons for a course: one ingredient that fits, one from each of the other cravings."""
    others = rng.sample([other for other in CRAVINGS if other != key], CHOICES - 1)
    picked = [rng.choice(list(CRAVINGS[name][1])) for name in (key, *others)]
    rng.shuffle(picked)
    return picked


def deal(key, cooks, rng=random):
    """{cook: their own buttons}. Right answers rotate, and no two hands match if it can be helped."""
    fits = list(CRAVINGS[key][1])
    rng.shuffle(fits)
    hands, seen = {}, set()
    for seat, cook in enumerate(cooks):
        right = fits[seat % len(fits)]
        for _ in range(20):
            others = rng.sample([other for other in CRAVINGS if other != key], CHOICES - 1)
            hand = [right, *(rng.choice(list(CRAVINGS[name][1])) for name in others)]
            if frozenset(hand) not in seen:
                break
        seen.add(frozenset(hand))
        rng.shuffle(hand)
        hands[cook] = hand
    return hands


def order(key, course, rng=random):
    """What the customer says: plain for the first two courses, a hint after that."""
    return CRAVINGS[key][0] if course < 3 else rng.choice(HINTS[key])


def boils(heat, rng=random):
    return rng.random() * 100 < heat


def names(users):
    """Mentions that stay within Discord's text limit however many are playing."""
    users = list(users)
    extra = len(users) - SHOWN
    return ", ".join(f"<@{user}>" for user in users[:SHOWN]) + (f" and {extra} more" if extra > 0 else "")
