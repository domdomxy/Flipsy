import unittest
from unittest.mock import MagicMock

from commands.economy.economy import balance_embed


class BalanceEmbedTests(unittest.TestCase):
    def test_shows_coins_and_when_daily_is_ready(self):
        member = MagicMock()
        member.display_name = "Tester"
        member.display_avatar.url = "https://example.com/a.png"
        wallet = {"balance": 12500, "streak": 1, "daily_at": 0}
        embed = balance_embed(member, wallet, None, "!", 10**9)
        self.assertIn("12,500", embed.description)
        self.assertEqual([f.value for f in embed.fields], ["Unranked", "1 day", "Ready now"])
        wallet["daily_at"] = 10**9
        self.assertTrue(balance_embed(member, wallet, 3, "!", 10**9).fields[2].value.startswith("<t:"))
