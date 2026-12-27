import datetime
import unittest
from types import SimpleNamespace as N

from commands.moderation.log_embeds import transcript


def message(number, content="hello", bot=False):
    return N(id=number, content=content, author=N(id=5, bot=bot, name="sam"), attachments=[], stickers=[],
             created_at=datetime.datetime.now(datetime.timezone.utc))


class TranscriptTests(unittest.TestCase):
    def test_newest_thirty_from_people(self):
        messages = [message(i, f"text{i}.") for i in range(50)] + [message(99, "beep", bot=True)]
        embeds = transcript(messages)
        text = "".join(e.description for e in embeds)
        self.assertEqual(text.count("**sam:** text"), 30)
        self.assertLess(text.index("text49"), text.index("text20"))
        self.assertNotIn("text19", text)
        self.assertNotIn("beep", text)

    def test_long_messages_stay_within_limits(self):
        embeds = transcript([message(i, "*" * 2000) for i in range(30)])
        self.assertTrue(all(len(e) <= 6000 and len(e.description) <= 4096 for e in embeds))

    def test_only_bots(self):
        self.assertEqual(transcript([message(1, bot=True)]), [])
