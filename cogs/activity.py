import discord
from discord.ext import commands
from systems.database import Database
from config import Colors

class Activity(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="ar", aliases=["activityrole"])
    @commands.has_permissions(manage_roles=True)
    async def ar(self, ctx):
        """Auto‑roles by activity milestones."""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="🍃 Activity Roles",
                description="Auto‑assign roles when members hit milestones.",
                color=Colors.PRIMARY
            )
            embed.add_field(name="Commands", value=(
                "`,,ar add @role <type> <value>`\n"
                "`,,ar remove @role`\n"
                "`,,ar list`\n"
                "`,,ar check @member`"
            ), inline=False)
            embed.add_field(name="Types", value="`msg` | `voice` | `level`", inline=False)
            await ctx.send(embed=embed, ephemeral=True)

    @ar.command(name="add")
    async def ar_add(self, ctx, role: discord.Role, condition: str, value: int):
        c = condition.lower()
        if c not in ("msg", "voice", "level"):
            return await ctx.send("Type must be: `msg`, `voice`, or `level`.", ephemeral=True)
        if value < 1:
            return await ctx.send("Value must be at least 1.", ephemeral=True)
        if role.is_default() or role.managed:
            return await ctx.send("Can't use that role.", ephemeral=True)

        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO activity_roles (guild_id, role_id, condition_type, condition_value) VALUES (?,?,?,?)",
            (ctx.guild.id, role.id, c, value)
        )
        await db.close()
        await ctx.send(f"🍃 {role.mention} will be given when {c} reaches {value}.", ephemeral=True)

    @ar.command(name="remove")
    async def ar_remove(self, ctx, role: discord.Role):
        db = Database()
        exists = await db.fetch("SELECT 1 FROM activity_roles WHERE guild_id=? AND role_id=?", (ctx.guild.id, role.id))
        if not exists:
            await db.close()
            return await ctx.send("No activity condition on that role.", ephemeral=True)
        await db.execute("DELETE FROM activity_roles WHERE guild_id=? AND role_id=?", (ctx.guild.id, role.id))
        await db.close()
        await ctx.send("Activity role removed.", ephemeral=True)

    @ar.command(name="list")
    async def ar_list(self, ctx):
        db = Database()
        rows = await db.fetchall("SELECT role_id, condition_type, condition_value FROM activity_roles WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        if not rows:
            return await ctx.send("No activity roles set.", ephemeral=True)
        embed = discord.Embed(title="🍃 Activity Roles", color=Colors.PRIMARY)
        for row in rows:
            role = ctx.guild.get_role(row['role_id'])
            embed.add_field(
                name=role.name if role else "Deleted",
                value=f"{row['condition_type']} >= {row['condition_value']}",
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)

    @ar.command(name="check")
    async def ar_check(self, ctx, member: discord.Member):
        db = Database()
        lvl = await db.fetch("SELECT level FROM levels WHERE user_id=? AND guild_id=?", (member.id, ctx.guild.id))
        voice = await db.fetch("SELECT COALESCE(SUM(duration),0) FROM vc_activity WHERE user_id=? AND guild_id=?", (member.id, ctx.guild.id))
        roles = await db.fetchall("SELECT role_id, condition_type, condition_value FROM activity_roles WHERE guild_id=?", (ctx.guild.id,))
        await db.close()

        embed = discord.Embed(title=f"🍃 {member.display_name}", color=Colors.PRIMARY)
        embed.add_field(name="Level", value=lvl['level'] if lvl else 1)
        embed.add_field(name="Voice", value=f"{(voice[0] or 0)/3600:.1f}h")
        for row in roles:
            role = ctx.guild.get_role(row['role_id'])
            if not role: continue
            cur = {"level": lvl['level'] if lvl else 1, "voice": int((voice[0] or 0)/3600)}.get(row['condition_type'], 0)
            embed.add_field(name=role.name, value=f"{row['condition_type']} {cur}/{row['condition_value']} {'✅' if cur >= row['condition_value'] else '❌'}", inline=True)
        await ctx.send(embed=embed, ephemeral=True)

    async def check_member(self, member, condition_type, current_value):
        db = Database()
        rows = await db.fetchall("SELECT role_id FROM activity_roles WHERE guild_id=? AND condition_type=? AND condition_value<=?", (member.guild.id, condition_type, current_value))
        for row in rows:
            role = member.guild.get_role(row['role_id'])
            if role and role not in member.roles:
                try: await member.add_roles(role)
                except: pass
        await db.close()

async def setup(bot):
    await bot.add_cog(Activity(bot))