"""The queue box: the song playing, what's next, and a menu to jump to any of them."""
import asyncio
import math

import discord

from core.box import NO_PINGS, disable
from core.ui import COLORS

from .cards import details, total_length

PAGE_SIZE = 10


class QueueView(discord.ui.LayoutView):
    def __init__(self, bot, guild, players, owner_id):
        super().__init__(timeout=180)
        self.bot = bot
        self.guild = guild
        self.players = players  # the cog's live dict, so a closed player is noticed
        self.owner_id = owner_id
        self.page = 0
        self.message = None
        self.refresh()

    @property
    def player(self):
        return self.players.get(self.guild.id)

    def upcoming(self):
        return list(self.player.queue) if self.player else []

    def page_count(self):
        return max(1, math.ceil(len(self.upcoming()) / PAGE_SIZE))

    def page_tracks(self):
        start = self.page * PAGE_SIZE
        return self.upcoming()[start:start + PAGE_SIZE]

    def refresh(self, notice=None):
        """Rebuild the box to match the queue as it is now."""
        self.page = max(0, min(self.page, self.page_count() - 1))
        current = self.player.current if self.player else None
        upcoming, tracks = self.upcoming(), self.page_tracks()
        items = []
        if notice:
            items += [discord.ui.TextDisplay(notice), discord.ui.Separator()]
        if current:
            items.append(discord.ui.TextDisplay(f"### Now playing\n**{current.link}**\n{details(current)}"))
            if current.thumbnail:
                items += [discord.ui.MediaGallery(discord.MediaGalleryItem(current.thumbnail)),
                          discord.ui.Separator()]
        start = self.page * PAGE_SIZE
        lines = [f"**{number}.** {track.link} `{track.length}`"
                 for number, track in enumerate(tracks, start=start + 1)]
        items.append(discord.ui.TextDisplay("### Up next\n" + ("\n".join(lines) or "Nothing else is queued.")))
        summary = []
        if upcoming:
            summary.append(f"{len(upcoming)} song{'s' if len(upcoming) != 1 else ''} waiting")
            if total_length(upcoming):
                summary.append(f"{total_length(upcoming)} in total")
        if self.page_count() > 1:
            summary.append(f"page {self.page + 1} of {self.page_count()}")
        if summary:
            items.append(discord.ui.TextDisplay("-# " + " · ".join(summary)))
        if tracks:
            menu = discord.ui.Select(
                placeholder="Play a song now",
                options=[discord.SelectOption(label=track.title[:100], value=str(id(track)),
                                              description=f"{track.length} · {track.requester}"[:100])
                         for track in tracks])
            menu.callback = self.choose_song
            items += [discord.ui.Separator(), discord.ui.ActionRow(menu)]
        if self.page_count() > 1:
            items.append(discord.ui.ActionRow(
                self.button("Previous", self.previous_page, self.page == 0),
                self.button("Next", self.next_page, self.page >= self.page_count() - 1)))
        self.clear_items()
        self.add_item(discord.ui.Container(*items, accent_colour=COLORS["brand"]))

    def button(self, label, callback, disabled):
        button = discord.ui.Button(label=label, style=discord.ButtonStyle.secondary, disabled=disabled)
        button.callback = callback
        return button

    async def update(self, interaction, notice=None):
        self.refresh(notice)
        edit = (interaction.edit_original_response if interaction.response.is_done()
                else interaction.response.edit_message)
        await edit(view=self, allowed_mentions=NO_PINGS)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "Only the person who opened this queue can use it.", ephemeral=True)
            return False
        return True

    async def choose_song(self, interaction):
        player = self.player
        voice = interaction.user.voice
        if player and (not voice or voice.channel != player.voice.channel):
            await interaction.response.send_message(
                f"Join {player.voice.channel.mention} to control the music.", ephemeral=True)
            return
        chosen = interaction.data["values"][0]
        track = next((t for t in self.upcoming() if str(id(t)) == chosen), None)
        if track is None:
            await self.update(interaction, "That song is no longer in the queue.")
            return
        await interaction.response.defer()
        player.play_now(track)
        for _ in range(20):  # give the player a moment, so the box shows the new song
            if player.current is track:
                break
            await asyncio.sleep(0.1)
        self.page = 0
        await self.update(interaction, f"Playing {track.link} now.")

    async def previous_page(self, interaction):
        self.page -= 1
        await self.update(interaction)

    async def next_page(self, interaction):
        self.page += 1
        await self.update(interaction)

    async def on_timeout(self):
        disable(self)
        if self.message:
            try:
                await self.message.edit(view=self, allowed_mentions=NO_PINGS)
            except discord.HTTPException:
                pass
