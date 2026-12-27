import unittest
from unittest.mock import MagicMock

from commands.economy import delivery_art, games, hunt_art, kitchen, kitchen_art
from commands.economy.item_info import animal_card, home_of


class ItemCardTests(unittest.TestCase):
    def test_every_animal_has_a_map_picture_and_honest_odds(self):
        ctx = MagicMock()
        ctx.clean_prefix = "!"
        ctx.author.display_name = "Sam"
        for _, area, _, pool in games.HUNT_AREAS:
            total = 0
            for animal in pool:
                self.assertEqual(home_of(animal)[1], area)
                embed = animal_card(ctx, {"trophies": {}}, animal)
                fields = {field.name: field.value for field in embed.fields}
                self.assertEqual(fields["Map"], area)
                self.assertIn("Sam owns", fields)
                self.assertNotIn("Trade it", fields)
                total += int(fields["Appears in"].split("%")[0])
                self.assertTrue(hunt_art.render_habitat(area, animal).read(4).endswith(b"PNG"))
            self.assertAlmostEqual(total, 100, delta=2)  # rounding only

    def test_every_kitchen_draws(self):
        for name in kitchen_art.SCENES:
            self.assertTrue(kitchen_art.render(name, "Epic").read(4).endswith(b"PNG"))

    def test_every_delivery_place_has_a_picture(self):
        for _, place, _ in kitchen.DELIVER_PLACES:
            self.assertIn(place, delivery_art.SCENES)
            self.assertTrue(delivery_art.render(place).read(4).endswith(b"PNG"))
