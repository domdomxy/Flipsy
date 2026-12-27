import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock

from commands.utility.servers import server_invite


class InviteTests(unittest.TestCase):
    def test_public_link_first_then_a_limited_invite(self):
        guild = MagicMock()
        guild.vanity_url = "https://discord.gg/public"
        self.assertEqual(asyncio.run(server_invite(guild))[0], guild.vanity_url)

        guild.vanity_url = None
        channel = guild.system_channel
        channel.create_invite = AsyncMock(return_value=MagicMock(url="https://discord.gg/once"))
        self.assertEqual(asyncio.run(server_invite(guild))[0], "https://discord.gg/once")
        self.assertEqual(channel.create_invite.await_args.kwargs["max_uses"], 1)

    def test_no_permission(self):
        guild = MagicMock()
        guild.vanity_url = guild.system_channel = guild.rules_channel = None
        guild.text_channels = []
        self.assertIsNone(asyncio.run(server_invite(guild))[0])
