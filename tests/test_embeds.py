import unittest
from unittest.mock import MagicMock

from commands.tickets.footer import apply_footer
from core.ui import build_embed


class EmbedTests(unittest.TestCase):
    def test_embeds_carry_no_extra_chrome(self):
        embed = build_embed(MagicMock(), MagicMock(), "Title", "Text")
        self.assertEqual((embed.author.name, embed.footer.text, embed.timestamp), (None, None, None))

    def test_a_ticket_footer_icon_still_shows_without_text(self):
        embed = build_embed(MagicMock(), None, "Title", "Text")
        apply_footer(embed, {"footer_icon": "https://example.com/a.png"})
        self.assertTrue(embed.footer.text)
