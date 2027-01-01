import unittest
from types import SimpleNamespace

import discord

from core.box import box
from core.website import PAGES, add_footer, website_link, with_link


def ctx(name, guild=1, admin=True, **asked):
    author = SimpleNamespace(guild_permissions=SimpleNamespace(manage_guild=admin))
    known = {"message embed": SimpleNamespace(qualified_name="message embed")}
    return SimpleNamespace(command=SimpleNamespace(qualified_name=name), author=author, kwargs=asked,
                           guild=SimpleNamespace(id=guild) if guild else None,
                           bot=SimpleNamespace(get_command=known.get))


class WebsiteLinks(unittest.TestCase):
    def test_only_where_the_website_helps(self):
        self.assertIn("/dashboard/1/prefix", website_link(ctx("prefix")))
        self.assertIsNone(website_link(ctx("ban")))
        self.assertIsNone(website_link(ctx("message send")))

    def test_admin_pages_are_for_admins(self):
        self.assertIsNone(website_link(ctx("tag list", admin=False)))
        self.assertIsNone(website_link(ctx("profile", None)))

    def test_help_opens_what_was_asked_about(self):
        self.assertIn("/commands#message-embed", website_link(ctx("help", topic="message embed")))
        self.assertIn("/commands#fun>", website_link(ctx("help", topic="fun")))

    def test_every_command_named_exists(self):
        from commands.catalog import COMMANDS
        self.assertFalse([name for name in PAGES if not any(c == name or c.startswith(name + " ") for c in COMMANDS)])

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
