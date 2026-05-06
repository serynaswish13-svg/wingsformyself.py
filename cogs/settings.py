import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from config import Colors

class Settings(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="settings", description="Configure bot settings")
    @commands.has_permissions(manage_guild=True)
    async def settings(self, ctx: commands.Context):
        if ctx.invoked_subcommand is None:
            embed = EmbedBuilder.info("Settings",
                "`,,settings prefix <new_prefix>` — Change bot prefix\n"
                "`,,settings alias add <command> <alias>` — Add command alias\n"
                "`,,settings alias remove <alias>` — Remove alias\n"
                "`,,settings alias list` — List all aliases\n"
                "`,,settings view` — View current settings")
            await ctx.send(embed=embed, ephemeral=True)

    @settings.command(name="prefix", description="Change the bot prefix for this server")
    async def settings_prefix(self, ctx: commands.Context, new_prefix: str):
        if len(new_prefix) > 5:
            await ctx.send(embed=EmbedBuilder.error("Too Long", "Prefix must be 5 characters or less."), ephemeral=True)
            return
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_config (guild_id, prefix) VALUES (?, ?)",
            (ctx.guild.id, new_prefix)
        )
        await db.close()
        
        await ctx.send(embed=EmbedBuilder.success("Prefix Updated", f"Prefix changed to `{new_prefix}`"))

    @settings.group(name="alias", description="Manage command aliases")
    async def settings_alias(self, ctx: commands.Context):
        if ctx.invoked_subcommand is None:
            await ctx.send(embed=EmbedBuilder.error("Usage", "`,,settings alias add/remove/list`"), ephemeral=True)

    @settings_alias.command(name="add", description="Add a command alias")
    async def settings_alias_add(self, ctx: commands.Context, command_name: str, alias: str):
        # Check if command exists
        if not self.bot.get_command(command_name):
            await ctx.send(embed=EmbedBuilder.error("Invalid Command", f"`{command_name}` doesn't exist."), ephemeral=True)
            return
        
        db = Database()
        # Check if alias already exists
        existing = await db.fetch(
            "SELECT * FROM command_aliases WHERE guild_id = ? AND alias = ?",
            (ctx.guild.id, alias.lower())
        )
        if existing:
            await db.close()
            await ctx.send(embed=EmbedBuilder.error("Exists", f"Alias `{alias}` already in use."), ephemeral=True)
            return
        
        await db.execute(
            "INSERT INTO command_aliases (guild_id, command_name, alias) VALUES (?, ?, ?)",
            (ctx.guild.id, command_name.lower(), alias.lower())
        )
        await db.close()
        
        await ctx.send(embed=EmbedBuilder.success("Alias Added", f"`{alias}` → `{command_name}`"))

    @settings_alias.command(name="remove", description="Remove a command alias")
    async def settings_alias_remove(self, ctx: commands.Context, alias: str):
        db = Database()
        existing = await db.fetch(
            "SELECT command_name FROM command_aliases WHERE guild_id = ? AND alias = ?",
            (ctx.guild.id, alias.lower())
        )
        if not existing:
            await db.close()
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No alias `{alias}`."), ephemeral=True)
            return
        
        await db.execute(
            "DELETE FROM command_aliases WHERE guild_id = ? AND alias = ?",
            (ctx.guild.id, alias.lower())
        )
        await db.close()
        
        await ctx.send(embed=EmbedBuilder.success("Alias Removed", f"`{alias}` deleted."))

    @settings_alias.command(name="list", description="List all command aliases")
    async def settings_alias_list(self, ctx: commands.Context):
        db = Database()
        aliases = await db.fetchall(
            "SELECT command_name, alias FROM command_aliases WHERE guild_id = ?",
            (ctx.guild.id,)
        )
        await db.close()
        
        if not aliases:
            await ctx.send(embed=EmbedBuilder.info("No Aliases", "No command aliases set."), ephemeral=True)
            return
        
        embed = discord.Embed(title="🔗 Command Aliases", color=Colors.PRIMARY)
        alias_text = ""
        for cmd, alias in aliases:
            alias_text += f"`{alias}` → `{cmd}`\n"
        
        embed.description = alias_text
        await ctx.send(embed=embed, ephemeral=True)

    @settings.command(name="view", description="View current server settings")
    async def settings_view(self, ctx: commands.Context):
        db = Database()
        config = await db.fetch("SELECT * FROM guild_config WHERE guild_id = ?", (ctx.guild.id,))
        
        alias_count = await db.fetch(
            "SELECT COUNT(*) FROM command_aliases WHERE guild_id = ?",
            (ctx.guild.id,)
        )
        await db.close()
        
        prefix = config[1] if config else ",,"
        modlog = f"<#{config[2]}>" if config and config[2] else "Not set"
        jail_role = f"<@&{config[3]}>" if config and config[3] else "Not set"
        welcome = f"<#{config[5]}>" if config and config[5] else "Not set"
        
        embed = discord.Embed(title="⚙️ Server Settings", color=Colors.PRIMARY)
        embed.add_field(name="Prefix", value=prefix, inline=True)
        embed.add_field(name="Modlog Channel", value=modlog, inline=True)
        embed.add_field(name="Jail Role", value=jail_role, inline=True)
        embed.add_field(name="Welcome Channel", value=welcome, inline=True)
        embed.add_field(name="Aliases", value=str(alias_count[0] if alias_count else 0), inline=True)
        
        await ctx.send(embed=embed, ephemeral=True)

    # Listen for aliases
    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        
        # Get prefix
        db = Database()
        config = await db.fetch("SELECT prefix FROM guild_config WHERE guild_id = ?", (message.guild.id,))
        prefix = config[0] if config else ",,"
        
        if not message.content.startswith(prefix):
            await db.close()
            return
        
        # Extract the command name
        content = message.content[len(prefix):].strip()
        if not content:
            await db.close()
            return
        
        cmd_name = content.split()[0].lower()
        
        # Check if it's an alias
        alias = await db.fetch(
            "SELECT command_name FROM command_aliases WHERE guild_id = ? AND alias = ?",
            (message.guild.id, cmd_name)
        )
        await db.close()
        
        if alias:
            # Replace alias with real command
            real_cmd = alias[0]
            new_content = f"{prefix}{real_cmd} {content[len(cmd_name):].strip()}"
            message.content = new_content
            await self.bot.process_commands(message)

async def setup(bot):
    await bot.add_cog(Settings(bot))