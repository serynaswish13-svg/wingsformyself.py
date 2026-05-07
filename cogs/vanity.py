import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
import asyncio
import re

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
                configs = await db.fetchall("SELECT * FROM guild_settings WHERE setting='vanity_enabled' AND value='1'")
                for config in configs:
                    guild = self.bot.get_guild(config['guild_id'])
                    if not guild:
                        continue
                    vanity_data = await db.fetch("SELECT * FROM guild_settings WHERE guild_id=? AND setting='vanity_code'", (guild.id,))
                    if not vanity_data:
                        continue
                    required_code = vanity_data['value']
                    strict = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_strict'", (guild.id,))
                    strict_mode = strict['value'] == '1' if strict else False
                    reward_role_id = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_role'", (guild.id,))
                    vanity_channel_id = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_channel'", (guild.id,))
                    log_channel = guild.get_channel(int(vanity_channel_id['value'])) if vanity_channel_id else None
                    for member in guild.members:
                        if member.bot:
                            continue
                        has_role = reward_role_id and int(reward_role_id['value']) in [r.id for r in member.roles]
                        if strict_mode:
                            # Must have exact match somewhere in status/presence
                            match = self.check_strict(member, required_code)
                        else:
                            # Contains the code
                            match = self.check_loose(member, required_code)
                        if match and not has_role and reward_role_id:
                            role = guild.get_role(int(reward_role_id['value']))
                            if role:
                                try:
                                    await member.add_roles(role, reason="Vanity reward")
                                    if log_channel:
                                        await log_channel.send(f"{member.mention} got the vanity role for using `{required_code}`.")
                                except:
                                    pass
                        elif not match and has_role and reward_role_id:
                            role = guild.get_role(int(reward_role_id['value']))
                            if role:
                                try:
                                    await member.remove_roles(role, reason="Vanity removed")
                                    if log_channel:
                                        await log_channel.send(f"{member.mention} lost the vanity role.")
                                except:
                                    pass
                await db.close()
            except Exception as e:
                print(f"Vanity error: {e}")
            await asyncio.sleep(300)  # Check every 5 minutes

    def check_strict(self, member, code):
        activities = []
        for activity in member.activities:
            if isinstance(activity, discord.CustomActivity):
                activities.append(activity.name or '')
            if isinstance(activity, discord.Activity):
                activities.append(activity.name or '')
            if isinstance(activity, discord.Streaming):
                activities.append(activity.name or '')
        activities.append(member.nick or '')
        activities.append(member.name)
        full = member.status.name
        return code.lower() in ' '.join(activities).lower() or code.lower() in full

    def check_loose(self, member, code):
        text = ''
        for activity in member.activities:
            if isinstance(activity, discord.CustomActivity):
                text += (activity.name or '') + ' '
            if isinstance(activity, discord.Activity):
                text += (activity.name or '') + ' '
            if isinstance(activity, discord.Streaming):
                text += (activity.name or '') + ' '
        text += (member.nick or '') + ' ' + member.name
        return code.lower() in text.lower()

    @commands.hybrid_group(name="vanity")
    @commands.has_permissions(manage_guild=True)
    async def vanity(self, ctx):
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(title="Vanity Commands", color=Colors.PRIMARY)
            embed.description = (
                "`,,vanity code <text>` — Set the vanity code to look for\n"
                "`,,vanity role <@role>` — Role to give when code is found\n"
                "`,,vanity channel <#channel>` — Log channel\n"
                "`,,vanity strict on/off` — Strict matching mode\n"
                "`,,vanity toggle on/off` — Enable/disable\n"
                "`,,vanity check @user` — Manually check a member\n"
                "`,,vanity show` — View current config"
            )
            await ctx.send(embed=embed, ephemeral=True)

    @vanity.command(name="code")
    async def v_code(self, ctx, *, code: str):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "vanity_code", code))
        await db.close()
        await ctx.send(f"Vanity code set to `{code}`.", ephemeral=True)

    @vanity.command(name="role")
    async def v_role(self, ctx, role: discord.Role):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "vanity_role", str(role.id)))
        await db.close()
        await ctx.send(f"Vanity reward role set to {role.mention}.", ephemeral=True)

    @vanity.command(name="channel")
    async def v_channel(self, ctx, channel: discord.TextChannel):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "vanity_channel", str(channel.id)))
        await db.close()
        await ctx.send(f"Vanity log channel set to {channel.mention}.", ephemeral=True)

    @vanity.command(name="strict")
    async def v_strict(self, ctx, state: str):
        if state.lower() not in ("on", "off"):
            return await ctx.send("Use on/off.", ephemeral=True)
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "vanity_strict", "1" if state == "on" else "0"))
        await db.close()
        await ctx.send(f"Strict mode turned {state}.", ephemeral=True)

    @vanity.command(name="toggle")
    async def v_toggle(self, ctx, state: str):
        if state.lower() not in ("on", "off"):
            return await ctx.send("Use on/off.", ephemeral=True)
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "vanity_enabled", "1" if state == "on" else "0"))
        await db.close()
        await ctx.send(f"Vanity system turned {state}.", ephemeral=True)

    @vanity.command(name="check")
    async def v_check(self, ctx, member: discord.Member):
        db = Database()
        code = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_code'", (ctx.guild.id,))
        strict = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_strict'", (ctx.guild.id,))
        await db.close()
        if not code:
            return await ctx.send("No vanity code set.", ephemeral=True)
        match = self.check_strict(member, code['value']) if (strict and strict['value']=='1') else self.check_loose(member, code['value'])
        await ctx.send(f"{member.mention} {'has' if match else 'does not have'} the vanity code `{code['value']}` in their status.", ephemeral=True)

    @vanity.command(name="show")
    async def v_show(self, ctx):
        db = Database()
        enabled = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_enabled'", (ctx.guild.id,))
        code = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_code'", (ctx.guild.id,))
        role_id = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_role'", (ctx.guild.id,))
        channel_id = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_channel'", (ctx.guild.id,))
        strict = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_strict'", (ctx.guild.id,))
        await db.close()
        embed = discord.Embed(title="Vanity Config", color=Colors.PRIMARY)
        embed.add_field(name="Enabled", value="Yes" if (enabled and enabled['value']=='1') else "No")
        embed.add_field(name="Code", value=code['value'] if code else "Not set")
        role = ctx.guild.get_role(int(role_id['value'])) if role_id else None
        embed.add_field(name="Role", value=role.mention if role else "Not set")
        channel = ctx.guild.get_channel(int(channel_id['value'])) if channel_id else None
        embed.add_field(name="Channel", value=channel.mention if channel else "Not set")
        embed.add_field(name="Strict", value="Yes" if (strict and strict['value']=='1') else "No")
        await ctx.send(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(Vanity(bot))