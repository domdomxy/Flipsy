"""!calc: a calculator that understands 8k, 3e4, brackets and powers."""
import discord
from discord import app_commands
from discord.ext import commands

from core.amounts import calculate, show
from core.ui import reply

from ..catalog import meta


class Calculator(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="calc", **meta("calc"))
    @app_commands.describe(expression="Such as 12*14+(1512/4) or 4.5k*3")
    async def calc(self, ctx, *, expression: str):
        try:
            result = calculate(expression.strip("` "))
        except ValueError as problem:
            await reply(ctx, "Calculator", str(problem), "warning")
            return
        shown = discord.utils.escape_markdown(expression.strip("` "))
        await reply(ctx, "Calculator", f"{shown} = **{show(result)}**")


async def setup(bot):
    await bot.add_cog(Calculator(bot))
