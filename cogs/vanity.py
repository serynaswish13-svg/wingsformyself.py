import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
import asyncio
from datetime import datetime
from utils.formatters import format_date

class Vanity(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.vanity_check = bot.loop.create_task(self.check_vanity_loop())
        self.last_scan = {}

    async def cog_unload(self):
        self.vanity_check.cancel()

    async def check_vanity_loop(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                configs = await db.fetchall(
                    "SELECT guild_id FROM guild_settings WHERE setting='vanity_enabled' AND value='1'"
                )
                for cfg in configs:
                    guild = self.bot.get_guild(cfg['guild_id'])
                    if not guild:
                        continue
                    await self.scan_guild(guild)
                await db.close()
            except Exception as e:
                print(f"Vanity loop error: {e}")
            await asyncio.sleep(300)

    async def scan_guild(self, guild):
        db = Database()
        
        code_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_code'", (guild.id,))
        if not code_data:
            await db.close()
            return
        
        required = code_data['value']
        strict_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_strict'", (guild.id,))
        strict_mode = strict_data and strict_data['value'] == '1'
        role_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_role'", (guild.id,))
        channel_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_channel'", (guild.id,))
        await db.close()

        role = guild.get_role(int(role_data['value'])) if role_data else None
        log_channel = guild.get_channel(int(channel_data['value'])) if channel_data else None

        if not role:
            return

        added_count = 0
        removed_count = 0

        for member in guild.members:
            if member.bot:
                continue
            
            check_func = self.check_strict if strict_mode else self.check_loose
            has_match = check_func(member, required)
            has_role = role in member.roles

            if has_match and not has_role:
                try:
                    await member.add_roles(role, reason="Vanity reward")
                    added_count += 1
                    if log_channel:
                        await log_channel.send(f"🍃 {member.mention} earned the vanity role.")
                except:
                    pass
            elif not has_match and has_role:
                try:
                    await member.remove_roles(role, reason="Vanity removed")
                    removed_count += 1
                    if log_channel:
                        await log_channel.send(f"{member.mention} lost the vanity role.")
                except:
                    pass

        self.last_scan[guild.id] = datetime.utcnow()
        
        if (added_count > 0 or removed_count > 0) and log_channel and (added_count + removed_count) < 50:
            await log_channel.send(f"```\nVanity scan complete\nAdded: {added_count}\nRemoved: {removed_count}\n```")

    def check_strict(self, member, code):
        activities_text = ' '.join([
            activity.name or '' for activity in member.activities 
            if isinstance(activity, (discord.CustomActivity, discord.Activity, discord.Streaming))
        ])
        text = ' '.join([activities_text, member.nick or '', member.name, str(member.status.value)])
        return code.lower() in text.lower()

    def check_loose(self, member, code):
        activities_text = ' '.join([
            activity.name or '' for activity in member.activities 
            if isinstance(activity, (discord.CustomActivity, discord.Activity, discord.Streaming))
        ])
        text = ' '.join([activities_text, member.nick or '', member.name])
        return code.lower() in text.lower()

    # ========== COMMANDS ==========
    @commands.group(name="vanity", aliases=["v"], invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def vanity(self, ctx):
        """Vanity role system"""
        embed = discord.Embed(
            title="🍃 Vanity System",
            description="```\n,,vanity code <text>       - Set vanity keyword\n,,vanity role @role        - Set reward role\n,,vanity channel #channel  - Set log channel\n,,vanity strict on/off     - Enable strict mode\n,,vanity on|off            - Enable/disable system\n,,vanity check @user       - Check user match\n,,vanity scan              - Manual server scan\n,,vanity show              - Show config\n,,vanity stats             - Show statistics\n,,vanity reset             - Reset all settings\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @vanity.command(name="code")
    async def v_code(self, ctx, *, code: str):
        if len(code) > 50:
            return await ctx.send("```\nCode must be 50 characters or less.\n```", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'vanity_code', ?)",
            (ctx.guild.id, code)
        )
        await db.close()
        await ctx.send(f"🍃 Vanity code set to `{code}`", ephemeral=True)

    @vanity.command(name="role")
    async def v_role(self, ctx, role: discord.Role):
        if role.position >= ctx.guild.me.top_role.position:
            return await ctx.send(f"```\nMy role is not high enough to assign {role.name}.\n```", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'vanity_role', ?)",
            (ctx.guild.id, str(role.id))
        )
        await db.close()
        await ctx.send(f"Reward role set to {role.mention}", ephemeral=True)

    @vanity.command(name="channel")
    async def v_channel(self, ctx, channel: discord.TextChannel):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'vanity_channel', ?)",
            (ctx.guild.id, str(channel.id))
        )
        await db.close()
        await ctx.send(f"Log channel set to {channel.mention}", ephemeral=True)

    @vanity.command(name="strict")
    async def v_strict(self, ctx, state: str):
        if state.lower() not in ("on", "off"):
            return await ctx.send("```\nUse 'on' or 'off'\n```", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'vanity_strict', ?)",
            (ctx.guild.id, "1" if state == "on" else "0")
        )
        await db.close()
        await ctx.send(f"Strict mode: `{state}`.", ephemeral=True)

    @vanity.command(name="on")
    async def v_on(self, ctx):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'vanity_enabled', '1')",
            (ctx.guild.id,)
        )
        await db.close()
        await ctx.send("🍃 Vanity system enabled.", ephemeral=True)

    @vanity.command(name="off")
    async def v_off(self, ctx):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'vanity_enabled', '0')",
            (ctx.guild.id,)
        )
        await db.close()
        await ctx.send("Vanity system disabled.", ephemeral=True)

    @vanity.command(name="check")
    async def v_check(self, ctx, member: discord.Member):
        db = Database()
        code_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_code'", (ctx.guild.id,))
        strict_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_strict'", (ctx.guild.id,))
        await db.close()
        
        if not code_data:
            return await ctx.send("```\nNo vanity code set. Use ,,vanity code <text>\n```", ephemeral=True)
        
        code = code_data['value']
        strict = strict_data and strict_data['value'] == '1'
        has_match = self.check_strict(member, code) if strict else self.check_loose(member, code)
        
        activities = ' '.join([
            a.name or '' for a in member.activities 
            if isinstance(a, (discord.CustomActivity, discord.Activity, discord.Streaming))
        ])
        
        embed = discord.Embed(title="🍃 Vanity Check", color=0x2d8a4e)
        embed.add_field(name="User", value=member.mention, inline=True)
        embed.add_field(name="Code", value=f"```\n{code}\n```", inline=True)
        embed.add_field(name="Status", value=f"```\n{'MATCH' if has_match else 'NO MATCH'}\n```", inline=True)
        embed.add_field(name="Details", value=f"```\nName: {member.name}\nNick: {member.nick or 'None'}\nActivity: {activities[:100] or 'None'}\nStatus: {member.status.value if strict else 'Not checked'}\n```", inline=False)
        
        await ctx.send(embed=embed, ephemeral=True)

    @vanity.command(name="scan")
    @commands.has_permissions(administrator=True)
    async def v_scan(self, ctx):
        await ctx.send("```\n🍃 Scanning server for vanity matches...\n```", ephemeral=True)
        
        db = Database()
        code_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_code'", (ctx.guild.id,))
        await db.close()
        
        if not code_data:
            return await ctx.send("```\nNo vanity code set.\n```", ephemeral=True)
        
        await self.scan_guild(ctx.guild)
        
        last_scan = self.last_scan.get(ctx.guild.id)
        last_scan_text = f" (last scan: {format_date(last_scan)})" if last_scan else ""
        
        await ctx.send(f"✅ Scan complete{last_scan_text}", ephemeral=True)

    @vanity.command(name="show")
    async def v_show(self, ctx):
        db = Database()
        
        enabled = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_enabled'", (ctx.guild.id,))
        code = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_code'", (ctx.guild.id,))
        role_id = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_role'", (ctx.guild.id,))
        channel_id = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_channel'", (ctx.guild.id,))
        strict = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_strict'", (ctx.guild.id,))
        
        await db.close()
        
        embed = discord.Embed(title="🍃 Vanity Configuration", color=0x2d8a4e, timestamp=datetime.utcnow())
        embed.add_field(name="Status", value=f"```\n{'ON' if enabled and enabled['value'] == '1' else 'OFF'}\n```", inline=True)
        embed.add_field(name="Code", value=f"```\n{code['value'] if code else 'Not set'}\n```", inline=True)
        
        role = ctx.guild.get_role(int(role_id['value'])) if role_id else None
        embed.add_field(name="Reward Role", value=f"```\n{role.mention if role else 'Not set'}\n```", inline=True)
        
        channel = ctx.guild.get_channel(int(channel_id['value'])) if channel_id else None
        embed.add_field(name="Log Channel", value=f"```\n{channel.mention if channel else 'Not set'}\n```", inline=True)
        embed.add_field(name="Strict Mode", value=f"```\n{'ON' if strict and strict['value'] == '1' else 'OFF'}\n```", inline=True)
        
        last_scan = self.last_scan.get(ctx.guild.id)
        if last_scan:
            embed.set_footer(text=f"Last scan: {format_date(last_scan)}")
        
        await ctx.send(embed=embed, ephemeral=True)

    @vanity.command(name="reset")
    @commands.has_permissions(administrator=True)
    async def v_reset(self, ctx):
        db = Database()
        await db.execute("DELETE FROM guild_settings WHERE guild_id=? AND setting LIKE 'vanity_%'", (ctx.guild.id,))
        await db.close()
        await ctx.send("🍃 Vanity settings reset.", ephemeral=True)

    @vanity.command(name="stats")
    async def v_stats(self, ctx):
        db = Database()
        code_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_code'", (ctx.guild.id,))
        role_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_role'", (ctx.guild.id,))
        await db.close()
        
        if not code_data or not role_data:
            return await ctx.send("```\nVanity system not fully configured.\n```", ephemeral=True)
        
        code = code_data['value']
        role = ctx.guild.get_role(int(role_data['value']))
        
        if not role:
            return await ctx.send("```\nReward role not found.\n```", ephemeral=True)
        
        members_with_role = len([m for m in ctx.guild.members if not m.bot and role in m.roles])
        
        embed = discord.Embed(title="🍃 Vanity Statistics", color=0x2d8a4e)
        embed.add_field(name="Vanity Code", value=f"```\n{code}\n```", inline=True)
        embed.add_field(name="Reward Role", value=f"```\n{role.name}\n```", inline=True)
        embed.add_field(name="Members", value=f"```\n{members_with_role:,}\n```", inline=True)
        
        await ctx.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Vanity(bot))