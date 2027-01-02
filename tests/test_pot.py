import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from commands.economy import pot_rules as rules
from commands.economy.pot import Phase, Table
from commands.economy.rules import RULES_VERSION
from commands.economy.store import EconomyError, Wallets


class PotTests(unittest.TestCase):
    def test_every_course_offers_exactly_one_right_ingredient(self):
        for key, (_, fitting) in rules.CRAVINGS.items():
            for _ in range(50):
                self.assertEqual(sum(name in fitting for name in rules.choices(key)), 1)
        self.assertEqual(len(rules.VALUES), rules.COURSES + 1)
        self.assertFalse(rules.boils(0))

    def test_any_number_of_cooks_fits_in_the_box(self):
        self.assertLess(len(rules.names(range(10**17, 10**17 + 500))), 500)

    def test_entries_are_paid_refunded_and_cashed_out(self):
        with tempfile.TemporaryDirectory() as folder:
            cog = MagicMock(busy=set(), played={})
            cog.wallets = wallets = Wallets(Path(folder) / "e.db")
            table = Table(cog, MagicMock())
            for user in (1, 2):
                wallets.agree(1, user, RULES_VERSION)
                wallets.adjust(1, user, 20000)
            self.assertIsNone(table.join(1))
            self.assertIsNone(table.join(1))  # the same entry again costs nothing
            self.assertEqual(wallets.wallet(1, 1)["balance"], 20000 - rules.ENTRY)
            table.refund()
            self.assertEqual(wallets.wallet(1, 1)["balance"], 20000)
            table.join(1)
            table.join(2)
            table.resolve("sea", {1: "Shrimp"})  # 2 didn't cook and loses a heart
            self.assertEqual(table.value(1), rules.VALUES[1] - rules.VALUES[0] + rules.QUICK_BONUS)
            table.resolve("sea", {1: "Shrimp"})  # and is out on the second miss
            self.assertNotIn(2, table.bowls)
            self.assertEqual(wallets.wallet(1, 2)["balance"], 20000 - rules.ENTRY)
            worth = table.value(1)
            table.serve(1)
            self.assertEqual(table.pay_out(), {1: 2 * rules.ENTRY})
            table.refund()  # nothing is returned after the payout
            self.assertEqual(wallets.wallet(1, 1)["balance"], 20000 + rules.ENTRY + worth)
            self.assertEqual(wallets.wallet(1, 2)["balance"], 20000 - rules.ENTRY)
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
                wallets.adjust(1, user, 20000)
                table.ctx.guild.id = 1
                table.join(user)
            table.post, table.close = AsyncMock(), AsyncMock()
            with patch.object(Phase, "wait_for", AsyncMock()), patch.object(table, "resolve", wraps=table.resolve) as scored:
                await table.cook("sea")
            scored.assert_called_once()
            self.assertEqual(table.misses, {1: 1, 2: 1})

class PotHandTests(unittest.IsolatedAsyncioTestCase):
    def test_every_cook_gets_a_different_hand_with_one_right_answer(self):
        for key, (_, fitting) in rules.CRAVINGS.items():
            hands = rules.deal(key, range(8))
            self.assertEqual(len({frozenset(hand) for hand in hands.values()}), 8)
            for hand in hands.values():
                self.assertEqual(sum(name in fitting for name in hand), 1)
            self.assertEqual(len({name for hand in hands.values() for name in hand if name in fitting}), 4)

    async def test_hands_are_sent_privately_and_a_pick_counts_once(self):
        with tempfile.TemporaryDirectory() as folder:
            cog = MagicMock(busy=set(), played={})
            cog.wallets = wallets = Wallets(Path(folder) / "e.db")
            table = Table(cog, MagicMock())
            table.ctx.guild.id = 1
            table.post, table.refresh = AsyncMock(), AsyncMock()
            sent = {}
            for user in (1, 2):
                wallets.agree(1, user, RULES_VERSION)
                wallets.adjust(1, user, 20000)
                table.join(user)
                tap = MagicMock()
                async def send(user=user, **options):
                    sent[user] = options
                    return AsyncMock()

                tap.followup.send = send
                table.taps[user] = tap

            async def play(view, seconds):
                await asyncio.sleep(0.01)  # let the private sends go out
                for user, options in sent.items():
                    self.assertTrue(options["ephemeral"])
                    button = next(item for item in options["view"].walk_children() if hasattr(item, "callback")
                                  and getattr(item, "label", None))
                    press = MagicMock()
                    press.user.id = user
                    press.response.edit_message = AsyncMock()
                    press.response.send_message = AsyncMock()
                    await button.callback(press)
                    if user == 1:
                        await button.callback(press)  # a second tap changes nothing
                        press.response.send_message.assert_awaited()
                self.assertTrue(view.done.is_set())

            with patch.object(Phase, "wait_for", play), patch.object(table, "resolve") as resolve:
                await table.cook("sea")
            self.assertEqual(set(sent), {1, 2})
            self.assertEqual(set(resolve.call_args.args[1]), {1, 2})

    def test_winners(self):
        table = Table(MagicMock(), MagicMock())
        self.assertEqual(table.winners(), [])
        table.scores = {1: (0, 200), 2: (0, 230)}  # everyone boiled over
        self.assertEqual(table.winners(), [2])
        table.scores[3] = (120, 120)               # serving beats any lost bowl
        self.assertEqual(table.winners(), [3])
        table.scores[4] = (120, 120)
        self.assertEqual(table.winners(), [3, 4])

    def test_entries_change_split_and_are_never_paid_twice(self):
        with tempfile.TemporaryDirectory() as folder:
            wallets = Wallets(Path(folder) / "e.db")
            cog = MagicMock(busy=set(), played={})
            cog.wallets = wallets
            table = Table(cog, MagicMock())
            table.ctx.guild.id = 1
            for user in (1, 2, 3):
                wallets.agree(1, user, RULES_VERSION)
                wallets.adjust(1, user, 20000)
            self.assertTrue(table.join(1, rules.MIN_ENTRY - 1))
            self.assertTrue(table.join(1, rules.MAX_ENTRY + 1))
            for user, amount in ((1, 2500), (1, 3001), (2, 2500), (3, 2500)):
                self.assertIsNone(table.join(user, amount))
            self.assertEqual(wallets.wallet(1, 1)["balance"], 20000 - 3001)
            table.scores = {1: (40, 40), 2: (40, 40)}
            table.risks = {3: 2}  # 20% on top of 2,500
            self.assertEqual(table.pay_out(), {1: 4251, 2: 4250})
            table.refund()
            wallets.refund_held()
            self.assertEqual(sum(wallets.wallet(1, user)["balance"] for user in (1, 2, 3)), 60500)

    def test_the_host_sets_the_entry_range(self):
        with tempfile.TemporaryDirectory() as folder:
            cog = MagicMock(busy=set(), played={})
            cog.wallets = wallets = Wallets(Path(folder) / "e.db")
            wallets.agree(1, 1, RULES_VERSION)
            wallets.adjust(1, 1, 20000)
            table = Table(cog, MagicMock(), 3000, 6000)
            table.ctx.guild.id = 1
            self.assertTrue(table.join(1, 2999))
            self.assertTrue(table.join(1, 6001))
            self.assertIsNone(table.join(1))
            self.assertEqual(table.entries, {1: 3000})

    def test_a_change_you_cannot_afford_keeps_the_old_entry(self):
        with tempfile.TemporaryDirectory() as folder:
            wallets = Wallets(Path(folder) / "e.db")
            wallets.adjust(1, 1, 100)
            wallets.stake(1, 1, 100)
            with self.assertRaises(EconomyError):
                wallets.stake(1, 1, 500)
            wallets.refund_held()
            self.assertEqual(wallets.wallet(1, 1)["balance"], 100)


class PotGameTests(unittest.IsolatedAsyncioTestCase):
    async def test_whole_games_settle_every_entry(self):
        """Play full games with everyone answering right and staying, with and without a boil-over."""
        for boiled in (False, True):
            with tempfile.TemporaryDirectory() as folder:
                cog = MagicMock(busy=set(), played={})
                cog.wallets = wallets = Wallets(Path(folder) / "e.db")
                table = Table(cog, MagicMock())
                table.ctx.guild.id = 1
                for user in (1, 2):
                    wallets.agree(1, user, RULES_VERSION)
                    wallets.adjust(1, user, 20000)
                    table.join(user)
                table.lobby, table.post = AsyncMock(return_value=True), AsyncMock()

                async def cook(key):
                    table.resolve(key, {user: next(iter(rules.CRAVINGS[key][1])) for user in table.bowls})

                table.cook, table.decide = cook, AsyncMock()
                with patch.object(rules, "boils", return_value=boiled), patch("asyncio.sleep", AsyncMock()):
                    await table.play()
                self.assertFalse(cog.busy)
                balances = [wallets.wallet(1, user)["balance"] for user in (1, 2)]
                self.assertEqual(sum(balances), 40000) if boiled else self.assertGreater(sum(balances), 40000)
                self.assertEqual(table.multiplier(1), 1 if boiled else rules.MULTIPLIERS[-1])
                if not boiled:  # both risked it four times: half of each entry on top
                    self.assertGreaterEqual(sum(balances), 40000 + rules.ENTRY)
                table.post.assert_called()
