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
        if message.author.bot or not message.guild:
            return
        db = Database()
        config = await db.fetch("SELECT * FROM level_config WHERE guild_id=?", (message.guild.id,))
        if not config or not config['enabled']:
            await db.close()
            return

        xp_per = config['xp_per_message']
        cooldown = config['xp_cooldown']
        level_up_channel = message.guild.get_channel(config['level_up_channel']) if config['level_up_channel'] else message.channel
        level_up_message = config['level_up_message']
        dm_on_level = config['dm_on_level'] if 'dm_on_level' in config else 0

        user = await db.fetch("SELECT * FROM levels WHERE user_id=? AND guild_id=?", (message.author.id, message.guild.id))
        now = datetime.utcnow()

        if user:
            last_xp = user['last_xp']
            if last_xp:
                last_xp = datetime.fromisoformat(last_xp) if isinstance(last_xp, str) else last_xp
                if (now - last_xp).total_seconds() < cooldown:
                    await db.close()
                    return
            new_xp = user['xp'] + xp_per
            needed = 5 * (user['level'] ** 2) + 50 * user['level'] + 100
            if new_xp >= needed:
                new_level = user['level'] + 1
                await db.execute("UPDATE levels SET xp=0, level=?, last_xp=? WHERE user_id=? AND guild_id=?", (new_level, now.isoformat(), message.author.id, message.guild.id))
                await db.close()
                msg = level_up_message.replace("{user.mention}", message.author.mention).replace("{user.name}", message.author.name).replace("{level}", str(new_level))
                if level_up_channel:
                    await level_up_channel.send(msg)
                if dm_on_level:
                    try:
                        await message.author.send(msg)
                    except:
                        pass
                # Check activity roles
                from cogs.activity import Activity
                act_cog = self.bot.get_cog("Activity")
                if act_cog:
                    await act_cog.check_member(message.author, "level", new_level)
                return
            else:
                await db.execute("UPDATE levels SET xp=?, last_xp=? WHERE user_id=? AND guild_id=?", (new_xp, now.isoformat(), message.author.id, message.guild.id))
        else:
            await db.execute("INSERT INTO levels (user_id, guild_id, xp, level, last_xp) VALUES (?,?,?,?,?)", (message.author.id, message.guild.id, xp_per, 1, now.isoformat()))
        await db.close()

    @commands.hybrid_command(name="rank")
    async def rank(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        db = Database()
        data = await db.fetch("SELECT * FROM levels WHERE user_id=? AND guild_id=?", (target.id, ctx.guild.id))
        if not data:
            await db.close()
            return await ctx.send("No XP yet.", ephemeral=True)
        needed = 5 * (data['level'] ** 2) + 50 * data['level'] + 100
        embed = discord.Embed(title=f"{target.display_name} Rank", color=Colors.PRIMARY)
        embed.add_field(name="Level", value=str(data['level']))
        embed.add_field(name="XP", value=f"{data['xp']}/{needed}")
        await db.close()
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="leaderboard", aliases=["lb"])
    async def leaderboard(self, ctx):
        db = Database()
        rows = await db.fetchall("SELECT user_id, level, xp FROM levels WHERE guild_id=? ORDER BY level DESC, xp DESC LIMIT 10", (ctx.guild.id,))
        await db.close()
        if not rows:
            return await ctx.send("No one ranked yet.", ephemeral=True)
        embed = discord.Embed(title="Leaderboard", color=Colors.PRIMARY)
        for i, row in enumerate(rows, 1):
            user = ctx.guild.get_member(row['user_id'])
            name = user.display_name if user else f"User {row['user_id']}"
            embed.add_field(name=f"{i}. {name}", value=f"Level {row['level']} ({row['xp']} XP)", inline=False)
        await ctx.send(embed=embed)

    @commands.hybrid_group(name="levelconfig")
    @commands.has_permissions(manage_guild=True)
    async def levelconfig(self, ctx):
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(title="Level Config", color=Colors.PRIMARY)
            embed.description = (
                "`,,levelconfig xp <amount>`\n"
                "`,,levelconfig cooldown <seconds>`\n"
                "`,,levelconfig channel <#channel>`\n"
                "`,,levelconfig message <text>`\n"
                "`,,levelconfig dm <on/off>`\n"
                "`,,levelconfig toggle`\n"
                "`,,levelconfig show`\n"
                "`,,levelconfig set @user <level> <xp>`\n"
                "`,,levelconfig reset @user`\n"
                "`,,levelconfig reward <level> @role`\n"
                "`,,levelconfig rewards`"
            )
            await ctx.send(embed=embed, ephemeral=True)

    @levelconfig.command(name="xp")
    async def lc_xp(self, ctx, amount: int):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO level_config (guild_id, xp_per_message) VALUES (?,?)", (ctx.guild.id, amount))
        await db.close()
        await ctx.send(f"XP per message set to {amount}.", ephemeral=True)

    @levelconfig.command(name="cooldown")
    async def lc_cooldown(self, ctx, seconds: int):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO level_config (guild_id, xp_cooldown) VALUES (?,?)", (ctx.guild.id, seconds))
        await db.close()
        await ctx.send(f"XP cooldown set to {seconds}s.", ephemeral=True)

    @levelconfig.command(name="channel")
    async def lc_channel(self, ctx, channel: discord.TextChannel):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO level_config (guild_id, level_up_channel) VALUES (?,?)", (ctx.guild.id, channel.id))
        await db.close()
        await ctx.send(f"Level-up channel set to {channel.mention}.", ephemeral=True)

    @levelconfig.command(name="message")
    async def lc_message(self, ctx, *, message: str):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO level_config (guild_id, level_up_message) VALUES (?,?)", (ctx.guild.id, message))
        await db.close()
        await ctx.send("Level-up message set.", ephemeral=True)

    @levelconfig.command(name="dm")
    async def lc_dm(self, ctx, setting: str):
        if setting.lower() not in ("on", "off"):
            return await ctx.send("Use `on` or `off`.", ephemeral=True)
        db = Database()
        await db.execute("INSERT OR REPLACE INTO level_config (guild_id, dm_on_level) VALUES (?,?)", (ctx.guild.id, 1 if setting.lower() == "on" else 0))
        await db.close()
        await ctx.send(f"Level-up DMs turned {setting.lower()}.", ephemeral=True)

    @levelconfig.command(name="toggle")
    async def lc_toggle(self, ctx):
        db = Database()
        config = await db.fetch("SELECT enabled FROM level_config WHERE guild_id=?", (ctx.guild.id,))
        if config:
            new = 0 if config['enabled'] else 1
            await db.execute("UPDATE level_config SET enabled=? WHERE guild_id=?", (new, ctx.guild.id))
            state = "enabled" if new else "disabled"
        else:
            await db.execute("INSERT INTO level_config (guild_id, enabled) VALUES (?,1)", (ctx.guild.id,))
            state = "enabled"
        await db.close()
        await ctx.send(f"Leveling {state}.", ephemeral=True)

    @levelconfig.command(name="show")
    async def lc_show(self, ctx):
        db = Database()
        config = await db.fetch("SELECT * FROM level_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        if not config:
            return await ctx.send("No config.", ephemeral=True)
        embed = discord.Embed(title="Level Config", color=Colors.PRIMARY)
        embed.add_field(name="Status", value="Enabled" if config['enabled'] else "Disabled")
        embed.add_field(name="XP per message", value=str(config['xp_per_message']))
        embed.add_field(name="Cooldown", value=f"{config['xp_cooldown']}s")
        channel = ctx.guild.get_channel(config['level_up_channel']) if config['level_up_channel'] else None
        embed.add_field(name="Channel", value=channel.mention if channel else "Current")
        embed.add_field(name="DM on Level", value="On" if ('dm_on_level' in config and config['dm_on_level']) else "Off")
        embed.add_field(name="Message", value=config['level_up_message'][:1024])
        await ctx.send(embed=embed, ephemeral=True)

    @levelconfig.command(name="set")
    @commands.has_permissions(administrator=True)
    async def lc_set(self, ctx, user: discord.Member, level: int, xp: int = 0):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO levels (user_id, guild_id, xp, level, last_xp) VALUES (?,?,?,?,?)", (user.id, ctx.guild.id, xp, level, datetime.utcnow().isoformat()))
        await db.close()
        await ctx.send(f"Set {user.mention} to level {level} with {xp} XP.", ephemeral=True)

    @levelconfig.command(name="reset")
    @commands.has_permissions(administrator=True)
    async def lc_reset(self, ctx, user: discord.Member):
        db = Database()
        await db.execute("DELETE FROM levels WHERE user_id=? AND guild_id=?", (user.id, ctx.guild.id))
        await db.close()
        await ctx.send(f"Reset {user.mention}'s level.", ephemeral=True)

    @levelconfig.command(name="reward")
    @commands.has_permissions(administrator=True)
    async def lc_reward(self, ctx, level: int, role: discord.Role):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?,?,?)", (ctx.guild.id, f"level_reward_{level}", str(role.id)))
        await db.close()
        await ctx.send(f"Set {role.mention} as reward for level {level}.", ephemeral=True)

    @levelconfig.command(name="rewards")
    async def lc_rewards(self, ctx):
        db = Database()
        rows = await db.fetchall("SELECT setting, value FROM guild_settings WHERE guild_id=? AND setting LIKE 'level_reward_%'", (ctx.guild.id,))
        await db.close()
        if not rows:
            return await ctx.send("No level rewards set.", ephemeral=True)
        embed = discord.Embed(title="Level Rewards", color=Colors.PRIMARY)
        for row in rows:
            level = int(row['setting'].replace("level_reward_", ""))
            role = ctx.guild.get_role(int(row['value']))
            embed.add_field(name=f"Level {level}", value=role.mention if role else "Unknown", inline=True)
        await ctx.send(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(Leveling(bot))