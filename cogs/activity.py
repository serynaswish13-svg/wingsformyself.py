import discord
from discord.ext import commands
from systems.database import Database
from config import Colors

class Activity(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="activityrole")
    @commands.has_permissions(manage_roles=True)
    async def activityrole(self, ctx):
        """Manage auto‑assign roles based on activity."""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="Activity Roles",
                description="Auto‑assign roles when members reach activity milestones.",
                color=Colors.PRIMARY
            )
            embed.add_field(
                name="Commands",
                value=(
                    "`,,activityrole add <role> <type> <value>`\n"
                    "`,,activityrole remove <role>`\n"
                    "`,,activityrole list`\n"
                    "`,,activityrole check <member>`"
                ),
                inline=False
            )
            embed.add_field(
                name="Types",
                value="`messages` | `voice_hours` | `level`",
                inline=False
            )
            await ctx.send(embed=embed, ephemeral=True)

    @activityrole.command(name="add")
    async def activityrole_add(self, ctx, role: discord.Role, condition_type: str, value: int):
        valid_types = ["messages", "voice_hours", "level"]
        condition_type = condition_type.lower()
        if condition_type not in valid_types:
            return await ctx.send(
                f"Invalid type. Use: {', '.join(valid_types)}",
                ephemeral=True
            )
        if value < 1:
            return await ctx.send("Value must be at least 1.", ephemeral=True)
        if role.is_default() or role.managed:
            return await ctx.send("Cannot use that role.", ephemeral=True)

        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO activity_roles (guild_id, role_id, condition_type, condition_value) VALUES (?,?,?,?)",
            (ctx.guild.id, role.id, condition_type, value)
        )
        await db.close()
        await ctx.send(f"Activity role set: {role.mention} when {condition_type} reaches {value}.", ephemeral=True)

    @activityrole.command(name="remove")
    async def activityrole_remove(self, ctx, role: discord.Role):
        db = Database()
        existing = await db.fetch(
            "SELECT 1 FROM activity_roles WHERE guild_id=? AND role_id=?",
            (ctx.guild.id, role.id)
        )
        if not existing:
            await db.close()
            return await ctx.send("That role has no activity condition.", ephemeral=True)
        await db.execute(
            "DELETE FROM activity_roles WHERE guild_id=? AND role_id=?",
            (ctx.guild.id, role.id)
        )
        await db.close()
        await ctx.send("Activity role removed.", ephemeral=True)

    @activityrole.command(name="list")
    async def activityrole_list(self, ctx):
        db = Database()
        rows = await db.fetchall(
            "SELECT role_id, condition_type, condition_value FROM activity_roles WHERE guild_id=?",
            (ctx.guild.id,)
        )
        await db.close()
        if not rows:
            return await ctx.send("No activity roles configured.", ephemeral=True)

        embed = discord.Embed(title="Activity Roles", color=Colors.PRIMARY)
        for row in rows:
            role = ctx.guild.get_role(row['role_id'])
            name = role.name if role else "Unknown Role"
            embed.add_field(
                name=name,
                value=f"{row['condition_type']} >= {row['condition_value']}",
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)

    @activityrole.command(name="check")
    async def activityrole_check(self, ctx, member: discord.Member):
        """Check a member's progress toward activity roles."""
        db = Database()
        # Level
        level_data = await db.fetch(
            "SELECT level FROM levels WHERE user_id=? AND guild_id=?",
            (member.id, ctx.guild.id)
        )
        level = level_data['level'] if level_data else 1

        # Messages (approximate – use level config for now)
        msg_count = 0

        # Voice hours (approximate from VC activity)
        voice_seconds = await db.fetch(
            "SELECT COALESCE(SUM(duration),0) FROM vc_activity WHERE user_id=? AND guild_id=?",
            (member.id, ctx.guild.id)
        )
        voice_hours = (voice_seconds[0] or 0) / 3600

        # Activity roles
        roles = await db.fetchall(
            "SELECT role_id, condition_type, condition_value FROM activity_roles WHERE guild_id=?",
            (ctx.guild.id,)
        )
        await db.close()

        embed = discord.Embed(title=f"Progress for {member.display_name}", color=Colors.PRIMARY)
        embed.add_field(name="Level", value=str(level))
        embed.add_field(name="Voice Hours", value=f"{voice_hours:.1f}")

        if roles:
            progress = ""
            for row in roles:
                role = ctx.guild.get_role(row['role_id'])
                if not role:
                    continue
                cond = row['condition_type']
                target = row['condition_value']
                current = {"level": level, "voice_hours": int(voice_hours)}.get(cond, 0)
                has = "Yes" if current >= target else "No"
                progress += f"{role.mention}: {cond} {current}/{target} ({has})\n"
            embed.add_field(name="Activity Roles", value=progress or "None", inline=False)
        else:
            embed.add_field(name="Activity Roles", value="None configured", inline=False)

        await ctx.send(embed=embed, ephemeral=True)

    # Check conditions when member updates (called externally by leveling/voice)
    async def check_member(self, member, condition_type, current_value):
        db = Database()
        roles = await db.fetchall(
            "SELECT role_id FROM activity_roles WHERE guild_id=? AND condition_type=? AND condition_value<=?",
            (member.guild.id, condition_type, current_value)
        )
        for row in roles:
            role = member.guild.get_role(row['role_id'])
            if role and role not in member.roles:
                try:
                    await member.add_roles(role)
                except discord.Forbidden:
                    pass
        await db.close()

async def setup(bot):
    await bot.add_cog(Activity(bot))