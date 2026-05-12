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
            discord.SelectOption(label="Prefix", description="Change bot prefix", emoji="🍃"),
            discord.SelectOption(label="Aliases", description="Command shortcuts", emoji="📝"),
            discord.SelectOption(label="Info", description="Server settings", emoji="ℹ️"),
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
            await self.ctx.invoke(self.ctx.bot.get_command("settings"))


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

    @commands.group(name="settings", aliases=["config", "set"], invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def settings(self, ctx):
        """Server settings - ,,settings prefix, ,,settings aliases, ,,settings info"""
        embed = discord.Embed(
            title="🍃 Settings",
            description="```\n,,settings prefix <new>     - Change bot prefix\n,,settings prefix reset    - Reset to default\n,,settings aliases         - Manage command aliases\n,,settings info            - View current settings\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @settings.group(name="prefix", invoke_without_command=True)
    async def settings_prefix(self, ctx, new: str = None):
        """Change bot prefix - ,,settings prefix !"""
        if not new:
            return await ctx.send("```\nUsage: ,,settings prefix <new_prefix>\n```", ephemeral=True)
        
        if len(new) > 5:
            return await ctx.send("```\nPrefix must be 5 characters or less.\n```", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_config (guild_id, prefix) VALUES (?,?)",
            (ctx.guild.id, new)
        )
        await db.close()
        await ctx.send(f"🍃 Prefix changed to `{new}`", ephemeral=True)

    @settings_prefix.command(name="reset")
    async def settings_prefix_reset(self, ctx):
        """Reset prefix to default (,,)"""
        db = Database()
        await db.execute("UPDATE guild_config SET prefix=',,' WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send("🍃 Prefix reset to `,,`", ephemeral=True)

    @settings.group(name="aliases", invoke_without_command=True)
    async def settings_aliases(self, ctx):
        """Manage command aliases"""
        embed = discord.Embed(
            title="🍃 Aliases",
            description="```\n,,settings aliases add <cmd> <alias>\n,,settings aliases remove <alias>\n,,settings aliases list\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @settings_aliases.command(name="add")
    async def alias_add(self, ctx, command: str, alias: str):
        """Add an alias - ,,settings aliases add ban b"""
        cmd = self.bot.get_command(command.lower())
        if not cmd:
            return await ctx.send(f"```\nCommand '{command}' not found.\n```", ephemeral=True)
        
        if len(alias) > 20:
            return await ctx.send("```\nAlias must be 20 characters or less.\n```", ephemeral=True)
        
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

    @settings_aliases.command(name="remove")
    async def alias_remove(self, ctx, alias: str):
        """Remove an alias - ,,settings aliases remove b"""
        db = Database()
        await db.execute(
            "DELETE FROM command_aliases WHERE guild_id=? AND alias=?",
            (ctx.guild.id, alias.lower())
        )
        await db.close()
        await ctx.send(f"Removed alias `{alias}`", ephemeral=True)

    @settings_aliases.command(name="list")
    async def alias_list(self, ctx):
        """List all aliases"""
        db = Database()
        rows = await db.fetchall(
            "SELECT command_name, alias FROM command_aliases WHERE guild_id=? ORDER BY alias",
            (ctx.guild.id,)
        )
        await db.close()
        
        if not rows:
            return await ctx.send("```\nNo aliases configured.\n```", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Aliases", color=0x2d8a4e)
        alias_list = [f"`{row['alias']}` → `{row['command_name']}`" for row in rows]
        embed.description = "```\n" + "\n".join(alias_list) + "```"
        await ctx.send(embed=embed, ephemeral=True)

    @settings.command(name="info")
    async def settings_info(self, ctx):
        """View current server settings"""
        db = Database()
        
        cfg = await db.fetch("SELECT prefix FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        prefix = cfg['prefix'] if cfg else ",,"
        
        alias_count = await db.fetch("SELECT COUNT(*) FROM command_aliases WHERE guild_id=?", (ctx.guild.id,))
        
        welcome_cfg = await db.fetch("SELECT welcome_channel, goodbye_channel FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        embed = discord.Embed(title="🍃 Server Settings", color=0x2d8a4e, timestamp=datetime.utcnow())
        embed.add_field(name="Prefix", value=f"```\n{prefix}\n```", inline=True)
        embed.add_field(name="Aliases", value=f"```\n{alias_count[0] or 0}\n```", inline=True)
        
        welcome_ch = ctx.guild.get_channel(welcome_cfg['welcome_channel']) if welcome_cfg and welcome_cfg['welcome_channel'] else None
        goodbye_ch = ctx.guild.get_channel(welcome_cfg['goodbye_channel']) if welcome_cfg and welcome_cfg['goodbye_channel'] else None
        
        embed.add_field(name="Welcome Channel", value=f"```\n{welcome_ch.mention if welcome_ch else 'Not set'}\n```", inline=True)
        embed.add_field(name="Goodbye Channel", value=f"```\n{goodbye_ch.mention if goodbye_ch else 'Not set'}\n```", inline=True)
        embed.add_field(name="Commands", value=f"```\n{len(self.bot.commands)}\n```", inline=True)
        
        await ctx.send(embed=embed, ephemeral=True)

    @settings.command(name="menu")
    @commands.has_permissions(manage_guild=True)
    async def settings_menu(self, ctx):
        """Open interactive settings menu"""
        embed = discord.Embed(
            title="🍃 Settings Menu",
            description="Select an option from the dropdown:",
            color=0x2d8a4e
        )
        view = View(timeout=120)
        view.add_item(SettingsSelect(ctx))
        await ctx.send(embed=embed, view=view, ephemeral=True)

    # ========== ALIAS MESSAGE HANDLER (FIXED - NO DOUBLE PROCESSING) ==========
    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        
        db = Database()
        cfg = await db.fetch("SELECT prefix FROM guild_config WHERE guild_id=?", (message.guild.id,))
        prefix = cfg['prefix'] if cfg else ",,"
        await db.close()
        
        if not message.content.startswith(prefix):
            return
        
        content = message.content[len(prefix):].strip()
        if not content:
            return
        
        parts = content.split()
        cmd_name = parts[0].lower()
        
        db = Database()
        alias_data = await db.fetch(
            "SELECT command_name FROM command_aliases WHERE guild_id=? AND alias=?",
            (message.guild.id, cmd_name)
        )
        await db.close()
        
        # If it's an alias, transform the message
        if alias_data:
            message.content = f"{prefix}{alias_data['command_name']} {' '.join(parts[1:])}"
            # Process the transformed command
            await self.bot.process_commands(message)
            return
        
        # ❌ REMOVED THE DUPLICATE process_commands CALL HERE
        # The bot will automatically process commands, so we don't need to call it again!
        # await self.bot.process_commands(message)  <-- DELETE THIS LINE


async def setup(bot):
    await bot.add_cog(Settings(bot))