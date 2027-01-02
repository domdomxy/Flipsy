"""Shop items that staff add from the website, merged into the built-in catalogs."""
import base64
import hashlib
import io
import json
import re
import sqlite3
import time
from contextlib import closing

from PIL import Image, ImageOps

from core.config import ECONOMY_DATABASE

from . import cosmetics, item_ids, pictures

PATTERNS = ("none", "dots", "grid", "waves", "noodles", "naruto", "bowls", "stars")
KINDS = {"backgrounds": "cb", "collectibles": "ci", "weapons": "cw", "kitchen": "ck"}  # kind: ID prefix
SIZES = {"backgrounds": (1200, 352), "collectibles": (512, 512), "weapons": (800, 340), "kitchen": (800, 340)}  # gear: one card per level, stacked  # the website crops to these shapes
UPLOAD_LIMIT = 400_000  # characters of the data URL the website sends


def _run(path, query, *values):
    with closing(sqlite3.connect(path or ECONOMY_DATABASE)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS shop_sales (kind TEXT, key TEXT, until REAL, PRIMARY KEY (kind, key))")
            if "starts" not in [column[1] for column in db.execute("PRAGMA table_info(shop_sales)")]:
                db.execute("ALTER TABLE shop_sales ADD COLUMN starts REAL")
            db.execute("CREATE TABLE IF NOT EXISTS shop_items (id INTEGER PRIMARY KEY, kind TEXT, name TEXT, "
                       "about TEXT, price INTEGER, color1 TEXT, color2 TEXT, pattern TEXT, hidden INTEGER, author INTEGER)")
            columns = [column[1] for column in db.execute("PRAGMA table_info(shop_items)")]
            for name, kind in (("image", "BLOB"), ("picture", "TEXT"), ("stats", "TEXT")):  # the upload, and its version
                if name not in columns:
                    db.execute(f"ALTER TABLE shop_items ADD COLUMN {name} {kind}")
            return db.execute(query, values).fetchall()


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def rows(path=None):
    keys = ("id", "kind", "name", "about", "price", "color1", "color2", "pattern", "hidden", "picture", "stats")
    return [dict(zip(keys, row)) for row in _run(path, f"SELECT {', '.join(keys)} FROM shop_items ORDER BY id")]


def key_of(item):
    """Weapons go by their name, which every weapon screen prints. The rest go by number."""
    return item["name"].lower() if item["kind"] == "weapons" else f"x{item['id']}"


def _arm(key, item):
    from . import games
    shots, accuracy, spread, lasts, level, *more = json.loads(item["stats"])
    if isinstance(lasts, list):
        games.WEAPON_USES[key], lasts = pad(lasts), lasts[0]
    games.WEAPON_UPGRADES[key] = tuple(more[0]) if more else ()
    games.WEAPONS[key] = (item["price"], shots, accuracy / 100, bool(spread))
    games.DURABILITY[key], games.WEAPON_LEVELS[key] = lasts, level
    games.WEAPON_NOTES[key] = item["about"]


def _tool(key, item):
    from . import kitchen
    effect, prices, uses, level = tool_fields(json.loads(item["stats"]))
    kitchen.UPGRADES[key] = (item["name"], item["about"], (item["price"], *prices))
    # always five, so an owner stays valid if staff lower the number of levels
    kitchen.TOOL_USES[key] = pad(uses)
    kitchen.UPGRADE_LEVELS[key], kitchen.EFFECTS[key] = level, effect
    if effect in kitchen.DELIVERY_EFFECTS:
        kitchen.TOOL_UNIT[key] = "deliveries"
    elif key not in kitchen.COOKING_TOOLS:
        kitchen.COOKING_TOOLS += (key,)


def pad(uses):
    """Always five entries, so an owner stays valid if staff lower the number of levels."""
    return tuple(uses) + (uses[-1],) * (5 - len(uses))


def tool_fields(stats):
    """[effect, later prices, uses per level, level needed], whatever shape it was saved in."""
    if isinstance(stats[1], int):
        effect, second, third, uses, level = stats
        prices = [second, third]
    else:
        effect, prices, uses, level = stats
    if isinstance(uses, int):
        uses = [uses * n // 3 for n in (3, 5, 8, 11, 14)][:len(prices) + 1]
    return [effect, prices, uses, level]


def uses_list(data):
    """Uses at each level from "uses", or None."""
    levels, uses = str(data.get("levels") or 1), str(data.get("uses", "")).split(",")
    if levels.isdigit() and len(uses) == int(levels) and all(u.isdigit() and 1 <= int(u) <= 1000 for u in uses):
        return [int(u) for u in uses]
    return None


def later_prices(data):
    """Prices of level 2 and up from "levels" (1 to 5) and "prices", or None."""
    levels, prices = str(data.get("levels") or 1), [p for p in str(data.get("prices", "")).split(",") if p]
    if levels.isdigit() and 1 <= int(levels) <= 5 and len(prices) == int(levels) - 1 and all(
            p.isdigit() and 1 <= int(p) <= 10_000_000 for p in prices):
        return [int(p) for p in prices]
    return None


def levels_of(kind, stats):
    if kind == "kitchen":
        return len(tool_fields(stats)[1]) + 1
    return len(stats[5]) + 1 if len(stats) > 5 else 1


def tool_stats(data):
    effect, prices, uses = data.get("effect"), later_prices(data), uses_list(data)
    level = str(data.get("level") or 0)
    if effect in ("pot", "stove", "chopsticks", "wok", "knife", "bag", "charm", "ride", "tip") \
            and prices is not None and uses and level.isdigit() and int(level) <= 100:
        return [effect, prices, uses, int(level)]
    return None


def weapon_stats(data):
    """[shots, hit %, spread, hunts per level, level needed], or None if out of range."""
    limits = (("shots", 1, 6), ("accuracy", 10, 95), ("spread", 0, 1), ("level", 0, 100))
    values = [str(data.get(name) or 0) for name, _, _ in limits]
    uses = uses_list(data)
    if uses and all(v.isdigit() and low <= int(v) <= high for v, (_, low, high) in zip(values, limits)):
        shots, accuracy, spread, level = map(int, values)
        return [shots, accuracy, spread, uses, level]
    return None


def read_picture(text, kind, levels=1):
    """The website's cropped picture as a clean JPEG of the right size, or None if it isn't one."""
    found = re.fullmatch(r"data:image/jpeg;base64,([A-Za-z0-9+/]+={0,2})", str(text))
    if not found or len(text) > UPLOAD_LIMIT:
        return None
    try:
        with Image.open(io.BytesIO(base64.b64decode(found[1])), formats=("JPEG",)) as source:
            if source.width * source.height > 4_000_000:
                return None
            output = io.BytesIO()
            ImageOps.fit(source.convert("RGB"), (SIZES[kind][0], SIZES[kind][1] * levels), Image.Resampling.LANCZOS).save(output, "JPEG", quality=90)
    except (OSError, ValueError):
        return None
    return output.getvalue()


def _unpack(item, path):
    """Keep the item's picture on disk, where the card drawing looks for it."""
    key, version = f"x{item['id']}", item["picture"]
    if not version:
        if pictures.CUSTOM.pop(key, None):
            pictures.path(key).unlink(missing_ok=True)
        return
    if pictures.CUSTOM.get(key) == version and pictures.path(key).exists():
        return
    pictures.FOLDER.mkdir(parents=True, exist_ok=True)
    part = pictures.path(key).with_suffix(".part")
    part.write_bytes(_run(path, "SELECT image FROM shop_items WHERE id = ?", item["id"])[0][0])
    part.replace(pictures.path(key))
    pictures.CUSTOM[key] = version


def _thumb(key):
    """A small copy for the staff page."""
    try:
        with Image.open(pictures.path(key)) as source:
            source.thumbnail((320, 320))
            output = io.BytesIO()
            source.save(output, "WEBP", quality=80)
    except OSError:
        return None
    return "data:image/webp;base64," + base64.b64encode(output.getvalue()).decode()


def _edits(path, query, *values):
    _run(path, "CREATE TABLE IF NOT EXISTS shop_edits (kind TEXT, key TEXT, name TEXT, about TEXT, "
               "price INTEGER, PRIMARY KEY (kind, key))")
    return _run(path, query, *values)


def _levels(path, query, *values):
    _run(path, "CREATE TABLE IF NOT EXISTS shop_levels (kind TEXT, key TEXT, prices TEXT, uses TEXT, "
               "PRIMARY KEY (kind, key))")
    return _run(path, query, *values)


def _apply_levels(path):
    """Levels, prices and uses staff set on built-in gear."""
    from . import games, kitchen
    for kind, key, prices, uses in _levels(path, "SELECT * FROM shop_levels"):
        prices, uses = json.loads(prices), json.loads(uses)
        if kind == "weapons" and key in games.WEAPONS:
            games.WEAPON_UPGRADES[key] = tuple(prices)
            games.WEAPON_USES[key], games.DURABILITY[key] = pad(uses), uses[0]
        elif kind == "kitchen" and key in kitchen.UPGRADES:
            name, effect, old = kitchen.UPGRADES[key]
            kitchen.UPGRADES[key] = (name, effect, (old[0], *prices))
            kitchen.TOOL_USES[key] = pad(uses)


def _art(path, query, *values):
    _run(path, "CREATE TABLE IF NOT EXISTS shop_art (kind TEXT, key TEXT, image BLOB, PRIMARY KEY (kind, key))")
    return _run(path, query, *values)


def _apply_art(path):
    pictures.GEAR.clear()
    for kind, key, image in _art(path, "SELECT kind, key, image FROM shop_art"):
        pictures.FOLDER.mkdir(parents=True, exist_ok=True)
        file = pictures.path(f"b_{kind}_{key}")
        file.write_bytes(image)
        pictures.GEAR[kind, key] = file


def _apply_edits(path):
    """Staff changes to built-in items."""
    from . import games, kitchen
    for kind, key, name, about, price in _edits(path, "SELECT * FROM shop_edits"):
        if kind == "weapons" and key in games.WEAPONS:
            games.WEAPONS[key] = (price, *games.WEAPONS[key][1:])
            games.WEAPON_NOTES[key] = about
        elif kind == "kitchen" and key in kitchen.UPGRADES:
            _, effect, prices = kitchen.UPGRADES[key]
            kitchen.UPGRADES[key] = (name, effect, (price, *prices[1:]))
        elif kind in cosmetics.KINDS and key in cosmetics.KINDS[kind][0]:
            catalog = cosmetics.KINDS[kind][0]
            catalog[key] = (name, about, price, *catalog[key][3:])


def edit_builtin(kind, key, data, path=None, upload=None):
    """Save a built-in item's name, description and price. Returns a problem, or None."""
    from . import kitchen
    from .item_info import name_of
    name = " ".join(str(data.get("name") or name_of(kind, key)).split())
    about, price = " ".join(str(data.get("about", "")).split()), str(data.get("price", ""))
    if kind == "weapons":
        name = name_of(kind, key)  # held by name
    if not 2 <= len(name) <= 40 or len(about) > 100 or not price.isdigit() or not 1 <= int(price) <= 10_000_000:
        return "Use a name of 2 to 40 characters and a price between 1 and 10,000,000."
    others = kitchen.UPGRADES if kind == "kitchen" else cosmetics.KINDS.get(kind, ({},))[0]
    if any(other != key and entry[0].lower() == name.lower() for other, entry in others.items()):
        return "That name is not available. Choose another."
    image = None
    if kind in ("weapons", "kitchen") and upload:
        image = read_picture(upload, kind, int(data.get("levels") or 1) if uses_list(data) else 1)
        if image is None:
            return "Those cards couldn't be read. Use PNG, JPEG or WebP images."
    if kind in ("weapons", "kitchen") and data.get("uses"):
        prices, uses = later_prices(data), uses_list(data)
        if prices is None or not uses:
            return "Give every level a price and 1 to 1,000 uses."
        _levels(path, "INSERT OR REPLACE INTO shop_levels VALUES (?,?,?,?)",
                kind, key, json.dumps(prices), json.dumps(uses))
    if data.get("art") == "original":
        _art(path, "DELETE FROM shop_art WHERE kind = ? AND key = ?", kind, key)
    elif image:
        _art(path, "INSERT OR REPLACE INTO shop_art VALUES (?,?,?)", kind, key, image)
    _edits(path, "INSERT OR REPLACE INTO shop_edits VALUES (?,?,?,?,?)", kind, key, name, about, int(price))


def load(path=None):
    """Merge staff items into the catalogs and read what's on sale.

    A deleted item keeps its row (hidden = 2): members who bought it keep it, and its number is never reused.
    """
    items = rows(path)
    # "off sale" used to be a column on the item itself
    for item in items:
        if item["hidden"] == 1:
            set_sale(item["kind"], key_of(item), 0, path)
            _run(path, "UPDATE shop_items SET hidden = 0 WHERE id = ?", item["id"])
    for item in items:
        kind, key, code = item["kind"], key_of(item), f"{KINDS[item['kind']]}{item['id']}"
        item_ids.IDS[code] = (kind, key)
        item_ids.CODES[kind, key] = code
        _unpack(item, path)
        if kind == "weapons":
            _arm(key, item)
            continue
        if kind == "kitchen":
            _tool(key, item)
            continue
        catalog = cosmetics.KINDS[kind][0]
        entry = (item["name"], item["about"], item["price"])
        if kind == "backgrounds":
            entry += ((rgb(item["color1"]), rgb(item["color2"])), item["pattern"])
        catalog[key] = entry
    _apply_edits(path)
    _apply_levels(path)
    _apply_art(path)
    cosmetics.SALES.clear()
    cosmetics.SALES.update({(kind, key): (starts, until) for kind, key, starts, until
                            in _run(path, "SELECT kind, key, starts, until FROM shop_sales")})


def set_sale(kind, key, until, path=None, starts=None):
    """until: None for no end, 0 for removed, or when the sale ends. starts: release time, if any."""
    if until is None and starts is None:
        _run(path, "DELETE FROM shop_sales WHERE kind = ? AND key = ?", kind, key)
    else:
        _run(path, "INSERT OR REPLACE INTO shop_sales (kind, key, until, starts) VALUES (?, ?, ?, ?)",
             kind, key, until, starts)


def _time(value):
    """A future timestamp from the form, at most a year ahead, else None."""
    value = str(value or "")
    return int(value) if value.isdigit() and time.time() < int(value) < time.time() + 366 * 86400 else None


def sale_times(data, released=None):
    """(release, end, problem) from the website's fields. released: the item's current release time."""
    sale = data.get("sale") or "permanent"
    if sale == "removed":
        return released, 0, None
    if data.get("release") == "later":
        starts = _time(data.get("starts"))
        if starts is None:
            return None, None, "Choose a release time that is not in the past, up to a year ahead."
    else:  # now: something already out keeps its release date
        starts = released if released and released <= time.time() else None
        if released and released > time.time():
            starts = int(time.time())
    if sale == "permanent":
        return starts, None, None
    until = _time(data.get("until"))
    if sale != "limited" or until is None or until <= (starts or 0):
        return None, None, "Choose an end time that is not before the release, up to a year ahead."
    return starts, until, None


def change_sale(data, path=None, upload=None):
    item = (str(data.get("kind")), str(data.get("key")))
    deleted = {(row["kind"], key_of(row)) for row in rows(path) if row["hidden"] == 2}
    if item not in item_ids.CODES or item in cosmetics.STARTERS or item in deleted:
        return "That item can't be changed."
    starts, until, problem = sale_times(data, cosmetics.SALES.get(item, (None, None))[0])
    custom = {(row["kind"], key_of(row)) for row in rows(path)}
    if not problem and "price" in data and data["price"] and item not in custom:
        problem = edit_builtin(*item, data, path, upload)
    if problem:
        return problem
    set_sale(*item, until, path, starts)
    load(path)
    return "Saved. Owners keep what they have."


def delete(data, path=None):
    item_id = str(data.get("id", ""))
    if not item_id.isdigit() or not _run(path, "SELECT 1 FROM shop_items WHERE id = ? AND hidden != 2", int(item_id)):
        return "That item was not found."
    kind, name = _run(path, "SELECT kind, name FROM shop_items WHERE id = ?", int(item_id))[0]
    _run(path, "UPDATE shop_items SET hidden = 2 WHERE id = ?", int(item_id))
    set_sale(kind, key_of({"kind": kind, "name": name, "id": item_id}), 0, path)
    load(path)
    return "Item deleted. Members who bought it keep it."


def listing():
    """Every shop item, for the staff page."""
    from . import games, kitchen
    from .item_info import name_of
    from .shop import WEAPON_NOTES
    items = rows()
    custom = {(item["kind"], key_of(item)): item for item in items}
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
        starts, until = cosmetics.SALES.get((kind, key), (None, None))
        entry = {"kind": kind, "key": key, "name": name_of(kind, key), "about": about, "price": price,
                 "starts": starts, "until": until, "starter": (kind, key) in cosmetics.STARTERS}
        if kind == "kitchen":
            entry["delivery"] = key in kitchen.delivery_tools()
        if (kind, key) in custom:
            entry.update({k: custom[kind, key][k] for k in ("id", "color1", "color2", "pattern", "picture")})
            if kind in ("weapons", "kitchen"):
                stats = json.loads(custom[kind, key]["stats"])
                entry["stats"] = tool_fields(stats) if kind == "kitchen" else stats
            picture = f"x{custom[kind, key]['id']}"
            if kind != "backgrounds" and picture in pictures.CUSTOM:
                entry["thumb"] = _thumb(picture)
        if kind == "kitchen":
            entry["prices"] = list(kitchen.UPGRADES[key][2][1:])
            entry["uses"] = list(kitchen.TOOL_USES[key][:len(kitchen.UPGRADES[key][2])])
        elif kind == "weapons" and key in games.DURABILITY:
            entry["prices"] = list(games.WEAPON_UPGRADES.get(key, ()))
            entry["uses"] = [games.durability(key, n) for n in range(1, len(entry["prices"]) + 2)]
        if (kind, key) in pictures.GEAR:
            entry["art"], entry["thumb"] = True, _thumb(f"b_{kind}_{key}")
        result.append(entry)
    return result


def save(data, author, path=None, upload=None):
    """Create or update an item from the website form. Returns the message to show.

    data["look"]: "image" for a picture, "colors" for a painted background, "none" for no picture.
    upload: a new picture as a data URL. Without one, an item keeps the picture it has.
    """
    kind, name = data.get("kind"), " ".join(str(data.get("name", "")).split())
    about, price = " ".join(str(data.get("about", "")).split()), str(data.get("price", ""))
    colors = [str(data.get(field) or "#222327").lower() for field in ("color1", "color2")]
    pattern = data.get("pattern") or "none"
    item_id, look = str(data.get("id", "")), data.get("look")
    if kind not in KINDS or not 2 <= len(name) <= 40 or not 1 <= len(about) <= 100:
        return "Use a name of 2 to 40 characters and a description of up to 100."
    if not price.isdigit() or not 1 <= int(price) <= 10_000_000:
        return "Use a price between 1 and 10,000,000."
    if pattern == "image":  # an item that had a picture is switching back to colours
        pattern = "none"
    if pattern not in PATTERNS or not all(re.fullmatch("#[0-9a-f]{6}", color) for color in colors):
        return "That design isn't valid."
    stats = None
    if kind == "weapons":
        from . import games
        stats, prices = weapon_stats(data), later_prices(data)
        if not stats or prices is None or not re.fullmatch("[A-Za-z][A-Za-z ]*", name):
            return "Use letters for the name and keep the weapon's numbers in range."
        old_name = item_id.isdigit() and _run(path, "SELECT name FROM shop_items WHERE id = ?", int(item_id))
        if old_name:
            name = old_name[0][0]  # owners hold it by name, so it stays
        taken = {} if old_name else {key: key for key in games.WEAPONS}
        key = name.lower()
        stats = [*stats, prices]
    elif kind == "kitchen":
        from . import kitchen
        stats = tool_stats(data)
        if not stats:
            return "Keep the tool's numbers in range."
        taken = {tool[0].lower(): tool_key for tool_key, tool in kitchen.UPGRADES.items()}
        key = f"x{item_id}"
    else:
        taken = {entry[0].lower(): key for key, entry in cosmetics.KINDS[kind][0].items()}
        key = f"x{item_id}"
    if taken.get(name.lower(), key) != key:
        return "That name is not available. Choose another."
    released = cosmetics.SALES.get((kind, key), (None, None))[0]
    starts, until, problem = sale_times(data, released)
    if problem:
        return problem
    if not item_id and starts is None:
        starts = int(time.time())  # a new item is released as it is added
    old = None
    levels = levels_of(kind, stats) if stats else 1
    if item_id:
        found = item_id.isdigit() and _run(
            path, "SELECT picture FROM shop_items WHERE id = ? AND kind = ? AND hidden != 2", int(item_id), kind)
        if not found:
            return "That item was not found."
        old = found[0][0]
        if stats and not upload:
            before = _run(path, "SELECT stats FROM shop_items WHERE id = ?", int(item_id))[0][0]
            if levels_of(kind, json.loads(before)) != levels:
                return "Upload a card for every level when you change the number of levels."
    image = read_picture(upload, kind, levels) if upload else None
    if upload and image is None:
        return "That picture couldn't be read. Use a PNG, JPEG or WebP image."
    if look == "image":
        if not image and not old:
            return "Choose a picture first."
        pattern = "image"
    values = (name, about, int(price), *colors, pattern, 0)
    if item_id:
        _run(path, "UPDATE shop_items SET name=?, about=?, price=?, color1=?, color2=?, pattern=?, hidden=? WHERE id=?",
             *values, int(item_id))
    else:
        _run(path, "INSERT INTO shop_items (name, about, price, color1, color2, pattern, hidden, kind, author) "
                   "VALUES (?,?,?,?,?,?,?,?,?)", *values, kind, author)
    if not item_id:
        item_id = _run(path, "SELECT MAX(id) FROM shop_items")[0][0]
    if stats:
        _run(path, "UPDATE shop_items SET stats=? WHERE id=?", json.dumps(stats), int(item_id))
    if image:
        _run(path, "UPDATE shop_items SET image=?, picture=? WHERE id=?",
             image, hashlib.sha1(image).hexdigest()[:12], int(item_id))
    elif look in ("colors", "none"):
        _run(path, "UPDATE shop_items SET image=NULL, picture=NULL WHERE id=?", int(item_id))
    set_sale(kind, key if kind == "weapons" else f"x{item_id}", until, path, starts)
    load(path)
    return f"Saved {name}."
