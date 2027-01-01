"""Purchasable rank card backgrounds, leaderboard backgrounds and avatar icon decorations."""
import time

# key: (name, description, price, (top_left_rgb, bottom_right_rgb), pattern)
BACKGROUNDS = {
    "default": ("Classic Dark", "Standard Flipsy dark slate", 0, ((34, 35, 39), (34, 35, 39)), "none"),
    "sunset": ("Sunset Glow", "Warm coral to deep violet gradient", 1500, ((214, 79, 102), (76, 42, 118)), "dots"),
    "ocean": ("Deep Ocean", "Teal waves into midnight blue", 1500, ((24, 136, 168), (18, 42, 86)), "waves"),
    "neon": ("Neon Synth", "Electric magenta and cyan grid", 2500, ((156, 39, 176), (16, 132, 168)), "grid"),
    "crimson": ("Crimson Ember", "Smoldering ruby and charcoal", 2500, ((178, 34, 52), (38, 18, 28)), "dots"),
    "royal": ("Royal Gold", "Rich gold fade into obsidian", 4000, ((186, 136, 36), (34, 28, 24)), "grid"),
    "galaxy": ("Cosmic Nebula", "Starry indigo and cosmic purple", 5000, ((44, 26, 98), (14, 16, 42)), "stars"),
    # Noodlecore
    "broth": ("Golden Broth", "Ramen strands in a rich broth", 3000, ((168, 92, 30), (74, 34, 18)), "noodles"),
    "naruto": ("Narutomaki", "Pink fish-cake swirls", 3500, ((66, 42, 88), (30, 22, 48)), "naruto"),
    "stall": ("Night Stall", "Bowls and chopsticks under red lanterns", 3500, ((150, 40, 44), (40, 18, 30)), "bowls"),
    "ramen": ("Ramen Night", "A real bowl from a Tokyo shop", 6000, ((140, 84, 40), (46, 28, 18)), "image"),
    "jiro": ("Loaded Bowl", "Piled high with toppings", 6500, ((150, 100, 50), (50, 30, 20)), "image"),
    # Pictures (see pictures.py). The colours are used only if a picture can't be downloaded.
    "wave": ("The Great Wave", "Hokusai's famous woodblock print", 6000, ((40, 72, 120), (16, 28, 52)), "image"),
    "earthrise": ("Earthrise", "Earth seen from the Moon, Apollo 8", 7000, ((30, 40, 60), (8, 8, 12)), "image"),
    "pillars": ("Pillars of Creation", "Hubble's view of the Eagle Nebula", 8000,
                ((60, 90, 90), (50, 34, 24)), "image"),
    "cliffs": ("Cosmic Cliffs", "Webb's view of the Carina Nebula", 9000, ((40, 80, 130), (120, 66, 34)), "image"),
    "fuji": ("Red Fuji", "Hokusai's mountain on a clear morning", 7000, ((120, 60, 50), (40, 60, 90)), "image"),
    "starry": ("The Starry Night", "Van Gogh's swirling sky", 10000, ((30, 50, 100), (16, 22, 48)), "image"),
    "aurora": ("Northern Lights", "An aurora over an Alaskan lake", 5000, ((30, 110, 90), (12, 20, 40)), "image"),
    "lilies": ("Water Lilies", "Monet's pond, painted in 1906", 6000, ((60, 100, 110), (30, 50, 60)), "image"),
    "bluemarble": ("Blue Marble", "The whole Earth, seen from Apollo 17", 7000, ((30, 60, 110), (8, 8, 16)), "image"),
    "spiral": ("Spiral Galaxy", "Hubble's portrait of NGC 4414", 8000, ((60, 50, 90), (10, 10, 20)), "image"),
    "wanderer": ("Sea of Fog", "Friedrich's wanderer above the clouds", 7500, ((120, 130, 140), (40, 45, 55)), "image"),
    "sunrise": ("Impression, Sunrise", "Monet's harbour at dawn", 6500, ((90, 120, 140), (50, 60, 80)), "image"),
    "cypresses": ("Wheat and Cypresses", "Van Gogh's windy summer field", 8500, ((150, 140, 60), (40, 80, 60)), "image"),
    "deepfield": ("Deep Field", "Thousands of galaxies, seen by Hubble", 12000, ((30, 30, 50), (6, 6, 12)), "image"),
}

# Leaderboard backgrounds, all pictures (see pictures.py). key: (name, description, price)
BOARDS = {
    "default": ("Night Glow", "The standard leaderboard", 0),
    "aurora": ("Northern Lights", "An aurora over an Alaskan lake", 5000),
    "lilies": ("Water Lilies", "Monet's pond, painted in 1906", 6000),
    "wave": ("The Great Wave", "Hokusai's famous woodblock print", 6000),
    "bluemarble": ("Blue Marble", "The whole Earth, seen from Apollo 17", 7000),
    "fuji": ("Red Fuji", "Hokusai's mountain on a clear morning", 7000),
    "spiral": ("Spiral Galaxy", "Hubble's portrait of NGC 4414", 8000),
    "cliffs": ("Cosmic Cliffs", "Webb's view of the Carina Nebula", 9000),
    "starry": ("The Starry Night", "Van Gogh's swirling sky", 10000),
    "earthrise": ("Earthrise", "Earth seen from the Moon, Apollo 8", 7000),
    "pillars": ("Pillars of Creation", "Hubble's view of the Eagle Nebula", 8000),
    "wanderer": ("Sea of Fog", "Friedrich's wanderer above the clouds", 7500),
    "sunrise": ("Impression, Sunrise", "Monet's harbour at dawn", 6500),
    "cypresses": ("Wheat and Cypresses", "Van Gogh's windy summer field", 8500),
    "deepfield": ("Deep Field", "Thousands of galaxies, seen by Hubble", 12000),
}

# key: (name, description, price)
FRAMES = {
    "none": ("No Decoration", "Clean circular avatar", 0),
    "gold_ring": ("Golden Ring", "Polished gold halo around your icon", 1000),
    "neon_ring": ("Neon Halo", "Glowing cyan-magenta ring", 1500),
    "flame": ("Flame Aura", "Fiery orange-red ring around your icon", 2500),
    "crown": ("Royal Crown", "Gold ring topped with a tiny crown", 3500),
    "starlight": ("Starlight", "Violet ring with orbiting sparkles", 4500),
    "rainbow": ("Prism Ring", "Full rainbow border around your icon", 6000),
    "noodle": ("Noodle Twist", "Twisted ramen strands and chopsticks", 3000),
    "narutomaki": ("Fish Cake", "A narutomaki charm on a cream ring", 3000),
    "cat_ears": ("Cat Ears", "Soft ears on top of your icon", 4000),
    "sakura": ("Sakura", "A ring of cherry blossoms", 4500),
    "halo": ("Halo", "A golden halo and a soft white glow", 5000),
    "frost": ("Frostbite", "An icy ring with snow crystals", 3500),
    "laurel": ("Laurel Wreath", "A golden victor's wreath", 6500),
}

# Keepsakes that only staff create; members show one off in their inventory
COLLECTIBLES = {"none": ("No keepsake", "Nothing on show", 0)}
# (category, key): (release time, end time). Either may be None; an end of 0 means removed.
SALES = {}
NEW_FOR = 7 * 86400  # how long a release counts as new
# what every member starts with, so it can't be removed
STARTERS = {("weapons", "slingshot"), ("backgrounds", "default"), ("boards", "default"), ("frames", "none"),
            ("collectibles", "none")}


def on_sale(category, key):
    """Whether someone who doesn't own it may buy it now."""
    starts, until = SALES.get((category, key), (None, None))
    return (starts is None or starts <= time.time()) and (until is None or until > time.time())


def is_featured(category, key):
    """New or limited-time items are listed first, so they aren't lost at the end."""
    until = SALES.get((category, key), (None, None))[1]
    return on_sale(category, key) and (until is not None or is_new(category, key))


def is_new(category, key):
    starts = SALES.get((category, key), (None, None))[0]
    return starts is not None and 0 <= time.time() - starts < NEW_FOR
# shop category: (catalog, wallet field of owned keys, wallet field of the equipped key, free key)
KINDS = {
    "collectibles": (COLLECTIBLES, "collectibles", "collectible", "none"),
    "backgrounds": (BACKGROUNDS, "backgrounds", "background", "default"),
    "boards": (BOARDS, "boards", "board", "default"),
    "frames": (FRAMES, "frames", "frame", "none"),
}
