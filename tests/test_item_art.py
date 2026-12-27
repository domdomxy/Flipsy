import asyncio
import unittest
from unittest.mock import MagicMock

from commands.economy import games, item_art, kitchen


class ItemArtTests(unittest.TestCase):
    def test_every_weapon_and_tool_has_a_drawing(self):
        for category, keys in (("weapons", games.WEAPONS), ("kitchen", kitchen.UPGRADES)):
            for key in keys:
                data = asyncio.run(item_art.picture(category, key, MagicMock(), MagicMock(), {}))
                self.assertTrue(data.read(4).endswith(b"PNG"), key)
