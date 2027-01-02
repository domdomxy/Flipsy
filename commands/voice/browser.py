"""Pick a language, then a voice, from two menus."""
import discord

from core.ui import COLORS

PAGE = 25  # the most options one Discord menu holds


class VoiceBrowser(discord.ui.LayoutView):
    def __init__(self, voices, owner_id, choose, language=None):
        """choose(interaction, voice) saves the voice and returns the line to show."""
        super().__init__(timeout=180)
        self.voices, self.owner_id, self.choose = voices, owner_id, choose
        self.languages = sorted({voice["language"] for voice in voices})
        self.language, self.note, self.message = language, "", None
        self.page = self.languages.index(language) // PAGE if language else 0
        self.voice_page = 0
        self.refresh()

    async def interaction_check(self, interaction):
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Run the command yourself to pick a voice.", ephemeral=True)
        return False

    def menu(self, placeholder, options, callback):
        select = discord.ui.Select(placeholder=placeholder, options=options)

        async def picked(interaction):
            await callback(interaction, select.values[0])

        select.callback = picked
        return discord.ui.ActionRow(select)

    def pager(self, label, attribute, pages):
        row = []
        for arrow, step in (("\u25C0", -1), ("\u25B6", 1)):
            button = discord.ui.Button(label=f"{arrow} {label}", disabled=not 0 <= getattr(self, attribute) + step < pages)

            async def turn(interaction, step=step):
                setattr(self, attribute, getattr(self, attribute) + step)
                await self.redraw(interaction)

            button.callback = turn
            row.append(button)
        return discord.ui.ActionRow(*row)

    def refresh(self):
        language_pages = -(-len(self.languages) // PAGE)
        text = f"### Text to speech voices\n{len(self.voices)} voices in {len(self.languages)} languages."
        items = [discord.ui.TextDisplay(text), self.menu(
            self.language or f"Choose a language ({self.page + 1}/{language_pages})",
            [discord.SelectOption(label=name, default=name == self.language)
             for name in self.languages[self.page * PAGE:(self.page + 1) * PAGE]], self.pick_language)]
        if language_pages > 1:
            items.append(self.pager("Languages", "page", language_pages))
        if self.language:
            found = [voice for voice in self.voices if voice["language"] == self.language]
            pages = -(-len(found) // PAGE)
            items.append(self.menu(f"Choose a voice ({len(found)})", [
                discord.SelectOption(label=f"{v['person']} ({v['gender'].lower()})", value=v["name"],
                                     description=f"{v['region']} \u00b7 {v['name']}"[:100])
                for v in found[self.voice_page * PAGE:(self.voice_page + 1) * PAGE]], self.pick_voice))
            if pages > 1:
                items.append(self.pager("Voices", "voice_page", pages))
        if self.note:
            items.append(discord.ui.TextDisplay(self.note))
        self.clear_items()
        self.add_item(discord.ui.Container(*items, accent_colour=COLORS["brand"]))

    async def redraw(self, interaction):
        self.refresh()
        await interaction.response.edit_message(view=self)

    async def pick_language(self, interaction, value):
        self.language, self.voice_page, self.note = value, 0, ""
        await self.redraw(interaction)

    async def pick_voice(self, interaction, value):
        self.note = await self.choose(interaction, value)
        await self.redraw(interaction)

    async def on_timeout(self):
        for item in self.walk_children():
            if isinstance(item, (discord.ui.Button, discord.ui.Select)):
                item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass
