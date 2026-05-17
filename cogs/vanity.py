import discord
from discord.ext import commands
from systems.database import Database
from datetime import datetime
import asyncio
from typing import Optional, Dict, Any, List, Tuple

# Try to import Colors and formatters, fallback if not available
try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2d8a4e
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c

try:
    from utils.formatters import format_date
except ImportError:
    def format_date(dt: datetime) -> str:
        return dt.strftime("%Y-%m-%d %H:%M UTC") if dt else "Never"


class Vanity(commands.Cog):
    """Vanity role system - grants roles based on user presence (status, activity, name)"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._vanity_check_task: Optional[asyncio.Task] = None
        self._last_scan: Dict[int, datetime] = {}
        self._config_cache: Dict[int, Dict[str, Any]] = {}
        self._cache_ttl = 60  # 60 seconds cache

    async def cog_load(self):
        """Start vanity check loop when cog loads"""
        self._vanity_check_task = asyncio.create_task(self._check_vanity_loop())
        print("✅ Vanity cog loaded")

    async def cog_unload(self):
        """Cancel vanity check loop when cog unloads"""
        if self._vanity_check_task:
            self._vanity_check_task.cancel()
        self._config_cache.clear()

    async def _get_guild_config(self, guild_id: int) -> Dict[str, Any]:
        """Get vanity configuration for a guild with caching"""
        if guild_id in self._config_cache:
            return self._config_cache[guild_id]
        
        db = Database()
        try:
            config = {
                'enabled': False,
                'code': None,
                'role_id': None,
                'channel_id': None,
                'strict': False
            }
            
            # Get all vanity settings
            rows = await db.fetchall(
                "SELECT setting, value FROM guild_settings WHERE guild_id = ? AND setting LIKE 'vanity_%'",
                (guild_id,)
            )
            
            for row in rows:
                setting = row['setting'].replace('vanity_', '')
                if setting == 'enabled':
                    config['enabled'] = row['value'] == '1'
                elif setting == 'code':
                    config['code'] = row['value']
                elif setting == 'role':
                    config['role_id'] = int(row['value']) if row['value'] else None
                elif setting == 'channel':
                    config['channel_id'] = int(row['value']) if row['value'] else None
                elif setting == 'strict':
                    config['strict'] = row['value'] == '1'
            
            self._config_cache[guild_id] = config
            return config
            
        finally:
            await db.close()

    async def _invalidate_cache(self, guild_id: int):
        """Invalidate cache for a guild"""
        self._config_cache.pop(guild_id, None)

    def _get_user_text(self, member: discord.Member, include_status: bool = False) -> str:
        """Get all text from user for vanity matching"""
        parts = []
        
        # Activities
        for activity in member.activities:
            if isinstance(activity, (discord.CustomActivity, discord.Activity, discord.Streaming)):
                if activity.name:
                    parts.append(activity.name)
            elif isinstance(activity, discord.Game):
                if activity.name:
                    parts.append(activity.name)
        
        # Name and nickname
        if member.nick:
            parts.append(member.nick)
        parts.append(member.name)
        
        # Status (if strict mode)
        if include_status:
            parts.append(str(member.status.value))
        
        return ' '.join(parts).lower()

    def _check_match(self, member: discord.Member, code: str, strict: bool) -> bool:
        """Check if member matches vanity code"""
        if not code:
            return False
        
        user_text = self._get_user_text(member, strict)
        return code.lower() in user_text

    async def _scan_guild(self, guild: discord.Guild) -> Tuple[int, int, List[str], List[str]]:
        """Scan guild for vanity matches and update roles"""
        config = await self._get_guild_config(guild.id)
        
        if not config['enabled'] or not config['code'] or not config['role_id']:
            return 0, 0, [], []
        
        role = guild.get_role(config['role_id'])
        if not role:
            return 0, 0, [], []
        
        # Check role hierarchy
        if role.position >= guild.me.top_role.position:
            return 0, 0, [], []
        
        log_channel = guild.get_channel(config['channel_id']) if config['channel_id'] else None
        added = []
        removed = []
        added_count = 0
        removed_count = 0
        
        # Process members in batches to avoid rate limits
        for member in guild.members:
            if member.bot:
                continue
            
            has_match = self._check_match(member, config['code'], config['strict'])
            has_role = role in member.roles
            
            if has_match and not has_role:
                try:
                    await member.add_roles(role, reason=f"Vanity reward: {config['code']}")
                    added_count += 1
                    added.append(member.mention)
                    if len(added) <= 10 and log_channel:
                        await log_channel.send(f"🎭 {member.mention} earned the vanity role.")
                except Exception as e:
                    print(f"Error adding vanity role to {member}: {e}")
                    
            elif not has_match and has_role:
                try:
                    await member.remove_roles(role, reason=f"Vanity removed: {config['code']}")
                    removed_count += 1
                    removed.append(member.mention)
                    if len(removed) <= 10 and log_channel:
                        await log_channel.send(f"📤 {member.mention} lost the vanity role.")
                except Exception as e:
                    print(f"Error removing vanity role from {member}: {e}")
            
            # Small delay to avoid rate limits during large scans
            await asyncio.sleep(0.05)
        
        self._last_scan[guild.id] = datetime.utcnow()
        
        return added_count, removed_count, added[:10], removed[:10]

    async def _check_vanity_loop(self):
        """Background task to periodically scan all guilds"""
        await self.bot.wait_until_ready()
        
        while not self.bot.is_closed():
            try:
                db = Database()
                try:
                    # Get all guilds with vanity enabled
                    rows = await db.fetchall(
                        "SELECT guild_id FROM guild_settings WHERE setting = 'vanity_enabled' AND value = '1'"
                    )
                    
                    for row in rows:
                        guild = self.bot.get_guild(row['guild_id'])
                        if guild:
                            await self._scan_guild(guild)
                            
                finally:
                    await db.close()
                    
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"Vanity loop error: {e}")
            
            await asyncio.sleep(300)  # Scan every 5 minutes

    # ========== COMMANDS ==========
    
    @commands.group(name="vanity", aliases=["v"], invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def vanity(self, ctx: commands.Context):
        """Vanity role system - grants roles based on user presence"""
        embed = discord.Embed(
            title="🎭 Vanity Role System",
            description="```\n,,vanity code <text>       - Set vanity keyword\n,,vanity role @role        - Set reward role\n,,vanity channel #channel  - Set log channel\n,,vanity strict on/off     - Enable strict mode (checks status)\n,,vanity on|off            - Enable/disable system\n,,vanity check @user       - Check if user matches\n,,vanity scan              - Manual server scan\n,,vanity show              - Show current config\n,,vanity stats             - Show statistics\n,,vanity reset             - Reset all settings\n```",
            color=Colors.PRIMARY
        )
        embed.add_field(
            name="How it works",
            value="Users who have the vanity keyword in their **name, nickname, activity, or status** (strict mode) will receive the reward role.",
            inline=False
        )
        embed.add_field(
            name="Examples",
            value="• `,,vanity code Wings` - Users with 'Wings' in presence get role\n• `,,vanity strict on` - Also checks custom status\n• `,,vanity role @Member` - Role to grant",
            inline=False
        )
        await ctx.send(embed=embed, ephemeral=True)

    @vanity.command(name="code")
    async def v_code(self, ctx: commands.Context, *, code: str):
        """Set vanity keyword - ,,vanity code Wings"""
        if len(code) > 50:
            return await ctx.send("❌ Code must be 50 characters or less.", ephemeral=True)
        
        if len(code) < 2:
            return await ctx.send("❌ Code must be at least 2 characters.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'vanity_code', ?)",
                (ctx.guild.id, code)
            )
            await self._invalidate_cache(ctx.guild.id)
            
            embed = discord.Embed(
                title="✅ Vanity Code Set",
                description=f"Code: `{code}`\nUsers with this keyword in their presence will get the reward role.",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @vanity.command(name="role")
    async def v_role(self, ctx: commands.Context, role: discord.Role):
        """Set reward role - ,,vanity role @VanityMember"""
        if role.is_default() or role.managed:
            return await ctx.send("❌ Cannot use that role (default or managed).", ephemeral=True)
        
        if role.position >= ctx.guild.me.top_role.position:
            return await ctx.send(f"❌ My role is not high enough to assign {role.mention}.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'vanity_role', ?)",
                (ctx.guild.id, str(role.id))
            )
            await self._invalidate_cache(ctx.guild.id)
            
            embed = discord.Embed(
                title="✅ Reward Role Set",
                description=f"Reward role: {role.mention}",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @vanity.command(name="channel")
    async def v_channel(self, ctx: commands.Context, channel: discord.TextChannel):
        """Set log channel - ,,vanity channel #logs"""
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'vanity_channel', ?)",
                (ctx.guild.id, str(channel.id))
            )
            await self._invalidate_cache(ctx.guild.id)
            
            embed = discord.Embed(
                title="✅ Log Channel Set",
                description=f"Log channel: {channel.mention}",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @vanity.command(name="strict")
    async def v_strict(self, ctx: commands.Context, state: str):
        """Enable strict mode (also checks user status) - ,,vanity strict on"""
        if state.lower() not in ("on", "off"):
            return await ctx.send("❌ Use 'on' or 'off'", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'vanity_strict', ?)",
                (ctx.guild.id, "1" if state.lower() == "on" else "0")
            )
            await self._invalidate_cache(ctx.guild.id)
            
            embed = discord.Embed(
                title="✅ Strict Mode Updated",
                description=f"Strict mode: **{state.upper()}**\n{'Now checking user status (online, idle, dnd, etc.)' if state.lower() == 'on' else 'Only checking name, nickname, and activity'}",
                color=Colors.SUCCESS if state.lower() == "on" else Colors.WARNING,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @vanity.command(name="on")
    async def v_on(self, ctx: commands.Context):
        """Enable vanity system"""
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'vanity_enabled', '1')",
                (ctx.guild.id,)
            )
            await self._invalidate_cache(ctx.guild.id)
            
            embed = discord.Embed(
                title="✅ Vanity System Enabled",
                description="The system will now automatically scan and assign roles.",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @vanity.command(name="off")
    async def v_off(self, ctx: commands.Context):
        """Disable vanity system"""
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'vanity_enabled', '0')",
                (ctx.guild.id,)
            )
            await self._invalidate_cache(ctx.guild.id)
            
            embed = discord.Embed(
                title="✅ Vanity System Disabled",
                description="The system will no longer scan or assign roles.",
                color=Colors.WARNING,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @vanity.command(name="check")
    async def v_check(self, ctx: commands.Context, member: discord.Member):
        """Check if a user matches the vanity code - ,,vanity check @user"""
        config = await self._get_guild_config(ctx.guild.id)
        
        if not config['code']:
            return await ctx.send("❌ No vanity code set. Use `,,vanity code <text>` first.", ephemeral=True)
        
        has_match = self._check_match(member, config['code'], config['strict'])
        
        # Get user's presence details
        activities = []
        for activity in member.activities:
            if isinstance(activity, (discord.CustomActivity, discord.Activity, discord.Streaming)):
                activities.append(activity.name or "Unknown")
            elif isinstance(activity, discord.Game):
                activities.append(activity.name or "Unknown")
        
        activity_text = ', '.join(activities) if activities else "None"
        
        embed = discord.Embed(
            title="🎭 Vanity Check",
            color=Colors.SUCCESS if has_match else Colors.ERROR,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="User", value=member.mention, inline=True)
        embed.add_field(name="Vanity Code", value=f"```\n{config['code']}\n```", inline=True)
        embed.add_field(name="Result", value=f"```\n{'✅ MATCH' if has_match else '❌ NO MATCH'}\n```", inline=True)
        
        embed.add_field(
            name="Details",
            value=f"```\nName: {member.name}\nNickname: {member.nick or 'None'}\nStatus: {str(member.status.value) if config['strict'] else 'Not checked'}\nActivity: {activity_text[:100]}\n```",
            inline=False
        )
        
        embed.set_thumbnail(url=member.display_avatar.url)
        await ctx.send(embed=embed, ephemeral=True)

    @vanity.command(name="scan")
    @commands.has_permissions(administrator=True)
    async def v_scan(self, ctx: commands.Context):
        """Manually scan the server for vanity matches"""
        await ctx.defer(ephemeral=True)
        
        config = await self._get_guild_config(ctx.guild.id)
        
        if not config['code']:
            return await ctx.send("❌ No vanity code set. Use `,,vanity code <text>` first.", ephemeral=True)
        
        if not config['role_id']:
            return await ctx.send("❌ No reward role set. Use `,,vanity role @role` first.", ephemeral=True)
        
        status_msg = await ctx.send("🔄 Scanning server for vanity matches...", ephemeral=True)
        
        added_count, removed_count, added, removed = await self._scan_guild(ctx.guild)
        
        embed = discord.Embed(
            title="✅ Vanity Scan Complete",
            color=Colors.SUCCESS,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Roles Added", value=f"```\n{added_count}\n```", inline=True)
        embed.add_field(name="Roles Removed", value=f"```\n{removed_count}\n```", inline=True)
        
        if added:
            embed.add_field(name="Added to", value="\n".join(added), inline=False)
        if removed:
            embed.add_field(name="Removed from", value="\n".join(removed), inline=False)
        
        last_scan = self._last_scan.get(ctx.guild.id)
        if last_scan:
            embed.set_footer(text=f"Last scan: {format_date(last_scan)}")
        
        await status_msg.edit(content=None, embed=embed)

    @vanity.command(name="show")
    async def v_show(self, ctx: commands.Context):
        """Show current vanity configuration"""
        config = await self._get_guild_config(ctx.guild.id)
        
        role = ctx.guild.get_role(config['role_id']) if config['role_id'] else None
        log_channel = ctx.guild.get_channel(config['channel_id']) if config['channel_id'] else None
        
        embed = discord.Embed(
            title="🎭 Vanity Configuration",
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Status", value=f"```\n{'🟢 ON' if config['enabled'] else '🔴 OFF'}\n```", inline=True)
        embed.add_field(name="Vanity Code", value=f"```\n{config['code'] or 'Not set'}\n```", inline=True)
        embed.add_field(name="Reward Role", value=f"```\n{role.mention if role else 'Not set'}\n```", inline=True)
        embed.add_field(name="Log Channel", value=f"```\n{log_channel.mention if log_channel else 'Not set'}\n```", inline=True)
        embed.add_field(name="Strict Mode", value=f"```\n{'ON' if config['strict'] else 'OFF'}\n```", inline=True)
        
        last_scan = self._last_scan.get(ctx.guild.id)
        if last_scan:
            embed.set_footer(text=f"Last scan: {format_date(last_scan)}")
        
        await ctx.send(embed=embed, ephemeral=True)

    @vanity.command(name="reset")
    @commands.has_permissions(administrator=True)
    async def v_reset(self, ctx: commands.Context):
        """Reset all vanity settings"""
        # Confirm reset
        confirm_msg = await ctx.send(
            "⚠️ Are you sure you want to reset all vanity settings?\n"
            "This will remove the vanity role from all members.\n"
            "Reply with `yes` within 15 seconds to confirm.",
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
            # Get the vanity role before reset
            config = await self._get_guild_config(ctx.guild.id)
            vanity_role = ctx.guild.get_role(config['role_id']) if config['role_id'] else None
            
            # Remove vanity role from all members
            if vanity_role:
                removed = 0
                for member in ctx.guild.members:
                    if vanity_role in member.roles:
                        try:
                            await member.remove_roles(vanity_role, reason="Vanity system reset")
                            removed += 1
                            await asyncio.sleep(0.05)  # Rate limit protection
                        except Exception:
                            pass
                await ctx.send(f"📤 Removed vanity role from **{removed}** members.", ephemeral=True)
            
            # Delete all vanity settings
            await db.execute(
                "DELETE FROM guild_settings WHERE guild_id = ? AND setting LIKE 'vanity_%'",
                (ctx.guild.id,)
            )
            
            # Invalidate cache
            await self._invalidate_cache(ctx.guild.id)
            self._last_scan.pop(ctx.guild.id, None)
            
            embed = discord.Embed(
                title="✅ Vanity System Reset",
                description="All vanity settings have been reset to defaults.",
                color=Colors.WARNING,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @vanity.command(name="stats")
    async def v_stats(self, ctx: commands.Context):
        """Show vanity system statistics"""
        config = await self._get_guild_config(ctx.guild.id)
        
        if not config['code'] or not config['role_id']:
            return await ctx.send("❌ Vanity system not fully configured.", ephemeral=True)
        
        role = ctx.guild.get_role(config['role_id'])
        if not role:
            return await ctx.send("❌ Reward role not found.", ephemeral=True)
        
        members_with_role = len([m for m in ctx.guild.members if not m.bot and role in m.roles])
        
        embed = discord.Embed(
            title="🎭 Vanity Statistics",
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Vanity Code", value=f"```\n{config['code']}\n```", inline=True)
        embed.add_field(name="Reward Role", value=f"```\n{role.name}\n```", inline=True)
        embed.add_field(name="Members with Role", value=f"```\n{members_with_role:,}\n```", inline=True)
        embed.add_field(name="Server Members", value=f"```\n{len([m for m in ctx.guild.members if not m.bot]):,}\n```", inline=True)
        embed.add_field(name="Strict Mode", value=f"```\n{'ON' if config['strict'] else 'OFF'}\n```", inline=True)
        
        if members_with_role > 0:
            percentage = (members_with_role / len([m for m in ctx.guild.members if not m.bot])) * 100
            embed.add_field(name="Percentage", value=f"```\n{percentage:.1f}%\n```", inline=True)
        
        last_scan = self._last_scan.get(ctx.guild.id)
        if last_scan:
            embed.set_footer(text=f"Last scan: {format_date(last_scan)}")
        
        await ctx.send(embed=embed, ephemeral=True)


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    await bot.add_cog(Vanity(bot))
    print("✅ Vanity cog loaded")