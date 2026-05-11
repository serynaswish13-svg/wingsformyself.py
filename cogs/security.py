import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
from datetime import datetime, timedelta
import asyncio
from collections import defaultdict

class Security(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.raid_cache = defaultdict(list)
        self.cleanup_task = bot.loop.create_task(self.cleanup_raid_cache())

    async def cog_unload(self):
        self.cleanup_task.cancel()

    async def cleanup_raid_cache(self):
        """Clean old raid cache entries"""
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                now = datetime.utcnow()
                for key in list(self.raid_cache.keys()):
                    self.raid_cache[key] = [
                        t for t in self.raid_cache[key] 
                        if (now - t).total_seconds() < 60
                    ]
                    if not self.raid_cache[key]:
                        del self.raid_cache[key]
            except:
                pass
            await asyncio.sleep(30)

    # ========== ANTI-NUKE LISTENERS ==========
    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        """Anti-nuke: detect mass channel creation"""
        await self._check_raid(channel.guild, "channel_create")

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        """Log channel deletion"""
        await self._log_security(channel.guild, "channel_delete", f"#{channel.name} deleted")
        await self._check_raid(channel.guild, "channel_delete")

    @commands.Cog.listener()
    async def on_guild_role_create(self, role):
        """Anti-nuke: detect mass role creation"""
        await self._check_raid(role.guild, "role_create")

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role):
        """Log role deletion"""
        await self._log_security(role.guild, "role_delete", f"{role.name} deleted")
        await self._check_raid(role.guild, "role_delete")

    @commands.Cog.listener()
    async def on_member_ban(self, guild, user):
        """Anti-nuke: detect mass bans"""
        await self._check_raid(guild, "ban")
        await self._log_security(guild, "user_ban", f"{user} banned")

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        """Log member kicks/leaves"""
        # This fires for both kicks and leaves, so we check audit log for kicks
        async for entry in member.guild.audit_logs(limit=5, action=discord.AuditLogAction.kick):
            if entry.target.id == member.id and (datetime.utcnow() - entry.created_at).total_seconds() < 5:
                await self._log_security(member.guild, "user_kick", f"{member} kicked by {entry.user}")
                await self._check_raid(member.guild, "kick")
                break

    async def _check_raid(self, guild, action_type):
        """Track actions per minute; if threshold exceeded, trigger raid mode"""
        db = Database()
        config = await db.fetch(
            "SELECT raid_mode, antinuke_ban, antinuke_kick, antinuke_channel_delete, antinuke_role_delete FROM guild_config WHERE guild_id=?",
            (guild.id,)
        )
        await db.close()
        
        if not config or not config.get('raid_mode'):
            return

        now = datetime.utcnow()
        key = f"{guild.id}_{action_type}"
        self.raid_cache[key].append(now)
        
        # Clean old entries
        self.raid_cache[key] = [
            t for t in self.raid_cache[key] 
            if (now - t).total_seconds() < 60
        ]

        # Threshold: 5+ actions in 60 seconds = raid
        if len(self.raid_cache[key]) >= 5:
            await self._log_security(guild, "raid_alert", f"Raid detected! ({action_type} x{len(self.raid_cache[key])} in 60s)")
            await self._lockdown(guild)

    async def _lockdown(self, guild):
        """Lock all channels and notify admins"""
        count = 0
        for channel in guild.text_channels:
            try:
                await channel.set_permissions(guild.default_role, send_messages=False)
                count += 1
            except:
                pass
        
        # Log the lockdown
        await self._log_security(guild, "lockdown", f"Server locked down due to raid detection")
        
        # Notify in first available channel
        for channel in guild.text_channels:
            if channel.permissions_for(guild.me).send_messages:
                embed = discord.Embed(
                    title="🔒 RAID DETECTED",
                    description="```\nSuspicious activity detected. Server has been locked down.\nAdmins, please review security logs.\n```",
                    color=0xc62828,
                    timestamp=datetime.utcnow()
                )
                await channel.send(embed=embed)
                break

    async def _unlockdown(self, guild):
        """Unlock all channels"""
        count = 0
        for channel in guild.text_channels:
            try:
                await channel.set_permissions(guild.default_role, send_messages=None)
                count += 1
            except:
                pass
        return count

    async def _log_security(self, guild, action, details):
        """Log security event to database"""
        db = Database()
        await db.execute(
            "INSERT INTO security_logs (guild_id, action, target_id, timestamp) VALUES (?,?,?,?)",
            (guild.id, f"{action}: {details}", 0, datetime.utcnow().isoformat())
        )
        await db.close()

    # ========== ANTI-NUKE COMMANDS ==========
    @commands.hybrid_group(name="antinuke", aliases=["an"])
    @commands.has_permissions(administrator=True)
    async def antinuke(self, ctx):
        """Anti-nuke protection system"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="🍃 Anti-Nuke System",
                description="```\n,,antinuke on\n,,antinuke off\n,,antinuke status\n,,antinuke threshold <number>\n,,antinuke punish <ban|kick|none>\n```",
                color=0x2d8a4e
            )
            await ctx.send(embed=embed, ephemeral=True)

    @antinuke.command(name="on")
    async def an_on(self, ctx):
        """Enable anti-nuke protection"""
        db = Database()
        await db.execute("UPDATE guild_config SET raid_mode=1 WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send("🍃 Anti-nuke protection enabled.", ephemeral=True)

    @antinuke.command(name="off")
    async def an_off(self, ctx):
        """Disable anti-nuke protection"""
        db = Database()
        await db.execute("UPDATE guild_config SET raid_mode=0 WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send("Anti-nuke protection disabled.", ephemeral=True)

    @antinuke.command(name="status")
    async def an_status(self, ctx):
        """Check anti-nuke status"""
        db = Database()
        config = await db.fetch("SELECT raid_mode FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        status = "ON" if (config and config.get('raid_mode')) else "OFF"
        embed = discord.Embed(title="🍃 Anti-Nuke Status", color=0x2d8a4e)
        embed.add_field(name="Status", value=f"```\n{status}\n```", inline=True)
        embed.add_field(name="Actions Tracked", value="```\nchannel_create, channel_delete, role_create, role_delete, ban, kick\n```", inline=False)
        embed.add_field(name="Threshold", value="```\n5 actions per 60 seconds\n```", inline=True)
        await ctx.send(embed=embed, ephemeral=True)

    @antinuke.command(name="threshold")
    async def an_threshold(self, ctx, count: int):
        """Set raid detection threshold (3-20)"""
        if count < 3 or count > 20:
            return await ctx.send("Threshold must be between 3 and 20.", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'raid_threshold', ?)",
            (ctx.guild.id, str(count))
        )
        await db.close()
        await ctx.send(f"Raid detection threshold set to `{count}` actions per minute.", ephemeral=True)

    @antinuke.command(name="punish")
    async def an_punish(self, ctx, action: str):
        """Set punishment for detected raiders (ban, kick, none)"""
        valid = ["ban", "kick", "none"]
        if action.lower() not in valid:
            return await ctx.send(f"Action must be: {', '.join(valid)}", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'raid_punishment', ?)",
            (ctx.guild.id, action.lower())
        )
        await db.close()
        await ctx.send(f"Raid punishment set to `{action}`.", ephemeral=True)

    # ========== LOCKDOWN COMMANDS ==========
    @commands.hybrid_command(name="lockdown", aliases=["ld"])
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def lockdown(self, ctx):
        """Manually lock down the entire server"""
        count = 0
        for channel in ctx.guild.text_channels:
            try:
                await channel.set_permissions(ctx.guild.default_role, send_messages=False)
                count += 1
            except:
                pass
        
        await self._log_security(ctx.guild, "manual_lockdown", f"Lockdown initiated by {ctx.author}")
        
        embed = discord.Embed(
            title="🔒 LOCKDOWN ACTIVE",
            description=f"```\n{count} channels locked.\nUse ,,unlockdown to release.\n```",
            color=0xc62828,
            timestamp=datetime.utcnow()
        )
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="unlockdown", aliases=["uld"])
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def unlockdown(self, ctx):
        """Remove lockdown from all channels"""
        count = 0
        for channel in ctx.guild.text_channels:
            try:
                await channel.set_permissions(ctx.guild.default_role, send_messages=None)
                count += 1
            except:
                pass
        
        await self._log_security(ctx.guild, "manual_unlockdown", f"Unlockdown initiated by {ctx.author}")
        await ctx.send(f"🔓 Unlocked {count} channels.", ephemeral=True)

    # ========== SECURITY LOGS ==========
    @commands.hybrid_command(name="security", aliases=["sec", "logs"])
    @commands.has_permissions(administrator=True)
    async def security_logs(self, ctx):
        """View recent security events"""
        db = Database()
        rows = await db.fetchall(
            "SELECT action, timestamp FROM security_logs WHERE guild_id=? ORDER BY timestamp DESC LIMIT 20",
            (ctx.guild.id,)
        )
        await db.close()
        
        if not rows:
            return await ctx.send("```\nNo security events recorded.\n```", ephemeral=True)
        
        embed = discord.Embed(
            title="🍃 Security Logs",
            description=f"```\nLast 20 events\n```",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        
        for row in rows:
            ts = datetime.fromisoformat(row[1]) if isinstance(row[1], str) else row[1]
            embed.add_field(
                name=ts.strftime("%m/%d %H:%M:%S"),
                value=f"```\n{row[0][:50]}\n```",
                inline=False
            )
        
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="clearsecurity", aliases=["clearsec"])
    @commands.has_permissions(administrator=True)
    async def clear_security_logs(self, ctx):
        """Clear all security logs"""
        db = Database()
        await db.execute("DELETE FROM security_logs WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send("🍃 Security logs cleared.", ephemeral=True)

    # ========== WHITELIST SYSTEM ==========
    @commands.hybrid_group(name="whitelist", aliases=["wlusers"])
    @commands.has_permissions(administrator=True)
    async def whitelist(self, ctx):
        """Whitelist users to bypass anti-nuke"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="🍃 Whitelist System",
                description="```\n,,whitelist add @user\n,,whitelist remove @user\n,,whitelist list\n```",
                color=0x2d8a4e
            )
            await ctx.send(embed=embed, ephemeral=True)

    @whitelist.command(name="add")
    async def whitelist_add(self, ctx, user: discord.Member):
        """Add user to anti-nuke whitelist"""
        db = Database()
        await db.execute(
            "INSERT OR IGNORE INTO guild_settings (guild_id, setting, value) VALUES (?, 'whitelist_user', ?)",
            (ctx.guild.id, str(user.id))
        )
        await db.close()
        await ctx.send(f"🍃 Added {user.mention} to whitelist.", ephemeral=True)

    @whitelist.command(name="remove")
    async def whitelist_remove(self, ctx, user: discord.Member):
        """Remove user from anti-nuke whitelist"""
        db = Database()
        await db.execute(
            "DELETE FROM guild_settings WHERE guild_id=? AND setting='whitelist_user' AND value=?",
            (ctx.guild.id, str(user.id))
        )
        await db.close()
        await ctx.send(f"Removed {user.mention} from whitelist.", ephemeral=True)

    @whitelist.command(name="list")
    async def whitelist_list(self, ctx):
        """List whitelisted users"""
        db = Database()
        rows = await db.fetchall(
            "SELECT value FROM guild_settings WHERE guild_id=? AND setting='whitelist_user'",
            (ctx.guild.id,)
        )
        await db.close()
        
        if not rows:
            return await ctx.send("```\nNo whitelisted users.\n```", ephemeral=True)
        
        users = []
        for row in rows:
            user = ctx.guild.get_member(int(row['value']))
            if user:
                users.append(user.mention)
        
        embed = discord.Embed(title="🍃 Whitelisted Users", color=0x2d8a4e)
        embed.description = "```\n" + "\n".join(users) + "\n```"
        await ctx.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Security(bot))