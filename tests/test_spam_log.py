import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock

from commands.moderation.antispam import AntiSpam


class SpamLogTests(unittest.TestCase):
    def send(self, seconds):
        channels = {1: MagicMock(send=AsyncMock()), 2: MagicMock(send=AsyncMock()),
                    3: MagicMock(send=AsyncMock())}
        modlog = MagicMock()
        modlog.store.disabled_logs.return_value = set()
        modlog.store.log_targets.return_value = {1: "private", 2: "public", 3: "all"}
        bot, message, member = MagicMock(), MagicMock(), MagicMock(id=42)
        bot.get_cog.return_value = modlog
        message.guild.get_channel.side_effect = channels.get
        message.channel.mention = "<#9>"
        member.display_avatar.url = "https://example.com/a.png"
        cog = AntiSpam.__new__(AntiSpam)
        cog.bot = bot
        asyncio.run(cog.log(message, member, "Repeating the same message", 5, seconds))
        return channels

    def test_each_channel_gets_one_entry_and_only_public_tags(self):
        channels = self.send(300)
        for channel in channels.values():
            channel.send.assert_awaited_once()
        self.assertEqual(channels[2].send.await_args.kwargs["content"], "<@42>")
        self.assertNotIn("content", channels[1].send.await_args.kwargs)
        public = channels[2].send.await_args.kwargs["embed"]
        self.assertEqual(public.author.name, "Member timed out")
        self.assertNotIn("<#9>", public.description)

    def test_nothing_public_when_the_timeout_failed(self):
        self.send(None)[2].send.assert_not_awaited()
