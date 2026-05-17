import discord
from discord.ext import commands
from systems.database import Database
from datetime import datetime, timedelta
import asyncio
from typing import Optional, Dict, Any, List, Tuple

# Try to import Colors, fallback if not available
try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2d8a4e
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c


class Activity(commands.Cog):
    """Auto-roles based on activity milestones (messages, voice, level)"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.progress_cache: Dict[str, Dict[str, Any]] = {}
        self._cache_ttl = 60  # 60 seconds cache
        self._cache_time: Dict[str, float] = {}

    async def cog_load(self):
        """Called when cog loads"""
        print("✅ Activity cog loaded")

    def _get_cache_key(self, guild_id: int, member_id: int) -> str:
        """Generate cache key for member progress"""
        return f"{guild_id}:{member_id}"

    async def _get_cached_progress(self, guild_id: int, member_id: int) -> Optional[Dict[str, Any]]:
        """Get cached member progress"""
        key = self._get_cache_key(guild_id, member_id)
        if key in self.progress_cache and key in self._cache_time:
            if datetime.utcnow().timestamp() - self._cache_time[key] < self._cache_ttl:
                return self.progress_cache[key]
            else:
                del self.progress_cache[key]
                del self._cache_time[key]
        return None

    async def _set_cached_progress(self, guild_id: int, member_id: int, data: Dict[str, Any]):
        """Cache member progress"""
        key = self._get_cache_key(guild_id, member_id)
        self.progress_cache[key] = data
        self._cache_time[key] = datetime.utcnow().timestamp()

    async def _get_member_stats(self, guild_id: int, member_id: int) -> Dict[str, Any]:
        """Get member stats from database with caching"""
        # Check cache first
        cached = await self._get_cached_progress(guild_id, member_id)
        if cached:
            return cached
        
        db = Database()
        try:
            stats = await db.fetchone(
                "SELECT messages, voice_time, level FROM user_stats WHERE user_id = ? AND guild_id = ?",
                (member_id, guild_id)
            )
            
            if not stats:
                stats = {'messages': 0, 'voice_time': 0, 'level': 1}
            
            await self._set_cached_progress(guild_id, member_id, stats)
            return stats
        finally:
            await db.close()

    async def _invalidate_cache(self, guild_id: int, member_id: int):
        """Invalidate cache for a member"""
        key = self._get_cache_key(guild_id, member_id)
        self.progress_cache.pop(key, None)
        self._cache_time.pop(key, None)

    # ========== COMMANDS ==========
    
    @commands.hybrid_group(name="activerole", aliases=["act", "arr", "activityrole"])
    @commands.has_permissions(manage_roles=True)
    async def activerole(self, ctx: commands.Context):
        """Auto-roles based on activity milestones."""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="🎯 Activity Roles",
                description="```\nAuto-assign roles when members hit activity milestones.\n```",
                color=Colors.PRIMARY
            )
            embed.add_field(
                name="📋 Commands",
                value="```\n,,activerole add @role <type> <value>  - Add activity role\n,,activerole remove @role             - Remove activity role\n,,activerole list                     - List all activity roles\n,,activerole check @member            - Check member progress\n,,activerole reset @member            - Reset member's progress\n,,activerole info                     - Show system info\n```",
                inline=False
            )
            embed.add_field(
                name="📊 Types",
                value="```\nmsg   - Messages sent\nvoice - Hours in voice channels\nlevel - Server level (from leveling system)\n```",
                inline=False
            )
            embed.set_footer(text="Activity roles are checked automatically on milestone reach")
            await ctx.send(embed=embed, ephemeral=True)

    @activerole.command(name="add")
    async def activerole_add(self, ctx: commands.Context, role: discord.Role, condition: str, value: int):
        """Add an activity role - ,,activerole add @role msg 100"""
        condition_lower = condition.lower()
        if condition_lower not in ("msg", "voice", "level"):
            return await ctx.send("❌ Type must be: `msg`, `voice`, or `level`.", ephemeral=True)
        
        if value < 1:
            return await ctx.send("❌ Value must be at least 1.", ephemeral=True)
        
        if value > 100000:
            return await ctx.send("❌ Value too high. Maximum is 100,000.", ephemeral=True)
        
        if role.is_default() or role.managed:
            return await ctx.send("❌ Cannot use that role (default or managed).", ephemeral=True)
        
        if role.position >= ctx.guild.me.top_role.position:
            return await ctx.send("❌ My role is not high enough to assign that role.", ephemeral=True)
        
        db = Database()
        try:
            # Check if role already exists for this type
            existing = await db.fetchone(
                "SELECT 1 FROM activity_roles WHERE guild_id = ? AND role_id = ? AND condition_type = ?",
                (ctx.guild.id, role.id, condition_lower)
            )
            
            if existing:
                await db.execute(
                    "UPDATE activity_roles SET condition_value = ? WHERE guild_id = ? AND role_id = ? AND condition_type = ?",
                    (value, ctx.guild.id, role.id, condition_lower)
                )
                msg = f"✅ Updated {role.mention} to require **{condition_lower} = {value}**"
            else:
                await db.execute(
                    "INSERT INTO activity_roles (guild_id, role_id, condition_type, condition_value) VALUES (?, ?, ?, ?)",
                    (ctx.guild.id, role.id, condition_lower, value)
                )
                msg = f"✅ {role.mention} will be given when **{condition_lower}** reaches **{value}**"
            
            await ctx.send(msg, ephemeral=True)
            
        finally:
            await db.close()

    @activerole.command(name="remove")
    async def activerole_remove(self, ctx: commands.Context, role: discord.Role):
        """Remove an activity role - ,,activerole remove @role"""
        db = Database()
        try:
            # Check if role exists in config
            existing = await db.fetchone(
                "SELECT 1 FROM activity_roles WHERE guild_id = ? AND role_id = ?",
                (ctx.guild.id, role.id)
            )
            if not existing:
                return await ctx.send(f"❌ {role.mention} is not configured as an activity role.", ephemeral=True)
            
            await db.execute(
                "DELETE FROM activity_roles WHERE guild_id = ? AND role_id = ?",
                (ctx.guild.id, role.id)
            )
            
            # Optionally remove the role from members who have it
            remove_from_members = await ctx.send(
                f"⚠️ Remove {role.mention} from all members who have it? Reply with `yes` within 15 seconds.",
                ephemeral=True
            )
            
            def check(m):
                return m.author == ctx.author and m.content.lower() == 'yes' and m.channel == ctx.channel
            
            try:
                await self.bot.wait_for('message', timeout=15.0, check=check)
                # Remove role from all members
                removed = 0
                for member in ctx.guild.members:
                    if role in member.roles:
                        try:
                            await member.remove_roles(role, reason="Activity role removed")
                            removed += 1
                        except Exception:
                            pass
                await ctx.send(f"✅ Removed {role.mention} from **{removed}** members.", ephemeral=True)
            except asyncio.TimeoutError:
                await ctx.send(f"✅ Activity role removed (roles not cleaned up).", ephemeral=True)
            
        finally:
            await db.close()

    @activerole.command(name="list")
    async def activerole_list(self, ctx: commands.Context):
        """List all activity roles - ,,activerole list"""
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT role_id, condition_type, condition_value FROM activity_roles WHERE guild_id = ? ORDER BY condition_value",
                (ctx.guild.id,)
            )
            
            if not rows:
                embed = discord.Embed(
                    title="🎯 Activity Roles",
                    description="No activity roles configured.\nUse `,,activerole add @role msg 100` to add one.",
                    color=Colors.PRIMARY
                )
                return await ctx.send(embed=embed, ephemeral=True)
            
            embed = discord.Embed(
                title="🎯 Activity Roles",
                description=f"Total: **{len(rows)}** configured",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            
            msg_roles = []
            voice_roles = []
            level_roles = []
            
            for row in rows:
                role = ctx.guild.get_role(row['role_id'])
                if not role:
                    continue
                
                line = f"• {role.mention} › **{row['condition_value']}**"
                if row['condition_type'] == 'msg':
                    msg_roles.append(line)
                elif row['condition_type'] == 'voice':
                    voice_roles.append(f"• {role.mention} › **{row['condition_value']} hours**")
                elif row['condition_type'] == 'level':
                    level_roles.append(line)
            
            if msg_roles:
                embed.add_field(name="📝 Messages", value="\n".join(msg_roles[:15]), inline=False)
            if voice_roles:
                embed.add_field(name="🎙️ Voice Hours", value="\n".join(voice_roles[:15]), inline=False)
            if level_roles:
                embed.add_field(name="📈 Level", value="\n".join(level_roles[:15]), inline=False)
            
            embed.set_footer(text="Roles are assigned automatically when milestones are reached")
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @activerole.command(name="check")
    async def activerole_check(self, ctx: commands.Context, member: discord.Member):
        """Check a member's progress - ,,activerole check @user"""
        stats = await self._get_member_stats(ctx.guild.id, member.id)
        
        db = Database()
        try:
            roles_data = await db.fetchall(
                "SELECT role_id, condition_type, condition_value FROM activity_roles WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            if not roles_data:
                return await ctx.send("📋 No activity roles configured for this server.", ephemeral=True)
            
            voice_hours = stats['voice_time'] // 3600
            voice_minutes = (stats['voice_time'] % 3600) // 60
            
            embed = discord.Embed(
                title=f"🎯 {member.display_name}'s Activity Progress",
                description=f"```\n📝 Messages: {stats['messages']:,}\n🎙️ Voice Time: {voice_hours}h {voice_minutes}m\n📈 Level: {stats['level']}\n```",
                color=member.color if member.color.value != 0 else Colors.PRIMARY
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            
            earned = []
            progress_lines = []
            
            for role_data in roles_data:
                role = ctx.guild.get_role(role_data['role_id'])
                if not role:
                    continue
                
                current = 0
                if role_data['condition_type'] == 'msg':
                    current = stats['messages']
                elif role_data['condition_type'] == 'voice':
                    current = voice_hours
                elif role_data['condition_type'] == 'level':
                    current = stats['level']
                
                target = role_data['condition_value']
                has_role = role in member.roles
                
                if current >= target:
                    if has_role:
                        status = "✅ OWNED"
                    else:
                        status = "🎯 READY (auto-assign on next check)"
                    earned.append(role.mention)
                else:
                    # Calculate progress bar
                    bar_length = 10
                    filled = int((current / target) * bar_length) if target > 0 else 0
                    filled = min(filled, bar_length)
                    bar = "█" * filled + "░" * (bar_length - filled)
                    status = f"`{bar}` {current}/{target}"
                    progress_lines.append(f"{status} › {role.name}")
            
            if earned:
                embed.add_field(name="🏆 Earned/Ready Roles", value=" ".join(earned[:10]), inline=False)
            
            if progress_lines:
                embed.add_field(name="📊 Progress", value="\n".join(progress_lines[:12]), inline=False)
            
            if len(progress_lines) > 12:
                embed.set_footer(text=f"+ {len(progress_lines) - 12} more roles")
            
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @activerole.command(name="reset")
    @commands.has_permissions(administrator=True)
    async def activerole_reset(self, ctx: commands.Context, member: discord.Member):
        """Reset a member's activity progress (admin only)"""
        # Confirm reset
        confirm_msg = await ctx.send(
            f"⚠️ Are you sure you want to reset **{member.display_name}**'s activity progress?\n"
            f"This will remove all activity roles and reset stats.\n"
            f"Reply with `yes` within 15 seconds to confirm.",
            ephemeral=True
        )
        
        def check(m):
            return m.author == ctx.author and m.content.lower() == 'yes' and m.channel == ctx.channel
        
        try:
            await self.bot.wait_for('message', timeout=15.0, check=check)
        except asyncio.TimeoutError:
            await ctx.send("❌ Reset cancelled.", ephemeral=True)
            return
        
        db = Database()
        try:
            # Get all activity roles
            roles_data = await db.fetchall(
                "SELECT role_id FROM activity_roles WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            # Remove activity roles from member
            removed = 0
            for role_data in roles_data:
                role = ctx.guild.get_role(role_data['role_id'])
                if role and role in member.roles:
                    try:
                        await member.remove_roles(role, reason="Activity reset by admin")
                        removed += 1
                    except Exception:
                        pass
            
            # Reset stats in database
            await db.execute(
                "UPDATE user_stats SET messages = 0, voice_time = 0, xp = 0, level = 1 WHERE user_id = ? AND guild_id = ?",
                (member.id, ctx.guild.id)
            )
            
            # Invalidate cache
            await self._invalidate_cache(ctx.guild.id, member.id)
            
            embed = discord.Embed(
                title="✅ Activity Reset",
                description=f"Reset {member.mention}'s activity progress.",
                color=Colors.WARNING,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Roles Removed", value=str(removed), inline=True)
            embed.add_field(name="Stats Reset", value="Messages, Voice Time, XP, Level", inline=True)
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @activerole.command(name="info")
    async def activerole_info(self, ctx: commands.Context):
        """Show activity role system info"""
        db = Database()
        try:
            total_roles = await db.fetchone(
                "SELECT COUNT(*) as count FROM activity_roles WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            members_with_stats = await db.fetchone(
                "SELECT COUNT(DISTINCT user_id) as count FROM user_stats WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            # Count how many members have earned activity roles
            members_with_roles = 0
            roles_data = await db.fetchall(
                "SELECT role_id FROM activity_roles WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            role_ids = [r['role_id'] for r in roles_data]
            if role_ids:
                # This is approximate - we'd need to check each member
                for member in ctx.guild.members:
                    for role_id in role_ids:
                        role = ctx.guild.get_role(role_id)
                        if role and role in member.roles:
                            members_with_roles += 1
                            break
            
            embed = discord.Embed(
                title="🎯 Activity Role System",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="📋 Configured Roles", value=f"```\n{total_roles['count'] or 0}\n```", inline=True)
            embed.add_field(name="👥 Tracked Members", value=f"```\n{members_with_stats['count'] or 0}\n```", inline=True)
            embed.add_field(name="🏆 Members with Roles", value=f"```\n{members_with_roles}\n```", inline=True)
            embed.add_field(name="⚙️ Auto-Assign", value="```\nEnabled\n```", inline=True)
            embed.set_footer(text="Roles are assigned automatically when milestones are reached")
            
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    # ========== PUBLIC METHODS FOR OTHER COGS ==========
    
    async def check_member(self, member: discord.Member, condition_type: str, current_value: int):
        """
        Check and assign roles for a member (called from other systems like leveling)
        
        Args:
            member: Discord member
            condition_type: "msg", "voice", or "level"
            current_value: Current value for the condition
        """
        if member.bot:
            return
        
        db = Database()
        try:
            # Get all roles that should be assigned based on this condition
            rows = await db.fetchall(
                "SELECT role_id, condition_value FROM activity_roles WHERE guild_id = ? AND condition_type = ? AND condition_value <= ?",
                (member.guild.id, condition_type, current_value)
            )
            
            assigned = []
            for row in rows:
                role = member.guild.get_role(row['role_id'])
                if role and role not in member.roles:
                    # Check role hierarchy
                    if role.position >= member.guild.me.top_role.position:
                        continue
                    try:
                        await member.add_roles(role, reason=f"Activity milestone: {condition_type} = {current_value}")
                        assigned.append(role.name)
                    except Exception:
                        pass
            
            if assigned:
                print(f"✅ Assigned roles to {member.name}: {', '.join(assigned)}")
                
        finally:
            await db.close()

    async def check_all_conditions(self, member: discord.Member) -> List[str]:
        """
        Check all conditions for a member (full sync)
        
        Args:
            member: Discord member
        
        Returns:
            List of assigned role names
        """
        if member.bot:
            return []
        
        stats = await self._get_member_stats(member.guild.id, member.id)
        messages = stats['messages']
        voice_hours = stats['voice_time'] // 3600
        level = stats['level']
        
        db = Database()
        try:
            # Get all activity roles
            rows = await db.fetchall(
                "SELECT role_id, condition_type, condition_value FROM activity_roles WHERE guild_id = ?",
                (member.guild.id,)
            )
            
            assigned = []
            for row in rows:
                role = member.guild.get_role(row['role_id'])
                if not role or role in member.roles:
                    continue
                
                if role.position >= member.guild.me.top_role.position:
                    continue
                
                current = 0
                if row['condition_type'] == 'msg':
                    current = messages
                elif row['condition_type'] == 'voice':
                    current = voice_hours
                elif row['condition_type'] == 'level':
                    current = level
                
                if current >= row['condition_value']:
                    try:
                        await member.add_roles(role, reason="Activity milestone check")
                        assigned.append(role.name)
                    except Exception:
                        pass
            
            return assigned
            
        finally:
            await db.close()


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    await bot.add_cog(Activity(bot))
    print("✅ Activity cog loaded")