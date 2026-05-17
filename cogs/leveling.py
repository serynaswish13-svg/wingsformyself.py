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


class Leveling(commands.Cog):
    """Advanced leveling system with XP, leaderboards, and role rewards"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.xp_cooldowns: Dict[int, datetime] = {}
        self._reward_cache: Dict[int, List[Tuple[int, int]]] = {}
        self._cache_time: Dict[int, float] = {}
        self._cache_ttl = 60  # 60 seconds cache

    async def cog_load(self):
        """Load reward cache when cog loads"""
        await self._load_reward_cache()
        print("✅ Leveling cog loaded")

    async def _load_reward_cache(self, guild_id: Optional[int] = None):
        """Load level rewards into cache"""
        db = Database()
        try:
            if guild_id:
                rows = await db.fetchall(
                    "SELECT setting, value FROM guild_settings WHERE guild_id = ? AND setting LIKE 'level_reward_%'",
                    (guild_id,)
                )
                self._reward_cache[guild_id] = []
                for row in rows:
                    level = int(row['setting'].replace("level_reward_", ""))
                    role_id = int(row['value'])
                    self._reward_cache[guild_id].append((level, role_id))
                self._cache_time[guild_id] = datetime.utcnow().timestamp()
            else:
                rows = await db.fetchall(
                    "SELECT guild_id, setting, value FROM guild_settings WHERE setting LIKE 'level_reward_%'"
                )
                self._reward_cache.clear()
                for row in rows:
                    gid = row['guild_id']
                    if gid not in self._reward_cache:
                        self._reward_cache[gid] = []
                    level = int(row['setting'].replace("level_reward_", ""))
                    role_id = int(row['value'])
                    self._reward_cache[gid].append((level, role_id))
                    self._cache_time[gid] = datetime.utcnow().timestamp()
        finally:
            await db.close()

    async def _get_rewards(self, guild_id: int) -> List[Tuple[int, int]]:
        """Get cached level rewards for a guild"""
        if guild_id in self._cache_time:
            if datetime.utcnow().timestamp() - self._cache_time[guild_id] > self._cache_ttl:
                await self._load_reward_cache(guild_id)
        
        return self._reward_cache.get(guild_id, [])

    def _calculate_xp_needed(self, level: int) -> int:
        """Calculate XP needed for next level using quadratic formula"""
        return 5 * (level ** 2) + 50 * level + 100

    async def _grant_rewards(self, member: discord.Member, new_level: int):
        """Grant role rewards for reaching new level"""
        rewards = await self._get_rewards(member.guild.id)
        
        granted = []
        for level, role_id in rewards:
            if new_level >= level:
                role = member.guild.get_role(role_id)
                if role and role not in member.roles:
                    try:
                        await member.add_roles(role, reason=f"Level {new_level} reward")
                        granted.append(role.name)
                    except Exception:
                        pass
        
        if granted:
            try:
                await member.send(f"🎉 You reached level **{new_level}** and earned: {', '.join(granted)}")
            except Exception:
                pass

    # ========== XP HANDLER ==========
    
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        """Handle XP gain on message send"""
        if message.author.bot or not message.guild:
            return
        
        # Check cooldown
        if message.author.id in self.xp_cooldowns:
            elapsed = (datetime.utcnow() - self.xp_cooldowns[message.author.id]).total_seconds()
            if elapsed < 5:
                return
        
        db = Database()
        try:
            # Get level config
            config = await db.fetchone(
                "SELECT * FROM level_config WHERE guild_id = ?",
                (message.guild.id,)
            )
            
            if not config or not config.get('enabled', 1):
                return
            
            xp_per_message = config.get('xp_per_message', 15)
            xp_cooldown = config.get('xp_cooldown', 60)
            level_up_channel_id = config.get('level_up_channel')
            level_up_message_template = config.get('level_up_message', '{user.mention} reached level {level}!')
            dm_on_level = config.get('dm_on_level', 0)
            
            # Check user cooldown
            if message.author.id in self.xp_cooldowns:
                elapsed = (datetime.utcnow() - self.xp_cooldowns[message.author.id]).total_seconds()
                if elapsed < xp_cooldown:
                    return
            
            # Get or create user stats
            user_stats = await db.fetchone(
                "SELECT * FROM levels WHERE user_id = ? AND guild_id = ?",
                (message.author.id, message.guild.id)
            )
            
            now = datetime.utcnow()
            level_up_channel = message.guild.get_channel(level_up_channel_id) if level_up_channel_id else message.channel
            
            if user_stats:
                # Check last XP time
                if user_stats.get('last_xp'):
                    last_xp = user_stats['last_xp']
                    if isinstance(last_xp, str):
                        last_xp = datetime.fromisoformat(last_xp)
                    if (now - last_xp).total_seconds() < xp_cooldown:
                        return
                
                current_xp = user_stats['xp']
                current_level = user_stats['level']
                new_xp = current_xp + xp_per_message
                needed_xp = self._calculate_xp_needed(current_level)
                
                if new_xp >= needed_xp:
                    # Level up!
                    new_level = current_level + 1
                    remaining_xp = new_xp - needed_xp
                    
                    await db.execute(
                        "UPDATE levels SET xp = ?, level = ?, last_xp = ? WHERE user_id = ? AND guild_id = ?",
                        (remaining_xp, new_level, now.isoformat(), message.author.id, message.guild.id)
                    )
                    
                    # Format level up message
                    level_msg = level_up_message_template.replace("{user.mention}", message.author.mention)
                    level_msg = level_msg.replace("{user.name}", message.author.name)
                    level_msg = level_msg.replace("{level}", str(new_level))
                    
                    # Send level up message
                    try:
                        await level_up_channel.send(f"🎉 {level_msg}")
                    except Exception:
                        pass
                    
                    # DM user if enabled
                    if dm_on_level:
                        try:
                            await message.author.send(f"🎉 You reached level **{new_level}** in {message.guild.name}!")
                        except Exception:
                            pass
                    
                    # Grant role rewards
                    await self._grant_rewards(message.author, new_level)
                    
                    # Check activity roles
                    act_cog = self.bot.get_cog("Activity")
                    if act_cog:
                        await act_cog.check_member(message.author, "level", new_level)
                    
                else:
                    # Update XP
                    await db.execute(
                        "UPDATE levels SET xp = ?, last_xp = ? WHERE user_id = ? AND guild_id = ?",
                        (new_xp, now.isoformat(), message.author.id, message.guild.id)
                    )
            else:
                # Create new user entry
                await db.execute(
                    "INSERT INTO levels (user_id, guild_id, xp, level, last_xp) VALUES (?, ?, ?, ?, ?)",
                    (message.author.id, message.guild.id, xp_per_message, 1, now.isoformat())
                )
            
            # Update cooldown
            self.xp_cooldowns[message.author.id] = now
            
            # Clean old cooldown entries
            if len(self.xp_cooldowns) > 500:
                old_keys = []
                for uid, timestamp in self.xp_cooldowns.items():
                    if (now - timestamp).total_seconds() > 3600:
                        old_keys.append(uid)
                for uid in old_keys:
                    del self.xp_cooldowns[uid]
                    
        except Exception as e:
            print(f"Leveling error: {e}")
        finally:
            await db.close()

    # ========== RANK COMMAND ==========
    
    @commands.group(name="level", aliases=["lvl", "rank"], invoke_without_command=True)
    async def level(self, ctx: commands.Context, user: discord.Member = None):
        """Check your or someone's rank - ,,level @user"""
        target = user or ctx.author
        
        db = Database()
        try:
            data = await db.fetchone(
                "SELECT * FROM levels WHERE user_id = ? AND guild_id = ?",
                (target.id, ctx.guild.id)
            )
            
            if not data:
                embed = discord.Embed(
                    title=f"📊 {target.display_name}",
                    description="No XP earned yet. Send messages to earn XP!",
                    color=Colors.PRIMARY,
                    timestamp=datetime.utcnow()
                )
                embed.set_thumbnail(url=target.display_avatar.url)
                return await ctx.send(embed=embed, ephemeral=True)
            
            current_xp = data['xp']
            current_level = data['level']
            needed_xp = self._calculate_xp_needed(current_level)
            progress = int((current_xp / needed_xp) * 100)
            bar_length = 15
            filled = int(bar_length * progress / 100)
            bar = "█" * filled + "░" * (bar_length - filled)
            
            # Get rank position
            rank_result = await db.fetchone(
                "SELECT COUNT(*) + 1 as rank FROM levels WHERE guild_id = ? AND (level > ? OR (level = ? AND xp > ?))",
                (ctx.guild.id, current_level, current_level, current_xp)
            )
            rank = rank_result['rank'] if rank_result else 1
            
            embed = discord.Embed(
                title=f"📊 {target.display_name}'s Rank",
                color=target.color if target.color.value != 0 else Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            embed.set_thumbnail(url=target.display_avatar.url)
            embed.add_field(name="📈 Level", value=f"```\n{current_level}\n```", inline=True)
            embed.add_field(name="🏆 Rank", value=f"```\n#{rank}\n```", inline=True)
            embed.add_field(name="✨ XP", value=f"```\n{current_xp:,} / {needed_xp:,}\n```", inline=True)
            embed.add_field(name="📊 Progress", value=f"```\n{bar} {progress}%\n```", inline=False)
            embed.set_footer(text=f"Next level: {needed_xp - current_xp:,} XP needed")
            
            await ctx.send(embed=embed)
            
        finally:
            await db.close()

    # ========== LEADERBOARD COMMAND ==========
    
    @level.command(name="leaderboard", aliases=["lb", "top"])
    async def level_leaderboard(self, ctx: commands.Context):
        """Show server level leaderboard"""
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT user_id, level, xp FROM levels WHERE guild_id = ? ORDER BY level DESC, xp DESC LIMIT 10",
                (ctx.guild.id,)
            )
            
            if not rows:
                return await ctx.send("📋 No one has earned XP yet. Send messages to get started!", ephemeral=True)
            
            embed = discord.Embed(
                title="🏆 Level Leaderboard",
                description=f"```\n{ctx.guild.name}\n```",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            
            if ctx.guild.icon:
                embed.set_thumbnail(url=ctx.guild.icon.url)
            
            for i, row in enumerate(rows, 1):
                user = ctx.guild.get_member(row['user_id'])
                name = user.display_name if user else f"Unknown User"
                medal = ["🥇", "🥈", "🥉"][i-1] if i <= 3 else f"{i}."
                
                embed.add_field(
                    name=f"{medal} {name}",
                    value=f"```\nLevel {row['level']} • {row['xp']:,} XP\n```",
                    inline=False
                )
            
            embed.set_footer(text="Keep chatting to level up!")
            await ctx.send(embed=embed)
            
        finally:
            await db.close()

    # ========== CONFIGURATION COMMANDS ==========
    
    @level.group(name="config", aliases=["cfg", "settings"], invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def level_config(self, ctx: commands.Context):
        """Leveling system configuration"""
        embed = discord.Embed(
            title="⚙️ Level Config Commands",
            description="```\n,,level config xp <amount>         - XP per message (1-100)\n,,level config cooldown <seconds>  - XP cooldown (5-300)\n,,level config channel #channel    - Level up channel\n,,level config message <text>      - Level up message\n,,level config dm on/off           - DM on level up\n,,level config toggle              - Enable/disable\n,,level config show                - Show config\n\n,,level set @user <lvl> [xp]      - Set user level\n,,level reset @user               - Reset user\n\n,,level reward add <lvl> @role    - Add level reward\n,,level reward remove <lvl>       - Remove level reward\n,,level reward list               - List rewards\n```",
            color=Colors.PRIMARY
        )
        embed.add_field(
            name="Placeholders",
            value="`{user.mention}`, `{user.name}`, `{level}`",
            inline=False
        )
        await ctx.send(embed=embed, ephemeral=True)

    @level_config.command(name="xp")
    async def cfg_xp(self, ctx: commands.Context, amount: int):
        """Set XP per message"""
        if amount < 1 or amount > 100:
            return await ctx.send("❌ XP per message must be between 1 and 100.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO level_config (guild_id, xp_per_message) VALUES (?, ?)",
                (ctx.guild.id, amount)
            )
            await ctx.send(f"✅ XP per message set to **{amount}**", ephemeral=True)
        finally:
            await db.close()

    @level_config.command(name="cooldown")
    async def cfg_cooldown(self, ctx: commands.Context, seconds: int):
        """Set XP cooldown between messages (seconds)"""
        if seconds < 5 or seconds > 300:
            return await ctx.send("❌ Cooldown must be between 5 and 300 seconds.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO level_config (guild_id, xp_cooldown) VALUES (?, ?)",
                (ctx.guild.id, seconds)
            )
            await ctx.send(f"✅ XP cooldown set to **{seconds}** seconds", ephemeral=True)
        finally:
            await db.close()

    @level_config.command(name="channel")
    async def cfg_channel(self, ctx: commands.Context, channel: discord.TextChannel):
        """Set channel for level up announcements"""
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO level_config (guild_id, level_up_channel) VALUES (?, ?)",
                (ctx.guild.id, channel.id)
            )
            await ctx.send(f"✅ Level up channel → {channel.mention}", ephemeral=True)
        finally:
            await db.close()

    @level_config.command(name="message")
    async def cfg_message(self, ctx: commands.Context, *, message: str):
        """Set custom level up message"""
        if len(message) > 200:
            return await ctx.send("❌ Message too long. Max 200 characters.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO level_config (guild_id, level_up_message) VALUES (?, ?)",
                (ctx.guild.id, message)
            )
            embed = discord.Embed(
                title="✅ Level Up Message Set",
                description=f"Preview: {message.replace('{user.mention}', ctx.author.mention).replace('{user.name}', ctx.author.name).replace('{level}', '5')}",
                color=Colors.SUCCESS
            )
            embed.set_footer(text="Placeholders: {user.mention}, {user.name}, {level}")
            await ctx.send(embed=embed, ephemeral=True)
        finally:
            await db.close()

    @level_config.command(name="dm")
    async def cfg_dm(self, ctx: commands.Context, setting: str):
        """Toggle DM on level up"""
        if setting.lower() not in ("on", "off"):
            return await ctx.send("❌ Use `on` or `off`", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO level_config (guild_id, dm_on_level) VALUES (?, ?)",
                (ctx.guild.id, 1 if setting.lower() == "on" else 0)
            )
            await ctx.send(f"✅ DM on level up: **{setting.upper()}**", ephemeral=True)
        finally:
            await db.close()

    @level_config.command(name="toggle")
    async def cfg_toggle(self, ctx: commands.Context):
        """Enable or disable the leveling system"""
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT enabled FROM level_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            new_state = 0 if (config and config.get('enabled')) else 1
            await db.execute(
                "INSERT OR REPLACE INTO level_config (guild_id, enabled) VALUES (?, ?)",
                (ctx.guild.id, new_state)
            )
            await ctx.send(f"✅ Leveling system: **{'ON' if new_state else 'OFF'}**", ephemeral=True)
        finally:
            await db.close()

    @level_config.command(name="show")
    async def cfg_show(self, ctx: commands.Context):
        """Show current leveling configuration"""
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT * FROM level_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            if not config:
                return await ctx.send("📋 No leveling configuration found. Using defaults.", ephemeral=True)
            
            channel = ctx.guild.get_channel(config.get('level_up_channel')) if config.get('level_up_channel') else None
            
            embed = discord.Embed(
                title="⚙️ Level Configuration",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Status", value=f"```\n{'ON' if config.get('enabled', 1) else 'OFF'}\n```", inline=True)
            embed.add_field(name="XP per Message", value=f"```\n{config.get('xp_per_message', 15)}\n```", inline=True)
            embed.add_field(name="Cooldown", value=f"```\n{config.get('xp_cooldown', 60)}s\n```", inline=True)
            embed.add_field(name="Level Up Channel", value=f"```\n{channel.mention if channel else 'Same channel'}\n```", inline=True)
            embed.add_field(name="DM on Level Up", value=f"```\n{'ON' if config.get('dm_on_level', 0) else 'OFF'}\n```", inline=True)
            embed.add_field(name="Message", value=f"```\n{config.get('level_up_message', '{user.mention} reached level {level}!')[:100]}\n```", inline=False)
            
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    # ========== ADMIN COMMANDS ==========
    
    @level.command(name="set")
    @commands.has_permissions(administrator=True)
    async def level_set(self, ctx: commands.Context, user: discord.Member, level: int, xp: int = 0):
        """Set a user's level and XP - ,,level set @user 10 500"""
        if level < 1 or level > 1000:
            return await ctx.send("❌ Level must be between 1 and 1000.", ephemeral=True)
        if xp < 0:
            return await ctx.send("❌ XP cannot be negative.", ephemeral=True)
        
        needed_xp = self._calculate_xp_needed(level)
        if xp > needed_xp:
            return await ctx.send(f"❌ XP cannot exceed {needed_xp} for level {level}.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO levels (user_id, guild_id, xp, level, last_xp) VALUES (?, ?, ?, ?, ?)",
                (user.id, ctx.guild.id, xp, level, datetime.utcnow().isoformat())
            )
            
            embed = discord.Embed(
                title="✅ Level Set",
                description=f"Set {user.mention} to Level **{level}** with **{xp}** XP",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @level.command(name="reset")
    @commands.has_permissions(administrator=True)
    async def level_reset(self, ctx: commands.Context, user: discord.Member):
        """Reset a user's level and XP"""
        # Confirm reset
        confirm_msg = await ctx.send(
            f"⚠️ Are you sure you want to reset {user.mention}'s level and XP?\n"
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
            await db.execute(
                "DELETE FROM levels WHERE user_id = ? AND guild_id = ?",
                (user.id, ctx.guild.id)
            )
            
            embed = discord.Embed(
                title="✅ Level Reset",
                description=f"Reset {user.mention}'s level and XP",
                color=Colors.WARNING,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    # ========== REWARD COMMANDS ==========
    
    @level.group(name="reward", invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def level_reward(self, ctx: commands.Context):
        """Manage level rewards"""
        embed = discord.Embed(
            title="🏆 Level Rewards",
            description="```\n,,level reward add <level> @role  - Add reward\n,,level reward remove <level>       - Remove reward\n,,level reward list                  - List rewards\n```",
            color=Colors.PRIMARY
        )
        embed.add_field(
            name="How it works",
            value="When a user reaches the specified level, they automatically receive the role.",
            inline=False
        )
        await ctx.send(embed=embed, ephemeral=True)

    @level_reward.command(name="add")
    async def reward_add(self, ctx: commands.Context, level: int, role: discord.Role):
        """Add a role reward for reaching a level"""
        if level < 1 or level > 1000:
            return await ctx.send("❌ Level must be between 1 and 1000.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?)",
                (ctx.guild.id, f"level_reward_{level}", str(role.id))
            )
            
            # Invalidate cache
            self._reward_cache.pop(ctx.guild.id, None)
            self._cache_time.pop(ctx.guild.id, None)
            
            embed = discord.Embed(
                title="✅ Reward Added",
                description=f"Level **{level}** → {role.mention}",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @level_reward.command(name="remove")
    async def reward_remove(self, ctx: commands.Context, level: int):
        """Remove a level reward"""
        db = Database()
        try:
            # Check if reward exists
            existing = await db.fetchone(
                "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = ?",
                (ctx.guild.id, f"level_reward_{level}")
            )
            if not existing:
                return await ctx.send(f"❌ No reward found for level {level}.", ephemeral=True)
            
            await db.execute(
                "DELETE FROM guild_settings WHERE guild_id = ? AND setting = ?",
                (ctx.guild.id, f"level_reward_{level}")
            )
            
            # Invalidate cache
            self._reward_cache.pop(ctx.guild.id, None)
            self._cache_time.pop(ctx.guild.id, None)
            
            embed = discord.Embed(
                title="✅ Reward Removed",
                description=f"Removed reward for Level **{level}**",
                color=Colors.WARNING,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @level_reward.command(name="list")
    async def reward_list(self, ctx: commands.Context):
        """List all level rewards"""
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT setting, value FROM guild_settings WHERE guild_id = ? AND setting LIKE 'level_reward_%' ORDER BY setting",
                (ctx.guild.id,)
            )
            
            if not rows:
                embed = discord.Embed(
                    title="🏆 Level Rewards",
                    description="No level rewards configured.\nUse `,,level reward add <level> @role` to add one.",
                    color=Colors.PRIMARY
                )
                return await ctx.send(embed=embed, ephemeral=True)
            
            embed = discord.Embed(
                title="🏆 Level Rewards",
                description=f"Total: **{len(rows)}** rewards",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            
            for row in rows:
                level = int(row['setting'].replace("level_reward_", ""))
                role = ctx.guild.get_role(int(row['value']))
                if role:
                    embed.add_field(name=f"Level {level}", value=role.mention, inline=True)
            
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    await bot.add_cog(Leveling(bot))
    print("✅ Leveling cog loaded")