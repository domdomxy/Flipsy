import random
import unittest

from commands.economy.games import CLEAN_BONUS, LOWEST_BONUS, Hunt


def finished(moves, fired):
    hunt = Hunt("rifle", random.Random(1))
    hunt.moves, hunt.fired, hunt.state = moves, fired, "hit"
    return hunt


class HuntPayTests(unittest.TestCase):
    def test_moves_and_shots_change_the_reward(self):
        self.assertEqual(finished(3, 1).bonus, CLEAN_BONUS)
        self.assertEqual(finished(5, 1).bonus, 1.15)
        self.assertEqual(finished(3, 3).bonus, 0.85)
        self.assertEqual(finished(12, 4).bonus, LOWEST_BONUS)
        self.assertGreater(finished(1, 1).pay, finished(8, 2).pay)

    def test_playing_counts_both(self):
        hunt = Hunt("rifle", random.Random(2))
        hunt.accuracy = 0
        hunt.move(1, 0)
        hunt.shoot()
        self.assertEqual((hunt.moves, hunt.fired, hunt.pay), (1, 1, 0))
