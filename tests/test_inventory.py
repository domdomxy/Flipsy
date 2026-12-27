import unittest

from commands.economy.inventory import items


class InventoryTests(unittest.TestCase):
    def test_cosmetics_are_grouped_and_the_equipped_one_is_ticked(self):
        wallet = {"backgrounds": ["default", "sunset"], "background": "sunset",
                  "boards": ["default"], "board": "default", "frames": ["none", "crown"], "frame": "crown"}
        groups = dict(items(wallet, "looks"))
        self.assertEqual(list(groups), ["Backgrounds", "Leaderboard", "Frames"])
        for text in groups.values():
            self.assertEqual(text.count("\u2705"), 1)
        self.assertIn("`b2` \U0001F307 \u2705 Sunset Glow", groups["Backgrounds"])
