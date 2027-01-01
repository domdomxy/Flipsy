"""!inventory: everything a member owns, one shelf at a time."""
from core.ui import make_embed

from . import cosmetics, games, kitchen
from .icons import look, named
from .item_ids import ANIMAL_CODES, CODES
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
            most = games.durability(key, wallet.get("weapon_levels", {}).get(key, 1)) if key in games.DURABILITY else None
            detail = f"{wallet['uses'].get(key, most)}/{most} hunts left" if most else "Never breaks"
            rows.append((f"`{CODES['weapons', key]}` {named(key, key.title())}", detail + (", equipped" if key == wallet["weapon"] else "")))
        return rows
    if shelf == "trophies":
        return [(f"`{ANIMAL_CODES[name]}` {named(name, name.title())}", f"x{count}") for name, count in wallet["trophies"].items() if count]
    if shelf == "tools":
        return [(named(key, kitchen.UPGRADES[key][0]), f"Level {level}/{len(kitchen.UPGRADES[key][2])}")
                for key, level in wallet["upgrades"].items() if level]
    if shelf == "looks":
        groups = []
        for label, kind in (("Backgrounds", "backgrounds"), ("Leaderboard", "boards"), ("Frames", "frames"), ("Collectibles", "collectibles")):
            catalog, owned, active, free = cosmetics.KINDS[kind]
            keys = [key for key in catalog if key == free or key in wallet.get(owned, [])]
            lines = [f"`{CODES[kind, key]}` " + look(key, ("\u2705 " if key == wallet.get(active, free) else "") + catalog[key][0])
                     for key in keys]
            if kind == "collectibles" and keys == [free]:
                continue  # nothing collected yet
            groups.append((label, "\n".join(lines)))
        return groups
    return [(named(name), kitchen.DISHES[name]) for name in kitchen.DISHES if name in wallet["dishes"]]


async def open_inventory(ctx, wallets, member):
    def render(shelf):
        rows = items(wallets.wallet(ctx.guild.id, member.id), shelf)
        pages = []
        for start in range(0, max(len(rows), 1), PER_PAGE):
            embed = make_embed(ctx, f"{member.display_name}: {SHELVES[shelf][0]}",
                               None if rows else "Nothing here yet.", "brand")
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.set_footer(text=f"Tip: buy with `{ctx.clean_prefix}shop`, equip with `{ctx.clean_prefix}use <id>`")
            shown = rows[start:start + PER_PAGE]
            if shelf == "looks":  # one titled list per group, with a gap between them
                embed.description = "\n\n".join(f"**{group}**\n{owned}" for group, owned in shown)
            else:
                for name, detail in shown:
                    embed.add_field(name=name, value=detail)
            pages.append(embed)
        return pages

    await send_tabs(ctx, SHELVES, render, "weapons")
