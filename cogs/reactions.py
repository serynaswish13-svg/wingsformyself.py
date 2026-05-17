import discord
from discord.ext import commands
from systems.database import Database
from datetime import datetime
import random
import re
import asyncio
from typing import Optional, Dict, Any, List

# Try to import Colors, fallback if not available
try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2d8a4e
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c


class Reactions(commands.Cog):
    """Reaction roles and popularity system"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._rr_cache: Dict[int, Dict[str, int]] = {}  # message_id -> {emoji: role_id}
        self._rr_message_cache: Dict[int, int] = {}  # message_id -> channel_id
        self._popularity_cache: Dict[int, Dict[str, Any]] = {}
        self._cache_ttl = 60  # 60 seconds cache

    async def cog_load(self):
        """Load reaction roles into cache when cog loads"""
        await self._load_rr_cache()
        print("✅ Reactions cog loaded")

    async def _load_rr_cache(self):
        """Load all reaction roles into cache"""
        db = Database()
        try:
            # Load reaction role mappings
            rows = await db.fetchall(
                "SELECT message_id, emoji, role_id FROM reaction_role_emojis"
            )
            for row in rows:
                msg_id = row['message_id']
                if msg_id not in self._rr_cache:
                    self._rr_cache[msg_id] = {}
                self._rr_cache[msg_id][row['emoji']] = row['role_id']
            
            # Load message channel mappings
            msg_rows = await db.fetchall(
                "SELECT message_id, channel_id FROM reaction_roles"
            )
            for row in msg_rows:
                self._rr_message_cache[row['message_id']] = row['channel_id']
                
        finally:
            await db.close()

    async def _invalidate_rr_cache(self, message_id: int = None):
        """Invalidate reaction role cache"""
        if message_id:
            self._rr_cache.pop(message_id, None)
            self._rr_message_cache.pop(message_id, None)
        else:
            self._rr_cache.clear()
            self._rr_message_cache.clear()

    # ========== REACTION ROLE LISTENERS ==========
    
    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        """Handle reaction role assignment and popularity system"""
        if not payload.member or payload.member.bot:
            return
        
        guild = self.bot.get_guild(payload.guild_id)
        if not guild:
            return
        
        db = Database()
        
        try:
            # ========== REACTION ROLES ==========
            if payload.message_id in self._rr_cache:
                emoji_str = str(payload.emoji)
                if emoji_str in self._rr_cache[payload.message_id]:
                    role_id = self._rr_cache[payload.message_id][emoji_str]
                    role = guild.get_role(role_id)
                    if role:
                        # Check role hierarchy
                        if role.position < guild.me.top_role.position:
                            try:
                                await payload.member.add_roles(role, reason="Reaction role")
                            except discord.Forbidden:
                                pass
                            except Exception as e:
                                print(f"Error adding reaction role: {e}")
            
            # ========== POPULARITY SYSTEM ==========
            # Check if popularity system is enabled
            enabled = await db.fetchone(
                "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'popularity_enabled'",
                (guild.id,)
            )
            if not enabled or enabled.get('value') != '1':
                return
            
            # Get threshold
            threshold_result = await db.fetchone(
                "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'popularity_threshold'",
                (guild.id,)
            )
            threshold = int(threshold_result['value']) if threshold_result else 5
            
            # Get popularity role
            pop_role_result = await db.fetchone(
                "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'popularity_role'",
                (guild.id,)
            )
            pop_role_id = int(pop_role_result['value']) if pop_role_result else None
            
            # Check or create tracking entry
            track = await db.fetchone(
                "SELECT * FROM reaction_tracking WHERE message_id = ?",
                (payload.message_id,)
            )
            
            if track:
                new_count = track['reaction_count'] + 1
                await db.execute(
                    "UPDATE reaction_tracking SET reaction_count = ?, last_updated = ? WHERE message_id = ?",
                    (new_count, datetime.utcnow().isoformat(), payload.message_id)
                )
                
                # Check if threshold reached
                if new_count >= threshold and track['reaction_count'] < threshold:
                    author = guild.get_member(track['author_id'])
                    if author:
                        channel = guild.get_channel(payload.channel_id)
                        if channel:
                            messages = [
                                f"🎉 {author.mention} just became popular!",
                                f"⭐ {author.mention} has the people's approval!",
                                f"🔥 Looks like {author.mention} said something great!",
                                f"💫 {author.mention} is on fire today!"
                            ]
                            await channel.send(random.choice(messages))
                        
                        # Award role if configured
                        if pop_role_id:
                            role = guild.get_role(pop_role_id)
                            if role and role not in author.roles:
                                if role.position < guild.me.top_role.position:
                                    try:
                                        await author.add_roles(role, reason="Popularity reward")
                                        await channel.send(f"🏆 {author.mention} earned the {role.mention} role for being popular!")
                                    except Exception:
                                        pass
            else:
                # Check if user is reacting to their own message
                try:
                    channel = guild.get_channel(payload.channel_id)
                    if channel:
                        msg = await channel.fetch_message(payload.message_id)
                        if msg.author.id != payload.member.id:
                            await db.execute(
                                "INSERT INTO reaction_tracking (message_id, channel_id, guild_id, author_id, reaction_count) VALUES (?, ?, ?, ?, 1)",
                                (payload.message_id, payload.channel_id, guild.id, msg.author.id)
                            )
                except (discord.NotFound, discord.Forbidden):
                    pass
                
        except Exception as e:
            print(f"Error in on_raw_reaction_add: {e}")
        finally:
            await db.close()

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent):
        """Handle reaction role removal"""
        # Check if this is a reaction role message
        if payload.message_id in self._rr_cache:
            emoji_str = str(payload.emoji)
            if emoji_str in self._rr_cache[payload.message_id]:
                guild = self.bot.get_guild(payload.guild_id)
                if guild:
                    member = guild.get_member(payload.user_id)
                    if member and not member.bot:
                        role_id = self._rr_cache[payload.message_id][emoji_str]
                        role = guild.get_role(role_id)
                        if role and role in member.roles:
                            try:
                                await member.remove_roles(role, reason="Reaction role removed")
                            except Exception:
                                pass
        
        # Update popularity tracking (decrement count)
        db = Database()
        try:
            track = await db.fetchone(
                "SELECT reaction_count FROM reaction_tracking WHERE message_id = ?",
                (payload.message_id,)
            )
            if track and track['reaction_count'] > 0:
                await db.execute(
                    "UPDATE reaction_tracking SET reaction_count = reaction_count - 1, last_updated = ? WHERE message_id = ?",
                    (datetime.utcnow().isoformat(), payload.message_id)
                )
        except Exception:
            pass
        finally:
            await db.close()

    # ========== POPULARITY COMMANDS ==========
    
    @commands.hybrid_group(name="pop", aliases=["popularity", "popstar"])
    @commands.has_permissions(manage_guild=True)
    async def pop(self, ctx: commands.Context):
        """Popularity system commands"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="⭐ Popularity System",
                description="```\n,,pop on|off              - Enable/disable system\n,,pop threshold <n>        - Set reaction threshold (1-100)\n,,pop role @role           - Set reward role\n,,pop show                 - Show current config\n```",
                color=Colors.PRIMARY
            )
            await ctx.send(embed=embed, ephemeral=True)

    @pop.command(name="on")
    async def pop_on(self, ctx: commands.Context):
        """Enable popularity system"""
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'popularity_enabled', '1')",
                (ctx.guild.id,)
            )
            await ctx.send("✅ Popularity system **enabled**.", ephemeral=True)
        finally:
            await db.close()

    @pop.command(name="off")
    async def pop_off(self, ctx: commands.Context):
        """Disable popularity system"""
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'popularity_enabled', '0')",
                (ctx.guild.id,)
            )
            await ctx.send("✅ Popularity system **disabled**.", ephemeral=True)
        finally:
            await db.close()

    @pop.command(name="threshold")
    async def pop_threshold(self, ctx: commands.Context, count: int):
        """Set reaction threshold for popularity (1-100)"""
        if count < 1 or count > 100:
            return await ctx.send("❌ Threshold must be between 1 and 100.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'popularity_threshold', ?)",
                (ctx.guild.id, str(count))
            )
            await ctx.send(f"✅ Popularity threshold set to **{count}** reactions.", ephemeral=True)
        finally:
            await db.close()

    @pop.command(name="role")
    async def pop_role(self, ctx: commands.Context, role: discord.Role):
        """Set role to give when user becomes popular"""
        if role.position >= ctx.guild.me.top_role.position:
            return await ctx.send(f"❌ My role is not high enough to assign {role.mention}.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'popularity_role', ?)",
                (ctx.guild.id, str(role.id))
            )
            await ctx.send(f"✅ Popularity role set to {role.mention}", ephemeral=True)
        finally:
            await db.close()

    @pop.command(name="show")
    async def pop_show(self, ctx: commands.Context):
        """Show popularity system configuration"""
        db = Database()
        try:
            enabled = await db.fetchone(
                "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'popularity_enabled'",
                (ctx.guild.id,)
            )
            threshold = await db.fetchone(
                "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'popularity_threshold'",
                (ctx.guild.id,)
            )
            role_id = await db.fetchone(
                "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'popularity_role'",
                (ctx.guild.id,)
            )
            
            is_enabled = "🟢 ON" if (enabled and enabled['value'] == '1') else "🔴 OFF"
            thresh = threshold['value'] if threshold else "5"
            role = ctx.guild.get_role(int(role_id['value'])) if role_id else None
            
            embed = discord.Embed(
                title="⭐ Popularity System",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Status", value=f"```\n{is_enabled}\n```", inline=True)
            embed.add_field(name="Threshold", value=f"```\n{thresh} reactions\n```", inline=True)
            embed.add_field(name="Reward Role", value=f"```\n{role.mention if role else 'None'}\n```", inline=True)
            
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    # ========== REACTION ROLE COMMANDS ==========
    
    @commands.hybrid_command(name="rr", aliases=["reactionrole", "reactrole"])
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def rr(self, ctx: commands.Context, message_id: str, emoji: str, role: discord.Role):
        """Set a reaction role - ,,rr 1234567890 :emoji: @role"""
        # Validate message
        try:
            msg = await ctx.channel.fetch_message(int(message_id))
        except discord.NotFound:
            return await ctx.send("❌ Message not found. Make sure the message ID is correct.", ephemeral=True)
        except ValueError:
            return await ctx.send("❌ Invalid message ID.", ephemeral=True)
        
        # Validate role hierarchy
        if role.position >= ctx.guild.me.top_role.position:
            return await ctx.send(f"❌ My role is not high enough to assign {role.mention}.", ephemeral=True)
        
        # Validate emoji (try to add it to test)
        try:
            await msg.add_reaction(emoji)
        except Exception as e:
            return await ctx.send(f"❌ Invalid emoji: {e}", ephemeral=True)
        
        db = Database()
        try:
            # Save reaction role
            await db.execute(
                "INSERT OR IGNORE INTO reaction_roles (message_id, channel_id, guild_id) VALUES (?, ?, ?)",
                (msg.id, ctx.channel.id, ctx.guild.id)
            )
            await db.execute(
                "INSERT OR IGNORE INTO reaction_role_emojis (message_id, emoji, role_id) VALUES (?, ?, ?)",
                (msg.id, emoji, role.id)
            )
            
            # Update cache
            if msg.id not in self._rr_cache:
                self._rr_cache[msg.id] = {}
            self._rr_cache[msg.id][emoji] = role.id
            self._rr_message_cache[msg.id] = ctx.channel.id
            
            embed = discord.Embed(
                title="✅ Reaction Role Set",
                description=f"{emoji} → {role.mention}",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            embed.set_footer(text=f"Message ID: {msg.id}")
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @commands.hybrid_command(name="reactionrolelist", aliases=["reactionroles", "rrlist"])
    @commands.has_permissions(manage_roles=True)
    async def rr_list(self, ctx: commands.Context):
        """List all reaction roles in this server"""
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT r.message_id, r.channel_id, e.emoji, e.role_id "
                "FROM reaction_roles r "
                "JOIN reaction_role_emojis e ON r.message_id = e.message_id "
                "WHERE r.guild_id = ?",
                (ctx.guild.id,)
            )
            
            if not rows:
                embed = discord.Embed(
                    title="📋 Reaction Roles",
                    description="No reaction roles configured.\nUse `,,rr <message_id> <emoji> @role` to add one.",
                    color=Colors.PRIMARY
                )
                return await ctx.send(embed=embed, ephemeral=True)
            
            embed = discord.Embed(
                title="📋 Reaction Roles",
                description=f"Total: **{len(rows)}** reaction role mappings",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            
            current_message = None
            field_value = []
            
            for row in rows:
                channel = ctx.guild.get_channel(row['channel_id'])
                role = ctx.guild.get_role(row['role_id'])
                
                if not channel or not role:
                    continue
                
                if row['message_id'] != current_message:
                    if current_message is not None and field_value:
                        embed.add_field(
                            name=f"Message: {current_message}",
                            value="\n".join(field_value),
                            inline=False
                        )
                    current_message = row['message_id']
                    field_value = [f"Channel: {channel.mention}\n{row['emoji']} → {role.mention}"]
                else:
                    field_value.append(f"{row['emoji']} → {role.mention}")
            
            if field_value:
                embed.add_field(
                    name=f"Message: {current_message}",
                    value="\n".join(field_value),
                    inline=False
                )
            
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @commands.hybrid_command(name="rrremove", aliases=["reactionroleremove", "rrrm"])
    @commands.has_permissions(manage_roles=True)
    async def rr_remove(self, ctx: commands.Context, message_id: int, emoji: str):
        """Remove a reaction role"""
        db = Database()
        try:
            # Check if exists
            exists = await db.fetchone(
                "SELECT 1 FROM reaction_role_emojis WHERE message_id = ? AND emoji = ?",
                (message_id, emoji)
            )
            
            if not exists:
                return await ctx.send(f"❌ No reaction role found for message {message_id} with emoji {emoji}.", ephemeral=True)
            
            await db.execute(
                "DELETE FROM reaction_role_emojis WHERE message_id = ? AND emoji = ?",
                (message_id, emoji)
            )
            
            # Check if message has any reaction roles left
            remaining = await db.fetchone(
                "SELECT 1 FROM reaction_role_emojis WHERE message_id = ?",
                (message_id,)
            )
            
            if not remaining:
                await db.execute(
                    "DELETE FROM reaction_roles WHERE message_id = ?",
                    (message_id,)
                )
            
            # Invalidate cache
            await self._invalidate_rr_cache(message_id)
            
            await ctx.send(f"✅ Removed reaction role: {emoji}", ephemeral=True)
            
        finally:
            await db.close()

    @commands.hybrid_command(name="rrclear", aliases=["reactionroleclear", "rrcl"])
    @commands.has_permissions(administrator=True)
    async def rr_clear(self, ctx: commands.Context, message_id: int):
        """Remove all reaction roles from a message"""
        db = Database()
        try:
            await db.execute(
                "DELETE FROM reaction_role_emojis WHERE message_id = ?",
                (message_id,)
            )
            await db.execute(
                "DELETE FROM reaction_roles WHERE message_id = ?",
                (message_id,)
            )
            
            # Invalidate cache
            await self._invalidate_rr_cache(message_id)
            
            await ctx.send(f"✅ Cleared all reaction roles from message {message_id}.", ephemeral=True)
            
        finally:
            await db.close()

    # ========== STATS COMMANDS ==========
    
    @commands.hybrid_command(name="popstats", aliases=["popularitystats"])
    @commands.has_permissions(manage_messages=True)
    async def pop_stats(self, ctx: commands.Context):
        """Show popularity statistics leaderboard"""
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT author_id, reaction_count FROM reaction_tracking WHERE guild_id = ? ORDER BY reaction_count DESC LIMIT 10",
                (ctx.guild.id,)
            )
            
            if not rows:
                embed = discord.Embed(
                    title="⭐ Popularity Leaderboard",
                    description="No popularity data yet. Reactions on messages will be tracked.",
                    color=Colors.PRIMARY
                )
                return await ctx.send(embed=embed, ephemeral=True)
            
            embed = discord.Embed(
                title="⭐ Popularity Leaderboard",
                description=f"Top {len(rows)} most reacted messages",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            
            for i, row in enumerate(rows, 1):
                user = ctx.guild.get_member(row['author_id'])
                name = user.display_name if user else f"Unknown User"
                medal = ["🥇", "🥈", "🥉"][i-1] if i <= 3 else f"{i}."
                
                embed.add_field(
                    name=f"{medal} {name}",
                    value=f"```\n{row['reaction_count']} reactions\n```",
                    inline=False
                )
            
            embed.set_footer(text="Popularity role is awarded automatically")
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    cog = Reactions(bot)
    await bot.add_cog(cog)
    await cog._load_rr_cache()
    print("✅ Reactions cog loaded")