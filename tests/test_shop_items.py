import tempfile
import time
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
                custom_items.change_sale({"kind": "backgrounds", "key": key, "sale": "removed"}, items)
                wallets.adjust(1, 3, 100)
                with self.assertRaises(EconomyError):
                    wallets.buy_cosmetic(1, 3, "backgrounds", key)
                wallets.buy_cosmetic(1, 2, "backgrounds", key)  # owners keep it
                bow = {"kind": "weapons", "key": "bow", "sale": "removed"}
                custom_items.change_sale(bow, items)
                wallets.adjust(1, 3, 5000)
                with self.assertRaises(EconomyError):
                    wallets.arm(1, 3, "bow")
                self.assertIn("can't", custom_items.change_sale({**bow, "key": "slingshot"}, items))
                self.assertIn("keep it", custom_items.delete({"id": item_id}, items))
                self.assertIn(key, wallets.wallet(1, 2)["backgrounds"])  # still in the inventory
                self.assertIn(key, cosmetics.BACKGROUNDS)
                self.assertFalse(cosmetics.on_sale("backgrounds", key))
                self.assertIn("can't", custom_items.change_sale({"kind": "backgrounds", "key": key}, items))
                custom_items.save({**form, "name": "Next"}, 1, items)  # a new number, never the deleted one
                self.assertIn("x2", cosmetics.BACKGROUNDS)
            finally:  # the catalogs are shared with the other tests
                for number in (1, 2):
                    cosmetics.BACKGROUNDS.pop(f"x{number}", None)
                    CODES.pop(("backgrounds", f"x{number}"), None)
                    custom_items.item_ids.IDS.pop(f"cb{number}", None)
                cosmetics.SALES.clear()

    def test_a_restart_gives_pot_entries_back(self):
        with tempfile.TemporaryDirectory() as folder:
            wallets = Wallets(Path(folder) / "w.db")
            wallets.hold(1, 2, 100)
            wallets.refund_held()
            wallets.refund_held()
            self.assertEqual(wallets.wallet(1, 2)["balance"], 100)

class ScheduleTests(unittest.TestCase):
    def test_release_and_end_times(self):
        now = int(time.time())
        starts, until, problem = custom_items.sale_times(
            {"release": "later", "starts": str(now + 100), "sale": "limited", "until": str(now + 200)})
        self.assertEqual((starts, until, problem), (now + 100, now + 200, None))
        self.assertIsNotNone(custom_items.sale_times(
            {"release": "later", "starts": str(now + 300), "sale": "limited", "until": str(now + 200)})[2])
        cosmetics.SALES["weapons", "bow"] = (now + 100, None)
        try:
            self.assertFalse(cosmetics.on_sale("weapons", "bow"))
            cosmetics.SALES["weapons", "bow"] = (now - 100, None)
            self.assertTrue(cosmetics.on_sale("weapons", "bow") and cosmetics.is_new("weapons", "bow"))
        finally:
            cosmetics.SALES.clear()
