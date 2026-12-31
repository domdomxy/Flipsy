import unittest
from unittest.mock import AsyncMock, MagicMock

import discord

from core import web_posts
from core.web_sync import read_embed


def setup(author=1, embeds=()):
    old = MagicMock(content="hi", embeds=list(embeds), id=123456789012345678)
    old.author.id, old.flags.components_v2, old.edit = author, False, AsyncMock()
    channel = MagicMock(send=AsyncMock(), fetch_message=AsyncMock(return_value=old))
    guild = MagicMock(member_count=3)
    guild.name, guild.me.id = "Home", 1
    guild.get_channel.return_value = channel
    channel.permissions_for.return_value.mention_everyone = False
    guild.text_channels, guild.roles = [channel], []
    guild.get_member.return_value.guild = guild
    return guild, channel, old


class WebPosts(unittest.IsolatedAsyncioTestCase):
    async def post(self, author=1, **text):
        guild, channel, old = setup(author)
        problem = await web_posts.change(guild, {"channel": "5", "by": "9", **text}, read_embed)
        return problem, channel, old

    async def test_everyone_needs_the_permission(self):
        problem, channel, _ = await self.post(mode="text", content="@everyone hello")
        self.assertIsNone(problem)
        self.assertFalse(channel.send.call_args.kwargs["allowed_mentions"].everyone)
        guild, channel, _ = setup()
        channel.permissions_for.return_value.mention_everyone = True
        await web_posts.change(guild, {"channel": "5", "by": "9", "content": "@everyone"}, read_embed)
        self.assertTrue(channel.send.call_args.kwargs["allowed_mentions"].everyone)

    async def test_edits_to_an_embed(self):
        problem, channel, old = await self.post(mode="embed", content="Body", title="T",
                                                color="#112233", message="123456789012345678")
        self.assertIsNone(problem)
        self.assertEqual(old.edit.call_args.kwargs["embed"].title, "T")
        channel.send.assert_not_called()

    async def test_only_our_own_messages(self):
        problem, _, old = await self.post(author=2, content="x", message="123456789012345678")
        self.assertIn("only edit", problem)
        old.edit.assert_not_called()

    async def test_loading_finds_the_channel(self):
        guild, channel, _ = setup()
        guild.get_channel.return_value = None
        channel.id = 5
        found = await web_posts.load(guild, {"by": "9", "message": "123456789012345678"})
        self.assertEqual((found["channel"], found["content"]), ("5", "hi"))

    def test_draft_of_an_embed(self):
        embed = discord.Embed(title="T", description="D", color=0x112233).add_field(name="a", value="b")
        draft = web_posts.draft_of(MagicMock(content="above", embeds=[embed]))
        self.assertEqual((draft["content"], draft["options"]["above"], draft["options"]["color"]),
                         ("D", "above", "112233"))
