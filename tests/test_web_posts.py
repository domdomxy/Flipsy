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
    sync = MagicMock(not_found=discord.NotFound)
    sync.bot.prefixes._remote = AsyncMock()
    return sync, guild, channel, old


class WebPosts(unittest.IsolatedAsyncioTestCase):
    async def run_change(self, kind="post_send", author=1, **text):
        sync, guild, channel, old = setup(author)
        problem = await web_posts.change(sync, guild, kind, {"channel": "5", "by": "9", **text}, read_embed)
        return problem, channel, old, sync

    async def test_sends_plain_text_without_pings(self):
        problem, channel, _, _ = await self.run_change(mode="text", content="@everyone hello")
        self.assertIsNone(problem)
        sent = channel.send.call_args.kwargs
        self.assertEqual(sent["content"], "@everyone hello")
        self.assertFalse(sent["allowed_mentions"].everyone)

    async def test_edits_to_an_embed(self):
        problem, channel, old, _ = await self.run_change(mode="embed", content="Body", title="T",
                                                         color="#112233", message="123456789012345678")
        self.assertIsNone(problem)
        self.assertEqual(old.edit.call_args.kwargs["embed"].title, "T")
        self.assertIsNone(old.edit.call_args.kwargs["content"])
        channel.send.assert_not_called()

    async def test_only_our_own_messages(self):
        problem, _, old, _ = await self.run_change(author=2, content="x", message="123456789012345678")
        self.assertIn("only edit", problem)
        old.edit.assert_not_called()

    async def test_loading_publishes_a_draft(self):
        problem, _, _, sync = await self.run_change("post_load", message="123456789012345678")
        self.assertIsNone(problem)
        self.assertEqual(sync.bot.prefixes._remote.call_args.args[0], "SET")

    def test_draft_of_an_embed(self):
        embed = discord.Embed(title="T", description="D", color=0x112233).add_field(name="a", value="b")
        draft = web_posts.draft_of(MagicMock(content="above", embeds=[embed]))
        self.assertEqual((draft["content"], draft["options"]["above"], draft["options"]["color"]),
                         ("D", "above", "112233"))
