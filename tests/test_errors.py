import unittest
from unittest.mock import MagicMock

from discord.ext import commands

from core.errors import _describe


class DescribeTests(unittest.TestCase):
    def test_errors_after_the_range_check(self):
        ctx = MagicMock()
        for error, title in ((RuntimeError("boom"), "Something went wrong"),
                             (commands.CheckFailure(), "You cannot use this command")):
            self.assertEqual(_describe(ctx, error)[0], title)
