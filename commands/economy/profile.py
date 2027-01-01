"""The profile and its pages. Several commands open it on a particular page."""
import time

import discord

from core.ui import make_embed

from ..levels.progression import calculate_level, progress_for
from .icons import named
from . import games, kitchen, ranks
from .games import HUNT_WAIT
from .shop import kitchen_offers, weapon_offers
from .tabs import EmbedTabView
from core.website import website_link

TABS = {
    "overview": ("Overview", "Levels, noodles and gear"),
    "kitchen": ("Kitchen", "Tools and recipe book"),
    "hunting": ("Hunting", "Weapons and trophies"),
    "cooldowns": ("Cooldowns", "What's ready now"),
}


def overview(ctx, embed, member, wallets, wallet):
    place = wallets.place(ctx.guild.id, member.id)
    left = wallet["uses"].get(wallet["weapon"])
    embed.add_field(name="Balance", value=kitchen.coins(wallet["balance"]))
    embed.add_field(name="Rich rank", value=f"#{place}" if place else "Unranked")
    embed.add_field(name="Daily streak", value=f"{wallet['streak']} day{'' if wallet['streak'] == 1 else 's'}")

    level, into, takes = ranks.progress(wallet["xp"])
    embed.add_field(name="Economy level", value=f"**{level}**\n{into:,} / {takes:,} XP")
    levels = ctx.bot.get_cog("Levels")
    if levels:
        xp = levels.store.total_xp(ctx.guild.id, member.id)
        level = calculate_level(xp)
        current, needed = progress_for(xp, level)
        embed.add_field(name="Server level", value=f"**{level}**\n{current:,} / {needed:,} XP")
    weapon = wallet["weapon"].title()
    embed.add_field(name="Weapon", value=weapon + (f"\n{left} hunts left" if left else ""))


def kitchen_page(new_page, wallet):
    """Recipe book first (that's what !recipes is for), then the tools."""
    found = wallet["dishes"]
    book = new_page("Recipe book")
    book.description = f"{len(found)} of {len(kitchen.DISHES)} dishes found."
    if len(found) < len(kitchen.DISHES):
        book.description += f" Finish it for {kitchen.coins(kitchen.BOOK_BONUS)}."
    for rarity in kitchen.RARITIES:
        dishes = [name for name, kind in kitchen.DISHES.items() if kind == rarity]
        lines = [named(name) for name in dishes if name in found]
        hidden = len(dishes) - len(lines)
        if hidden:
            lines.append(f"*{hidden} to find*")
        book.add_field(name=rarity, value="\n".join(lines))

    tools = new_page("Kitchen tools")
    for offer in kitchen_offers(wallet):
        _, effect, prices = kitchen.UPGRADES[offer.key]
        level = wallet["upgrades"].get(offer.key, 0)
        if offer.action == "buy":
            status = f"Next: {kitchen.coins(offer.price)}"
        else:
            status = offer.status  # maxed out, or the level that unlocks it
        tools.add_field(name=f"{named(offer.key, offer.name)} ({level}/{len(prices)})",
                        value=f"{effect} per level\n{status}", inline=False)
    return [book, tools]


def hunting_page(new_page, wallet):
    weapons = new_page("Weapons")
    for offer in weapon_offers(wallet):
        _, shots, accuracy, spread = games.WEAPONS[offer.key]
        lasts = games.durability(offer.key) if offer.key in games.DURABILITY else None
        stats = f"{shots} shots, {accuracy:.0%} hit" + (", wide aim" if spread else "")
        if offer.action == "buy":
            status = kitchen.coins(offer.price) + f", lasts {lasts} hunts"
        else:
            status = offer.status  # equipped, owned or locked
        weapons.add_field(name=named(offer.key, offer.name), value=f"{stats}\n{status}", inline=False)

    trophies = new_page("Trophies")
    for name, count in wallet["trophies"].items():
        trophies.add_field(name=named(name, name.title()), value=f"x{count}")
    if not wallet["trophies"]:
        trophies.description = "Nothing caught yet."
    return [weapons, trophies]


def cooldowns_page(embed, wallet):
    now = time.time()
    waits = (
        ("Daily", kitchen.daily_ready(wallet["daily_at"])),
        ("Deliver", wallet["delivered_at"] + kitchen.deliver_wait(wallet.get("delivered_to"), wallet["upgrades"])),
        ("Cook", wallet["cooked_at"] + kitchen.cook_wait(wallet["upgrades"])),
        ("Hunt", wallet["hunted_at"] + HUNT_WAIT),
    )
    for name, ready in waits:
        embed.add_field(name=name, value="Ready" if now >= ready else f"<t:{int(ready) + 1}:R>")
    done = min(kitchen.goal_progress(wallet, now), kitchen.GOAL_COOKS)
    embed.add_field(name="Daily goal", value=f"{done}/{kitchen.GOAL_COOKS} dishes", inline=False)


async def open_profile(ctx, wallets, member, tab="overview"):
    # Cooldowns are only useful to their owner.
    tabs = {key: value for key, value in TABS.items() if key != "cooldowns" or member == ctx.author}

    def render(key):
        wallet = wallets.wallet(ctx.guild.id, member.id)  # read again, so pages stay current

        def new_page(title=tabs[key][0]):
            # The member goes in the author line, so titles only need to name the page.
            embed = make_embed(ctx, title, None, "brand")
            embed.set_author(name=member.display_name, icon_url=member.display_avatar.url)
            return embed

        if key == "kitchen":
            return kitchen_page(new_page, wallet)
        if key == "hunting":
            return hunting_page(new_page, wallet)
        embed = new_page()
        if key == "overview":
            overview(ctx, embed, member, wallets, wallet)
        else:
            cooldowns_page(embed, wallet)
        return embed

    link = website_link(ctx)
    view = EmbedTabView(ctx.author.id, tabs, render, tab, link)
    if hasattr(ctx, "replied"):
        ctx.replied = True  # the link is already in the embed
    view.message = await ctx.send(embed=view.embed, view=view, allowed_mentions=discord.AllowedMentions.none())
