"""Which tasks each person has, how far along they are, and claiming and rerolling them."""
import datetime
import random
import sqlite3
from contextlib import closing, contextmanager

from core.config import ECONOMY_DATABASE

PERIODS = ("daily", "weekly", "monthly")
# action: (kind, label, then one (target, coins, XP) per period)
POOL = {
    "cook": ("work", "Cook {} dishes", (3, 150, 30), (15, 900, 150), (50, 3500, 500)),
    "deliver": ("work", "Complete {} deliveries", (2, 200, 35), (10, 1100, 175), (30, 4000, 600)),
    "hunt": ("work", "Go hunting {} times", (2, 180, 35), (10, 1000, 175), (30, 3800, 600)),
    "daily": ("work", "Claim {} daily bowl(s)", (1, 80, 15), (4, 800, 150), (15, 4500, 750)),
    "social": ("fun", "Use {} social commands", (3, 120, 25), (15, 700, 120), (50, 2500, 400)),
    "rps": ("fun", "Play {} RPS game(s)", (1, 120, 25), (5, 700, 120), (15, 2500, 400)),
    "duel": ("fun", "Fight {} noodle duel(s)", (1, 120, 25), (5, 700, 120), (15, 2500, 400)),
    "match": ("fun", "Ship or vibecheck {} times", (2, 100, 20), (8, 600, 100), (25, 2000, 350)),
}
# (coins, XP) for claiming every task of a period
BONUS = {"daily": (150, 30), "weekly": (1000, 150), "monthly": (4000, 600)}
DRAW = {"daily": {"work": 2, "fun": 1}, "weekly": {"work": 2, "fun": 2}, "monthly": {"work": 2, "fun": 2}}


def _now(now=None):
    utc = datetime.timezone.utc
    return datetime.datetime.fromtimestamp(now, utc) if now else datetime.datetime.now(utc)


def current_keys(now=None):
    """{period: period_key} in UTC."""
    day = _now(now)
    year, week, _ = day.isocalendar()
    return {"daily": day.strftime("%Y-%m-%d"), "weekly": f"{year}-W{week:02d}",
            "monthly": day.strftime("%Y-%m")}


def resets_at(period, now=None):
    start = _now(now).replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "daily":
        end = start + datetime.timedelta(days=1)
    elif period == "weekly":
        end = start + datetime.timedelta(days=7 - start.weekday())
    else:
        end = (start.replace(day=1) + datetime.timedelta(days=32)).replace(day=1)
    return int(end.timestamp())


class TaskStore:
    def __init__(self, path=ECONOMY_DATABASE):
        self.path = path
        with self._open() as db:
            db.execute("CREATE TABLE IF NOT EXISTS task_progress (user_id INTEGER, period TEXT, "
                       "period_key TEXT, action TEXT, progress INTEGER NOT NULL, "
                       "claimed INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (user_id, period, period_key, action))")
            db.execute("CREATE TABLE IF NOT EXISTS task_slots (user_id INTEGER, period TEXT, period_key TEXT, "
                       "position INTEGER, action TEXT, baseline INTEGER NOT NULL, "
                       "PRIMARY KEY (user_id, period, period_key, position))")
            db.execute("CREATE TABLE IF NOT EXISTS task_bonuses (user_id INTEGER, period TEXT, "
                       "period_key TEXT, PRIMARY KEY (user_id, period, period_key))")
            db.execute("CREATE TABLE IF NOT EXISTS task_slot_rerolls (user_id INTEGER, period TEXT, "
                       "period_key TEXT, position INTEGER, PRIMARY KEY (user_id, period, period_key, position))")

    @contextmanager
    def _open(self):
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db

    def record(self, user_id, action, amount=1, now=None):
        """Count progress. Returns (period, label) for each task this just finished."""
        if action not in POOL:
            return []
        finished = []
        with self._open() as db:
            for period, key in current_keys(now).items():
                who = (user_id, period, key)
                waiting = {item["position"] for item in self._items(db, who) if not item["ready"]}
                db.execute("INSERT INTO task_progress VALUES (?, ?, ?, ?, ?, 0) "
                           "ON CONFLICT(user_id, period, period_key, action) "
                           "DO UPDATE SET progress = progress + excluded.progress",
                           (*who, action, amount))
                finished += [(period, item["label"]) for item in self._items(db, who)
                             if item["ready"] and item["position"] in waiting]
        return finished

    def _progress(self, db, who):
        rows = db.execute("SELECT action, progress, claimed FROM task_progress "
                          "WHERE user_id = ? AND period = ? AND period_key = ?", who)
        return {action: (progress, bool(claimed)) for action, progress, claimed in rows}

    def _items(self, db, who):
        """The person's tasks for one period, drawing them the first time."""
        period = who[1]
        query = ("SELECT position, action, baseline FROM task_slots "
                 "WHERE user_id = ? AND period = ? AND period_key = ? ORDER BY position")
        slots = db.execute(query, who).fetchall()
        if not slots:
            rng = random.Random(repr(who))
            actions = [action for kind, count in DRAW[period].items()
                       for action in rng.sample([a for a, t in POOL.items() if t[0] == kind], count)]
            db.executemany("INSERT INTO task_slots VALUES (?, ?, ?, ?, ?, 0)",
                           [(*who, position, action) for position, action in enumerate(actions)])
            slots = db.execute(query, who).fetchall()
        state = self._progress(db, who)
        rerolled = {position for position, in db.execute(
            "SELECT position FROM task_slot_rerolls WHERE user_id = ? AND period = ? AND period_key = ?", who)}
        items = []
        for position, action, baseline in slots:
            kind, label, *tiers = POOL[action]
            target, coins, xp = tiers[PERIODS.index(period)]
            total, claimed = state.get(action, (0, False))
            progress = max(0, min(total - baseline, target))
            items.append({"position": position, "action": action, "kind": kind, "label": label.format(target),
                          "progress": progress, "target": target, "coins": coins, "xp": xp,
                          "claimed": claimed, "ready": progress >= target and not claimed,
                          # Finished tasks stay, and each slot can be swapped once a period.
                          "can_reroll": progress < target and not claimed and position not in rerolled})
        return items

    def snapshot(self, user_id, period, now=None):
        with self._open() as db:
            return self._items(db, (user_id, period, current_keys(now)[period]))

    def has_ready(self, user_id, now=None):
        return any(item["ready"] for period in PERIODS for item in self.snapshot(user_id, period, now))

    def claim_all(self, user_id, now=None):
        """Claim everything finished, in every period. Returns (coins, xp, count)."""
        coins = xp = count = 0
        with self._open() as db:
            for period, key in current_keys(now).items():
                who = (user_id, period, key)
                for item in self._items(db, who):
                    if item["ready"]:
                        db.execute("UPDATE task_progress SET claimed = 1 WHERE user_id = ? AND period = ? "
                                   "AND period_key = ? AND action = ?", (*who, item["action"]))
                        coins, xp, count = coins + item["coins"], xp + item["xp"], count + 1
        return coins, xp, count

    def claim_bonus(self, user_id, now=None):
        """Pay once for each list that is now fully claimed. Returns (coins, xp, periods)."""
        coins = xp = 0
        periods = []
        with self._open() as db:
            for period, key in current_keys(now).items():
                who = (user_id, period, key)
                if not all(item["claimed"] for item in self._items(db, who)):
                    continue
                if db.execute("INSERT OR IGNORE INTO task_bonuses VALUES (?, ?, ?)", who).rowcount:
                    coins, xp = coins + BONUS[period][0], xp + BONUS[period][1]
                    periods.append(period)
        return coins, xp, periods

    def reroll(self, user_id, period, position, now=None, rng=random):
        """Swap one unfinished task for another of its kind. Returns the new label, or None."""
        who = (user_id, period, current_keys(now)[period])
        with self._open() as db:
            items = self._items(db, who)
            item = next((i for i in items if i["position"] == position and i["can_reroll"]), None)
            if item is None:
                return None
            used = {i["action"] for i in items}
            choices = [a for a, t in POOL.items() if t[0] == item["kind"] and a not in used]
            if not choices:
                return None
            action = rng.choice(choices)
            # Only what's done from now on counts, so a reroll can't hand out finished tasks.
            db.execute("UPDATE task_slots SET action = ?, baseline = ? WHERE user_id = ? AND period = ? "
                       "AND period_key = ? AND position = ?",
                       (action, self._progress(db, who).get(action, (0, False))[0], *who, position))
            db.execute("INSERT INTO task_slot_rerolls VALUES (?, ?, ?, ?)", (*who, position))
            return self._items(db, who)[position]["label"]
