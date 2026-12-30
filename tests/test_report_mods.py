import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from core import report_log, web_owner, web_reports


class ModeratorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patcher in (patch.object(web_reports, "BLACKLIST_DATABASE", Path(folder.name) / "r.db"),
                        patch.object(web_owner, "owner_ids", AsyncMock(return_value=["1"]))):
            patcher.start()
            self.addCleanup(patcher.stop)
        web_reports.run("INSERT INTO reports (id, kind, target, target_name, reporter, reporter_name, reason, "
                        "server, created) VALUES ('R-1', 'user', '2', 'a', '3', 'b', 'spamming', '', 0)")
        role = MagicMock(members=[MagicMock(id=number, bot=False) for number in (2, 3, 4)])
        guild = MagicMock()
        guild.get_role.return_value = role
        self.bot = MagicMock(guilds=[guild])
        self.bot.blacklist.entries = {}

    async def decide(self, by, action="dismiss"):
        return await web_reports.handle(self.bot, by, {"id": "R-1", "do": action, "note": "checked",
                                                  "targetNote": "you spammed"})

    def status(self):
        return report_log.details("R-1")["status"]

    async def test_a_moderator_decides_and_is_named_in_the_log(self):
        self.assertEqual(await self.decide(4), "Report dismissed.")
        self.bot.get_user.return_value = "sam"
        fields = {f.name: f.value for f in report_log.mods_embed(self.bot, "R-1", report_log.details("R-1")).fields}
        self.assertEqual(fields["Decided by"], "<@4>\nsam")

    async def test_people_in_the_report_cannot_decide_it(self):
        for by in (2, 3):
            await self.decide(by)
        self.assertEqual(self.status(), "open")

    async def test_others_cannot_decide(self):
        await self.decide(9)
        self.assertEqual(self.status(), "open")

    async def test_only_the_owner_blacklists_a_moderator(self):
        self.assertEqual(await self.decide(4, "blacklist"), "Only the bot owner can blacklist a moderator.")

    async def test_a_moderator_can_blacklist_from_a_report(self):
        self.bot.guilds[0].get_role.return_value.members = [MagicMock(id=4, bot=False)]
        with patch.object(web_owner, "change_blacklist", AsyncMock(return_value="done")) as change:
            await self.decide(4, "blacklist")
        self.assertTrue(change.await_args.kwargs["allowed"])
        self.assertEqual(change.await_args.args[2]["reason"], "you spammed (R-1)")

    async def test_blacklisting_needs_a_reason_for_the_target(self):
        answer = await web_reports.handle(self.bot, 1, {"id": "R-1", "do": "blacklist", "note": "checked"})
        self.assertEqual(answer, "Give a reason to send to the blacklisted user.")
        self.assertEqual(self.status(), "open")
