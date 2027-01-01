"""Scene backgrounds, and the kitchens, delivery places and hunting areas staff add from the website."""
import base64
import io
import re
import sqlite3
from contextlib import closing

from PIL import Image, ImageOps

from core.config import ECONOMY_DATABASE

from . import games, item_ids, kitchen
from .store import ANIMAL_ITEMS

SIZES = {"kitchen": (800, 340), "place": (800, 340), "area": (800, 480), "gear": (800, 340)}
BUILTIN = {"kitchen": kitchen.KITCHENS, "place": kitchen.DELIVER_PLACES, "area": games.HUNT_AREAS}
PICTURES = {}  # (kind, name): JPEG bytes
BASE_ANIMALS = dict(games.ANIMALS)
SPRITES = {}  # name: uploaded picture
MOST = 10  # added per kind; Discord menus are short


def _run(path, query, *values):
    with closing(sqlite3.connect(path or ECONOMY_DATABASE)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS world (kind TEXT, name TEXT, level INTEGER, pay INTEGER, "
                       "animals TEXT, image BLOB, PRIMARY KEY (kind, name))")
            return db.execute(query, values).fetchall()


def names(kind):
    return [entry[1] for entry in BUILTIN[kind]] if kind in BUILTIN else list(games.WEAPONS)


def _animals(path, query, *values):
    _run(path, "CREATE TABLE IF NOT EXISTS animals (id INTEGER PRIMARY KEY, name TEXT UNIQUE, weight INTEGER, "
               "pay INTEGER, moves INTEGER, areas TEXT, image BLOB, hidden INTEGER)")
    return _run(path, query, *values)


def _load_animals(path):
    """Returns {area: added animals} and the removed ones. Removed animals stay known, as members hold them."""
    games.ANIMALS.clear()
    games.ANIMALS.update(BASE_ANIMALS)
    SPRITES.clear()
    homes, gone = {}, set()
    for number, name, weight, pay, moves, areas, image, hidden in _animals(path, "SELECT * FROM animals"):
        games.ANIMALS[name] = (weight, pay, moves / 100)
        if image:
            SPRITES[name] = image
        if name not in BASE_ANIMALS:
            code = f"a{100 + number}"
            item_ids.ANIMAL_IDS[code], item_ids.ANIMAL_CODES[name] = name, code
            ANIMAL_ITEMS[name] = name
            if hidden:
                gone.add(name)
            for area in filter(None, areas.split(",")):
                if not hidden:
                    homes.setdefault(area, []).append(name)
    return homes, gone


def save_animal(data, picture=None, path=None):
    name = " ".join(str(data.get("name", "")).split()).lower()
    values = [str(data.get(field, "")) for field in ("weight", "pay", "moves")]
    limits = ((1, 100), (1, 10000), (0, 80))
    if not re.fullmatch("[a-z][a-z ]{1,29}", name) or not all(
            v.isdigit() and low <= int(v) <= high for v, (low, high) in zip(values, limits)):
        return "Use letters for the name, weight 1 to 100, pay 1 to 10,000 and move chance 0 to 80."
    added = name not in BASE_ANIMALS
    areas = [a for a in str(data.get("areas", "")).split(",") if a in [e[1] for e in games.HUNT_AREAS]]
    old = _animals(path, "SELECT id, image FROM animals WHERE name = ?", name)
    image = old[0][1] if old else None
    if picture:
        image = _jpeg(picture, (400, 400))
        if not image:
            return "That picture couldn't be read."
    if added and (not areas or not image):
        return "A new animal needs a picture and at least one hunting area."
    _animals(path, "INSERT OR REPLACE INTO animals VALUES (?,?,?,?,?,?,?,0)",
             old[0][0] if old else None, name, *map(int, values), ",".join(areas), image)
    load(path)
    return f"Saved {name}."


def delete_animal(data, path=None):
    name = str(data.get("name"))
    if name in BASE_ANIMALS:  # back to its original numbers and drawing
        _animals(path, "DELETE FROM animals WHERE name = ?", name)
    else:
        _animals(path, "UPDATE animals SET hidden = 1 WHERE name = ?", name)
    load(path)
    return "Removed. Members keep the ones they caught."


def animal_listing():
    rows = {r[1]: r for r in _animals(None, "SELECT * FROM animals")}
    result = []
    for name, (weight, pay, moves) in games.ANIMALS.items():
        row = rows.get(name)
        if row and row[7]:
            continue
        entry = {"name": name, "weight": weight, "pay": pay, "moves": round(moves * 100),
                 "added": name not in BASE_ANIMALS, "edited": bool(row),
                 "areas": [a[1] for a in games.HUNT_AREAS if name in a[3]]}
        if name in SPRITES:
            entry["thumb"] = _thumb(SPRITES[name])
        result.append(entry)
    return result


def _jpeg(picture, size):
    try:
        raw = base64.b64decode(picture.split(",", 1)[1])
        with Image.open(io.BytesIO(raw), formats=("JPEG",)) as source:
            output = io.BytesIO()
            ImageOps.fit(source.convert("RGB"), size).save(output, "JPEG", quality=90)
        return output.getvalue()
    except (OSError, ValueError, IndexError):
        return None


def _thumb(image):
    with Image.open(io.BytesIO(image)) as source:
        source.thumbnail((240, 240))
        output = io.BytesIO()
        source.save(output, "WEBP", quality=75)
    return "data:image/webp;base64," + base64.b64encode(output.getvalue()).decode()


def load(path=None):
    """pay: coins for a delivery place, otherwise a percentage multiplier."""
    homes, gone = _load_animals(path)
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
                added[kind].append((level, name, pay / 100, tuple(a for a in animals.split(",") if a in games.ANIMALS and a not in gone) or ("rabbit",)))
    level_of = lambda entry: entry[0]
    kitchen.KITCHENS = tuple(sorted(BUILTIN["kitchen"] + tuple(added["kitchen"]), key=level_of))
    kitchen.DELIVER_PLACES = tuple(sorted(BUILTIN["place"] + tuple(added["place"]), key=level_of))
    areas = sorted(BUILTIN["area"] + tuple(added["area"]), key=level_of)
    games.HUNT_AREAS = tuple((level, name, pay, tuple(dict.fromkeys((*pool, *homes.get(name, ())))))
                             for level, name, pay, pool in areas)


def backdrop(kind, name, image):
    """Paint the uploaded picture over the whole canvas. False if there is none."""
    if (kind, name) not in PICTURES:
        return False
    with Image.open(io.BytesIO(PICTURES[kind, name])) as source:
        image.paste(ImageOps.fit(source.convert("RGB"), image.size))
    return True


def save(data, picture=None, path=None):
    if data.get("kind") == "animal":
        return save_animal(data, picture, path)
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
    if data.get("kind") == "animal":
        return delete_animal(data, path)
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
