import tempfile
import unittest
from pathlib import Path

from core import userzones


class UserZoneTests(unittest.TestCase):
    def test_saved_checked_and_forgotten(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "z.db"
            userzones.save(1, "Nowhere/City", path=path)
            self.assertIsNone(userzones.get(1, path=path))
            userzones.save(1, "Africa/Tunis", path=path)
            self.assertEqual(userzones.get(1, path=path), "Africa/Tunis")
            userzones.forget(1, path=path)
            userzones.save(1, "Africa/Tunis", path=path)
            self.assertIsNone(userzones.get(1, path=path))
