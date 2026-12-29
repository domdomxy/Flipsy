"""Draws website previews with the same code as /rank and /leaderboard, so they match exactly."""
import base64

from commands.economy import cosmetics
from commands.economy.store import Wallets
from commands.levels.cards import create_leaderboard_card, create_rank_card
from commands.levels.progression import calculate_level, progress_for


async def render(bot, guild, user_id, data):
    """A PNG data URL with the member's tried-on choices, or "" if it can't be drawn."""
    member, levels = guild.get_member(user_id), bot.get_cog("Levels")
    if member is None or levels is None:
        return ""
    wallets = Wallets()
    wallet = wallets.wallet(guild.id, user_id)
    for field, kind in (("background", "backgrounds"), ("frame", "frames"), ("board", "boards")):
        if data.get(field) in cosmetics.KINDS[kind][0]:
            wallet[field] = data[field]

    if data.get("view") == "boards":
        rows = levels.store.leaderboard(guild.id, 0, 10, "overall")  # the first page
        looks = {uid: wallet if uid == user_id else wallets.wallet(guild.id, uid) for uid, _, _ in rows}
        image = await create_leaderboard_card(
            guild, rows, 0, 10, board=wallet["board"],
            frames={uid: look["frame"] for uid, look in looks.items()},
            backgrounds={uid: look["background"] for uid, look in looks.items()})
    else:
        total = levels.store.total_xp(guild.id, user_id)
        level = calculate_level(total)
        position, _ = levels.store.standing(guild.id, user_id)
        weekly, weekly_xp = levels.store.standing(guild.id, user_id, "weekly")
        image = await create_rank_card(member, level, *progress_for(total, level), (position, weekly, weekly_xp),
                                       background=wallet["background"], frame=wallet["frame"])
    return "data:image/png;base64," + base64.b64encode(image.getvalue()).decode()
