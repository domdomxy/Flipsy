import unittest
from datetime import datetime

from commands.economy.kitchen import daily_ready, daily_reward


def at(day, hour, minute=0):
    return datetime(2026, 3, day, hour, minute).timestamp()


class DailyTests(unittest.TestCase):
    def test_resets_at_midnight(self):
        self.assertEqual(daily_ready(0), 0)
        self.assertEqual(daily_ready(at(10, 23, 59)), at(11, 0))
        self.assertEqual(daily_ready(at(10, 0, 1)), at(11, 0))

    def test_streak_counts_calendar_days(self):
        self.assertEqual(daily_reward(at(10, 0, 1), 3, at(11, 23, 59))[0], 4)
        self.assertEqual(daily_reward(at(10, 23, 59), 3, at(12, 0, 1))[0], 1)
