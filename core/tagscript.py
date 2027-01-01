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
EMBED_KEYS = {"title", "description", "url", "color", "image", "thumbnail", "footer", "author",
              "authoricon", "footericon", "timestamp"}
ALIASES = {"assign": "=", "let": "=", "var": "=", "or": "any", "and": "all", "+": "math", "m": "math",
           "calc": "math", "rand": "random", "#": "random", "50": "5050", "?": "5050",
           "short": "break", "shortcircuit": "break", "c": "command", "cmd": "command"}
FUNCTIONS = {"abs": abs, "round": round, "trunc": math.trunc, "sin": math.sin, "cos": math.cos,
             "tan": math.tan, "sinh": math.sinh, "cosh": math.cosh, "tanh": math.tanh, "exp": math.exp,
             "log": math.log10, "ln": math.log, "log2": math.log2, "sgn": lambda x: (x > 0) - (x < 0)}
CONSTANTS = {"pi": math.pi, "PI": math.pi, "e": math.e, "E": math.e}


class Stop(Exception):
    pass


def calculate(node):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -calculate(node.operand)
    if isinstance(node, ast.Name):
        return CONSTANTS[node.id]
    if isinstance(node, ast.Call) and len(node.args) == 1:
        return FUNCTIONS[node.func.id](calculate(node.args[0]))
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


def moment(text):
    """A unix time or "yyyy-mm-dd HH:MM:SS" (UTC) as a datetime. Empty means now."""
    text = (text or "").strip()
    if not text:
        return datetime.now(timezone.utc)
    try:
        return datetime.fromtimestamp(float(text), timezone.utc)
    except ValueError:
        return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def span(seconds):
    parts = []
    for size, unit in ((31536000, "year"), (2592000, "month"), (86400, "day"), (3600, "hour"),
                       (60, "minute"), (1, "second")):
        count, seconds = divmod(seconds, size)
        if count:
            parts.append(f"{count} {unit}{'s' if count != 1 else ''}")
    parts = parts[:3]
    return " and ".join(filter(None, [", ".join(parts[:-1]), parts[-1]])) if parts else "0 seconds"


def element(text, index, delimiter):
    """{name(2)}, {name(+2)} (up to) and {name(2+)} (from), counting from 1."""
    parts = text.split(delimiter)
    try:
        if index.startswith("+"):
            return delimiter.join(parts[:int(index[1:])])
        if index.endswith("+"):
            return delimiter.join(parts[int(index[:-1]) - 1:])
        return parts[int(index) - 1]
    except (ValueError, IndexError):
        return text


def items(text):
    return text.split("~" if "~" in text else ",")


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
        self.values, self.actions, self.blocks, self.broke = dict(values), actions, 0, None

    def run(self, text):
        """Run one piece of text. Variables carry over to the next run on the same Script."""
        self.broke = None
        try:
            out = self.render(text, 0)
        except Stop as stop:
            out = stop.args[0]
        return (out if self.broke is None else self.broke)[:6000]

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
        dynamic = "{" in name  # {{args}} reads the variable that args names
        if dynamic:
            name = self.render(name, depth).strip().lower()
        else:
            name = name if name in self.values else ALIASES.get(name, name)
        if name in ("//", "comment"):
            return ""
        parameter = self.render(parameter[:-1], depth) if parameter.endswith(")") else None
        value = None if payload is None else self.render(payload, depth)
        if dynamic:  # only ever a variable, so typed words can't run a block
            result = self.variable(name, parameter, value)
        else:
            result = self.apply(name, parameter, value)
        if result is None:  # not a block we know
            return "{" + self.render(inner, depth) + "}"
        return result

    def variable(self, name, parameter, value):
        if name in self.values:
            if parameter is None:
                return self.values[name] if value is None else None
            return element(self.values[name], parameter.strip(), value or " ")
        return None

    def apply(self, name, parameter, value):
        if name == "=" and parameter is not None:
            self.values[parameter.lower()] = value or ""
            return ""
        if parameter is not None and value is None and f"{name}({parameter.lower()})" in self.values:
            return self.values[f"{name}({parameter.lower()})"]  # {user(id)}, {server(icon)}
        found = self.variable(name, parameter, value)
        if found is not None:
            return found
        if name in ("date", "timestamp"):  # Discord shows these in the reader's own time
            style = (parameter or "").strip()
            style = "f" if style.lower() in ("", "now") else style
            if style not in ("t", "T", "d", "D", "f", "F", "R"):
                return None
            when = (value or "").strip()
            try:
                return f"<t:{int(moment('' if when.lower() == 'now' else when).timestamp())}:{style}>"
            except (ValueError, OverflowError, OSError):
                return ""
        # only where a member set the script off: tags and trigger replies
        runnable = self.actions is not None and self.actions.get("runnable")
        if runnable:
            if name in ("dm", "override") and parameter is None and value is None:
                self.actions[name] = True
                return ""
            if name == "command" and value is not None:
                self.actions.setdefault("commands", []).append(value.strip())
                return ""
            if name in ("require", "blacklist") and parameter is not None:
                self.actions.setdefault(name, []).append((items(parameter), value or ""))
                return ""
            if name == "redirect" and (parameter or value):
                self.actions["redirect"] = (parameter or value).strip()
                return ""
        if value is None and parameter is None:
            if name in ("unix", "currenttime"):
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
        if name == "break" and parameter is not None:
            if true(parameter):
                self.broke = text
            return ""
        if name == "5050" and value is not None:
            return random.choice((text, ""))
        if name == "ord" and value is not None:
            try:
                n = int(text)
            except ValueError:
                return "<ord error>"
            end = "th" if 10 <= abs(n) % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(abs(n) % 10, "th")
            return f"{n}{end}"
        if name == "join" and parameter is not None:
            return text.replace(" ", parameter)[:6000]
        if name in ("list", "cycle") and parameter is not None:
            choices = items(text)
            try:
                i = int(parameter)
                return choices[i % len(choices) if name == "cycle" else i]
            except ValueError:
                return "<list error>"
            except IndexError:
                return ""
        if name == "index" and parameter is not None:
            words = text.split()
            return str(words.index(parameter) if parameter in words else -1)
        if name == "contains" and parameter is not None:
            return str(parameter in text.split()).lower()
        if name == "td" and value is not None:
            try:
                return span(int(abs((moment(text) - moment(parameter)).total_seconds())))
            except (ValueError, OverflowError, OSError):
                return ""
        if name == "not":
            return str(not true(text)).lower()
        if name == "stop" and parameter is not None:
            if true(parameter):
                raise Stop(text)
            return ""
        if name == "math":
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
            return text.replace(old, new)[:6000] if old else new.join(["", *text, ""])[:6000]
        if name == "in" and parameter is not None:
            return str(parameter in text).lower()
        if name == "urlencode":
            return quote(text).replace("%20", "+") if parameter == "+" else quote(text)
        if name == "urldecode":
            return unquote(text)
        if name in ("random", "choose") and value is not None:
            choices = text.split("|") if name == "choose" else items(text)
            if name == "random":  # "4|a" counts as four of a
                weighted = []
                for choice in choices:
                    weight, bar, rest = choice.partition("|")
                    if bar and weight.strip().isdigit():
                        weighted += [rest] * min(int(weight), 100)
                    else:
                        weighted.append(choice)
                choices = weighted or [""]
            return random.Random(parameter).choice(choices) if parameter else random.choice(choices)
        if name == "rangef":
            found = re.fullmatch(r"\s*(\d{1,9}(?:\.\d)?)\s*-\s*(\d{1,9}(?:\.\d)?)\s*", text)
            if found:
                low, high = sorted(round(float(n) * 10) for n in found.groups())
                return str(random.Random(parameter).randint(low, high) / 10 if parameter
                           else random.randint(low, high) / 10)
        if name == "range":
            found = re.fullmatch(r"\s*(-?\d{1,12})\s*-\s*(-?\d{1,12})\s*", text)
            if found:
                return str((random.Random(parameter) if parameter else random).randint(*sorted(map(int, found.groups()))))
        if name == "strf" and value is not None:
            try:
                return moment(parameter).strftime(text[:100])
            except (ValueError, OverflowError, OSError):
                return ""
        if self.actions is None:
            return None
        if name == "react":
            self.actions["react"] = [e.strip() for e in text.split("~") if e.strip()][:5]
            return ""
        if name == "embed" and parameter:
            key = parameter.strip().lower().replace("colour", "color")
            embed = self.actions.setdefault("embed", {})
            if key == "field" and "|" in text:
                parts = text.split("|")
                embed.setdefault("fields", []).append((parts[0], parts[1], parts[2:3] == ["true"]))
                return ""
            if key in EMBED_KEYS:
                embed[key] = text
                return ""
        return None
