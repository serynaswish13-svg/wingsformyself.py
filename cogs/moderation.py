import discord
from discord.ext import commands
from systems.database import Database
from datetime import datetime, timedelta
import asyncio
import re
from typing import Optional, Dict, List, Any, Union

# Try to import utilities, fallback if not available
try:
    from utils.formatters import parse_duration, format_duration, format_date
except ImportError:
    # Fallback implementations
    def parse_duration(duration_str: str) -> Optional[int]:
        if not duration_str:
            return None
        duration_str = duration_str.lower()
        match = re.match(r'^(\d+)([smhdw])?$', duration_str)
        if not match:
            return None
        num = int(match.group(1))
        unit = match.group(2) or 'm'
        multipliers = {'s': 1, 'm': 60, 'h': 3600, 'd': 86400, 'w': 604800}
        return num * multipliers.get(unit, 60)
    
    def format_duration(seconds: int) -> str:
        if seconds < 60:
            return f"{seconds}s"
        elif seconds < 3600:
            return f"{seconds // 60}m"
        elif seconds < 86400:
            return f"{seconds // 3600}h"
        else:
            return f"{seconds // 86400}d"
    
    def format_date(dt: datetime) -> str:
        return dt.strftime("%Y-%m-%d %H:%M UTC")

try:
    from utils.checks import has_fake_permission
except ImportError:
    async def has_fake_permission(bot, user, guild, action):
        return False

try:
    from config import Colors
except ImportError:
    class Colors:
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c
        PRIMARY = 0x2d8a4e


class Moderation(commands.Cog):
    """Complete moderation system with jail, mutes, warnings, and role stripping"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._jail_check_task: Optional[asyncio.Task] = None
        self._role_restore_task: Optional[asyncio.Task] = None
        self._channel_mute_tasks: Dict[str, asyncio.Task] = {}

    async def cog_load(self):
        """Start background tasks when cog loads"""
        self._jail_check_task = asyncio.create_task(self._check_jail_releases())
        self._role_restore_task = asyncio.create_task(self._check_role_restores())
        print("✅ Moderation background tasks started")

        # ONE‑TIME CLEANUP – run once, then comment out or remove
        try:
            db = Database()
            await db.execute("DELETE FROM stripped_roles WHERE role_ids NOT GLOB '[0-9,]*' OR role_ids IS NULL OR role_ids = ''")
            print("✅ Cleaned up invalid rows from stripped_roles")
            await db.close()
        except Exception as e:
            print(f"Cleanup error: {e}")

    async def cog_unload(self):
        """Cancel background tasks when cog unloads"""
        if self._jail_check_task:
            self._jail_check_task.cancel()
        if self._role_restore_task:
            self._role_restore_task.cancel()
        
        # Cancel all channel mute tasks
        for task in self._channel_mute_tasks.values():
            task.cancel()
        
        print("✅ Moderation background tasks stopped")

    # ========== BACKGROUND TASKS ==========
    
    async def _check_jail_releases(self):
        """Background task to release jailed users when their sentence expires"""
        await self.bot.wait_until_ready()
        
        while not self.bot.is_closed():
            try:
                db = Database()
                now = datetime.utcnow().isoformat()
                
                # Get expired jail sentences
                rows = await db.fetchall(
                    "SELECT * FROM jailed_users WHERE release_at IS NOT NULL AND release_at <= ?",
                    (now,)
                )
                
                for row in rows:
                    guild = self.bot.get_guild(row['guild_id'])
                    if not guild:
                        continue
                    
                    member = guild.get_member(row['user_id'])
                    jail_role = guild.get_role(row['jail_role_id']) if row['jail_role_id'] else None
                    
                    if member and jail_role and jail_role in member.roles:
                        try:
                            await member.remove_roles(jail_role, reason="Jail sentence expired")
                            
                            # Restore saved roles
                            saved_roles = await db.fetchall(
                                "SELECT role_id FROM jailed_roles WHERE user_id = ? AND guild_id = ?",
                                (member.id, guild.id)
                            )
                            for role_data in saved_roles:
                                role = guild.get_role(role_data['role_id'])
                                if role and role not in member.roles:
                                    try:
                                        await member.add_roles(role, reason="Restored after jail")
                                    except Exception:
                                        pass
                            
                            # Clean up
                            await db.execute(
                                "DELETE FROM jailed_roles WHERE user_id = ? AND guild_id = ?",
                                (member.id, guild.id)
                            )
                            
                            # Try to DM user
                            try:
                                await member.send(f"✅ Your jail sentence in **{guild.name}** has expired.")
                            except Exception:
                                pass
                                
                        except Exception as e:
                            print(f"Error releasing jail for {member}: {e}")
                    
                    # Delete expired jail record
                    await db.execute("DELETE FROM jailed_users WHERE id = ?", (row['id'],))
                
                await db.close()
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"Jail check error: {e}")
            
            await asyncio.sleep(30)  # Check every 30 seconds

    async def _check_role_restores(self):
        """Background task to restore stripped roles when timeout expires"""
        await self.bot.wait_until_ready()
        
        while not self.bot.is_closed():
            try:
                db = Database()
                now = datetime.utcnow().isoformat()
                
                rows = await db.fetchall(
                    "SELECT * FROM stripped_roles WHERE restore_at IS NOT NULL AND restore_at <= ?",
                    (now,)
                )
                
                for row in rows:
                    guild = self.bot.get_guild(row['guild_id'])
                    if not guild:
                        await db.execute("DELETE FROM stripped_roles WHERE id = ?", (row['id'],))
                        continue
                    
                    member = guild.get_member(row['user_id'])
                    if not member:
                        await db.execute("DELETE FROM stripped_roles WHERE id = ?", (row['id'],))
                        continue
                    
                    role_ids = row['role_ids'].split(',') if row['role_ids'] else []
                    restored = 0
                    
                    for role_id_str in role_ids:
                        try:
                            role_id = int(role_id_str)
                            role = guild.get_role(role_id)
                            if role and role not in member.roles:
                                try:
                                    await member.add_roles(role, reason="Auto-restored after strip timeout")
                                    restored += 1
                                except Exception:
                                    pass
                        except ValueError:
                            continue
                    
                    await db.execute("DELETE FROM stripped_roles WHERE id = ?", (row['id'],))
                    
                    if restored > 0:
                        try:
                            await member.send(f"✅ {restored} roles have been restored in **{guild.name}**.")
                        except Exception:
                            pass
                
                await db.close()
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"Role restore error: {e}")
            
            await asyncio.sleep(30)

    # ========== SNIPE CACHE ==========
    
    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        """Cache deleted messages for snipe command"""
        if message.author.bot or not message.guild:
            return
        
        cache = self.bot.snipe_cache
        if message.channel.id not in cache:
            cache[message.channel.id] = []
        
        cache[message.channel.id].insert(0, {
            "author": message.author,
            "content": message.content,
            "attachments": [att.url for att in message.attachments],
            "timestamp": datetime.utcnow()
        })
        
        # Keep only last 20 messages
        while len(cache[message.channel.id]) > 20:
            cache[message.channel.id].pop()

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        """Cache edited messages for edit snipe"""
        if before.author.bot or not before.guild or before.content == after.content:
            return
        
        cache = self.bot.esnipe_cache
        if after.channel.id not in cache:
            cache[after.channel.id] = []
        
        cache[after.channel.id].insert(0, {
            "author": before.author,
            "before": before.content,
            "after": after.content,
            "timestamp": datetime.utcnow()
        })
        
        # Keep only last 20 edits
        while len(cache[after.channel.id]) > 20:
            cache[after.channel.id].pop()

    # ========== SNIPE COMMANDS ==========
    
    @commands.hybrid_command(name="snipe")
    async def snipe(self, ctx: commands.Context, index: int = 1):
        """Snipe the most recently deleted message in the channel"""
        cache = self.bot.snipe_cache.get(ctx.channel.id, [])
        
        if not cache:
            return await ctx.send("No deleted messages to snipe.", ephemeral=True)
        
        if index < 1 or index > len(cache):
            return await ctx.send(f"Invalid index. Choose 1-{len(cache)}.", ephemeral=True)
        
        msg = cache[index - 1]
        
        embed = discord.Embed(
            description=msg['content'][:2000] or "*No text content*",
            color=Colors.WARNING,
            timestamp=msg['timestamp']
        )
        embed.set_author(name=f"🗑️ Deleted: {msg['author'].display_name}", icon_url=msg['author'].display_avatar.url)
        embed.set_footer(text=f"Message ID: {msg['author'].id}")
        
        if msg['attachments']:
            embed.add_field(name="Attachments", value="\n".join(msg['attachments'][:3]), inline=False)
        
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="es", aliases=["editsnipe"])
    async def editsnipe(self, ctx: commands.Context, index: int = 1):
        """Snipe the most recently edited message in the channel"""
        cache = self.bot.esnipe_cache.get(ctx.channel.id, [])
        
        if not cache:
            return await ctx.send("No edited messages to snipe.", ephemeral=True)
        
        if index < 1 or index > len(cache):
            return await ctx.send(f"Invalid index. Choose 1-{len(cache)}.", ephemeral=True)
        
        msg = cache[index - 1]
        
        embed = discord.Embed(
            color=Colors.INFO,
            timestamp=msg['timestamp']
        )
        embed.set_author(name=f"✏️ Edited: {msg['author'].display_name}", icon_url=msg['author'].display_avatar.url)
        embed.add_field(name="Before", value=msg['before'][:1000] or "*No content*", inline=False)
        embed.add_field(name="After", value=msg['after'][:1000] or "*No content*", inline=False)
        
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="clearsnipe")
    @commands.has_permissions(manage_messages=True)
    async def clearsnipe(self, ctx: commands.Context):
        """Clear the snipe cache for this channel"""
        self.bot.snipe_cache.pop(ctx.channel.id, None)
        self.bot.esnipe_cache.pop(ctx.channel.id, None)
        await ctx.send("✅ Snipe cache cleared for this channel.", ephemeral=True)

    # ========== PERMISSION HELPERS ==========
    
    async def _check_permission(self, ctx: commands.Context, action: str, required_native_perm: str = None) -> bool:
        """Check if user has permission (fake or native)"""
        if await has_fake_permission(self.bot, ctx.author, ctx.guild, action):
            return True
        if required_native_perm and getattr(ctx.author.guild_permissions, required_native_perm, False):
            return True
        return False

    async def _check_target(self, ctx: commands.Context, user: discord.Member, action: str, immune_perm: str = None) -> bool:
        """Check if target can be acted upon"""
        if user.id == ctx.author.id:
            await ctx.send(f"❌ You cannot {action} yourself.", ephemeral=True)
            return False
        
        if user.id == ctx.guild.owner_id:
            await ctx.send(f"❌ You cannot {action} the server owner.", ephemeral=True)
            return False
        
        if user.top_role >= ctx.author.top_role and ctx.author.id != ctx.guild.owner_id:
            await ctx.send(f"❌ You cannot {action} someone with a higher or equal role.", ephemeral=True)
            return False
        
        if immune_perm and await has_fake_permission(self.bot, user, ctx.guild, immune_perm):
            await ctx.send(f"❌ {user.mention} is immune to {action}.", ephemeral=True)
            return False
        
        return True

    # ========== PURGE COMMANDS ==========
    
    @commands.hybrid_command(name="purge", aliases=["clear"])
    @commands.bot_has_permissions(manage_messages=True)
    async def purge(self, ctx: commands.Context, amount: int = None, *, filter_type: str = None):
        """Delete messages - ,,purge 50, ,,purge 20 @user, ,,purge 30 links"""
        if not await self._check_permission(ctx, 'purge', 'manage_messages'):
            return await ctx.send("❌ You don't have permission to purge messages.", ephemeral=True)
        
        if not amount or amount < 1 or amount > 500:
            return await ctx.send("❌ Amount must be between 1 and 500.", ephemeral=True)
        
        def is_link(msg):
            return any(word.startswith(('http://', 'https://', 'www.')) for word in msg.content.split())
        
        def has_image(msg):
            return any(att.content_type and att.content_type.startswith('image/') for att in msg.attachments)
        
        def has_mention(msg):
            return len(msg.mentions) > 0 or len(msg.role_mentions) > 0
        
        def from_user(msg, target_user):
            return msg.author.id == target_user.id
        
        if filter_type:
            filter_type_lower = filter_type.lower()
            if filter_type_lower.startswith('<@'):
                try:
                    user_id_match = re.search(r'\d+', filter_type)
                    if not user_id_match:
                        return await ctx.send("❌ Invalid user mention.", ephemeral=True)
                    user_id = int(user_id_match.group())
                    target_user = ctx.guild.get_member(user_id)
                    if not target_user:
                        return await ctx.send("❌ User not found.", ephemeral=True)
                    filter_func = lambda m: from_user(m, target_user)
                    filter_name = f"from {target_user.display_name}"
                except Exception:
                    return await ctx.send("❌ Invalid user mention.", ephemeral=True)
            elif filter_type_lower == 'links':
                filter_func = is_link
                filter_name = "with links"
            elif filter_type_lower == 'images':
                filter_func = has_image
                filter_name = "with images"
            elif filter_type_lower == 'mentions':
                filter_func = has_mention
                filter_name = "with mentions"
            else:
                return await ctx.send("❌ Invalid filter. Use: links, images, mentions, or @user", ephemeral=True)
            
            deleted = 0
            async for msg in ctx.channel.history(limit=200):
                if deleted >= amount:
                    break
                if filter_func(msg):
                    try:
                        await msg.delete()
                        deleted += 1
                        await asyncio.sleep(0.5)  # Rate limit protection
                    except Exception:
                        pass
            
            await ctx.send(f"✅ Purged {deleted} messages {filter_name}.", delete_after=3)
        else:
            deleted = await ctx.channel.purge(limit=amount)
            await ctx.send(f"✅ Purged {len(deleted)} messages.", delete_after=3)

    @commands.hybrid_command(name="c")
    @commands.bot_has_permissions(manage_messages=True)
    async def c(self, ctx: commands.Context, amount: int = None, *, filter_type: str = None):
        """Quick purge - ,,c 50, ,,c 20 @user, ,,c 30 links"""
        await self.purge(ctx, amount, filter_type=filter_type)

    # ========== ROLE STRIPPING ==========
    
    @commands.hybrid_command(name="strip")
    @commands.bot_has_permissions(manage_roles=True)
    async def strip_roles(self, ctx: commands.Context, user: discord.Member, duration: str = None, *, reason: str = "No reason"):
        """Strip all roles from a user - ,,strip @user, ,,strip @user 10m"""
        if not await self._check_permission(ctx, 'strip_roles', 'manage_roles'):
            return await ctx.send("❌ You don't have permission to strip roles.", ephemeral=True)
        
        if not await self._check_target(ctx, user, "strip roles", 'immunity'):
            return
        
        # Get non-managed roles
        role_ids = []
        for role in user.roles:
            if role.name != "@everyone" and not role.managed:
                role_ids.append(str(role.id))
        
        if not role_ids:
            return await ctx.send(f"❌ {user.mention} has no roles to strip.", ephemeral=True)
        
        # Remove roles
        removed = 0
        for role in user.roles.copy():
            if role.name != "@everyone" and not role.managed:
                try:
                    await user.remove_roles(role, reason=f"Roles stripped by {ctx.author}: {reason}")
                    removed += 1
                except Exception:
                    pass
        
        # Set restore time
        restore_at = None
        dur_str = "Permanent"
        if duration:
            secs = parse_duration(duration)
            if secs:
                restore_at = (datetime.utcnow() + timedelta(seconds=secs)).isoformat()
                dur_str = format_duration(secs)
        
        db = Database()
        try:
            await db.execute("""
                INSERT INTO stripped_roles (guild_id, user_id, moderator_id, reason, restore_at, role_ids)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (ctx.guild.id, user.id, ctx.author.id, reason, restore_at, ','.join(role_ids)))
        except Exception as e:
            print(f"Error saving stripped roles: {e}")
        finally:
            await db.close()
        
        await ctx.send(f"✅ Stripped {removed} roles from {user.mention}. Duration: {dur_str}. Reason: {reason}")

    @commands.hybrid_command(name="stripdangerous", aliases=["stripdanger"])
    @commands.bot_has_permissions(manage_roles=True)
    async def strip_dangerous_roles(self, ctx: commands.Context, user: discord.Member, duration: str = None, *, reason: str = "No reason"):
        """Strip only dangerous staff roles - ,,stripdangerous @user"""
        if not await self._check_permission(ctx, 'strip_roles', 'manage_roles'):
            return await ctx.send("❌ You don't have permission to strip roles.", ephemeral=True)
        
        if not await self._check_target(ctx, user, "strip roles", 'immunity'):
            return
        
        dangerous_perms = [
            'administrator', 'manage_guild', 'manage_roles', 'manage_channels',
            'kick_members', 'ban_members', 'manage_webhooks', 'manage_emojis',
            'manage_nicknames', 'manage_threads', 'moderate_members'
        ]
        
        dangerous_roles = []
        for role in user.roles:
            if role.name == "@everyone" or role.managed:
                continue
            for perm in dangerous_perms:
                if getattr(role.permissions, perm, False):
                    dangerous_roles.append(role)
                    break
        
        if not dangerous_roles:
            return await ctx.send(f"✅ {user.mention} has no dangerous roles to strip.", ephemeral=True)
        
        role_ids = [str(role.id) for role in dangerous_roles]
        
        for role in dangerous_roles:
            try:
                await user.remove_roles(role, reason=f"Dangerous roles stripped by {ctx.author}: {reason}")
            except Exception:
                pass
        
        restore_at = None
        dur_str = "Permanent"
        if duration:
            secs = parse_duration(duration)
            if secs:
                restore_at = (datetime.utcnow() + timedelta(seconds=secs)).isoformat()
                dur_str = format_duration(secs)
        
        db = Database()
        try:
            await db.execute("""
                INSERT INTO stripped_roles (guild_id, user_id, moderator_id, reason, restore_at, role_ids)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (ctx.guild.id, user.id, ctx.author.id, reason, restore_at, ','.join(role_ids)))
        except Exception as e:
            print(f"Error saving stripped roles: {e}")
        finally:
            await db.close()
        
        await ctx.send(f"✅ Stripped {len(dangerous_roles)} dangerous roles from {user.mention}. Duration: {dur_str}. Reason: {reason}")

    @commands.hybrid_command(name="restoreroles", aliases=["restore"])
    @commands.bot_has_permissions(manage_roles=True)
    async def restore_roles(self, ctx: commands.Context, user: discord.Member):
        """Manually restore stripped roles - ,,restore @user"""
        if not await self._check_permission(ctx, 'strip_roles', 'manage_roles'):
            return await ctx.send("❌ You don't have permission to restore roles.", ephemeral=True)
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT role_ids FROM stripped_roles WHERE guild_id = ? AND user_id = ? ORDER BY stripped_at DESC LIMIT 1",
                (ctx.guild.id, user.id)
            )
            
            if not row or not row.get('role_ids'):
                await db.close()
                return await ctx.send(f"❌ {user.mention} has no stripped roles to restore.", ephemeral=True)
            
            role_ids = row['role_ids'].split(',') if row['role_ids'] else []
            restored = 0
            
            for role_id_str in role_ids:
                try:
                    role_id = int(role_id_str)
                    role = ctx.guild.get_role(role_id)
                    if role and role not in user.roles:
                        try:
                            await user.add_roles(role, reason=f"Roles restored by {ctx.author}")
                            restored += 1
                        except Exception:
                            pass
                except ValueError:
                    continue
            
            await db.execute(
                "DELETE FROM stripped_roles WHERE guild_id = ? AND user_id = ?",
                (ctx.guild.id, user.id)
            )
            
            await ctx.send(f"✅ Restored {restored} roles to {user.mention}.")
            
        except Exception as e:
            await ctx.send(f"❌ Error restoring roles: {e}", ephemeral=True)
        finally:
            await db.close()

    # ========== CHANNEL MUTE SYSTEM ==========
    
    async def _add_channel_mute(self, channel: discord.TextChannel, user: discord.Member, duration_seconds: int = None):
        """Add a channel-specific mute"""
        try:
            await channel.set_permissions(user, send_messages=False)
        except Exception as e:
            print(f"Error setting channel mute: {e}")
            raise
        
        db = Database()
        try:
            release_at = None
            if duration_seconds:
                release_at = (datetime.utcnow() + timedelta(seconds=duration_seconds)).isoformat()
            
            await db.execute("""
                INSERT OR REPLACE INTO channel_mutes (channel_id, user_id, release_at)
                VALUES (?, ?, ?)
            """, (channel.id, user.id, release_at))
        finally:
            await db.close()
        
        if duration_seconds:
            # Store task reference for cleanup
            task_key = f"{channel.id}_{user.id}"
            self._channel_mute_tasks[task_key] = asyncio.create_task(
                self._auto_unmute_channel(channel, user, duration_seconds)
            )

    async def _remove_channel_mute(self, channel: discord.TextChannel, user: discord.Member):
        """Remove a channel-specific mute"""
        try:
            await channel.set_permissions(user, overwrite=None)
        except Exception as e:
            print(f"Error removing channel mute: {e}")
        
        db = Database()
        try:
            await db.execute(
                "DELETE FROM channel_mutes WHERE channel_id = ? AND user_id = ?",
                (channel.id, user.id)
            )
        finally:
            await db.close()
        
        # Cancel auto-unmute task if exists
        task_key = f"{channel.id}_{user.id}"
        if task_key in self._channel_mute_tasks:
            self._channel_mute_tasks[task_key].cancel()
            del self._channel_mute_tasks[task_key]

    async def _auto_unmute_channel(self, channel: discord.TextChannel, user: discord.Member, duration_seconds: int):
        """Auto-unmute after duration"""
        await asyncio.sleep(duration_seconds)
        await self._remove_channel_mute(channel, user)

    async def _is_channel_muted(self, channel: discord.TextChannel, user: discord.Member) -> bool:
        """Check if user is muted in a channel"""
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT release_at FROM channel_mutes WHERE channel_id = ? AND user_id = ?",
                (channel.id, user.id)
            )
            
            if not row:
                return False
            
            release_at = row.get('release_at')
            if release_at and datetime.fromisoformat(release_at) < datetime.utcnow():
                await self._remove_channel_mute(channel, user)
                return False
            
            return True
            
        finally:
            await db.close()

    @commands.hybrid_command(name="cmute")
    @commands.bot_has_permissions(manage_channels=True)
    async def channel_mute(self, ctx: commands.Context, user: discord.Member, duration: str = None, *, reason: str = "No reason"):
        """Mute a user in the current channel only"""
        if not await self._check_permission(ctx, 'cmute', 'manage_channels'):
            return await ctx.send("❌ You don't have permission to mute users in this channel.", ephemeral=True)
        
        if not await self._check_target(ctx, user, "mute", 'immunity'):
            return
        
        if await self._is_channel_muted(ctx.channel, user):
            return await ctx.send(f"❌ {user.mention} is already muted in {ctx.channel.mention}.", ephemeral=True)
        
        secs = None
        dur_str = "Permanent"
        if duration:
            secs = parse_duration(duration)
            if secs:
                dur_str = format_duration(secs)
            else:
                return await ctx.send("❌ Invalid duration. Use: 30m, 1h, 2d", ephemeral=True)
        
        await self._add_channel_mute(ctx.channel, user, secs)
        
        db = Database()
        try:
            await db.execute("""
                INSERT INTO modlogs (guild_id, user_id, moderator_id, action, reason, duration)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (ctx.guild.id, user.id, ctx.author.id, "channel_mute", reason, dur_str))
        finally:
            await db.close()
        
        await ctx.send(f"✅ Muted {user.mention} in {ctx.channel.mention}. Duration: {dur_str}. Reason: {reason}")

    @commands.hybrid_command(name="cunmute")
    @commands.bot_has_permissions(manage_channels=True)
    async def channel_unmute(self, ctx: commands.Context, user: discord.Member):
        """Unmute a user in the current channel"""
        if not await self._check_permission(ctx, 'cunmute', 'manage_channels'):
            return await ctx.send("❌ You don't have permission to unmute users.", ephemeral=True)
        
        if not await self._is_channel_muted(ctx.channel, user):
            return await ctx.send(f"❌ {user.mention} is not muted in {ctx.channel.mention}.", ephemeral=True)
        
        await self._remove_channel_mute(ctx.channel, user)
        
        db = Database()
        try:
            await db.execute("""
                INSERT INTO modlogs (guild_id, user_id, moderator_id, action, reason)
                VALUES (?, ?, ?, ?, ?)
            """, (ctx.guild.id, user.id, ctx.author.id, "channel_unmute", "No reason"))
        finally:
            await db.close()
        
        await ctx.send(f"✅ Unmuted {user.mention} in {ctx.channel.mention}.")

    @commands.hybrid_command(name="cmuteinfo")
    async def channel_mute_info(self, ctx: commands.Context, user: discord.Member = None):
        """Check if a user is muted in the current channel"""
        if not await self._check_permission(ctx, 'cmuteinfo', 'manage_channels'):
            return await ctx.send("❌ You don't have permission to view mute info.", ephemeral=True)
        
        target = user or ctx.author
        
        if await self._is_channel_muted(ctx.channel, target):
            db = Database()
            try:
                row = await db.fetchone(
                    "SELECT release_at FROM channel_mutes WHERE channel_id = ? AND user_id = ?",
                    (ctx.channel.id, target.id)
                )
                
                release_at = row.get('release_at') if row else None
                if release_at:
                    await ctx.send(f"🔇 {target.mention} is muted in {ctx.channel.mention} until {format_date(datetime.fromisoformat(release_at))}", ephemeral=True)
                else:
                    await ctx.send(f"🔇 {target.mention} is permanently muted in {ctx.channel.mention}", ephemeral=True)
            finally:
                await db.close()
        else:
            await ctx.send(f"✅ {target.mention} is not muted in {ctx.channel.mention}.", ephemeral=True)

    @commands.hybrid_command(name="cmutelist")
    async def channel_mute_list(self, ctx: commands.Context):
        """List all users muted in the current channel"""
        if not await self._check_permission(ctx, 'cmutelist', 'manage_channels'):
            return await ctx.send("❌ You don't have permission to view mute list.", ephemeral=True)
        
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT user_id, release_at FROM channel_mutes WHERE channel_id = ?",
                (ctx.channel.id,)
            )
            
            if not rows:
                return await ctx.send(f"✅ No users are muted in {ctx.channel.mention}.", ephemeral=True)
            
            muted_list = []
            for row in rows:
                user = ctx.guild.get_member(row['user_id'])
                if user:
                    release_at = row.get('release_at')
                    if release_at:
                        muted_list.append(f"• {user.mention} - until {format_date(datetime.fromisoformat(release_at))}")
                    else:
                        muted_list.append(f"• {user.mention} - Permanent")
            
            await ctx.send(f"🔇 Muted users in {ctx.channel.mention}:\n" + "\n".join(muted_list), ephemeral=True)
            
        finally:
            await db.close()

    # ========== JAIL SYSTEM ==========
    
    @commands.hybrid_command(name="modsetup")
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(administrator=True)
    async def modsetup(self, ctx: commands.Context):
        """Auto-setup all moderation roles and channels"""
        loading = await ctx.send("🔄 Setting up moderation system...")
        
        results = []
        errors = []
        start = datetime.utcnow()
        
        db = Database()
        try:
            await db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)", (ctx.guild.id,))
            
            # Create Reaction Muted role
            rmute = discord.utils.get(ctx.guild.roles, name="Reaction Muted")
            if not rmute:
                try:
                    rmute = await ctx.guild.create_role(name="Reaction Muted", reason="Mod setup")
                    for ch in ctx.guild.channels:
                        try:
                            await ch.set_permissions(rmute, send_messages=False, add_reactions=False)
                        except Exception:
                            pass
                    results.append("✅ Reaction Muted role created")
                except Exception as e:
                    errors.append(f"❌ Reaction Muted: {e}")
            else:
                results.append("✅ Reaction Muted role exists")
            
            # Create Image Muted role
            imute = discord.utils.get(ctx.guild.roles, name="Image Muted")
            if not imute:
                try:
                    imute = await ctx.guild.create_role(name="Image Muted", reason="Mod setup")
                    for ch in ctx.guild.channels:
                        try:
                            await ch.set_permissions(imute, attach_files=False, embed_links=False)
                        except Exception:
                            pass
                    results.append("✅ Image Muted role created")
                except Exception as e:
                    errors.append(f"❌ Image Muted: {e}")
            else:
                results.append("✅ Image Muted role exists")
            
            # Create Jail role
            jail_role = discord.utils.get(ctx.guild.roles, name="Jailed")
            if not jail_role:
                try:
                    jail_role = await ctx.guild.create_role(
                        name="Jailed", 
                        color=discord.Color.dark_red(), 
                        reason="Mod setup"
                    )
                    results.append("✅ Jail role created")
                except Exception as e:
                    errors.append(f"❌ Jail role: {e}")
            else:
                results.append("✅ Jail role exists")
            
            # Create Jail channel
            jail_ch = discord.utils.get(ctx.guild.text_channels, name="jail")
            if not jail_ch:
                try:
                    overwrites = {
                        ctx.guild.default_role: discord.PermissionOverwrite(read_messages=False, send_messages=False, view_channel=False),
                        jail_role: discord.PermissionOverwrite(read_messages=True, send_messages=True, view_channel=True) if jail_role else None
                    }
                    jail_ch = await ctx.guild.create_text_channel(
                        "jail", 
                        overwrites=overwrites, 
                        reason="Mod setup", 
                        topic="🚨 Jail channel - only jailed users can speak here"
                    )
                    results.append("✅ Jail channel created")
                except Exception as e:
                    errors.append(f"❌ Jail channel: {e}")
            else:
                results.append("✅ Jail channel exists")
            
            # Restrict jail role in all channels
            if jail_role and jail_ch:
                count = 0
                for ch in ctx.guild.channels:
                    if ch.id != jail_ch.id:
                        try:
                            await ch.set_permissions(jail_role, send_messages=False, read_messages=False, view_channel=False)
                            count += 1
                        except Exception:
                            pass
                results.append(f"✅ Restricted jail role in {count} channels")
            
            # Save to database
            await db.execute("""
                UPDATE guild_config SET 
                    muted_role_id = ?,
                    image_muted_role_id = ?,
                    jail_role_id = ?,
                    jail_channel_id = ?
                WHERE guild_id = ?
            """, (rmute.id if rmute else None, imute.id if imute else None, 
                  jail_role.id if jail_role else None, jail_ch.id if jail_ch else None, ctx.guild.id))
            
            elapsed = (datetime.utcnow() - start).total_seconds()
            
            embed = discord.Embed(
                title="✅ Moderation Setup Complete",
                description=f"Setup completed in {elapsed:.1f} seconds",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Success", value="\n".join(results[:10]), inline=False)
            if errors:
                embed.add_field(name="Errors", value="\n".join(errors), inline=False)
            
            await loading.edit(content=None, embed=embed)
            
        except Exception as e:
            await loading.edit(content=f"❌ Setup failed: {e}")
        finally:
            await db.close()

    @commands.hybrid_command(name="jail")
    @commands.bot_has_permissions(manage_roles=True, move_members=True)
    async def jail(self, ctx: commands.Context, user: discord.Member, duration: str = None, *, reason: str = "No reason"):
        """Jail a user - removes roles and restricts to jail channel"""
        if not await self._check_permission(ctx, 'jail', 'manage_roles'):
            return await ctx.send("❌ You don't have permission to jail users.", ephemeral=True)
        
        if not await self._check_target(ctx, user, "jail", 'immunity'):
            return
        
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT jail_role_id, jail_channel_id, strip_roles_on_jail FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            if not config or not config.get('jail_role_id'):
                await db.close()
                return await ctx.send("❌ Jail not set up. Run `,,modsetup` first.", ephemeral=True)
            
            jail_role = ctx.guild.get_role(config['jail_role_id'])
            jail_channel = ctx.guild.get_channel(config['jail_channel_id']) if config.get('jail_channel_id') else None
            
            if not jail_role:
                await db.close()
                return await ctx.send("❌ Jail role missing. Run `,,modsetup`.", ephemeral=True)
            
            if jail_role in user.roles:
                await db.close()
                return await ctx.send(f"❌ {user.mention} is already jailed.", ephemeral=True)
            
            # Strip roles if configured
            if config.get('strip_roles_on_jail'):
                for role in user.roles.copy():
                    if role.name != "@everyone" and not role.managed and role.id != jail_role.id:
                        await db.execute(
                            "INSERT OR IGNORE INTO jailed_roles (user_id, guild_id, role_id) VALUES (?, ?, ?)",
                            (user.id, ctx.guild.id, role.id)
                        )
                        try:
                            await user.remove_roles(role, reason="Jailed - stripping roles")
                        except Exception:
                            pass
            
            # Apply jail role
            await user.add_roles(jail_role, reason=f"Jailed by {ctx.author}: {reason}")
            
            # Move to jail channel if in voice
            if user.voice and user.voice.channel:
                try:
                    await user.move_to(None)
                except Exception:
                    pass
            
            # Set release time
            release = None
            dur_str = "Permanent"
            if duration:
                secs = parse_duration(duration)
                if secs:
                    release = (datetime.utcnow() + timedelta(seconds=secs)).isoformat()
                    dur_str = format_duration(secs)
            
            await db.execute("""
                INSERT INTO jailed_users (guild_id, user_id, moderator_id, reason, release_at, jail_role_id, jail_channel_id) 
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (ctx.guild.id, user.id, ctx.author.id, reason, release, jail_role.id, jail_channel.id if jail_channel else None))
            
            # DM user
            try:
                await user.send(f"🔒 You have been jailed in **{ctx.guild.name}**.\nDuration: {dur_str}\nReason: {reason}")
            except Exception:
                pass
            
            await ctx.send(f"✅ Jailed {user.mention}. Duration: {dur_str}. Reason: {reason}")
            
        except Exception as e:
            await ctx.send(f"❌ Error jailing user: {e}", ephemeral=True)
        finally:
            await db.close()

    @commands.hybrid_command(name="unjail")
    @commands.bot_has_permissions(manage_roles=True)
    async def unjail(self, ctx: commands.Context, user: discord.Member):
        """Release a user from jail"""
        if not await self._check_permission(ctx, 'unjail', 'manage_roles'):
            return await ctx.send("❌ You don't have permission to unjail users.", ephemeral=True)
        
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT jail_role_id, strip_roles_on_jail FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            if not config or not config.get('jail_role_id'):
                await db.close()
                return await ctx.send("❌ Jail not set up.", ephemeral=True)
            
            jail_role = ctx.guild.get_role(config['jail_role_id'])
            if not jail_role:
                await db.close()
                return await ctx.send("❌ Jail role not found.", ephemeral=True)
            
            if jail_role not in user.roles:
                await db.close()
                return await ctx.send(f"❌ {user.mention} is not jailed.", ephemeral=True)
            
            # Remove jail role
            await user.remove_roles(jail_role, reason=f"Unjailed by {ctx.author}")
            
            # Restore saved roles
            if config.get('strip_roles_on_jail'):
                saved = await db.fetchall(
                    "SELECT role_id FROM jailed_roles WHERE user_id = ? AND guild_id = ?",
                    (user.id, ctx.guild.id)
                )
                restored = 0
                for role_data in saved:
                    role = ctx.guild.get_role(role_data['role_id'])
                    if role and role not in user.roles:
                        try:
                            await user.add_roles(role, reason="Restored after jail")
                            restored += 1
                        except Exception:
                            pass
                
                await db.execute(
                    "DELETE FROM jailed_roles WHERE user_id = ? AND guild_id = ?",
                    (user.id, ctx.guild.id)
                )
            
            await db.execute(
                "DELETE FROM jailed_users WHERE guild_id = ? AND user_id = ?",
                (ctx.guild.id, user.id)
            )
            
            # DM user
            try:
                await user.send(f"✅ You have been unjailed from **{ctx.guild.name}**.")
            except Exception:
                pass
            
            await ctx.send(f"✅ Unjailed {user.mention}.")
            
        except Exception as e:
            await ctx.send(f"❌ Error unjailing user: {e}", ephemeral=True)
        finally:
            await db.close()

    @commands.hybrid_command(name="jailtoggle")
    @commands.has_permissions(administrator=True)
    async def jailtoggle(self, ctx: commands.Context):
        """Toggle whether jailed users lose all roles"""
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT strip_roles_on_jail FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            current = config['strip_roles_on_jail'] if config else False
            new = not current
            await db.execute(
                "UPDATE guild_config SET strip_roles_on_jail = ? WHERE guild_id = ?",
                (1 if new else 0, ctx.guild.id)
            )
            await ctx.send(f"✅ Jail role stripping: **{'ON' if new else 'OFF'}**. When ON, jailed users lose all roles.", ephemeral=True)
        except Exception as e:
            await ctx.send(f"❌ Error: {e}", ephemeral=True)
        finally:
            await db.close()

    # ========== MUTE COMMANDS ==========
    
    @commands.hybrid_command(name="rmute")
    @commands.bot_has_permissions(manage_roles=True)
    async def rmute(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason"):
        """Reaction mute - user cannot send messages"""
        if not await self._check_permission(ctx, 'rmute', 'manage_roles'):
            return await ctx.send("❌ You don't have permission to mute users.", ephemeral=True)
        
        if not await self._check_target(ctx, user, "mute", 'immunity'):
            return
        
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT muted_role_id FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            if not config or not config.get('muted_role_id'):
                return await ctx.send("❌ Run `,,modsetup` first.", ephemeral=True)
            
            role = ctx.guild.get_role(config['muted_role_id'])
            if not role:
                return await ctx.send("❌ Mute role missing. Run `,,modsetup`.", ephemeral=True)
            
            if role in user.roles:
                return await ctx.send(f"❌ {user.mention} is already muted.", ephemeral=True)
            
            await user.add_roles(role, reason=f"Reaction muted by {ctx.author}: {reason}")
            await ctx.send(f"✅ Muted {user.mention} (reaction mute).")
            
        finally:
            await db.close()

    @commands.hybrid_command(name="unrmute")
    @commands.bot_has_permissions(manage_roles=True)
    async def unrmute(self, ctx: commands.Context, user: discord.Member):
        """Remove reaction mute"""
        if not await self._check_permission(ctx, 'unrmute', 'manage_roles'):
            return await ctx.send("❌ You don't have permission to unmute users.", ephemeral=True)
        
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT muted_role_id FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            if not config or not config.get('muted_role_id'):
                return await ctx.send("❌ Run `,,modsetup` first.", ephemeral=True)
            
            role = ctx.guild.get_role(config['muted_role_id'])
            if not role:
                return await ctx.send("❌ Mute role missing.", ephemeral=True)
            
            if role not in user.roles:
                return await ctx.send(f"❌ {user.mention} is not muted.", ephemeral=True)
            
            await user.remove_roles(role, reason=f"Unmuted by {ctx.author}")
            await ctx.send(f"✅ Unmuted {user.mention}.")
            
        finally:
            await db.close()

    @commands.hybrid_command(name="imute")
    @commands.bot_has_permissions(manage_roles=True)
    async def imute(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason"):
        """Image mute - user cannot send images or embeds"""
        if not await self._check_permission(ctx, 'imute', 'manage_roles'):
            return await ctx.send("❌ You don't have permission to image mute users.", ephemeral=True)
        
        if not await self._check_target(ctx, user, "image mute", 'immunity'):
            return
        
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT image_muted_role_id FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            if not config or not config.get('image_muted_role_id'):
                return await ctx.send("❌ Run `,,modsetup` first.", ephemeral=True)
            
            role = ctx.guild.get_role(config['image_muted_role_id'])
            if not role:
                return await ctx.send("❌ Image mute role missing. Run `,,modsetup`.", ephemeral=True)
            
            if role in user.roles:
                return await ctx.send(f"❌ {user.mention} is already image muted.", ephemeral=True)
            
            await user.add_roles(role, reason=f"Image muted by {ctx.author}: {reason}")
            await ctx.send(f"✅ Image muted {user.mention}.")
            
        finally:
            await db.close()

    @commands.hybrid_command(name="unimute")
    @commands.bot_has_permissions(manage_roles=True)
    async def unimute(self, ctx: commands.Context, user: discord.Member):
        """Remove image mute"""
        if not await self._check_permission(ctx, 'unimute', 'manage_roles'):
            return await ctx.send("❌ You don't have permission to unmute users.", ephemeral=True)
        
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT image_muted_role_id FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            if not config or not config.get('image_muted_role_id'):
                return await ctx.send("❌ Run `,,modsetup` first.", ephemeral=True)
            
            role = ctx.guild.get_role(config['image_muted_role_id'])
            if not role:
                return await ctx.send("❌ Image mute role missing.", ephemeral=True)
            
            if role not in user.roles:
                return await ctx.send(f"❌ {user.mention} is not image muted.", ephemeral=True)
            
            await user.remove_roles(role, reason=f"Unmuted by {ctx.author}")
            await ctx.send(f"✅ Image unmuted {user.mention}.")
            
        finally:
            await db.close()

    # ========== BAN/KICK COMMANDS ==========
    
    @commands.hybrid_command(name="ban")
    @commands.bot_has_permissions(ban_members=True)
    async def ban(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason"):
        """Ban a user from the server"""
        if not await self._check_permission(ctx, 'ban', 'ban_members'):
            return await ctx.send("❌ You don't have permission to ban members.", ephemeral=True)
        
        if not await self._check_target(ctx, user, "ban", 'immunity'):
            return
        
        await ctx.guild.ban(user, reason=f"{ctx.author}: {reason}")
        await ctx.send(f"✅ Banned {user.mention}.")

    @commands.hybrid_command(name="softban")
    @commands.bot_has_permissions(ban_members=True)
    async def softban(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason"):
        """Softban - ban and unban to clear messages"""
        if not await self._check_permission(ctx, 'softban', 'ban_members'):
            return await ctx.send("❌ You don't have permission to ban members.", ephemeral=True)
        
        if not await self._check_target(ctx, user, "softban", 'immunity'):
            return
        
        await ctx.guild.ban(user, reason=f"{ctx.author}: {reason}", delete_message_days=7)
        await ctx.guild.unban(user, reason=f"Softban completed by {ctx.author}")
        await ctx.send(f"✅ Softbanned {user.mention} (messages cleared).")

    @commands.hybrid_command(name="hardban")
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(ban_members=True)
    async def hardban(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason"):
        """Hardban - prevents user from rejoining"""
        if not await self._check_permission(ctx, 'hardban', 'administrator'):
            return await ctx.send("❌ You don't have permission to hardban members.", ephemeral=True)
        
        if not await self._check_target(ctx, user, "hardban", 'immunity'):
            return
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO hardbans (user_id, guild_id, reason, moderator_id) VALUES (?, ?, ?, ?)",
                (user.id, ctx.guild.id, reason, ctx.author.id)
            )
        finally:
            await db.close()
        
        await ctx.guild.ban(user, reason=f"Hardbanned by {ctx.author}: {reason}", delete_message_days=7)
        await ctx.send(f"✅ Hardbanned {user.mention}. They cannot rejoin.")

    @commands.hybrid_command(name="unhardban")
    @commands.has_permissions(administrator=True)
    async def unhardban(self, ctx: commands.Context, user_id: int):
        """Remove a hardban by user ID"""
        if not await self._check_permission(ctx, 'unhardban', 'administrator'):
            return await ctx.send("❌ You don't have permission to remove hardbans.", ephemeral=True)
        
        db = Database()
        try:
            hardban = await db.fetchone(
                "SELECT * FROM hardbans WHERE user_id = ? AND guild_id = ?",
                (user_id, ctx.guild.id)
            )
            
            if not hardban:
                return await ctx.send(f"❌ User ID {user_id} is not hardbanned.", ephemeral=True)
            
            await db.execute(
                "DELETE FROM hardbans WHERE user_id = ? AND guild_id = ?",
                (user_id, ctx.guild.id)
            )
            
            await ctx.send(f"✅ Hardban removed from user ID {user_id}. They may now rejoin.")
            
        finally:
            await db.close()

    @commands.hybrid_command(name="kick")
    @commands.bot_has_permissions(kick_members=True)
    async def kick(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason"):
        """Kick a user from the server"""
        if not await self._check_permission(ctx, 'kick', 'kick_members'):
            return await ctx.send("❌ You don't have permission to kick members.", ephemeral=True)
        
        if not await self._check_target(ctx, user, "kick", 'immunity'):
            return
        
        await ctx.guild.kick(user, reason=f"{ctx.author}: {reason}")
        await ctx.send(f"✅ Kicked {user.mention}.")

    # ========== TIMEOUT COMMANDS ==========
    
    @commands.hybrid_command(name="timeout")
    @commands.bot_has_permissions(moderate_members=True)
    async def timeout(self, ctx: commands.Context, user: discord.Member, duration: str = "1h", *, reason: str = "No reason"):
        """Timeout a user (Discord's native timeout)"""
        if not await self._check_permission(ctx, 'timeout', 'moderate_members'):
            return await ctx.send("❌ You don't have permission to timeout members.", ephemeral=True)
        
        if not await self._check_target(ctx, user, "timeout", 'immunity'):
            return
        
        secs = parse_duration(duration)
        if not secs:
            return await ctx.send("❌ Invalid duration. Use: 30m, 1h, 2d", ephemeral=True)
        
        if secs > 2419200:  # 28 days max
            return await ctx.send("❌ Timeout cannot exceed 28 days.", ephemeral=True)
        
        await user.timeout(discord.utils.utcnow() + timedelta(seconds=secs), reason=f"{ctx.author}: {reason}")
        await ctx.send(f"✅ Timed out {user.mention} for {format_duration(secs)}.")

    @commands.hybrid_command(name="unmute")
    @commands.bot_has_permissions(moderate_members=True)
    async def unmute(self, ctx: commands.Context, user: discord.Member):
        """Remove timeout from a user"""
        if not await self._check_permission(ctx, 'unmute', 'moderate_members'):
            return await ctx.send("❌ You don't have permission to unmute members.", ephemeral=True)
        
        if user.timed_out_until:
            await user.timeout(None, reason=f"Unmuted by {ctx.author}")
            await ctx.send(f"✅ Unmuted {user.mention}.")
        else:
            await ctx.send(f"❌ {user.mention} is not timed out.", ephemeral=True)

    # ========== WARN COMMANDS ==========
    
    @commands.hybrid_command(name="warn")
    async def warn(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason"):
        """Warn a user"""
        if not await self._check_permission(ctx, 'warn', 'manage_messages'):
            return await ctx.send("❌ You don't have permission to warn members.", ephemeral=True)
        
        if not await self._check_target(ctx, user, "warn", 'immunity'):
            return
        
        db = Database()
        try:
            await db.execute(
                "INSERT INTO warnings (guild_id, user_id, moderator_id, reason) VALUES (?, ?, ?, ?)",
                (ctx.guild.id, user.id, ctx.author.id, reason)
            )
            
            count_result = await db.fetchone(
                "SELECT COUNT(*) as count FROM warnings WHERE guild_id = ? AND user_id = ?",
                (ctx.guild.id, user.id)
            )
            warn_count = count_result['count'] if count_result else 0
            
            await ctx.send(f"✅ Warned {user.mention}. Total warns: {warn_count}")
            
        finally:
            await db.close()

    @commands.hybrid_command(name="warnings")
    async def warnings(self, ctx: commands.Context, user: discord.Member):
        """View warnings for a user"""
        if not await self._check_permission(ctx, 'warnings', 'manage_messages'):
            return await ctx.send("❌ You don't have permission to view warnings.", ephemeral=True)
        
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT reason, moderator_id, timestamp FROM warnings WHERE guild_id = ? AND user_id = ? ORDER BY timestamp DESC",
                (ctx.guild.id, user.id)
            )
            
            if not rows:
                return await ctx.send(f"✅ {user.mention} has no warnings.", ephemeral=True)
            
            warn_list = []
            for i, row in enumerate(rows[:10], 1):
                mod = ctx.guild.get_member(row['moderator_id'])
                mod_name = mod.display_name if mod else row['moderator_id']
                warn_list.append(f"**{i}.** {row['reason'][:50]} - {mod_name} ({row['timestamp'][:10]})")
            
            embed = discord.Embed(
                title=f"⚠️ Warnings for {user.display_name}",
                description="\n".join(warn_list),
                color=Colors.WARNING,
                timestamp=datetime.utcnow()
            )
            embed.set_footer(text=f"Total: {len(rows)} warnings")
            
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @commands.hybrid_command(name="clearwarns")
    async def clearwarns(self, ctx: commands.Context, user: discord.Member):
        """Clear all warnings for a user"""
        if not await self._check_permission(ctx, 'clearwarns', 'manage_messages'):
            return await ctx.send("❌ You don't have permission to clear warnings.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "DELETE FROM warnings WHERE guild_id = ? AND user_id = ?",
                (ctx.guild.id, user.id)
            )
            await ctx.send(f"✅ Cleared warnings for {user.mention}.")
        finally:
            await db.close()

    # ========== CHANNEL MANAGEMENT ==========
    
    @commands.hybrid_command(name="lock")
    @commands.bot_has_permissions(manage_channels=True)
    async def lock(self, ctx: commands.Context, channel: discord.TextChannel = None):
        """Lock a channel - prevents @everyone from sending messages"""
        if not await self._check_permission(ctx, 'lock', 'manage_channels'):
            return await ctx.send("❌ You don't have permission to lock channels.", ephemeral=True)
        
        target = channel or ctx.channel
        await target.set_permissions(ctx.guild.default_role, send_messages=False)
        await ctx.send(f"🔒 Locked {target.mention}")

    @commands.hybrid_command(name="unlock")
    @commands.bot_has_permissions(manage_channels=True)
    async def unlock(self, ctx: commands.Context, channel: discord.TextChannel = None):
        """Unlock a channel - allows @everyone to send messages again"""
        if not await self._check_permission(ctx, 'unlock', 'manage_channels'):
            return await ctx.send("❌ You don't have permission to unlock channels.", ephemeral=True)
        
        target = channel or ctx.channel
        await target.set_permissions(ctx.guild.default_role, send_messages=None)
        await ctx.send(f"🔓 Unlocked {target.mention}")

    @commands.hybrid_command(name="slowmode")
    @commands.bot_has_permissions(manage_channels=True)
    async def slowmode(self, ctx: commands.Context, seconds: int):
        """Set slowmode in current channel (0-21600 seconds)"""
        if not await self._check_permission(ctx, 'slowmode', 'manage_channels'):
            return await ctx.send("❌ You don't have permission to set slowmode.", ephemeral=True)
        
        if seconds < 0 or seconds > 21600:
            return await ctx.send("❌ Slowmode must be between 0 and 21600 seconds.", ephemeral=True)
        
        await ctx.channel.edit(slowmode_delay=seconds)
        await ctx.send(f"✅ Slowmode set to {seconds} seconds.")


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    await bot.add_cog(Moderation(bot))
    print("✅ Moderation cog loaded")