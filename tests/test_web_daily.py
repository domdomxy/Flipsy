import unittest
from unittest.mock import MagicMock, patch

from core import web_cosmetics


class WebsiteDaily(unittest.TestCase):
    def test_claiming_on_the_website_counts_for_tasks(self):
        tasks, guild, bot = MagicMock(), MagicMock(), MagicMock()
        bot.blacklist.blocks.return_value = False
        bot.get_cog.side_effect = {"Tasks": tasks}.get
        with patch.object(web_cosmetics, "Wallets") as wallets:
            wallets.return_value.daily.return_value = (100, 1, 100)
            web_cosmetics.claim_daily(bot, guild, 5)
        tasks.record.assert_called_once_with(5, "daily")
