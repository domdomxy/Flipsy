import tempfile
import unittest
from pathlib import Path

from commands.economy import kitchen
from commands.economy.item_info import find
from commands.economy.store import Wallets


class ToolTests(unittest.TestCase):
    def test_a_worn_out_tool_drops_one_level(self):
        wallet = {"upgrades": {"pot": 2}, "tool_uses": {"pot": 1}}
        self.assertEqual(kitchen.wear(wallet, ("pot",)), [("Bigger pot", 1)])
        self.assertEqual((wallet["upgrades"]["pot"], wallet["tool_uses"]["pot"]), (1, 150))

    def test_buying_starts_full_and_cooking_wears_it(self):
        with tempfile.TemporaryDirectory() as folder:
            wallets = Wallets(Path(folder) / "e.db")
            wallets.adjust(1, 2, 5000)
            wallets.buy(1, 2, "pot")
            self.assertEqual(wallets.wallet(1, 2)["tool_uses"]["pot"], 150)
            self.assertEqual(wallets.cook(1, 2, 10**9)["broken"], [])
            self.assertEqual(wallets.wallet(1, 2)["tool_uses"]["pot"], 149)

    def test_items_are_found_by_id_or_name(self):
        self.assertEqual(find("W2"), [("weapons", "bow")])
        self.assertEqual(find("`bigger pot`"), [("kitchen", "pot")])
        self.assertEqual(len(find("The Great Wave")), 2)
        self.assertEqual(find("nothing"), [])
