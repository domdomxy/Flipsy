"""The hunting game: buy weapons, aim with the buttons, shoot."""
import time
from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands

from core.ui import make_embed, reply

from ..catalog import meta
from .profile import open_profile
from .base import EconomyCog
from .games import HUNT_TURNS, HUNT_WAIT, WEAPONS, Hunt, unlocked_areas
from .hunt_art import render
from .kitchen import coins

Weapon = Literal["slingshot", "bow", "shotgun", "rifle"]


class HuntView(discord.ui.View):
    def __init__(self, cog, ctx, hunt, left=None, econ_level=0):
        super().__init__(timeout=90)
        self.cog, self.ctx, self.hunt, self.left, self.econ_level = cog, ctx, hunt, left, econ_level
        self.message = None
        areas = unlocked_areas(econ_level)
        if len(areas) > 1:
            select = discord.ui.Select(
                row=0,
                placeholder="Choose hunting area...",
                options=[
                    discord.SelectOption(
                        label=name,
                        value=name,
                        description=f"{mult}x pay • {', '.join(pool)}",
                        default=(name == hunt.area),
                    )
                    for _, name, mult, pool in areas
                ],
            )
            select.callback = self.pick_area
            self.add_item(select)

    async def pick_area(self, interaction: discord.Interaction):
        chosen = interaction.data["values"][0]
        self.cog.wallets.set_choice(self.ctx.guild.id, self.ctx.author.id, "hunt_area", chosen)
        fresh = self.hunt.turns == HUNT_TURNS and self.hunt.shots == WEAPONS[self.hunt.weapon][1]
        if fresh and self.hunt.state == "playing":
            self.hunt = Hunt(self.hunt.weapon, level=self.econ_level, area=chosen)
            for item in self.children:
                if isinstance(item, discord.ui.Select):
                    for opt in item.options:
                        opt.default = opt.value == chosen
            embed, file = self.page()
            await interaction.response.edit_message(embed=embed, attachments=[file], view=self)
            return
        await interaction.response.send_message(
            f"Hunting area set to **{chosen}** for your next hunt.", ephemeral=True)

    def page(self):
        hunt = self.hunt
        text = hunt.note
        if hunt.state == "hit":
            text += f"\nYou earned {coins(hunt.pay)}."
        embed = make_embed(self.ctx, hunt.area, text, "brand")
        embed.set_author(name=self.ctx.author.display_name, icon_url=self.ctx.author.display_avatar.url)
        embed.set_image(url="attachment://hunt.png")

        # Shots are drawn on the picture, so only what it can't show goes underneath.
        details = [hunt.weapon.title()]
        if hunt.state == "playing":
            details.append(f"{hunt.turns} turns left")
        if self.left == 0:
            details.append("breaks after this hunt" if hunt.state == "playing" else "broke")
        elif self.left is not None and self.left <= 2:
            details.append(f"{self.left} more hunt{'s' if self.left > 1 else ''} before it breaks")
        embed.set_footer(text=" · ".join(details))
        return embed, discord.File(render(hunt), "hunt.png")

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
            return await interaction.response.defer()
        action(*args)
        before = None
        if self.hunt.state != "playing":
            if self.hunt.pay:  # paid before any await, so it can't be paid twice
                before = self.cog.economy_level(self.ctx)
                self.cog.wallets.trophy(self.ctx.guild.id, self.ctx.author.id, self.hunt.animal, self.hunt.pay)
            self.finish()
        embed, file = self.page()
        await interaction.response.edit_message(
            embed=embed, attachments=[file], view=None if self.is_finished() else self)
        if self.left == 0 and self.hunt.state != "playing":
            await interaction.followup.send(self.broken_notice())
        if before is not None:  # after answering, which Discord wants within 3 seconds
            await self.cog.announce_level(self.ctx, before)
        if self.hunt.state != "playing":
            await self.remind()

    async def on_timeout(self):
        self.finish()
        if self.message:
            try:
                await self.message.edit(view=None)
                if self.left == 0:  # walking away still uses up the last hunt
                    await self.message.reply(self.broken_notice())
            except discord.HTTPException:
                pass
        await self.remind()

    # Laid out like a controller: up, then left / shoot / right, then down.
    @discord.ui.button(label="\u200b", disabled=True, row=1)
    async def pad_left(self, interaction, button):
        pass

    @discord.ui.button(label="Up", row=1)
    async def up(self, interaction, button):
        await self.act(interaction, self.hunt.move, 0, -1)

    @discord.ui.button(label="Left", row=2)
    async def left(self, interaction, button):
        await self.act(interaction, self.hunt.move, -1, 0)

    @discord.ui.button(label="Shoot", style=discord.ButtonStyle.danger, row=2)
    async def fire(self, interaction, button):
        await self.act(interaction, self.hunt.shoot)

    @discord.ui.button(label="Right", row=2)
    async def right(self, interaction, button):
        await self.act(interaction, self.hunt.move, 1, 0)

    @discord.ui.button(label="\u200b", disabled=True, row=3)
    async def pad_bottom(self, interaction, button):
        pass

    @discord.ui.button(label="Down", row=3)
    async def down(self, interaction, button):
        await self.act(interaction, self.hunt.move, 0, 1)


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
        result = await self.attempt(ctx, self.wallets.start_hunt, ctx.author.id, time.time())
        if result is None:
            return
        weapon, left = result
        self.hunting.add(key)
        try:
            econ_level = self.economy_level(ctx)
            chosen_area = self.wallets.wallet(ctx.guild.id, ctx.author.id).get("hunt_area")
            view = HuntView(self, ctx, Hunt(weapon, level=econ_level, area=chosen_area), left, econ_level)
            embed, file = view.page()
            view.message = await ctx.send(embed=embed, file=file, view=view)
        except Exception:
            self.hunting.discard(key)
            raise
        self.record_task(ctx, "hunt")

    @commands.hybrid_command(name="armory", aliases=["weapons", "am"], **meta("armory"))
    @commands.guild_only()
    async def armory(self, ctx):
        await open_profile(ctx, self.wallets, ctx.author, "hunting")

    @commands.hybrid_command(name="arm", aliases=["eq"], **meta("arm"))
    @commands.guild_only()
    @app_commands.describe(weapon="Weapon to equip")
    async def arm(self, ctx, weapon: Weapon):
        if weapon not in self.wallets.wallet(ctx.guild.id, ctx.author.id)["weapons"]:
            await reply(ctx, "Not yours yet",
                        f"Buy it in `{self.bot.prefixes.get(ctx.guild)}shop weapons` first.", "warning")
            return
        price = await self.attempt(ctx, self.wallets.arm, ctx.author.id, weapon)
        if price is not None:
            await reply(ctx, "Armory", f"Your {weapon} is equipped.", "success")


async def setup(bot):
    await bot.add_cog(Hunting(bot))
