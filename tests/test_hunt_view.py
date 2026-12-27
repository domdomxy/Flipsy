import asyncio
import unittest
from unittest.mock import MagicMock

import discord

from commands.economy.games import Hunt
from commands.economy.hunting import HuntView


class HuntViewTests(unittest.TestCase):
    def test_area_menu_sits_above_the_buttons(self):
        async def build():
            ctx = MagicMock()
            ctx.author.display_name = "Domdom"
            view = HuntView(MagicMock(), ctx, Hunt("slingshot"), econ_level=50)
            view.draw()
            return view

        kinds = [type(item) for item in asyncio.run(build()).walk_children()
                 if isinstance(item, (discord.ui.Select, discord.ui.Button))]
        self.assertEqual(kinds, [discord.ui.Select] + [discord.ui.Button] * 9)
