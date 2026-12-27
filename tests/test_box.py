import unittest

import discord

from core.box import container


class BoxTests(unittest.TestCase):
    def test_no_avatar_takes_up_the_corner(self):
        embed = discord.Embed(title="Overview")
        embed.set_thumbnail(url="https://example.com/a.png")
        embed.add_field(name="Balance", value="10")
        box = container(embed, top=[[discord.ui.Button(label="Tab")]])
        self.assertFalse([item for item in box.children if isinstance(item, discord.ui.Section)])
        self.assertIsInstance(box.children[0], discord.ui.ActionRow)
