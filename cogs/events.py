import discord
from discord.ext import commands
from systems.database import Database
from datetime import datetime
from typing import Optional, List, Dict, Any  # Added List import
import asyncio

# Try to import Colors, fallback if not available
try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2d8a4e
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c
        INFO = 0x5865f2


class Events(commands.Cog):
    """Event handlers for guild join/leave, member updates, voice tracking, and more"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._voice_session_cache: Dict[str, Any] = {}  # Cache for active voice sessions
        self._message_edit_buffer: Dict[int, Dict] = {}  # Buffer for message edits
        self._batch_lock = asyncio.Lock()

    async def cog_load(self):
        """Called when cog is loaded"""
        print("✅ Events cog loaded")

    # ========== GUILD EVENTS ==========
    
    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild):
        """Bot joined a new guild - setup default config and send welcome"""
        print(f"📥 Joined guild: {guild.name} ({guild.id})")
        
        db = Database()
        try:
            # Insert default guild config
            await db.execute(
                "INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)",
                (guild.id,)
            )
            
            # Find a suitable channel to send welcome message
            for channel in guild.text_channels:
                try:
                    if channel.permissions_for(guild.me).send_messages:
                        embed = discord.Embed(
                            title="🍃 WingsForMyself",
                            description="```\nThanks for inviting me!\nUse ,,help to get started.\n```",
                            color=Colors.PRIMARY
                        )
                        embed.add_field(
                            name="Quick Setup",
                            value="```\n,,modsetup     - Auto setup moderation\n,,vc setup     - Setup voice channels\n,,event welcome #welcome - Set welcome channel\n```",
                            inline=False
                        )
                        embed.set_footer(text="Dashboard: wingsformyself-py.onrender.com")
                        await channel.send(embed=embed)
                        break
                except Exception:
                    continue
                    
        except Exception as e:
            print(f"Error in on_guild_join: {e}")
        finally:
            await db.close()

    @commands.Cog.listener()
    async def on_guild_remove(self, guild: discord.Guild):
        """Bot was removed from a guild - cleanup database"""
        print(f"📤 Left guild: {guild.name} ({guild.id})")
        
        db = Database()
        try:
            # Clean up all guild-related data
            tables = [
                "guild_config", "guild_settings", "level_config", "vc_config",
                "welcome_config", "booster_config", "modlogs", "warnings",
                "sticky_messages", "autoresponders", "forms", "giveaways",
                "scheduled_messages", "fake_permissions", "reaction_roles"
            ]
            for table in tables:
                await db.execute(f"DELETE FROM {table} WHERE guild_id = ?", (guild.id,))
                
        except Exception as e:
            print(f"Error cleaning up guild data: {e}")
        finally:
            await db.close()

    # ========== MEMBER EVENTS ==========
    
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        """Member joined - check hardban, auto-role, and send welcome message"""
        if member.bot:
            return
        
        db = Database()
        try:
            # Check for hardban
            hardban = await db.fetchone(
                "SELECT reason FROM hardbans WHERE user_id = ? AND guild_id = ?",
                (member.id, member.guild.id)
            )
            if hardban:
                try:
                    await member.ban(reason=f"Hardbanned: {hardban.get('reason', 'No reason')}")
                    print(f"🔨 Hardbanned {member.name} from {member.guild.name}")
                    return
                except Exception as e:
                    print(f"Failed to hardban {member.id}: {e}")
            
            # Auto-role on join
            config = await db.fetchone(
                "SELECT welcome_channel, welcome_message, auto_role_id FROM guild_config WHERE guild_id = ?",
                (member.guild.id,)
            )
            
            # Send welcome message if configured
            if config and config.get('welcome_channel'):
                channel = member.guild.get_channel(config['welcome_channel'])
                if channel and config.get('welcome_message'):
                    try:
                        msg = self._format_welcome_message(config['welcome_message'], member)
                        await channel.send(msg)
                    except Exception as e:
                        print(f"Error sending welcome message: {e}")
            
            # Apply auto role
            if config and config.get('auto_role_id'):
                role = member.guild.get_role(config['auto_role_id'])
                if role:
                    try:
                        await member.add_roles(role, reason="Auto role on join")
                    except Exception as e:
                        print(f"Error applying auto role: {e}")
            
            # Log join event
            if hasattr(self.bot, 'logging') and self.bot.logging:
                await self.bot.logging.log_join_leave(member.guild, member, "join")
                
        except Exception as e:
            print(f"Error in on_member_join: {e}")
        finally:
            await db.close()

    def _format_welcome_message(self, message_template: str, member: discord.Member) -> str:
        """Format welcome message with placeholders"""
        replacements = {
            "{user.mention}": member.mention,
            "{user.name}": member.name,
            "{user.display_name}": member.display_name,
            "{server}": member.guild.name,
            "{membercount}": str(member.guild.member_count),
            "{user.id}": str(member.id),
            "{user.created_at}": member.created_at.strftime("%B %d, %Y")
        }
        for key, value in replacements.items():
            message_template = message_template.replace(key, value)
        return message_template

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        """Member left - send goodbye message"""
        if member.bot:
            return
        
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT goodbye_channel, goodbye_message FROM guild_config WHERE guild_id = ?",
                (member.guild.id,)
            )
            
            if config and config.get('goodbye_channel'):
                channel = member.guild.get_channel(config['goodbye_channel'])
                if channel and config.get('goodbye_message'):
                    try:
                        msg = self._format_goodbye_message(config['goodbye_message'], member)
                        await channel.send(msg)
                    except Exception as e:
                        print(f"Error sending goodbye message: {e}")
            
            # Log leave event
            if hasattr(self.bot, 'logging') and self.bot.logging:
                await self.bot.logging.log_join_leave(member.guild, member, "leave")
                
        except Exception as e:
            print(f"Error in on_member_remove: {e}")
        finally:
            await db.close()

    def _format_goodbye_message(self, message_template: str, member: discord.Member) -> str:
        """Format goodbye message with placeholders"""
        replacements = {
            "{user.mention}": member.mention,
            "{user.name}": member.name,
            "{user.display_name}": member.display_name,
            "{server}": member.guild.name
        }
        for key, value in replacements.items():
            message_template = message_template.replace(key, value)
        return message_template

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        """Log role and nickname changes"""
        if before.bot:
            return
        
        # Role changes
        if before.roles != after.roles:
            added = [r for r in after.roles if r not in before.roles and r.name != "@everyone"]
            removed = [r for r in before.roles if r not in after.roles and r.name != "@everyone"]
            
            for role in added:
                if hasattr(self.bot, 'logging') and self.bot.logging:
                    await self.bot.logging.log_event(
                        after.guild, "➕ Role Added", 
                        f"{role.mention} → {after.mention}"
                    )
            for role in removed:
                if hasattr(self.bot, 'logging') and self.bot.logging:
                    await self.bot.logging.log_event(
                        after.guild, "➖ Role Removed", 
                        f"{role.mention} ← {after.mention}"
                    )
        
        # Nickname changes
        if before.nick != after.nick:
            old_name = before.nick or before.name
            new_name = after.nick or after.name
            if hasattr(self.bot, 'logging') and self.bot.logging:
                await self.bot.logging.log_event(
                    after.guild, "✏️ Nickname Changed",
                    f"{after.mention}: `{old_name}` → `{new_name}`"
                )

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User):
        """Log member ban"""
        if hasattr(self.bot, 'logging') and self.bot.logging:
            await self.bot.logging.log_event(guild, "🔨 Member Banned", f"{user} ({user.id})")

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User):
        """Log member unban"""
        if hasattr(self.bot, 'logging') and self.bot.logging:
            await self.bot.logging.log_event(guild, "🔓 Member Unbanned", f"{user} ({user.id})")

    # ========== MESSAGE EVENTS ==========
    
    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        """Log message edits"""
        if before.author.bot or not before.guild:
            return
        
        if before.content == after.content:
            return
        
        if hasattr(self.bot, 'logging') and self.bot.logging:
            await self.bot.logging.log_message_event(before.guild, "edit", after, before)

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        """Log message deletions"""
        if message.author.bot or not message.guild:
            return
        
        if hasattr(self.bot, 'logging') and self.bot.logging:
            await self.bot.logging.log_message_event(message.guild, "delete", message)

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages: List[discord.Message]):
        """Log bulk message deletions (purge)"""
        if not messages or not messages[0].guild:
            return
        
        guild = messages[0].guild
        channel = messages[0].channel
        
        if hasattr(self.bot, 'logging') and self.bot.logging:
            await self.bot.logging.log_bulk_delete(guild, channel, len(messages), list(messages)[:5])

    # ========== VOICE STATE EVENTS ==========
    
    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        """Track voice activity and log voice state changes"""
        if member.bot:
            return
        
        guild = member.guild
        db = Database()
        now = datetime.utcnow()
        
        try:
            # User left voice channel
            if before.channel and not after.channel:
                # Find active session
                active = await db.fetchone(
                    """SELECT id, join_time FROM vc_activity 
                       WHERE guild_id = ? AND user_id = ? AND channel_id = ? AND leave_time IS NULL 
                       ORDER BY id DESC LIMIT 1""",
                    (guild.id, member.id, before.channel.id)
                )
                if active:
                    join_time = datetime.fromisoformat(active['join_time']) if isinstance(active['join_time'], str) else active['join_time']
                    duration = int((now - join_time).total_seconds())
                    await db.execute(
                        "UPDATE vc_activity SET leave_time = ?, duration = ? WHERE id = ?",
                        (now.isoformat(), duration, active['id'])
                    )
                
                # Log voice leave
                if hasattr(self.bot, 'logging') and self.bot.logging:
                    await self.bot.logging.log_voice(guild, member, before.channel, "left")
            
            # User joined voice channel
            elif not before.channel and after.channel:
                await db.execute(
                    "INSERT INTO vc_activity (guild_id, user_id, channel_id, join_time) VALUES (?, ?, ?, ?)",
                    (guild.id, member.id, after.channel.id, now.isoformat())
                )
                
                # Log voice join
                if hasattr(self.bot, 'logging') and self.bot.logging:
                    await self.bot.logging.log_voice(guild, member, after.channel, "joined")
            
            # User moved between voice channels
            elif before.channel and after.channel and before.channel.id != after.channel.id:
                # End previous session
                active = await db.fetchone(
                    """SELECT id, join_time FROM vc_activity 
                       WHERE guild_id = ? AND user_id = ? AND channel_id = ? AND leave_time IS NULL 
                       ORDER BY id DESC LIMIT 1""",
                    (guild.id, member.id, before.channel.id)
                )
                if active:
                    join_time = datetime.fromisoformat(active['join_time']) if isinstance(active['join_time'], str) else active['join_time']
                    duration = int((now - join_time).total_seconds())
                    await db.execute(
                        "UPDATE vc_activity SET leave_time = ?, duration = ? WHERE id = ?",
                        (now.isoformat(), duration, active['id'])
                    )
                
                # Start new session
                await db.execute(
                    "INSERT INTO vc_activity (guild_id, user_id, channel_id, join_time) VALUES (?, ?, ?, ?)",
                    (guild.id, member.id, after.channel.id, now.isoformat())
                )
                
                # Log voice move
                if hasattr(self.bot, 'logging') and self.bot.logging:
                    await self.bot.logging.log_voice(guild, member, after.channel, f"moved from {before.channel.name}")
            
            # Server mute/deafen changes
            if before.self_mute != after.self_mute:
                action = "self-muted" if after.self_mute else "self-unmuted"
                if hasattr(self.bot, 'logging') and self.bot.logging:
                    await self.bot.logging.log_voice(guild, member, after.channel or before.channel, action)
            
            if before.self_deaf != after.self_deaf:
                action = "self-deafened" if after.self_deaf else "self-undeafened"
                if hasattr(self.bot, 'logging') and self.bot.logging:
                    await self.bot.logging.log_voice(guild, member, after.channel or before.channel, action)
                    
        except Exception as e:
            print(f"Error in voice state update: {e}")
        finally:
            await db.close()

    # ========== CHANNEL & ROLE EVENTS ==========
    
    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel):
        """Log channel creation"""
        if hasattr(self.bot, 'logging') and self.bot.logging and channel.guild:
            await self.bot.logging.log_channel_event(channel.guild, channel, "create")

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel):
        """Log channel deletion"""
        if hasattr(self.bot, 'logging') and self.bot.logging and channel.guild:
            await self.bot.logging.log_channel_event(channel.guild, channel, "delete")

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role):
        """Log role creation"""
        if hasattr(self.bot, 'logging') and self.bot.logging:
            await self.bot.logging.log_role_event(role.guild, role, "create")

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        """Log role deletion"""
        if hasattr(self.bot, 'logging') and self.bot.logging:
            await self.bot.logging.log_role_event(role.guild, role, "delete")

    # ========== BOOSTER EVENTS ==========
    
    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        """Handle booster events (premium subscription changes)"""
        if before.bot:
            return
        
        # User started boosting
        if not before.premium_since and after.premium_since:
            # Send boost message if configured
            db = Database()
            try:
                config = await db.fetchone(
                    "SELECT boost_channel, boost_message FROM guild_config WHERE guild_id = ?",
                    (after.guild.id,)
                )
                
                if config and config.get('boost_channel'):
                    channel = after.guild.get_channel(config['boost_channel'])
                    if channel and config.get('boost_message'):
                        msg = self._format_boost_message(config['boost_message'], after)
                        await channel.send(msg)
                
                # Log boost event
                if hasattr(self.bot, 'logging') and self.bot.logging:
                    await self.bot.logging.log_event(
                        after.guild, "✨ Server Boosted",
                        f"{after.mention} just boosted the server!"
                    )
                    
            except Exception as e:
                print(f"Error handling boost: {e}")
            finally:
                await db.close()

    def _format_boost_message(self, message_template: str, member: discord.Member) -> str:
        """Format boost message with placeholders"""
        replacements = {
            "{user.mention}": member.mention,
            "{user.name}": member.name,
            "{server}": member.guild.name,
            "{boostcount}": str(member.guild.premium_subscription_count or 0),
            "{boosttier}": str(member.guild.premium_tier)
        }
        for key, value in replacements.items():
            message_template = message_template.replace(key, value)
        return message_template

    # ========== COMMAND GROUP ==========
    
    @commands.group(name="event", aliases=["events"], invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def event_group(self, ctx: commands.Context):
        """Configure welcome/goodbye/boost events"""
        embed = discord.Embed(
            title="🍃 Event Commands",
            description="```\n,,event welcome #channel [message]\n,,event goodbye #channel [message]\n,,event boost #channel [message]\n,,event test_welcome\n,,event test_goodbye\n,,event test_boost\n,,event disable_welcome\n,,event disable_goodbye\n,,event disable_boost\n,,event show\n```",
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        await ctx.send(embed=embed, ephemeral=True)

    @event_group.command(name="welcome")
    async def ev_welcome(self, ctx: commands.Context, channel: discord.TextChannel, *, message: str = None):
        """Set welcome channel and message"""
        db = Database()
        try:
            msg = message or "Welcome {user.mention} to {server}!"
            await db.execute(
                """INSERT INTO guild_config (guild_id, welcome_channel, welcome_message) 
                   VALUES (?, ?, ?)
                   ON CONFLICT(guild_id) DO UPDATE SET welcome_channel = excluded.welcome_channel, welcome_message = excluded.welcome_message""",
                (ctx.guild.id, channel.id, msg)
            )
            await ctx.send(f"✅ Welcome channel set to {channel.mention}", ephemeral=True)
        except Exception as e:
            await ctx.send(f"❌ Error: {e}", ephemeral=True)
        finally:
            await db.close()

    @event_group.command(name="goodbye")
    async def ev_goodbye(self, ctx: commands.Context, channel: discord.TextChannel, *, message: str = None):
        """Set goodbye channel and message"""
        db = Database()
        try:
            msg = message or "{user.name} left {server}."
            await db.execute(
                """INSERT INTO guild_config (guild_id, goodbye_channel, goodbye_message) 
                   VALUES (?, ?, ?)
                   ON CONFLICT(guild_id) DO UPDATE SET goodbye_channel = excluded.goodbye_channel, goodbye_message = excluded.goodbye_message""",
                (ctx.guild.id, channel.id, msg)
            )
            await ctx.send(f"✅ Goodbye channel set to {channel.mention}", ephemeral=True)
        except Exception as e:
            await ctx.send(f"❌ Error: {e}", ephemeral=True)
        finally:
            await db.close()

    @event_group.command(name="boost")
    async def ev_boost(self, ctx: commands.Context, channel: discord.TextChannel, *, message: str = None):
        """Set boost channel and message"""
        db = Database()
        try:
            msg = message or "{user.mention} boosted {server}!"
            await db.execute(
                """INSERT INTO guild_config (guild_id, boost_channel, boost_message) 
                   VALUES (?, ?, ?)
                   ON CONFLICT(guild_id) DO UPDATE SET boost_channel = excluded.boost_channel, boost_message = excluded.boost_message""",
                (ctx.guild.id, channel.id, msg)
            )
            await ctx.send(f"✅ Boost channel set to {channel.mention}", ephemeral=True)
        except Exception as e:
            await ctx.send(f"❌ Error: {e}", ephemeral=True)
        finally:
            await db.close()

    @event_group.command(name="test_welcome")
    async def ev_test_welcome(self, ctx: commands.Context):
        """Test welcome message"""
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT welcome_message FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            msg = config['welcome_message'] if config and config.get('welcome_message') else "Welcome {user.mention} to {server}!"
            formatted = self._format_welcome_message(msg, ctx.author)
            await ctx.send(formatted, ephemeral=True)
        except Exception as e:
            await ctx.send(f"❌ Error: {e}", ephemeral=True)
        finally:
            await db.close()

    @event_group.command(name="test_goodbye")
    async def ev_test_goodbye(self, ctx: commands.Context):
        """Test goodbye message"""
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT goodbye_message FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            msg = config['goodbye_message'] if config and config.get('goodbye_message') else "{user.name} left {server}."
            formatted = self._format_goodbye_message(msg, ctx.author)
            await ctx.send(formatted, ephemeral=True)
        except Exception as e:
            await ctx.send(f"❌ Error: {e}", ephemeral=True)
        finally:
            await db.close()

    @event_group.command(name="test_boost")
    async def ev_test_boost(self, ctx: commands.Context):
        """Test boost message"""
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT boost_message FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            msg = config['boost_message'] if config and config.get('boost_message') else "{user.mention} boosted {server}!"
            formatted = self._format_boost_message(msg, ctx.author)
            await ctx.send(formatted, ephemeral=True)
        except Exception as e:
            await ctx.send(f"❌ Error: {e}", ephemeral=True)
        finally:
            await db.close()

    @event_group.command(name="disable_welcome")
    async def ev_disable_welcome(self, ctx: commands.Context):
        """Disable welcome messages"""
        db = Database()
        try:
            await db.execute(
                "UPDATE guild_config SET welcome_channel = NULL, welcome_message = NULL WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            await ctx.send("✅ Welcome messages disabled.", ephemeral=True)
        except Exception as e:
            await ctx.send(f"❌ Error: {e}", ephemeral=True)
        finally:
            await db.close()

    @event_group.command(name="disable_goodbye")
    async def ev_disable_goodbye(self, ctx: commands.Context):
        """Disable goodbye messages"""
        db = Database()
        try:
            await db.execute(
                "UPDATE guild_config SET goodbye_channel = NULL, goodbye_message = NULL WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            await ctx.send("✅ Goodbye messages disabled.", ephemeral=True)
        except Exception as e:
            await ctx.send(f"❌ Error: {e}", ephemeral=True)
        finally:
            await db.close()

    @event_group.command(name="disable_boost")
    async def ev_disable_boost(self, ctx: commands.Context):
        """Disable boost messages"""
        db = Database()
        try:
            await db.execute(
                "UPDATE guild_config SET boost_channel = NULL, boost_message = NULL WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            await ctx.send("✅ Boost messages disabled.", ephemeral=True)
        except Exception as e:
            await ctx.send(f"❌ Error: {e}", ephemeral=True)
        finally:
            await db.close()

    @event_group.command(name="show")
    async def ev_show(self, ctx: commands.Context):
        """Show current event configuration"""
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT * FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            if not config:
                return await ctx.send("No events configured.", ephemeral=True)
            
            embed = discord.Embed(
                title="🍃 Event Configuration",
                description=f"```\n{ctx.guild.name}\n```",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            
            welcome_ch = ctx.guild.get_channel(config['welcome_channel']) if config.get('welcome_channel') else None
            goodbye_ch = ctx.guild.get_channel(config['goodbye_channel']) if config.get('goodbye_channel') else None
            boost_ch = ctx.guild.get_channel(config['boost_channel']) if config.get('boost_channel') else None
            
            embed.add_field(
                name="🎉 Welcome",
                value=f"Channel: {welcome_ch.mention if welcome_ch else '❌ Not set'}\nMessage: `{(config.get('welcome_message', 'Default') or 'Default')[:60]}`",
                inline=False
            )
            embed.add_field(
                name="👋 Goodbye",
                value=f"Channel: {goodbye_ch.mention if goodbye_ch else '❌ Not set'}\nMessage: `{(config.get('goodbye_message', 'Default') or 'Default')[:60]}`",
                inline=False
            )
            embed.add_field(
                name="✨ Boost",
                value=f"Channel: {boost_ch.mention if boost_ch else '❌ Not set'}\nMessage: `{(config.get('boost_message', 'Default') or 'Default')[:60]}`",
                inline=False
            )
            
            await ctx.send(embed=embed, ephemeral=True)
            
        except Exception as e:
            await ctx.send(f"❌ Error: {e}", ephemeral=True)
        finally:
            await db.close()


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    await bot.add_cog(Events(bot))
    print("✅ Events cog loaded")