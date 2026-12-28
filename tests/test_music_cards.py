import asyncio
import unittest
from collections import deque
from types import SimpleNamespace
from unittest.mock import MagicMock

import discord

from commands.music.queue_view import QueueView
from commands.music.source import Track


def kinds(view):
    return [type(item) for item in view.walk_children()]


class MusicCardTests(unittest.TestCase):
    def test_queue_box_holds_the_menu_and_the_thumbnail(self):
        track = Track("Song", "https://youtu.be/x", 90, "Domdom", {"thumbnail": "https://img.test/a.jpg"})

        async def build(queued):
            player = SimpleNamespace(current=track, queue=deque([track] * queued))
            return QueueView(MagicMock(), SimpleNamespace(id=1), {1: player}, 2)

        view = asyncio.run(build(50))
        self.assertEqual(len(view.children), 1)  # everything is inside one box
        for kind in (discord.ui.Select, discord.ui.MediaGallery, discord.ui.Button):
            self.assertIn(kind, kinds(view))
        self.assertLessEqual(view.content_length(), 4000)
        self.assertNotIn(discord.ui.Select, kinds(asyncio.run(build(0))))
