import discord
from discord.ext import commands
from systems.database import Database
import traceback

class ErrorHandler(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_command_error(self, ctx, error):
        # Only respond to prefix CommandNotFound
        if isinstance(error, commands.CommandNotFound):
            # Check if it might be an alias that wasn't caught
            # (aliases are handled by settings.py on_message, so if we get here it's truly unknown)
            prefix = ",,"
            if ctx.guild:
                db = Database()
                config = await db.fetch("SELECT prefix FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
                prefix = config['prefix'] if config else ",,"
                await db.close()
            await ctx.send(f"Command not found. Use `{prefix}help`.", delete_after=5)
            return

        if isinstance(error, commands.MissingPermissions):
            return await ctx.send(f"You need `{', '.join(error.missing_permissions)}` permission.", delete_after=5)
        
        if isinstance(error, commands.BotMissingPermissions):
            return await ctx.send(f"I need `{', '.join(error.missing_permissions)}` permission.", delete_after=5)
        
        if isinstance(error, commands.CommandOnCooldown):
            return await ctx.send(f"Slow down. Try again in {error.retry_after:.1f}s.", delete_after=5)
        
        if isinstance(error, commands.MissingRequiredArgument):
            return await ctx.send(f"Missing: `{error.param.name}`.", delete_after=5)
        
        if isinstance(error, commands.BadArgument):
            return await ctx.send("Invalid argument.", delete_after=5)
        
        if isinstance(error, commands.CheckFailure):
            return await ctx.send("You can't do that.", delete_after=5)

        print(f"[ERROR] {ctx.command}: {traceback.format_exc()}")

    @commands.Cog.listener()
    async def on_app_command_error(self, interaction, error):
        if isinstance(error, commands.CommandNotFound):
            return  # Stay silent for slash
        try:
            await interaction.response.send_message(f"Error: {error}", ephemeral=True)
        except:
            pass

async def setup(bot):
    await bot.add_cog(ErrorHandler(bot))