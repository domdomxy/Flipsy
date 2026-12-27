import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import discord
from discord.ext import commands

from commands.economy.task_store import BONUS, TaskStore
from commands.moderation.toggles import staff_only
from core.modstore import ModStore
from core.prefixes import PrefixStore
from core.reminderstore import ReminderStore


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)


class StaffCheckTests(unittest.TestCase):
    def test_only_staff_pass(self):
        def command(ctx):
            pass
        check = staff_only()(command).__commands_checks__[0]
        ctx = MagicMock()
        ctx.author.guild_permissions = discord.Permissions(manage_messages=True)
        self.assertTrue(check(ctx))
        ctx.author.guild_permissions = discord.Permissions.none()
        with self.assertRaises(commands.MissingPermissions):
            check(ctx)


class ReviewChangeTests(Folder):
    def test_a_damaged_prefix_file_is_kept(self):
        path = self.folder / "prefixes.json"
        path.write_text("{broken", encoding="utf-8")
        self.assertEqual(PrefixStore(path)._prefixes, {})
        self.assertEqual((self.folder / "prefixes.corrupt.json").read_text(encoding="utf-8"), "{broken")

    def test_warnings_stay_in_their_server(self):
        store = ModStore(self.folder / "m.db")
        self.assertEqual(store.add_warning(1, 2, 3, "spam", 0), 1)
        number = store.warnings(1, 2)[0][0]
        self.assertFalse(store.remove_warning(9, number))
        self.assertTrue(store.remove_warning(1, number))

    def test_only_the_owner_cancels_a_reminder(self):
        store = ReminderStore(self.folder / "r.db")
        number = store.add(1, 2, "tea", 50)
        self.assertEqual(len(store.due(60)), 1)
        self.assertFalse(store.remove(number, user_id=9))
        self.assertTrue(store.remove(number, user_id=1))

    def test_the_list_bonus_is_paid_once(self):
        store = TaskStore(self.folder / "e.db")
        for item in store.snapshot(1, "daily"):
            self.assertEqual(store.claim_bonus(1)[2], [])
            store.record(1, item["action"], item["target"])
        store.claim_all(1)
        self.assertEqual(store.claim_bonus(1), (*BONUS["daily"], ["daily"]))
        self.assertEqual(store.claim_bonus(1), (0, 0, []))
