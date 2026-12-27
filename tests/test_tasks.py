import tempfile
import unittest
from pathlib import Path

from commands.economy.task_store import POOL, TaskStore


class TaskTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tasks = TaskStore(Path(folder.name) / "economy.db")

    def test_claim_once(self):
        for action in POOL:
            self.tasks.record(1, action, 100)
        self.assertEqual(self.tasks.claim_all(1)[2], 11)
        self.assertEqual(self.tasks.claim_all(1), (0, 0, 0))

    def test_reroll_only_the_picked_task_once(self):
        before = [item["action"] for item in self.tasks.snapshot(1, "daily")]
        for action in set(POOL) - set(before):
            self.tasks.record(1, action, 100)
        self.assertTrue(self.tasks.reroll(1, "daily", 1))
        after = self.tasks.snapshot(1, "daily")
        self.assertEqual([after[0]["action"], after[2]["action"]], [before[0], before[2]])
        self.assertNotEqual(after[1]["action"], before[1])
        self.assertEqual(after[1]["progress"], 0)  # old progress doesn't count
        self.assertIsNone(self.tasks.reroll(1, "daily", 1))
        self.assertTrue(self.tasks.reroll(1, "daily", 0))


if __name__ == "__main__":
    unittest.main()
