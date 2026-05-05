import discord
from discord.ext import commands
from systems.database import Database
from config import Colors, Emojis
from datetime import datetime

class LoggingSystem:
    """
    Central logging system for all bot actions.
    Logs to: modlog channel, server log channel, console
    """
    
    def __init__(self, bot):
        self.bot = bot
    
    async def get_modlog_channel(self, guild_id):
        """Get the modlog channel for a guild."""
        db = Database()
        config = await db.fetch(
            "SELECT modlog_channel FROM guild_config WHERE guild_id = ?",
            (guild_id,)
        )
        await db.close()
        if config and config[0]:
            return self.bot.get_channel(config[0])
        return None
    
    async def log_mod_action(self, guild, action, user, moderator, reason=None, duration=None, extra_fields=None):
        """Log a moderation action to the modlog channel."""
        channel = await self.get_modlog_channel(guild.id)
        if not channel:
            return
        
        embed = discord.Embed(
            color=self._get_action_color(action),
            timestamp=datetime.utcnow()
        )
        
        emoji = self._get_action_emoji(action)
        embed.set_author(name=f"{emoji} {action.upper()}", icon_url=guild.icon.url if guild.icon else None)
        
        embed.add_field(name="User", value=f"{user.mention}\n`{user.id}`", inline=True)
        embed.add_field(name="Moderator", value=f"{moderator.mention}\n`{moderator.id}`", inline=True)
        
        if reason:
            embed.add_field(name="Reason", value=reason, inline=False)
        if duration:
            embed.add_field(name="Duration", value=duration, inline=False)
        
        if extra_fields:
            for name, value in extra_fields.items():
                embed.add_field(name=name, value=value, inline=True)
        
        embed.set_thumbnail(url=user.display_avatar.url)
        embed.set_footer(text=f"Case # {await self._get_case_number(guild.id)}")
        
        await channel.send(embed=embed)
        
        # Also save to database
        db = Database()
        await db.execute(
            "INSERT INTO modlogs (guild_id, user_id, moderator_id, action, reason, duration) VALUES (?, ?, ?, ?, ?, ?)",
            (guild.id, user.id, moderator.id, action, reason, duration)
        )
        await db.close()
    
    async def log_event(self, guild, event_type, message, color=None):
        """Log a general event (joins, leaves, boosts, etc.)."""
        channel = await self.get_modlog_channel(guild.id)
        if not channel:
            return
        
        embed = discord.Embed(
            description=message,
            color=color or Colors.INFO,
            timestamp=datetime.utcnow()
        )
        embed.set_author(name=f"📋 {event_type}")
        
        await channel.send(embed=embed)
    
    async def log_error(self, guild, error_type, error_message, command=None, user=None):
        """Log an error."""
        channel = await self.get_modlog_channel(guild.id)
        if not channel:
            return
        
        embed = discord.Embed(
            title=f"❌ Error: {error_type}",
            description=f"```{error_message[:1900]}```",
            color=Colors.ERROR,
            timestamp=datetime.utcnow()
        )
        
        if command:
            embed.add_field(name="Command", value=command, inline=True)
        if user:
            embed.add_field(name="User", value=f"{user.mention} ({user.id})", inline=True)
        
        await channel.send(embed=embed)
        
        # Also print to console
        print(f"[ERROR] [{guild.name}] {error_type}: {error_message}")
    
    async def log_voice(self, guild, user, channel, action):
        """Log voice channel activity."""
        # Save to database
        db = Database()
        await db.execute(
            "INSERT INTO vc_logs (guild_id, user_id, channel_id, action) VALUES (?, ?, ?, ?)",
            (guild.id, user.id, channel.id, action)
        )
        await db.close()
        
        # Log to modlog if voice logging enabled
        channel_log = await self.get_modlog_channel(guild.id)
        if not channel_log:
            return
        
        action_emoji = {
            "join": "🎤",
            "leave": "👋",
            "move": "🔄",
            "mute": "🔇",
            "unmute": "🔊",
            "deafen": "🔉",
            "undeafen": "🔊",
            "stream_start": "🎥",
            "stream_stop": "🎥",
            "video_start": "📹",
            "video_stop": "📹",
        }
        
        emoji = action_emoji.get(action, "📋")
        
        embed = discord.Embed(
            description=f"{emoji} **{user.mention}** {action} in {channel.mention}",
            color=Colors.VC,
            timestamp=datetime.utcnow()
        )
        
        await channel_log.send(embed=embed)
    
    async def log_webhook(self, guild, webhook, user, channel, content):
        """Log webhook usage."""
        db = Database()
        await db.execute(
            "INSERT INTO webhook_logs (webhook_id, webhook_name, user_id, channel_id, message_content) VALUES (?, ?, ?, ?, ?)",
            (webhook.id, webhook.name, user.id, channel.id, content[:1000] if content else None)
        )
        await db.close()
    
    async def log_message_event(self, guild, event_type, message, before=None):
        """Log message edits and deletions."""
        channel = await self.get_modlog_channel(guild.id)
        if not channel:
            return
        
        if event_type == "delete":
            embed = discord.Embed(
                title="🗑️ Message Deleted",
                color=Colors.WARNING,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Author", value=f"{message.author.mention} ({message.author.id})", inline=True)
            embed.add_field(name="Channel", value=message.channel.mention, inline=True)
            if message.content:
                embed.add_field(name="Content", value=message.content[:1024] or "*No text content*", inline=False)
            embed.set_footer(text=f"Message ID: {message.id}")
        
        elif event_type == "edit" and before:
            embed = discord.Embed(
                title="✏️ Message Edited",
                color=Colors.INFO,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Author", value=f"{message.author.mention} ({message.author.id})", inline=True)
            embed.add_field(name="Channel", value=message.channel.mention, inline=True)
            embed.add_field(name="Before", value=before.content[:1024] or "*No text content*", inline=False)
            embed.add_field(name="After", value=message.content[:1024] or "*No text content*", inline=False)
            embed.set_footer(text=f"Message ID: {message.id}")
        
        else:
            return
        
        await channel.send(embed=embed)
    
    async def log_form_submission(self, guild, form_name, user, responses, log_channel_id):
        """Log a form submission to the form log channel."""
        channel = self.bot.get_channel(log_channel_id)
        if not channel:
            return
        
        embed = discord.Embed(
            title=f"📝 New Form Submission: {form_name}",
            color=Colors.FORMS,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Submitted By", value=f"{user.mention} ({user.id})", inline=False)
        
        for i, (question, answer) in enumerate(responses.items(), 1):
            embed.add_field(
                name=f"Q{i}: {question}",
                value=answer[:1024] if answer else "*No answer*",
                inline=False
            )
        
        embed.set_thumbnail(url=user.display_avatar.url)
        
        msg = await channel.send(embed=embed)
        await msg.add_reaction("✅")  # Approve
        await msg.add_reaction("❌")  # Deny
        
        return msg.id
    
    async def log_afk_trigger(self, guild, afk_user, trigger_user, channel, reason, since_time):
        """Log when someone pings an AFK user (optional, goes to modlog)."""
        channel_log = await self.get_modlog_channel(guild.id)
        if not channel_log:
            return
        
        embed = discord.Embed(
            description=f"💤 **{trigger_user.mention}** pinged AFK user **{afk_user.mention}** in {channel.mention}",
            color=Colors.INFO,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="AFK Reason", value=reason, inline=False)
        embed.add_field(name="AFK Since", value=f"<t:{int(since_time.timestamp())}:R>", inline=True)
        
        await channel_log.send(embed=embed)
    
    # Helper methods
    def _get_action_color(self, action):
        color_map = {
            "ban": Colors.ERROR,
            "hardban": Colors.ERROR,
            "softban": Colors.WARNING,
            "kick": Colors.WARNING,
            "mute": Colors.INFO,
            "unmute": Colors.SUCCESS,
            "warn": Colors.WARNING,
            "jail": Colors.JAIL,
            "unjail": Colors.SUCCESS,
            "unban": Colors.SUCCESS,
        }
        return color_map.get(action.lower(), Colors.PRIMARY)
    
    def _get_action_emoji(self, action):
        emoji_map = {
            "ban": Emojis.BAN,
            "hardban": Emojis.BAN,
            "softban": Emojis.KICK,
            "kick": Emojis.KICK,
            "mute": Emojis.MUTE,
            "unmute": Emojis.CHECK,
            "warn": Emojis.WARN,
            "jail": Emojis.JAIL,
            "unjail": Emojis.UNJAIL,
            "unban": Emojis.CHECK,
        }
        return emoji_map.get(action.lower(), "📋")
    
    async def _get_case_number(self, guild_id):
        db = Database()
        count = await db.fetch(
            "SELECT COUNT(*) FROM modlogs WHERE guild_id = ?",
            (guild_id,)
        )
        await db.close()
        return (count[0] if count else 0) + 1