import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from core import web_owner, web_reports
from core.blacklist import Blacklist
from core.web_sync import WebSync


class WebBlacklistTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "b.db"
        self.bot = MagicMock()
        self.bot.prefixes._remote = AsyncMock()
        self.bot.blacklist = Blacklist(self.path)

    def test_date_and_author_survive_an_edit_and_a_restart(self):
        self.bot.blacklist.add(5, "user", "spam", "a", by=7)
        first = self.bot.blacklist.added[5]
        self.bot.blacklist.add(5, "user", "more spam", "a", by=8)
        self.assertEqual(Blacklist(self.path).added[5], first)
        self.assertEqual(first[1], "7")

    async def lift(self, by):
        with patch.object(web_reports, "moderators", MagicMock(return_value=["4"])), \
             patch.object(web_owner, "owner_ids", AsyncMock(return_value=["1"])), \
             patch.object(web_owner, "notify_unblocked", AsyncMock(return_value=True)), \
             patch.object(web_owner, "log_unblocked", AsyncMock()):
            await WebSync(self.bot).apply({"type": "blacklist", "data": {
                "by": by, "kind": "user", "do": "remove", "target": "123456789012345678", "reason": "appeal"}})
        return 123456789012345678 in self.bot.blacklist.entries

    async def test_only_staff_can_lift_a_blacklist(self):
        self.bot.blacklist.add(123456789012345678, "user", "spam")
        self.assertTrue(await self.lift("9"))
        self.assertFalse(await self.lift("4"))
