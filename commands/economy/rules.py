"""The rules members accept before they can use the economy."""
import discord

from core.ui import build_embed

from . import games, kitchen

# Raise this after changing the rules, and everyone is asked to agree again.
RULES_VERSION = 2
RULES = (
    "Play with your own account only. No alts to farm or funnel coins.",
    "No scripts, macros or self-bots to run commands for you.",
    "Don't sell or trade coins for real money, Nitro or anything outside the bot.",
    "Report bugs to the staff instead of using them.",
    "Coins have no real value.",
    "Breaking these rules can get your coins reset, or get you or your whole server "
    "blacklisted from the bot.",
)


def guide(prefix, ranked=True):
    """(heading, text) pairs. Numbers come from the game settings, so they stay right.

    ranked: whether this server has its chat ranking turned on.
    """
    command = lambda name: f"`{prefix}{name}`"
    weapons = ", ".join(f"{name} {uses}" for name, uses in games.DURABILITY.items())
    levels = ("Your **economy level** grows from working and doing tasks, is the same in every server, "
              "and unlocks new places and gear.")
    if ranked:
        levels += (f"\nIt is not your **server rank** ({command('rank')}), which you earn by chatting "
                   "and which is separate in each server.")
    return (
        ("Start here",
         f"{command('daily')} claims free noodles once a day and resets at midnight. "
         f"Keep your streak for bigger rewards.\n{command('profile')} shows your progress."),
        ("Economy level and server rank" if ranked else "Economy level", levels),
        ("Earn",
         f"{command('cook')} cooks a dish every {kitchen.COOK_WAIT} seconds; "
         f"{kitchen.GOAL_COOKS} a day earns a {kitchen.GOAL_BONUS} coin bonus.\n"
         f"{command('deliver')} delivers an order.\n"
         f"{command('hunt')}: aim with the arrows, then shoot. Fewer moves and shots pay more.\n"
         f"{command('tasks')} has daily, weekly and monthly rewards."),
        ("Upgrade",
         f"{command('shop')} sells weapons, kitchen tools and cosmetics.\n"
         f"{command('use w2')} equips the bow; every item's ID is in your inventory.\nWeapons wear out after some hunts ({weapons}). Kitchen tools wear out too, and drop a level when they do.\n"
         f"{command('inventory')} and {command('recipes')} show what you have."),
        ("Gamble",
         f"{command('coinflip 100')}, {command('slots 100')}, {command('blackjack 100')}, "
         f"{command('roulette 100 red')}\nBets go up to {kitchen.MAX_BET:,}. You can lose your bet."),
        ("Share and trade",
         f"{command('give @member 100')} sends noodles.\n"
         f"{command('trade @member deer 500')} offers an item; the buyer presses Accept."),
        ("Timers",
         f"{command('cooldowns')} shows what's ready. {command('reminders')} turns reminders on or off."),
    )


def rules_embed(bot, guild):
    lines = "\n".join(f"**{number}.** {rule}" for number, rule in enumerate(RULES, 1))
    embed = build_embed(bot, guild, "Economy rules and guide", lines, "brand")
    levels = bot.get_cog("Levels")
    ranked = levels is None or levels.store.is_enabled(guild.id)
    for heading, text in guide(bot.prefixes.get(guild), ranked):
        embed.add_field(name=heading, value=text, inline=False)
    return embed


class AgreeView(discord.ui.View):
    def __init__(self, wallets, member_id):
        super().__init__(timeout=180)
        self.wallets = wallets
        self.member_id = member_id
        self.message = None

    async def interaction_check(self, interaction):
        if interaction.user.id == self.member_id:
            return True
        await interaction.response.send_message(
            "Run an economy command to get your own copy of the rules.", ephemeral=True)
        return False

    async def finish(self, interaction, text):
        self.stop()
        await interaction.response.edit_message(content=text, view=None)

    @discord.ui.button(label="I agree", style=discord.ButtonStyle.success)
    async def agree(self, interaction, button):
        self.wallets.agree(interaction.guild_id, interaction.user.id, RULES_VERSION)
        await self.finish(interaction, "You're in. Run your command again, or start with `/daily`.")

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.secondary)
    async def decline(self, interaction, button):
        await self.finish(interaction, "No problem. You can agree later by running any economy command.")

    async def on_timeout(self):
        if self.message:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass
