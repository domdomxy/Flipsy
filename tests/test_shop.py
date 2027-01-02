import tempfile
import unittest
from pathlib import Path

from commands.economy.shop import offers, purchase
from commands.economy.store import EconomyError, Wallets


class ShopTest(unittest.TestCase):
    def test_offers_follow_the_wallet(self):
        with tempfile.TemporaryDirectory() as folder:
            wallets = Wallets(Path(folder) / "economy.db")
            with self.assertRaises(EconomyError):
                purchase(wallets, 1, 2, "weapons", "bow")
            wallets.adjust(1, 2, 2500)
            purchase(wallets, 1, 2, "weapons", "bow")
            purchase(wallets, 1, 2, "kitchen", "pot")
            wallet = wallets.wallet(1, 2)
            self.assertEqual(wallet["balance"], 1900)
            weapons = offers(wallet, "weapons")
            self.assertEqual((weapons["bow"].action, weapons["bow"].price), ("buy", 150))  # level 2
            self.assertEqual(weapons["slingshot"].action, "equip")
            self.assertEqual(offers(wallet, "kitchen")["pot"].price, 1000)


if __name__ == "__main__":
    unittest.main()


class ShopPageTests(unittest.TestCase):
    def test_every_item_is_on_exactly_one_page(self):
        import asyncio
        import tempfile
        from pathlib import Path
        from unittest.mock import MagicMock

        from commands.economy import shop
        from commands.economy.store import Wallets

        async def run():
            with tempfile.TemporaryDirectory() as folder:
                view = shop.ShopView(MagicMock(), Wallets(Path(folder) / "e.db"), MagicMock(), 1, "backgrounds")
                seen = []
                while True:
                    view.refresh()
                    children = list(view.walk_children())
                    menu = next(c for c in children if getattr(c, "placeholder", None) == "Choose an item")
                    seen += [option.value for option in menu.options]
                    next_button = next(c for c in children if getattr(c, "label", None) == "Next")
                    if next_button.disabled:
                        return seen
                    view.page += 1

        self.assertEqual(asyncio.run(run()),
                         sorted(shop.cosmetics.BACKGROUNDS, key=lambda key: shop.cosmetics.BACKGROUNDS[key][2]))
