"""Shop items that staff add from the website, merged into the built-in catalogs."""
import re
import sqlite3
from contextlib import closing

from core.config import ECONOMY_DATABASE

from . import cosmetics, item_ids

PATTERNS = ("none", "dots", "grid", "waves", "noodles", "naruto", "bowls", "stars")
KINDS = {"backgrounds": "cb", "collectibles": "ci"}  # kind: ID prefix


def _run(path, query, *values):
    with closing(sqlite3.connect(path or ECONOMY_DATABASE)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS shop_items (id INTEGER PRIMARY KEY, kind TEXT, name TEXT, "
                       "about TEXT, price INTEGER, color1 TEXT, color2 TEXT, pattern TEXT, hidden INTEGER, author INTEGER)")
            return db.execute(query, values).fetchall()


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def rows(path=None):
    keys = ("id", "kind", "name", "about", "price", "color1", "color2", "pattern", "hidden")
    return [dict(zip(keys, row)) for row in _run(path, f"SELECT {', '.join(keys)} FROM shop_items ORDER BY id")]


def load(path=None):
    for item in rows(path):
        key = f"x{item['id']}"
        catalog = cosmetics.KINDS[item["kind"]][0]
        entry = (item["name"], item["about"], item["price"])
        if item["kind"] == "backgrounds":
            entry += ((rgb(item["color1"]), rgb(item["color2"])), item["pattern"])
        catalog[key] = entry
        code = f"{KINDS[item['kind']]}{item['id']}"
        item_ids.IDS[code] = (item["kind"], key)
        item_ids.CODES[item["kind"], key] = code
        (cosmetics.HIDDEN.add if item["hidden"] else cosmetics.HIDDEN.discard)((item["kind"], key))


def save(data, author, path=None):
    """Create or update an item from the website form. Returns the message to show."""
    kind, name = data.get("kind"), " ".join(str(data.get("name", "")).split())
    about, price = " ".join(str(data.get("about", "")).split()), str(data.get("price", ""))
    colors = [str(data.get(field) or "#222327").lower() for field in ("color1", "color2")]
    pattern = data.get("pattern") or "none"
    item_id = str(data.get("id", ""))
    if kind not in KINDS or not 2 <= len(name) <= 40 or not 1 <= len(about) <= 100:
        return "Use a name of 2 to 40 characters and a description of up to 100."
    if not price.isdigit() or not 1 <= int(price) <= 10_000_000:
        return "Use a price between 1 and 10,000,000."
    if pattern not in PATTERNS or not all(re.fullmatch("#[0-9a-f]{6}", color) for color in colors):
        return "That design isn't valid."
    taken = {entry[0].lower(): key for key, entry in cosmetics.KINDS[kind][0].items()}
    if taken.get(name.lower(), f"x{item_id}") != f"x{item_id}":
        return "That name is not available. Choose another."
    values = (name, about, int(price), *colors, pattern, int(data.get("hidden") == "on"))
    if item_id:
        if not item_id.isdigit() or not _run(path, "SELECT 1 FROM shop_items WHERE id = ? AND kind = ?", int(item_id), kind):
            return "That item was not found."
        _run(path, "UPDATE shop_items SET name=?, about=?, price=?, color1=?, color2=?, pattern=?, hidden=? WHERE id=?",
             *values, int(item_id))
    else:
        _run(path, "INSERT INTO shop_items (name, about, price, color1, color2, pattern, hidden, kind, author) "
                   "VALUES (?,?,?,?,?,?,?,?,?)", *values, kind, author)
    load(path)
    return f"Saved {name}."
