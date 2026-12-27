import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from commands.economy import pot_rules as rules
from commands.economy.pot import Table
from commands.economy.rules import RULES_VERSION
from commands.economy.store import Wallets


class PotTests(unittest.TestCase):
    def test_duplicates_boil_over(self):
        landed, boiled, good = rules.judge("sea", {1: "Shrimp", 2: "Shrimp", 3: "Shrimp", 4: "Nori"})
        self.assertEqual((landed, boiled, good), ({4}, {1, 2, 3}, True))
        self.assertFalse(rules.judge("sea", {1: "Corn", 2: "Corn"})[2])

    def test_any_number_of_cooks_fits_in_the_box(self):
        self.assertEqual(rules.needed(100), 45)
        self.assertLess(len(rules.names(range(10**17, 10**17 + 500))), 500)

    def test_entries_are_paid_refunded_and_cashed_out(self):
        with tempfile.TemporaryDirectory() as folder:
            cog = MagicMock(busy=set(), played={})
            cog.wallets = wallets = Wallets(Path(folder) / "e.db")
            table = Table(cog, MagicMock())
            for user in (1, 2):
                wallets.agree(1, user, RULES_VERSION)
                wallets.adjust(1, user, 500)
            self.assertIsNone(table.join(1))
            self.assertTrue(table.join(1))
            table.refund()
            self.assertEqual(wallets.wallet(1, 1)["balance"], 500)
            table.join(1)
            table.join(2)
            table.resolve("sea", {1: "Shrimp"})  # 2 didn't cook and keeps half
            self.assertEqual(wallets.wallet(1, 2)["balance"], 450)
            self.assertGreater(table.bowls[1], rules.ENTRY)
            table.leave(1)
            self.assertGreater(wallets.wallet(1, 1)["balance"], 500)
            self.assertFalse(cog.busy)
            self.assertTrue(table.join(1))  # cooldown

    def test_guest_book_records_once(self):
        with tempfile.TemporaryDirectory() as folder:
            wallets = Wallets(Path(folder) / "e.db")
            self.assertTrue(wallets.meet_guest(1, 1, "Flipsy"))
            self.assertFalse(wallets.meet_guest(1, 1, "Flipsy"))
