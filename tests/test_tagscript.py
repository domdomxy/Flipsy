import unittest
from unittest.mock import MagicMock

import discord

from commands.utility.tags import tag_body
from commands.welcome.greetings import render
from core.tagscript import Script


class TagScriptTests(unittest.TestCase):
    def test_new_blocks(self):
        run = lambda text: Script({"args": "a b c"}).run(text)
        self.assertEqual(run("{ord:22} {list(1):x,y} {cycle(3):x,y} {join(_):a b}"), "22nd y y a_b")
        self.assertEqual(run("{args(2)} {args(0)} {args(2+)} {m:round(7.8)+trunc(8.9)}"), "b c b c 16")
        self.assertEqual(run("{contains(b):a b} {index(b):a b} {break(1==1):only} tail"), "only")
        self.assertEqual(run("{=(x):hi}{=(k):x}{{k}}"), "hi")
        self.assertEqual(Script({"args": "delete"}, {}).run("{{args}}"), "{delete}")

    def test_variables_and_blocks_reach_every_part(self):
        sent = tag_body("{n}", "{=(n):Rules}{embed(color):#ff0000}Read", {
            "color": "000000", "thumbnail": "{nothing}", "footer": "{n}", "above": "{n}!"})
        embed = sent["embed"]
        self.assertEqual((embed.title, embed.footer.text, sent["content"]), ("Rules", "Rules", "Rules!"))
        self.assertEqual(embed.color.value, 0xff0000)
        self.assertIsNone(embed.thumbnail.url)

    def test_welcome_embed_with_plain_message(self):
        member = MagicMock()
        member.display_name, member.mention = "Sam", "<@1>"
        member.guild.name = "Home"
        sent = render({"mode": "embed", "content": "Hi {user}", "title": "{server}",
                       "options": {"above": "{user}"}}, member)
        self.assertIsInstance(sent["embed"], discord.Embed)
        self.assertEqual((sent["content"], sent["embed"].title), ("<@1>", "Home"))

    def test_time_blocks(self):
        run = lambda text: Script({}).run(text)
        self.assertEqual(run("{date:0} {timestamp(R):60}"), "<t:0:f> <t:60:R>")
        self.assertRegex(run("{timestamp(now)} {currenttime} {unix}"), r"^<t:\d+:f> \d+ \d+$")
        self.assertEqual(run("{=(date):mine}{date}"), "mine")
