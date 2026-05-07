import discord
from discord.ext import commands
from discord.ui import Select, View
from systems.database import Database
from utils.embeds import EmbedBuilder
from config import Colors

class SettingsSelect(Select):
    def __init__(self, ctx):
        self.ctx = ctx
        options = [
            discord.SelectOption(label="Change Prefix", emoji="⚙️", description="Set a new command prefix"),
            discord.SelectOption(label="Aliases", emoji="🔗", description="Manage command aliases"),
            discord.SelectOption(label="View Settings", emoji="📋", description="Show current settings"),
        ]
        super().__init__(placeholder="Choose a setting...", options=options)

    async def callback(self, interaction: discord.Interaction):
        if interaction.user != self.ctx.author:
            return await interaction.response.send_message("Not your menu!", ephemeral=True)
        if self.values[0] == "Change Prefix":
            modal = PrefixModal(self.ctx)
            await interaction.response.send_modal(modal)
        elif self.values[0] == "Aliases":
            await interaction.response.send_message("Use `,,settings alias add/remove/list`", ephemeral=True)
        else:
            # view settings via command
            await self.ctx.invoke(self.ctx.bot.get_command("settings view"))

class PrefixModal(Modal, title="Change Prefix"):
    new_prefix = TextInput(label="New prefix", required=True, max_length=5)

    async def on_submit(self, interaction: discord.Interaction):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_config (guild_id, prefix) VALUES (?,?)", (interaction.guild.id, self.new_prefix.value))
        await db.close()
        await interaction.response.send_message(embed=EmbedBuilder.success("Prefix updated", f"Now `{self.new_prefix.value}`"), ephemeral=True)

class Settings(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="settings")
    @commands.has_permissions(manage_guild=True)
    async def settings_ui(self, ctx):
        embed = discord.Embed(title="⚙️ Server Settings", description="Choose a setting to modify:", color=Colors.PRIMARY)
        view = View(timeout=120)
        view.add_item(SettingsSelect(ctx))
        await ctx.send(embed=embed, view=view, ephemeral=True)

    # Legacy commands still available
    @commands.hybrid_command(name="prefix")
    @commands.has_permissions(manage_guild=True)
    async def prefix(self, ctx, new_prefix: str):
        if len(new_prefix) > 5:
            return await ctx.send(embed=EmbedBuilder.error("Too long"), ephemeral=True)
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_config (guild_id, prefix) VALUES (?,?)", (ctx.guild.id, new_prefix))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Prefix set", f"Now `{new_prefix}`"))

    @commands.hybrid_group(name="alias")
    @commands.has_permissions(manage_guild=True)
    async def alias(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send(embed=EmbedBuilder.info("Aliases", "`,,alias add <cmd> <alias>`\n`,,alias remove <alias>`\n`,,alias list`"))

    @alias.command(name="add")
    async def alias_add(self, ctx, cmd_name: str, alias: str):
        if not self.bot.get_command(cmd_name):
            return await ctx.send(embed=EmbedBuilder.error("Command not found"), ephemeral=True)
        db = Database()
        await db.execute("INSERT OR IGNORE INTO command_aliases (guild_id, command_name, alias) VALUES (?,?,?)", (ctx.guild.id, cmd_name, alias.lower()))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Alias added"))

    @alias.command(name="remove")
    async def alias_remove(self, ctx, alias: str):
        db = Database()
        await db.execute("DELETE FROM command_aliases WHERE guild_id=? AND alias=?", (ctx.guild.id, alias.lower()))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Alias removed"))

    @alias.command(name="list")
    async def alias_list(self, ctx):
        db = Database()
        rows = await db.fetchall("SELECT command_name, alias FROM command_aliases WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        if not rows:
            return await ctx.send(embed=EmbedBuilder.info("No aliases"))
        embed = discord.Embed(title="Command Aliases", color=Colors.PRIMARY)
        for row in rows:
            embed.add_field(name=row['alias'], value=f"→ {row['command_name']}", inline=False)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="viewsettings")
    async def viewsettings(self, ctx):
        db = Database()
        config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        prefix = config['prefix'] if config else ",,"
        embed = discord.Embed(title="Current Settings", color=Colors.PRIMARY)
        embed.add_field(name="Prefix", value=prefix)
        await ctx.send(embed=embed, ephemeral=True)

    # Alias listener
    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        db = Database()
        config = await db.fetch("SELECT prefix FROM guild_config WHERE guild_id=?", (message.guild.id,))
        prefix = config['prefix'] if config else ",,"
        if not message.content.startswith(prefix):
            return
        content = message.content[len(prefix):].strip()
        if not content:
            return
        cmd_name = content.split()[0].lower()
        alias = await db.fetch("SELECT command_name FROM command_aliases WHERE guild_id=? AND alias=?", (message.guild.id, cmd_name))
        await db.close()
        if alias:
            new_content = f"{prefix}{alias['command_name']} {content[len(cmd_name):].strip()}"
            message.content = new_content
            await self.bot.process_commands(message)

async def setup(bot):
    await bot.add_cog(Settings(bot))