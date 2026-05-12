import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
from datetime import datetime, timedelta

class Activity(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.progress_cache = {}

    @commands.hybrid_group(name="activerole", aliases=["act", "arr"])
    @commands.has_permissions(manage_roles=True)
    async def activerole(self, ctx):
        """Auto-roles based on activity milestones."""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="🍃 Activity Roles",
                description="```\nAuto-assign roles when members hit milestones.\n```",
                color=0x2d8a4e
            )
            embed.add_field(
                name="Commands",
                value="```\n,,activerole add @role <type> <value>\n,,activerole remove @role\n,,activerole list\n,,activerole check @member\n,,activerole reset @member\n,,activerole info\n```",
                inline=False
            )
            embed.add_field(
                name="Types",
                value="```\nmsg   - Messages sent\nvoice - Hours in voice channels\nlevel - Server level (from leveling system)\n```",
                inline=False
            )
            embed.set_footer(text="Activity roles are checked automatically on milestone reach")
            await ctx.send(embed=embed, ephemeral=True)

    @activerole.command(name="add")
    async def activerole_add(self, ctx, role: discord.Role, condition: str, value: int):
        """Add an activity role - ,,activerole add @role msg 100"""
        c = condition.lower()
        if c not in ("msg", "voice", "level"):
            return await ctx.send("❌ Type must be: `msg`, `voice`, or `level`.", ephemeral=True)
        
        if value < 1:
            return await ctx.send("❌ Value must be at least 1.", ephemeral=True)
        
        if role.is_default() or role.managed:
            return await ctx.send("❌ Cannot use that role.", ephemeral=True)
        
        if role.position >= ctx.guild.me.top_role.position:
            return await ctx.send("❌ My role is not high enough to assign that role.", ephemeral=True)

        db = Database()
        
        # Check if role already exists for this type
        existing = await db.fetch(
            "SELECT 1 FROM activity_roles WHERE guild_id=? AND role_id=? AND condition_type=?",
            (ctx.guild.id, role.id, c)
        )
        
        if existing:
            await db.execute(
                "UPDATE activity_roles SET condition_value=? WHERE guild_id=? AND role_id=? AND condition_type=?",
                (value, ctx.guild.id, role.id, c)
            )
            msg = f"🍃 Updated {role.mention} to require {c} = {value}"
        else:
            await db.execute(
                "INSERT INTO activity_roles (guild_id, role_id, condition_type, condition_value) VALUES (?,?,?,?)",
                (ctx.guild.id, role.id, c, value)
            )
            msg = f"🍃 {role.mention} will be given when {c} reaches {value}"
        
        await db.close()
        await ctx.send(msg, ephemeral=True)

    @activerole.command(name="remove")
    async def activerole_remove(self, ctx, role: discord.Role):
        """Remove an activity role - ,,activerole remove @role"""
        db = Database()
        await db.execute(
            "DELETE FROM activity_roles WHERE guild_id=? AND role_id=?",
            (ctx.guild.id, role.id)
        )
        await db.close()
        await ctx.send(f"🍃 Removed activity condition from {role.mention}", ephemeral=True)

    @activerole.command(name="list")
    async def activerole_list(self, ctx):
        """List all activity roles - ,,activerole list"""
        db = Database()
        rows = await db.fetchall(
            "SELECT role_id, condition_type, condition_value FROM activity_roles WHERE guild_id=? ORDER BY condition_value",
            (ctx.guild.id,)
        )
        await db.close()
        
        if not rows:
            return await ctx.send("```\nNo activity roles configured.\nUse ,,activerole add @role msg 100\n```", ephemeral=True)
        
        embed = discord.Embed(
            title="🍃 Activity Roles",
            description=f"```\nTotal: {len(rows)} configured\n```",
            color=0x2d8a4e
        )
        
        msg_roles = []
        voice_roles = []
        level_roles = []
        
        for row in rows:
            role = ctx.guild.get_role(row['role_id'])
            if not role:
                continue
            
            line = f"{role.name} › {row['condition_value']}"
            if row['condition_type'] == 'msg':
                msg_roles.append(line)
            elif row['condition_type'] == 'voice':
                voice_roles.append(f"{line} hours")
            elif row['condition_type'] == 'level':
                level_roles.append(line)
        
        if msg_roles:
            embed.add_field(name="📝 Messages", value=f"```\n" + "\n".join(msg_roles[:10]) + ("\n..." if len(msg_roles) > 10 else "") + "```", inline=False)
        if voice_roles:
            embed.add_field(name="🎙️ Voice", value=f"```\n" + "\n".join(voice_roles[:10]) + ("\n..." if len(voice_roles) > 10 else "") + "```", inline=False)
        if level_roles:
            embed.add_field(name="📈 Level", value=f"```\n" + "\n".join(level_roles[:10]) + ("\n..." if len(level_roles) > 10 else "") + "```", inline=False)
        
        await ctx.send(embed=embed, ephemeral=True)

    @activerole.command(name="check")
    async def activerole_check(self, ctx, member: discord.Member):
        """Check a member's progress - ,,activerole check @user"""
        db = Database()
        
        # Get member stats
        stats = await db.fetch(
            "SELECT messages, voice_time, level FROM user_stats WHERE user_id=? AND guild_id=?",
            (member.id, ctx.guild.id)
        )
        
        if not stats:
            stats = {'messages': 0, 'voice_time': 0, 'level': 1}
        
        # Get activity roles
        roles_data = await db.fetchall(
            "SELECT role_id, condition_type, condition_value FROM activity_roles WHERE guild_id=?",
            (ctx.guild.id,)
        )
        await db.close()
        
        if not roles_data:
            return await ctx.send(f"```\nNo activity roles configured for this server.\n```", ephemeral=True)
        
        embed = discord.Embed(
            title=f"🍃 {member.display_name}",
            description=f"```\nMessages: {stats['messages']:,}\nVoice Time: {stats['voice_time']//3600}h {stats['voice_time']%3600//60}m\nLevel: {stats['level']}\n```",
            color=member.color if member.color.value != 0 else 0x2d8a4e
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        
        earned = []
        progress_lines = []
        
        for role_data in roles_data:
            role = ctx.guild.get_role(role_data['role_id'])
            if not role:
                continue
            
            current = 0
            if role_data['condition_type'] == 'msg':
                current = stats['messages']
            elif role_data['condition_type'] == 'voice':
                current = stats['voice_time'] // 3600  # Hours
            elif role_data['condition_type'] == 'level':
                current = stats['level']
            
            target = role_data['condition_value']
            has_role = role in member.roles
            
            if current >= target:
                earned.append(role.mention)
                status = "✅ OWNED"
            else:
                status = f"⏳ {current}/{target}"
            
            bar_length = 10
            filled = int((current / target) * bar_length) if target > 0 else 0
            filled = min(filled, bar_length)
            bar = "█" * filled + "░" * (bar_length - filled)
            
            progress_lines.append(f"`{bar}` {status} › {role.name}")
        
        if earned:
            embed.add_field(name="🏆 Earned Roles", value=" ".join(earned), inline=False)
        
        if progress_lines:
            embed.add_field(name="📊 Progress", value=f"```\n" + "\n".join(progress_lines[:15]) + ("\n..." if len(progress_lines) > 15 else "") + "```", inline=False)
        
        await ctx.send(embed=embed, ephemeral=True)

    @activerole.command(name="reset")
    @commands.has_permissions(administrator=True)
    async def activerole_reset(self, ctx, member: discord.Member):
        """Reset a member's activity progress (admin only)"""
        db = Database()
        
        # Remove all activity roles from member
        roles_data = await db.fetchall(
            "SELECT role_id FROM activity_roles WHERE guild_id=?",
            (ctx.guild.id,)
        )
        
        removed = 0
        for role_data in roles_data:
            role = ctx.guild.get_role(role_data['role_id'])
            if role and role in member.roles:
                try:
                    await member.remove_roles(role, reason="Activity reset by admin")
                    removed += 1
                except:
                    pass
        
        # Reset stats
        await db.execute(
            "UPDATE user_stats SET messages=0, voice_time=0, xp=0, level=1 WHERE user_id=? AND guild_id=?",
            (member.id, ctx.guild.id)
        )
        
        await db.close()
        await ctx.send(f"🍃 Reset {member.mention}'s activity progress. Removed {removed} roles.", ephemeral=True)

    @activerole.command(name="info")
    async def activerole_info(self, ctx):
        """Show activity role system info"""
        db = Database()
        
        total_roles = await db.fetch(
            "SELECT COUNT(*) FROM activity_roles WHERE guild_id=?",
            (ctx.guild.id,)
        )
        
        members_with_roles = await db.fetch(
            "SELECT COUNT(DISTINCT user_id) FROM user_stats WHERE guild_id=?",
            (ctx.guild.id,)
        )
        
        await db.close()
        
        embed = discord.Embed(
            title="🍃 Activity Role System",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Configured Roles", value=f"```\n{total_roles[0] or 0}\n```", inline=True)
        embed.add_field(name="Tracked Members", value=f"```\n{members_with_roles[0] or 0}\n```", inline=True)
        embed.add_field(name="Auto-Assign", value="```\nEnabled\n```", inline=True)
        embed.set_footer(text="Roles are assigned automatically when milestones are reached")
        
        await ctx.send(embed=embed, ephemeral=True)

    async def check_member(self, member, condition_type, current_value):
        """Check and assign roles for a member (called from other systems)"""
        if member.bot:
            return
        
        db = Database()
        
        # Get all roles that should be assigned based on this condition
        rows = await db.fetchall(
            "SELECT role_id, condition_value FROM activity_roles WHERE guild_id=? AND condition_type=? AND condition_value<=?",
            (member.guild.id, condition_type, current_value)
        )
        
        assigned = []
        for row in rows:
            role = member.guild.get_role(row['role_id'])
            if role and role not in member.roles:
                try:
                    # Check role hierarchy
                    if role.position >= member.guild.me.top_role.position:
                        continue
                    await member.add_roles(role, reason=f"Activity milestone: {condition_type} = {current_value}")
                    assigned.append(role.name)
                except:
                    pass
        
        await db.close()
        
        if assigned:
            print(f"✅ Assigned roles to {member.name}: {', '.join(assigned)}")

    async def check_all_conditions(self, member):
        """Check all conditions for a member (full sync)"""
        if member.bot:
            return
        
        db = Database()
        
        # Get member stats
        stats = await db.fetch(
            "SELECT messages, voice_time, level FROM user_stats WHERE user_id=? AND guild_id=?",
            (member.id, member.guild.id)
        )
        
        if not stats:
            await db.close()
            return
        
        messages = stats['messages']
        voice_hours = stats['voice_time'] // 3600
        level = stats['level']
        
        # Get all activity roles
        rows = await db.fetchall(
            "SELECT role_id, condition_type, condition_value FROM activity_roles WHERE guild_id=?",
            (member.guild.id,)
        )
        
        assigned = []
        for row in rows:
            role = member.guild.get_role(row['role_id'])
            if not role or role in member.roles:
                continue
            
            if role.position >= member.guild.me.top_role.position:
                continue
            
            current = 0
            if row['condition_type'] == 'msg':
                current = messages
            elif row['condition_type'] == 'voice':
                current = voice_hours
            elif row['condition_type'] == 'level':
                current = level
            
            if current >= row['condition_value']:
                try:
                    await member.add_roles(role, reason="Activity milestone check")
                    assigned.append(role.name)
                except:
                    pass
        
        await db.close()
        return assigned


async def setup(bot):
    await bot.add_cog(Activity(bot))