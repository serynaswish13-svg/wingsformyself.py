import discord
from discord.ext import commands
from discord.ui import Select, View, Modal, TextInput
from systems.database import Database
from config import Colors

class SettingsSelect(Select):
    def __init__(self, ctx):
        self.ctx = ctx
        options = [
            discord.SelectOption(label="Prefix", description="Change command prefix"),
            discord.SelectOption(label="Aliases", description="Command shortcuts"),
            discord.SelectOption(label="View All", description="Show all settings"),
        ]
        super().__init__(placeholder="🍃 Settings...", options=options)

    async def callback(self, interaction):
        if interaction.user != self.ctx.author: return await interaction.response.send_message("Not your menu.", ephemeral=True)
        if self.values[0] == "Prefix": await interaction.response.send_modal(PrefixModal(self.ctx))
        elif self.values[0] == "Aliases": await interaction.response.send_message("`,,alias add <cmd> <alias>` | `,,alias remove <alias>` | `,,alias list`", ephemeral=True)
        else: await self.ctx.invoke(self.ctx.bot.get_command("viewsettings"))

class PrefixModal(Modal, title="Change Prefix"):
    prefix = TextInput(label="New prefix (max 5)", required=True, max_length=5)
    def __init__(self, ctx): super().__init__(); self.ctx = ctx
    async def on_submit(self, interaction):
        db = Database(); await db.execute("INSERT OR REPLACE INTO guild_config (guild_id,prefix) VALUES (?,?)", (self.ctx.guild.id, self.prefix.value)); await db.close()
        await interaction.response.send_message(f"🍃 Prefix changed to `{self.prefix.value}`.", ephemeral=True)

class Settings(commands.Cog):
    def __init__(self, bot): self.bot = bot

    @commands.hybrid_command(name="set", aliases=["settings"])
    @commands.has_permissions(manage_guild=True)
    async def set_cmd(self, ctx):
        embed = discord.Embed(title="🍃 Settings", description="Choose an option:", color=Colors.PRIMARY)
        view = View(timeout=120); view.add_item(SettingsSelect(ctx))
        await ctx.send(embed=embed, view=view, ephemeral=True)

    @commands.hybrid_command(name="prefix")
    @commands.has_permissions(manage_guild=True)
    async def prefix_cmd(self, ctx, new: str):
        if len(new) > 5: return await ctx.send("Max 5 characters.", ephemeral=True)
        db = Database(); await db.execute("INSERT OR REPLACE INTO guild_config (guild_id,prefix) VALUES (?,?)", (ctx.guild.id, new)); await db.close()
        await ctx.send(f"🍃 Prefix → `{new}`", ephemeral=True)

    @commands.hybrid_group(name="alias")
    @commands.has_permissions(manage_guild=True)
    async def alias(self, ctx):
        if ctx.invoked_subcommand is None: await ctx.send("`,,alias add <cmd> <alias>` | `,,alias remove <alias>` | `,,alias list`", ephemeral=True)

    @alias.command(name="add")
    async def al_add(self, ctx, cmd: str, alias: str):
        if not self.bot.get_command(cmd): return await ctx.send(f"`{cmd}` not found.", ephemeral=True)
        db = Database(); await db.execute("INSERT OR IGNORE INTO command_aliases (guild_id,command_name,alias) VALUES (?,?,?)", (ctx.guild.id, cmd, alias.lower())); await db.close()
        await ctx.send(f"🍃 `{alias}` → `{cmd}`", ephemeral=True)

    @alias.command(name="remove")
    async def al_remove(self, ctx, alias: str):
        db = Database(); await db.execute("DELETE FROM command_aliases WHERE guild_id=? AND alias=?", (ctx.guild.id, alias.lower())); await db.close()
        await ctx.send(f"Removed `{alias}`.", ephemeral=True)

    @alias.command(name="list")
    async def al_list(self, ctx):
        db = Database(); rows = await db.fetchall("SELECT command_name,alias FROM command_aliases WHERE guild_id=?", (ctx.guild.id,)); await db.close()
        if not rows: return await ctx.send("No aliases.", ephemeral=True)
        embed = discord.Embed(title="🍃 Aliases", color=Colors.PRIMARY)
        for r in rows: embed.add_field(name=r['alias'], value=f"→ {r['command_name']}", inline=False)
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="viewsettings")
    async def viewsettings(self, ctx):
        db = Database(); cfg = await db.fetch("SELECT prefix FROM guild_config WHERE guild_id=?", (ctx.guild.id,)); await db.close()
        embed = discord.Embed(title="🍃 Settings", color=Colors.PRIMARY)
        embed.add_field(name="Prefix", value=cfg['prefix'] if cfg else ",,")
        await ctx.send(embed=embed, ephemeral=True)

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild: return
        db = Database(); cfg = await db.fetch("SELECT prefix FROM guild_config WHERE guild_id=?", (message.guild.id,))
        prefix = cfg['prefix'] if cfg else ",,"; await db.close()
        if not message.content.startswith(prefix): return
        content = message.content[len(prefix):].strip()
        if not content: return
        cmd = content.split()[0].lower()
        db = Database(); alias = await db.fetch("SELECT command_name FROM command_aliases WHERE guild_id=? AND alias=?", (message.guild.id, cmd)); await db.close()
        if alias:
            message.content = f"{prefix}{alias['command_name']} {content[len(cmd):].strip()}"
            await self.bot.process_commands(message)

async def setup(bot):
    await bot.add_cog(Settings(bot))