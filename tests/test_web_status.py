import datetime
import unittest
from unittest.mock import MagicMock

from core.web_status import Status


def bot(latency=0.042):
    return MagicMock(latency=latency, guilds=[MagicMock(member_count=10), MagicMock(member_count=None)],
                     commands=[MagicMock(hidden=False), MagicMock(hidden=True)], voice_clients=[],
                     launch_time=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc))


class StatusTests(unittest.TestCase):
    def test_reports_real_numbers(self):
        status = Status().read(bot())
        self.assertEqual((status["ping"], status["servers"], status["members"], status["commands"]), (42, 2, 10, 1))

    def test_no_ping_before_discord_answers(self):
        status = Status().read(bot(float("nan")))
        self.assertIsNone(status["ping"])
        self.assertEqual(status["pings"], [])

    def test_waits_between_heartbeats(self):
        status = Status()
        self.assertTrue(status.due())
        self.assertFalse(status.due())
