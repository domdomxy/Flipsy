"""The short code of everything in the shop, typed in !use.

Codes are written out so they never move: give a new item the next number of its letter.
"""
# code: (shop category, item key)
IDS = {
    **{f"w{n}": ("weapons", key) for n, key in enumerate(("slingshot", "bow", "shotgun", "rifle"), 1)},
    **{f"k{n}": ("kitchen", key) for n, key in enumerate(("pot", "stove", "chopsticks", "wok", "knife", "bag", "charm", "bicycle", "scooter", "gps", "car"), 1)},
    **{f"b{n}": ("backgrounds", key) for n, key in enumerate((
        "default", "sunset", "ocean", "neon", "crimson", "royal", "galaxy", "broth", "naruto", "stall",
        "ramen", "jiro", "wave", "earthrise", "pillars", "cliffs", "fuji", "starry",
        "aurora", "lilies", "bluemarble", "spiral", "wanderer", "sunrise", "cypresses", "deepfield"), 1)},
    **{f"l{n}": ("boards", key) for n, key in enumerate((
        "default", "aurora", "lilies", "wave", "bluemarble", "fuji", "spiral", "cliffs", "starry",
        "earthrise", "pillars", "wanderer", "sunrise", "cypresses", "deepfield"), 1)},
    **{f"f{n}": ("frames", key) for n, key in enumerate((
        "none", "gold_ring", "neon_ring", "flame", "crown", "starlight", "rainbow", "noodle",
        "narutomaki", "cat_ears", "sakura", "halo", "frost", "laurel"), 1)},
}
IDS["ci0"] = ("collectibles", "none")  # the free empty slot; staff items are numbered from 1
CODES = {item: code for code, item in IDS.items()}

# Animals can't be bought or equipped, so their codes are kept apart from the shop's.
ANIMAL_IDS = {f"a{n}": key for n, key in enumerate((
    "rabbit", "duck", "deer", "boar", "wolf", "bear", "golden stag", "squirrel", "frog", "crocodile",
    "goat", "eagle", "drake"), 1)}
ANIMAL_CODES = {key: code for code, key in ANIMAL_IDS.items()}
