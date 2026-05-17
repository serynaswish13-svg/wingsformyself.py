import discord
from discord.ext import commands
from discord.ui import Select, View, Modal, TextInput
from systems.database import Database
from datetime import datetime
import asyncio
from typing import Optional, Dict, Any

# Try to import Colors, fallback if not available
try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2d8a4e
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c


class SettingsSelect(Select):
    """Dropdown for settings menu"""
    
    def __init__(self, ctx: commands.Context):
        self.ctx = ctx
        options = [
            discord.SelectOption(label="Prefix", description="Change bot prefix", emoji="🍃"),
            discord.SelectOption(label="Aliases", description="Command shortcuts", emoji="📝"),
            discord.SelectOption(label="Info", description="Server settings", emoji="ℹ️"),
        ]
        super().__init__(placeholder="Select a category...", options=options, custom_id="settings_select")

    async def callback(self, interaction: discord.Interaction):
        if interaction.user != self.ctx.author:
            return await interaction.response.send_message("❌ This menu is not for you.", ephemeral=True)
        
        if self.values[0] == "Prefix":
            await interaction.response.send_modal(PrefixModal(self.ctx))
        elif self.values[0] == "Aliases":
            embed = discord.Embed(
                title="📝 Alias Commands",
                description="```\n,,settings aliases add <command> <alias>  - Add an alias\n,,settings aliases remove <alias>       - Remove an alias\n,,settings aliases list                 - List all aliases\n```",
                color=Colors.PRIMARY
            )
            embed.add_field(name="Example", value="```\n,,settings aliases add ban b\n,,settings aliases list\n```", inline=False)
            await interaction.response.send_message(embed=embed, ephemeral=True)
        else:
            # Call settings info
            await self.ctx.invoke(self.ctx.bot.get_command("settings info"))


class PrefixModal(Modal, title="Change Server Prefix"):
    """Modal for changing bot prefix"""
    
    prefix = TextInput(
        label="New Prefix",
        placeholder="Enter new prefix (max 5 characters)",
        required=True,
        max_length=5,
        default=",,"
    )
    
    def __init__(self, ctx: commands.Context):
        super().__init__()
        self.ctx = ctx
    
    async def on_submit(self, interaction: discord.Interaction):
        new_prefix = self.prefix.value.strip()
        
        if not new_prefix:
            return await interaction.response.send_message("❌ Prefix cannot be empty.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO guild_config (guild_id, prefix) VALUES (?, ?)",
                (self.ctx.guild.id, new_prefix)
            )
            
            # Clear prefix cache in bot
            if hasattr(self.ctx.bot, '_prefix_cache'):
                self.ctx.bot._prefix_cache.pop(self.ctx.guild.id, None)
            
            embed = discord.Embed(
                title="✅ Prefix Changed",
                description=f"New prefix: `{new_prefix}`\nExample: `{new_prefix}help`",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            
        except Exception as e:
            await interaction.response.send_message(f"❌ Error changing prefix: {e}", ephemeral=True)
        finally:
            await db.close()


class Settings(commands.Cog):
    """Server settings management with prefix and alias system"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._alias_cache: Dict[int, Dict[str, str]] = {}
        self._cache_time: Dict[int, float] = {}
        self._cache_ttl = 60  # 60 seconds cache

    async def cog_load(self):
        """Load alias cache when cog loads"""
        await self._load_alias_cache()
        print("✅ Settings cog loaded")

    async def _load_alias_cache(self, guild_id: Optional[int] = None):
        """Load aliases into cache for faster lookups"""
        db = Database()
        try:
            if guild_id:
                rows = await db.fetchall(
                    "SELECT alias, command_name FROM command_aliases WHERE guild_id = ?",
                    (guild_id,)
                )
                self._alias_cache[guild_id] = {row['alias']: row['command_name'] for row in rows}
                self._cache_time[guild_id] = datetime.utcnow().timestamp()
            else:
                rows = await db.fetchall("SELECT guild_id, alias, command_name FROM command_aliases")
                self._alias_cache.clear()
                for row in rows:
                    gid = row['guild_id']
                    if gid not in self._alias_cache:
                        self._alias_cache[gid] = {}
                    self._alias_cache[gid][row['alias']] = row['command_name']
                    self._cache_time[gid] = datetime.utcnow().timestamp()
        finally:
            await db.close()

    async def _get_alias(self, guild_id: int, alias: str) -> Optional[str]:
        """Get command name from alias using cache"""
        # Check if cache needs refresh
        if guild_id in self._cache_time:
            if datetime.utcnow().timestamp() - self._cache_time[guild_id] > self._cache_ttl:
                await self._load_alias_cache(guild_id)
        
        if guild_id in self._alias_cache:
            return self._alias_cache[guild_id].get(alias)
        return None

    async def _invalidate_cache(self, guild_id: int):
        """Invalidate cache for a guild"""
        self._alias_cache.pop(guild_id, None)
        self._cache_time.pop(guild_id, None)

    # ========== ALIAS MESSAGE HANDLER ==========
    
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        """Handle command aliases - transforms alias into real command"""
        if message.author.bot or not message.guild:
            return
        
        # Get prefix
        db = Database()
        try:
            cfg = await db.fetchone(
                "SELECT prefix FROM guild_config WHERE guild_id = ?",
                (message.guild.id,)
            )
            prefix = cfg['prefix'] if cfg else ",,"
        finally:
            await db.close()
        
        # Check if message starts with prefix
        if not message.content.startswith(prefix):
            return
        
        # Extract command name
        content = message.content[len(prefix):].strip()
        if not content:
            return
        
        parts = content.split()
        cmd_name = parts[0].lower()
        
        # Check if it's an alias
        real_cmd = await self._get_alias(message.guild.id, cmd_name)
        
        if real_cmd:
            # Transform the message to use real command name
            new_content = f"{prefix}{real_cmd} {' '.join(parts[1:])}"
            message.content = new_content
            
            # Process the transformed command
            await self.bot.process_commands(message)

    # ========== COMMAND GROUP ==========
    
    @commands.group(name="settings", aliases=["config", "set"], invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def settings(self, ctx: commands.Context):
        """Server settings - ,,settings prefix, ,,settings aliases, ,,settings info"""
        embed = discord.Embed(
            title="⚙️ Server Settings",
            description="```\n,,settings prefix <new>     - Change bot prefix\n,,settings prefix reset    - Reset to default (,,)\n,,settings aliases         - Manage command aliases\n,,settings info            - View current settings\n,,settings menu            - Open interactive menu\n```",
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        embed.set_footer(text=f"Current prefix: {await self._get_prefix(ctx.guild.id)}")
        await ctx.send(embed=embed, ephemeral=True)

    async def _get_prefix(self, guild_id: int) -> str:
        """Get guild prefix from database"""
        db = Database()
        try:
            cfg = await db.fetchone(
                "SELECT prefix FROM guild_config WHERE guild_id = ?",
                (guild_id,)
            )
            return cfg['prefix'] if cfg else ",,"
        finally:
            await db.close()

    # ========== PREFIX COMMANDS ==========
    
    @settings.group(name="prefix", invoke_without_command=True)
    async def settings_prefix(self, ctx: commands.Context, new: str = None):
        """Change bot prefix - ,,settings prefix !"""
        if not new:
            current = await self._get_prefix(ctx.guild.id)
            return await ctx.send(f"📋 Current prefix: `{current}`\nUse `,,settings prefix <new>` to change it.", ephemeral=True)
        
        if len(new) > 5:
            return await ctx.send("❌ Prefix must be 5 characters or less.", ephemeral=True)
        
        if not new.strip():
            return await ctx.send("❌ Prefix cannot be empty.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO guild_config (guild_id, prefix) VALUES (?, ?)",
                (ctx.guild.id, new)
            )
            
            # Clear prefix cache in bot
            if hasattr(ctx.bot, '_prefix_cache'):
                ctx.bot._prefix_cache.pop(ctx.guild.id, None)
            
            embed = discord.Embed(
                title="✅ Prefix Changed",
                description=f"New prefix: `{new}`\nExample: `{new}help`",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        except Exception as e:
            await ctx.send(f"❌ Error changing prefix: {e}", ephemeral=True)
        finally:
            await db.close()

    @settings_prefix.command(name="reset")
    async def settings_prefix_reset(self, ctx: commands.Context):
        """Reset prefix to default (,,)"""
        db = Database()
        try:
            await db.execute(
                "UPDATE guild_config SET prefix = ',,' WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            # Clear prefix cache in bot
            if hasattr(ctx.bot, '_prefix_cache'):
                ctx.bot._prefix_cache.pop(ctx.guild.id, None)
            
            await ctx.send("✅ Prefix reset to `,,`", ephemeral=True)
            
        except Exception as e:
            await ctx.send(f"❌ Error resetting prefix: {e}", ephemeral=True)
        finally:
            await db.close()

    # ========== ALIAS COMMANDS ==========
    
    @settings.group(name="aliases", invoke_without_command=True)
    async def settings_aliases(self, ctx: commands.Context):
        """Manage command aliases"""
        embed = discord.Embed(
            title="📝 Alias Management",
            description="```\n,,settings aliases add <command> <alias>  - Add an alias\n,,settings aliases remove <alias>       - Remove an alias\n,,settings aliases list                 - List all aliases\n```",
            color=Colors.PRIMARY
        )
        embed.add_field(
            name="What are aliases?",
            value="Aliases let you create shortcuts for commands.\nExample: `,,settings aliases add ban b` lets you use `,,b @user` instead of `,,ban @user`",
            inline=False
        )
        await ctx.send(embed=embed, ephemeral=True)

    @settings_aliases.command(name="add")
    async def alias_add(self, ctx: commands.Context, command: str, alias: str):
        """Add an alias - ,,settings aliases add ban b"""
        # Validate command exists
        cmd = self.bot.get_command(command.lower())
        if not cmd:
            return await ctx.send(f"❌ Command `{command}` not found.", ephemeral=True)
        
        # Validate alias length
        if len(alias) > 20:
            return await ctx.send("❌ Alias must be 20 characters or less.", ephemeral=True)
        
        # Check if alias is already a command
        existing_cmd = self.bot.get_command(alias.lower())
        if existing_cmd:
            return await ctx.send(f"❌ `{alias}` is already a built-in command.", ephemeral=True)
        
        # Check if alias already exists for this guild
        existing = await self._get_alias(ctx.guild.id, alias.lower())
        if existing:
            return await ctx.send(f"❌ Alias `{alias}` already exists for command `{existing}`.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR IGNORE INTO command_aliases (guild_id, command_name, alias) VALUES (?, ?, ?)",
                (ctx.guild.id, command.lower(), alias.lower())
            )
            await self._invalidate_cache(ctx.guild.id)
            
            embed = discord.Embed(
                title="✅ Alias Added",
                description=f"`{alias}` → `{command}`",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            embed.set_footer(text=f"Added by {ctx.author}")
            await ctx.send(embed=embed, ephemeral=True)
            
        except Exception as e:
            await ctx.send(f"❌ Error adding alias: {e}", ephemeral=True)
        finally:
            await db.close()

    @settings_aliases.command(name="remove")
    async def alias_remove(self, ctx: commands.Context, alias: str):
        """Remove an alias - ,,settings aliases remove b"""
        # Check if alias exists
        existing = await self._get_alias(ctx.guild.id, alias.lower())
        if not existing:
            return await ctx.send(f"❌ Alias `{alias}` not found.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "DELETE FROM command_aliases WHERE guild_id = ? AND alias = ?",
                (ctx.guild.id, alias.lower())
            )
            await self._invalidate_cache(ctx.guild.id)
            
            embed = discord.Embed(
                title="✅ Alias Removed",
                description=f"Removed alias `{alias}` (was → `{existing}`)",
                color=Colors.WARNING,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        except Exception as e:
            await ctx.send(f"❌ Error removing alias: {e}", ephemeral=True)
        finally:
            await db.close()

    @settings_aliases.command(name="list")
    async def alias_list(self, ctx: commands.Context):
        """List all aliases"""
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT command_name, alias FROM command_aliases WHERE guild_id = ? ORDER BY alias",
                (ctx.guild.id,)
            )
            
            if not rows:
                embed = discord.Embed(
                    title="📝 Aliases",
                    description="No aliases configured for this server.\nUse `,,settings aliases add <command> <alias>` to add one.",
                    color=Colors.PRIMARY
                )
                return await ctx.send(embed=embed, ephemeral=True)
            
            embed = discord.Embed(
                title="📝 Aliases",
                description=f"Total: **{len(rows)}** aliases",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            
            alias_text = "\n".join([f"`{row['alias']}` → `{row['command_name']}`" for row in rows])
            embed.add_field(name="Alias List", value=f"```\n{alias_text}\n```", inline=False)
            
            embed.set_footer(text="Use ,,settings aliases remove <alias> to delete")
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    # ========== INFO COMMAND ==========
    
    @settings.command(name="info")
    async def settings_info(self, ctx: commands.Context):
        """View current server settings"""
        db = Database()
        
        try:
            # Get prefix
            cfg = await db.fetchone(
                "SELECT prefix FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            prefix = cfg['prefix'] if cfg else ",,"
            
            # Get alias count
            alias_count = await db.fetchone(
                "SELECT COUNT(*) as count FROM command_aliases WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            alias_count_val = alias_count['count'] if alias_count else 0
            
            # Get welcome/goodbye settings
            welcome_cfg = await db.fetchone(
                "SELECT welcome_channel, goodbye_channel FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
        finally:
            await db.close()
        
        welcome_ch = ctx.guild.get_channel(welcome_cfg['welcome_channel']) if welcome_cfg and welcome_cfg.get('welcome_channel') else None
        goodbye_ch = ctx.guild.get_channel(welcome_cfg['goodbye_channel']) if welcome_cfg and welcome_cfg.get('goodbye_channel') else None
        
        embed = discord.Embed(
            title=f"⚙️ Settings for {ctx.guild.name}",
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        embed.set_thumbnail(url=ctx.guild.icon.url if ctx.guild.icon else None)
        
        embed.add_field(name="🍃 Prefix", value=f"```\n{prefix}\n```", inline=True)
        embed.add_field(name="📝 Aliases", value=f"```\n{alias_count_val}\n```", inline=True)
        embed.add_field(name="📋 Commands", value=f"```\n{len(self.bot.commands)}\n```", inline=True)
        
        embed.add_field(name="👋 Welcome Channel", value=f"```\n{welcome_ch.mention if welcome_ch else 'Not set'}\n```", inline=True)
        embed.add_field(name="👋 Goodbye Channel", value=f"```\n{goodbye_ch.mention if goodbye_ch else 'Not set'}\n```", inline=True)
        
        embed.set_footer(text=f"Server ID: {ctx.guild.id}")
        await ctx.send(embed=embed, ephemeral=True)

    # ========== INTERACTIVE MENU ==========
    
    @settings.command(name="menu")
    @commands.has_permissions(manage_guild=True)
    async def settings_menu(self, ctx: commands.Context):
        """Open interactive settings menu"""
        embed = discord.Embed(
            title="⚙️ Interactive Settings Menu",
            description="Select an option from the dropdown below:",
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Available Options", value="• **Prefix** - Change bot prefix\n• **Aliases** - Manage command shortcuts\n• **Info** - View current settings", inline=False)
        
        view = View(timeout=120)
        view.add_item(SettingsSelect(ctx))
        
        await ctx.send(embed=embed, view=view, ephemeral=True)

    # ========== RESET COMMAND ==========
    
    @settings.command(name="reset")
    @commands.has_permissions(administrator=True)
    async def settings_reset(self, ctx: commands.Context):
        """Reset all settings for this server (requires confirmation)"""
        
        # Confirm with user
        confirm_msg = await ctx.send(
            "⚠️ **WARNING:** This will reset all server settings including:\n"
            "• Prefix (reset to `,,`)\n"
            "• All command aliases\n"
            "• Welcome/Goodbye settings\n\n"
            "Reply with `yes` within 15 seconds to confirm.",
            ephemeral=True
        )
        
        def check(m):
            return m.author == ctx.author and m.content.lower() == 'yes' and m.channel == ctx.channel
        
        try:
            await self.bot.wait_for('message', timeout=15.0, check=check)
        except asyncio.TimeoutError:
            await ctx.send("❌ Reset cancelled.", ephemeral=True)
            return
        
        db = Database()
        try:
            # Reset prefix
            await db.execute(
                "UPDATE guild_config SET prefix = ',,' WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            # Delete all aliases
            await db.execute(
                "DELETE FROM command_aliases WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            # Clear welcome/goodbye channels
            await db.execute(
                "UPDATE guild_config SET welcome_channel = NULL, goodbye_channel = NULL WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            # Clear caches
            if hasattr(ctx.bot, '_prefix_cache'):
                ctx.bot._prefix_cache.pop(ctx.guild.id, None)
            await self._invalidate_cache(ctx.guild.id)
            
            embed = discord.Embed(
                title="✅ Settings Reset",
                description="All server settings have been reset to defaults:\n• Prefix: `,,`\n• All aliases removed\n• Welcome/Goodbye channels cleared",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        except Exception as e:
            await ctx.send(f"❌ Error resetting settings: {e}", ephemeral=True)
        finally:
            await db.close()


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    await bot.add_cog(Settings(bot))
    print("✅ Settings cog loaded")