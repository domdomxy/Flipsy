import asyncio
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

from commands.tickets.editor import MessageEditor, PanelEditor
from commands.tickets.store import TicketStore
from commands.tickets.topics import TopicForm, TopicPicker, answer_embed
from commands.tickets.views import PanelView, SubjectForm


def interaction():
    item = MagicMock()
    item.guild.id = 1
    item.guild.name = item.guild.me.display_name = "Server"
    item.response.send_message = AsyncMock()
    item.response.send_modal = AsyncMock()
    return item


class TopicTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.service = MagicMock()
        self.service.store = TicketStore(Path(folder.name) / "t.db")

    def test_categories_are_per_server_and_editable(self):
        store = self.service.store
        store.save_topic(1, "FAQ", "", "Read this", False)
        topic = store.topics(1)[0]
        self.assertEqual(store.topics(2), [])
        store.save_topic(2, "Stolen", "", "x", True, topic["id"])  # another server can't edit it
        self.assertEqual(store.topic(1, topic["id"])["name"], "FAQ")
        store.remove_topic(1, topic["id"])
        self.assertEqual(store.topics(1), [])

    def test_picking_shows_the_answer_or_goes_to_the_form(self):
        store = self.service.store
        store.save_topic(1, "FAQ", "", "Read this", False)
        store.save_topic(1, "Billing", "", "", True)

        async def run():
            for index, topic in enumerate(store.topics(1)):
                picker = TopicPicker(self.service, 1, SubjectForm)
                picker.menu._values = [str(topic["id"])]
                click = interaction()
                await picker.pick(click)
                if index == 0:
                    self.assertEqual(click.response.send_message.await_args.kwargs["embed"].title, "FAQ")
                    click.response.send_modal.assert_not_awaited()
                else:
                    click.response.send_modal.assert_awaited_once()
        asyncio.run(run())

    def test_button_without_categories_still_opens_the_form(self):
        async def run():
            click = interaction()
            await PanelView(self.service).open_ticket.callback(click)
            click.response.send_modal.assert_awaited_once()
        asyncio.run(run())


class PanelMenuTests(unittest.TestCase):
    def test_posted_panel_shows_a_menu_once_categories_exist(self):
        topic = {"id": 1, "name": "FAQ", "summary": ""}

        async def run():
            plain = PanelView(MagicMock())
            menu = PanelView(MagicMock(), topics=[topic])
            startup = PanelView(MagicMock(), persistent=True)
            self.assertEqual([item.custom_id for item in plain.children], ["ticket:open"])
            self.assertEqual([item.custom_id for item in menu.children], ["ticket:topic"])
            self.assertEqual(sorted(item.custom_id for item in startup.children),
                             ["ticket:open", "ticket:topic"])
            self.assertTrue(startup.is_persistent())
        asyncio.run(run())


class AppearanceTests(unittest.TestCase):
    def test_old_categories_gain_a_look_and_it_is_applied(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t.db"
            with closing(sqlite3.connect(path)) as db, db:  # the table as first released
                db.execute("CREATE TABLE topics (id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER, "
                           "name TEXT, summary TEXT, answer TEXT, tickets INTEGER)")
                db.execute("INSERT INTO topics VALUES (1, 1, 'FAQ', '', 'Read', 0)")
            store = TicketStore(path)
            guild = interaction().guild
            self.assertEqual(answer_embed(MagicMock(), guild, store.topic(1, 1)).title, "FAQ")
            store.save_topic_look(1, 1, {"title": "Questions", "color": "ff0000",
                                         "thumbnail": "https://example.com/a.png", "footer": "{server}"})
            embed = answer_embed(MagicMock(), guild, store.topic(1, 1))
            self.assertEqual((embed.title, embed.color.value, embed.footer.text), ("Questions", 0xff0000, "Server"))
            self.assertEqual(embed.thumbnail.url, "https://example.com/a.png")


class EditorTests(unittest.TestCase):
    def test_changes_redraw_the_same_message(self):
        with tempfile.TemporaryDirectory() as folder:
            service = MagicMock()
            service.store = TicketStore(Path(folder) / "t.db")

            def click():
                item = interaction()
                item.response.edit_message = AsyncMock()
                item.guild.get_channel.return_value = None
                return item

            async def run():
                guild = click().guild
                editor = PanelEditor(service, guild)
                labels = lambda: [c.label for c in editor.children if hasattr(c, "label")]
                self.assertIn("Add category", labels())

                form = TopicForm(editor)
                for field, value in ((form.name, "FAQ"), (form.summary, ""), (form.answer, "Read"),
                                     (form.tickets, "no")):
                    field._value = value
                saved = click()
                await form.on_submit(saved)
                saved.response.edit_message.assert_awaited_once()
                saved.response.send_message.assert_not_awaited()
                self.assertEqual(saved.response.edit_message.await_args.kwargs["embed"].title, "FAQ")
                self.assertIn("Edit category", labels())

                await editor.ask_remove(click())
                self.assertEqual(len(service.store.topics(1)), 1)  # nothing removed yet
                await editor.remove(click())
                self.assertEqual(service.store.topics(1), [])
                self.assertIn("Edit panel", labels())

                member = MagicMock()
                member.display_name, member.mention = "Sam", "<@1>"
                tickets = MessageEditor(service, guild, member)
                reset = click()
                await tickets.reset(reset)
                reset.response.edit_message.assert_awaited_once()

            asyncio.run(run())
