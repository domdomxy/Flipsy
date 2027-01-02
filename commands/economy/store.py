"""Wallets, shared by every server. Each action is one transaction, so nothing can be claimed twice.

Methods still accept the server ID the command came from, but it doesn't change the data.
"""
import json
import random
import sqlite3
from contextlib import closing

from core.config import ECONOMY_DATABASE
from core.shared import GLOBAL, back_up

from . import cosmetics, games, kitchen, ranks
from .merge import merge_wallets


# Names typed in the trade command, mapped to the stored trophy names.
ANIMAL_ITEMS = {"rabbit": "rabbit", "duck": "duck", "deer": "deer", "boar": "boar",
                "wolf": "wolf", "bear": "bear", "stag": "golden stag", "squirrel": "squirrel",
                "frog": "frog", "crocodile": "crocodile", "goat": "goat", "eagle": "eagle", "drake": "drake"}


STAKES_TABLE = ("CREATE TABLE IF NOT EXISTS pot_stakes (guild_id INTEGER, user_id INTEGER, amount INTEGER, "
                "PRIMARY KEY (guild_id, user_id))")


class EconomyError(Exception):
    """A refused action, with the text to show. until: when a cooldown ends."""

    def __init__(self, message, until=None):
        super().__init__(message)
        self.until = until


class Wallets:
    def __init__(self, path=ECONOMY_DATABASE):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS wallets (guild_id INTEGER, user_id INTEGER, "
                       "balance INTEGER NOT NULL, data TEXT NOT NULL, PRIMARY KEY (guild_id, user_id))")
            db.execute("CREATE TABLE IF NOT EXISTS agreements (guild_id INTEGER, user_id INTEGER, "
                       "version INTEGER NOT NULL, PRIMARY KEY (guild_id, user_id))")
            self._merge_servers(db)

    def _merge_servers(self, db):
        """One-time move from per-server wallets."""
        old = "SELECT 1 FROM {} WHERE guild_id != ? LIMIT 1"
        if not any(db.execute(old.format(table), (GLOBAL,)).fetchone() for table in ("wallets", "agreements")):
            return
        back_up(db, self.path)
        with db:
            db.execute("BEGIN IMMEDIATE")
            for user_id, in db.execute("SELECT DISTINCT user_id FROM wallets").fetchall():
                guilds = db.execute("SELECT guild_id FROM wallets WHERE user_id = ?", (user_id,)).fetchall()
                merged = merge_wallets([self._load(db, guild_id, user_id) for guild_id, in guilds])
                db.execute("DELETE FROM wallets WHERE user_id = ?", (user_id,))
                self._write(db, GLOBAL, user_id, merged)
            db.execute("INSERT OR REPLACE INTO agreements SELECT ?, user_id, MAX(version) "
                       "FROM agreements GROUP BY user_id", (GLOBAL,))
            db.execute("DELETE FROM agreements WHERE guild_id != ?", (GLOBAL,))

    def _read(self, db, guild_id, user_id):
        return self._load(db, GLOBAL, user_id)

    def _load(self, db, guild_id, user_id):
        row = db.execute("SELECT balance, data FROM wallets WHERE guild_id = ? AND user_id = ?",
                         (guild_id, user_id)).fetchone()
        wallet = {"balance": 0, "daily_at": 0, "streak": 0, "cooked_at": 0, "delivered_at": 0, "goal_day": 0, "goal_count": 0, "weapon": "slingshot",
                  "weapons": ["slingshot"], "trophies": {}, "hunted_at": 0, "uses": {}, "tool_uses": {}, "dishes": [], "upgrades": {}, "xp": 0,
                  "hunt_area": None, "kitchen": None, "deliver_place": None,
                  "backgrounds": ["default"], "background": "default", "frames": ["none"], "frame": "none",
                  "boards": ["default"], "board": "default"}
        if row:
            wallet.update(json.loads(row[1]), balance=row[0])
        return wallet

    def _write(self, db, guild_id, user_id, wallet):
        data = {key: value for key, value in wallet.items() if key != "balance"}
        db.execute("INSERT OR REPLACE INTO wallets VALUES (?, ?, ?, ?)",
                   (GLOBAL, user_id, wallet["balance"], json.dumps(data)))

    def _change(self, guild_id, user_id, action):
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                wallet = self._read(db, guild_id, user_id)
                result = action(db, wallet)
                self._write(db, guild_id, user_id, wallet)
                return result

    def wallet(self, guild_id, user_id):
        with closing(sqlite3.connect(self.path)) as db:
            return self._read(db, guild_id, user_id)

    def daily(self, guild_id, user_id, now):
        def action(db, wallet):
            ready = kitchen.daily_ready(wallet["daily_at"])
            if now < ready:
                raise EconomyError(f"Your daily bowl is ready <t:{int(ready) + 1}:R>.", until=ready)
            wallet["streak"], reward = kitchen.daily_reward(wallet["daily_at"], wallet["streak"], now)
            wallet["daily_at"] = now
            wallet["balance"] += reward
            ranks.gain(wallet, ranks.DAILY_XP)
            return reward, wallet["streak"], wallet["balance"]
        return self._change(guild_id, user_id, action)

    def cook(self, guild_id, user_id, now):
        def action(db, wallet):
            ready = wallet["cooked_at"] + kitchen.cook_wait(wallet["upgrades"])
            if now < ready:
                raise EconomyError(f"Your stove is still hot. Cook again <t:{int(ready) + 1}:R>.", until=ready)
            econ_level = ranks.level_of(wallet["xp"])
            chosen_kitchen = wallet.get("kitchen")
            dish, rarity, pay = kitchen.cook(wallet["upgrades"], level=econ_level, kitchen_name=chosen_kitchen)
            new = dish not in wallet["dishes"]
            bonus = 0
            if new:
                wallet["dishes"].append(dish)
                bonus = kitchen.RARITIES[rarity][3]
                if len(wallet["dishes"]) == len(kitchen.DISHES):
                    bonus += kitchen.BOOK_BONUS
            wallet["cooked_at"] = now
            count = kitchen.goal_progress(wallet, now) + 1
            wallet["goal_day"], wallet["goal_count"] = int(now // 86400), count
            goal = kitchen.GOAL_BONUS if count == kitchen.GOAL_COOKS else 0
            wallet["balance"] += goal
            wallet["balance"] += pay + bonus
            xp_mult = 1 + 0.2 * kitchen.power(wallet["upgrades"], "wok")
            ranks.gain(wallet, ranks.COOK_XP, multiplier=xp_mult)
            next_at = now + kitchen.cook_wait(wallet["upgrades"])
            broken = kitchen.wear(wallet, kitchen.COOKING_TOOLS)
            return dict(dish=dish, rarity=rarity, pay=pay, bonus=bonus, new=new,
                        found=len(wallet["dishes"]), goal=goal, balance=wallet["balance"],
                        kitchen=kitchen.kitchen_for(econ_level, chosen_kitchen)[0],
                        next=next_at, broken=broken)
        return self._change(guild_id, user_id, action)

    def deliver(self, guild_id, user_id, now, rng=random):
        def action(db, wallet):
            ready = wallet["delivered_at"] + kitchen.deliver_wait(wallet.get("delivered_to"), wallet["upgrades"])
            if now < ready:
                raise EconomyError(f"You need a rest. Deliver again <t:{int(ready) + 1}:R>.", until=ready)
            econ_level = ranks.level_of(wallet["xp"])
            place, pay = kitchen.deliver_place(econ_level, rng, chosen=wallet.get("deliver_place"))
            pay = round(pay * (1 + 0.10 * kitchen.power(wallet["upgrades"], "bag")))
            if rng.random() < 0.05 * kitchen.power(wallet["upgrades"], "tip"):
                pay *= 2
            wallet["delivered_at"], wallet["delivered_to"] = now, place
            wallet["balance"] += pay
            ranks.gain(wallet, ranks.DELIVER_XP)
            kitchen.wear(wallet, kitchen.delivery_tools())
            return pay, wallet["balance"], place
        return self._change(guild_id, user_id, action)

    def coinflip(self, guild_id, user_id, bet, guess, rng=random):
        def action(db, wallet):
            if not 1 <= bet <= kitchen.MAX_BET:
                raise EconomyError(f"Bet between 1 and {kitchen.MAX_BET:,}.")
            if bet > wallet["balance"]:
                raise EconomyError(f"You only have {kitchen.coins(wallet['balance'])}.")
            side = rng.choice(("heads", "tails"))
            wallet["balance"] += bet if side == guess else -bet
            return side, side == guess, wallet["balance"]
        return self._change(guild_id, user_id, action)

    def arm(self, guild_id, user_id, weapon):
        """Equip a weapon, buying it first if needed. Returns what it cost."""
        def action(db, wallet):
            req = games.WEAPON_LEVELS.get(weapon, 0)
            if weapon not in wallet["weapons"] and ranks.level_of(wallet["xp"]) < req:
                raise EconomyError(f"Reach economy level **{req}** to unlock {weapon}.")
            price = 0 if weapon in wallet["weapons"] else games.WEAPONS[weapon][0]
            if price > wallet["balance"]:
                raise EconomyError(f"You need {kitchen.coins(price - wallet['balance'])} more for that.")
            if weapon not in wallet["weapons"] and not cosmetics.on_sale("weapons", weapon):
                raise EconomyError("That is no longer on sale.")
            wallet["balance"] -= price
            if weapon not in wallet["weapons"]:
                wallet["weapons"].append(weapon)
                if weapon in games.DURABILITY:
                    wallet["uses"][weapon] = games.DURABILITY[weapon]
            wallet["weapon"] = weapon
            return price
        return self._change(guild_id, user_id, action)

    def upgrade_weapon(self, guild_id, user_id, weapon):
        def action(db, wallet):
            prices = games.WEAPON_UPGRADES.get(weapon, ())
            level = wallet.setdefault("weapon_levels", {}).get(weapon, 1)
            if weapon not in wallet["weapons"] or level > len(prices):
                raise EconomyError("That weapon has no higher level.")
            if not cosmetics.on_sale("weapons", weapon):
                raise EconomyError("That is no longer on sale.")
            if wallet["balance"] < prices[level - 1]:
                raise EconomyError(f"You need {kitchen.coins(prices[level - 1] - wallet['balance'])} more for that.")
            wallet["balance"] -= prices[level - 1]
            wallet["weapon_levels"][weapon] = level + 1
            wallet["uses"][weapon] = games.durability(weapon, level + 1)
        return self._change(guild_id, user_id, action)

    def start_hunt(self, guild_id, user_id, now):
        def action(db, wallet):
            ready = wallet["hunted_at"] + games.HUNT_WAIT
            if now < ready:
                raise EconomyError(f"The woods are quiet. Hunt again <t:{int(ready) + 1}:R>.", until=ready)
            weapon = wallet["weapon"]
            if weapon not in games.DURABILITY:
                return weapon, None
            left = wallet["uses"].get(weapon, games.durability(weapon, wallet.get("weapon_levels", {}).get(weapon, 1))) - 1
            if left > 0:
                wallet["uses"][weapon] = left
            elif wallet.get("weapon_levels", {}).get(weapon, 1) > 1:  # worn out: drop a level
                wallet["weapon_levels"][weapon] -= 1
                wallet["uses"][weapon] = games.durability(weapon, wallet["weapon_levels"][weapon])
            else:  # worn out: this is its last hunt
                wallet["uses"].pop(weapon, None)
                wallet["weapons"].remove(weapon)
                wallet["weapon"] = "slingshot"
            return weapon, left
        return self._change(guild_id, user_id, action)

    def end_hunt(self, guild_id, user_id, now):
        """The hunting cooldown counts from here."""
        def action(db, wallet):
            wallet["hunted_at"] = now
        self._change(guild_id, user_id, action)

    def trophy(self, guild_id, user_id, animal, pay):
        def action(db, wallet):
            wallet["trophies"][animal] = wallet["trophies"].get(animal, 0) + 1
            wallet["balance"] += pay
            ranks.gain(wallet, ranks.HUNT_XP)
        self._change(guild_id, user_id, action)

    def _trade_problem(self, seller, buyer, item, amount):
        if item in games.DURABILITY:
            if amount != 1 or item not in seller["weapons"]:
                return f"The seller has one {item} to sell at most."
            if item in buyer["weapons"]:
                return f"The buyer already owns a {item}."
        elif seller["trophies"].get(ANIMAL_ITEMS[item], 0) < amount:
            return f"The seller doesn't have {amount} {item}."
        return None

    def check_trade(self, guild_id, seller_id, buyer_id, item, amount):
        problem = self._trade_problem(self.wallet(guild_id, seller_id), self.wallet(guild_id, buyer_id),
                                      item, amount)
        if problem:
            raise EconomyError(problem)

    def trade(self, guild_id, seller_id, buyer_id, item, price, amount=1):
        """Swap the item for the price, all at once or not at all."""
        def action(db, seller):
            buyer = self._read(db, guild_id, buyer_id)
            problem = self._trade_problem(seller, buyer, item, amount)
            if problem:
                raise EconomyError(problem)
            if buyer["balance"] < price:
                raise EconomyError(f"You need {kitchen.coins(price - buyer['balance'])} more for that.")
            buyer["balance"] -= price
            seller["balance"] += price
            if item in games.DURABILITY:
                seller["weapons"].remove(item)
                buyer["weapons"].append(item)
                buyer["uses"][item] = seller["uses"].pop(item, games.DURABILITY[item])
                buyer.setdefault("weapon_levels", {})[item] = seller.get("weapon_levels", {}).pop(item, 1)
                if seller["weapon"] == item:
                    seller["weapon"] = "slingshot"
            else:
                animal = ANIMAL_ITEMS[item]
                seller["trophies"][animal] -= amount
                if not seller["trophies"][animal]:
                    del seller["trophies"][animal]
                buyer["trophies"][animal] = buyer["trophies"].get(animal, 0) + amount
            self._write(db, guild_id, buyer_id, buyer)
        self._change(guild_id, seller_id, action)

    def _stakes(self, query, *values):
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute(STAKES_TABLE)
                return db.execute(query, values).fetchall()

    def _staked(self, db, guild_id, user_id):
        """Remove a held entry and return its size (0 if there is none)."""
        db.execute(STAKES_TABLE)
        rows = db.execute("DELETE FROM pot_stakes WHERE guild_id = ? AND user_id = ? RETURNING amount",
                          (int(guild_id), int(user_id))).fetchall()
        return rows[0][0] if rows else 0

    def stake(self, guild_id, user_id, amount):
        """Take a pot entry, or change it, and remember it so a restart can't swallow it."""
        def action(db, wallet):
            extra = amount - self._staked(db, guild_id, user_id)
            if extra > wallet["balance"]:  # raising rolls the whole change back
                raise EconomyError(f"You need {kitchen.coins(extra - wallet['balance'])} more for that.")
            wallet["balance"] -= extra
            db.execute("INSERT INTO pot_stakes VALUES (?, ?, ?)", (int(guild_id), int(user_id), amount))
        self._change(guild_id, user_id, action)

    def unstake(self, guild_id, user_id):
        """Give a held entry back. Safe to call twice."""
        def action(db, wallet):
            wallet["balance"] += self._staked(db, guild_id, user_id)
        self._change(guild_id, user_id, action)

    def award(self, guild_id, cooks, winners, bonus=0):
        """Split every held entry, plus the multiplier bonus, between the winners at once. Returns {winner: share}."""
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                total = bonus + sum(self._staked(db, guild_id, user_id) for user_id in cooks)
                part, left = divmod(total, len(winners))
                shares = {user_id: part + (seat < left) for seat, user_id in enumerate(winners)}
                for user_id, share in shares.items():
                    wallet = self._read(db, guild_id, user_id)
                    wallet["balance"] += share
                    self._write(db, guild_id, user_id, wallet)
                return shares

    def refund_held(self):
        """Give back the entries of games a restart cut short."""
        for guild_id, user_id in self._stakes("SELECT guild_id, user_id FROM pot_stakes"):
            self.unstake(guild_id, user_id)

    def adjust(self, guild_id, user_id, amount):
        """Owner gift (or removal, when negative). Never goes below zero."""
        def action(db, wallet):
            wallet["balance"] = max(0, wallet["balance"] + amount)
            return wallet["balance"]
        return self._change(guild_id, user_id, action)

    def buy(self, guild_id, user_id, key):
        def action(db, wallet):
            name, _, prices = kitchen.UPGRADES[key]
            req = kitchen.UPGRADE_LEVELS.get(key, 0)
            if ranks.level_of(wallet["xp"]) < req:
                raise EconomyError(f"Reach economy level **{req}** to unlock {name.lower()}.")
            level = wallet["upgrades"].get(key, 0)
            if not cosmetics.on_sale("kitchen", key):
                raise EconomyError("That is no longer on sale.")
            if level >= len(prices):
                raise EconomyError(f"Your {name.lower()} is already at the top level.")
            if wallet["balance"] < prices[level]:
                raise EconomyError(f"You need {kitchen.coins(prices[level] - wallet['balance'])} more for that.")
            wallet["balance"] -= prices[level]
            wallet["upgrades"][key] = level + 1
            wallet.setdefault("tool_uses", {})[key] = kitchen.TOOL_USES[key][level]
            return name, level + 1, wallet["balance"]
        return self._change(guild_id, user_id, action)

    def give(self, guild_id, giver_id, receiver_id, amount):
        def action(db, wallet):
            if amount > wallet["balance"]:
                raise EconomyError(f"You only have {kitchen.coins(wallet['balance'])}.")
            other = self._read(db, guild_id, receiver_id)
            wallet["balance"] -= amount
            other["balance"] += amount
            self._write(db, guild_id, receiver_id, other)
            return wallet["balance"]
        return self._change(guild_id, giver_id, action)

    def _run(self, query, *parameters):
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                return db.execute(query, parameters).fetchall()

    def has_agreed(self, guild_id, user_id, version):
        rows = self._run("SELECT version FROM agreements WHERE guild_id = ? AND user_id = ?",
                         GLOBAL, user_id)
        return bool(rows) and rows[0][0] >= version

    def agree(self, guild_id, user_id, version):
        self._run("INSERT OR REPLACE INTO agreements VALUES (?, ?, ?)", GLOBAL, user_id, version)

    def buy_cosmetic(self, guild_id, user_id, kind, key):
        """Buy or equip a background (rank card or leaderboard) or icon decoration."""
        catalog, owned_field, active_field, free = cosmetics.KINDS[kind]

        def action(db, wallet):
            owned = wallet.setdefault(owned_field, [free])
            name = catalog[key][0]
            price = catalog[key][2]
            if key in owned:
                wallet[active_field] = key
                return name, 0, wallet["balance"]
            if not cosmetics.on_sale(kind, key):
                raise EconomyError(f"{name} is no longer on sale.")
            if wallet["balance"] < price:
                raise EconomyError(f"You need {kitchen.coins(price - wallet['balance'])} more for {name}.")
            wallet["balance"] -= price
            owned.append(key)
            wallet[active_field] = key
            return name, price, wallet["balance"]
        return self._change(guild_id, user_id, action)

    def grant_task_reward(self, guild_id, user_id, coins_amount, xp_amount):
        """Pay out task coins and XP (with level-up bonuses)."""
        def action(db, wallet):
            wallet["balance"] += coins_amount
            ranks.gain(wallet, xp_amount, multiplier=1.0)
            return wallet["balance"]
        return self._change(guild_id, user_id, action)

    def set_choice(self, guild_id, user_id, field, value):
        """Save the user's preferred hunt_area, kitchen, or deliver_place."""
        def action(db, wallet):
            wallet[field] = value
        self._change(guild_id, user_id, action)

    def meet_guest(self, guild_id, user_id, name):
        """Write a Midnight Pot customer in the guest book; True the first time."""
        def action(db, wallet):
            met = wallet.setdefault("guests", [])
            if name in met:
                return False
            met.append(name)
            return True
        return self._change(guild_id, user_id, action)

    def place(self, guild_id, user_id):
        """Position on the richest list, or None without any coins."""
        balance = self.wallet(guild_id, user_id)["balance"]
        if balance <= 0:
            return None
        return self._run("SELECT COUNT(*) + 1 FROM wallets WHERE guild_id = ? AND balance > ?",
                         GLOBAL, balance)[0][0]

    def pay(self, guild_id, user_id, amount):
        """Take coins, or give them back with a negative amount."""
        def action(db, wallet):
            if amount > wallet["balance"]:
                raise EconomyError(f"You need {kitchen.coins(amount - wallet['balance'])} more for that.")
            wallet["balance"] -= amount
            return wallet["balance"]
        return self._change(guild_id, user_id, action)

    def top_xp(self, limit=10, offset=0):
        """(user_id, economy XP), highest first."""
        return self._run("SELECT user_id, json_extract(data, '$.xp') AS xp FROM wallets "
                         "WHERE guild_id = ? AND xp > 0 ORDER BY xp DESC, user_id LIMIT ? OFFSET ?",
                         GLOBAL, limit, offset)

    def richest(self, guild_id, limit=10, offset=0):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT user_id, balance, json_extract(data, '$.xp') FROM wallets "
                              "WHERE guild_id = ? AND balance > 0 "
                              "ORDER BY balance DESC, user_id ASC LIMIT ? OFFSET ?",
                              (GLOBAL, limit, offset)).fetchall()

    def economy_count(self, by="coins"):
        col = "balance > 0" if by == "coins" else "json_extract(data, '$.xp') > 0"
        return self._run(f"SELECT COUNT(*) FROM wallets WHERE guild_id = ? AND {col}", GLOBAL)[0][0]
