"""One emoji per item and cosmetic, shown beside its name. The stored names stay plain."""

ITEMS = {
    # weapons
    "slingshot": "\U0001FAA8", "bow": "\U0001F3F9", "shotgun": "\U0001F4A5", "rifle": "\U0001F3AF",
    # trophies
    "rabbit": "\U0001F407", "duck": "\U0001F986", "deer": "\U0001F98C", "boar": "\U0001F417",
    "wolf": "\U0001F43A", "bear": "\U0001F43B", "golden stag": "\U0001F31F", "squirrel": "\U0001F43F\uFE0F",
    "frog": "\U0001F438", "crocodile": "\U0001F40A", "goat": "\U0001F410", "eagle": "\U0001F985",
    "drake": "\U0001F409",
    # kitchen tools
    "pot": "\U0001F372", "stove": "\U0001F525", "chopsticks": "\U0001F962", "wok": "\U0001F958",
    "knife": "\U0001F52A", "bag": "\U0001F392", "charm": "\U0001F408",
    "bicycle": "\U0001F6B2", "scooter": "\U0001F6F5", "gps": "\U0001F4CD", "car": "\U0001F697",
    # dishes
    "Plain Ramen": "\U0001F35C", "Miso Bowl": "\U0001F963", "Cup Noodles": "\U0001F964",
    "Egg Noodles": "\U0001F95A", "Veggie Udon": "\U0001F96C", "Spicy Tantanmen": "\U0001F336\uFE0F",
    "Shrimp Pad Thai": "\U0001F990", "Beef Pho": "\U0001F969", "Cold Soba": "\U0001F9CA",
    "Black Garlic Tonkotsu": "\U0001F9C4", "Lobster Laksa": "\U0001F99E", "Truffle Wagyu Ramen": "\U0001F344",
    "Flipsy's Special": "\u2728", "Golden Dragon Bowl": "\U0001F432",
}


# Backgrounds, leaderboard pictures and frames. A picture sold as both kinds keeps one emoji.
LOOKS = {
    "default": "\u2B1B", "sunset": "\U0001F307", "ocean": "\U0001F42C", "neon": "\U0001F306",
    "crimson": "\u2764\uFE0F\u200D\U0001F525", "royal": "\U0001F3C6", "galaxy": "\U0001F30C",
    "broth": "\U0001F35C", "naruto": "\U0001F365", "stall": "\U0001F3EE", "ramen": "\U0001F5FC",
    "jiro": "\U0001F969", "wave": "\U0001F30A", "earthrise": "\U0001F30D", "pillars": "\u2601\uFE0F",
    "cliffs": "\u26F0\uFE0F", "fuji": "\U0001F5FB", "starry": "\U0001F320",
    "aurora": "\u2744\uFE0F", "lilies": "\U0001FAB7", "bluemarble": "\U0001F30F", "spiral": "\U0001F300",
    "wanderer": "\U0001F32B\uFE0F", "sunrise": "\U0001F305", "cypresses": "\U0001F33E", "deepfield": "\U0001F52D",
    "none": "\u26AA", "gold_ring": "\U0001F48D", "neon_ring": "\U0001F4A0", "flame": "\U0001F525",
    "crown": "\U0001F451", "starlight": "\u2728", "rainbow": "\U0001F308", "noodle": "\U0001F962",
    "narutomaki": "\U0001F365", "cat_ears": "\U0001F431", "sakura": "\U0001F338", "halo": "\U0001F607",
    "frost": "\u2744\uFE0F", "laurel": "\U0001F33F",
}


def look(key, name):
    """The same as named, for a cosmetic."""
    return f"{LOOKS[key]} {name}" if key in LOOKS else name


def named(key, name=None):
    """"<emoji> Name" for an item; the plain name if it has no emoji."""
    name = name or key
    return f"{ITEMS[key]} {name}" if key in ITEMS else name
