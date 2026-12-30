import unittest
from types import SimpleNamespace

import discord

from core.website import PAGES, add_footer, website_link, with_link


def ctx(name, guild=1):
    return SimpleNamespace(command=SimpleNamespace(qualified_name=name),
                           guild=SimpleNamespace(id=guild) if guild else None)


class WebsiteLinks(unittest.TestCase):
    def test_only_covered_commands_get_a_link(self):
        self.assertIn("/dashboard/1/tags", website_link(ctx("tag create")))
        self.assertIsNone(website_link(ctx("tag list")))
        self.assertIsNone(website_link(ctx("ban")))

    def test_direct_messages(self):
        self.assertIsNone(website_link(ctx("rank", None)))
        self.assertIn("/commands", website_link(ctx("help", None)))

    def test_every_command_named_exists(self):
        from commands.catalog import COMMANDS
        self.assertFalse([name for name in PAGES if not any(c == name or c.startswith(name + " ") for c in COMMANDS)])

    def test_text_embed_and_box(self):
        self.assertEqual(with_link("L", ("Hi",), {})[0], ("Hi\n-# L",))
        original = discord.Embed(description="Hi")
        self.assertEqual(with_link("L", (), {"embed": original})[1]["embed"].description, "Hi\n\nL")
        self.assertEqual(original.description, "Hi")
        view = discord.ui.LayoutView()
        with_link("L", (), {"view": view})
        view.clear_items()
        add_footer(view)
        self.assertEqual(view.children[0].content, "-# L")
