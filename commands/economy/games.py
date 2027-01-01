"""Rules and odds of the casino and hunting games, with nothing Discord in them."""
import random

from .kitchen import MAX_BET

HUNT_WAIT = 25
COLUMNS, ROWS = 5, 3
HUNT_TURNS = 12
# The reward depends on how cleanly the animal was caught.
CLEAN_BONUS = 1.25   # one shot, with no more moves than FREE_MOVES
FREE_MOVES = 3       # enough to reach any square from where the aim starts
MOVE_COST = 0.05     # off for each move beyond those
SHOT_COST = 0.20     # off for each shot after the first
LOWEST_BONUS = 0.50

# name: (price, shots, hit chance, reaches neighbouring squares)
WEAPONS = {
    "slingshot": (0, 3, 0.45, False),
    "bow": (1500, 3, 0.60, False),
    "shotgun": (5000, 3, 0.65, True),
    "rifle": (12000, 4, 0.70, False),
}
# How many hunts a bought weapon lasts. The free slingshot never breaks.
DURABILITY = {"bow": 10, "shotgun": 15, "rifle": 20}
# weapon: prices of level 2 and up
WEAPON_UPGRADES = {"bow": (3000, 6000), "shotgun": (9000, 15000), "rifle": (18000, 30000)}
WEAPON_USES = {}  # weapon: hunts at each level, when staff have set them


def durability(weapon, level=1):
    uses = WEAPON_USES.get(weapon)
    return uses[min(level, len(uses)) - 1] if uses else DURABILITY[weapon] * (1 + 2 * level) // 3


def accuracy_at(weapon, level=1):
    return min(0.95, WEAPONS[weapon][2] + 0.05 * (level - 1))


WEAPON_LEVELS = {"slingshot": 0, "bow": 0, "shotgun": 3, "rifle": 6}
# name: (how often it appears, pay, chance it moves after your turn)
ANIMALS = {
    "rabbit": (40, 60, 0.27),
    "duck": (30, 80, 0.32),
    "deer": (18, 200, 0.22),
    "boar": (10, 300, 0.19),
    "wolf": (12, 450, 0.30),
    "bear": (6, 700, 0.25),
    "golden stag": (2, 1200, 0.42),
    "squirrel": (30, 80, 0.32),
    "frog": (40, 70, 0.27),
    "crocodile": (10, 300, 0.19),
    "goat": (18, 220, 0.22),
    "eagle": (10, 350, 0.35),
    "drake": (3, 1500, 0.42),
}
HUNT_AREAS = (
    (0, "Whispering Woods", 1.0, ("rabbit", "squirrel", "deer")),
    (2, "Misty Marsh", 1.25, ("frog", "duck", "crocodile")),
    (5, "Highland Ridge", 1.5, ("goat", "wolf", "eagle")),
    (8, "Dragon's Hollow", 2.0, ("boar", "bear", "golden stag", "drake")),
)


def unlocked_areas(level):
    """All (req_level, area name, pay multiplier, animal pool) unlocked at this economy level."""
    return [entry for entry in HUNT_AREAS if level >= entry[0]]


def hunt_area(level, chosen=None):
    """(area name, pay multiplier, animal pool) for chosen area if unlocked, else highest unlocked."""
    unlocked = unlocked_areas(level)
    if chosen:
        for _, name, mult, pool in unlocked:
            if name == chosen:
                return name, mult, pool
    _, name, mult, pool = unlocked[-1]
    return name, mult, pool


class Hunt:
    def __init__(self, weapon, rng=random, level=0, area=None, weapon_level=1):
        self.rng = rng
        self.weapon = weapon
        _, self.shots, self.accuracy, self.spread = WEAPONS[weapon]
        self.weapon_level = weapon_level
        self.accuracy = accuracy_at(weapon, weapon_level)
        self.area, self.pay_multiplier, pool = hunt_area(level, area)
        self.animal = rng.choices(pool, [ANIMALS[a][0] for a in pool])[0]
        self.aim = (COLUMNS // 2, ROWS // 2)
        self.target = self.aim
        while self.target == self.aim:
            self.target = (rng.randrange(COLUMNS), rng.randrange(ROWS))
        self.turns = HUNT_TURNS
        self.moves = self.fired = 0
        self.state = "playing"  # then "hit" or "escaped"
        article = "An" if self.animal[0] in "aeiou" else "A"
        self.note = f"{article} {self.animal} appears. Line up your shot."

    def _end_turn(self):
        self.turns -= 1
        if self.turns <= 0 or self.shots <= 0:
            self.state = "escaped"
            self.note = f"The {self.animal} got away."
        elif self.rng.random() < ANIMALS[self.animal][2]:
            x, y = self.target
            self.target = self.rng.choice([(a, b) for a, b in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
                                           if 0 <= a < COLUMNS and 0 <= b < ROWS])
            self.note += " It moved!"

    def move(self, dx, dy):
        if self.state == "playing":
            x, y = self.aim
            self.aim = (min(max(x + dx, 0), COLUMNS - 1), min(max(y + dy, 0), ROWS - 1))
            self.note = "You shift your aim."
            self.moves += 1
            self._end_turn()

    def shoot(self):
        if self.state != "playing":
            return
        self.shots -= 1
        self.fired += 1
        distance = abs(self.aim[0] - self.target[0]) + abs(self.aim[1] - self.target[1])
        in_reach = distance <= (1 if self.spread else 0)
        if in_reach and self.rng.random() < self.accuracy:
            self.state = "hit"
            self.note = f"Clean hit on the {self.animal}!"
            return
        self.note = "So close, the shot went wide." if in_reach else "Missed."
        self._end_turn()

    @property
    def bonus(self):
        """What the moves and shots used so far multiply the reward by."""
        cost = MOVE_COST * max(0, self.moves - FREE_MOVES) + SHOT_COST * max(0, self.fired - 1)
        return round(max(LOWEST_BONUS, CLEAN_BONUS - cost), 2)

    @property
    def pay(self):
        if self.state != "hit":
            return 0
        return round(ANIMALS[self.animal][1] * self.pay_multiplier * self.bonus)


def check_bet(bet):
    return 1 <= bet <= MAX_BET


# symbol: total paid back, per noodle bet, for three in a row. A pair returns the bet.
SLOTS = {"🍜": 20, "🥟": 12, "🍤": 10, "🥢": 8, "🍥": 5}


def spin(rng=random):
    reels = [rng.choice(list(SLOTS)) for _ in range(3)]
    kinds = len(set(reels))
    return reels, SLOTS[reels[0]] if kinds == 1 else 1 if kinds == 2 else 0


RED = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}


def roulette(pick, rng=random):
    """(number, colour, total paid back per noodle). pick: red, black, even, odd or 0-36."""
    number = rng.randrange(37)
    colour = "green" if number == 0 else "red" if number in RED else "black"
    if pick.isdigit():
        return number, colour, 36 if int(pick) == number else 0
    parity = None if number == 0 else "even" if number % 2 == 0 else "odd"
    return number, colour, 2 if pick in (colour, parity) else 0


CARDS = ("A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K")


def total(hand):
    value = sum(11 if c == "A" else 10 if c in "JQK" else int(c) for c in hand)
    aces = hand.count("A")
    while value > 21 and aces:
        value, aces = value - 10, aces - 1
    return value


class Blackjack:
    def __init__(self, bet, rng=random):
        self.bet, self.rng = bet, rng
        self.player = [self.draw(), self.draw()]
        self.dealer = [self.draw(), self.draw()]
        self.done = total(self.player) == 21

    def draw(self):
        return self.rng.choice(CARDS)

    def hit(self):
        self.player.append(self.draw())
        self.done = total(self.player) >= 21

    def stand(self):
        self.done = True

    def double_down(self):
        self.bet *= 2
        self.player.append(self.draw())
        self.done = True

    def settle(self):
        """(result text, noodles to pay back). Call once the hand is done."""
        mine = total(self.player)
        if mine > 21:
            return "Bust. You lose.", 0
        natural = mine == 21 and len(self.player) == 2
        while total(self.dealer) < 17:
            self.dealer.append(self.draw())
        theirs = total(self.dealer)
        dealer_natural = theirs == 21 and len(self.dealer) == 2
        if natural and not dealer_natural:
            return "Blackjack!", self.bet + self.bet * 3 // 2
        if dealer_natural and not natural:
            return "The dealer has blackjack.", 0
        if theirs > 21 or mine > theirs:
            return "You win!", self.bet * 2
        if mine == theirs:
            return "Push. Your bet is returned.", self.bet
        return "The dealer wins.", 0


# shown in the shop; staff weapons add theirs
WEAPON_NOTES = {
    "slingshot": "Free and never breaks",
    "bow": "A steady first upgrade",
    "shotgun": "Also hits the squares next to your aim",
    "rifle": "Gives you a fourth shot",
}
