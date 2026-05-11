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
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                now = datetime.utcnow()
                for key in list(self.raid_cache.keys()):
                    self.raid_cache[key] = [t for t in self.raid_cache[key] if (now - t).total_seconds() < 60]
                    if not self.raid_cache[key]:
                        del self.raid_cache[key]
            except:
                pass
            await asyncio.sleep(30)

    # ========== ANTI-NUKE LISTENERS ==========
    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        await self._check_raid(channel.guild, "channel_create")

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        await self._log_security(channel.guild, "channel_delete", f"#{channel.name} deleted")
        await self._check_raid(channel.guild, "channel_delete")

    @commands.Cog.listener()
    async def on_guild_role_create(self, role):
        await self._check_raid(role.guild, "role_create")

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role):
        await self._log_security(role.guild, "role_delete", f"{role.name} deleted")
        await self._check_raid(role.guild, "role_delete")

    @commands.Cog.listener()
    async def on_member_ban(self, guild, user):
        await self._check_raid(guild, "ban")
        await self._log_security(guild, "user_ban", f"{user} banned")

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        async for entry in member.guild.audit_logs(limit=5, action=discord.AuditLogAction.kick):
            if entry.target.id == member.id and (datetime.utcnow() - entry.created_at).total_seconds() < 5:
                await self._log_security(member.guild, "user_kick", f"{member} kicked by {entry.user}")
                await self._check_raid(member.guild, "kick")
                break

    async def _check_raid(self, guild, action_type):
        db = Database()
        config = await db.fetch(
            "SELECT raid_mode FROM guild_config WHERE guild_id=?",
            (guild.id,)
        )
        await db.close()
        
        if not config or not config['raid_mode']:
            return

        now = datetime.utcnow()
        key = f"{guild.id}_{action_type}"
        self.raid_cache[key].append(now)
        self.raid_cache[key] = [t for t in self.raid_cache[key] if (now - t).total_seconds() < 60]

        if len(self.raid_cache[key]) >= 5:
            await self._log_security(guild, "raid_alert", f"Raid detected! ({action_type} x{len(self.raid_cache[key])} in 60s)")
            await self._lockdown(guild)

    async def _lockdown(self, guild):
        count = 0
        for channel in guild.text_channels:
            try:
                await channel.set_permissions(guild.default_role, send_messages=False)
                count += 1
            except:
                pass
        
        await self._log_security(guild, "lockdown", "Server locked down due to raid detection")
        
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
        count = 0
        for channel in guild.text_channels:
            try:
                await channel.set_permissions(guild.default_role, send_messages=None)
                count += 1
            except:
                pass
        return count

    async def _log_security(self, guild, action, details):
        db = Database()
        await db.execute(
            "INSERT INTO security_logs (guild_id, action, target_id, timestamp) VALUES (?,?,?,?)",
            (guild.id, f"{action}: {details}", 0, datetime.utcnow().isoformat())
        )
        await db.close()

    # ========== ANTI-NUKE COMMANDS ==========
    @commands.group(name="antinuke", aliases=["an"], invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def antinuke(self, ctx):
        """Anti-nuke protection system"""
        embed = discord.Embed(
            title="🍃 Anti-Nuke",
            description="```\n,,antinuke on|off              - Enable/disable\n,,antinuke status              - Check status\n,,antinuke threshold <3-20>    - Set raid threshold\n,,antinuke punish <ban/kick>   - Set punishment\n\n,,antinuke lockdown            - Manually lock server\n,,antinuke unlock              - Unlock server\n\n,,antinuke logs                - View security logs\n,,antinuke clearlogs           - Clear security logs\n\n,,antinuke whitelist add @user - Add trusted user\n,,antinuke whitelist remove @user\n,,antinuke whitelist list\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @antinuke.command(name="on")
    async def an_on(self, ctx):
        db = Database()
        await db.execute("UPDATE guild_config SET raid_mode=1 WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send("🍃 Anti-nuke protection enabled.", ephemeral=True)

    @antinuke.command(name="off")
    async def an_off(self, ctx):
        db = Database()
        await db.execute("UPDATE guild_config SET raid_mode=0 WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send("Anti-nuke protection disabled.", ephemeral=True)

    @antinuke.command(name="status")
    async def an_status(self, ctx):
        db = Database()
        config = await db.fetch("SELECT raid_mode FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        embed = discord.Embed(title="🍃 Anti-Nuke Status", color=0x2d8a4e)
        embed.add_field(name="Status", value=f"```\n{'ON' if config and config['raid_mode'] else 'OFF'}\n```", inline=True)
        embed.add_field(name="Threshold", value="```\n5 actions per 60 seconds\n```", inline=True)
        embed.add_field(name="Punishment", value="```\nLockdown\n```", inline=True)
        await ctx.send(embed=embed, ephemeral=True)

    @antinuke.command(name="threshold")
    async def an_threshold(self, ctx, count: int):
        if count < 3 or count > 20:
            return await ctx.send("Threshold must be between 3 and 20.", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'raid_threshold', ?)",
            (ctx.guild.id, str(count))
        )
        await db.close()
        await ctx.send(f"Raid threshold set to `{count}` actions per minute.", ephemeral=True)

    @antinuke.command(name="punish")
    async def an_punish(self, ctx, action: str):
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

    @antinuke.command(name="lockdown")
    async def an_lockdown(self, ctx):
        count = 0
        for channel in ctx.guild.text_channels:
            try:
                await channel.set_permissions(ctx.guild.default_role, send_messages=False)
                count += 1
            except:
                pass
        
        await self._log_security(ctx.guild, "manual_lockdown", f"Lockdown by {ctx.author}")
        
        embed = discord.Embed(
            title="🔒 LOCKDOWN",
            description=f"```\n{count} channels locked.\nUse ,,antinuke unlock to release.\n```",
            color=0xc62828
        )
        await ctx.send(embed=embed, ephemeral=True)

    @antinuke.command(name="unlock")
    async def an_unlock(self, ctx):
        count = 0
        for channel in ctx.guild.text_channels:
            try:
                await channel.set_permissions(ctx.guild.default_role, send_messages=None)
                count += 1
            except:
                pass
        
        await self._log_security(ctx.guild, "manual_unlock", f"Unlock by {ctx.author}")
        await ctx.send(f"🔓 Unlocked {count} channels.", ephemeral=True)

    @antinuke.command(name="logs")
    async def an_logs(self, ctx):
        db = Database()
        rows = await db.fetchall(
            "SELECT action, timestamp FROM security_logs WHERE guild_id=? ORDER BY timestamp DESC LIMIT 20",
            (ctx.guild.id,)
        )
        await db.close()
        
        if not rows:
            return await ctx.send("```\nNo security events.\n```", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Security Logs", color=0x2d8a4e)
        for row in rows:
            ts = datetime.fromisoformat(row[1]) if isinstance(row[1], str) else row[1]
            embed.add_field(
                name=ts.strftime("%m/%d %H:%M:%S"),
                value=f"```\n{row[0][:50]}\n```",
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)

    @antinuke.command(name="clearlogs")
    async def an_clearlogs(self, ctx):
        db = Database()
        await db.execute("DELETE FROM security_logs WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send("🍃 Security logs cleared.", ephemeral=True)

    # ========== WHITELIST COMMANDS ==========
    @antinuke.group(name="whitelist", invoke_without_command=True)
    async def an_whitelist(self, ctx):
        embed = discord.Embed(
            title="🍃 Whitelist",
            description="```\n,,antinuke whitelist add @user\n,,antinuke whitelist remove @user\n,,antinuke whitelist list\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @an_whitelist.command(name="add")
    async def an_whitelist_add(self, ctx, user: discord.Member):
        db = Database()
        await db.execute(
            "INSERT OR IGNORE INTO guild_settings (guild_id, setting, value) VALUES (?, 'whitelist_user', ?)",
            (ctx.guild.id, str(user.id))
        )
        await db.close()
        await ctx.send(f"🍃 Added {user.mention} to whitelist.", ephemeral=True)

    @an_whitelist.command(name="remove")
    async def an_whitelist_remove(self, ctx, user: discord.Member):
        db = Database()
        await db.execute(
            "DELETE FROM guild_settings WHERE guild_id=? AND setting='whitelist_user' AND value=?",
            (ctx.guild.id, str(user.id))
        )
        await db.close()
        await ctx.send(f"Removed {user.mention} from whitelist.", ephemeral=True)

    @an_whitelist.command(name="list")
    async def an_whitelist_list(self, ctx):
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
        
        await ctx.send(f"🍃 Whitelisted users: {', '.join(users)}", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Security(bot))