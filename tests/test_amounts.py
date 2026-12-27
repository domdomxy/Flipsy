import unittest

from core.amounts import calculate, parse_amount, show


class AmountTests(unittest.TestCase):
    def test_short_amounts(self):
        for typed, value in (("8k", 8000), ("3e4", 30000), ("4.5k", 4500), ("4.3e3", 4300),
                             ("2M", 2_000_000), ("1,000", 1000), ("-5", -5)):
            self.assertEqual(parse_amount(typed), value, typed)
        for typed in ("1.5", "k", "abc", "1e99", "nan", "inf", "4.5555k", "1,00"):
            self.assertIsNone(parse_amount(typed), typed)

    def test_calculator(self):
        for typed, shown in (("12*14+(1512/4)", "546"), ("0.1+0.2", "0.3"), ("4.5k x 2", "9,000"),
                             ("2^10", "1,024"), ("3e4/8k", "3.75")):
            self.assertEqual(show(calculate(typed)), shown, typed)
        for typed in ("12*14+(1512/)", "1/0", "0/0", "9^9^9", "__import__('os')", "a+1", "1" * 201,
                      "(" * 100 + "1" + ")" * 100):
            with self.assertRaises(ValueError, msg=typed):
                calculate(typed)
