"""A server's features on one panel: an overview page, then a page to switch and set up each feature."""
import discord
from discord.ext import commands

from core.box import NO_PINGS, container, disable
from core.durations import format_duration, parse_duration
from core.ui import build_embed

from ..catalog import meta
from ..moderation.logs import MAX_LOG_CHANNELS, post_log, usable
from ..voice.rooms import BOT_NEEDS, HUB_NAME

MAX_TIMEOUT = 28 * 86400
MAX_AGE = 365 * 86400
ON, OFF = "\u2705", "\u274C"

# key: (name, what it does, permission needed to change it: the same as its own commands)
FEATURES = {
    "antispam": ("Anti-spam", "Deletes spam and times out the sender.", "manage_guild"),
    "antiraid": ("Anti-raid", "Kicks very new accounts when they join.", "manage_guild"),
    "voice": ("Join to create", "Gives members their own temporary voice channel.", "manage_guild"),
    "levels": ("Levels", "Members earn XP by chatting.", "administrator"),
    "modlog": ("Moderation log", "Records moderation actions in your channels.", "administrator"),
    "tickets": ("Tickets", "Private support channels opened with a button.", "administrator"),
}


def state(bot, guild, key):
    """(is it on, one line of settings)."""
    if key == "antispam":
        s = bot.get_cog("AntiSpam").store.settings(guild.id)
        return s["enabled"], (f"{s['messages']} messages in {s['seconds']}s, "
                              f"{format_duration(s['timeout'])} timeout")
    if key == "antiraid":
        age = bot.get_cog("Raid").store.min_age(guild.id)
        return age is not None, (f"Accounts younger than {format_duration(age)}" if age else "")
    if key == "voice":
        hub = guild.get_channel(bot.get_cog("VoiceRooms").store.hub(guild.id) or 0)
        return hub is not None, hub.mention if hub else ""
    if key == "levels":
        return bot.get_cog("Levels").store.is_enabled(guild.id), ""
    if key == "modlog":
        targets = bot.get_cog("ModLog").store.log_targets(guild.id)
        return bool(targets), ", ".join(f"<#{channel}> ({shows})" for channel, shows in targets.items())
    settings = bot.get_cog("Tickets").store.settings(guild.id)
    if not settings or not guild.get_channel(settings["category_id"] or 0):
        return False, ""
    transcripts = settings["transcript_channel_id"]
    return True, (f"Staff: <@&{settings['staff_role_id']}>"
                  + (f", transcripts in <#{transcripts}>" if transcripts else ""))


class SettingsForm(discord.ui.Modal):
    def __init__(self, view, key):
        super().__init__(title=f"{FEATURES[key][0]} settings")
        self.view, self.key = view, key
        guild = view.guild
        if key == "antispam":
            s = view.bot.get_cog("AntiSpam").store.settings(guild.id)
            fields = (("messages", "Messages before it is spam (3 to 20)", str(s["messages"])),
                      ("seconds", "Within how many seconds (2 to 60)", str(s["seconds"])),
                      ("timeout", "Timeout, such as 30s, 5m or 1h", format_duration_short(s["timeout"])))
        else:
            age = view.bot.get_cog("Raid").store.min_age(guild.id)
            fields = (("age", "Minimum account age, such as 12h or 7d",
                       format_duration_short(age or 7 * 86400)),)
        self.inputs = {}
        for name, label, value in fields:
            self.inputs[name] = discord.ui.TextInput(label=label, default=value, max_length=10)
            self.add_item(self.inputs[name])

    async def on_submit(self, interaction):
        if not await self.view.allowed(interaction, self.key):
            return
        values = {name: field.value.strip() for name, field in self.inputs.items()}
        problem = self.view.save_settings(self.key, values)
        if problem:
            await interaction.response.send_message(problem, ephemeral=True)
            return
        await self.view.changed(interaction, self.key, "settings changed")


def format_duration_short(seconds):
    """The form accepts what it shows: 300 becomes 5m."""
    for size, unit in ((86400, "d"), (3600, "h"), (60, "m")):
        if seconds % size == 0:
            return f"{seconds // size}{unit}"
    return f"{seconds}s"


class StatusView(discord.ui.LayoutView):
    def __init__(self, bot, guild, owner_id):
        super().__init__(timeout=180)
        self.bot, self.guild, self.owner_id = bot, guild, owner_id
        self.selected = None  # None is the overview
        self.message = None
        self.refresh()

    # ---- What is shown

    def embed(self):
        """The text of the current page."""
        if self.selected is None:
            lines, running = [], 0
            for key, (name, _, _) in FEATURES.items():
                on, detail = state(self.bot, self.guild, key)
                running += bool(on)
                lines.append(f"{ON if on else OFF} **{name}**" + (f" · {detail}" if detail else ""))
            embed = build_embed(self.bot, self.guild, "Server status",
                                f"-# {running} of {len(FEATURES)} features on\n" + "\n".join(lines), "brand")
        else:
            name, about, permission = FEATURES[self.selected]
            on, detail = state(self.bot, self.guild, self.selected)
            text = about + (f"\n**Settings:** {detail}" if detail else "")
            if permission == "administrator":
                text += "\n-# Only administrators can change this."
            embed = build_embed(self.bot, self.guild, f"{ON if on else OFF} {name}: {'On' if on else 'Off'}",
                                text, "success" if on else "info")
        return embed

    @staticmethod
    def pages():
        return [None, *FEATURES]  # None is the overview

    def button(self, label, style, callback, disabled=False):
        item = discord.ui.Button(label=label, style=style, disabled=disabled)
        item.callback = callback
        return item

    def menu(self, item, callback):
        async def chosen(interaction):
            if await self.allowed(interaction, self.selected):
                await callback(interaction, item.values[0])
        item.callback = chosen
        return item

    def turn_to(self, key):
        async def turn(interaction):
            self.selected = key
            await self.show(interaction)
        return turn

    def refresh(self):
        """Lay out the page: the feature menu, its text, its controls, and the page buttons under the box."""
        key = self.selected
        jump = discord.ui.Select(placeholder="Jump to a feature", options=[
            discord.SelectOption(label="Overview", value="overview", default=key is None),
            *(discord.SelectOption(label=name, value=value, description=about, default=value == key)
              for value, (name, about, _) in FEATURES.items())])

        async def jumped(interaction):
            await self.turn_to(None if jump.values[0] == "overview" else jump.values[0])(interaction)
        jump.callback = jumped

        pages = self.pages()
        index = pages.index(key)
        secondary = discord.ButtonStyle.secondary
        self.clear_items()
        self.add_item(container(self.embed(), top=[[jump]], bottom=[] if key is None else self.controls(key)))
        self.add_item(discord.ui.ActionRow(
            self.button("Previous", secondary, self.turn_to(pages[max(0, index - 1)]), index == 0),
            discord.ui.Button(label=f"{index + 1} / {len(pages)}", style=secondary, disabled=True),
            self.button("Next", secondary, self.turn_to(pages[min(len(pages) - 1, index + 1)]),
                        index == len(pages) - 1)))

    def controls(self, key):
        """The rows of buttons and menus for one feature."""
        on, _ = state(self.bot, self.guild, key)
        buttons, rows = [], []
        if on:
            buttons.append(self.button("Turn off", discord.ButtonStyle.danger, self.turn_off))
        elif key in ("antispam", "antiraid", "voice", "levels"):
            buttons.append(self.button("Turn on", discord.ButtonStyle.success, self.turn_on))
        if key in ("antispam", "antiraid"):
            buttons.append(self.button("Settings", discord.ButtonStyle.primary, self.open_form))
        text, voice = [discord.ChannelType.text], [discord.ChannelType.voice]
        if key == "voice":
            rows.append([self.menu(discord.ui.ChannelSelect(
                placeholder="Use an existing voice channel", channel_types=voice), self.set_hub)])
        elif key == "modlog":
            for shows, label in (("public", "Add a public log channel (punishments)"),
                                 ("private", "Add a private log channel (everything else)"),
                                 ("all", "Add a channel that gets everything")):
                async def add(interaction, channel, shows=shows):
                    await self.add_log(interaction, channel, shows)
                rows.append([self.menu(discord.ui.ChannelSelect(placeholder=label, channel_types=text), add)])
        elif key == "tickets":
            rows.append([self.menu(discord.ui.RoleSelect(
                placeholder="Staff role (posts the ticket button here)"), self.set_staff)])
            if on:
                rows.append([self.menu(discord.ui.ChannelSelect(
                    placeholder="Private channel for transcripts", channel_types=text), self.set_transcripts)])
        if buttons:  # last, so switching a feature off sits apart from setting it up
            rows.append(buttons)
        return rows

    # ---- Who may press

    async def interaction_check(self, interaction):
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Run `/status` to get your own panel.", ephemeral=True)
        return False

    async def allowed(self, interaction, key):
        """Checked on every change, in case the member lost the permission since."""
        permission = FEATURES[key][2]
        if getattr(interaction.user.guild_permissions, permission):
            return True
        await interaction.response.send_message(
            f"You need **{permission.replace('_', ' ').replace('guild', 'server').title()}** for that.",
            ephemeral=True)
        return False

    async def refuse(self, interaction, text):
        await interaction.response.send_message(text, ephemeral=True)

    def missing(self, *permissions):
        mine = self.guild.me.guild_permissions
        names = [p.replace("_", " ").title() for p in permissions if not getattr(mine, p)]
        return f"I need these permissions first: {', '.join(names)}." if names else None

    # ---- Actions

    async def show(self, interaction):
        self.refresh()
        if interaction.response.is_done():
            await interaction.edit_original_response(view=self, allowed_mentions=NO_PINGS)
        else:
            await interaction.response.edit_message(view=self, allowed_mentions=NO_PINGS)

    async def changed(self, interaction, key, what):
        await self.show(interaction)
        if key in ("antispam", "antiraid"):  # their commands are logged, so the panel is too
            name = FEATURES[key][0]
            await post_log(self.bot, self.guild, key, f"{name} {what}", moderator=interaction.user)

    async def open_form(self, interaction):
        if await self.allowed(interaction, self.selected):
            await interaction.response.send_modal(SettingsForm(self, self.selected))

    def save_settings(self, key, values):
        """Returns what is wrong, or None once saved."""
        if key == "antiraid":
            age = parse_duration(values["age"])
            if age is None or age > MAX_AGE:
                return "Use an age such as 12h, 7d or 30d, up to 365 days."
            missing = self.missing("kick_members")  # saving an age switches it on
            if missing:
                return missing
            self.bot.get_cog("Raid").store.set_min_age(self.guild.id, age)
            return None
        try:
            messages, seconds = int(values["messages"]), int(values["seconds"])
        except ValueError:
            return "Messages and seconds must be whole numbers."
        timeout = parse_duration(values["timeout"])
        if not (3 <= messages <= 20 and 2 <= seconds <= 60):
            return "Use 3 to 20 messages in 2 to 60 seconds."
        if timeout is None or timeout > MAX_TIMEOUT:
            return "Use a timeout such as 30s, 5m or 1h, up to 28 days."
        self.bot.get_cog("AntiSpam").store.update(
            self.guild.id, messages=messages, seconds=seconds, timeout=timeout)
        return None

    async def turn_on(self, interaction):
        key = self.selected
        if not await self.allowed(interaction, key):
            return
        needs = {"antispam": ("manage_messages", "moderate_members"), "antiraid": ("kick_members",),
                 "voice": BOT_NEEDS}.get(key, ())
        missing = self.missing(*needs)
        if missing:
            return await self.refuse(interaction, missing)
        if key == "antispam":
            self.bot.get_cog("AntiSpam").store.update(self.guild.id, enabled=True)
        elif key == "antiraid":
            self.bot.get_cog("Raid").store.set_min_age(self.guild.id, 7 * 86400)
        elif key == "levels":
            self.bot.get_cog("Levels").store.set_enabled(self.guild.id, True)
        else:
            await interaction.response.defer()
            try:
                channel = await self.guild.create_voice_channel(HUB_NAME)
            except discord.HTTPException:
                return await interaction.followup.send("I couldn't create the channel.", ephemeral=True)
            self.bot.get_cog("VoiceRooms").store.set_hub(self.guild.id, channel.id)
        await self.changed(interaction, key, "enabled")

    async def turn_off(self, interaction):
        key = self.selected
        if not await self.allowed(interaction, key):
            return
        if key == "antispam":
            self.bot.get_cog("AntiSpam").store.update(self.guild.id, enabled=False)
        elif key == "antiraid":
            self.bot.get_cog("Raid").store.set_min_age(self.guild.id, None)
        elif key == "voice":
            self.bot.get_cog("VoiceRooms").store.set_hub(self.guild.id, None)
        elif key == "levels":
            self.bot.get_cog("Levels").store.set_enabled(self.guild.id, False)
        elif key == "modlog":
            self.bot.get_cog("ModLog").store.clear_log_channels(self.guild.id)
        else:
            self.bot.get_cog("Tickets").store.disable(self.guild.id)
        await self.changed(interaction, key, "disabled")

    async def set_hub(self, interaction, choice):
        missing = self.missing(*BOT_NEEDS)
        if missing:
            return await self.refuse(interaction, missing)
        store = self.bot.get_cog("VoiceRooms").store
        if store.owner(choice.id):
            return await self.refuse(interaction, "A member's temporary channel can't be used.")
        store.set_hub(self.guild.id, choice.id)
        await self.changed(interaction, "voice", "changed")

    async def add_log(self, interaction, choice, shows):
        channel = self.guild.get_channel(choice.id)
        store = self.bot.get_cog("ModLog").store
        targets = store.log_targets(self.guild.id)
        if channel is None or not usable(channel, self.guild):
            return await self.refuse(interaction, "I can't send embeds in that channel.")
        if channel.id not in targets and len(targets) >= MAX_LOG_CHANNELS:
            return await self.refuse(interaction, f"You can have up to {MAX_LOG_CHANNELS} log channels.")
        store.add_log_channel(self.guild.id, channel.id, shows)
        await self.changed(interaction, "modlog", "changed")

    async def set_staff(self, interaction, role):
        if role.is_default() or role.managed:
            return await self.refuse(interaction, "Pick a normal role for the ticket staff.")
        missing = self.missing("manage_channels", "manage_roles")
        if missing:
            return await self.refuse(interaction, missing)
        permissions = interaction.channel.permissions_for(self.guild.me)
        if not (permissions.view_channel and permissions.send_messages and permissions.embed_links):
            return await self.refuse(interaction, "I can't post embeds in this channel.")
        await interaction.response.defer()
        try:
            await self.bot.get_cog("Tickets").open_desk(self.guild, role, interaction.channel)
        except discord.HTTPException:
            return await interaction.followup.send("I couldn't set up tickets.", ephemeral=True)
        await self.changed(interaction, "tickets", "enabled")

    async def set_transcripts(self, interaction, choice):
        channel = self.guild.get_channel(choice.id)
        if channel is None or channel.permissions_for(self.guild.default_role).view_channel:
            return await self.refuse(interaction, "Everyone can see that channel. Pick a private one.")
        self.bot.get_cog("Tickets").store.set_transcripts(self.guild.id, channel.id)
        await self.changed(interaction, "tickets", "changed")

    async def on_timeout(self):
        disable(self)
        if self.message:
            try:
                await self.message.edit(view=self, allowed_mentions=NO_PINGS)
            except discord.HTTPException:
                pass


class Status(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="status", aliases=["features", "settings"], **meta("status"))
    @discord.app_commands.default_permissions(manage_guild=True)
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def status(self, ctx):
        view = StatusView(self.bot, ctx.guild, ctx.author.id)
        view.message = await ctx.send(view=view, allowed_mentions=NO_PINGS)


async def setup(bot):
    await bot.add_cog(Status(bot))
