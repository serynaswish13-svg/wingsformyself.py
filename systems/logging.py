import discord
from discord.ext import commands
from systems.database import Database
from datetime import datetime
from typing import Optional, Dict, Any, List, Union
import asyncio

# ========== COLORS (if config.Colors doesn't exist, fallback) ==========
try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2b2d31
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c
        INFO = 0x5865f2
        JAIL = 0x9b59b6
        VC = 0x95a5a6
        FORMS = 0x3498db
        MOD = 0x2c3e50


class LoggingSystem:
    """Centralized logging system for all moderation and event logs"""
    
    def __init__(self, bot):
        self.bot = bot
        self._modlog_cache: Dict[int, Optional[int]] = {}  # Cache modlog channels
        self._case_cache: Dict[int, int] = {}  # Cache case numbers
        self._pending_logs: List[Dict] = []  # Batch logging for high volume
        self._batch_lock = asyncio.Lock()
        self._log_queue = asyncio.Queue()
        self._worker_task: Optional[asyncio.Task] = None

    async def setup(self):
        """Initialize logging system and start background worker"""
        self._worker_task = asyncio.create_task(self._process_log_queue())
        print("✅ Logging system initialized")

    async def close(self):
        """Clean shutdown of logging system"""
        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
        
        # Flush any pending logs
        if self._pending_logs:
            await self._flush_logs()

    async def _get_modlog_channel(self, guild_id: int) -> Optional[discord.TextChannel]:
        """Get the moderation log channel for a guild with caching"""
        # Check cache first
        if guild_id in self._modlog_cache:
            channel_id = self._modlog_cache[guild_id]
            if channel_id:
                channel = self.bot.get_channel(channel_id)
                if channel:
                    return channel
                else:
                    # Channel doesn't exist, remove from cache
                    del self._modlog_cache[guild_id]
        
        # Fetch from database
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT modlog_channel FROM guild_config WHERE guild_id = ?",
                (guild_id,)
            )
            
            channel_id = config['modlog_channel'] if config and config.get('modlog_channel') else None
            
            # Cache the result (even None to avoid repeated queries)
            self._modlog_cache[guild_id] = channel_id
            
            if channel_id:
                return self.bot.get_channel(channel_id)
            return None
            
        except Exception as e:
            print(f"Error getting modlog channel: {e}")
            return None
        finally:
            await db.close()

    async def _get_case_number(self, guild_id: int) -> int:
        """Get next case number for moderation logs with caching"""
        # Check cache
        if guild_id in self._case_cache:
            self._case_cache[guild_id] += 1
            return self._case_cache[guild_id]
        
        db = Database()
        try:
            count = await db.fetchval(
                "SELECT COUNT(*) FROM modlogs WHERE guild_id = ?",
                (guild_id,)
            )
            next_case = (count or 0) + 1
            self._case_cache[guild_id] = next_case
            return next_case
        except Exception as e:
            print(f"Error getting case number: {e}")
            return 1
        finally:
            await db.close()

    def _get_action_color(self, action: str) -> int:
        """Get color for different moderation actions"""
        colors = {
            "ban": Colors.ERROR,
            "hardban": Colors.ERROR,
            "unban": Colors.SUCCESS,
            "softban": Colors.WARNING,
            "kick": Colors.WARNING,
            "mute": Colors.INFO,
            "unmute": Colors.SUCCESS,
            "timeout": Colors.INFO,
            "warn": Colors.WARNING,
            "jail": Colors.JAIL,
            "unjail": Colors.SUCCESS,
            "rmute": Colors.INFO,
            "imute": Colors.INFO,
            "channel_mute": Colors.WARNING,
            "channel_unmute": Colors.SUCCESS,
            "voice_mute": Colors.INFO,
            "voice_unmute": Colors.SUCCESS,
            "nickname": Colors.INFO,
            "role_add": Colors.SUCCESS,
            "role_remove": Colors.WARNING,
        }
        return colors.get(action.lower(), Colors.PRIMARY)

    async def _send_embed(self, channel: discord.TextChannel, embed: discord.Embed) -> bool:
        """Safely send an embed with error handling"""
        try:
            await channel.send(embed=embed)
            return True
        except discord.Forbidden:
            print(f"Cannot send to {channel.name}: Missing permissions")
            return False
        except Exception as e:
            print(f"Error sending log: {e}")
            return False

    async def _queue_log(self, log_data: Dict):
        """Queue a log for batch processing"""
        await self._log_queue.put(log_data)

    async def _process_log_queue(self):
        """Background worker to process queued logs"""
        while True:
            try:
                # Process logs in batches every 2 seconds
                batch = []
                try:
                    # Wait for first log
                    log_data = await asyncio.wait_for(self._log_queue.get(), timeout=2.0)
                    batch.append(log_data)
                    
                    # Collect more logs for batching
                    while len(batch) < 10:
                        try:
                            log_data = await asyncio.wait_for(self._log_queue.get(), timeout=0.5)
                            batch.append(log_data)
                        except asyncio.TimeoutError:
                            break
                            
                except asyncio.TimeoutError:
                    pass
                
                # Process batch
                if batch:
                    await self._process_batch(batch)
                    
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"Log queue error: {e}")

    async def _process_batch(self, batch: List[Dict]):
        """Process a batch of logs"""
        for log in batch:
            if log['type'] == 'mod_action':
                await self._send_mod_action(log['data'])
            elif log['type'] == 'event':
                await self._send_event(log['data'])
            # Add more types as needed

    async def _flush_logs(self):
        """Flush all pending logs"""
        async with self._batch_lock:
            if self._pending_logs:
                await self._process_batch(self._pending_logs)
                self._pending_logs.clear()

    async def log_mod_action(
        self, 
        guild: discord.Guild, 
        action: str, 
        user: Union[discord.User, discord.Member], 
        moderator: Union[discord.User, discord.Member], 
        reason: str = None, 
        duration: str = None
    ):
        """Log a moderation action (ban, kick, mute, etc.)"""
        channel = await self._get_modlog_channel(guild.id)
        if not channel:
            return

        case_num = await self._get_case_number(guild.id)
        
        embed = discord.Embed(
            color=self._get_action_color(action),
            timestamp=datetime.utcnow()
        )
        embed.set_author(name=f"{action.upper()} | {user}", icon_url=user.display_avatar.url)
        embed.add_field(name="User", value=f"{user.mention} (`{user.id}`)", inline=True)
        embed.add_field(name="Moderator", value=f"{moderator.mention} (`{moderator.id}`)", inline=True)
        embed.add_field(name="Case", value=f"#{case_num}", inline=True)
        
        if reason:
            embed.add_field(name="Reason", value=f"```\n{reason[:1024]}\n```", inline=False)
        if duration:
            embed.add_field(name="Duration", value=f"```\n{duration}\n```", inline=False)
        
        embed.set_footer(text=f"User ID: {user.id}")
        
        await self._send_embed(channel, embed)

        # Save to database
        db = Database()
        try:
            await db.execute(
                "INSERT INTO modlogs (guild_id, user_id, moderator_id, action, reason, duration) VALUES (?, ?, ?, ?, ?, ?)",
                (guild.id, user.id, moderator.id, action, reason, duration)
            )
        except Exception as e:
            print(f"Error saving modlog: {e}")
        finally:
            await db.close()

    async def log_event(self, guild: discord.Guild, event_type: str, message: str, color: int = None):
        """Log general events (role changes, nickname changes, etc.)"""
        channel = await self._get_modlog_channel(guild.id)
        if not channel:
            return
        
        embed = discord.Embed(
            description=f"```\n{message[:1500]}\n```",
            color=color or Colors.INFO,
            timestamp=datetime.utcnow()
        )
        embed.set_author(name=event_type)
        
        await self._send_embed(channel, embed)

    async def log_error(
        self, 
        error_type: str, 
        error_message: str, 
        guild_id: int = None, 
        command: str = None, 
        user: discord.User = None
    ):
        """Log errors to the modlog channel"""
        if not guild_id:
            # Log to console only
            print(f"[ERROR] {error_type}: {error_message}")
            return
            
        channel = await self._get_modlog_channel(guild_id)
        if not channel:
            print(f"[ERROR] [{guild_id}] {error_type}: {error_message}")
            return
        
        embed = discord.Embed(
            title=f"❌ Error: {error_type}",
            description=f"```py\n{error_message[:1900]}\n```",
            color=Colors.ERROR,
            timestamp=datetime.utcnow()
        )
        if command:
            embed.add_field(name="Command", value=f"```\n{command[:500]}\n```", inline=False)
        if user:
            embed.add_field(name="User", value=f"{user.mention} (`{user.id}`)", inline=False)
        
        await self._send_embed(channel, embed)
        print(f"[ERROR] [{guild_id}] {error_type}: {error_message}")

    async def log_voice(self, guild: discord.Guild, user: discord.Member, channel: discord.VoiceChannel, action: str):
        """Log voice channel actions (join, leave, move, etc.)"""
        # Save to database
        db = Database()
        try:
            await db.execute(
                "INSERT INTO vc_logs (guild_id, user_id, channel_id, action) VALUES (?, ?, ?, ?)",
                (guild.id, user.id, channel.id, action)
            )
        except Exception as e:
            print(f"Error saving voice log: {e}")
        finally:
            await db.close()
        
        # Send to modlog if configured
        channel_obj = await self._get_modlog_channel(guild.id)
        if channel_obj:
            embed = discord.Embed(
                description=f"🎤 {user.mention} **{action}** {channel.mention}",
                color=Colors.VC,
                timestamp=datetime.utcnow()
            )
            embed.set_author(name="Voice Activity", icon_url=user.display_avatar.url)
            await self._send_embed(channel_obj, embed)

    async def log_webhook(
        self, 
        guild: discord.Guild, 
        webhook: discord.Webhook, 
        user: discord.User, 
        channel: discord.TextChannel, 
        content: str
    ):
        """Log webhook usage"""
        db = Database()
        try:
            await db.execute(
                "INSERT INTO webhook_logs (webhook_id, webhook_name, user_id, channel_id, message_content) VALUES (?, ?, ?, ?, ?)",
                (webhook.id, webhook.name, user.id, channel.id, content[:1000] if content else None)
            )
        except Exception as e:
            print(f"Error saving webhook log: {e}")
        finally:
            await db.close()

    async def log_message_event(
        self, 
        guild: discord.Guild, 
        event_type: str, 
        message: discord.Message, 
        before: discord.Message = None
    ):
        """Log message edits and deletions"""
        channel_obj = await self._get_modlog_channel(guild.id)
        if not channel_obj:
            return
        
        if event_type == "delete":
            embed = discord.Embed(
                title="🗑️ Message Deleted",
                color=Colors.WARNING,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Author", value=f"{message.author.mention} (`{message.author.id}`)", inline=True)
            embed.add_field(name="Channel", value=message.channel.mention, inline=True)
            
            if message.content and message.content.strip():
                embed.add_field(name="Content", value=f"```\n{message.content[:1024]}\n```", inline=False)
            else:
                embed.add_field(name="Content", value="*No text content*", inline=False)
            
            # Add attachments if any
            if message.attachments:
                attach_list = "\n".join([f"📎 {a.filename}" for a in message.attachments[:5]])
                embed.add_field(name="Attachments", value=f"```\n{attach_list}\n```", inline=False)
        
        elif event_type == "edit" and before:
            embed = discord.Embed(
                title="✏️ Message Edited",
                color=Colors.INFO,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Author", value=f"{message.author.mention} (`{message.author.id}`)", inline=True)
            embed.add_field(name="Channel", value=message.channel.mention, inline=True)
            embed.add_field(name="Before", value=f"```\n{(before.content or '*No content*')[:1024]}\n```", inline=False)
            embed.add_field(name="After", value=f"```\n{(message.content or '*No content*')[:1024]}\n```", inline=False)
            
            # Save to database
            db = Database()
            try:
                await db.execute(
                    "INSERT INTO message_edits (channel_id, message_id, author_id, old_content, new_content) VALUES (?, ?, ?, ?, ?)",
                    (message.channel.id, message.id, message.author.id, before.content, message.content)
                )
            except Exception as e:
                print(f"Error saving message edit: {e}")
            finally:
                await db.close()
        else:
            return
        
        embed.set_footer(text=f"Message ID: {message.id}")
        await self._send_embed(channel_obj, embed)

    async def log_form_submission(
        self, 
        guild: discord.Guild, 
        form_name: str, 
        user: discord.User, 
        responses: Dict[str, str], 
        log_channel_id: int
    ) -> Optional[int]:
        """Log form submissions to the designated channel"""
        channel = self.bot.get_channel(log_channel_id)
        if not channel:
            return None
        
        embed = discord.Embed(
            title=f"📝 Form: {form_name}",
            color=Colors.FORMS,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Submitted by", value=f"{user.mention} (`{user.id}`)", inline=False)
        
        # Truncate long responses
        for i, (question, answer) in enumerate(list(responses.items())[:10], 1):
            answer_text = str(answer)[:1024] if answer else "No answer"
            embed.add_field(
                name=f"Q{i}: {question[:100]}",
                value=answer_text,
                inline=False
            )
        
        if len(responses) > 10:
            embed.set_footer(text=f"+ {len(responses) - 10} more questions")
        
        embed.set_thumbnail(url=user.display_avatar.url)
        
        try:
            msg = await channel.send(embed=embed)
            
            # Add reaction buttons for approve/deny
            await msg.add_reaction("✅")
            await msg.add_reaction("❌")
            
            return msg.id
        except Exception as e:
            print(f"Error sending form log: {e}")
            return None

    async def log_join_leave(self, guild: discord.Guild, member: discord.Member, event_type: str):
        """Log member join/leave events"""
        channel = await self._get_modlog_channel(guild.id)
        if not channel:
            return
        
        color = Colors.SUCCESS if event_type == "join" else Colors.ERROR
        title = "📥 Member Joined" if event_type == "join" else "📤 Member Left"
        emoji = "🟢" if event_type == "join" else "🔴"
        
        embed = discord.Embed(
            title=f"{emoji} {title}",
            color=color,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="User", value=f"{member.mention} (`{member.id}`)", inline=True)
        embed.add_field(name="Account Created", value=member.created_at.strftime("%b %d, %Y • %H:%M"), inline=True)
        
        if event_type == "join":
            embed.add_field(name="Member Count", value=f"`{guild.member_count}`", inline=True)
        
        embed.set_thumbnail(url=member.display_avatar.url)
        await self._send_embed(channel, embed)

    async def log_channel_event(
        self, 
        guild: discord.Guild, 
        channel: Union[discord.TextChannel, discord.VoiceChannel], 
        event_type: str, 
        moderator: discord.Member = None
    ):
        """Log channel creation/deletion"""
        channel_obj = await self._get_modlog_channel(guild.id)
        if not channel_obj:
            return
        
        title = "📝 Channel Created" if event_type == "create" else "🗑️ Channel Deleted"
        color = Colors.SUCCESS if event_type == "create" else Colors.ERROR
        
        embed = discord.Embed(title=title, color=color, timestamp=datetime.utcnow())
        embed.add_field(name="Channel", value=f"{channel.mention} (`{channel.name}`)", inline=True)
        embed.add_field(name="Type", value=type(channel).__name__.replace("Channel", ""), inline=True)
        embed.add_field(name="ID", value=f"`{channel.id}`", inline=True)
        
        if moderator:
            embed.add_field(name="Moderator", value=f"{moderator.mention} (`{moderator.id}`)", inline=True)
        
        await self._send_embed(channel_obj, embed)

    async def log_role_event(
        self, 
        guild: discord.Guild, 
        role: discord.Role, 
        event_type: str, 
        moderator: discord.Member = None
    ):
        """Log role creation/deletion"""
        channel = await self._get_modlog_channel(guild.id)
        if not channel:
            return
        
        title = "🏷️ Role Created" if event_type == "create" else "🗑️ Role Deleted"
        color = Colors.SUCCESS if event_type == "create" else Colors.ERROR
        
        embed = discord.Embed(title=title, color=color, timestamp=datetime.utcnow())
        embed.add_field(name="Role", value=f"{role.mention} (`{role.name}`)", inline=True)
        embed.add_field(name="Color", value=str(role.color), inline=True)
        embed.add_field(name="ID", value=f"`{role.id}`", inline=True)
        
        if moderator:
            embed.add_field(name="Moderator", value=f"{moderator.mention} (`{moderator.id}`)", inline=True)
        
        await self._send_embed(channel, embed)

    async def log_bulk_delete(
        self, 
        guild: discord.Guild, 
        channel: discord.TextChannel, 
        message_count: int, 
        messages: List[discord.Message]
    ):
        """Log bulk message deletions (purge)"""
        channel_obj = await self._get_modlog_channel(guild.id)
        if not channel_obj:
            return
        
        embed = discord.Embed(
            title="🗑️ Bulk Messages Deleted",
            color=Colors.WARNING,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Channel", value=channel.mention, inline=True)
        embed.add_field(name="Message Count", value=f"`{message_count}`", inline=True)
        
        # Show sample of deleted messages
        if messages:
            sample_lines = []
            for m in messages[:5]:
                author = m.author.name[:20]
                content = (m.content or "[No text]")[:50]
                sample_lines.append(f"{author}: {content}")
            sample = "\n".join(sample_lines)
            embed.add_field(name="Sample (up to 5)", value=f"```\n{sample}\n```", inline=False)
        
        await self._send_embed(channel_obj, embed)


# ========== LOGGING COG ==========
class Logging(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.logging_system: Optional[LoggingSystem] = None

    async def cog_load(self):
        """Called when cog is loaded"""
        self.logging_system = self.bot.logging
        if self.logging_system:
            await self.logging_system.setup()

    async def cog_unload(self):
        """Called when cog is unloaded"""
        if self.logging_system:
            await self.logging_system.close()

    @commands.group(name="log", invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def log(self, ctx: commands.Context):
        """Logging system commands - ,,log setup, ,,log channel, ,,log toggle"""
        embed = discord.Embed(
            title="🍃 Logging Commands",
            description="```\n,,log setup          - Setup logging system\n,,log channel #channel - Set modlog channel\n,,log status          - Show current logging status\n\nLog Types:\nmod, join, leave, voice, message, channel, role, error\n```",
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        await ctx.send(embed=embed, ephemeral=True)

    @log.command(name="setup")
    @commands.has_permissions(administrator=True)
    async def log_setup(self, ctx: commands.Context, channel: discord.TextChannel = None):
        """Setup the logging system - ,,log setup #channel"""
        await ctx.defer(ephemeral=True)
        
        db = Database()
        
        try:
            if not channel:
                # Create a new channel if none provided
                overwrites = {
                    ctx.guild.default_role: discord.PermissionOverwrite(read_messages=False, send_messages=False),
                    ctx.guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True, manage_webhooks=True)
                }
                channel = await ctx.guild.create_text_channel(
                    name="mod-logs",
                    overwrites=overwrites,
                    topic="🍃 Moderation logs will appear here",
                    reason="Auto-created for logging system"
                )
                await ctx.send(f"✅ Created log channel: {channel.mention}", ephemeral=True)
            
            # Save to database
            await db.execute("""
                INSERT INTO guild_config (guild_id, modlog_channel) 
                VALUES (?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET modlog_channel = excluded.modlog_channel
            """, (ctx.guild.id, channel.id))
            
            # Clear cache
            if self.logging_system:
                self.logging_system._modlog_cache[ctx.guild.id] = channel.id
            
            embed = discord.Embed(
                title="🍃 Logging System Setup Complete",
                description=f"**Log Channel:** {channel.mention}\n\nNow logging:\n• Moderation actions\n• Message edits/deletes\n• Voice activity\n• Join/leave events\n• Channel/role changes",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            
            # Send test log
            test_embed = discord.Embed(
                title="Logging System Active",
                description="```\n✅ Moderation logs will appear here\n```",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            await channel.send(embed=test_embed)
            
            await ctx.send(embed=embed, ephemeral=True)
            
        except Exception as e:
            await ctx.send(f"❌ Error setting up logging: {e}", ephemeral=True)
        finally:
            await db.close()

    @log.command(name="channel")
    @commands.has_permissions(administrator=True)
    async def log_channel(self, ctx: commands.Context, channel: discord.TextChannel):
        """Set the moderation log channel - ,,log channel #channel"""
        db = Database()
        try:
            await db.execute("""
                INSERT INTO guild_config (guild_id, modlog_channel) 
                VALUES (?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET modlog_channel = excluded.modlog_channel
            """, (ctx.guild.id, channel.id))
            
            # Clear cache
            if self.logging_system:
                self.logging_system._modlog_cache[ctx.guild.id] = channel.id
            
            await ctx.send(f"🍃 Modlog channel set to {channel.mention}", ephemeral=True)
        except Exception as e:
            await ctx.send(f"❌ Error: {e}", ephemeral=True)
        finally:
            await db.close()

    @log.command(name="status")
    @commands.has_permissions(administrator=True)
    async def log_status(self, ctx: commands.Context):
        """Show current logging status"""
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT modlog_channel FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            if config and config.get('modlog_channel'):
                channel = ctx.guild.get_channel(config['modlog_channel'])
                channel_status = channel.mention if channel else "❌ Channel not found"
                channel_id_text = f" (`{config['modlog_channel']}`)"
            else:
                channel_status = "Not set"
                channel_id_text = ""
            
            embed = discord.Embed(
                title="🍃 Logging Status",
                description=f"**Modlog Channel:** {channel_status}{channel_id_text}\n\n**Active Logs:**\n✅ Moderation Actions\n✅ Message Edits/Deletes\n✅ Voice Activity\n✅ Join/Leave\n✅ Channel/Role Changes",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            
            if not config or not config.get('modlog_channel'):
                embed.add_field(name="📌 Setup", value="Run `,,log setup #channel` to enable logging", inline=False)
            
            await ctx.send(embed=embed, ephemeral=True)
            
        except Exception as e:
            await ctx.send(f"❌ Error: {e}", ephemeral=True)
        finally:
            await db.close()


# ========== SETUP FUNCTION ==========
async def setup(bot):
    """Setup function for cog loading"""
    # LoggingSystem is already created in main bot
    if not hasattr(bot, 'logging') or bot.logging is None:
        bot.logging = LoggingSystem(bot)
        await bot.logging.setup()
    
    await bot.add_cog(Logging(bot))