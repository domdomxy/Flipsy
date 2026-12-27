"""The shop: pick a category, pick an item, then confirm with a button."""
from dataclasses import dataclass

import discord

from core.box import container, disable
from core.ui import build_embed

from . import cosmetics, games, kitchen, pictures, ranks
from .store import EconomyError

CATEGORIES = {  # key: (label, description)
    "weapons": ("Weapons", "Hunting gear for !hunt"),
    "kitchen": ("Kitchen tools", "Upgrades for !cook"),
    "backgrounds": ("Rank backgrounds", "Custom backgrounds for !rank"),
    "boards": ("Leaderboard backgrounds", "Backgrounds for !leaderboard"),
    "frames": ("Icon decorations", "Avatar frames for !rank and !leaderboard"),
}
PAGE_SIZE = 5
WEAPON_NOTES = {
    "slingshot": "Free and never breaks",
    "bow": "A steady first upgrade",
    "shotgun": "Also hits the squares next to your aim",
    "rifle": "Gives you a fourth shot",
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
    catalog, owned_field, active_field, free = cosmetics.KINDS[kind]
    owned = wallet.get(owned_field, [free])
    active = wallet.get(active_field, free)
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
        "boards": lambda w: cosmetic_offers(w, "boards"),
        "frames": lambda w: cosmetic_offers(w, "frames"),
    }
    return {offer.key: offer for offer in makers[category](wallet)}


def purchase(wallets, guild_id, user_id, category, key):
    """Buy (and equip, for weapons/cosmetics). Raises EconomyError when refused."""
    if category == "weapons":
        wallets.arm(guild_id, user_id, key)
    elif category in cosmetics.KINDS:
        wallets.buy_cosmetic(guild_id, user_id, category, key)
    else:
        wallets.buy(guild_id, user_id, key)


TABS = {"weapons": "Weapons", "kitchen": "Kitchen", "backgrounds": "Rank cards",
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
            discord.SelectOption(label=offer.name, value=offer.key, description=offer.status,
                                 default=self.picked is not None and offer.key == self.picked.key)
            for offer in shown])
        items.callback = self.choose_item
        rows = [[items]]
        confirm = self.confirm_button()
        if confirm:
            rows.append([confirm])

        self.clear_items()
        self.add_item(container(embed or self.embed(), top=[tabs], bottom=rows))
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
        if offer is None:
            return None
        short = offer.price - self.wallet()["balance"]
        if offer.action is None:
            label = offer.status
        elif offer.action == "equip":
            label = f"Equip {offer.name}"
        elif short > 0:
            label = f"Need {short:,} more coins"
        else:
            label = f"Buy for {offer.price:,} coins"
        button = discord.ui.Button(label=label, style=discord.ButtonStyle.success,
                                   disabled=offer.action is None or short > 0)
        button.callback = self.confirm
        return button

    def embed(self, notice=None):
        lines = [notice, ""] if notice else []
        lines += [f"**Your balance:** {kitchen.coins(self.wallet()['balance'])}", ""]
        shown, pages = self.shelf(offers(self.wallet(), self.category))
        for offer in shown:
            mark = "› " if self.picked and offer.key == self.picked.key else ""
            price = kitchen.coins(offer.price) if offer.action == "buy" else offer.status
            name = offer.name
            if self.category in ("backgrounds", "boards") and offer.key in pictures.PICTURES:
                name = f"[{name}]({pictures.page_url(offer.key)})"
            lines += [f"{mark}**{name}** | {price}", offer.detail, ""]
        if pages > 1:
            lines.append(f"Page {self.page + 1} of {pages}")
        title = f"Shop: {CATEGORIES[self.category][0]}"
        return build_embed(self.bot, self.guild, title, "\n".join(lines).strip(), "brand")

    async def update(self, interaction, notice=None):
        # Drawing a preview can take longer than Discord's 3 seconds, so acknowledge first.
        await interaction.response.defer()
        self.refresh()
        embed, files = self.embed(notice), []
        if self.picked and self.category in cosmetics.KINDS:
            files = [await self.preview(interaction.user)]
            embed.set_image(url="attachment://preview.png")
        self.refresh(embed)
        await interaction.edit_original_response(attachments=files, view=self)

    async def preview(self, member):
        """The buyer's own rank card (or leaderboard) wearing the picked item, with sample numbers."""
        from commands.levels.cards import create_leaderboard_card, create_rank_card  # cards imports this package
        if self.category == "boards":
            image = await create_leaderboard_card(
                self.guild, [(member.id, 250, 250)], 0, board=self.picked.key)
            return discord.File(image, filename="preview.png")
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
        disable(self)
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass
