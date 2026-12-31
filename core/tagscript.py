"""A small TagScript: {name}, {name:payload} and {name(parameter):payload}.
Anything it doesn't know stays as typed, and values are never read as script."""
import ast
import math
import operator
import random
import re
import time
from datetime import datetime, timezone
from urllib.parse import quote, unquote

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow}
EMBED_KEYS = {"title", "description", "url", "color", "image", "thumbnail", "footer", "author"}


class Stop(Exception):
    pass


def calculate(node):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -calculate(node.operand)
    left, right = calculate(node.left), calculate(node.right)
    if isinstance(node.op, ast.Pow) and (abs(right) > 20 or abs(left) > 1e6) or abs(left) > 1e15 or abs(right) > 1e15:
        raise ValueError("too big")
    return OPS[type(node.op)](left, right)


def true(condition):
    match = re.match(r"(.*?)(==|!=|>=|<=|>|<)(.*)", condition, re.S)
    if not match:
        return condition.strip().lower() == "true"
    left, sign, right = (part.strip() for part in match.groups())
    if sign in ("==", "!="):
        return (left == right) == (sign == "==")
    try:
        left, right = float(left), float(right)
    except ValueError:
        return False
    return {">": left > right, "<": left < right, ">=": left >= right, "<=": left <= right}[sign]


def closing(text, start):
    depth = 0
    for i in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return i
    return -1


class Script:
    def __init__(self, values, actions=None):
        """actions is a dict to collect embed, react and delete in; None where they don't apply."""
        self.values, self.actions, self.blocks, self.out = dict(values), actions, 0, []

    def run(self, text):
        try:
            return self.render(text, 0)[:6000]
        except Stop as stop:
            return stop.args[0][:6000]

    def render(self, text, depth):
        out, i = [], 0
        while i < len(text):
            end = closing(text, i) if text[i] == "{" else -1
            if end < 0 or depth > 30 or self.blocks > 500:
                out.append(text[i])
                i += 1
                continue
            self.blocks += 1
            try:
                out.append(self.block(text[i + 1:end], depth + 1))
            except Stop as stop:  # keep what came before
                raise Stop("".join(out) + stop.args[0]) from None
            if sum(map(len, out)) > 6000:
                break
            i = end + 1
        return "".join(out)

    def block(self, inner, depth):
        level, split = 0, len(inner)
        for i, char in enumerate(inner):
            level += {"{": 1, "(": 1, "}": -1, ")": -1}.get(char, 0)
            if char == ":" and level == 0:
                split = i
                break
        head, payload = inner[:split], inner[split + 1:] if split < len(inner) else None
        name, _, parameter = head.partition("(")
        name = name.strip().lower()
        if name in ("//", "comment"):
            return ""
        parameter = self.render(parameter[:-1], depth) if parameter.endswith(")") else None
        value = None if payload is None else self.render(payload, depth)
        result = self.apply(name, parameter, value)
        if result is None:  # not a block we know
            return "{" + self.render(inner, depth) + "}"
        return result

    def apply(self, name, parameter, value):
        if name == "=" and parameter:
            self.values[parameter.lower()] = value or ""
            return ""
        if value is None and parameter is None:
            if name in self.values:
                return self.values[name]
            if name == "unix":
                return str(int(time.time()))
            if name == "delete" and self.actions is not None:
                self.actions["delete"] = True
                return ""
            return None
        text = value or ""
        if name in ("if", "any", "all") and parameter is not None:
            checks = [parameter] if name == "if" else parameter.split("|")
            passed = (any if name == "any" else all)(true(c) for c in checks)
            yes, _, no = text.partition("|")
            return yes if passed else no
        if name == "not":
            return str(not true(text)).lower()
        if name == "stop" and parameter is not None:
            if true(parameter):
                raise Stop(text)
            return ""
        if name in ("math", "m", "calc"):
            try:
                number = calculate(ast.parse(text.replace("^", "**")[:100], mode="eval").body)
                return str(int(number) if math.isfinite(number) and number == int(number) else round(number, 4))
            except (SyntaxError, ValueError, KeyError, AttributeError, ArithmeticError, TypeError):
                return "<math error>"
        if name in ("upper", "lower"):
            return getattr(text, name)()
        if name == "len":
            return str(len(text))
        if name == "replace" and parameter and "," in parameter:
            old, new = parameter.split(",", 1)
            return text.replace(old, new)[:6000] if old else text
        if name == "in" and parameter is not None:
            return str(parameter in text).lower()
        if name == "urlencode":
            return quote(text)
        if name == "urldecode":
            return unquote(text)
        if name in ("random", "choose") and value is not None:
            choices = text.split("|" if name == "choose" else "~" if "~" in text else ",")
            return random.Random(parameter).choice(choices) if parameter else random.choice(choices)
        if name == "range":
            found = re.fullmatch(r"\s*(-?\d{1,12})\s*-\s*(-?\d{1,12})\s*", text)
            if found:
                return str(random.randint(*sorted(map(int, found.groups()))))
        if name == "strf" and value is not None:
            try:
                when = datetime.fromtimestamp(float(parameter or time.time()), timezone.utc)
                return when.strftime(text[:100])
            except (ValueError, OverflowError, OSError):
                return ""
        if self.actions is None:
            return None
        if name == "react":
            self.actions["react"] = [e.strip() for e in text.split("~") if e.strip()][:5]
            return ""
        if name == "embed" and parameter:
            key = parameter.strip().lower()
            embed = self.actions.setdefault("embed", {})
            if key == "field" and "|" in text:
                parts = text.split("|")
                embed.setdefault("fields", []).append((parts[0], parts[1], parts[2:3] == ["true"]))
                return ""
            if key in EMBED_KEYS:
                embed[key] = text
                return ""
        return None
