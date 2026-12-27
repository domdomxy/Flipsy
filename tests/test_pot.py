import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from commands.economy import pot_rules as rules
from commands.economy.pot import Phase, Table
from commands.economy.rules import RULES_VERSION
from commands.economy.store import Wallets


class PotTests(unittest.TestCase):
    def test_every_round_offers_exactly_one_right_ingredient(self):
        for key, (_, fitting) in rules.CRAVINGS.items():
            for _ in range(50):
                self.assertEqual(sum(name in fitting for name in rules.choices(key)), 1)
        self.assertEqual(rules.judge("sea", {1: "Shrimp", 2: "Honey"}), ({1}, True))
        self.assertFalse(rules.judge("sea", {1: "Honey", 2: "Chili", 3: "Squid"})[1])

    def test_any_number_of_cooks_fits_in_the_box(self):
        self.assertEqual(rules.needed(100), 50)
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


class PotRoundTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_round_is_scored_once(self):
        with tempfile.TemporaryDirectory() as folder:
            cog = MagicMock(busy=set(), played={})
            cog.wallets = wallets = Wallets(Path(folder) / "e.db")
            table = Table(cog, MagicMock())
            for user in (1, 2):
                wallets.agree(1, user, RULES_VERSION)
                wallets.adjust(1, user, 500)
                table.ctx.guild.id = 1
                table.join(user)
            table.post, table.close = AsyncMock(), AsyncMock()
            with patch.object(Phase, "wait_for", AsyncMock()), patch.object(table, "resolve", wraps=table.resolve) as scored:
                await table.cook("sea")
            scored.assert_called_once()
            self.assertEqual(table.bad, 1)
