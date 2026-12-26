import time
from typing import Optional

import discord
from discord.ext import commands

from config import Colors

# cog name -> menu category. A new cog that isn't listed still shows up under its own name.
CATEGORIES = {
    "Moderation": "🛡️ Moderation", "AutoMod": "🤖 Automod", "Security": "🚨 Anti-nuke",
    "Roles": "🎭 Roles", "Activity": "⚡ Activity roles", "Reactions": "😊 Reactions",
    "Events": "👋 Welcome", "Welcome": "👋 Welcome", "Booster": "💎 Boosters",
    "Voice": "🔊 Voice channels", "Music": "🎵 Music", "Leveling": "📈 Levels",
    "Utility": "🔧 Utility", "HelpCog": "🔧 Utility", "Giveaway": "🎉 Automation",
    "Auto": "🎉 Automation", "ScheduledMessages": "🎉 Automation", "AutoResponders": "🎉 Automation",
    "StickyMessages": "📌 Sticky", "Forms": "📝 Forms", "WebhookManager": "🔗 Webhooks",
    "Vanity": "✨ Vanity", "Profile": "🔧 Utility", "Settings": "⚙️ Settings", "Logs": "⚙️ Settings",
    "FakePermissions": "⚙️ Settings", "Backup": "⚙️ Settings", "ErrorHandler": "⚙️ Settings",
}
PAGE_LIMIT = 3500


class HelpMenu(discord.ui.View):
    def __init__(self, author_id: int, home: discord.Embed, pages: dict):
        super().__init__(timeout=180)
        self.author_id, self.home, self.pages = author_id, home, pages
        self.category, self.number, self.message = None, 0, None
        names = list(pages)[:25]  # Discord's limit for one menu
        self.pick.options = [discord.SelectOption(label=name, value=name) for name in names]
        self.refresh()

    def refresh(self):
        count = len(self.pages.get(self.category, []))
        self.previous.disabled = self.next.disabled = count < 2
        self.back.disabled = self.category is None

    def current(self) -> discord.Embed:
        if self.category is None:
            return self.home
        pages = self.pages[self.category]
        embed = discord.Embed(title=self.category, description=pages[self.number], color=Colors.PRIMARY)
        embed.set_footer(text=f"Page {self.number + 1}/{len(pages)}")
        return embed

    async def show(self, interaction: discord.Interaction):
        self.refresh()
        await interaction.response.edit_message(embed=self.current(), view=self)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.author_id:
            return True
        await interaction.response.send_message("Run help yourself to use this menu.", ephemeral=True)
        return False

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True
        if self.message:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass

    @discord.ui.select(placeholder="Choose a category")
    async def pick(self, interaction, select):
        self.category, self.number = select.values[0], 0
        await self.show(interaction)

    @discord.ui.button(label="◀", row=1)
    async def previous(self, interaction, button):
        self.number = (self.number - 1) % len(self.pages[self.category])
        await self.show(interaction)

    @discord.ui.button(label="Home", style=discord.ButtonStyle.success, row=1)
    async def back(self, interaction, button):
        self.category = None
        await self.show(interaction)

    @discord.ui.button(label="▶", row=1)
    async def next(self, interaction, button):
        self.number = (self.number + 1) % len(self.pages[self.category])
        await self.show(interaction)


class HelpCog(commands.Cog):
    """Help that is built from the bot's real commands, so it is never out of date."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def usable(self, ctx, command: commands.Command) -> bool:
        if command.hidden:
            return False
        original = ctx.command  # can_run changes this while it checks
        try:
            return await command.can_run(ctx)
        except (commands.CommandError, discord.HTTPException):
            return False
        finally:
            ctx.command = original

    async def visible(self, ctx) -> list:
        """Every command and subcommand this person can actually use."""
        return [c for c in sorted(ctx.bot.walk_commands(), key=lambda c: c.qualified_name)
                if await self.usable(ctx, c)]

    @staticmethod
    def line(prefix: str, command: commands.Command) -> str:
        doc = f" — {command.short_doc[:80]}" if command.short_doc else ""
        return f"`{prefix}{command.qualified_name}`{doc}"

    @staticmethod
    def paginate(lines: list) -> list:
        pages, page = [], ""
        for line in lines:
            if len(page) + len(line) > PAGE_LIMIT or page.count("\n") >= 20:
                pages.append(page)
                page = ""
            page += line + "\n"
        return pages + [page] if page else pages

    def detail(self, prefix: str, command: commands.Command) -> discord.Embed:
        embed = discord.Embed(title=f"{prefix}{command.qualified_name}", color=Colors.PRIMARY,
                              description=command.help or "No description yet.")
        embed.add_field(name="Usage", inline=False,
                        value=f"`{prefix}{command.qualified_name} {command.signature}`"[:1024])
        if command.aliases:
            embed.add_field(name="Also", value=", ".join(command.aliases), inline=False)
        embed.set_footer(text="<required>  [optional]")
        return embed

    @commands.hybrid_command(name="help", aliases=["h", "commands"])
    async def help_command(self, ctx, *, search: Optional[str] = None):
        """Browse commands, or look one up: help ban, help role."""
        await ctx.defer()
        prefix = ctx.clean_prefix if ctx.interaction is None else "/"
        commands_list = await self.visible(ctx)

        if search:
            term = search.strip().lower().removeprefix(prefix)
            command = ctx.bot.get_command(term)
            if command and command in commands_list and not isinstance(command, commands.Group):
                return await ctx.send(embed=self.detail(prefix, command))
            if command and command in commands_list:
                found = [command] + [c for c in commands_list if c.qualified_name.startswith(command.qualified_name + " ")]
            else:
                found = [c for c in commands_list
                         if term in f"{c.qualified_name} {c.short_doc} {CATEGORIES.get(c.cog_name, '')}".lower()]
            if not found:
                return await ctx.send("❌ Nothing matches that, or you don't have permission to use it.",
                                      ephemeral=True)
            pages = self.paginate([self.line(prefix, c) for c in found])
            embed = discord.Embed(title=f"Results for “{search[:100]}”", description=pages[0], color=Colors.PRIMARY)
            if len(pages) > 1:
                embed.set_footer(text="More results exist. Try a narrower search.")
            return await ctx.send(embed=embed)

        groups = {}
        for command in commands_list:
            name = CATEGORIES.get(command.cog_name, command.cog_name or "Other")
            groups.setdefault(name, []).append(command)
        pages = {name: self.paginate([self.line(prefix, c) for c in found]) for name, found in sorted(groups.items())}
        home = discord.Embed(title="🪽 Wings For Myself", color=Colors.PRIMARY, description=(
            f"Showing the **{len(commands_list)}** commands you can use.\n"
            f"Pick a category, or use `{prefix}help <command or word>`.\n\n"
            + "\n".join(f"{name}: {len(found)}" for name, found in sorted(groups.items()))))
        home.set_thumbnail(url=self.bot.user.display_avatar.url)
        view = HelpMenu(ctx.author.id, home, pages)
        view.message = await ctx.send(embed=home, view=view)

    @help_command.autocomplete("search")
    async def help_autocomplete(self, interaction: discord.Interaction, current: str):
        names = sorted(c.qualified_name for c in self.bot.walk_commands() if not c.hidden)
        return [discord.app_commands.Choice(name=n, value=n) for n in names if current.lower() in n][:25]

    @commands.hybrid_command()
    async def ping(self, ctx):
        """Check the bot's latency."""
        await ctx.send(f"🏓 {round(self.bot.latency * 1000)}ms")

    @commands.hybrid_command()
    async def uptime(self, ctx):
        """How long the bot has been running."""
        started = int(getattr(self.bot, "start_time", time.time()))
        await ctx.send(f"⏱️ Online since <t:{started}:f> (<t:{started}:R>)")

    @commands.hybrid_command()
    async def invite(self, ctx):
        """Get a link to add the bot to a server."""
        url = discord.utils.oauth_url(self.bot.user.id, permissions=discord.Permissions(administrator=True))
        await ctx.send(f"✨ [Add me to your server]({url})")


async def setup(bot: commands.Bot):
    await bot.add_cog(HelpCog(bot))
