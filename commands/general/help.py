"""The help menu: all categories, one category, or one command."""
from difflib import get_close_matches

import discord
from discord import app_commands
from discord.ext import commands

from core.website import add_footer, help_link
from core.box import box, disable
from core.ui import COLORS, make_embed, reply

from ..catalog import CATEGORIES, meta

# welcome messages are set up on the website and have no commands
SHOWN = tuple(name for name in CATEGORIES if name != "welcome")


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


ABOUT = {
    "moderation": "Keep the server in order", "utility": "Handy tools", "fun": "Games and reactions",
    "economy": "Noodles, cooking and games", "levels": "XP and ranks", "music": "Play songs",
    "voice": "Voice rooms and speech", "tickets": "Private support", "welcome": "Join and leave messages", "general": "Info about the bot and server",
}


class HelpView(discord.ui.LayoutView):
    """The command guide: a short front page, and a menu to open one category."""

    def __init__(self, cog, owner_id, prefix, category=None):
        super().__init__(timeout=180)
        self.cog, self.owner_id, self.prefix, self.category = cog, owner_id, prefix, category
        self.message = None
        self.draw()

    def text(self):
        if self.category is None:
            lines = "\n".join(f"**{name.title()}** · {ABOUT[name]}" for name in SHOWN)
            return (f"### Command guide\n-# Prefix `{self.prefix}`, or use `/`\n{lines}\n"
                    f"-# `{self.prefix}help <command>` explains one command.")
        lines = [f"`{command.name}` {command.description or command.short_doc}"
                 for command in self.cog.listed(self.category)]
        return (f"### {self.category.title()} commands\n" + "\n".join(lines or ["No commands"]))[:3900]

    def draw(self):
        menu = discord.ui.Select(options=[
            discord.SelectOption(label="Overview", value="overview", default=self.category is None),
            *(discord.SelectOption(label=name.title(), value=name, description=ABOUT[name],
                                   default=name == self.category) for name in SHOWN)])

        if getattr(self, "website_footer", None):  # the link follows the category picked
            self.website_footer = help_link(self.category)

        async def choose(interaction):
            self.category = None if menu.values[0] == "overview" else menu.values[0]
            self.draw()
            await interaction.response.edit_message(view=self)
        menu.callback = choose
        self.clear_items()
        self.add_item(discord.ui.Container(
            discord.ui.TextDisplay(self.text()), discord.ui.Separator(), discord.ui.ActionRow(menu),
            accent_colour=COLORS["brand"]))
        add_footer(self)

    async def interaction_check(self, interaction):
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Run the help command to browse.", ephemeral=True)
        return False

    async def on_timeout(self):
        disable(self)
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


class Help(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def listed(self, category):
        """The top-level commands of one category, by name."""
        return sorted((command for command in self.bot.commands
                       if not command.hidden and command.extras.get("category") == category),
                      key=lambda command: command.name)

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

    async def send_overview(self, ctx, category, prefix):
        view = HelpView(self, ctx.author.id, prefix, category)
        view.message = await ctx.send(view=view)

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
                    line = f"`{prefix}{sub.qualified_name}`: {sub.description or sub.short_doc or 'No description.'}"
                    if total + len(line) + 1 > 980:
                        sub_lines.append(f"…and {len(subs) - len(sub_lines)} more")
                        break
                    sub_lines.append(line)
                    total += len(line) + 1
                embed.add_field(name="Subcommands", value="\n".join(sub_lines), inline=False)

        embed.add_field(name="Examples", value=examples or f"`{prefix}{command.qualified_name}`", inline=False)
        embed.set_footer(text="<required> [optional]")
        await ctx.send(view=box(embed))

    @commands.hybrid_command(name="help", aliases=["commands", "h"], **meta("help"))
    @app_commands.describe(topic="A category or a command (leave empty to see everything)")
    async def help(self, ctx, *, topic: str = None):
        prefix = self.bot.prefixes.get(ctx.guild)
        if topic is None:
            await self.send_overview(ctx, None, prefix)
            return

        topic = " ".join(topic.strip().lower().split())
        if topic in CATEGORIES:
            await self.send_overview(ctx, topic, prefix)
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
        topics = [(f"Category: {name.title()}", name) for name in SHOWN]
        topics += sorted((c.qualified_name, c.qualified_name) for c in self.bot.walk_commands() if not c.hidden)
        return [
            app_commands.Choice(name=label, value=value)
            for label, value in topics if current in value
        ][:25]


async def setup(bot):
    await bot.add_cog(Help(bot))
