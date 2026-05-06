import discord
from discord.ext import commands
from utils.embeds import EmbedBuilder
from systems.database import Database
from datetime import datetime
import traceback

class ErrorHandler(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_command_error(self, ctx, error):
        if hasattr(ctx, 'error_handled'):
            return
        prefix = ",,"
        if ctx.guild:
            db = Database()
            config = await db.fetch("SELECT prefix FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
            if config and config[0]:
                prefix = config[0]
        embed = None
        if isinstance(error, commands.MissingPermissions):
            perms = ', '.join(error.missing_permissions)
            embed = EmbedBuilder.error("Missing Permissions", f"You need `{perms}`.")
        elif isinstance(error, commands.BotMissingPermissions):
            perms = ', '.join(error.missing_permissions)
            embed = EmbedBuilder.error("Bot Missing Permissions", f"I need `{perms}`.")
        elif isinstance(error, commands.CommandOnCooldown):
            embed = EmbedBuilder.warning("Cooldown", f"Retry in {error.retry_after:.1f}s.")
        elif isinstance(error, commands.MissingRequiredArgument):
            embed = EmbedBuilder.error("Missing Argument", str(error.param.name))
        elif isinstance(error, commands.BadArgument):
            embed = EmbedBuilder.error("Invalid Argument", str(error))
        elif isinstance(error, commands.CommandNotFound):
            embed = EmbedBuilder.warning("Not Found", f"Use `{prefix}help` or `/help`.")
        elif isinstance(error, commands.CheckFailure):
            embed = EmbedBuilder.error("Permission Denied", "You can't run this command.")
        else:
            embed = EmbedBuilder.error("Error", "Something went wrong.")
            print(f"[ERROR] {ctx.command}: {''.join(traceback.format_exception_only(type(error), error))}")
        if embed:
            await ctx.send(embed=embed, delete_after=8)
        ctx.error_handled = True

    @commands.Cog.listener()
    async def on_app_command_error(self, interaction, error):
        embed = None
        if isinstance(error, commands.MissingPermissions):
            perms = ', '.join(error.missing_permissions)
            embed = EmbedBuilder.error("Missing Permissions", f"You need `{perms}`.")
        elif isinstance(error, commands.BotMissingPermissions):
            perms = ', '.join(error.missing_permissions)
            embed = EmbedBuilder.error("Bot Missing Permissions", f"I need `{perms}`.")
        elif isinstance(error, commands.CommandOnCooldown):
            embed = EmbedBuilder.warning("Cooldown", f"Retry in {error.retry_after:.1f}s.")
        else:
            embed = EmbedBuilder.error("Error", str(error)[:1000])
        try:
            if not interaction.response.is_done():
                await interaction.response.send_message(embed=embed, ephemeral=True)
            else:
                await interaction.followup.send(embed=embed, ephemeral=True)
        except:
            pass

async def setup(bot):
    await bot.add_cog(ErrorHandler(bot))