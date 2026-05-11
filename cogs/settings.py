import discord
from discord.ext import commands
from discord.ui import Select, View, Modal, TextInput
from systems.database import Database
from config import Colors
from datetime import datetime

class SettingsSelect(Select):
    def __init__(self, ctx):
        self.ctx = ctx
        options = [
            discord.SelectOption(label="Prefix", description="Change command prefix", emoji="🍃"),
            discord.SelectOption(label="Aliases", description="Command shortcuts", emoji="📝"),
            discord.SelectOption(label="View All", description="Show all settings", emoji="📋"),
        ]
        super().__init__(placeholder="Select a category...", options=options)

    async def callback(self, interaction):
        if interaction.user != self.ctx.author:
            return await interaction.response.send_message("Not your menu.", ephemeral=True)
        
        if self.values[0] == "Prefix":
            await interaction.response.send_modal(PrefixModal(self.ctx))
        elif self.values[0] == "Aliases":
            embed = discord.Embed(
                title="🍃 Aliases",
                description="```\n,,alias add <command> <alias>\n,,alias remove <alias>\n,,alias list\n```",
                color=0x2d8a4e
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
        else:
            await self.ctx.invoke(self.ctx.bot.get_command("viewsettings"))

class PrefixModal(Modal, title="Change Prefix"):
    prefix = TextInput(label="New prefix", placeholder=",,", required=True, max_length=5)
    
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
    
    async def on_submit(self, interaction):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_config (guild_id, prefix) VALUES (?,?)",
            (self.ctx.guild.id, self.prefix.value)
        )
        await db.close()
        await interaction.response.send_message(f"🍃 Prefix changed to `{self.prefix.value}`", ephemeral=True)


class Settings(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="set", aliases=["settings", "config"])
    @commands.has_permissions(manage_guild=True)
    async def set_cmd(self, ctx):
        """Open settings menu"""
        embed = discord.Embed(
            title="🍃 Server Settings",
            description="Select an option from the dropdown:",
            color=0x2d8a4e
        )
        view = View(timeout=120)
        view.add_item(SettingsSelect(ctx))
        await ctx.send(embed=embed, view=view, ephemeral=True)

    @commands.hybrid_command(name="prefix")
    @commands.has_permissions(manage_guild=True)
    async def prefix_cmd(self, ctx, new: str):
        """Change bot prefix - ,,prefix !"""
        if len(new) > 5:
            return await ctx.send("```\nPrefix must be 5 characters or less.\n```", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_config (guild_id, prefix) VALUES (?,?)",
            (ctx.guild.id, new)
        )
        await db.close()
        await ctx.send(f"🍃 Prefix changed to `{new}`", ephemeral=True)

    # ========== ALIAS SYSTEM (FIXED) ==========
    @commands.hybrid_group(name="alias", aliases=["aliases"])
    @commands.has_permissions(manage_guild=True)
    async def alias(self, ctx):
        """Manage command aliases"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="🍃 Alias System",
                description="```\n,,alias add <command> <alias>\n,,alias remove <alias>\n,,alias list\n```",
                color=0x2d8a4e
            )
            await ctx.send(embed=embed, ephemeral=True)

    @alias.command(name="add")
    async def al_add(self, ctx, command: str, alias: str):
        """Add an alias for a command - ,,alias add ban b"""
        # Check if command exists
        cmd = self.bot.get_command(command.lower())
        if not cmd:
            return await ctx.send(f"```\nCommand '{command}' not found.\n```", ephemeral=True)
        
        # Check alias length
        if len(alias) > 20:
            return await ctx.send("```\nAlias must be 20 characters or less.\n```", ephemeral=True)
        
        # Check if alias conflicts with existing command
        existing_cmd = self.bot.get_command(alias.lower())
        if existing_cmd:
            return await ctx.send(f"```\n'{alias}' is already a command.\n```", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR IGNORE INTO command_aliases (guild_id, command_name, alias) VALUES (?,?,?)",
            (ctx.guild.id, command.lower(), alias.lower())
        )
        await db.close()
        await ctx.send(f"🍃 Alias `{alias}` → `{command}`", ephemeral=True)

    @alias.command(name="remove")
    async def al_remove(self, ctx, alias: str):
        """Remove an alias - ,,alias remove b"""
        db = Database()
        await db.execute(
            "DELETE FROM command_aliases WHERE guild_id=? AND alias=?",
            (ctx.guild.id, alias.lower())
        )
        await db.close()
        await ctx.send(f"Removed alias `{alias}`", ephemeral=True)

    @alias.command(name="list")
    async def al_list(self, ctx):
        """List all aliases in this server"""
        db = Database()
        rows = await db.fetchall(
            "SELECT command_name, alias FROM command_aliases WHERE guild_id=? ORDER BY alias",
            (ctx.guild.id,)
        )
        await db.close()
        
        if not rows:
            return await ctx.send("```\nNo aliases configured.\n```", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Command Aliases", color=0x2d8a4e)
        alias_list = []
        for row in rows:
            alias_list.append(f"`{row['alias']}` → `{row['command_name']}`")
        
        embed.description = "```\n" + "\n".join(alias_list) + "\n```"
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="viewsettings", aliases=["vs", "settingsview"])
    async def viewsettings(self, ctx):
        """View current server settings"""
        db = Database()
        
        # Get prefix
        cfg = await db.fetch("SELECT prefix FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        prefix = cfg['prefix'] if cfg else ",,"
        
        # Get alias count
        alias_count = await db.fetch(
            "SELECT COUNT(*) FROM command_aliases WHERE guild_id=?",
            (ctx.guild.id,)
        )
        
        # Get welcome/leave config
        welcome_cfg = await db.fetch("SELECT welcome_channel, goodbye_channel FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        
        await db.close()
        
        embed = discord.Embed(
            title="🍃 Server Settings",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Prefix", value=f"```\n{prefix}\n```", inline=True)
        embed.add_field(name="Aliases", value=f"```\n{alias_count[0] or 0}\n```", inline=True)
        
        welcome_ch = ctx.guild.get_channel(welcome_cfg['welcome_channel']) if welcome_cfg and welcome_cfg['welcome_channel'] else None
        goodbye_ch = ctx.guild.get_channel(welcome_cfg['goodbye_channel']) if welcome_cfg and welcome_cfg['goodbye_channel'] else None
        
        embed.add_field(name="Welcome Channel", value=f"```\n{welcome_ch.mention if welcome_ch else 'Not set'}\n```", inline=True)
        embed.add_field(name="Goodbye Channel", value=f"```\n{goodbye_ch.mention if goodbye_ch else 'Not set'}\n```", inline=True)
        embed.add_field(name="Total Commands", value=f"```\n{len(self.bot.commands)}\n```", inline=True)
        
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="resetprefix")
    @commands.has_permissions(administrator=True)
    async def reset_prefix(self, ctx):
        """Reset prefix to default (,,)"""
        db = Database()
        await db.execute(
            "UPDATE guild_config SET prefix=',,' WHERE guild_id=?",
            (ctx.guild.id,)
        )
        await db.close()
        await ctx.send("🍃 Prefix reset to `,,`", ephemeral=True)

    # ========== FIXED ALIAS MESSAGE HANDLER ==========
    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        
        # Get prefix
        db = Database()
        cfg = await db.fetch("SELECT prefix FROM guild_config WHERE guild_id=?", (message.guild.id,))
        prefix = cfg['prefix'] if cfg else ",,"
        await db.close()
        
        # Check if message starts with prefix
        if not message.content.startswith(prefix):
            return
        
        # Extract command
        content = message.content[len(prefix):].strip()
        if not content:
            return
        
        # Split into command and args
        parts = content.split()
        cmd_name = parts[0].lower()
        
        # Check if it's an alias
        db = Database()
        alias_data = await db.fetch(
            "SELECT command_name FROM command_aliases WHERE guild_id=? AND alias=?",
            (message.guild.id, cmd_name)
        )
        await db.close()
        
        if alias_data:
            # Replace alias with real command name
            new_content = f"{prefix}{alias_data['command_name']} {' '.join(parts[1:])}"
            
            # Create a new message object with modified content
            # This is the key fix - we need to properly handle the message
            message.content = new_content
            
            # Process the command
            await self.bot.process_commands(message)
            return
        
        # Process normal command
        await self.bot.process_commands(message)


async def setup(bot):
    await bot.add_cog(Settings(bot))