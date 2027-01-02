"""The hunting game: buy weapons, aim with the buttons, shoot."""
import asyncio
import time

import discord
from discord.ext import commands

from core.box import NO_PINGS
from core.ui import COLORS, reply

from ..catalog import meta
from .base import EconomyCog
from .games import HUNT_TURNS, HUNT_WAIT, WEAPONS, Hunt, unlocked_areas
from . import gear_hud
from .hunt_art import render
from .kitchen import coins



BLANK = "\u2800"


class HuntView(discord.ui.LayoutView):
    def __init__(self, cog, ctx, hunt, left=None, econ_level=0):
        super().__init__(timeout=90)
        self.cog, self.ctx, self.hunt, self.left, self.econ_level = cog, ctx, hunt, left, econ_level
        self.message = None
        self.editing = asyncio.Lock()  # keeps quick presses showing in the order they were made

    def button(self, emoji=None, action=None, *args, style=discord.ButtonStyle.secondary):
        """A controller key; without an action it is a blank spacer."""
        item = discord.ui.Button(emoji=emoji, label=None if emoji else BLANK, style=style, disabled=action is None)

        async def pressed(interaction):
            if await self.acknowledge(interaction):
                async with self.editing:
                    await self.act(interaction, action, *args)
        item.callback = pressed
        return item

    async def acknowledge(self, interaction):
        """Answer at once: drawing and uploading the picture can take longer than Discord's 3 seconds."""
        try:
            await interaction.response.defer()
        except discord.NotFound:
            return False  # too late already, so nothing is changed and they can press again
        return True

    def area_menu(self):
        select = discord.ui.Select(placeholder="Hunting ground", options=[
            discord.SelectOption(label=name, value=name, default=name == self.hunt.area,
                                 description=f"{mult}x pay · {', '.join(pool)}")
            for _, name, mult, pool in unlocked_areas(self.econ_level)])
        select.callback = self.pick_area
        return select

    def draw(self, controls=True):
        """Lay out the box and return the picture it shows."""
        hunt = self.hunt
        heading = f"### {hunt.area}\n{hunt.note}"
        if hunt.state == "hit":
            used = (f"{hunt.fired} shot{'' if hunt.fired == 1 else 's'}, "
                    f"{hunt.moves} move{'' if hunt.moves == 1 else 's'}")
            heading += f"\nYou earned {coins(hunt.pay)}.\n-# {used}: {hunt.bonus:.0%} of the base reward"
        details = [self.ctx.author.display_name, hunt.weapon.title()]
        if hunt.state == "playing":
            details.append(f"{hunt.shots} shot{'s' if hunt.shots != 1 else ''}")
            details.append(f"{hunt.turns} turns left")
        if self.left == 0:
            details.append("breaks after this hunt" if hunt.state == "playing" else "broke")
        elif self.left is not None and self.left <= 2:
            details.append(f"{self.left} more hunt{'s' if self.left > 1 else ''} before it breaks")
        items = [discord.ui.TextDisplay(heading),
                 discord.ui.MediaGallery(discord.MediaGalleryItem("attachment://hunt.png")),
                 discord.ui.TextDisplay("-# " + " · ".join(details))]
        if controls and hunt.state == "playing":
            move, aim = self.hunt.move, discord.ButtonStyle.primary
            items.append(discord.ui.Separator())
            if len(unlocked_areas(self.econ_level)) > 1:
                items.append(discord.ui.ActionRow(self.area_menu()))
            items += [
                discord.ui.ActionRow(self.button(), self.button("\u2B06\uFE0F", move, 0, -1, style=aim),
                                     self.button()),
                discord.ui.ActionRow(self.button("\u2B05\uFE0F", move, -1, 0, style=aim),
                                     self.button("\U0001F3AF", hunt.shoot, style=discord.ButtonStyle.danger),
                                     self.button("\u27A1\uFE0F", move, 1, 0, style=aim)),
                discord.ui.ActionRow(self.button(), self.button("\u2B07\uFE0F", move, 0, 1, style=aim),
                                     self.button()),
            ]
        self.clear_items()
        self.add_item(discord.ui.Container(*items, accent_colour=COLORS["brand"]))
        row = gear_hud.weapon_row(hunt.weapon, hunt.weapon_level, self.left)
        return discord.File(gear_hud.add(render(hunt), [row]), "hunt.png")

    async def pick_area(self, interaction: discord.Interaction):
        chosen = interaction.data["values"][0]
        self.cog.wallets.set_choice(self.ctx.guild.id, self.ctx.author.id, "hunt_area", chosen)
        if not await self.acknowledge(interaction):
            return
        fresh = self.hunt.turns == HUNT_TURNS and self.hunt.shots == WEAPONS[self.hunt.weapon][1]
        if fresh and self.hunt.state == "playing":
            self.hunt = Hunt(self.hunt.weapon, level=self.econ_level, area=chosen, weapon_level=self.hunt.weapon_level)
            file = self.draw()
            await interaction.edit_original_response(view=self, attachments=[file], allowed_mentions=NO_PINGS)
            return
        await interaction.followup.send(
            f"Hunting area set to **{chosen}** for your next hunt.", ephemeral=True)

    def broken_notice(self):
        prefix = self.cog.bot.prefixes.get(self.ctx.guild)
        return (f"{self.ctx.author.mention}, your **{self.hunt.weapon}** broke. You're back to the "
                f"slingshot. Get a new one in `{prefix}shop weapons`.")

    async def interaction_check(self, interaction):
        if interaction.user.id == self.ctx.author.id:
            return True
        await interaction.response.send_message("Start your own with `/hunt`.", ephemeral=True)
        return False

    def finish(self):
        self.stop()
        self.ended = time.time()
        self.cog.wallets.end_hunt(self.ctx.guild.id, self.ctx.author.id, self.ended)
        self.cog.hunting.discard(self.ctx.author.id)

    async def remind(self):
        await self.cog.schedule_reminder(self.ctx, "hunt", self.ended + HUNT_WAIT, message=self.message)

    async def act(self, interaction, action, *args):
        if self.is_finished():
            return
        action(*args)
        before = None
        if self.hunt.state != "playing":
            if self.hunt.pay:  # paid before any await, so it can't be paid twice
                before = self.cog.economy_level(self.ctx)
                self.cog.wallets.trophy(self.ctx.guild.id, self.ctx.author.id, self.hunt.animal, self.hunt.pay)
            self.finish()
        file = self.draw()
        await interaction.edit_original_response(view=self, attachments=[file], allowed_mentions=NO_PINGS)
        if self.left == 0 and self.hunt.state != "playing":
            await interaction.followup.send(self.broken_notice())
        if before is not None:
            await self.cog.announce_level(self.ctx, before)
        if self.hunt.state != "playing":
            await self.remind()

    async def on_timeout(self):
        self.finish()
        if self.message:
            try:
                file = self.draw(controls=False)
                await self.message.edit(view=self, attachments=[file], allowed_mentions=NO_PINGS)
                if self.left == 0:  # walking away still uses up the last hunt
                    await self.message.reply(self.broken_notice())
            except discord.HTTPException:
                pass
        await self.remind()

class Hunting(EconomyCog):
    def __init__(self, bot):
        super().__init__(bot)
        self.hunting = set()  # people with a hunt on screen

    @commands.hybrid_command(name="hunt", aliases=["ht"], **meta("hunt"))
    @commands.guild_only()
    async def hunt(self, ctx):
        key = ctx.author.id
        if key in self.hunting:
            await reply(ctx, "Hunt", "Finish your current hunt first.", "warning")
            return
        # read first: a worn-out weapon drops a level as the hunt starts
        levels = self.wallets.wallet(ctx.guild.id, ctx.author.id).get("weapon_levels", {})
        result = await self.attempt(ctx, self.wallets.start_hunt, ctx.author.id, time.time())
        if result is None:
            return
        weapon, left = result
        self.hunting.add(key)
        try:
            econ_level = self.economy_level(ctx)
            wallet = self.wallets.wallet(ctx.guild.id, ctx.author.id)
            chosen_area = wallet.get("hunt_area")
            view = HuntView(self, ctx, Hunt(weapon, level=econ_level, area=chosen_area,
                                            weapon_level=levels.get(weapon, 1)), left, econ_level)
            file = view.draw()
            view.message = await ctx.send(view=view, file=file, allowed_mentions=NO_PINGS)
        except Exception:
            self.hunting.discard(key)
            raise
        self.record_task(ctx, "hunt")

async def setup(bot):
    await bot.add_cog(Hunting(bot))
