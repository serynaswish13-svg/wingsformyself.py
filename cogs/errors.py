import discord
from discord.ext import commands
from systems.database import Database
import traceback
import sys
from typing import Optional, Union
import asyncio

class ErrorHandler(commands.Cog):
    """Comprehensive error handling for both prefix and slash commands"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._error_cache = {}  # Prevent duplicate error spam
        self._cooldown_cache = {}
        
    async def get_prefix(self, guild_id: Optional[int]) -> str:
        """Get guild prefix efficiently"""
        if not guild_id:
            return ",,"
        
        # Check cache
        if guild_id in self._error_cache.get('prefixes', {}):
            return self._error_cache['prefixes'][guild_id]
        
        try:
            db = Database()
            config = await db.fetchone(
                "SELECT prefix FROM guild_config WHERE guild_id = ?",
                (guild_id,)
            )
            await db.close()
            
            prefix = config['prefix'] if config and config.get('prefix') else ",,"
            
            # Cache prefix
            if 'prefixes' not in self._error_cache:
                self._error_cache['prefixes'] = {}
            self._error_cache['prefixes'][guild_id] = prefix
            
            # Clean cache if too large
            if len(self._error_cache['prefixes']) > 100:
                self._error_cache['prefixes'].clear()
            
            return prefix
            
        except Exception:
            return ",,"

    async def send_error_embed(
        self, 
        ctx: Union[commands.Context, discord.Interaction], 
        title: str, 
        description: str, 
        ephemeral: bool = True,
        delete_after: int = None
    ):
        """Send a formatted error message"""
        embed = discord.Embed(
            title=f"❌ {title}",
            description=f"```\n{description}\n```",
            color=0xed4245  # Discord error red
        )
        
        try:
            if isinstance(ctx, discord.Interaction):
                if ctx.response.is_done():
                    await ctx.followup.send(embed=embed, ephemeral=ephemeral)
                else:
                    await ctx.response.send_message(embed=embed, ephemeral=ephemeral)
            else:
                msg = await ctx.send(embed=embed, delete_after=delete_after)
                if delete_after:
                    await msg.delete(delay=delete_after)
        except Exception:
            # Fallback to plain text
            try:
                if isinstance(ctx, discord.Interaction):
                    if ctx.response.is_done():
                        await ctx.followup.send(f"❌ {description}", ephemeral=ephemeral)
                    else:
                        await ctx.response.send_message(f"❌ {description}", ephemeral=ephemeral)
                else:
                    await ctx.send(f"❌ {description}", delete_after=delete_after)
            except Exception:
                pass

    @commands.Cog.listener()
    async def on_command_error(self, ctx: commands.Context, error: commands.CommandError):
        """Handle prefix command errors"""
        
        # Ignore these errors (silently)
        ignored = (commands.CommandNotFound,)
        if isinstance(error, ignored):
            return
        
        # Get guild prefix for usage hints
        prefix = await self.get_prefix(ctx.guild.id if ctx.guild else None)
        
        # ========== PERMISSION ERRORS ==========
        
        if isinstance(error, commands.MissingPermissions):
            perms = ", ".join(error.missing_permissions).replace("_", " ").title()
            await self.send_error_embed(ctx, "Missing Permissions", f"You need: {perms}", delete_after=8)
            return
        
        if isinstance(error, commands.BotMissingPermissions):
            perms = ", ".join(error.missing_permissions).replace("_", " ").title()
            await self.send_error_embed(ctx, "Bot Missing Permissions", f"I need: {perms}\n\nPlease check my role permissions.", delete_after=10)
            return
        
        if isinstance(error, commands.MissingAnyRole):
            roles = ", ".join(error.missing_roles)
            await self.send_error_embed(ctx, "Missing Role", f"You need one of these roles: {roles}", delete_after=8)
            return
        
        if isinstance(error, commands.NotOwner):
            await self.send_error_embed(ctx, "Owner Only", "Only the bot owner can use this command.", delete_after=5)
            return
        
        # ========== COOLDOWN ERRORS ==========
        
        if isinstance(error, commands.CommandOnCooldown):
            await self.send_error_embed(
                ctx, 
                "Command on Cooldown", 
                f"Try again in {error.retry_after:.1f} seconds.",
                delete_after=5
            )
            return
        
        if isinstance(error, commands.MaxConcurrencyReached):
            await self.send_error_embed(ctx, "Command In Use", "This command is already being used. Please wait.", delete_after=5)
            return
        
        # ========== ARGUMENT ERRORS ==========
        
        if isinstance(error, commands.MissingRequiredArgument):
            signature = ctx.command.signature if ctx.command else ""
            param_name = error.param.name.replace('_', ' ').title()
            await self.send_error_embed(
                ctx, 
                "Missing Argument", 
                f"Missing: **{param_name}**\n\nUsage: `{prefix}{ctx.command.qualified_name} {signature}`",
                delete_after=12
            )
            return
        
        if isinstance(error, commands.TooManyArguments):
            await self.send_error_embed(
                ctx, 
                "Too Many Arguments", 
                f"Usage: `{prefix}{ctx.command.qualified_name} {ctx.command.signature if ctx.command else ''}`",
                delete_after=8
            )
            return
        
        if isinstance(error, commands.BadArgument):
            await self.send_error_embed(
                ctx, 
                "Invalid Argument", 
                f"Usage: `{prefix}{ctx.command.qualified_name} {ctx.command.signature if ctx.command else ''}`",
                delete_after=8
            )
            return
        
        if isinstance(error, commands.BadUnionArgument):
            await self.send_error_embed(ctx, "Invalid Argument Type", "Please check the command usage and try again.", delete_after=8)
            return
        
        if isinstance(error, commands.ArgumentParsingError):
            await self.send_error_embed(ctx, "Argument Parsing Error", str(error), delete_after=8)
            return
        
        # ========== CONVERSION ERRORS ==========
        
        if isinstance(error, commands.BadBoolArgument):
            await self.send_error_embed(ctx, "Invalid Boolean", "Use: yes/no, on/off, true/false, or 1/0", delete_after=8)
            return
        
        if isinstance(error, commands.BadInviteArgument):
            await self.send_error_embed(ctx, "Invalid Invite", "Please provide a valid Discord invite link.", delete_after=8)
            return
        
        if isinstance(error, commands.BadColourArgument):
            await self.send_error_embed(ctx, "Invalid Color", "Use hex format: #RRGGBB or color name (red, blue, etc.)", delete_after=8)
            return
        
        # ========== NOT FOUND ERRORS ==========
        
        if isinstance(error, commands.RoleNotFound):
            await self.send_error_embed(ctx, "Role Not Found", f"Role `{error.argument}` not found.", delete_after=5)
            return
        
        if isinstance(error, commands.MemberNotFound):
            await self.send_error_embed(ctx, "Member Not Found", f"Member `{error.argument}` not found in this server.", delete_after=5)
            return
        
        if isinstance(error, commands.UserNotFound):
            await self.send_error_embed(ctx, "User Not Found", f"User `{error.argument}` not found.", delete_after=5)
            return
        
        if isinstance(error, commands.ChannelNotFound):
            await self.send_error_embed(ctx, "Channel Not Found", f"Channel `{error.argument}` not found.", delete_after=5)
            return
        
        if isinstance(error, commands.ChannelNotReadable):
            await self.send_error_embed(ctx, "Cannot Read Channel", "I don't have permission to read that channel.", delete_after=5)
            return
        
        if isinstance(error, commands.MessageNotFound):
            await self.send_error_embed(ctx, "Message Not Found", f"Message ID `{error.argument}` not found.", delete_after=5)
            return
        
        if isinstance(error, commands.EmojiNotFound):
            await self.send_error_embed(ctx, "Emoji Not Found", f"Emoji `{error.argument}` not found.", delete_after=5)
            return
        
        if isinstance(error, commands.PartialEmojiConversionFailure):
            await self.send_error_embed(ctx, "Invalid Emoji", "Please provide a valid emoji (custom or default).", delete_after=5)
            return
        
        if isinstance(error, commands.GuildNotFound):
            await self.send_error_embed(ctx, "Guild Not Found", "Server not found or I'm not in it.", delete_after=5)
            return
        
        if isinstance(error, commands.GuildChannelNotFound):
            await self.send_error_embed(ctx, "Channel Not Found", "That channel doesn't exist in this server.", delete_after=5)
            return
        
        if isinstance(error, commands.ThreadNotFound):
            await self.send_error_embed(ctx, "Thread Not Found", "That thread doesn't exist.", delete_after=5)
            return
        
        # ========== CHANNEL TYPE ERRORS ==========
        
        if isinstance(error, commands.PrivateMessageOnly):
            await self.send_error_embed(ctx, "DM Only Command", "This command can only be used in Direct Messages.", delete_after=5)
            return
        
        if isinstance(error, commands.NoPrivateMessage):
            await self.send_error_embed(ctx, "Server Only Command", "This command cannot be used in Direct Messages.", delete_after=5)
            return
        
        if isinstance(error, commands.NSFWChannelRequired):
            await self.send_error_embed(ctx, "NSFW Only", "This command can only be used in NSFW channels.", delete_after=5)
            return
        
        if isinstance(error, commands.DMOnly):
            await self.send_error_embed(ctx, "DM Only", "This command can only be used in DMs.", delete_after=5)
            return
        
        # ========== DISABLED COMMANDS ==========
        
        if isinstance(error, commands.DisabledCommand):
            await self.send_error_embed(ctx, "Command Disabled", "This command is currently disabled.", delete_after=5)
            return
        
        # ========== CHECK FAILURES ==========
        
        if isinstance(error, commands.CheckFailure):
            # Already handled by specific check types above
            if not isinstance(error, (commands.MissingPermissions, commands.BotMissingPermissions, commands.NotOwner)):
                await self.send_error_embed(ctx, "Permission Denied", "You don't have permission to use this command.", delete_after=5)
            return
        
        # ========== HYBRID SPECIFIC ERRORS ==========
        
        if isinstance(error, commands.HybridCommandError):
            # Get the original error
            original = error.original if hasattr(error, 'original') else error
            if original != error:
                # Recurse with original error
                await self.on_command_error(ctx, original)
                return
        
        # ========== UNEXPECTED ERRORS (Log to console & optionally to modlog) ==========
        
        print(f"\n{'='*70}")
        print(f"[ERROR] UNHANDLED COMMAND ERROR")
        print(f"{'='*70}")
        print(f"[ERROR] Command: {ctx.command}")
        print(f"[ERROR] Author: {ctx.author} ({ctx.author.id})")
        print(f"[ERROR] Guild: {ctx.guild} ({ctx.guild.id if ctx.guild else 'DM'})")
        print(f"[ERROR] Channel: {ctx.channel}")
        print(f"[ERROR] Message: {ctx.message.content[:200]}")
        print(f"[ERROR] Error Type: {type(error).__name__}")
        print(f"[ERROR] Error Message: {str(error)[:200]}")
        print(f"[ERROR] Full Traceback:")
        traceback.print_exc()
        print(f"{'='*70}\n")
        
        # Try to log to modlog if possible
        try:
            if hasattr(self.bot, 'logging') and self.bot.logging and ctx.guild:
                await self.bot.logging.log_error(
                    guild_id=ctx.guild.id,
                    error_type=type(error).__name__,
                    error_message=str(error)[:500],
                    command=ctx.command.qualified_name if ctx.command else None,
                    user=ctx.author
                )
        except Exception:
            pass
        
        # Send generic error to user
        await self.send_error_embed(
            ctx, 
            "Unexpected Error", 
            "An unexpected error occurred. The developers have been notified.\n\nPlease try again later.",
            delete_after=10
        )

    @commands.Cog.listener()
    async def on_app_command_error(self, interaction: discord.Interaction, error: discord.app_commands.AppCommandError):
        """Handle slash command errors"""
        
        # ========== PERMISSION ERRORS ==========
        
        if isinstance(error, discord.app_commands.MissingPermissions):
            perms = ", ".join(error.missing_permissions).replace("_", " ").title()
            await self.send_error_embed(interaction, "Missing Permissions", f"You need: {perms}")
            return
        
        if isinstance(error, discord.app_commands.BotMissingPermissions):
            perms = ", ".join(error.missing_permissions).replace("_", " ").title()
            await self.send_error_embed(interaction, "Bot Missing Permissions", f"I need: {perms}\n\nPlease check my role permissions.")
            return
        
        if isinstance(error, discord.app_commands.MissingRole):
            await self.send_error_embed(interaction, "Missing Role", f"You need the role: {error.missing_role}")
            return
        
        if isinstance(error, discord.app_commands.MissingAnyRole):
            roles = ", ".join(error.missing_roles)
            await self.send_error_embed(interaction, "Missing Role", f"You need one of these roles: {roles}")
            return
        
        # ========== COOLDOWN ERRORS ==========
        
        if isinstance(error, discord.app_commands.CommandOnCooldown):
            await self.send_error_embed(
                interaction, 
                "Command on Cooldown", 
                f"Try again in {error.retry_after:.1f} seconds."
            )
            return
        
        # ========== ARGUMENT ERRORS ==========
        
        if isinstance(error, discord.app_commands.MissingAnyArgument):
            await self.send_error_embed(interaction, "Missing Argument", "Please provide all required arguments.")
            return
        
        if isinstance(error, discord.app_commands.TransformerError):
            await self.send_error_embed(interaction, "Invalid Argument", str(error))
            return
        
        if isinstance(error, discord.app_commands.TranslationError):
            await self.send_error_embed(interaction, "Translation Error", "There was an error processing your input.")
            return
        
        if isinstance(error, discord.app_commands.CommandSignatureMismatchError):
            await self.send_error_embed(interaction, "Command Error", "Command signature mismatch. Please update the bot.")
            return
        
        # ========== NOT FOUND ERRORS ==========
        
        if isinstance(error, discord.app_commands.ChannelNotFound):
            await self.send_error_embed(interaction, "Channel Not Found", "That channel doesn't exist.")
            return
        
        if isinstance(error, discord.app_commands.MemberNotFound):
            await self.send_error_embed(interaction, "Member Not Found", "That member wasn't found in this server.")
            return
        
        if isinstance(error, discord.app_commands.RoleNotFound):
            await self.send_error_embed(interaction, "Role Not Found", "That role doesn't exist.")
            return
        
        if isinstance(error, discord.app_commands.UserNotFound):
            await self.send_error_embed(interaction, "User Not Found", "That user doesn't exist.")
            return
        
        if isinstance(error, discord.app_commands.MessageNotFound):
            await self.send_error_embed(interaction, "Message Not Found", "That message doesn't exist.")
            return
        
        if isinstance(error, discord.app_commands.EmojiNotFound):
            await self.send_error_embed(interaction, "Emoji Not Found", "That emoji doesn't exist.")
            return
        
        if isinstance(error, discord.app_commands.ThreadNotFound):
            await self.send_error_embed(interaction, "Thread Not Found", "That thread doesn't exist.")
            return
        
        # ========== CHECK FAILURES ==========
        
        if isinstance(error, discord.app_commands.CheckFailure):
            if isinstance(error, discord.app_commands.NoPrivateMessage):
                await self.send_error_embed(interaction, "Server Only", "This command cannot be used in Direct Messages.")
            elif isinstance(error, discord.app_commands.NSFWChannelRequired):
                await self.send_error_embed(interaction, "NSFW Only", "This command can only be used in NSFW channels.")
            else:
                await self.send_error_embed(interaction, "Permission Denied", "You don't have permission to use this command.")
            return
        
        # ========== COMMAND NOT FOUND ==========
        
        if isinstance(error, discord.app_commands.CommandNotFound):
            await self.send_error_embed(interaction, "Command Not Found", "That command doesn't exist. Use /help")
            return
        
        # ========== UNEXPECTED ERRORS ==========
        
        print(f"\n{'='*70}")
        print(f"[ERROR] UNHANDLED SLASH COMMAND ERROR")
        print(f"{'='*70}")
        print(f"[ERROR] Command: {interaction.command.name if interaction.command else 'Unknown'}")
        print(f"[ERROR] User: {interaction.user} ({interaction.user.id})")
        print(f"[ERROR] Guild: {interaction.guild} ({interaction.guild.id if interaction.guild else 'DM'})")
        print(f"[ERROR] Channel: {interaction.channel}")
        print(f"[ERROR] Error Type: {type(error).__name__}")
        print(f"[ERROR] Error Message: {str(error)[:200]}")
        print(f"[ERROR] Full Traceback:")
        traceback.print_exc()
        print(f"{'='*70}\n")
        
        # Try to log to modlog
        try:
            if hasattr(self.bot, 'logging') and self.bot.logging and interaction.guild:
                await self.bot.logging.log_error(
                    guild_id=interaction.guild.id,
                    error_type=type(error).__name__,
                    error_message=str(error)[:500],
                    command=interaction.command.name if interaction.command else None,
                    user=interaction.user
                )
        except Exception:
            pass
        
        # Send generic error
        await self.send_error_embed(
            interaction, 
            "Unexpected Error", 
            "An unexpected error occurred. Please try again later."
        )

    @commands.Cog.listener()
    async def on_error(self, event_method: str, *args, **kwargs):
        """Handle unhandled event errors"""
        print(f"\n{'='*70}")
        print(f"[ERROR] UNHANDLED EVENT ERROR")
        print(f"{'='*70}")
        print(f"[ERROR] Event: {event_method}")
        print(f"[ERROR] Args: {args[:3]}")  # Limit to first 3 args
        print(f"[ERROR] Full Traceback:")
        traceback.print_exc()
        print(f"{'='*70}\n")


async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    await bot.add_cog(ErrorHandler(bot))
    print("✅ Error handler cog loaded")