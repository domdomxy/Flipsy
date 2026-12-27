import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock

from commands.general.status import FEATURES, StatusView, format_duration_short


def make_bot():
    cogs = {name: MagicMock() for name in ("AntiSpam", "Raid", "VoiceRooms", "Levels", "ModLog", "Tickets")}
    cogs["AntiSpam"].store.settings.return_value = {
        "enabled": False, "messages": 5, "seconds": 5, "timeout": 300}
    cogs["Raid"].store.min_age.return_value = None
    cogs["VoiceRooms"].store.hub.return_value = None
    cogs["Levels"].store.is_enabled.return_value = True
    cogs["ModLog"].store.log_targets.return_value = {}
    cogs["Tickets"].store.settings.return_value = None
    bot = MagicMock()
    bot.get_cog.side_effect = cogs.get
    return bot, cogs


class StatusTests(unittest.TestCase):
    def test_every_screen_builds_and_settings_are_checked(self):
        async def run():
            bot, cogs = make_bot()
            guild = MagicMock()
            guild.get_channel.return_value = None
            view = StatusView(bot, guild, 1)
            for name, _, _ in FEATURES.values():
                self.assertIn(f"**{name}**", view.embed().description)
            for key in FEATURES:
                view.selected = key
                view.refresh()
                view.embed()
                self.assertLessEqual(len(view.to_components()), 5)
            self.assertTrue(view.save_settings("antispam", {"messages": "99", "seconds": "5", "timeout": "5m"}))
            self.assertIsNone(view.save_settings("antispam", {"messages": "6", "seconds": "5", "timeout": "5m"}))
            cogs["AntiSpam"].store.update.assert_called_once()
        asyncio.run(run())

    def test_admin_features_refuse_other_staff(self):
        async def run():
            bot, cogs = make_bot()
            view = StatusView(bot, MagicMock(), 1)
            view.selected = "levels"
            interaction = MagicMock()
            interaction.response.send_message = AsyncMock()
            interaction.user.guild_permissions.administrator = False
            await view.turn_off(interaction)
            cogs["Levels"].store.set_enabled.assert_not_called()
        asyncio.run(run())

    def test_form_defaults_can_be_typed_back(self):
        self.assertEqual([format_duration_short(n) for n in (300, 604800, 45)], ["5m", "7d", "45s"])
