"""Turn commands or whole categories off, for the server or one channel."""
from typing import Union

import discord
from discord import app_commands
from discord.ext import commands

from core.box import NO_PINGS, disable
from core.gates import PROTECTED, SERVER, GateStore, command_keys, is_enabled
from core.ui import COLORS, make_embed, reply

from ..catalog import CATEGORIES, meta

Channel = Union[discord.TextChannel, discord.VoiceChannel, discord.StageChannel, discord.ForumChannel]


class CommandOff(commands.CheckFailure):
    """The command is switched off where it was used."""


def staff_only():
    """Manage Server, Manage Messages or Timeout Members (administrators have all three)."""
    def check(ctx):
        permissions = ctx.author.guild_permissions
        if (permissions.administrator or permissions.manage_guild
                or permissions.manage_messages or permissions.moderate_members):
            return True
        raise commands.MissingPermissions(["manage_messages"])
    return commands.check(check)


class CommandList(discord.ui.LayoutView):
    """Which commands are on in one channel: a summary, and a menu to open one category."""

    def __init__(self, owner_id, prefix, groups, rules):
        """groups: {category: (on, off)}. rules: lines describing the server's rules."""
        super().__init__(timeout=180)
        self.owner_id, self.prefix, self.groups, self.rules = owner_id, prefix, groups, rules
        self.category, self.message = None, None
        self.draw()

    def text(self):
        if self.category is None:
            lines = [f"{'\u274C' if not on else '\u2705'} **{name.title()}** {len(on)}/{len(on) + len(off)}"
                     for name, (on, off) in self.groups.items()]
            if self.rules:
                lines += ["", "**Rules**", *self.rules[:10]]
                if len(self.rules) > 10:
                    lines.append(f"…and {len(self.rules) - 10} more")
            lines.append(f"-# `{self.prefix}command disable <name>` or `enable <name>`")
            return "### Command control\n" + "\n".join(lines)
        on, off = self.groups[self.category]
        parts = [f"### {self.category.title()}"]
        for icon, names in (("\u2705", on), ("\u274C", off)):
            if names:
                parts.append(f"{icon} " + " ".join(f"`{name}`" for name in names))
        return "\n".join(parts)[:3900]

    def draw(self):
        menu = discord.ui.Select(options=[
            discord.SelectOption(label="Summary", value="summary", default=self.category is None),
            *(discord.SelectOption(label=name.title(), value=name, default=name == self.category)
              for name in self.groups)])

        async def choose(interaction):
            self.category = None if menu.values[0] == "summary" else menu.values[0]
            self.draw()
            await interaction.response.edit_message(view=self, allowed_mentions=NO_PINGS)
        menu.callback = choose
        self.clear_items()
        self.add_item(discord.ui.Container(
            discord.ui.TextDisplay(self.text()), discord.ui.Separator(), discord.ui.ActionRow(menu),
            accent_colour=COLORS["brand"]))

    async def interaction_check(self, interaction):
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Run the command yourself to browse.", ephemeral=True)
        return False

    async def on_timeout(self):
        disable(self)
        if self.message:
            try:
                await self.message.edit(view=self, allowed_mentions=NO_PINGS)
            except discord.HTTPException:
                pass


class Toggles(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = GateStore()

    async def cog_load(self):
        self.bot.add_check(self.check_enabled)  # covers prefix and slash

    async def cog_unload(self):
        self.bot.remove_check(self.check_enabled)

    def allows(self, channel, name, category):
        """Whether a command may be used in this server channel."""
        if name.split()[0] in PROTECTED:
            return True
        # A thread follows its own rules first, then its parent channel's.
        scopes = [channel.id]
        if isinstance(channel, discord.Thread):
            scopes.append(channel.parent_id)
        rules = self.store.rules(channel.guild.id)
        return is_enabled(rules, command_keys(name, category), scopes)

    def check_enabled(self, ctx):
        command = ctx.command
        if ctx.guild and not self.allows(
                ctx.channel, command.qualified_name, command.extras.get("category")):
            raise CommandOff()
        return True

    def find(self, text):
        """(label, keys, covered keys) for a command or category name, or None."""
        text = " ".join(text.lower().split()).removeprefix("/")
        if text in ("greeting welcome", "greeting farewell", "greeting dm"):  # website switches, not commands
            return f"`{text}`", command_keys(text, "welcome"), []
        walk = list(self.bot.walk_commands())
        if text in CATEGORIES:
            covered = [f"cmd:{c.qualified_name}" for c in walk if c.extras.get("category") == text]
            return f"the **{text}** category", [f"cat:{text}"], covered
        command = self.bot.get_command(text)  # also resolves aliases such as "lb"
        if command is None or (command.root_parent or command).name in PROTECTED:
            return None
        name = command.qualified_name
        covered = [f"cmd:{c.qualified_name}" for c in walk if c.qualified_name.startswith(name + " ")]
        return f"`{name}`", command_keys(name, command.extras.get("category")), covered

    async def toggle(self, ctx, target, channel, enabled):
        found = self.find(target)
        if found is None:
            await reply(ctx, "Unknown or protected",
                        f"`{target[:50]}` isn't a command or category that can be turned off.", "warning")
            return
        label, keys, covered = found
        where = channel.mention if channel else "this server"
        state = "enabled" if enabled else "disabled"
        channel_id = channel.id if channel else SERVER
        if not self.store.set(ctx.guild.id, channel_id, keys, covered, enabled):
            await reply(ctx, "Nothing to change", f"{label} is already {state} in {where}.", "warning")
            return
        embed = make_embed(ctx, "Command enabled" if enabled else "Command disabled",
                           None, "success" if enabled else "error")
        embed.add_field(name="Target", value=label)
        embed.add_field(name="Where", value=channel.mention if channel else "Whole server")
        embed.add_field(name="Changed by", value=ctx.author.mention)
        if channel is None:
            own = {keys[0], *covered}
            others = sorted({f"<#{c}>" for (c, key), on in self.store.rules(ctx.guild.id).items()
                             if c != SERVER and key in own and on != enabled})
            if others:
                embed.add_field(name="Channel rules still apply in", value=", ".join(others[:10]), inline=False)
        await ctx.send(embed=embed)

    def overview(self, ctx, channel):
        """Every command with its state in one channel, grouped by category."""
        groups = {category: ([], []) for category in CATEGORIES}  # (on, off)
        for command in sorted(self.bot.walk_commands(), key=lambda c: c.qualified_name):
            category = command.extras.get("category")
            if category in groups:
                on = self.allows(channel, command.qualified_name, category)
                groups[category][0 if on else 1].append(command.qualified_name)

        rules = []
        for (channel_id, key), enabled in sorted(self.store.rules(ctx.guild.id).items()):
            kind, name = key.split(":", 1)
            what = f"{name} category" if kind == "cat" else name
            where = f"<#{channel_id}>" if channel_id else "whole server"
            rules.append(f"{'\u2705' if enabled else '\u274C'} `{what}` in {where}")
        return CommandList(ctx.author.id, self.bot.prefixes.get(ctx.guild),
                           {name: group for name, group in groups.items() if any(group)}, rules)

    async def send_overview(self, ctx, channel):
        view = self.overview(ctx, channel)
        view.message = await ctx.send(view=view, allowed_mentions=NO_PINGS)

    @commands.hybrid_group(name="command", aliases=["cmd"], invoke_without_command=True, **meta("command"))
    @app_commands.default_permissions(manage_messages=True)
    @commands.guild_only()
    @staff_only()
    async def command_group(self, ctx):
        await self.send_overview(ctx, ctx.channel)

    @command_group.command(name="list", **meta("command list"))
    @commands.guild_only()
    @staff_only()
    @app_commands.describe(channel="Show the status in this channel (defaults to the current one)")
    async def command_list(self, ctx, channel: Channel = None):
        await self.send_overview(ctx, channel or ctx.channel)

    @command_group.command(name="disable", **meta("command disable"))
    @commands.guild_only()
    @staff_only()
    @app_commands.describe(target="Command or category", channel="Leave empty for the whole server")
    async def command_disable(self, ctx, target: str, channel: Channel = None):
        await self.toggle(ctx, target, channel, False)

    @command_group.command(name="enable", **meta("command enable"))
    @commands.guild_only()
    @staff_only()
    @app_commands.describe(target="Command or category", channel="Leave empty for the whole server")
    async def command_enable(self, ctx, target: str, channel: Channel = None):
        await self.toggle(ctx, target, channel, True)

    @command_group.command(name="reset", **meta("command reset"))
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def command_reset(self, ctx):
        if self.store.reset(ctx.guild.id):
            await reply(ctx, "Command rules reset", "Every command is enabled again.", "success")
        else:
            await reply(ctx, "Nothing to reset", "There are no command rules.", "warning")

    @command_disable.autocomplete("target")
    @command_enable.autocomplete("target")
    async def target_autocomplete(self, interaction, current):
        current = current.lower()
        names = [(f"Category: {name}", name) for name in CATEGORIES]
        names += sorted((c.qualified_name, c.qualified_name) for c in self.bot.walk_commands()
                        if (c.root_parent or c).name not in PROTECTED)
        return [app_commands.Choice(name=label, value=value)
                for label, value in names if current in value][:25]


async def setup(bot):
    await bot.add_cog(Toggles(bot))
