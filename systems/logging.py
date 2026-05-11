import discord
from systems.database import Database
from config import Colors
from datetime import datetime

class LoggingSystem:
    def __init__(self, bot):
        self.bot = bot

    async def _modlog_channel(self, guild_id):
        """Get the moderation log channel for a guild"""
        db = Database()
        config = await db.fetch("SELECT modlog_channel FROM guild_config WHERE guild_id=?", (guild_id,))
        await db.close()
        if config and config[0]:
            return self.bot.get_channel(config[0])
        return None

    async def _case_number(self, guild_id):
        """Get next case number for moderation logs"""
        db = Database()
        count = await db.fetch("SELECT COUNT(*) FROM modlogs WHERE guild_id=?", (guild_id,))
        await db.close()
        return (count[0] if count else 0) + 1

    def _action_color(self, action):
        """Get color for different moderation actions"""
        colors = {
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
            "timeout": Colors.INFO,
            "rmute": Colors.INFO,
            "imute": Colors.INFO
        }
        return colors.get(action.lower(), Colors.PRIMARY)

    async def log_mod_action(self, guild, action, user, moderator, reason=None, duration=None):
        """Log a moderation action (ban, kick, mute, etc.)"""
        channel = await self._modlog_channel(guild.id)
        if not channel:
            return

        case_num = await self._case_number(guild.id)
        
        embed = discord.Embed(
            color=self._action_color(action),
            timestamp=datetime.utcnow()
        )
        embed.set_author(name=f"{action.upper()} | {user}")
        embed.add_field(name="User", value=f"{user.mention} ({user.id})", inline=True)
        embed.add_field(name="Moderator", value=f"{moderator.mention} ({moderator.id})", inline=True)
        embed.add_field(name="Case", value=f"#{case_num}", inline=True)
        
        if reason:
            embed.add_field(name="Reason", value=f"```\n{reason}\n```", inline=False)
        if duration:
            embed.add_field(name="Duration", value=f"```\n{duration}\n```", inline=False)
        
        embed.set_footer(text=f"ID: {user.id}")
        await channel.send(embed=embed)

        # Save to database
        db = Database()
        await db.execute(
            "INSERT INTO modlogs (guild_id, user_id, moderator_id, action, reason, duration) VALUES (?,?,?,?,?,?)",
            (guild.id, user.id, moderator.id, action, reason, duration)
        )
        await db.close()

    async def log_event(self, guild, event_type, message, color=None):
        """Log general events (role changes, nickname changes, etc.)"""
        channel = await self._modlog_channel(guild.id)
        if not channel:
            return
        
        embed = discord.Embed(
            description=f"```\n{message}\n```",
            color=color or Colors.INFO,
            timestamp=datetime.utcnow()
        )
        embed.set_author(name=event_type)
        await channel.send(embed=embed)

    async def log_error(self, guild, error_type, error_message, command=None, user=None):
        """Log errors to the modlog channel"""
        channel = await self._modlog_channel(guild.id)
        if not channel:
            return
        
        embed = discord.Embed(
            title=f"Error: {error_type}",
            description=f"```\n{error_message[:1900]}\n```",
            color=Colors.ERROR,
            timestamp=datetime.utcnow()
        )
        if command:
            embed.add_field(name="Command", value=f"```\n{command}\n```", inline=False)
        if user:
            embed.add_field(name="User", value=f"{user.mention} ({user.id})", inline=False)
        
        await channel.send(embed=embed)
        print(f"[ERROR] [{guild.name}] {error_type}: {error_message}")

    async def log_voice(self, guild, user, channel, action):
        """Log voice channel actions (join, leave, move, etc.)"""
        # Save to database
        db = Database()
        await db.execute(
            "INSERT INTO vc_logs (guild_id, user_id, channel_id, action) VALUES (?,?,?,?)",
            (guild.id, user.id, channel.id, action)
        )
        await db.close()
        
        # Send to modlog if configured
        channel_obj = await self._modlog_channel(guild.id)
        if channel_obj:
            embed = discord.Embed(
                description=f"{user.mention} {action} in {channel.mention}",
                color=Colors.VC,
                timestamp=datetime.utcnow()
            )
            embed.set_author(name="Voice Activity")
            await channel_obj.send(embed=embed)

    async def log_webhook(self, guild, webhook, user, channel, content):
        """Log webhook usage"""
        db = Database()
        await db.execute(
            "INSERT INTO webhook_logs (webhook_id, webhook_name, user_id, channel_id, message_content) VALUES (?,?,?,?,?)",
            (webhook.id, webhook.name, user.id, channel.id, content[:1000] if content else None)
        )
        await db.close()

    async def log_message_event(self, guild, event_type, message, before=None):
        """Log message edits and deletions"""
        channel_obj = await self._modlog_channel(guild.id)
        if not channel_obj:
            return
        
        if event_type == "delete":
            embed = discord.Embed(
                title="Message Deleted",
                color=Colors.WARNING,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Author", value=f"{message.author.mention} ({message.author.id})", inline=True)
            embed.add_field(name="Channel", value=message.channel.mention, inline=True)
            if message.content:
                embed.add_field(name="Content", value=f"```\n{message.content[:1024]}\n```", inline=False)
            
            # Add attachments if any
            if message.attachments:
                attach_list = "\n".join([f"- {a.filename}" for a in message.attachments[:5]])
                embed.add_field(name="Attachments", value=f"```\n{attach_list}\n```", inline=False)
        
        elif event_type == "edit" and before:
            embed = discord.Embed(
                title="Message Edited",
                color=Colors.INFO,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Author", value=f"{message.author.mention} ({message.author.id})", inline=True)
            embed.add_field(name="Channel", value=message.channel.mention, inline=True)
            embed.add_field(name="Before", value=f"```\n{before.content[:1024]}\n```", inline=False)
            embed.add_field(name="After", value=f"```\n{message.content[:1024]}\n```", inline=False)
        else:
            return
        
        embed.set_footer(text=f"Message ID: {message.id}")
        await channel_obj.send(embed=embed)

    async def log_form_submission(self, guild, form_name, user, responses, log_channel_id):
        """Log form submissions to the designated channel"""
        channel = self.bot.get_channel(log_channel_id)
        if not channel:
            return None
        
        embed = discord.Embed(
            title=f"Form: {form_name}",
            color=Colors.FORMS,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Submitted by", value=f"{user.mention} ({user.id})", inline=False)
        
        for i, (question, answer) in enumerate(list(responses.items())[:10], 1):
            embed.add_field(
                name=f"Q{i}: {question[:100]}",
                value=answer[:1024] or "No answer",
                inline=False
            )
        
        if len(responses) > 10:
            embed.set_footer(text=f"+ {len(responses) - 10} more questions")
        
        embed.set_thumbnail(url=user.display_avatar.url)
        msg = await channel.send(embed=embed)
        
        # Add reaction buttons for approve/deny
        await msg.add_reaction("✅")
        await msg.add_reaction("❌")
        
        return msg.id

    async def log_join_leave(self, guild, member, event_type):
        """Log member join/leave events"""
        channel = await self._modlog_channel(guild.id)
        if not channel:
            return
        
        color = Colors.SUCCESS if event_type == "join" else Colors.ERROR
        title = "Member Joined" if event_type == "join" else "Member Left"
        
        embed = discord.Embed(
            title=title,
            color=color,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="User", value=f"{member.mention} ({member.id})", inline=True)
        embed.add_field(name="Account Created", value=member.created_at.strftime("%b %d, %Y"), inline=True)
        
        if event_type == "join":
            embed.add_field(name="Member Count", value=f"```\n{guild.member_count}\n```", inline=True)
        
        embed.set_thumbnail(url=member.display_avatar.url)
        await channel.send(embed=embed)

    async def log_channel_event(self, guild, channel, event_type, moderator=None):
        """Log channel creation/deletion"""
        channel_obj = await self._modlog_channel(guild.id)
        if not channel_obj:
            return
        
        title = "Channel Created" if event_type == "create" else "Channel Deleted"
        color = Colors.SUCCESS if event_type == "create" else Colors.ERROR
        
        embed = discord.Embed(title=title, color=color, timestamp=datetime.utcnow())
        embed.add_field(name="Channel", value=f"{channel.mention} ({channel.name})", inline=True)
        embed.add_field(name="Type", value=type(channel).__name__, inline=True)
        
        if moderator:
            embed.add_field(name="Moderator", value=f"{moderator.mention} ({moderator.id})", inline=True)
        
        await channel_obj.send(embed=embed)

    async def log_role_event(self, guild, role, event_type, moderator=None):
        """Log role creation/deletion"""
        channel = await self._modlog_channel(guild.id)
        if not channel:
            return
        
        title = "Role Created" if event_type == "create" else "Role Deleted"
        color = Colors.SUCCESS if event_type == "create" else Colors.ERROR
        
        embed = discord.Embed(title=title, color=color, timestamp=datetime.utcnow())
        embed.add_field(name="Role", value=f"{role.mention} ({role.name})", inline=True)
        embed.add_field(name="Color", value=str(role.color), inline=True)
        
        if moderator:
            embed.add_field(name="Moderator", value=f"{moderator.mention} ({moderator.id})", inline=True)
        
        await channel.send(embed=embed)

    async def log_bulk_delete(self, guild, channel, message_count, messages):
        """Log bulk message deletions (purge)"""
        channel_obj = await self._modlog_channel(guild.id)
        if not channel_obj:
            return
        
        embed = discord.Embed(
            title="Bulk Messages Deleted",
            color=Colors.WARNING,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Channel", value=channel.mention, inline=True)
        embed.add_field(name="Message Count", value=f"```\n{message_count}\n```", inline=True)
        
        # Show sample of deleted messages
        if messages:
            sample = "\n".join([f"{m.author}: {m.content[:50]}" for m in messages[:5]])
            embed.add_field(name="Sample", value=f"```\n{sample}\n```", inline=False)
        
        await channel_obj.send(embed=embed)


# Global logging instance to be set by the bot
logging_system = None

async def setup(bot):
    global logging_system
    logging_system = LoggingSystem(bot)
    bot.logging = logging_system