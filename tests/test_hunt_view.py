import asyncio
import unittest
from unittest.mock import MagicMock

import discord

from commands.economy.games import Hunt
from commands.economy.hunting import HuntView


class HuntViewTests(unittest.TestCase):
    def test_area_menu_sits_above_the_buttons(self):
        async def build():
            return HuntView(MagicMock(), MagicMock(), Hunt("slingshot"), econ_level=50)

        view = asyncio.run(build())
        menu_rows = [item.row for item in view.children if isinstance(item, discord.ui.Select)]
        button_rows = [item.row for item in view.children if isinstance(item, discord.ui.Button)]
        self.assertEqual(menu_rows, [0])
        self.assertEqual(min(button_rows), 1)
