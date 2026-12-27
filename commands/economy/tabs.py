"""A message with a menu that switches between pages, and arrows for long ones."""
import discord


class TabView(discord.ui.View):
    def __init__(self, owner_id, tabs, render, selected):
        """tabs: {key: (label, description)}. render(key) returns an embed, or a list of pages."""
        super().__init__(timeout=180)
        self.owner_id, self.render, self.message = owner_id, render, None
        self.selected, self.page = selected, 0
        self.menu = discord.ui.Select(row=0, options=[
            discord.SelectOption(label=label, value=key, description=text, default=key == selected)
            for key, (label, text) in tabs.items()])
        self.menu.callback = self.switch
        self.previous = discord.ui.Button(label="Previous", row=1)
        self.previous.callback = self.go_back
        self.next = discord.ui.Button(label="Next", row=1)
        self.next.callback = self.go_on

    def current(self):
        """The embed to show now, with the controls set to match it."""
        pages = self.render(self.selected)
        if not isinstance(pages, list):
            pages = [pages]
        self.page = max(0, min(self.page, len(pages) - 1))
        embed = pages[self.page]
        self.clear_items()
        self.add_item(self.menu)
        if len(pages) > 1:
            embed.set_footer(text=f"Page {self.page + 1} of {len(pages)}")
            embed.timestamp = None
            self.previous.disabled = self.page == 0
            self.next.disabled = self.page == len(pages) - 1
            self.add_item(self.previous)
            self.add_item(self.next)
        return embed

    async def interaction_check(self, interaction):
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Run the command yourself to browse.", ephemeral=True)
        return False

    async def show(self, interaction):
        embed = self.current()
        await interaction.response.edit_message(embed=embed, view=self)

    async def switch(self, interaction):
        self.selected, self.page = interaction.data["values"][0], 0
        for option in self.menu.options:
            option.default = option.value == self.selected
        await self.show(interaction)

    async def go_back(self, interaction):
        self.page -= 1
        await self.show(interaction)

    async def go_on(self, interaction):
        self.page += 1
        await self.show(interaction)

    async def on_timeout(self):
        if self.message:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


async def send_tabs(ctx, tabs, render, selected):
    view = TabView(ctx.author.id, tabs, render, selected)
    view.message = await ctx.send(embed=view.current(), view=view)
