"""The help menu: all categories, one category, or one command."""
from difflib import get_close_matches

import discord
from discord import app_commands
from discord.ext import commands

from core.ui import bot_name, make_embed, reply

from ..catalog import CATEGORIES, meta


def _format_cooldown(cooldown):
    if cooldown is None:
        return None
    seconds = int(cooldown.per)
    if seconds >= 3600:
        span = f"{seconds // 3600}h"
    elif seconds >= 60:
        span = f"{seconds // 60}m"
    else:
        span = f"{seconds}s"
    uses = "once" if cooldown.rate == 1 else f"{cooldown.rate} times"
    return f"{uses} every {span}"


class Help(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def command_names(self, category):
        """Top-level command names of one category, as a single line."""
        names = sorted(
            command.name for command in self.bot.commands
            if not command.hidden and command.extras.get("category") == category
        )
        return "  ".join(f"`{name}`" for name in names) or "No commands"

    def _close_topics(self, query):
        candidates = set(CATEGORIES)
        for cmd in self.bot.walk_commands():
            if cmd.hidden:
                continue
            candidates.add(cmd.qualified_name)
            for alias in cmd.aliases:
                parent = f"{cmd.full_parent_name} " if cmd.full_parent_name else ""
                candidates.add(f"{parent}{alias}")
        return get_close_matches(query, sorted(candidates), n=3, cutoff=0.5)

    async def send_overview(self, ctx, categories, prefix):
        embed = make_embed(
            ctx, f"{bot_name(ctx.bot, ctx.guild)} | Command Guide",
            f"Your current prefix is `{prefix}`. Every command also works with `/`.\n"
            f"Use `{prefix}help <category>` or `{prefix}help <command>` for more.",
            "brand",
        )
        for category in categories:
            embed.add_field(
                name=category.title(),
                value=self.command_names(category),
                inline=False,
            )
        await ctx.send(embed=embed)

    async def send_details(self, ctx, command, prefix):
        extras = command.extras
        usage = f"{prefix}{command.qualified_name} {command.usage or ''}".strip()
        slash_usage = f"/{command.qualified_name} {command.usage or ''}".strip()
        is_hybrid = isinstance(command, (commands.HybridCommand, commands.HybridGroup)) or isinstance(
            command.root_parent, commands.HybridGroup)
        usage_text = f"**Prefix:** `{usage}`" + (f"\n**Slash:** `{slash_usage}`" if is_hybrid else "")

        aliases = ", ".join(f"`{alias}`" for alias in command.aliases) or "None"
        raw_examples = extras.get("examples", ())
        examples = "\n".join(f"`{example.format(prefix=prefix)}`" for example in raw_examples)

        embed = make_embed(
            ctx, f"Command: {command.qualified_name}",
            command.description or command.short_doc or "No description available.",
            "brand",
        )
        embed.add_field(name="Usage", value=usage_text, inline=False)
        embed.add_field(name="Category", value=extras.get("category", "general").title(), inline=True)
        embed.add_field(name="Aliases", value=aliases, inline=True)
        embed.add_field(name="Permissions", value=extras.get("permissions", "Everyone"), inline=True)

        cooldown_text = _format_cooldown(getattr(command._buckets, "_cooldown", None))
        if cooldown_text:
            embed.add_field(name="Cooldown", value=cooldown_text, inline=True)

        if isinstance(command, commands.Group):
            subs = sorted((sub for sub in command.commands if not sub.hidden), key=lambda s: s.name)
            if subs:
                sub_lines = []
                total = 0
                for sub in subs:
                    line = f"• `{prefix}{sub.qualified_name}` — {sub.description or sub.short_doc or 'No description.'}"
                    if total + len(line) + 1 > 980:
                        sub_lines.append(f"…and {len(subs) - len(sub_lines)} more")
                        break
                    sub_lines.append(line)
                    total += len(line) + 1
                embed.add_field(name="Subcommands", value="\n".join(sub_lines), inline=False)

        embed.add_field(name="Examples", value=examples or f"`{prefix}{command.qualified_name}`", inline=False)
        embed.set_footer(text=f"{bot_name(ctx.bot, ctx.guild)} Help • <required> [optional]")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="help", aliases=["commands", "h"], **meta("help"))
    @app_commands.describe(topic="A category or a command (leave empty to see everything)")
    async def help(self, ctx, *, topic: str = None):
        prefix = self.bot.prefixes.get(ctx.guild)
        if topic is None:
            await self.send_overview(ctx, CATEGORIES, prefix)
            return

        topic = " ".join(topic.strip().lower().split())
        if topic in CATEGORIES:
            await self.send_overview(ctx, [topic], prefix)
            return

        lookup = topic.removeprefix(prefix.lower()).removeprefix("/")
        command = self.bot.get_command(lookup)
        if command is None or command.hidden:
            matches = self._close_topics(lookup)
            hint = (f"\n**Did you mean:** {', '.join(f'`{m}`' for m in matches)}?"
                    if matches else "")
            await reply(ctx, "Not found",
                        f"I couldn't find `{topic}`.{hint}\nUse `{prefix}help` to see all commands.", "warning")
            return
        await self.send_details(ctx, command, prefix)

    @help.autocomplete("topic")
    async def topic_autocomplete(self, interaction: discord.Interaction, current: str):
        current = current.lower()
        topics = [(f"Category: {name.title()}", name) for name in CATEGORIES]
        topics += sorted((c.qualified_name, c.qualified_name) for c in self.bot.walk_commands() if not c.hidden)
        return [
            app_commands.Choice(name=label, value=value)
            for label, value in topics if current in value
        ][:25]


async def setup(bot):
    await bot.add_cog(Help(bot))
