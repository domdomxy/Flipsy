import tempfile
import unittest
from pathlib import Path

from commands.economy import cosmetics, custom_items
from commands.economy.item_ids import CODES
from commands.economy.store import EconomyError, Wallets


class ShopItemTests(unittest.TestCase):
    def test_staff_items_can_be_added_bought_and_taken_off_sale(self):
        with tempfile.TemporaryDirectory() as folder:
            items, wallets = Path(folder) / "i.db", Wallets(Path(folder) / "w.db")
            form = {"kind": "backgrounds", "name": "Test Broth", "about": "A test", "price": "50",
                    "color1": "#112233", "color2": "#445566", "pattern": "dots"}
            self.assertEqual(custom_items.save(form, 1, items), "Saved Test Broth.")
            self.assertIn("not available", custom_items.save(form, 1, items))
            self.assertIn("price", custom_items.save({**form, "name": "Other", "price": "0"}, 1, items))
            key, item_id = "x1", "1"
            try:
                self.assertEqual(CODES["backgrounds", key], "cb1")
                wallets.adjust(1, 2, 100)
                wallets.buy_cosmetic(1, 2, "backgrounds", key)
                custom_items.save({**form, "id": item_id, "hidden": "on"}, 1, items)
                wallets.adjust(1, 3, 100)
                with self.assertRaises(EconomyError):
                    wallets.buy_cosmetic(1, 3, "backgrounds", key)
                wallets.buy_cosmetic(1, 2, "backgrounds", key)  # owners keep it
            finally:  # the catalogs are shared with the other tests
                cosmetics.BACKGROUNDS.pop(key)
                cosmetics.HIDDEN.clear()
                CODES.pop(("backgrounds", key))
                custom_items.item_ids.IDS.pop("cb1")

    def test_a_restart_gives_pot_entries_back(self):
        with tempfile.TemporaryDirectory() as folder:
            wallets = Wallets(Path(folder) / "w.db")
            wallets.hold(1, 2, 100)
            wallets.refund_held()
            wallets.refund_held()
            self.assertEqual(wallets.wallet(1, 2)["balance"], 100)
