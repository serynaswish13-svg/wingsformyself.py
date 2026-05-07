import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from config import Colors

class Activity(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="activityrole")
    @commands.has_permissions(manage_roles=True)
    async def activityrole(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send(embed=EmbedBuilder.info("Activity Roles",
                "`,,activityrole add <role> <type> <value>`\n"
                "Types: messages, voice_hours, level\n"
                "Example: `,,activityrole add @Active level 10`"))
    
    @activityrole.command(name="add")
    async def activityrole_add(self, ctx, role: discord.Role, condition_type: str, value: int):
        if condition_type not in ["messages", "voice_hours", "level"]:
            return await ctx.send(embed=EmbedBuilder.error("Invalid type", "Use: messages, voice_hours, level"), ephemeral=True)
        db = Database()
        await db.execute("INSERT OR REPLACE INTO activity_roles (guild_id, role_id, condition_type, condition_value) VALUES (?,?,?,?)",
                         (ctx.guild.id, role.id, condition_type, value))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Activity Role Set", f"Role {role.mention} when {condition_type} reaches {value}"))

    @activityrole.command(name="remove")
    async def activityrole_remove(self, ctx, role: discord.Role):
        db = Database()
        await db.execute("DELETE FROM activity_roles WHERE guild_id=? AND role_id=?", (ctx.guild.id, role.id))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Removed"))

    @activityrole.command(name="list")
    async def activityrole_list(self, ctx):
        db = Database()
        rows = await db.fetchall("SELECT role_id, condition_type, condition_value FROM activity_roles WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        if not rows:
            return await ctx.send(embed=EmbedBuilder.info("No activity roles"))
        embed = discord.Embed(title="Activity Roles", color=Colors.PRIMARY)
        for row in rows:
            role = ctx.guild.get_role(row['role_id'])
            embed.add_field(name=role.name if role else "Unknown", value=f"{row['condition_type']} >= {row['condition_value']}", inline=False)
        await ctx.send(embed=embed)

    # Called by leveling and voice cogs to check conditions
    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        # Not used directly – checks happen in leveling/voice
        pass

async def setup(bot):
    await bot.add_cog(Activity(bot))