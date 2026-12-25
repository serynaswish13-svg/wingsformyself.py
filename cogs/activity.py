import discord
from discord.ext import commands, tasks

from cogs.moderation import DANGEROUS, bot_can_give
from config import Colors

TYPES = {"msg": "messages", "voice": "voice hours", "level": "level"}


class Activity(commands.Cog):
    """Roles earned by chatting, time in voice, or level."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.sync_all.start()

    async def cog_unload(self):
        self.sync_all.cancel()

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        return True

    # ========== DATA ==========
    async def rules(self, guild_id: int) -> list:
        return await self.bot.db.fetchall(
            "SELECT role_id, condition_type, condition_value FROM activity_roles "
            "WHERE guild_id = ? ORDER BY condition_value", (guild_id,))

    async def stats(self, guild_id: int, user_id: int) -> dict:
        key = (guild_id, user_id)
        row = await self.bot.db.fetchone(
            "SELECT messages, voice_time, level FROM user_stats WHERE guild_id = ? AND user_id = ?", key) or {}
        ranked = await self.bot.db.fetchone(
            "SELECT level FROM levels WHERE guild_id = ? AND user_id = ?", key)
        return {"msg": row.get("messages") or 0, "voice": (row.get("voice_time") or 0) // 3600,
                "level": ranked["level"] if ranked else row.get("level") or 1}

    # ========== GIVING ROLES ==========
    async def sync(self, member: discord.Member, rules: list = None) -> list:
        rules = await self.rules(member.guild.id) if rules is None else rules
        if member.bot or not rules:
            return []
        stats = await self.stats(member.guild.id, member.id)
        earned = []
        for rule in rules:
            role = member.guild.get_role(rule["role_id"])
            if (bot_can_give(role) and role not in member.roles
                    and stats.get(rule["condition_type"], 0) >= rule["condition_value"]):
                earned.append(role)
        if earned:
            try:
                await member.add_roles(*earned, reason="Activity milestone")
            except discord.HTTPException as e:
                print(f"Activity roles failed for {member.id}: {e}")
                return []
        return earned

    async def check_member(self, member: discord.Member, condition_type: str = None, value: int = None):
        """Called by the leveling code as soon as someone levels up."""
        await self.sync(member)

    @tasks.loop(minutes=2)
    async def sync_all(self):
        """Message and voice milestones are picked up here."""
        rows = await self.bot.db.fetchall("SELECT DISTINCT guild_id FROM activity_roles")
        for row in rows:
            guild = self.bot.get_guild(row["guild_id"])
            if not guild:
                continue
            rules = await self.rules(guild.id)
            members = await self.bot.db.fetchall("SELECT user_id FROM user_stats WHERE guild_id = ?", (guild.id,))
            for entry in members:
                member = guild.get_member(entry["user_id"])
                if member:
                    await self.sync(member, rules)

    @sync_all.before_loop
    async def before_sync(self):
        await self.bot.wait_until_ready()

    # ========== COMMANDS ==========
    @commands.hybrid_group(name="activerole", aliases=["act", "arr", "activityrole"], fallback="list")
    async def activerole(self, ctx):
        """Show the roles you can earn."""
        lines = [f"<@&{r['role_id']}>: **{r['condition_value']}** {TYPES.get(r['condition_type'], '')}"
                 for r in await self.rules(ctx.guild.id)]
        p = ctx.clean_prefix
        embed = discord.Embed(title="🎯 Activity roles", color=Colors.PRIMARY, description=(
            "\n".join(lines) or f"None yet. Add one with `{p}activerole add @role msg 100`")[:4000])
        embed.set_footer(text=f"{p}activerole check shows your progress")
        await ctx.send(embed=embed, ephemeral=True)

    @activerole.command(name="add")
    @commands.has_permissions(manage_roles=True)
    async def add(self, ctx, role: discord.Role, condition: str, value: commands.Range[int, 1, 100000]):
        """Give a role at a milestone: msg, voice (hours) or level."""
        condition = condition.lower()
        if condition not in TYPES:
            return await ctx.send("❌ Type must be `msg`, `voice` or `level`.", ephemeral=True)
        if not bot_can_give(role):
            return await ctx.send("❌ I can't give that role. Move my role above it.", ephemeral=True)
        if ctx.author.id != ctx.guild.owner_id and role >= ctx.author.top_role:
            return await ctx.send("❌ That role isn't below your own.", ephemeral=True)
        if any(getattr(role.permissions, p, False) for p in DANGEROUS):
            return await ctx.send("❌ That role has staff powers, so it can't be earned by activity.", ephemeral=True)
        key = (ctx.guild.id, role.id, condition)
        async with self.bot.db.transaction():
            await self.bot.db.execute(
                "DELETE FROM activity_roles WHERE guild_id = ? AND role_id = ? AND condition_type = ?", key)
            await self.bot.db.execute(
                "INSERT INTO activity_roles (guild_id, role_id, condition_type, condition_value) "
                "VALUES (?, ?, ?, ?)", (*key, value))
        await ctx.send(f"✅ {role.mention} at **{value}** {TYPES[condition]}. Members who already qualify "
                       "get it within a few minutes.", ephemeral=True,
                       allowed_mentions=discord.AllowedMentions.none())

    @activerole.command(name="remove")
    @commands.has_permissions(manage_roles=True)
    async def remove(self, ctx, role: discord.Role):
        """Stop a role being earned. Members who have it keep it."""
        done = await self.bot.db.execute(
            "DELETE FROM activity_roles WHERE guild_id = ? AND role_id = ?", (ctx.guild.id, role.id))
        await ctx.send("✅ Removed." if done.rowcount else "❌ That isn't an activity role.", ephemeral=True)

    @activerole.command(name="check")
    async def check(self, ctx, member: discord.Member = None):
        """See your progress (or someone else's)."""
        member = member or ctx.author
        stats = await self.stats(ctx.guild.id, member.id)
        lines = []
        for rule in await self.rules(ctx.guild.id):
            role = ctx.guild.get_role(rule["role_id"])
            if not role:
                continue
            have, need = stats.get(rule["condition_type"], 0), rule["condition_value"]
            filled = min(10, have * 10 // need)
            mark = "✅" if role in member.roles else f"`{'█' * filled}{'░' * (10 - filled)}` {have}/{need}"
            lines.append(f"{mark} {role.mention} ({TYPES.get(rule['condition_type'], '')})")
        embed = discord.Embed(title=f"{member.display_name}'s progress", color=Colors.PRIMARY, description=(
            f"{stats['msg']:,} messages • {stats['voice']} voice hours • level {stats['level']}\n\n"
            + ("\n".join(lines) or "No activity roles are set up."))[:4000])
        await ctx.send(embed=embed, ephemeral=True)

    @activerole.command(name="reset")
    @commands.has_permissions(administrator=True)
    async def reset(self, ctx, member: discord.Member, confirm: str = ""):
        """Wipe a member's messages, voice time and level. Add the word confirm."""
        if confirm.lower() != "confirm":
            return await ctx.send(f"⚠️ This erases their progress. Run it again ending with `confirm`.",
                                  ephemeral=True)
        key = (ctx.guild.id, member.id)
        await self.bot.db.execute(
            "UPDATE user_stats SET messages = 0, voice_time = 0, xp = 0, level = 1 "
            "WHERE guild_id = ? AND user_id = ?", key)
        await self.bot.db.execute("DELETE FROM levels WHERE guild_id = ? AND user_id = ?", key)
        ids = {r["role_id"] for r in await self.rules(ctx.guild.id)}
        roles = [r for r in member.roles if r.id in ids and bot_can_give(r)]
        if roles:
            await member.remove_roles(*roles, reason=f"Activity reset by {ctx.author}")
        await ctx.send(f"✅ Reset {member.mention} and removed {len(roles)} role(s).", ephemeral=True,
                       allowed_mentions=discord.AllowedMentions.none())


async def setup(bot: commands.Bot):
    await bot.add_cog(Activity(bot))
