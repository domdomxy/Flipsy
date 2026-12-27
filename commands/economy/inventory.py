"""!inventory: everything a member owns, one shelf at a time."""
from core.ui import make_embed

from . import cosmetics, games, kitchen
from .tabs import send_tabs

PER_PAGE = 6
SHELVES = {
    "weapons": ("Weapons", "What you hunt with"),
    "trophies": ("Trophies", "Animals you've caught"),
    "tools": ("Kitchen tools", "Upgrades for your stall"),
    "looks": ("Cosmetics", "Backgrounds and frames"),
    "dishes": ("Dishes", "Recipes you've cooked"),
}


def items(wallet, shelf):
    """(name, detail) for everything on one shelf."""
    if shelf == "weapons":
        rows = []
        for key in games.WEAPONS:
            if key not in wallet["weapons"]:
                continue
            most = games.DURABILITY.get(key)
            detail = f"{wallet['uses'].get(key, most)}/{most} hunts left" if most else "Never breaks"
            rows.append((key.title(), detail + (", equipped" if key == wallet["weapon"] else "")))
        return rows
    if shelf == "trophies":
        return [(name.title(), f"x{count}") for name, count in wallet["trophies"].items() if count]
    if shelf == "tools":
        return [(kitchen.UPGRADES[key][0], f"Level {level}/{len(kitchen.UPGRADES[key][2])}")
                for key, level in wallet["upgrades"].items() if level]
    if shelf == "looks":
        rows = []
        for label, catalog, owned, active in (("Background", cosmetics.BACKGROUNDS, "backgrounds", "background"),
                                              ("Leaderboard", cosmetics.BOARDS, "boards", "board"),
                                              ("Frame", cosmetics.FRAMES, "frames", "frame")):
            for key in wallet[owned]:
                if key in catalog and key not in ("default", "none"):
                    rows.append((catalog[key][0], label + (", equipped" if key == wallet[active] else "")))
        return rows
    return [(name, kitchen.DISHES[name]) for name in kitchen.DISHES if name in wallet["dishes"]]


async def open_inventory(ctx, wallets, member):
    def render(shelf):
        rows = items(wallets.wallet(ctx.guild.id, member.id), shelf)
        pages = []
        for start in range(0, max(len(rows), 1), PER_PAGE):
            embed = make_embed(ctx, f"{member.display_name}: {SHELVES[shelf][0]}",
                               None if rows else "Nothing here yet.", "brand")
            embed.set_thumbnail(url=member.display_avatar.url)
            for name, detail in rows[start:start + PER_PAGE]:
                embed.add_field(name=name, value=detail)
            pages.append(embed)
        return pages

    await send_tabs(ctx, SHELVES, render, "weapons")
