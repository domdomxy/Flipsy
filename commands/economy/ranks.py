"""The economy level: global, earned by working. Separate from each server's chat levels."""
import math

# XP per job. Gambling, trading and gifts give none, so coins can't buy levels.
DAILY_XP = 100
COOK_XP = 10
DELIVER_XP = 40
HUNT_XP = 15
LEVEL_BONUS = 100  # coins for reaching level N are N times this


def xp_needed(level):
    """Total XP at which a level starts: 100, 300, 600, 1000..."""
    return 50 * level * (level + 1)


def level_of(xp):
    return (math.isqrt(2500 + 200 * xp) - 50) // 100


def progress(xp):
    """(level, XP into it, XP the level takes)."""
    level = level_of(xp)
    return level, xp - xp_needed(level), xp_needed(level + 1) - xp_needed(level)


def gain(wallet, amount, multiplier=1.0):
    """Add XP to a wallet and pay the bonus for every level passed."""
    before = level_of(wallet["xp"])
    earned = max(1, round(amount * multiplier))
    wallet["xp"] += earned
    for level in range(before + 1, level_of(wallet["xp"]) + 1):
        wallet["balance"] += level * LEVEL_BONUS
    return earned
