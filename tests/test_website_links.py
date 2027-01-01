import unittest
from types import SimpleNamespace

import discord

from core.box import box
from core.website import add_footer, website_link, with_link


def ctx(name, guild=1, admin=True, **asked):
    author = SimpleNamespace(guild_permissions=SimpleNamespace(manage_guild=admin))
    known = {"message embed": SimpleNamespace(qualified_name="message embed")}
    return SimpleNamespace(command=SimpleNamespace(qualified_name=name), author=author, kwargs=asked,
                           guild=SimpleNamespace(id=guild) if guild else None,
                           bot=SimpleNamespace(get_command=known.get))


class WebsiteLinks(unittest.TestCase):
    def test_only_help_for_a_command_has_a_link(self):
        self.assertIn("/commands#message-embed", website_link(ctx("help", topic="message embed")))
        for name, asked in (("help", {}), ("help", {"topic": "fun"}), ("remind", {}), ("profile", {}), ("prefix", {})):
            self.assertIsNone(website_link(ctx(name, **asked)))

    def test_link_sits_near_the_top(self):
        short = discord.Embed(description="Hi")
        self.assertEqual(with_link("L", (), {"embed": short})[1]["embed"].description, "Hi\nL")
        self.assertEqual(short.description, "Hi")
        listing = discord.Embed(description="a\nb")
        self.assertEqual(with_link("L", (), {"embed": listing})[1]["embed"].description, "L\na\nb")
        view = box(discord.Embed(title="T", description="D").add_field(name="n", value="v"))
        with_link("L", (), {"view": view})
        add_footer(view)
        self.assertEqual(view.children[0].children[0].content, "### T\nD\nL")
