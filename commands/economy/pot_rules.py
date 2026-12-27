"""The Midnight Pot's numbers and rules, kept apart from Discord so they're easy to tune."""
import random

ENTRY = 100
MAX_PLAYERS, MIN_PLAYERS = 8, 2
LOBBY_WAIT, COOK_WAIT, LEAVE_WAIT = 30, 25, 15   # seconds
COOLDOWN = 300                                   # seconds between pots, per member
HAND = 3
PATIENCE = 2                                     # failed rounds before the customer storms out
GOAL = 4                                         # good rounds that satisfy the customer
ROUND_GROWTH, OWN_MATCH, SATISFIED = 1.25, 1.05, 1.2
AFK_KEEP = 0.5                                   # share kept by someone who didn't cook
XP = 15

# craving: (ingredients that satisfy it, riddles that hint at it)
CRAVINGS = {
    "sea": (("Shrimp", "Nori", "Squid", "Fish Cake"),
            ("I miss the sound of waves.", "Bring me something that once had a tide.",
             "Salt on the wind, salt in the bowl.")),
    "heat": (("Chili Oil", "Ginger", "Kimchi", "Wasabi"),
             ("I can't feel my fingers. Fix that.", "Make me regret asking, just a little.",
              "The night is cold. The bowl shouldn't be.")),
    "earth": (("Shiitake", "Bamboo Shoots", "Miso", "Truffle"),
              ("It should taste like rain on a forest floor.", "Something that grew in the quiet dark.",
               "Deep and old, like a cellar.")),
    "crunch": (("Fried Garlic", "Bean Sprouts", "Peanuts", "Tempura Flakes"),
               ("I want to hear every bite.", "Soft things bore me.",
                "Wake up my teeth.")),
    "sweet": (("Corn", "Honey Pork", "Pineapple", "Sweet Egg"),
              ("Remind me of being a child.", "The day was bitter. Undo it.",
               "A little kindness in the broth, please.")),
}
INGREDIENTS = [name for names, _ in CRAVINGS.values() for name in names]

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
    """(craving, riddle), never the same craving twice in a row."""
    key = rng.choice([key for key in CRAVINGS if key != previous])
    return key, rng.choice(CRAVINGS[key][1])


def hand(rng=random):
    return rng.sample(INGREDIENTS, HAND)


def table_size(cooks):
    """1 for up to four cooks, 2 for five to eight. It is both the perfect picks a good round needs
    and how many may add the same ingredient: big tables collide far more often."""
    return (cooks + 3) // 4


def judge(key, picks):
    """picks: {player: ingredient}. Returns (who landed it, who boiled over, was it a good round)."""
    chosen = list(picks.values())
    boiled = {player for player, item in picks.items() if chosen.count(item) > table_size(len(picks))}
    landed = {player for player, item in picks.items()
              if player not in boiled and item in CRAVINGS[key][0]}
    return landed, boiled, len(landed) >= table_size(len(picks)) > 0


def grow(bowl, landed, good):
    if good:
        bowl *= ROUND_GROWTH
    if landed:
        bowl *= OWN_MATCH
    return bowl
