"""The shop: pick a category, pick an item, then confirm with a button."""
from dataclasses import dataclass

import discord

from core.ui import build_embed

from . import cosmetics, games, kitchen, pictures, ranks
from .store import EconomyError

CATEGORIES = {  # key: (label, description)
    "weapons": ("Weapons", "Hunting gear for !hunt"),
    "kitchen": ("Kitchen tools", "Upgrades for !cook"),
    "backgrounds": ("Rank backgrounds", "Custom backgrounds for !rank"),
    "frames": ("Icon decorations", "Avatar frames for !rank and !leaderboard"),
}
PAGE_SIZE = 5
WEAPON_NOTES = {
    "slingshot": "Free and never breaks",
    "bow": "A steady first upgrade",
    "shotgun": "Also hits the squares next to your aim",
    "rifle": "Never misses a target in its sights",
}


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
        lasts = games.DURABILITY.get(key)
        detail = (f"{WEAPON_NOTES[key]}\n{shots} shots, {accuracy:.0%} hit chance, "
                  f"{f'lasts {lasts} hunts' if lasts else 'unbreakable'}")
        if key == wallet["weapon"]:
            left = wallet["uses"].get(key)
            yield Offer(key, key.title(), detail, f"Equipped, {left} hunts left" if left else "Equipped")
        elif key in wallet["weapons"]:
            yield Offer(key, key.title(), detail, "Owned", action="equip")
        elif econ_level < req:
            yield Offer(key, key.title(), detail, f"Unlocks at economy level {req}")
        else:
            yield Offer(key, key.title(), detail, f"{price:,} coins", price, "buy")


def kitchen_offers(wallet):
    econ_level = ranks.level_of(wallet["xp"])
    for key, (name, effect, prices) in kitchen.UPGRADES.items():
        req = kitchen.UPGRADE_LEVELS.get(key, 0)
        level = wallet["upgrades"].get(key, 0)
        bar = "■" * level + "□" * (len(prices) - level)
        detail = f"{bar}  level {level}/{len(prices)}\n{effect} per level"
        if level >= len(prices):
            yield Offer(key, name, detail, "Maxed out")
        elif econ_level < req:
            yield Offer(key, name, detail, f"Unlocks at economy level {req}")
        else:
            yield Offer(key, name, detail, f"Level {level + 1} for {prices[level]:,} coins",
                        prices[level], "buy")


def cosmetic_offers(wallet, kind):
    catalog = cosmetics.BACKGROUNDS if kind == "backgrounds" else cosmetics.FRAMES
    owned_field = "backgrounds" if kind == "backgrounds" else "frames"
    active_field = "background" if kind == "backgrounds" else "frame"
    owned = wallet.get(owned_field, ["default" if kind == "backgrounds" else "none"])
    active = wallet.get(active_field, "default" if kind == "backgrounds" else "none")
    for key, entry in catalog.items():
        name, desc, price = entry[0], entry[1], entry[2]
        if key == active:
            yield Offer(key, name, desc, "Equipped")
        elif key in owned:
            yield Offer(key, name, desc, "Owned", action="equip")
        else:
            yield Offer(key, name, desc, f"{price:,} coins", price, "buy")


def offers(wallet, category):
    makers = {
        "weapons": weapon_offers,
        "kitchen": kitchen_offers,
        "backgrounds": lambda w: cosmetic_offers(w, "backgrounds"),
        "frames": lambda w: cosmetic_offers(w, "frames"),
    }
    return {offer.key: offer for offer in makers[category](wallet)}


def purchase(wallets, guild_id, user_id, category, key):
    """Buy (and equip, for weapons/cosmetics). Raises EconomyError when refused."""
    if category == "weapons":
        wallets.arm(guild_id, user_id, key)
    elif category in ("backgrounds", "frames"):
        wallets.buy_cosmetic(guild_id, user_id, category, key)
    else:
        wallets.buy(guild_id, user_id, key)


class ShopView(discord.ui.View):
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

    def refresh(self):
        """Rebuild the menus and button from the wallet as it is now."""
        current = offers(self.wallet(), self.category)
        self.picked = current.get(self.picked.key) if self.picked else None
        self.clear_items()

        tabs = discord.ui.Select(row=0, options=[
            discord.SelectOption(label=label, value=key, description=text, default=key == self.category)
            for key, (label, text) in CATEGORIES.items()])
        tabs.callback = self.change_category
        self.add_item(tabs)

        shown, pages = self.shelf(current)
        items = discord.ui.Select(row=1, placeholder="Choose an item", options=[
            discord.SelectOption(label=offer.name, value=offer.key, description=offer.status,
                                 default=self.picked is not None and offer.key == self.picked.key)
            for offer in shown])
        items.callback = self.choose_item
        self.add_item(items)

        if pages > 1:
            self.add_page_button("Previous", -1, self.page == 0)
        self.add_confirm_button()
        if pages > 1:
            self.add_page_button("Next", 1, self.page == pages - 1)

    def add_page_button(self, label, step, disabled):
        async def turn(interaction):
            self.page, self.picked = self.page + step, None
            await self.update(interaction)

        button = discord.ui.Button(label=label, row=2, style=discord.ButtonStyle.secondary, disabled=disabled)
        button.callback = turn
        self.add_item(button)

    def add_confirm_button(self):
        offer = self.picked
        if offer is None:
            return
        short = offer.price - self.wallet()["balance"]
        if offer.action is None:
            label = offer.status
        elif offer.action == "equip":
            label = f"Equip {offer.name}"
        elif short > 0:
            label = f"Need {short:,} more coins"
        else:
            label = f"Buy for {offer.price:,} coins"
        button = discord.ui.Button(label=label, row=2, style=discord.ButtonStyle.success,
                                   disabled=offer.action is None or short > 0)
        button.callback = self.confirm
        self.add_item(button)

    def embed(self, notice=None):
        lines = [notice, ""] if notice else []
        lines += [f"**Your balance:** {kitchen.coins(self.wallet()['balance'])}", ""]
        shown, pages = self.shelf(offers(self.wallet(), self.category))
        for offer in shown:
            mark = "› " if self.picked and offer.key == self.picked.key else ""
            price = kitchen.coins(offer.price) if offer.action == "buy" else offer.status
            name = offer.name
            if self.category == "backgrounds" and offer.key in pictures.PICTURES:
                name = f"[{name}]({pictures.page_url(offer.key)})"
            lines += [f"{mark}**{name}** | {price}", offer.detail, ""]
        if pages > 1:
            lines.append(f"Page {self.page + 1} of {pages}")
        title = f"Shop: {CATEGORIES[self.category][0]}"
        return build_embed(self.bot, self.guild, title, "\n".join(lines).strip(), "brand")

    async def update(self, interaction, notice=None):
        self.refresh()
        # Drawing a preview can take longer than Discord's 3 seconds, so acknowledge first.
        await interaction.response.defer()
        embed, files = self.embed(notice), []
        if self.picked and self.category in ("backgrounds", "frames"):
            files = [await self.preview(interaction.user)]
            embed.set_image(url="attachment://preview.png")
        await interaction.edit_original_response(embed=embed, attachments=files, view=self)

    async def preview(self, member):
        """The buyer's own rank card wearing the picked item, with sample numbers."""
        from commands.levels.cards import create_rank_card  # cards imports this package
        wallet = self.wallet()
        look = {"background": wallet.get("background", "default"), "frame": wallet.get("frame", "none")}
        look["background" if self.category == "backgrounds" else "frame"] = self.picked.key
        image = await create_rank_card(member, 5, 60, 100, (1, 1, 250), **look)
        return discord.File(image, filename="preview.png")

    async def interaction_check(self, interaction):
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Open your own with `/shop`.", ephemeral=True)
        return False

    async def change_category(self, interaction):
        self.category, self.picked, self.page = interaction.data["values"][0], None, 0
        await self.update(interaction)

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
        done = "Equipped" if offer.action == "equip" else "Bought"
        await self.update(interaction, f"{done}: **{offer.name}**.")

    async def on_timeout(self):
        if self.message:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass
