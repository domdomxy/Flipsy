import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from commands.moderation import channels


class SlowmodeBypassTests(unittest.IsolatedAsyncioTestCase):
    async def change(self, current, allow):
        channel = MagicMock(set_permissions=AsyncMock())
        channel.overwrites_for.return_value = current
        channel.permissions_for.return_value = discord.Permissions.all()
        role = MagicMock(permissions=discord.Permissions.none())
        with patch.object(channels, "announce", AsyncMock()), patch.object(channels, "reply", AsyncMock()):
            await channels.Channels(MagicMock()).role_bypass(MagicMock(), channel, role, allow)
        return channel.set_permissions

    async def test_adding_a_bypass_keeps_the_other_permissions(self):
        edit = await self.change(discord.PermissionOverwrite(send_messages=True), True)
        saved = edit.await_args.kwargs["overwrite"]
        self.assertTrue(saved.bypass_slowmode)
        self.assertTrue(saved.send_messages)

    async def test_removing_the_only_permission_drops_the_overwrite(self):
        edit = await self.change(discord.PermissionOverwrite(bypass_slowmode=True), False)
        self.assertIsNone(edit.await_args.kwargs["overwrite"])

    async def test_nothing_is_edited_twice(self):
        edit = await self.change(discord.PermissionOverwrite(bypass_slowmode=True), True)
        edit.assert_not_awaited()
