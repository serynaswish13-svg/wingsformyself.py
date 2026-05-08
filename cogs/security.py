import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
from datetime import datetime
import asyncio

class Security(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ========== ANTI-NUKE ==========
    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        """Anti-nuke: detect mass channel creation."""
        await self._check_raid(channel.guild, "channel_create")

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        await self._log_security(channel.guild, "channel_delete", f"{channel.name} deleted")

    @commands.Cog.listener()
    async def on_guild_role_create(self, role):
        await self._check_raid(role.guild, "role_create")

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role):
        await self._log_security(role.guild, "role_delete", f"{role.name} deleted")

    @commands.Cog.listener()
    async def on_member_ban(self, guild, user):
        await self._check_raid(guild, "ban")

    @commands.Cog.listener()
    async def on_member_kick(self, member):
        """Not a built-in event; we'll track it through the audit log periodically if needed."""

    raid_cache = {}

    async def _check_raid(self, guild, action_type):
        """Track actions per minute; if threshold exceeded, trigger raid mode."""
        db = Database()
        config = await db.fetch("SELECT raid_mode, antinuke_ban, antinuke_channel_delete, antinuke_role_delete FROM guild_config WHERE guild_id=?", (guild.id,))
        await db.close()
        if not config or not config['raid_mode']:
            return

        now = datetime.utcnow()
        key = f"{guild.id}_{action_type}"
        if key not in self.raid_cache:
            self.raid_cache[key] = []
        self.raid_cache[key] = [t for t in self.raid_cache[key] if (now - t).total_seconds() < 60]
        self.raid_cache[key].append(now)

        # Threshold: 5+ actions in 60 seconds = raid
        if len(self.raid_cache[key]) >= 5:
            await self._log_security(guild, "raid_alert", f"Possible raid detected! ({action_type} x{len(self.raid_cache[key])} in 60s)")
            await self._lockdown(guild)

    async def _lockdown(self, guild):
        """Lock all channels and notify admins."""
        count = 0
        for ch in guild.text_channels:
            try:
                await ch.set_permissions(guild.default_role, send_messages=False)
                count += 1
            except: pass
        # Find a channel to notify
        for ch in guild.text_channels:
            if ch.permissions_for(guild.me).send_messages:
                await ch.send("🔒 **Raid detected! Server locked down.** Admins, please check security.")
                break

    async def _log_security(self, guild, action, details):
        db = Database()
        await db.execute("INSERT INTO security_logs (guild_id, action, target_id, timestamp) VALUES (?,?,?,?)",
                         (guild.id, f"{action}: {details}", 0, datetime.utcnow().isoformat()))
        await db.close()

    # ========== COMMANDS ==========
    @commands.hybrid_group(name="antinuke")
    @commands.has_permissions(administrator=True)
    async def antinuke(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("🍃 `,,antinuke on|off|status`", ephemeral=True)

    @antinuke.command(name="on")
    async def an_on(self, ctx):
        db = Database()
        await db.execute("UPDATE guild_config SET raid_mode=1 WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send("🍃 Anti-nuke enabled. Server will lock down on suspicious activity.", ephemeral=True)

    @antinuke.command(name="off")
    async def an_off(self, ctx):
        db = Database()
        await db.execute("UPDATE guild_config SET raid_mode=0 WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send("Anti-nuke disabled.", ephemeral=True)

    @antinuke.command(name="status")
    async def an_status(self, ctx):
        db = Database()
        config = await db.fetch("SELECT raid_mode FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        status = "on" if (config and config['raid_mode']) else "off"
        await ctx.send(f"🍃 Anti-nuke: **{status}**", ephemeral=True)

    @commands.hybrid_command(name="lockdown")
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def lockdown(self, ctx):
        """Manually lock down the entire server."""
        count = 0
        for ch in ctx.guild.text_channels:
            try:
                await ch.set_permissions(ctx.guild.default_role, send_messages=False)
                count += 1
            except: pass
        await ctx.send(f"🔒 Locked {count} channels.", ephemeral=True)

    @commands.hybrid_command(name="unlockdown")
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def unlockdown(self, ctx):
        """Remove lockdown from all channels."""
        count = 0
        for ch in ctx.guild.text_channels:
            try:
                await ch.set_permissions(ctx.guild.default_role, send_messages=None)
                count += 1
            except: pass
        await ctx.send(f"🔓 Unlocked {count} channels.", ephemeral=True)

    @commands.hybrid_command(name="security")
    @commands.has_permissions(administrator=True)
    async def security_logs(self, ctx):
        """View recent security events."""
        db = Database()
        rows = await db.fetchall("SELECT action, timestamp FROM security_logs WHERE guild_id=? ORDER BY timestamp DESC LIMIT 20", (ctx.guild.id,))
        await db.close()
        if not rows:
            return await ctx.send("No security events.", ephemeral=True)
        embed = discord.Embed(title="🍃 Security Logs", color=Colors.SECURITY)
        for r in rows:
            ts = datetime.fromisoformat(r[1]) if isinstance(r[1], str) else r[1]
            embed.add_field(name=ts.strftime("%m/%d %H:%M"), value=r[0], inline=False)
        await ctx.send(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(Security(bot))