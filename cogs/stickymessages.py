import discord
from discord.ext import commands
from systems.database import Database
from datetime import datetime
import asyncio
import json
import time
from typing import Dict, List, Optional, Any

# Try to import Colors, fallback if not available
try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2d8a4e
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c


class StickyMessages(commands.Cog):
    """Sticky messages that stay at the bottom of a channel"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cooldowns: Dict[int, float] = {}
        self.cache: Dict[int, List[Dict[str, Any]]] = {}
        self._load_lock = asyncio.Lock()
        self._update_queue: Dict[int, asyncio.Task] = {}

    async def cog_load(self):
        """Load all sticky messages into cache when cog loads"""
        await self.load_cache()
        print("✅ StickyMessages cog loaded")

    async def cog_unload(self):
        """Cancel any pending updates when cog unloads"""
        for task in self._update_queue.values():
            task.cancel()
        self._update_queue.clear()

    async def load_cache(self, guild_id: Optional[int] = None):
        """Load sticky messages into cache with improved efficiency"""
        async with self._load_lock:
            db = Database()
            try:
                if guild_id:
                    rows = await db.fetchall(
                        "SELECT * FROM sticky_messages WHERE guild_id = ? AND enabled = 1",
                        (guild_id,)
                    )
                else:
                    rows = await db.fetchall(
                        "SELECT * FROM sticky_messages WHERE enabled = 1"
                    )
                
                # Clear cache for affected channels
                if guild_id:
                    # Only clear channels from this guild
                    to_remove = []
                    for cid in self.cache:
                        channel = self.bot.get_channel(cid)
                        if channel and channel.guild and channel.guild.id == guild_id:
                            to_remove.append(cid)
                    for cid in to_remove:
                        del self.cache[cid]
                else:
                    self.cache.clear()
                
                # Load new data
                for row in rows:
                    channel_id = row['channel_id']
                    if channel_id not in self.cache:
                        self.cache[channel_id] = []
                    
                    self.cache[channel_id].append({
                        "id": row['id'],
                        "content": row['content'],
                        "interval": row['interval'],
                        "last_message_id": row['last_message_id'],
                        "is_embed": row['is_embed'],
                        "embed_json": row['embed_json'],
                        "enabled": row['enabled']
                    })
                
            finally:
                await db.close()

    def _format_message(self, content: str, message: discord.Message, guild: discord.Guild) -> str:
        """Format message with placeholders"""
        replacements = {
            "{user}": message.author.mention,
            "{user.name}": message.author.name,
            "{user.display_name}": message.author.display_name,
            "{server}": guild.name,
            "{membercount}": str(guild.member_count),
            "{time}": datetime.utcnow().strftime("%H:%M"),
            "{date}": datetime.utcnow().strftime("%Y-%m-%d"),
            "{channel}": message.channel.mention
        }
        for key, value in replacements.items():
            content = content.replace(key, value)
        return content

    async def _update_sticky_message(self, channel: discord.TextChannel, sticky: Dict[str, Any], trigger_message: discord.Message):
        """Update a sticky message (send new, delete old)"""
        try:
            # Delete old message if exists
            if sticky["last_message_id"]:
                try:
                    old_msg = await channel.fetch_message(sticky["last_message_id"])
                    await old_msg.delete()
                except (discord.NotFound, discord.Forbidden):
                    pass
                except Exception as e:
                    print(f"Error deleting old sticky: {e}")
            
            # Send new message
            if sticky["is_embed"] and sticky["embed_json"]:
                try:
                    embed_data = json.loads(sticky["embed_json"])
                    embed = discord.Embed.from_dict(embed_data)
                    new_msg = await channel.send(embed=embed)
                except Exception as e:
                    print(f"Error sending embed sticky: {e}")
                    # Fallback to text
                    text = self._format_message(sticky["content"], trigger_message, trigger_message.guild)
                    new_msg = await channel.send(text)
            else:
                text = self._format_message(sticky["content"], trigger_message, trigger_message.guild)
                new_msg = await channel.send(text)
            
            # Update database
            db = Database()
            try:
                await db.execute(
                    "UPDATE sticky_messages SET last_message_id = ? WHERE id = ?",
                    (new_msg.id, sticky["id"])
                )
            finally:
                await db.close()
            
            # Update cache
            sticky["last_message_id"] = new_msg.id
            
        except discord.Forbidden:
            print(f"No permission to send sticky in {channel.name}")
        except Exception as e:
            print(f"Error updating sticky message: {e}")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        """Handle sticky message posting"""
        if message.author.bot or not message.guild:
            return
        
        channel_id = message.channel.id
        
        # Load cache for this channel if not present
        if channel_id not in self.cache:
            db = Database()
            try:
                rows = await db.fetchall(
                    "SELECT * FROM sticky_messages WHERE channel_id = ? AND enabled = 1",
                    (channel_id,)
                )
                if not rows:
                    return
                
                self.cache[channel_id] = []
                for row in rows:
                    self.cache[channel_id].append({
                        "id": row['id'],
                        "content": row['content'],
                        "interval": row['interval'],
                        "last_message_id": row['last_message_id'],
                        "is_embed": row['is_embed'],
                        "embed_json": row['embed_json'],
                        "enabled": row['enabled']
                    })
            finally:
                await db.close()
        
        # Rate limit protection
        now = time.time()
        if channel_id in self.cooldowns and now - self.cooldowns[channel_id] < 1:
            return
        self.cooldowns[channel_id] = now
        
        # Process all stickies in this channel
        for sticky in self.cache.get(channel_id, []):
            # Skip interval-based stickies (they need a separate handler)
            if sticky.get("interval", 0) > 0:
                continue
            
            # Skip if not enabled
            if not sticky.get("enabled", True):
                continue
            
            # Update the sticky message
            await self._update_sticky_message(message.channel, sticky, message)

    @commands.Cog.listener()
    async def on_message_interval(self):
        """Background task for interval-based stickies"""
        await self.bot.wait_until_ready()
        
        while not self.bot.is_closed():
            try:
                now = time.time()
                db = Database()
                
                # Get all interval-based stickies
                rows = await db.fetchall(
                    "SELECT * FROM sticky_messages WHERE enabled = 1 AND interval > 0"
                )
                
                for row in rows:
                    channel_id = row['channel_id']
                    interval = row['interval']
                    last_msg_id = row['last_message_id']
                    
                    # Check if enough time has passed
                    if last_msg_id:
                        try:
                            channel = self.bot.get_channel(channel_id)
                            if channel:
                                last_msg = await channel.fetch_message(last_msg_id)
                                msg_age = now - last_msg.created_at.timestamp()
                                if msg_age < interval:
                                    continue
                        except:
                            pass
                    
                    # Send interval sticky
                    channel = self.bot.get_channel(channel_id)
                    if channel:
                        sticky_data = {
                            "id": row['id'],
                            "content": row['content'],
                            "interval": row['interval'],
                            "last_message_id": row['last_message_id'],
                            "is_embed": row['is_embed'],
                            "embed_json": row['embed_json'],
                            "enabled": row['enabled']
                        }
                        # Create a dummy message for formatting
                        dummy_msg = discord.Object(id=0)
                        dummy_msg.author = self.bot.user
                        dummy_msg.guild = channel.guild
                        dummy_msg.channel = channel
                        
                        await self._update_sticky_message(channel, sticky_data, dummy_msg)
                
                await db.close()
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"Interval sticky error: {e}")
            
            await asyncio.sleep(30)  # Check every 30 seconds

    # ========== COMMANDS ==========
    
    @commands.group(name="sticky", aliases=["st"], invoke_without_command=True)
    @commands.has_permissions(manage_messages=True)
    async def sticky(self, ctx: commands.Context):
        """Sticky message management"""
        embed = discord.Embed(
            title="📌 Sticky Messages",
            description="```\n,,sticky add #channel <message>     - Add sticky\n,,sticky remove <id>                - Remove sticky\n,,sticky list [channel]             - List stickies\n,,sticky edit <id> <new>            - Edit content\n,,sticky interval <id> <seconds>    - Set repost interval\n,,sticky toggle <id>                - Enable/disable\n,,sticky embed <id> [json]          - Convert to embed\n,,sticky clear [channel]            - Remove all\n```",
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        embed.set_footer(text="Use {user}, {server}, {membercount}, {time} as placeholders")
        await ctx.send(embed=embed, ephemeral=True)

    @sticky.command(name="add")
    async def st_add(self, ctx: commands.Context, channel: discord.TextChannel, *, message: str):
        """Add a sticky message to a channel"""
        if len(message) > 2000:
            return await ctx.send("❌ Message too long. Max 2000 characters.", ephemeral=True)
        
        db = Database()
        try:
            cursor = await db.execute(
                "INSERT INTO sticky_messages (guild_id, channel_id, content) VALUES (?, ?, ?)",
                (ctx.guild.id, channel.id, message)
            )
            sticky_id = cursor.lastrowid
        finally:
            await db.close()
        
        # Add to cache
        if channel.id not in self.cache:
            self.cache[channel.id] = []
        
        sticky_data = {
            "id": sticky_id,
            "content": message,
            "interval": 0,
            "last_message_id": None,
            "is_embed": 0,
            "embed_json": None,
            "enabled": 1
        }
        self.cache[channel.id].append(sticky_data)
        
        # Send initial message
        try:
            formatted_msg = self._format_message(message, ctx.author, ctx.guild)
            new_msg = await channel.send(formatted_msg)
            
            # Update database with message ID
            db = Database()
            try:
                await db.execute(
                    "UPDATE sticky_messages SET last_message_id = ? WHERE id = ?",
                    (new_msg.id, sticky_id)
                )
            finally:
                await db.close()
            
            sticky_data["last_message_id"] = new_msg.id
            
        except discord.Forbidden:
            await ctx.send(f"⚠️ Could not send initial message in {channel.mention}. Check permissions.", ephemeral=True)
        
        embed = discord.Embed(
            title="✅ Sticky Added",
            description=f"Sticky #{sticky_id} added to {channel.mention}",
            color=Colors.SUCCESS,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Message", value=message[:200], inline=False)
        await ctx.send(embed=embed, ephemeral=True)

    @sticky.command(name="remove")
    async def st_remove(self, ctx: commands.Context, sticky_id: int):
        """Remove a sticky message by ID"""
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT * FROM sticky_messages WHERE id = ? AND guild_id = ?",
                (sticky_id, ctx.guild.id)
            )
            
            if not row:
                return await ctx.send(f"❌ Sticky #{sticky_id} not found.", ephemeral=True)
            
            # Delete the sticky message from channel
            if row['last_message_id']:
                channel = ctx.guild.get_channel(row['channel_id'])
                if channel:
                    try:
                        msg = await channel.fetch_message(row['last_message_id'])
                        await msg.delete()
                    except Exception:
                        pass
            
            # Delete from database
            await db.execute("DELETE FROM sticky_messages WHERE id = ?", (sticky_id,))
            
            # Remove from cache
            channel_id = row['channel_id']
            if channel_id in self.cache:
                self.cache[channel_id] = [s for s in self.cache[channel_id] if s["id"] != sticky_id]
                if not self.cache[channel_id]:
                    del self.cache[channel_id]
            
        finally:
            await db.close()
        
        await ctx.send(f"✅ Sticky #{sticky_id} removed.", ephemeral=True)

    @sticky.command(name="list")
    async def st_list(self, ctx: commands.Context, channel: discord.TextChannel = None):
        """List all sticky messages"""
        db = Database()
        try:
            if channel:
                rows = await db.fetchall(
                    "SELECT * FROM sticky_messages WHERE guild_id = ? AND channel_id = ? ORDER BY id",
                    (ctx.guild.id, channel.id)
                )
            else:
                rows = await db.fetchall(
                    "SELECT * FROM sticky_messages WHERE guild_id = ? ORDER BY channel_id, id",
                    (ctx.guild.id,)
                )
            
            if not rows:
                return await ctx.send("📋 No sticky messages in this server.", ephemeral=True)
            
            embed = discord.Embed(
                title="📌 Sticky Messages",
                description=f"Total: **{len(rows)}**",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            
            for row in rows:
                status = "🟢 ON" if row['enabled'] else "🔴 OFF"
                interval = f" (every {row['interval']}s)" if row['interval'] > 0 else ""
                embed.add_field(
                    name=f"#{row['id']} [{status}] <#{row['channel_id']}>",
                    value=f"```\n{row['content'][:80]}{'...' if len(row['content']) > 80 else ''}{interval}\n```",
                    inline=False
                )
            
            embed.set_footer(text="Use ,,sticky info <id> for details")
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @sticky.command(name="edit")
    async def st_edit(self, ctx: commands.Context, sticky_id: int, *, new_message: str):
        """Edit a sticky message's content"""
        if len(new_message) > 2000:
            return await ctx.send("❌ Message too long. Max 2000 characters.", ephemeral=True)
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT * FROM sticky_messages WHERE id = ? AND guild_id = ?",
                (sticky_id, ctx.guild.id)
            )
            
            if not row:
                return await ctx.send(f"❌ Sticky #{sticky_id} not found.", ephemeral=True)
            
            # Update database
            await db.execute(
                "UPDATE sticky_messages SET content = ? WHERE id = ?",
                (new_message, sticky_id)
            )
            
            # Update cache
            channel_id = row['channel_id']
            if channel_id in self.cache:
                for sticky in self.cache[channel_id]:
                    if sticky["id"] == sticky_id:
                        sticky["content"] = new_message
                        break
            
            # Update the actual message in channel
            if row['last_message_id']:
                channel = ctx.guild.get_channel(channel_id)
                if channel:
                    try:
                        old_msg = await channel.fetch_message(row['last_message_id'])
                        await old_msg.delete()
                    except Exception:
                        pass
                    
                    # Send new message
                    formatted_msg = self._format_message(new_message, ctx.author, ctx.guild)
                    if row['is_embed'] and row['embed_json']:
                        try:
                            embed_data = json.loads(row['embed_json'])
                            embed = discord.Embed.from_dict(embed_data)
                            new_msg = await channel.send(embed=embed)
                        except:
                            new_msg = await channel.send(formatted_msg)
                    else:
                        new_msg = await channel.send(formatted_msg)
                    
                    await db.execute(
                        "UPDATE sticky_messages SET last_message_id = ? WHERE id = ?",
                        (new_msg.id, sticky_id)
                    )
                    
                    # Update cache
                    for sticky in self.cache.get(channel_id, []):
                        if sticky["id"] == sticky_id:
                            sticky["last_message_id"] = new_msg.id
                            break
            
        finally:
            await db.close()
        
        await ctx.send(f"✅ Sticky #{sticky_id} updated.", ephemeral=True)

    @sticky.command(name="interval")
    async def st_interval(self, ctx: commands.Context, sticky_id: int, seconds: int):
        """Set interval for reposting (0 = off, >0 = repost every N seconds)"""
        if seconds < 0 or seconds > 86400:
            return await ctx.send("❌ Interval must be between 0 and 86400 seconds (24 hours).", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "UPDATE sticky_messages SET interval = ? WHERE id = ? AND guild_id = ?",
                (seconds, sticky_id, ctx.guild.id)
            )
            
            # Update cache
            for channel_id, stickies in self.cache.items():
                for sticky in stickies:
                    if sticky["id"] == sticky_id:
                        sticky["interval"] = seconds
                        break
                        
        finally:
            await db.close()
        
        status = f"every {seconds} seconds" if seconds > 0 else "disabled"
        await ctx.send(f"✅ Sticky #{sticky_id} interval set to: **{status}**", ephemeral=True)

    @sticky.command(name="toggle")
    async def st_toggle(self, ctx: commands.Context, sticky_id: int):
        """Toggle a sticky message on/off"""
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT * FROM sticky_messages WHERE id = ? AND guild_id = ?",
                (sticky_id, ctx.guild.id)
            )
            
            if not row:
                return await ctx.send(f"❌ Sticky #{sticky_id} not found.", ephemeral=True)
            
            new_state = 0 if row['enabled'] else 1
            await db.execute(
                "UPDATE sticky_messages SET enabled = ? WHERE id = ?",
                (new_state, sticky_id)
            )
            
            channel_id = row['channel_id']
            
            if new_state == 0:  # Turning OFF
                # Remove from cache
                if channel_id in self.cache:
                    self.cache[channel_id] = [s for s in self.cache[channel_id] if s["id"] != sticky_id]
                    if not self.cache[channel_id]:
                        del self.cache[channel_id]
                
                # Delete the message
                if row['last_message_id']:
                    channel = ctx.guild.get_channel(channel_id)
                    if channel:
                        try:
                            msg = await channel.fetch_message(row['last_message_id'])
                            await msg.delete()
                        except Exception:
                            pass
            else:  # Turning ON
                # Add to cache
                if channel_id not in self.cache:
                    self.cache[channel_id] = []
                
                sticky_data = {
                    "id": row['id'],
                    "content": row['content'],
                    "interval": row['interval'],
                    "last_message_id": row['last_message_id'],
                    "is_embed": row['is_embed'],
                    "embed_json": row['embed_json'],
                    "enabled": 1
                }
                self.cache[channel_id].append(sticky_data)
                
                # Send new message
                channel = ctx.guild.get_channel(channel_id)
                if channel:
                    try:
                        formatted_msg = self._format_message(row['content'], ctx.author, ctx.guild)
                        if row['is_embed'] and row['embed_json']:
                            embed_data = json.loads(row['embed_json'])
                            embed = discord.Embed.from_dict(embed_data)
                            new_msg = await channel.send(embed=embed)
                        else:
                            new_msg = await channel.send(formatted_msg)
                        
                        await db.execute(
                            "UPDATE sticky_messages SET last_message_id = ? WHERE id = ?",
                            (new_msg.id, sticky_id)
                        )
                        sticky_data["last_message_id"] = new_msg.id
                    except Exception as e:
                        print(f"Error sending sticky on toggle: {e}")
            
        finally:
            await db.close()
        
        await ctx.send(f"✅ Sticky #{sticky_id} turned **{'ON' if new_state else 'OFF'}**.", ephemeral=True)

    @sticky.command(name="embed")
    async def st_embed(self, ctx: commands.Context, sticky_id: int, *, embed_json: str = None):
        """Convert sticky to embed mode (provide JSON or no args to disable)"""
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT * FROM sticky_messages WHERE id = ? AND guild_id = ?",
                (sticky_id, ctx.guild.id)
            )
            
            if not row:
                return await ctx.send(f"❌ Sticky #{sticky_id} not found.", ephemeral=True)
            
            if embed_json:
                # Validate JSON
                try:
                    json.loads(embed_json)
                except json.JSONDecodeError:
                    return await ctx.send("❌ Invalid JSON format.", ephemeral=True)
                
                await db.execute(
                    "UPDATE sticky_messages SET is_embed = 1, embed_json = ? WHERE id = ?",
                    (embed_json, sticky_id)
                )
                
                # Update cache
                channel_id = row['channel_id']
                if channel_id in self.cache:
                    for sticky in self.cache[channel_id]:
                        if sticky["id"] == sticky_id:
                            sticky["is_embed"] = 1
                            sticky["embed_json"] = embed_json
                            break
                
                status = "ON"
            else:
                await db.execute(
                    "UPDATE sticky_messages SET is_embed = 0, embed_json = NULL WHERE id = ?",
                    (sticky_id,)
                )
                
                # Update cache
                channel_id = row['channel_id']
                if channel_id in self.cache:
                    for sticky in self.cache[channel_id]:
                        if sticky["id"] == sticky_id:
                            sticky["is_embed"] = 0
                            sticky["embed_json"] = None
                            break
                
                status = "OFF"
            
        finally:
            await db.close()
        
        await ctx.send(f"✅ Sticky #{sticky_id} embed mode: **{status}**", ephemeral=True)

    @sticky.command(name="info")
    async def st_info(self, ctx: commands.Context, sticky_id: int):
        """Show detailed information about a sticky message"""
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT * FROM sticky_messages WHERE id = ? AND guild_id = ?",
                (sticky_id, ctx.guild.id)
            )
            
            if not row:
                return await ctx.send(f"❌ Sticky #{sticky_id} not found.", ephemeral=True)
            
            channel = ctx.guild.get_channel(row['channel_id'])
            
            embed = discord.Embed(
                title=f"📌 Sticky #{sticky_id}",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Channel", value=channel.mention if channel else f"#{row['channel_id']}", inline=True)
            embed.add_field(name="Status", value="🟢 Enabled" if row['enabled'] else "🔴 Disabled", inline=True)
            embed.add_field(name="Interval", value=f"{row['interval']}s" if row['interval'] > 0 else "Disabled", inline=True)
            embed.add_field(name="Embed Mode", value="✅ On" if row['is_embed'] else "❌ Off", inline=True)
            embed.add_field(name="Content", value=f"```\n{row['content'][:500]}{'...' if len(row['content']) > 500 else ''}\n```", inline=False)
            
            if row['is_embed'] and row['embed_json']:
                embed.add_field(name="Embed JSON", value=f"```json\n{row['embed_json'][:300]}{'...' if len(row['embed_json']) > 300 else ''}\n```", inline=False)
            
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @sticky.command(name="clear")
    @commands.has_permissions(administrator=True)
    async def st_clear(self, ctx: commands.Context, channel: discord.TextChannel = None):
        """Clear all sticky messages in a channel or entire server"""
        db = Database()
        try:
            if channel:
                rows = await db.fetchall(
                    "SELECT * FROM sticky_messages WHERE guild_id = ? AND channel_id = ?",
                    (ctx.guild.id, channel.id)
                )
            else:
                rows = await db.fetchall(
                    "SELECT * FROM sticky_messages WHERE guild_id = ?",
                    (ctx.guild.id,)
                )
            
            if not rows:
                return await ctx.send("📋 No sticky messages to clear.", ephemeral=True)
            
            count = 0
            for row in rows:
                # Delete the message
                if row['last_message_id']:
                    ch = ctx.guild.get_channel(row['channel_id'])
                    if ch:
                        try:
                            msg = await ch.fetch_message(row['last_message_id'])
                            await msg.delete()
                        except Exception:
                            pass
                
                # Delete from database
                await db.execute("DELETE FROM sticky_messages WHERE id = ?", (row['id'],))
                
                # Remove from cache
                ch_id = row['channel_id']
                if ch_id in self.cache:
                    self.cache[ch_id] = [s for s in self.cache[ch_id] if s["id"] != row['id']]
                    if not self.cache[ch_id]:
                        del self.cache[ch_id]
                
                count += 1
            
            await ctx.send(f"✅ Cleared **{count}** sticky messages.", ephemeral=True)
            
        finally:
            await db.close()


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    cog = StickyMessages(bot)
    await bot.add_cog(cog)
    await cog.load_cache()
    # Start interval background task
    bot.loop.create_task(cog.on_message_interval())
    print("✅ StickyMessages cog loaded")