import unittest

from commands.economy import cosmetics, games, kitchen
from commands.economy.item_ids import ANIMAL_IDS, CODES, IDS
from commands.economy.item_info import find_animal


class ItemIdTests(unittest.TestCase):
    def test_every_shop_item_has_exactly_one_id(self):
        sold = {("weapons", key) for key in games.WEAPONS} | {("kitchen", key) for key in kitchen.UPGRADES}
        sold |= {(kind, key) for kind, (catalog, *_) in cosmetics.KINDS.items() for key in catalog}
        self.assertEqual(set(IDS.values()), sold)
        self.assertEqual(len(CODES), len(IDS))

    def test_every_animal_can_be_looked_up(self):
        self.assertEqual(set(ANIMAL_IDS.values()), set(games.ANIMALS))
        self.assertEqual(find_animal("Stag"), "golden stag")
        self.assertEqual(find_animal("`a3`"), "deer")
        self.assertIsNone(find_animal("bow"))
