"""Purchasable rank card backgrounds and avatar icon decorations."""

# key: (name, description, price, (top_left_rgb, bottom_right_rgb), pattern)
BACKGROUNDS = {
    "default": ("Classic Dark", "Standard Flipsy dark slate", 0, ((34, 35, 39), (34, 35, 39)), "none"),
    "sunset": ("Sunset Glow", "Warm coral to deep violet gradient", 1500, ((214, 79, 102), (76, 42, 118)), "dots"),
    "ocean": ("Deep Ocean", "Teal waves into midnight blue", 1500, ((24, 136, 168), (18, 42, 86)), "waves"),
    "neon": ("Neon Synth", "Electric magenta and cyan grid", 2500, ((156, 39, 176), (16, 132, 168)), "grid"),
    "crimson": ("Crimson Ember", "Smoldering ruby and charcoal", 2500, ((178, 34, 52), (38, 18, 28)), "dots"),
    "royal": ("Royal Gold", "Rich gold fade into obsidian", 4000, ((186, 136, 36), (34, 28, 24)), "grid"),
    "galaxy": ("Cosmic Nebula", "Starry indigo and cosmic purple", 5000, ((44, 26, 98), (14, 16, 42)), "stars"),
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
}
