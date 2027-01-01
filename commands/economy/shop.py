"""The shop: pick a category, pick an item, then confirm with a button."""
from dataclasses import dataclass

import discord

from core.website import add_footer

from core.box import container, disable
from core.ui import build_embed

from . import cosmetics, games, item_art, kitchen, pictures, ranks
from .icons import ITEMS, LOOKS
from .item_ids import CODES
from .item_info import name_of
from .store import EconomyError

CATEGORIES = {  # key: (label, description)
    "weapons": ("Weapons", "Hunting gear for /hunt"),
    "kitchen": ("Kitchen tools", "Upgrades for /cook and /deliver"),
    "backgrounds": ("Rank backgrounds", "Custom backgrounds for /rank"),
    "boards": ("Leaderboard backgrounds", "Backgrounds for /leaderboard"),
    "frames": ("Icon decorations", "Avatar frames for /rank and /leaderboard"),
    "collectibles": ("Collectibles", "Keepsakes to own and show off"),
}
PAGE_SIZE = 5
WEAPON_NOTES = games.WEAPON_NOTES


@dataclass(frozen=True)
class Offer:
    key: str
    name: str
    detail: str   # shown in the list
    status: str   # plain text for the menu
    price: int = 0
    action: str = None  # "buy", "equip" or None when there's nothing to do


def weapon_offers(wallet):
    econ_level = ranks.level_of(wallet["xp"])
    for key, (price, shots, accuracy, _) in games.WEAPONS.items():
        req = games.WEAPON_LEVELS.get(key, 0)
        lasts = games.durability(key, wallet.get("weapon_levels", {}).get(key, 1)) if key in games.DURABILITY else None
        detail = (f"{WEAPON_NOTES[key]}.\n-# {shots} shots · {accuracy:.0%} hit chance · "
                  f"{f'lasts {lasts} hunts' if lasts else 'never breaks'}")
        level = wallet.get("weapon_levels", {}).get(key, 1)
        more = games.WEAPON_UPGRADES.get(key, ())
        if more:
            detail += f" · level {level}/{len(more) + 1}"
        if key == wallet["weapon"] and level <= len(more) and cosmetics.on_sale("weapons", key):
            yield Offer(key, key.title(), detail, f"Level {level + 1} for {more[level - 1]:,} coins", more[level - 1], "buy")
        elif key == wallet["weapon"]:
            left = wallet["uses"].get(key)
            yield Offer(key, key.title(), detail, f"Equipped, {left} hunts left" if left else "Equipped")
        elif key in wallet["weapons"]:
            yield Offer(key, key.title(), detail, "Owned", action="equip")
        elif not cosmetics.on_sale("weapons", key):
            continue
        elif econ_level < req:
            yield Offer(key, key.title(), detail, f"Level {req}")
        else:
            yield Offer(key, key.title(), detail, f"{price:,} coins", price, "buy")


def kitchen_offers(wallet):
    econ_level = ranks.level_of(wallet["xp"])
    for key, (name, effect, prices) in kitchen.UPGRADES.items():
        req = kitchen.UPGRADE_LEVELS.get(key, 0)
        level = wallet["upgrades"].get(key, 0)
        bar = "■" * level + "□" * (len(prices) - level)
        detail = f"{effect[0].upper()}{effect[1:]} per level.\n-# {bar} level {level}/{len(prices)}"
        if level:
            detail += f" · {kitchen.uses_left(wallet, key)} {kitchen.TOOL_UNIT.get(key, 'dishes')} left"
        else:
            detail += f" · lasts {kitchen.TOOL_USES[key][0]} {kitchen.TOOL_UNIT.get(key, 'dishes')}"
        if level >= len(prices):
            yield Offer(key, name, detail, "Maxed out")
        elif not cosmetics.on_sale("kitchen", key):
            if level:  # it stays on the owner's shelf
                yield Offer(key, name, detail, "No longer sold")
        elif econ_level < req:
            yield Offer(key, name, detail, f"Level {req}")
        else:
            yield Offer(key, name, detail, f"Level {level + 1} for {prices[level]:,} coins",
                        prices[level], "buy")


def cosmetic_offers(wallet, kind):
    catalog, owned_field, active_field, free = cosmetics.KINDS[kind]
    owned = wallet.get(owned_field, [free])
    active = wallet.get(active_field, free)
    # cheapest first, so staff items sit among the built-in ones
    for key, entry in sorted(catalog.items(), key=lambda pair: pair[1][2]):
        name, desc, price = entry[0], entry[1], entry[2]
        if key == active:
            yield Offer(key, name, desc, "Equipped")
        elif key in owned:
            yield Offer(key, name, desc, "Owned", action="equip")
        elif not cosmetics.on_sale(kind, key):
            continue
        else:
            yield Offer(key, name, desc, f"{price:,} coins", price, "buy")


def offers(wallet, category):
    makers = {
        "weapons": weapon_offers,
        "kitchen": kitchen_offers,
        "backgrounds": lambda w: cosmetic_offers(w, "backgrounds"),
        "boards": lambda w: cosmetic_offers(w, "boards"),
        "frames": lambda w: cosmetic_offers(w, "frames"),
        "collectibles": lambda w: cosmetic_offers(w, "collectibles"),
    }
    return {offer.key: offer for offer in makers[category](wallet)}


def purchase(wallets, guild_id, user_id, category, key):
    """Buy (and equip, for weapons/cosmetics). Raises EconomyError when refused."""
    if category == "weapons":
        wallet = wallets.wallet(guild_id, user_id)
        if wallet["weapon"] == key and games.WEAPON_UPGRADES.get(key):
            wallets.upgrade_weapon(guild_id, user_id, key)
        else:
            wallets.arm(guild_id, user_id, key)
    elif category in cosmetics.KINDS:
        wallets.buy_cosmetic(guild_id, user_id, category, key)
    else:
        wallets.buy(guild_id, user_id, key)


TABS = {"collectibles": "Collectibles", "weapons": "Weapons", "kitchen": "Kitchen", "backgrounds": "Rank cards",
        "boards": "Leaderboard", "frames": "Frames"}  # button labels


class ShopView(discord.ui.LayoutView):
    def __init__(self, bot, wallets, guild, owner_id, category="weapons"):
        super().__init__(timeout=180)
        self.bot, self.wallets, self.guild, self.owner_id = bot, wallets, guild, owner_id
        self.category = category
        self.page = 0
        self.picked = None  # the Offer as it was shown, so a stale button can't charge
        self.message = None
        self.refresh()

    def wallet(self):
        return self.wallets.wallet(self.guild.id, self.owner_id)

    def shelf(self, current):
        """(offers on this page, number of pages)."""
        everything = list(current.values())
        pages = max(1, -(-len(everything) // PAGE_SIZE))
        self.page = min(max(self.page, 0), pages - 1)
        return everything[self.page * PAGE_SIZE:(self.page + 1) * PAGE_SIZE], pages

    def refresh(self, embed=None):
        """Lay out the box from the wallet as it is now."""
        current = offers(self.wallet(), self.category)
        self.picked = current.get(self.picked.key) if self.picked else None
        shown, pages = self.shelf(current)

        tabs = [self.category_menu()]
        items = discord.ui.Select(placeholder="Choose an item", options=[
            discord.SelectOption(label=offer.name, value=offer.key,
                                 description=f"ID {CODES[self.category, offer.key]} · {offer.status}",
                                 emoji=(LOOKS if self.category in cosmetics.KINDS else ITEMS).get(offer.key),
                                 default=self.picked is not None and offer.key == self.picked.key)
            for offer in shown])
        items.callback = self.choose_item
        rows = [[items]] if shown else []  # Discord refuses an empty menu
        confirm = self.confirm_button()
        if confirm:
            rows.append([confirm])

        self.clear_items()
        self.add_item(container(embed or self.embed(), top=[tabs], bottom=rows))
        add_footer(self)
        if pages > 1:
            self.add_item(discord.ui.ActionRow(
                self._button("Previous", self._turn(-1), disabled=self.page == 0),
                self._button("Next", self._turn(1), disabled=self.page == pages - 1)))

    def _button(self, label, callback, active=False, disabled=False):
        style = discord.ButtonStyle.primary if active else discord.ButtonStyle.secondary
        button = discord.ui.Button(label=label, style=style, disabled=disabled)
        button.callback = callback
        return button

    def _turn(self, step):
        async def turn(interaction):
            self.page, self.picked = self.page + step, None
            await self.update(interaction)
        return turn

    def category_menu(self):
        menu = discord.ui.Select(options=[
            discord.SelectOption(label=TABS[key], value=key, default=key == self.category) for key in CATEGORIES])

        async def choose(interaction):
            self.category, self.picked, self.page = menu.values[0], None, 0
            await self.update(interaction)
        menu.callback = choose
        return menu

    def confirm_button(self):
        offer = self.picked
        if offer is None or offer.action != "buy":  # equipping is done with !use
            return None
        short = offer.price - self.wallet()["balance"]
        label = f"Need {short:,} more coins" if short > 0 else f"Buy for {offer.price:,} coins"
        button = discord.ui.Button(label=label, style=discord.ButtonStyle.success,
                                   disabled=short > 0)
        button.callback = self.confirm
        return button

    def embed(self, notice=None):
        lines = [notice, ""] if notice else []
        lines += [f"**Your balance:** {kitchen.coins(self.wallet()['balance'])}", ""]
        shown, pages = self.shelf(offers(self.wallet(), self.category))
        if not shown:
            lines += ["Nothing is on sale here right now.", ""]
        for offer in shown:
            code = CODES[self.category, offer.key]
            name = name_of(self.category, offer.key)
            icon = (LOOKS if self.category in cosmetics.KINDS else ITEMS).get(offer.key, "")
            price = kitchen.coins(offer.price) if offer.action == "buy" else offer.status
            mark = "› " if self.picked and offer.key == self.picked.key else ""
            lines += [f"{mark}{icon} `{name}` `{code}` · {price}", offer.detail]
            until = cosmetics.SALES.get((self.category, offer.key), (None, None))[1]
            if offer.action == "buy" and cosmetics.is_new(self.category, offer.key):
                lines.append("-# \U0001F195 New in the shop")
            if until and offer.action == "buy":
                lines.append(f"-# \u23F3 Leaves the shop <t:{int(until)}:R>")
            if self.category in ("backgrounds", "boards") and offer.key in pictures.PICTURES:
                lines.append(f"-# [About the picture]({pictures.page_url(offer.key)})")
            lines.append("")
        prefix = self.bot.prefixes.get(self.guild)
        commands = f"`{prefix}item` or `{prefix}buy`"
        if self.category != "kitchen":  # tools need no equipping
            commands = f"`{prefix}item`, `{prefix}buy` or `{prefix}use`"
        lines.append(f"-# You can type an item's name or ID after {commands}.")
        if pages > 1:
            lines.append(f"Page {self.page + 1} of {pages}")
        title = f"Shop: {CATEGORIES[self.category][0]}"
        return build_embed(self.bot, self.guild, title, "\n".join(lines).strip(), "brand")

    async def update(self, interaction, notice=None):
        # Drawing a preview can take longer than Discord's 3 seconds, so acknowledge first.
        await interaction.response.defer()
        self.refresh()
        embed, files = self.embed(notice), []
        if self.picked and self.category in cosmetics.KINDS and (
                self.category != "collectibles" or self.picked.key in pictures.CUSTOM):
            files = [await self.preview(interaction.user)]
            embed.set_image(url="attachment://preview.png")
        self.refresh(embed)
        await interaction.edit_original_response(attachments=files, view=self)

    async def preview(self, member):
        """The buyer's own rank card (or leaderboard) wearing the picked item, with sample numbers."""
        wallet = self.wallet()
        level = None
        if self.category == "kitchen" and self.picked.action == "buy":  # what buying would give
            level = wallet["upgrades"].get(self.picked.key, 0) + 1
        image = await item_art.picture(self.category, self.picked.key, member, self.guild, wallet, level)
        return discord.File(image, filename="preview.png")

    async def interaction_check(self, interaction):
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Open your own with `/shop`.", ephemeral=True)
        return False

    async def choose_item(self, interaction):
        self.picked = offers(self.wallet(), self.category)[interaction.data["values"][0]]
        await self.update(interaction)

    async def confirm(self, interaction):
        offer = self.picked
        # A weapon may have broken, or the price changed, since the button was drawn.
        if offers(self.wallet(), self.category).get(offer.key) != offer:
            await self.update(interaction, "Your stall changed, so check the item again.")
            return
        try:
            purchase(self.wallets, self.guild.id, self.owner_id, self.category, offer.key)
        except EconomyError as error:
            await self.update(interaction, str(error))
            return
        await self.update(interaction, f"Bought **{offer.name}**. Details: `{self.bot.prefixes.get(self.guild)}item {CODES[self.category, offer.key]}`")

    async def on_timeout(self):
        disable(self)
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass
