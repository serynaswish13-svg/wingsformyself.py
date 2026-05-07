import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from config import Colors
from datetime import datetime

class Leveling(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ---------- XP listener ----------
    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return

        db = Database()
        config = await db.fetch(
            "SELECT * FROM level_config WHERE guild_id=?",
            (message.guild.id,)
        )

        # If no config row or leveling is disabled, stop
        if not config or not config['enabled']:
            await db.close()
            return

        xp_per = config['xp_per_message']
        cooldown = config['xp_cooldown']
        level_up_channel = message.guild.get_channel(config['level_up_channel']) if config['level_up_channel'] else message.channel
        level_up_message = config['level_up_message']

        user = await db.fetch(
            "SELECT * FROM levels WHERE user_id=? AND guild_id=?",
            (message.author.id, message.guild.id)
        )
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
                new_xp = 0
                await db.execute(
                    "UPDATE levels SET xp=?, level=?, last_xp=? WHERE user_id=? AND guild_id=?",
                    (new_xp, new_level, now.isoformat(), message.author.id, message.guild.id)
                )
                # Level up message
                if level_up_channel:
                    msg = level_up_message.replace("{user.mention}", message.author.mention).replace("{level}", str(new_level))
                    await level_up_channel.send(msg)
                # Check activity roles (optional, same as before)
            else:
                await db.execute(
                    "UPDATE levels SET xp=?, last_xp=? WHERE user_id=? AND guild_id=?",
                    (new_xp, now.isoformat(), message.author.id, message.guild.id)
                )
        else:
            await db.execute(
                "INSERT INTO levels (user_id, guild_id, xp, level, last_xp) VALUES (?,?,?,?,?)",
                (message.author.id, message.guild.id, xp_per, 1, now.isoformat())
            )

        await db.close()

    # ---------- Rank command ----------
    @commands.hybrid_command(name="rank")
    async def rank(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        db = Database()
        data = await db.fetch(
            "SELECT * FROM levels WHERE user_id=? AND guild_id=?",
            (target.id, ctx.guild.id)
        )
        if not data:
            await db.close()
            return await ctx.send(embed=EmbedBuilder.error("No XP yet"), ephemeral=True)

        needed = 5 * (data['level'] ** 2) + 50 * data['level'] + 100
        embed = discord.Embed(title=f"{target.display_name}'s Rank", color=Colors.PRIMARY)
        embed.add_field(name="Level", value=str(data['level']))
        embed.add_field(name="XP", value=f"{data['xp']}/{needed}")
        await db.close()
        await ctx.send(embed=embed)

    # ---------- Leaderboard ----------
    @commands.hybrid_command(name="leaderboard", aliases=["lb"])
    async def leaderboard(self, ctx):
        db = Database()
        rows = await db.fetchall(
            "SELECT user_id, level, xp FROM levels WHERE guild_id=? ORDER BY level DESC, xp DESC LIMIT 10",
            (ctx.guild.id,)
        )
        await db.close()
        if not rows:
            return await ctx.send(embed=EmbedBuilder.info("No one ranked yet"))

        embed = discord.Embed(title="🏆 Leaderboard", color=Colors.SUCCESS)
        for i, row in enumerate(rows, 1):
            user = ctx.guild.get_member(row['user_id'])
            name = user.display_name if user else f"User {row['user_id']}"
            embed.add_field(
                name=f"{i}. {name}",
                value=f"Level {row['level']} ({row['xp']} XP)",
                inline=False
            )
        await ctx.send(embed=embed)

    # ---------- Level Config commands ----------
    @commands.hybrid_group(name="levelconfig")
    @commands.has_permissions(manage_guild=True)
    async def levelconfig(self, ctx):
        if ctx.invoked_subcommand is None:
            embed = EmbedBuilder.info(
                "Leveling Configuration",
                "`,,levelconfig xp <amount>` – XP per message\n"
                "`,,levelconfig cooldown <seconds>` – Cooldown between XP gains\n"
                "`,,levelconfig channel <#channel>` – Level‑up announcement channel\n"
                "`,,levelconfig message <text>` – Level‑up message\n"
                "`,,levelconfig toggle` – Enable/disable leveling\n"
                "`,,levelconfig show` – View current settings"
            )
            await ctx.send(embed=embed, ephemeral=True)

    @levelconfig.command(name="xp")
    async def lc_xp(self, ctx, amount: int):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO level_config (guild_id, xp_per_message) VALUES (?,?)",
            (ctx.guild.id, amount)
        )
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("XP per message set", f"Now {amount} XP"))

    @levelconfig.command(name="cooldown")
    async def lc_cooldown(self, ctx, seconds: int):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO level_config (guild_id, xp_cooldown) VALUES (?,?)",
            (ctx.guild.id, seconds)
        )
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("XP cooldown set", f"{seconds}s between gains"))

    @levelconfig.command(name="channel")
    async def lc_channel(self, ctx, channel: discord.TextChannel):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO level_config (guild_id, level_up_channel) VALUES (?,?)",
            (ctx.guild.id, channel.id)
        )
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Level‑up channel set", channel.mention))

    @levelconfig.command(name="message")
    async def lc_message(self, ctx, *, message: str):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO level_config (guild_id, level_up_message) VALUES (?,?)",
            (ctx.guild.id, message)
        )
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Level‑up message set"))

    @levelconfig.command(name="toggle")
    async def lc_toggle(self, ctx):
        db = Database()
        config = await db.fetch("SELECT enabled FROM level_config WHERE guild_id=?", (ctx.guild.id,))
        if config:
            new_state = 0 if config['enabled'] else 1
            await db.execute("UPDATE level_config SET enabled=? WHERE guild_id=?", (new_state, ctx.guild.id))
            state_str = "enabled" if new_state else "disabled"
        else:
            # No config yet – insert with enabled=1
            await db.execute("INSERT INTO level_config (guild_id, enabled) VALUES (?,1)", (ctx.guild.id,))
            state_str = "enabled"
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Leveling toggled", f"Leveling is now **{state_str}**"))

    @levelconfig.command(name="show")
    async def lc_show(self, ctx):
        db = Database()
        config = await db.fetch("SELECT * FROM level_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        if not config:
            return await ctx.send(embed=EmbedBuilder.info("No config", "Use `,,levelconfig` to set up."), ephemeral=True)

        embed = discord.Embed(title="Leveling Configuration", color=Colors.PRIMARY)
        embed.add_field(name="Status", value="Enabled" if config['enabled'] else "Disabled")
        embed.add_field(name="XP per message", value=config['xp_per_message'])
        embed.add_field(name="Cooldown", value=f"{config['xp_cooldown']}s")
        channel = ctx.guild.get_channel(config['level_up_channel']) if config['level_up_channel'] else None
        embed.add_field(name="Announcement channel", value=channel.mention if channel else "Current channel")
        embed.add_field(name="Level‑up message", value=config['level_up_message'][:1024])
        await ctx.send(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(Leveling(bot))