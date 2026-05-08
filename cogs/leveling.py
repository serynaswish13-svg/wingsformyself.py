import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
from datetime import datetime

class Leveling(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild: return
        db = Database()
        config = await db.fetch("SELECT * FROM level_config WHERE guild_id=?", (message.guild.id,))
        if not config or not config['enabled']: await db.close(); return

        xp_per = config['xp_per_message']
        cooldown = config['xp_cooldown']
        lvl_ch = message.guild.get_channel(config['level_up_channel']) or message.channel
        lvl_msg = config['level_up_message']
        dm = config['dm_on_level'] if 'dm_on_level' in config else 0

        user = await db.fetch("SELECT * FROM levels WHERE user_id=? AND guild_id=?", (message.author.id, message.guild.id))
        now = datetime.utcnow()

        if user:
            last = user['last_xp']
            if last:
                last = datetime.fromisoformat(last) if isinstance(last, str) else last
                if (now - last).total_seconds() < cooldown: await db.close(); return
            new_xp = user['xp'] + xp_per
            needed = 5 * (user['level'] ** 2) + 50 * user['level'] + 100
            if new_xp >= needed:
                new_lvl = user['level'] + 1
                await db.execute("UPDATE levels SET xp=0, level=?, last_xp=? WHERE user_id=? AND guild_id=?", (new_lvl, now.isoformat(), message.author.id, message.guild.id))
                await db.close()
                msg = lvl_msg.replace("{user.mention}", message.author.mention).replace("{user.name}", message.author.name).replace("{level}", str(new_lvl))
                await lvl_ch.send(f"🍃 {msg}")
                if dm:
                    try: await message.author.send(f"🍃 {msg}")
                    except: pass
                # Check activity roles
                act = self.bot.get_cog("Activity")
                if act: await act.check_member(message.author, "level", new_lvl)
                # Grant level rewards
                await self.grant_rewards(message.author, new_lvl)
            else:
                await db.execute("UPDATE levels SET xp=?, last_xp=? WHERE user_id=? AND guild_id=?", (new_xp, now.isoformat(), message.author.id, message.guild.id))
                await db.close()
        else:
            await db.execute("INSERT INTO levels (user_id, guild_id, xp, level, last_xp) VALUES (?,?,?,?,?)", (message.author.id, message.guild.id, xp_per, 1, now.isoformat()))
            await db.close()

    async def grant_rewards(self, member, level):
        db = Database()
        rows = await db.fetchall("SELECT setting, value FROM guild_settings WHERE guild_id=? AND setting LIKE 'level_reward_%'", (member.guild.id,))
        for row in rows:
            req = int(row['setting'].replace("level_reward_", ""))
            if level >= req:
                role = member.guild.get_role(int(row['value']))
                if role and role not in member.roles:
                    try: await member.add_roles(role)
                    except: pass
        await db.close()

    @commands.hybrid_command(name="rank")
    async def rank(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        db = Database()
        data = await db.fetch("SELECT * FROM levels WHERE user_id=? AND guild_id=?", (target.id, ctx.guild.id))
        if not data: await db.close(); return await ctx.send("No XP yet.", ephemeral=True)
        needed = 5 * (data['level'] ** 2) + 50 * data['level'] + 100
        embed = discord.Embed(title=f"🍃 {target.display_name}", color=Colors.PRIMARY)
        embed.add_field(name="Level", value=str(data['level']))
        embed.add_field(name="XP", value=f"{data['xp']}/{needed}")
        await db.close()
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="lb", aliases=["leaderboard"])
    async def lb(self, ctx):
        db = Database()
        rows = await db.fetchall("SELECT user_id, level, xp FROM levels WHERE guild_id=? ORDER BY level DESC, xp DESC LIMIT 10", (ctx.guild.id,))
        await db.close()
        if not rows: return await ctx.send("No ranks yet.", ephemeral=True)
        embed = discord.Embed(title="🍃 Leaderboard", color=Colors.PRIMARY)
        for i, r in enumerate(rows, 1):
            user = ctx.guild.get_member(r['user_id'])
            embed.add_field(name=f"{i}. {user.display_name if user else 'Unknown'}", value=f"Lv {r['level']} ({r['xp']} XP)", inline=False)
        await ctx.send(embed=embed)

    @commands.hybrid_group(name="lc", aliases=["levelconfig"])
    @commands.has_permissions(manage_guild=True)
    async def lc(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("🍃 `,,lc xp|cooldown|channel|message|dm|toggle|show|set|reset|reward|rewards`", ephemeral=True)

    @lc.command(name="xp")
    async def lc_xp(self, ctx, amount: int):
        db = Database(); await db.execute("INSERT OR REPLACE INTO level_config (guild_id,xp_per_message) VALUES (?,?)", (ctx.guild.id, amount)); await db.close()
        await ctx.send(f"XP: {amount}/msg", ephemeral=True)

    @lc.command(name="cooldown")
    async def lc_cooldown(self, ctx, sec: int):
        db = Database(); await db.execute("INSERT OR REPLACE INTO level_config (guild_id,xp_cooldown) VALUES (?,?)", (ctx.guild.id, sec)); await db.close()
        await ctx.send(f"Cooldown: {sec}s", ephemeral=True)

    @lc.command(name="channel")
    async def lc_channel(self, ctx, channel: discord.TextChannel):
        db = Database(); await db.execute("INSERT OR REPLACE INTO level_config (guild_id,level_up_channel) VALUES (?,?)", (ctx.guild.id, channel.id)); await db.close()
        await ctx.send(f"Channel → {channel.mention}", ephemeral=True)

    @lc.command(name="message")
    async def lc_message(self, ctx, *, msg: str):
        db = Database(); await db.execute("INSERT OR REPLACE INTO level_config (guild_id,level_up_message) VALUES (?,?)", (ctx.guild.id, msg)); await db.close()
        await ctx.send("Message set.", ephemeral=True)

    @lc.command(name="dm")
    async def lc_dm(self, ctx, setting: str):
        if setting.lower() not in ("on","off"): return await ctx.send("on/off", ephemeral=True)
        db = Database(); await db.execute("INSERT OR REPLACE INTO level_config (guild_id,dm_on_level) VALUES (?,?)", (ctx.guild.id, 1 if setting=="on" else 0)); await db.close()
        await ctx.send(f"DM: {setting}", ephemeral=True)

    @lc.command(name="toggle")
    async def lc_toggle(self, ctx):
        db = Database()
        cfg = await db.fetch("SELECT enabled FROM level_config WHERE guild_id=?", (ctx.guild.id,))
        new = 0 if (cfg and cfg['enabled']) else 1
        await db.execute("INSERT OR REPLACE INTO level_config (guild_id,enabled) VALUES (?,?)", (ctx.guild.id, new))
        await db.close()
        await ctx.send(f"Leveling: {'on' if new else 'off'}", ephemeral=True)

    @lc.command(name="show")
    async def lc_show(self, ctx):
        db = Database()
        cfg = await db.fetch("SELECT * FROM level_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        if not cfg: return await ctx.send("No config.", ephemeral=True)
        embed = discord.Embed(title="🍃 Level Config", color=Colors.PRIMARY)
        embed.add_field(name="Status", value="On" if cfg['enabled'] else "Off")
        embed.add_field(name="XP/msg", value=str(cfg['xp_per_message']))
        embed.add_field(name="Cooldown", value=f"{cfg['xp_cooldown']}s")
        ch = ctx.guild.get_channel(cfg['level_up_channel'])
        embed.add_field(name="Channel", value=ch.mention if ch else "Current")
        embed.add_field(name="DM", value="On" if cfg.get('dm_on_level') else "Off")
        embed.add_field(name="Message", value=cfg['level_up_message'][:100])
        await ctx.send(embed=embed, ephemeral=True)

    @lc.command(name="set")
    @commands.has_permissions(administrator=True)
    async def lc_set(self, ctx, user: discord.Member, level: int, xp: int=0):
        db = Database(); await db.execute("INSERT OR REPLACE INTO levels (user_id,guild_id,xp,level,last_xp) VALUES (?,?,?,?,?)", (user.id, ctx.guild.id, xp, level, datetime.utcnow().isoformat())); await db.close()
        await ctx.send(f"🍃 {user.mention} → Lv {level} ({xp} XP)", ephemeral=True)

    @lc.command(name="reset")
    @commands.has_permissions(administrator=True)
    async def lc_reset(self, ctx, user: discord.Member):
        db = Database(); await db.execute("DELETE FROM levels WHERE user_id=? AND guild_id=?", (user.id, ctx.guild.id)); await db.close()
        await ctx.send(f"Reset {user.mention}.", ephemeral=True)

    @lc.command(name="reward")
    @commands.has_permissions(administrator=True)
    async def lc_reward(self, ctx, level: int, role: discord.Role):
        db = Database(); await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, f"level_reward_{level}", str(role.id))); await db.close()
        await ctx.send(f"🍃 Lv {level} → {role.mention}", ephemeral=True)

    @lc.command(name="rewards")
    async def lc_rewards(self, ctx):
        db = Database()
        rows = await db.fetchall("SELECT setting,value FROM guild_settings WHERE guild_id=? AND setting LIKE 'level_reward_%'", (ctx.guild.id,))
        await db.close()
        if not rows: return await ctx.send("No rewards.", ephemeral=True)
        embed = discord.Embed(title="🍃 Rewards", color=Colors.PRIMARY)
        for r in rows:
            lvl = int(r['setting'].replace("level_reward_",""))
            role = ctx.guild.get_role(int(r['value']))
            embed.add_field(name=f"Lv {lvl}", value=role.mention if role else "Deleted", inline=True)
        await ctx.send(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(Leveling(bot))