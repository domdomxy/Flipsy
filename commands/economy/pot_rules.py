"""The Midnight Pot's numbers and rules, kept apart from Discord so they're easy to tune."""
import random

ENTRY = 100
MIN_PLAYERS = 2
LOBBY_LIMIT = 600                                # seconds before an unstarted pot is refunded
COUNTDOWN, COOK_WAIT, LEAVE_WAIT = 10, 40, 20    # seconds
COOLDOWN = 300                                   # seconds between pots, per member
HAND = 3
PATIENCE = 2                                     # failed rounds before the customer storms out
GOAL = 4                                         # good rounds that satisfy the customer
ROUND_GROWTH, OWN_MATCH, SATISFIED = 1.25, 1.05, 1.2
AFK_KEEP = 0.5                                   # share kept by someone who didn't cook
XP = 15
CHEF_BONUS = 150                                 # most perfect picks in a satisfied pot
SHOWN = 15                                       # names listed before "and N more"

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


def needed(cooks):
    """Perfect picks that make a good round: one for up to four cooks, then 45% of the table."""
    return max(1, cooks * 45 // 100)


def crowd_limit(cooks):
    """How many may add the same ingredient before it boils over."""
    return max(1, (cooks + 2) // 3)


def judge(key, picks):
    """picks: {player: ingredient}. Returns (who landed it, who boiled over, was it a good round)."""
    chosen = list(picks.values())
    boiled = {player for player, item in picks.items() if chosen.count(item) > crowd_limit(len(picks))}
    landed = {player for player, item in picks.items()
              if player not in boiled and item in CRAVINGS[key][0]}
    return landed, boiled, bool(picks) and len(landed) >= needed(len(picks))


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
