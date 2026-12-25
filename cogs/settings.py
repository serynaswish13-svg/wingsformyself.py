import asyncio

import discord
from discord.ext import commands

from config import Colors

DEFAULT_PREFIX = ",,"


class Settings(commands.Cog):
    """Prefix and command aliases."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        if not ctx.author.guild_permissions.manage_guild:
            raise commands.MissingPermissions(["manage_guild"])
        return True

    async def set_prefix(self, guild_id: int, prefix: str):
        # Only the prefix column changes; the rest of the server's settings stay
        await self.bot.db.execute(
            "INSERT INTO guild_config (guild_id, prefix) VALUES (?, ?) "
            "ON CONFLICT(guild_id) DO UPDATE SET prefix = excluded.prefix", (guild_id, prefix))
        self.bot._prefix_cache.pop(guild_id, None)

    async def aliases(self, guild_id: int) -> list:
        return await self.bot.db.fetchall(
            "SELECT alias, command_name FROM command_aliases WHERE guild_id = ? ORDER BY alias", (guild_id,))

    @commands.group(name="settings", aliases=["config", "set"], invoke_without_command=True)
    async def settings(self, ctx):
        """Server settings."""
        p = ctx.clean_prefix
        lines = ("prefix <new>", "prefix reset", "aliases add <command> <alias>", "aliases remove <alias>",
                 "aliases list", "info", "reset")
        await ctx.send(embed=discord.Embed(
            title="⚙️ Settings", color=Colors.PRIMARY,
            description="\n".join(f"`{p}settings {line}`" for line in lines)))

    # ========== PREFIX ==========
    @settings.group(name="prefix", invoke_without_command=True)
    async def settings_prefix(self, ctx, new: str = None):
        """Show or change the prefix."""
        if new is None:
            return await ctx.send(f"Current prefix: `{await self.bot.get_prefix(ctx.message)}`")
        if not 1 <= len(new) <= 5 or any(c.isspace() for c in new) or "`" in new:
            return await ctx.send("❌ Use 1 to 5 characters, with no spaces or backticks.")
        await self.set_prefix(ctx.guild.id, new)
        await ctx.send(f"✅ Prefix is now `{new}`. Try `{new}help`.")

    @settings_prefix.command(name="reset")
    async def settings_prefix_reset(self, ctx):
        await self.set_prefix(ctx.guild.id, DEFAULT_PREFIX)
        await ctx.send(f"✅ Prefix reset to `{DEFAULT_PREFIX}`")

    # ========== ALIASES ==========
    @settings.group(name="aliases", invoke_without_command=True)
    async def settings_aliases(self, ctx):
        """Shortcuts for commands."""
        p = ctx.clean_prefix
        await ctx.send(f"Make shortcuts: `{p}settings aliases add ban b` lets you type `{p}b @user`.\n"
                       f"Also `{p}settings aliases remove <alias>` and `{p}settings aliases list`.")

    @settings_aliases.command(name="add")
    async def alias_add(self, ctx, command: str, alias: str):
        """For a subcommand, use quotes: aliases add "log history" lh"""
        target = self.bot.get_command(command.lower())
        alias = alias.lower()
        if not target:
            return await ctx.send("❌ I don't have that command.")
        if not 1 <= len(alias) <= 20 or "`" in alias or any(c.isspace() for c in alias):
            return await ctx.send("❌ Aliases are 1 to 20 characters with no spaces.")
        if self.bot.get_command(alias):
            return await ctx.send("❌ That's already a command.")
        if len(await self.aliases(ctx.guild.id)) >= 50:
            return await ctx.send("❌ This server already has 50 aliases.")
        added = await self.bot.db.execute(
            "INSERT OR IGNORE INTO command_aliases (guild_id, command_name, alias) VALUES (?, ?, ?)",
            (ctx.guild.id, target.qualified_name, alias))
        if not added.rowcount:
            return await ctx.send("❌ That alias is already in use.")
        await ctx.send(f"✅ `{alias}` now runs `{target.qualified_name}`")

    @settings_aliases.command(name="remove")
    async def alias_remove(self, ctx, alias: str):
        removed = await self.bot.db.execute(
            "DELETE FROM command_aliases WHERE guild_id = ? AND alias = ?", (ctx.guild.id, alias.lower()))
        await ctx.send("✅ Removed." if removed.rowcount else "❌ No alias with that name.")

    @settings_aliases.command(name="list")
    async def alias_list(self, ctx):
        rows = await self.aliases(ctx.guild.id)
        text = "\n".join(f"`{r['alias']}` → `{r['command_name']}`" for r in rows)
        await ctx.send(embed=discord.Embed(
            title="📝 Aliases", description=(text or "None yet.")[:4096], color=Colors.PRIMARY))

    # ========== INFO AND RESET ==========
    @settings.command(name="info")
    async def settings_info(self, ctx):
        row = await self.bot.db.fetchone("SELECT * FROM guild_config WHERE guild_id = ?", (ctx.guild.id,)) or {}
        embed = discord.Embed(title=f"⚙️ {ctx.guild.name}", color=Colors.PRIMARY)
        embed.add_field(name="Prefix", value=f"`{row.get('prefix') or DEFAULT_PREFIX}`")
        embed.add_field(name="Aliases", value=str(len(await self.aliases(ctx.guild.id))))
        for label, column in (("Modlog", "modlog_channel"), ("Welcome", "welcome_channel"),
                              ("Goodbye", "goodbye_channel"), ("Jail", "jail_channel_id")):
            channel = ctx.guild.get_channel(row.get(column) or 0)
            embed.add_field(name=label, value=channel.mention if channel else "Not set")
        await ctx.send(embed=embed)

    @settings.command(name="reset")
    @commands.has_permissions(administrator=True)
    async def settings_reset(self, ctx):
        """Reset the prefix, aliases and welcome/goodbye channels."""
        await ctx.send("⚠️ This resets the prefix, aliases and welcome/goodbye channels. "
                       "Reply `yes` within 15 seconds to confirm.")

        def confirmed(m):
            return m.author == ctx.author and m.channel == ctx.channel and m.content.lower() == "yes"

        try:
            await self.bot.wait_for("message", timeout=15, check=confirmed)
        except asyncio.TimeoutError:
            return await ctx.send("Cancelled.")
        await self.set_prefix(ctx.guild.id, DEFAULT_PREFIX)
        await self.bot.db.execute("DELETE FROM command_aliases WHERE guild_id = ?", (ctx.guild.id,))
        await self.bot.db.execute(
            "UPDATE guild_config SET welcome_channel = NULL, goodbye_channel = NULL WHERE guild_id = ?",
            (ctx.guild.id,))
        await ctx.send("✅ Settings reset.")


async def setup(bot: commands.Bot):
    await bot.add_cog(Settings(bot))
