"""Scene backgrounds, and the kitchens, delivery places and hunting areas staff add from the website."""
import base64
import io
import re
import sqlite3
from contextlib import closing

from PIL import Image, ImageOps

from core.config import ECONOMY_DATABASE

from . import games, kitchen

SIZES = {"kitchen": (800, 340), "place": (800, 340), "area": (800, 480), "gear": (800, 340)}
BUILTIN = {"kitchen": kitchen.KITCHENS, "place": kitchen.DELIVER_PLACES, "area": games.HUNT_AREAS}
PICTURES = {}  # (kind, name): JPEG bytes
MOST = 10  # added per kind; Discord menus are short


def _run(path, query, *values):
    with closing(sqlite3.connect(path or ECONOMY_DATABASE)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS world (kind TEXT, name TEXT, level INTEGER, pay INTEGER, "
                       "animals TEXT, image BLOB, PRIMARY KEY (kind, name))")
            return db.execute(query, values).fetchall()


def names(kind):
    return [entry[1] for entry in BUILTIN[kind]] if kind in BUILTIN else list(games.WEAPONS)


def load(path=None):
    """pay: coins for a delivery place, otherwise a percentage multiplier."""
    added = {kind: [] for kind in BUILTIN}
    PICTURES.clear()
    for kind, name, level, pay, animals, image in _run(path, "SELECT * FROM world"):
        if image:
            PICTURES[kind, name] = image
        if kind in BUILTIN and name not in names(kind):
            if kind == "kitchen":
                added[kind].append((level, name, pay / 100))
            elif kind == "place":
                added[kind].append((level, name, (pay, pay * 3 // 2)))
            else:
                added[kind].append((level, name, pay / 100, tuple(animals.split(","))))
    level_of = lambda entry: entry[0]
    kitchen.KITCHENS = tuple(sorted(BUILTIN["kitchen"] + tuple(added["kitchen"]), key=level_of))
    kitchen.DELIVER_PLACES = tuple(sorted(BUILTIN["place"] + tuple(added["place"]), key=level_of))
    games.HUNT_AREAS = tuple(sorted(BUILTIN["area"] + tuple(added["area"]), key=level_of))


def backdrop(kind, name, image):
    """Paint the uploaded picture over the whole canvas. False if there is none."""
    if (kind, name) not in PICTURES:
        return False
    with Image.open(io.BytesIO(PICTURES[kind, name])) as source:
        image.paste(ImageOps.fit(source.convert("RGB"), image.size))
    return True


def save(data, picture=None, path=None):
    kind, name = str(data.get("kind")), " ".join(str(data.get("name", "")).split())
    if kind not in SIZES or not re.fullmatch("[A-Za-z][A-Za-z' ]{1,39}", name):
        return "Use a name of 2 to 40 letters."
    image = None
    if picture:
        try:
            raw = base64.b64decode(picture.split(",", 1)[1])
            with Image.open(io.BytesIO(raw), formats=("JPEG",)) as source:
                output = io.BytesIO()
                ImageOps.fit(source.convert("RGB"), SIZES[kind]).save(output, "JPEG", quality=90)
            image = output.getvalue()
        except (OSError, ValueError, IndexError):
            return "That picture couldn't be read."
    old = _run(path, "SELECT image FROM world WHERE kind = ? AND name = ?", kind, name)
    image = image or (old[0][0] if old else None)
    level, pay, animals = 0, 0, ""
    if kind == "gear" or name in names(kind) and not any(
            r[0] == name for r in _run(path, "SELECT name FROM world WHERE kind = ? AND pay > 0", kind)):
        if name not in names(kind) or not image:
            return "Choose a picture for it."
    else:
        level, pay = str(data.get("level", "")), str(data.get("pay", ""))
        if not level.isdigit() or not pay.isdigit() or int(level) > 100 or not 1 <= int(pay) <= 10000:
            return "Keep the level from 0 to 100 and the pay from 1 to 10,000."
        level, pay = int(level), int(pay)
        if kind == "area":
            chosen = [a.strip().lower() for a in str(data.get("animals", "")).split(",") if a.strip()]
            if not chosen or any(a not in games.ANIMALS for a in chosen):
                return "Choose animals from: " + ", ".join(games.ANIMALS) + "."
            animals = ",".join(chosen)
        if not old and (not image or len(_run(path, "SELECT 1 FROM world WHERE kind = ? AND pay > 0", kind)) >= MOST):
            return f"A new one needs a picture, and there can be {MOST} added at most."
    _run(path, "INSERT OR REPLACE INTO world VALUES (?,?,?,?,?,?)", kind, name, level, pay, animals, image)
    load(path)
    return f"Saved {name}."


def delete(data, path=None):
    """Removes an added scene, or puts a built-in one's drawing back."""
    _run(path, "DELETE FROM world WHERE kind = ? AND name = ?", str(data.get("kind")), str(data.get("name")))
    load(path)
    return "Removed."


def listing():
    rows = {(r[0], r[1]): r for r in _run(None, "SELECT * FROM world")}
    result = []
    for kind in SIZES:
        every = {"kitchen": kitchen.KITCHENS, "place": kitchen.DELIVER_PLACES, "area": games.HUNT_AREAS}.get(kind)
        for name in [e[1] for e in every] if every else names(kind):
            row = rows.get((kind, name))
            entry = {"kind": kind, "name": name, "added": name not in names(kind), "pictured": bool(row and row[5])}
            if entry["added"]:
                entry.update(level=row[2], pay=row[3], animals=row[4])
            if entry["pictured"]:
                with Image.open(io.BytesIO(row[5])) as source:
                    source.thumbnail((240, 240))
                    output = io.BytesIO()
                    source.save(output, "WEBP", quality=75)
                entry["thumb"] = "data:image/webp;base64," + base64.b64encode(output.getvalue()).decode()
            result.append(entry)
    return result


load()
