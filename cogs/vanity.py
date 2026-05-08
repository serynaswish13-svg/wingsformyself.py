import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
import asyncio

class Vanity(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.vanity_check = bot.loop.create_task(self.check_vanity_loop())

    async def cog_unload(self):
        self.vanity_check.cancel()

    async def check_vanity_loop(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                configs = await db.fetchall("SELECT guild_id FROM guild_settings WHERE setting='vanity_enabled' AND value='1'")
                for cfg in configs:
                    guild = self.bot.get_guild(cfg['guild_id'])
                    if not guild: continue
                    await self.scan_guild(guild)
                await db.close()
            except Exception as e:
                print(f"Vanity error: {e}")
            await asyncio.sleep(300)

    async def scan_guild(self, guild):
        db = Database()
        code = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_code'", (guild.id,))
        if not code: await db.close(); return
        required = code['value']
        strict = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_strict'", (guild.id,))
        strict_mode = strict and strict['value'] == '1'
        role_id = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_role'", (guild.id,))
        ch_id = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_channel'", (guild.id,))
        await db.close()

        role = guild.get_role(int(role_id['value'])) if role_id else None
        log_ch = guild.get_channel(int(ch_id['value'])) if ch_id else None

        for member in guild.members:
            if member.bot: continue
            check = self.check_strict if strict_mode else self.check_loose
            match = check(member, required)
            has_role = role and role in member.roles
            if match and not has_role and role:
                try:
                    await member.add_roles(role, reason="Vanity reward")
                    if log_ch: await log_ch.send(f"🍃 {member.mention} got the vanity role.")
                except: pass
            elif not match and has_role and role:
                try:
                    await member.remove_roles(role, reason="Vanity removed")
                    if log_ch: await log_ch.send(f"{member.mention} lost the vanity role.")
                except: pass

    def check_strict(self, member, code):
        text = ' '.join([
            *(a.name or '' for a in member.activities if isinstance(a, (discord.CustomActivity, discord.Activity, discord.Streaming))),
            member.nick or '',
            member.name,
            member.status.name
        ])
        return code.lower() in text.lower()

    def check_loose(self, member, code):
        text = ' '.join([
            *(a.name or '' for a in member.activities if isinstance(a, (discord.CustomActivity, discord.Activity, discord.Streaming))),
            member.nick or '',
            member.name
        ])
        return code.lower() in text.lower()

    # ========== COMMANDS ==========
    @commands.hybrid_group(name="v", aliases=["vanity"])
    @commands.has_permissions(manage_guild=True)
    async def v(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("🍃 `,,v code|role|channel|strict|toggle|check|scan|show`", ephemeral=True)

    @v.command(name="code")
    async def v_code(self, ctx, *, code: str):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "vanity_code", code))
        await db.close()
        await ctx.send(f"🍃 Vanity code: `{code}`", ephemeral=True)

    @v.command(name="role")
    async def v_role(self, ctx, role: discord.Role):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "vanity_role", str(role.id)))
        await db.close()
        await ctx.send(f"Reward role: {role.mention}", ephemeral=True)

    @v.command(name="channel")
    async def v_channel(self, ctx, channel: discord.TextChannel):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "vanity_channel", str(channel.id)))
        await db.close()
        await ctx.send(f"Log channel: {channel.mention}", ephemeral=True)

    @v.command(name="strict")
    async def v_strict(self, ctx, state: str):
        if state.lower() not in ("on","off"): return await ctx.send("on/off", ephemeral=True)
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "vanity_strict", "1" if state=="on" else "0"))
        await db.close()
        await ctx.send(f"Strict mode: {state}", ephemeral=True)

    @v.command(name="toggle")
    async def v_toggle(self, ctx, state: str):
        if state.lower() not in ("on","off"): return await ctx.send("on/off", ephemeral=True)
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "vanity_enabled", "1" if state=="on" else "0"))
        await db.close()
        await ctx.send(f"🍃 Vanity: {state}", ephemeral=True)

    @v.command(name="check")
    async def v_check(self, ctx, member: discord.Member):
        db = Database()
        code = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_code'", (ctx.guild.id,))
        strict = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_strict'", (ctx.guild.id,))
        await db.close()
        if not code: return await ctx.send("No vanity code set.", ephemeral=True)
        match = self.check_strict(member, code['value']) if (strict and strict['value']=='1') else self.check_loose(member, code['value'])
        await ctx.send(f"🍃 {member.mention} {'has' if match else 'does not have'} `{code['value']}` in status.")

    @v.command(name="scan")
    @commands.has_permissions(manage_guild=True)
    async def v_scan(self, ctx):
        """Manually scan the entire server for vanity matches."""
        await ctx.send("🍃 Scanning server...", ephemeral=True)
        await self.scan_guild(ctx.guild)
        await ctx.send("Scan complete.", ephemeral=True)

    @v.command(name="show")
    async def v_show(self, ctx):
        db = Database()
        enabled = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_enabled'", (ctx.guild.id,))
        code = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_code'", (ctx.guild.id,))
        role_id = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_role'", (ctx.guild.id,))
        ch_id = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_channel'", (ctx.guild.id,))
        strict = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_strict'", (ctx.guild.id,))
        await db.close()
        embed = discord.Embed(title="🍃 Vanity Config", color=Colors.PRIMARY)
        embed.add_field(name="Enabled", value="Yes" if (enabled and enabled['value']=='1') else "No")
        embed.add_field(name="Code", value=code['value'] if code else "Not set")
        role = ctx.guild.get_role(int(role_id['value'])) if role_id else None
        embed.add_field(name="Role", value=role.mention if role else "Not set")
        ch = ctx.guild.get_channel(int(ch_id['value'])) if ch_id else None
        embed.add_field(name="Channel", value=ch.mention if ch else "Not set")
        embed.add_field(name="Strict", value="Yes" if (strict and strict['value']=='1') else "No")
        await ctx.send(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(Vanity(bot))