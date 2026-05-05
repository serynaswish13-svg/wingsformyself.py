import discord
from discord.ext import commands
from utils.embeds import EmbedBuilder
from systems.database import Database
from datetime import datetime
import traceback
import sys

class ErrorHandler(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_command_error(self, ctx, error):
        # Ignore if already handled locally
        if hasattr(ctx, 'error_handled'):
            return

        # Get prefix
        db = Database()
        config = await db.fetch("SELECT prefix FROM guild_config WHERE guild_id = ?", (ctx.guild.id,)) if ctx.guild else None
        prefix = config[0] if config else "w!"
        await db.close()

        embed = None
        ephemeral = True

        if isinstance(error, commands.MissingPermissions):
            perms = ', '.join(error.missing_permissions)
            embed = EmbedBuilder.error("Missing Permissions", f"You need `{perms}` to use this command.")
        
        elif isinstance(error, commands.BotMissingPermissions):
            perms = ', '.join(error.missing_permissions)
            embed = EmbedBuilder.error("Bot Missing Permissions", f"I need `{perms}` to do that.")
        
        elif isinstance(error, commands.CommandOnCooldown):
            embed = EmbedBuilder.warning("Cooldown", f"Slow down! Try again in `{error.retry_after:.1f}` seconds.")
        
        elif isinstance(error, commands.MissingRequiredArgument):
            embed = EmbedBuilder.error("Missing Argument", f"Missing: `{error.param.name}`")
        
        elif isinstance(error, commands.BadArgument):
            embed = EmbedBuilder.error("Invalid Argument", str(error))
        
        elif isinstance(error, commands.MemberNotFound):
            embed = EmbedBuilder.error("Member Not Found", str(error))
        
        elif isinstance(error, commands.UserNotFound):
            embed = EmbedBuilder.error("User Not Found", str(error))
        
        elif isinstance(error, commands.ChannelNotFound):
            embed = EmbedBuilder.error("Channel Not Found", str(error))
        
        elif isinstance(error, commands.RoleNotFound):
            embed = EmbedBuilder.error("Role Not Found", str(error))
        
        elif isinstance(error, commands.CommandNotFound):
            embed = EmbedBuilder.warning("Command Not Found", f"Use `{prefix}help` or `/help` to see all commands.")
        
        elif isinstance(error, commands.CheckFailure):
            embed = EmbedBuilder.error("Permission Denied", "You don't have permission to run this command.")
        
        elif isinstance(error, commands.MaxConcurrencyReached):
            embed = EmbedBuilder.error("Maximum Concurrent Uses", f"This command can only be used {error.number} time(s) per {error.per.name}.")
        
        elif isinstance(error, discord.Forbidden):
            embed = EmbedBuilder.error("Forbidden", "I don't have permission to do that. Check my role hierarchy and permissions.")
        
        elif isinstance(error, discord.HTTPException):
            embed = EmbedBuilder.error("Discord Error", "An error occurred while communicating with Discord. Please try again.")
        
        else:
            # Unknown error - log it
            embed = EmbedBuilder.error("Unexpected Error", "An unexpected error occurred. It has been logged.")
            ephemeral = False
            
            error_msg = ''.join(traceback.format_exception(type(error), error, error.__traceback__))
            print(f"[ERROR] Command '{ctx.command}' by {ctx.author}: {error_msg}", file=sys.stderr)
            
            if ctx.guild:
                await self.bot.logging.log_error(ctx.guild, "Command Error", error_msg[:1900], 
                                                  command=str(ctx.command), user=ctx.author)

        if embed:
            try:
                await ctx.send(embed=embed, ephemeral=ephemeral)
            except:
                await ctx.send(embed=embed)
        
        ctx.error_handled = True

    @commands.Cog.listener()
    async def on_app_command_error(self, interaction, error):
        embed = None
        
        if isinstance(error, commands.MissingPermissions):
            perms = ', '.join(error.missing_permissions)
            embed = EmbedBuilder.error("Missing Permissions", f"You need `{perms}` to use this command.")
        elif isinstance(error, commands.BotMissingPermissions):
            perms = ', '.join(error.missing_permissions)
            embed = EmbedBuilder.error("Bot Missing Permissions", f"I need `{perms}` to do that.")
        elif isinstance(error, commands.CommandOnCooldown):
            embed = EmbedBuilder.warning("Cooldown", f"Slow down! Try again in `{error.retry_after:.1f}` seconds.")
        elif isinstance(error, commands.CheckFailure):
            embed = EmbedBuilder.error("Permission Denied", "You don't have permission to run this command.")
        else:
            embed = EmbedBuilder.error("Error", str(error)[:1000])
            if interaction.guild:
                await self.bot.logging.log_error(interaction.guild, "Slash Command Error", str(error)[:1900],
                                                  command=interaction.command.name if interaction.command else "Unknown",
                                                  user=interaction.user)

        if embed:
            try:
                if not interaction.response.is_done():
                    await interaction.response.send_message(embed=embed, ephemeral=True)
                else:
                    await interaction.followup.send(embed=embed, ephemeral=True)
            except:
                pass

async def setup(bot):
    await bot.add_cog(ErrorHandler(bot))