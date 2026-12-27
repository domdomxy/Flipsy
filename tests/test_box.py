import unittest

import discord

from core.box import container


def texts(box):
    """The text beside the picture, and the text under it."""
    section = next(item for item in box.children if isinstance(item, discord.ui.Section))
    below = [item.content for item in box.children if isinstance(item, discord.ui.TextDisplay)]
    return section.children[0].content, "".join(below)


class BoxTests(unittest.TestCase):
    def test_short_fields_sit_beside_the_picture(self):
        embed = discord.Embed(title="Overview")
        embed.set_thumbnail(url="https://example.com/a.png")
        for name, value in (("Balance", "10"), ("Rank", "#1"), ("Streak", "2 days"), ("Level", "6\n1 XP")):
            embed.add_field(name=name, value=value)
        beside, below = texts(container(embed))
        self.assertIn("Streak", beside)
        self.assertNotIn("Level", beside)
        self.assertIn("Level", below)
        self.assertNotIn("Balance", below)

    def test_the_picture_heads_the_box_above_the_buttons(self):
        embed = discord.Embed(title="Overview")
        embed.set_thumbnail(url="https://example.com/a.png")
        box = container(embed, top=[[discord.ui.Button(label="Tab")]])
        self.assertIsInstance(box.children[0], discord.ui.Section)
        self.assertIsInstance(box.children[2], discord.ui.ActionRow)
