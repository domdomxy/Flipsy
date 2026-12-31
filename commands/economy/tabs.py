"""A box that switches between pages with buttons (or a menu when there are many), and arrows under long ones."""
import discord

from core.website import add_footer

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
        add_footer(self)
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


class EmbedTabView(discord.ui.View):
    """The same pages as TabView, in a classic embed: only those lay fields out inline."""

    def __init__(self, owner_id, tabs, render, selected, footer=None):
        super().__init__(timeout=180)
        self.owner_id, self.tabs, self.render, self.footer = owner_id, tabs, render, footer
        self.selected, self.page, self.message = selected, 0, None
        self.embed = self.draw()

    def draw(self):
        pages = self.render(self.selected)
        pages = pages if isinstance(pages, list) else [pages]
        self.page = max(0, min(self.page, len(pages) - 1))
        embed = pages[self.page]
        if len(pages) > 1:
            embed.set_footer(text=f"Page {self.page + 1} of {len(pages)}")
        if self.footer:
            embed.add_field(name="\u200b", value=self.footer, inline=False)
        self.clear_items()
        menu = discord.ui.Select(options=[
            discord.SelectOption(label=label, value=key, description=about, default=key == self.selected)
            for key, (label, about) in self.tabs.items()])

        async def choose(interaction):
            await self.show(interaction, menu.values[0], 0)
        menu.callback = choose
        self.add_item(menu)
        if len(pages) > 1:
            for label, step in (("Previous", -1), ("Next", 1)):
                button = discord.ui.Button(label=label, disabled=not 0 <= self.page + step < len(pages))

                async def turn(interaction, step=step):
                    await self.show(interaction, self.selected, self.page + step)
                button.callback = turn
                self.add_item(button)
        return embed

    async def show(self, interaction, selected, page):
        self.selected, self.page = selected, page
        self.embed = self.draw()
        await interaction.response.edit_message(embed=self.embed, view=self)

    interaction_check = TabView.interaction_check

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass
