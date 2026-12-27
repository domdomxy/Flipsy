"""A box that switches between pages with buttons (or a menu when there are many), and arrows under long ones."""
import discord

from core.box import NO_PINGS, container, disable


class TabView(discord.ui.LayoutView):
    def __init__(self, owner_id, tabs, render, selected):
        """tabs: {key: (label, description)}. render(key) returns an embed, or a list of pages."""
        super().__init__(timeout=180)
        self.owner_id, self.tabs, self.render, self.message = owner_id, tabs, render, None
        self.selected, self.page = selected, 0
        self.draw()

    def _button(self, label, callback, active=False, disabled=False):
        style = discord.ButtonStyle.primary if active else discord.ButtonStyle.secondary
        button = discord.ui.Button(label=label, style=style, disabled=disabled)
        button.callback = callback
        return button

    def _chooser(self, key, page=0):
        async def choose(interaction):
            self.selected, self.page = key, page
            self.draw()
            await interaction.response.edit_message(view=self, allowed_mentions=NO_PINGS)
        return choose

    def _menu(self):
        menu = discord.ui.Select(options=[
            discord.SelectOption(label=label, value=key, description=about, default=key == self.selected)
            for key, (label, about) in self.tabs.items()])

        async def choose(interaction):
            await self._chooser(menu.values[0])(interaction)
        menu.callback = choose
        return menu

    def draw(self):
        """Lay out the box for the current page."""
        pages = self.render(self.selected)
        if not isinstance(pages, list):
            pages = [pages]
        self.page = max(0, min(self.page, len(pages) - 1))
        embed = pages[self.page]
        if len(pages) > 1:
            footer = (f"Page {self.page + 1} of {len(pages)}", embed.footer.text)
            embed.set_footer(text=" · ".join(part for part in footer if part))

        if len(self.tabs) > 3:  # that many buttons wrap badly on phones
            tabs = [self._menu()]
        else:
            tabs = [self._button(label, self._chooser(key), active=key == self.selected)
                    for key, (label, _) in self.tabs.items()]
        self.clear_items()
        self.add_item(container(embed, top=[tabs]))
        if len(pages) > 1:
            self.add_item(discord.ui.ActionRow(
                self._button("Previous", self._chooser(self.selected, self.page - 1), disabled=self.page == 0),
                self._button("Next", self._chooser(self.selected, self.page + 1),
                             disabled=self.page == len(pages) - 1)))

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


async def send_tabs(ctx, tabs, render, selected):
    view = TabView(ctx.author.id, tabs, render, selected)
    view.message = await ctx.send(view=view, allowed_mentions=NO_PINGS)
