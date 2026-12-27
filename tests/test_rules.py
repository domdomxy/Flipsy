import unittest
from unittest.mock import MagicMock

from commands.economy.rules import rules_embed


class RulesEmbedTests(unittest.TestCase):
    def test_guide_fits_discord_limits(self):
        bot, guild = MagicMock(), MagicMock()
        bot.prefixes.get.return_value = "!!!!!"
        bot.user.display_name = guild.me.display_name = "Flipsy"
        guild.name = "x" * 100
        guild.me.display_avatar.url = "https://example.com/a.png"
        embed = rules_embed(bot, guild)
        self.assertLess(len(embed), 6000)
        for field in embed.fields:
            self.assertLessEqual(len(field.value), 1024)
        self.assertIn("!!!!!daily", embed.fields[0].value)
