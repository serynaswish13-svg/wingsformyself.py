import discord
from discord.ext import commands
from systems.database import Database
import traceback
import sys

class ErrorHandler(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_command_error(self, ctx, error):
        # Ignore these errors (silently)
        ignored = (commands.CommandNotFound,)
        
        if isinstance(error, ignored):
            return
        
        # Get prefix
        prefix = ",,"
        if ctx.guild:
            db = Database()
            config = await db.fetch("SELECT prefix FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
            prefix = config['prefix'] if config else ",,"
            await db.close()
        
        # ========== USER-FRIENDLY ERRORS ==========
        
        # Missing permissions
        if isinstance(error, commands.MissingPermissions):
            perms = ", ".join(error.missing_permissions)
            await ctx.send(f"```\nMissing permissions: {perms}\n```", ephemeral=True, delete_after=8)
            return
        
        # Bot missing permissions
        if isinstance(error, commands.BotMissingPermissions):
            perms = ", ".join(error.missing_permissions)
            await ctx.send(f"```\nBot missing permissions: {perms}\n```", ephemeral=True, delete_after=8)
            return
        
        # Command on cooldown
        if isinstance(error, commands.CommandOnCooldown):
            await ctx.send(f"```\nCooldown: {error.retry_after:.1f} seconds\n```", ephemeral=True, delete_after=5)
            return
        
        # Missing required argument
        if isinstance(error, commands.MissingRequiredArgument):
            signature = ctx.command.signature if ctx.command else ""
            await ctx.send(f"```\nMissing: {error.param.name}\nUsage: {prefix}{ctx.command.qualified_name} {signature}\n```", ephemeral=True, delete_after=10)
            return
        
        # Bad argument (invalid user, role, etc.)
        if isinstance(error, commands.BadArgument):
            await ctx.send(f"```\nInvalid argument.\nUsage: {prefix}{ctx.command.qualified_name} {ctx.command.signature if ctx.command else ''}\n```", ephemeral=True, delete_after=8)
            return
        
        # Bad union argument
        if isinstance(error, commands.BadUnionArgument):
            await ctx.send(f"```\nInvalid argument type. Check the command usage.\n```", ephemeral=True, delete_after=8)
            return
        
        # Check failure (permissions, etc.)
        if isinstance(error, commands.CheckFailure):
            await ctx.send("```\nYou don't have permission to use this command.\n```", ephemeral=True, delete_after=5)
            return
        
        # Not owner
        if isinstance(error, commands.NotOwner):
            await ctx.send("```\nOnly the bot owner can use this command.\n```", ephemeral=True, delete_after=5)
            return
        
        # Command disabled
        if isinstance(error, commands.DisabledCommand):
            await ctx.send("```\nThis command is disabled.\n```", ephemeral=True, delete_after=5)
            return
        
        # Private message only
        if isinstance(error, commands.PrivateMessageOnly):
            await ctx.send("```\nThis command can only be used in DMs.\n```", ephemeral=True, delete_after=5)
            return
        
        # No private message
        if isinstance(error, commands.NoPrivateMessage):
            await ctx.send("```\nThis command cannot be used in DMs.\n```", ephemeral=True, delete_after=5)
            return
        
        # Max concurrency reached
        if isinstance(error, commands.MaxConcurrencyReached):
            await ctx.send(f"```\nThis command is already being used. Please wait.\n```", ephemeral=True, delete_after=5)
            return
        
        # NSFW channel required
        if isinstance(error, commands.NSFWChannelRequired):
            await ctx.send("```\nThis command can only be used in NSFW channels.\n```", ephemeral=True, delete_after=5)
            return
        
        # Thread only
        if isinstance(error, commands.ThreadOnlyError):
            await ctx.send("```\nThis command can only be used in threads.\n```", ephemeral=True, delete_after=5)
            return
        
        # Role hierarchy issues
        if isinstance(error, commands.RoleNotFound):
            await ctx.send("```\nRole not found.\n```", ephemeral=True, delete_after=5)
            return
        
        if isinstance(error, commands.MemberNotFound):
            await ctx.send("```\nMember not found.\n```", ephemeral=True, delete_after=5)
            return
        
        if isinstance(error, commands.UserNotFound):
            await ctx.send("```\nUser not found.\n```", ephemeral=True, delete_after=5)
            return
        
        if isinstance(error, commands.ChannelNotFound):
            await ctx.send("```\nChannel not found.\n```", ephemeral=True, delete_after=5)
            return
        
        if isinstance(error, commands.ChannelNotReadable):
            await ctx.send("```\nI cannot read that channel.\n```", ephemeral=True, delete_after=5)
            return
        
        # Message not found
        if isinstance(error, commands.MessageNotFound):
            await ctx.send("```\nMessage not found.\n```", ephemeral=True, delete_after=5)
            return
        
        # Emoji not found
        if isinstance(error, commands.EmojiNotFound):
            await ctx.send("```\nEmoji not found.\n```", ephemeral=True, delete_after=5)
            return
        
        # Partial emoji conversion
        if isinstance(error, commands.PartialEmojiConversionFailure):
            await ctx.send("```\nInvalid emoji format.\n```", ephemeral=True, delete_after=5)
            return
        
        # ========== CONVERSION ERRORS ==========
        if isinstance(error, commands.BadBoolArgument):
            await ctx.send("```\nInvalid boolean value. Use yes/no, on/off, true/false.\n```", ephemeral=True, delete_after=5)
            return
        
        if isinstance(error, commands.BadInviteArgument):
            await ctx.send("```\nInvalid invite link.\n```", ephemeral=True, delete_after=5)
            return
        
        if isinstance(error, commands.BadColourArgument):
            await ctx.send("```\nInvalid color format. Use #RRGGBB.\n```", ephemeral=True, delete_after=5)
            return
        
        # ========== UNEXPECTED ERRORS (Log to console) ==========
        print(f"\n{'='*60}")
        print(f"[ERROR] Command: {ctx.command}")
        print(f"[ERROR] Author: {ctx.author} ({ctx.author.id})")
        print(f"[ERROR] Guild: {ctx.guild} ({ctx.guild.id if ctx.guild else 'DM'})")
        print(f"[ERROR] Channel: {ctx.channel}")
        print(f"[ERROR] Message: {ctx.message.content}")
        print(f"[ERROR] Full Error:")
        traceback.print_exc()
        print(f"{'='*60}\n")
        
        # Send generic error to user
        await ctx.send("```\nAn unexpected error occurred. Please try again later.\n```", ephemeral=True, delete_after=10)

    @commands.Cog.listener()
    async def on_app_command_error(self, interaction, error):
        """Handle slash command errors"""
        
        # Try to respond
        try:
            # ========== SLASH COMMAND ERRORS ==========
            
            # Missing permissions
            if isinstance(error, commands.MissingPermissions):
                perms = ", ".join(error.missing_permissions)
                await interaction.response.send_message(f"```\nMissing permissions: {perms}\n```", ephemeral=True)
                return
            
            # Bot missing permissions
            if isinstance(error, commands.BotMissingPermissions):
                perms = ", ".join(error.missing_permissions)
                await interaction.response.send_message(f"```\nBot missing permissions: {perms}\n```", ephemeral=True)
                return
            
            # Command on cooldown
            if isinstance(error, commands.CommandOnCooldown):
                await interaction.response.send_message(f"```\nCooldown: {error.retry_after:.1f} seconds\n```", ephemeral=True)
                return
            
            # Missing required argument
            if isinstance(error, commands.MissingRequiredArgument):
                await interaction.response.send_message(f"```\nMissing: {error.param.name}\n```", ephemeral=True)
                return
            
            # Bad argument
            if isinstance(error, commands.BadArgument):
                await interaction.response.send_message(f"```\nInvalid argument.\n```", ephemeral=True)
                return
            
            # Bad union argument
            if isinstance(error, commands.BadUnionArgument):
                await interaction.response.send_message(f"```\nInvalid argument type.\n```", ephemeral=True)
                return
            
            # Check failure
            if isinstance(error, commands.CheckFailure):
                await interaction.response.send_message(f"```\nYou don't have permission to use this command.\n```", ephemeral=True)
                return
            
            # Not owner
            if isinstance(error, commands.NotOwner):
                await interaction.response.send_message(f"```\nOnly the bot owner can use this command.\n```", ephemeral=True)
                return
            
            # Command disabled
            if isinstance(error, commands.DisabledCommand):
                await interaction.response.send_message(f"```\nThis command is disabled.\n```", ephemeral=True)
                return
            
            # NSFW required
            if isinstance(error, commands.NSFWChannelRequired):
                await interaction.response.send_message(f"```\nThis command can only be used in NSFW channels.\n```", ephemeral=True)
                return
            
            # Thread only
            if isinstance(error, commands.ThreadOnlyError):
                await interaction.response.send_message(f"```\nThis command can only be used in threads.\n```", ephemeral=True)
                return
            
            # Not found errors
            if isinstance(error, commands.RoleNotFound):
                await interaction.response.send_message(f"```\nRole not found.\n```", ephemeral=True)
                return
            
            if isinstance(error, commands.MemberNotFound):
                await interaction.response.send_message(f"```\nMember not found.\n```", ephemeral=True)
                return
            
            if isinstance(error, commands.UserNotFound):
                await interaction.response.send_message(f"```\nUser not found.\n```", ephemeral=True)
                return
            
            if isinstance(error, commands.ChannelNotFound):
                await interaction.response.send_message(f"```\nChannel not found.\n```", ephemeral=True)
                return
            
            if isinstance(error, commands.MessageNotFound):
                await interaction.response.send_message(f"```\nMessage not found.\n```", ephemeral=True)
                return
            
            if isinstance(error, commands.EmojiNotFound):
                await interaction.response.send_message(f"```\nEmoji not found.\n```", ephemeral=True)
                return
            
            # Command not found
            if isinstance(error, commands.CommandNotFound):
                await interaction.response.send_message(f"```\nCommand not found. Use /help\n```", ephemeral=True)
                return
            
            # Unexpected error
            print(f"\n{'='*60}")
            print(f"[ERROR] Slash Command Error")
            print(f"[ERROR] Interaction: {interaction.command.name if interaction.command else 'Unknown'}")
            print(f"[ERROR] User: {interaction.user} ({interaction.user.id})")
            print(f"[ERROR] Guild: {interaction.guild} ({interaction.guild.id if interaction.guild else 'DM'})")
            print(f"[ERROR] Full Error:")
            traceback.print_exc()
            print(f"{'='*60}\n")
            
            await interaction.response.send_message(f"```\nAn unexpected error occurred. Please try again later.\n```", ephemeral=True)
            
        except discord.InteractionResponded:
            # Already responded, send followup
            try:
                await interaction.followup.send(f"```\nError: {str(error)[:100]}\n```", ephemeral=True)
            except:
                pass
        except Exception as e:
            print(f"[ERROR] Failed to handle slash error: {e}")


async def setup(bot):
    await bot.add_cog(ErrorHandler(bot))