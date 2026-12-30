"""/report: a private link to the report form on the website."""
from typing import Optional

import discord
from discord.ext import commands

from core.website import dashboard

from ..catalog import meta


class Report(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(**meta("report"))
    async def report(self, ctx, user: Optional[discord.User] = None):
        query = f"?type=user&target={user.id}" if user else "?type=user"
        if ctx.guild:
            query += f"&server={ctx.guild.id}"
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="Open the report form", url=dashboard("report" + query)))
        text = "Log in on the website to send your report. Only the bot owner and Flipsy's moderators see it."
        if ctx.interaction is not None or ctx.guild is None:
            await ctx.send(text, view=view, ephemeral=True)
            return
        try:  # a typed command is public, so remove it and answer in private
            await ctx.message.delete()
        except discord.HTTPException:
            pass
        try:
            await ctx.author.send(text, view=view)
        except discord.HTTPException:
            await ctx.send("I couldn't DM you. Use /report instead.", delete_after=10)


async def setup(bot):
    await bot.add_cog(Report(bot))
