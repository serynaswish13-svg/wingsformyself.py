import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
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
        if not config:
            xp_per = 15
            cooldown = 60
            level_up_channel = None
            level_up_message = '🎉 {user.mention} reached level {level}!'
        else:
            xp_per = config['xp_per_message']
            cooldown = config['xp_cooldown']
            level_up_channel = message.guild.get_channel(config['level_up_channel']) if config['level_up_channel'] else message.channel
            level_up_message = config['level_up_message']
        user = await db.fetch("SELECT * FROM levels WHERE user_id=? AND guild_id=?", (message.author.id, message.guild.id))
        now = datetime.utcnow()
        if user:
            last_xp = user['last_xp']
            if last_xp:
                last_xp = datetime.fromisoformat(last_xp) if isinstance(last_xp, str) else last_xp
                if (now - last_xp).total_seconds() < cooldown:
                    return
            new_xp = user['xp'] + xp_per
            needed = 5 * (user['level'] ** 2) + 50 * user['level'] + 100
            if new_xp >= needed:
                new_level = user['level'] + 1
                new_xp = 0
                await db.execute("UPDATE levels SET xp=?, level=?, last_xp=? WHERE user_id=? AND guild_id=?",
                                 (new_xp, new_level, now.isoformat(), message.author.id, message.guild.id))
                if level_up_channel:
                    msg = level_up_message.replace("{user.mention}", message.author.mention).replace("{level}", str(new_level))
                    await level_up_channel.send(msg)
                # Check activity roles
                from cogs.activity import Activity  # avoid circular import
            else:
                await db.execute("UPDATE levels SET xp=?, last_xp=? WHERE user_id=? AND guild_id=?", (new_xp, now.isoformat(), message.author.id, message.guild.id))
        else:
            await db.execute("INSERT INTO levels (user_id, guild_id, xp, level, last_xp) VALUES (?,?,?,?,?)",
                             (message.author.id, message.guild.id, xp_per, 1, now.isoformat()))
        await db.close()

    @commands.hybrid_command(name="rank")
    async def rank(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        db = Database()
        data = await db.fetch("SELECT * FROM levels WHERE user_id=? AND guild_id=?", (target.id, ctx.guild.id))
        if not data:
            return await ctx.send(embed=EmbedBuilder.error("No XP yet"), ephemeral=True)
        needed = 5 * (data['level'] ** 2) + 50 * data['level'] + 100
        embed = discord.Embed(title=f"{target.display_name}'s Rank", color=Colors.PRIMARY)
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
            return await ctx.send(embed=EmbedBuilder.info("No one ranked yet"))
        embed = discord.Embed(title="🏆 Leaderboard", color=Colors.SUCCESS)
        for i, row in enumerate(rows, 1):
            user = ctx.guild.get_member(row['user_id'])
            name = user.display_name if user else f"User {row['user_id']}"
            embed.add_field(name=f"{i}. {name}", value=f"Level {row['level']} ({row['xp']} XP)", inline=False)
        await ctx.send(embed=embed)

    @commands.hybrid_group(name="levelconfig")
    @commands.has_permissions(manage_guild=True)
    async def levelconfig(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send_help(ctx.command)

    @levelconfig.command(name="xp")
    async def levelconfig_xp(self, ctx, amount: int):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO level_config (guild_id, xp_per_message) VALUES (?,?)", (ctx.guild.id, amount))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("XP per message set"))

    @levelconfig.command(name="cooldown")
    async def levelconfig_cooldown(self, ctx, seconds: int):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO level_config (guild_id, xp_cooldown) VALUES (?,?)", (ctx.guild.id, seconds))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("XP cooldown set"))

    @levelconfig.command(name="channel")
    async def levelconfig_channel(self, ctx, channel: discord.TextChannel):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO level_config (guild_id, level_up_channel) VALUES (?,?)", (ctx.guild.id, channel.id))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Level-up channel set"))

    @levelconfig.command(name="message")
    async def levelconfig_message(self, ctx, *, message: str):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO level_config (guild_id, level_up_message) VALUES (?,?)", (ctx.guild.id, message))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Level-up message set"))

async def setup(bot):
    await bot.add_cog(Leveling(bot))