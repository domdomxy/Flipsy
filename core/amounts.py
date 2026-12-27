"""Numbers as members type them (8k, 4.5k, 3e4, 2m), and the arithmetic behind !calc."""
import ast
import decimal
import operator
import re

from discord.ext import commands

SUFFIXES = {"k": 10**3, "m": 10**6, "b": 10**9}
NUMBER = re.compile(r"(?<![\w.])((?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)([kmb])(?![\w.])")
THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
AMOUNT = re.compile(r"(-?(?:\d+(?:\.\d*)?|\.\d+)(?:e\+?\d{1,2})?)([kmb])?")
MAX_LENGTH = 200

OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
             ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
             ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}


def parse_amount(text):
    """A whole number from 500, 8k, 4.5k, 3e4 or 1,000. None if it isn't one."""
    match = AMOUNT.fullmatch(THOUSANDS.sub("", text.strip().lower()))
    if not match:
        return None
    value = decimal.Decimal(match[1]) * SUFFIXES.get(match[2], 1)
    if abs(value) > 10**15 or value != int(value):
        return None
    return int(value)


class Amount(commands.Converter):
    """Use in place of int for noodles and quantities."""

    async def convert(self, ctx, argument) -> int:
        value = parse_amount(argument)
        if value is None:
            raise commands.BadArgument("Use a whole number such as 500, 8k, 4.5k or 3e4.")
        return value


def calculate(expression):
    """The result as a Decimal. Raises ValueError with what is wrong. Nothing is ever executed."""
    if len(expression) > MAX_LENGTH:
        raise ValueError(f"Keep it under {MAX_LENGTH} characters.")
    text = THOUSANDS.sub("", expression.lower())
    for typed, meant in (("×", "*"), ("x", "*"), ("÷", "/"), ("^", "**")):
        text = text.replace(typed, meant)
    text = NUMBER.sub(lambda match: f"({match[1]}*{SUFFIXES[match[2]]})", text).strip()

    def value(node):
        if isinstance(node, ast.Constant):
            return +decimal.Decimal(ast.get_source_segment(text, node))
        if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
            return OPERATORS[type(node.op)](value(node.left), value(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in OPERATORS:
            return OPERATORS[type(node.op)](value(node.operand))
        raise ValueError("Only numbers, brackets and + - * / // % ^ work here.")

    try:
        with decimal.localcontext(decimal.Context(prec=28, Emax=999, Emin=-999)):
            return value(ast.parse(text, mode="eval").body)
    except (SyntaxError, RecursionError):
        raise ValueError("That looks incomplete or mistyped. Check brackets and operators.") from None
    except ZeroDivisionError:
        raise ValueError("You can't divide by zero.") from None
    except decimal.Overflow:
        raise ValueError("That number is too large.") from None
    except decimal.DecimalException:
        raise ValueError("That can't be calculated.") from None


def show(number):
    """1,234.5 for everyday numbers, 1.2e+40 for huge or tiny ones."""
    if number and not decimal.Decimal("1e-9") <= abs(number) < decimal.Decimal("1e18"):
        return f"{number:.6e}"
    text = f"{number:,.10f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text
