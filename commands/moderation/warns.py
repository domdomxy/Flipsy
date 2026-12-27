"""Warnings: a record of what a member has been told off for."""
import time

import discord
from discord import app_commands
from discord.ext import commands

from core.modstore import ModStore
from core.ui import build_embed, reply

from ..catalog import meta
from .logs import announce

SHOWN = 10  # warnings listed at once
MAX_REASON = 300


class Warnings(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = ModStore()

    async def refusal(self, ctx, member):
        """Why this member can't be warned by this moderator, or None."""
        if member.id == ctx.author.id:
            return "You can't warn yourself."
        if member.bot:
            return "Bots can't be warned."
        if member.id == ctx.guild.owner_id:
            return "The server owner can't be warned."
        if ctx.author.id != ctx.guild.owner_id and member.top_role >= ctx.author.top_role:
            return "You can't warn a member whose highest role is equal to or higher than yours."
        return None

    @commands.hybrid_command(**meta("warn"))
    @app_commands.default_permissions(moderate_members=True)
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    @app_commands.describe(member="Member to warn", reason="What they did")
    async def warn(self, ctx, member: discord.Member, *, reason: str):
        problem = await self.refusal(ctx, member)
        if problem:
            await reply(ctx, "Action not allowed", problem, "warning")
            return
        await ctx.defer(ephemeral=True)
        reason = reason[:MAX_REASON]
        total = self.store.add_warning(ctx.guild.id, member.id, ctx.author.id, reason, time.time())
        server = discord.utils.escape_markdown(ctx.guild.name)
        notice = build_embed(self.bot, None, "You were warned",
                             f"You have been warned in **{server}**.\n\n"
                             f"**Reason:** {discord.utils.escape_markdown(reason)}", "warning")
        lines = [f"**Member:** {member.mention}", f"**Warnings:** {total}", f"**Reason:** {reason}"]
        try:
            await member.send(embed=notice)
        except discord.HTTPException:
            lines.append("**DM:** I couldn't message them.")
        await announce(ctx, "Member warned", "\n".join(lines), target=member, reason=reason,
                       fields=[("Warnings", str(total))])

    @commands.hybrid_group(name="warnings", fallback="list", invoke_without_command=True, **meta("warnings"))
    @app_commands.default_permissions(moderate_members=True)
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def warning_list(self, ctx, member: discord.Member):
        found = self.store.warnings(ctx.guild.id, member.id)
        lines = [f"**#{number}** <t:{int(at)}:d> by <@{moderator}>: {reason}"
                 for number, moderator, reason, at in found[:SHOWN]]
        if len(found) > SHOWN:
            lines.append(f"…and {len(found) - SHOWN} older.")
        await reply(ctx, f"Warnings: {len(found)}",
                    "\n".join([member.mention, *(lines or ["No warnings."])]))

    @warning_list.command(name="remove", **meta("warnings remove"))
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def remove(self, ctx, number: int):
        if 0 < number < 2**63 and self.store.remove_warning(ctx.guild.id, number):
            await reply(ctx, "Warning removed", f"Warning #{number} is gone.", "success")
        else:
            await reply(ctx, "Not found", f"There is no warning #{number} here.", "warning")

    @warning_list.command(name="clear", **meta("warnings clear"))
    @commands.guild_only()
    @commands.has_permissions(moderate_members=True)
    async def clear(self, ctx, member: discord.Member):
        count = self.store.clear_warnings(ctx.guild.id, member.id)
        await reply(ctx, "Warnings cleared", f"Removed {count} warning(s) from {member.mention}.", "success")


async def setup(bot):
    await bot.add_cog(Warnings(bot))
