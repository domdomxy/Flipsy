import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from core import report_log, web_reports
from core.web_sync import WebSync


class ReportFlowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        database = patch.object(web_reports, "BLACKLIST_DATABASE", Path(folder.name) / "r.db")
        database.start()
        self.addCleanup(database.stop)
        web_reports.run("INSERT INTO reports (id, kind, target, reporter, reason, server, created) "
                        "VALUES ('R-1', 'user', '2', '3', 'spamming', '', 0)")
        self.bot = MagicMock()
        self.bot.prefixes._remote = AsyncMock()
        self.bot.blacklist.entries = {}

    async def cancel(self, by):
        with patch.object(report_log, "delete", AsyncMock()):
            await WebSync(self.bot).apply({"type": "report_cancel", "guild": "0", "data": {"id": "R-1", "by": by}})
        return self.bot.prefixes._remote.await_args_list

    async def test_the_reporter_can_cancel_an_open_report(self):
        calls = await self.cancel("3")
        self.assertIsNone(report_log.details("R-1"))
        self.assertIn("cancelled", next(c.args[2] for c in calls if c.args[1] == "reportnotice:3"))

    async def test_a_report_in_review_stays(self):
        web_reports.run("UPDATE reports SET status = 'review'")
        await self.cancel("3")
        self.assertIsNotNone(report_log.details("R-1"))

    async def test_the_reporter_gets_a_dm_with_the_report_link(self):
        web_reports.run("UPDATE reports SET status = 'review'")
        user = MagicMock(send=AsyncMock())
        self.bot.get_user.return_value = user
        await report_log.notify(self.bot, "R-1")
        self.bot.get_user.assert_called_with(3)
        self.assertTrue(user.send.await_args.kwargs["embed"].url.endswith("/dashboard/report/R-1"))
