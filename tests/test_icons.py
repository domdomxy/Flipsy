import unittest

from commands.economy import cosmetics, games, kitchen
from commands.economy.icons import ITEMS, LOOKS, named


class IconTests(unittest.TestCase):
    def test_every_item_has_its_own_emoji(self):
        names = [*games.WEAPONS, *games.ANIMALS, *kitchen.UPGRADES, *kitchen.DISHES]
        self.assertEqual(set(names), set(ITEMS))
        self.assertEqual(len(set(ITEMS.values())), len(ITEMS))
        self.assertEqual(named("unknown", "Unknown"), "Unknown")

    def test_every_cosmetic_has_an_emoji(self):
        keys = {key for catalog, *_ in cosmetics.KINDS.values() for key in catalog}
        self.assertEqual(keys, set(LOOKS))
