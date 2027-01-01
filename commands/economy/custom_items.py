"""Shop items that staff add from the website, merged into the built-in catalogs."""
import re
import sqlite3
import time
from contextlib import closing

from core.config import ECONOMY_DATABASE

from . import cosmetics, item_ids

PATTERNS = ("none", "dots", "grid", "waves", "noodles", "naruto", "bowls", "stars")
KINDS = {"backgrounds": "cb", "collectibles": "ci"}  # kind: ID prefix


def _run(path, query, *values):
    with closing(sqlite3.connect(path or ECONOMY_DATABASE)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS shop_sales (kind TEXT, key TEXT, until REAL, PRIMARY KEY (kind, key))")
            db.execute("CREATE TABLE IF NOT EXISTS shop_items (id INTEGER PRIMARY KEY, kind TEXT, name TEXT, "
                       "about TEXT, price INTEGER, color1 TEXT, color2 TEXT, pattern TEXT, hidden INTEGER, author INTEGER)")
            return db.execute(query, values).fetchall()


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def rows(path=None):
    keys = ("id", "kind", "name", "about", "price", "color1", "color2", "pattern", "hidden")
    return [dict(zip(keys, row)) for row in _run(path, f"SELECT {', '.join(keys)} FROM shop_items ORDER BY id")]


def load(path=None):
    """Merge staff items into the catalogs and read what's on sale.

    A deleted item keeps its row (hidden = 2): members who bought it keep it, and its number is never reused.
    """
    items = rows(path)
    # "off sale" used to be a column on the item itself
    for item in items:
        if item["hidden"] == 1:
            set_sale(item["kind"], f"x{item['id']}", 0, path)
            _run(path, "UPDATE shop_items SET hidden = 0 WHERE id = ?", item["id"])
    for item in items:
        kind, key, code = item["kind"], f"x{item['id']}", f"{KINDS[item['kind']]}{item['id']}"
        catalog = cosmetics.KINDS[kind][0]
        entry = (item["name"], item["about"], item["price"])
        if kind == "backgrounds":
            entry += ((rgb(item["color1"]), rgb(item["color2"])), item["pattern"])
        catalog[key] = entry
        item_ids.IDS[code] = (kind, key)
        item_ids.CODES[kind, key] = code
    cosmetics.SALES.clear()
    cosmetics.SALES.update({(kind, key): until for kind, key, until in _run(path, "SELECT kind, key, until FROM shop_sales")})


def set_sale(kind, key, until, path=None):
    """until: None for always on sale, 0 for removed, or when the sale ends."""
    if until is None:
        _run(path, "DELETE FROM shop_sales WHERE kind = ? AND key = ?", kind, key)
    else:
        _run(path, "INSERT OR REPLACE INTO shop_sales VALUES (?, ?, ?)", kind, key, until)


def sale_end(data):
    """(value for set_sale, problem) from the website's availability fields."""
    sale = data.get("sale") or "permanent"
    if sale in ("permanent", "removed"):
        return (None if sale == "permanent" else 0), None
    until = str(data.get("until", ""))
    if sale != "limited" or not until.isdigit() or not time.time() < int(until) < time.time() + 366 * 86400:
        return None, "Choose an end time that is not in the past, up to a year ahead."
    return int(until), None


def change_sale(data, path=None):
    item = (str(data.get("kind")), str(data.get("key")))
    deleted = {(row["kind"], f"x{row['id']}") for row in rows(path) if row["hidden"] == 2}
    if item not in item_ids.CODES or item in cosmetics.STARTERS or item in deleted:
        return "That item can't be changed."
    until, problem = sale_end(data)
    if problem:
        return problem
    set_sale(*item, until, path)
    load(path)
    return "Availability saved. Owners keep what they have."


def delete(data, path=None):
    item_id = str(data.get("id", ""))
    if not item_id.isdigit() or not _run(path, "SELECT 1 FROM shop_items WHERE id = ? AND hidden != 2", int(item_id)):
        return "That item was not found."
    kind = _run(path, "SELECT kind FROM shop_items WHERE id = ?", int(item_id))[0][0]
    _run(path, "UPDATE shop_items SET hidden = 2 WHERE id = ?", int(item_id))
    set_sale(kind, f"x{item_id}", 0, path)
    load(path)
    return "Item deleted. Members who bought it keep it."


def listing():
    """Every shop item, for the staff page."""
    from . import games, kitchen
    from .item_info import name_of
    from .shop import WEAPON_NOTES
    items = rows()
    custom = {(item["kind"], f"x{item['id']}"): item for item in items}
    result = []
    for kind, key in item_ids.IDS.values():
        if custom.get((kind, key), {}).get("hidden") == 2:
            continue
        if kind == "weapons":
            price, about = games.WEAPONS[key][0], WEAPON_NOTES[key]
        elif kind == "kitchen":
            price, about = kitchen.UPGRADES[key][2][0], kitchen.UPGRADES[key][1]
        else:
            about, price = cosmetics.KINDS[kind][0][key][1:3]
        until = cosmetics.SALES.get((kind, key))
        entry = {"kind": kind, "key": key, "name": name_of(kind, key), "about": about, "price": price,
                 "until": until, "starter": (kind, key) in cosmetics.STARTERS}
        if (kind, key) in custom:
            entry.update({k: custom[kind, key][k] for k in ("id", "color1", "color2", "pattern")})
        result.append(entry)
    return result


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
    until, problem = sale_end(data)
    if problem:
        return problem
    values = (name, about, int(price), *colors, pattern, 0)
    if item_id:
        if not item_id.isdigit() or not _run(path, "SELECT 1 FROM shop_items WHERE id = ? AND kind = ? AND hidden != 2", int(item_id), kind):
            return "That item was not found."
        _run(path, "UPDATE shop_items SET name=?, about=?, price=?, color1=?, color2=?, pattern=?, hidden=? WHERE id=?",
             *values, int(item_id))
    else:
        _run(path, "INSERT INTO shop_items (name, about, price, color1, color2, pattern, hidden, kind, author) "
                   "VALUES (?,?,?,?,?,?,?,?,?)", *values, kind, author)
    if not item_id:
        item_id = _run(path, "SELECT MAX(id) FROM shop_items")[0][0]
    set_sale(kind, f"x{item_id}", until, path)
    load(path)
    return f"Saved {name}."
