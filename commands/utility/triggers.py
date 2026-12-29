"""Triggers: react or reply when a message contains a phrase."""
import json
import logging
import re
import time

import discord
from discord import app_commands
from discord.ext import commands

from core.placeholders import fill, words
from core.ui import reply

from ..catalog import meta
from .tags import NO_PINGS, clean_name, may_use, tag_message
from .tags_store import TagStore

logger = logging.getLogger(__name__)

MAX_TRIGGERS = 100
MAX_REACTIONS = 3  # per message
REPLY_COOLDOWN = 5  # seconds per channel, so a repeated phrase can't flood it
CUSTOM_EMOJI = re.compile(r"<a?:\w+:\d+>")


def normalize(phrase):
    return " ".join(phrase.lower().split())


def contains(text, phrase):
    """Whole words only: "hi" doesn't match inside "this"."""
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text) is not None


def is_usable_emoji(emoji):
    emoji = emoji.strip()
    return bool(CUSTOM_EMOJI.fullmatch(emoji)) or (bool(emoji) and not emoji.isascii())


class _TriggerModal(discord.ui.Modal):
    """Shared modal helpers for adding or deleting triggers from the menu."""

    def __init__(self, cog, menu_message, title, filter_by="all"):
        super().__init__(title=title)
        self.cog = cog
        self.menu_message = menu_message
        self.filter_by = filter_by

    async def refresh_menu(self, interaction):
        if not self.menu_message or not interaction.guild:
            return
        try:
            embed = self.cog.build_list_embed(interaction.client, interaction.guild, self.filter_by)
            await self.menu_message.edit(embed=embed, view=TriggerMenu(self.cog, self.filter_by))
        except discord.HTTPException:
            pass

    async def save_and_confirm(self, interaction, phrase, entries, summary):
        phrase = normalize(phrase)
        if not 2 <= len(phrase) <= 100:
            await interaction.response.send_message(
                "A trigger phrase needs 2 to 100 characters.", ephemeral=True)
            return
        guild_id = interaction.guild.id
        existing = {(row[0], row[1]) for row in self.cog.store.triggers(guild_id)}
        new_count = sum(1 for action, _, _ in entries if (phrase, action) not in existing)
        if len(existing) + new_count > MAX_TRIGGERS:
            await interaction.response.send_message(
                f"This server can't exceed {MAX_TRIGGERS} triggers.", ephemeral=True)
            return
        for action, kind, value in entries:
            self.cog.store.save_trigger(guild_id, phrase, action, kind, value, by=interaction.user.id)
        await self.cog.on_triggers_changed(guild_id)
        await self.refresh_menu(interaction)
        shown = discord.utils.escape_markdown(phrase)
        await interaction.response.send_message(
            f"Saved trigger for **{shown}** ({summary}).", ephemeral=True)

    def resolve_response(self, message_text, tag_name):
        message_text = message_text.replace("\\n", "\n").strip()
        tag_name = clean_name(tag_name) if tag_name.strip() else ""
        if tag_name:
            if self.cog.store.tag(self.menu_message.guild.id, tag_name) is None:
                return None, "That tag doesn't exist. Create it first."
            return ("tag", tag_name), None
        if not message_text:
            return None, "Provide either a reply message or a tag name."
        if len(message_text) > 2000:
            return None, "Replies can hold up to 2000 characters."
        return ("text", message_text), None


class ReactTriggerModal(_TriggerModal):
    def __init__(self, cog, menu_message, filter_by="all"):
        super().__init__(cog, menu_message, "Add React Trigger", filter_by)
        self.phrase = discord.ui.TextInput(
            label="Trigger phrase", placeholder="e.g. good morning", min_length=2, max_length=100)
        self.emoji = discord.ui.TextInput(
            label="Emoji", placeholder="e.g. 👋 or <:wave:123456789>", max_length=64)
        self.add_item(self.phrase)
        self.add_item(self.emoji)

    async def on_submit(self, interaction: discord.Interaction):
        emoji = self.emoji.value.strip()
        if not is_usable_emoji(emoji):
            await interaction.response.send_message("I can't react with that emoji.", ephemeral=True)
            return
        await self.save_and_confirm(
            interaction, self.phrase.value, [("react", "emoji", emoji)], f"reacts {emoji}")


class ReplyTriggerModal(_TriggerModal):
    def __init__(self, cog, menu_message, filter_by="all"):
        super().__init__(cog, menu_message, "Add Reply Trigger", filter_by)
        self.phrase = discord.ui.TextInput(
            label="Trigger phrase", placeholder="e.g. good morning", min_length=2, max_length=100)
        self.message_input = discord.ui.TextInput(
            label="Reply message", placeholder="Message to reply with (or leave blank if using a tag)",
            required=False, style=discord.TextStyle.paragraph, max_length=2000)
        self.tag_input = discord.ui.TextInput(
            label="Tag name (optional, overrides message)", placeholder="e.g. rules",
            required=False, max_length=100)
        self.add_item(self.phrase)
        self.add_item(self.message_input)
        self.add_item(self.tag_input)

    async def on_submit(self, interaction: discord.Interaction):
        resolved, problem = self.resolve_response(self.message_input.value, self.tag_input.value)
        if problem:
            await interaction.response.send_message(problem, ephemeral=True)
            return
        kind, value = resolved
        summary = f"sends tag `{value}`" if kind == "tag" else "replies with text"
        await self.save_and_confirm(interaction, self.phrase.value, [("respond", kind, value)], summary)


class BothTriggerModal(_TriggerModal):
    def __init__(self, cog, menu_message, filter_by="all"):
        super().__init__(cog, menu_message, "Add React + Reply Trigger", filter_by)
        self.phrase = discord.ui.TextInput(
            label="Trigger phrase", placeholder="e.g. good morning", min_length=2, max_length=100)
        self.emoji = discord.ui.TextInput(
            label="Emoji", placeholder="e.g. 👋 or <:wave:123456789>", max_length=64)
        self.message_input = discord.ui.TextInput(
            label="Reply message", placeholder="Message to reply with (or leave blank if using a tag)",
            required=False, style=discord.TextStyle.paragraph, max_length=2000)
        self.tag_input = discord.ui.TextInput(
            label="Tag name (optional, overrides message)", placeholder="e.g. rules",
            required=False, max_length=100)
        self.add_item(self.phrase)
        self.add_item(self.emoji)
        self.add_item(self.message_input)
        self.add_item(self.tag_input)

    async def on_submit(self, interaction: discord.Interaction):
        emoji = self.emoji.value.strip()
        if not is_usable_emoji(emoji):
            await interaction.response.send_message("I can't react with that emoji.", ephemeral=True)
            return
        resolved, problem = self.resolve_response(self.message_input.value, self.tag_input.value)
        if problem:
            await interaction.response.send_message(problem, ephemeral=True)
            return
        kind, value = resolved
        reply_label = f"sends tag `{value}`" if kind == "tag" else "replies with text"
        await self.save_and_confirm(
            interaction,
            self.phrase.value,
            [("react", "emoji", emoji), ("respond", kind, value)],
            f"reacts {emoji} & {reply_label}",
        )


class DeleteTriggerModal(_TriggerModal):
    def __init__(self, cog, menu_message, filter_by="all"):
        super().__init__(cog, menu_message, "Delete Trigger", filter_by)
        self.phrase = discord.ui.TextInput(
            label="Trigger phrase to delete", placeholder="e.g. good morning", min_length=2, max_length=100)
        self.add_item(self.phrase)

    async def on_submit(self, interaction: discord.Interaction):
        phrase = normalize(self.phrase.value.strip().strip('"'))
        if not self.cog.store.delete_trigger(interaction.guild.id, phrase):
            await interaction.response.send_message("There is no trigger for that phrase.", ephemeral=True)
            return
        await self.cog.on_triggers_changed(interaction.guild.id)
        await self.refresh_menu(interaction)
        shown = discord.utils.escape_markdown(phrase)
        await interaction.response.send_message(f"Deleted trigger for **{shown}**.", ephemeral=True)


class TriggerMenu(discord.ui.View):
    """Interactive menu to filter, add, or delete triggers."""

    def __init__(self, cog, filter_by="all"):
        super().__init__(timeout=300)
        self.cog = cog
        self.filter_by = filter_by
        styles = {
            "all": self.filter_all,
            "react": self.filter_react,
            "respond": self.filter_reply,
        }
        for key, button in styles.items():
            button.style = discord.ButtonStyle.primary if key == filter_by else discord.ButtonStyle.secondary

    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.permissions.manage_guild:
            return True
        await interaction.response.send_message("You need Manage Server for that.", ephemeral=True)
        return False

    async def _apply_filter(self, interaction: discord.Interaction, filter_by: str):
        embed = self.cog.build_list_embed(interaction.client, interaction.guild, filter_by)
        await interaction.response.edit_message(embed=embed, view=TriggerMenu(self.cog, filter_by))

    @discord.ui.select(
        row=0,
        placeholder="Add or delete a trigger...",
        options=[
            discord.SelectOption(
                label="React", value="react",
                description="React with an emoji when a phrase is said",
            ),
            discord.SelectOption(
                label="Reply", value="reply",
                description="Reply with a message or tag when a phrase is said",
            ),
            discord.SelectOption(
                label="Both (React & Reply)", value="both",
                description="React with an emoji and reply when a phrase is said",
            ),
            discord.SelectOption(
                label="Delete Trigger", value="delete",
                description="Remove all triggers for a phrase",
            ),
        ],
    )
    async def pick_action(self, interaction: discord.Interaction, select: discord.ui.Select):
        choice = select.values[0]
        modals = {
            "react": ReactTriggerModal,
            "reply": ReplyTriggerModal,
            "both": BothTriggerModal,
            "delete": DeleteTriggerModal,
        }
        await interaction.response.send_modal(
            modals[choice](self.cog, interaction.message, self.filter_by))

    @discord.ui.button(label="All", row=1, style=discord.ButtonStyle.primary)
    async def filter_all(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._apply_filter(interaction, "all")

    @discord.ui.button(label="React", row=1, style=discord.ButtonStyle.secondary)
    async def filter_react(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._apply_filter(interaction, "react")

    @discord.ui.button(label="Reply", row=1, style=discord.ButtonStyle.secondary)
    async def filter_reply(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._apply_filter(interaction, "respond")


class Triggers(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = TagStore()
        self.cache = {}  # guild -> trigger rows, read on every message
        self.last_reply = {}  # channel -> time

    @commands.Cog.listener()
    async def on_triggers_changed(self, guild_id):
        self.cache.pop(guild_id, None)

    def rows(self, guild_id):
        if guild_id not in self.cache:
            self.cache[guild_id] = self.store.triggers(guild_id)
        return self.cache[guild_id]

    @commands.Cog.listener()
    async def on_message(self, message):
        if (message.guild is None or message.author.bot or not message.content
                or self.bot.blacklist.blocks(message.author, message.guild)):
            return
        rows = self.rows(message.guild.id)
        if not rows or (await self.bot.get_context(message)).valid:  # commands don't trigger
            return

        text = normalize(message.content)
        matches = [row for row in rows if contains(text, row[0])]
        for _, _, _, emoji in [row for row in matches if row[1] == "react"][:MAX_REACTIONS]:
            try:
                await message.add_reaction(emoji)
            except discord.HTTPException as error:
                logger.warning(f"Trigger reaction failed: {error}")

        response = next((row for row in matches if row[1] == "respond"), None)
        now = time.monotonic()
        if response is None or now - self.last_reply.get(message.channel.id, -REPLY_COOLDOWN) < REPLY_COOLDOWN:
            return
        _, _, kind, value = response
        here = {"guild": message.guild, "member": message.author, "channel": message.channel}
        if kind == "tag":
            tag = self.store.tag(message.guild.id, value)
            if tag is None or not may_use(message.author, tag[2]):
                return
            answer = tag_message(*tag, **here)
        elif kind == "embed":
            answer = tag_message(**json.loads(value), **here)
        else:
            answer = {"content": fill(value, words(**here))[:2000], "allowed_mentions": NO_PINGS}
        self.last_reply[message.channel.id] = now
        try:
            await message.reply(mention_author=False, **answer)
        except discord.HTTPException as error:
            logger.warning(f"Trigger reply failed: {error}")

    async def add(self, ctx, phrase, action, kind, value):
        phrase = normalize(phrase)
        if not 2 <= len(phrase) <= 100:
            await reply(ctx, "Trigger not saved", "A trigger phrase needs 2 to 100 characters.", "warning")
            return
        rows = self.store.triggers(ctx.guild.id)
        if len(rows) >= MAX_TRIGGERS and not any(row[:2] == (phrase, action) for row in rows):
            await reply(ctx, "Trigger not saved", f"This server already has {MAX_TRIGGERS} triggers.", "warning")
            return
        self.store.save_trigger(ctx.guild.id, phrase, action, kind, value, by=ctx.author.id)
        await self.on_triggers_changed(ctx.guild.id)
        shown = discord.utils.escape_markdown(phrase)
        await reply(ctx, "Trigger saved", f"Trigger saved for “{shown}”.", "success")

    def build_list_embed(self, bot, guild, filter_by="all"):
        from core.ui import build_embed
        rows = sorted(self.store.triggers(guild.id))
        if filter_by != "all":
            rows = [row for row in rows if row[1] == filter_by]
        lines = []
        for phrase, action, kind, value in rows:
            what = {"emoji": f"reacts {value}", "tag": f"sends tag `{value}`",
                    "text": f"replies “{value[:60]}”", "embed": "replies with an embed"}[kind]
            lines.append(f"**{discord.utils.escape_markdown(phrase)}** {what}")
        text = "\n".join(lines)
        if len(text) > 4000:
            text = text[:4000].rsplit("\n", 1)[0] + "\n…"
        titles = {"all": "Triggers", "react": "Triggers (React)", "respond": "Triggers (Reply)"}
        empty = {"all": "No triggers yet.", "react": "No react triggers yet.", "respond": "No reply triggers yet."}
        body = text or empty[filter_by]
        return build_embed(bot, guild, titles[filter_by], body, "brand")

    @commands.hybrid_group(fallback="list", invoke_without_command=True, **meta("trigger"))
    @app_commands.default_permissions(manage_guild=True)
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def trigger(self, ctx):
        embed = self.build_list_embed(ctx.bot, ctx.guild)
        await ctx.send(embed=embed, view=TriggerMenu(self))

    @trigger.command(name="reply", **meta("trigger reply"))
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def trigger_reply(self, ctx, phrase: str, *, message: str):
        message = message.replace("\\n", "\n")
        if len(message) > 2000:
            await reply(ctx, "Trigger not saved", "Replies can hold up to 2000 characters.", "warning")
            return
        await self.add(ctx, phrase, "respond", "text", message)

    @trigger.command(name="tag", **meta("trigger tag"))
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def trigger_tag(self, ctx, phrase: str, name: str):
        name = clean_name(name)
        if self.store.tag(ctx.guild.id, name) is None:
            await reply(ctx, "Trigger not saved", "That tag doesn't exist. Create it first.", "warning")
            return
        await self.add(ctx, phrase, "respond", "tag", name)

    @trigger.command(name="react", **meta("trigger react"))
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def trigger_react(self, ctx, phrase: str, emoji: str):
        usable = is_usable_emoji(emoji)
        if usable and ctx.interaction is None:  # try it, to be sure the bot can use it
            try:
                await ctx.message.add_reaction(emoji)
            except discord.HTTPException:
                usable = False
        if not usable:
            await reply(ctx, "Trigger not saved", "I can't react with that emoji.", "warning")
            return
        await self.add(ctx, phrase, "react", "emoji", emoji)

    @trigger.command(name="delete", **meta("trigger delete"))
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def trigger_delete(self, ctx, *, phrase: str):
        phrase = normalize(phrase.strip().strip('"'))
        if not self.store.delete_trigger(ctx.guild.id, phrase):
            await reply(ctx, "Not found", "There is no trigger for that phrase.", "warning")
            return
        await self.on_triggers_changed(ctx.guild.id)
        await reply(ctx, "Trigger deleted", "Trigger deleted.", "success")


async def setup(bot):
    await bot.add_cog(Triggers(bot))
