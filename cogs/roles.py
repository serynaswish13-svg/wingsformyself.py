import time
from typing import Optional

import discord
from discord.ext import commands, tasks

from cogs.moderation import DANGEROUS, Duration, bot_can_give
from config import Colors

NO_PING = discord.AllowedMentions.none()


def is_staff_role(role: discord.Role) -> bool:
    return any(getattr(role.permissions, name, False) for name in DANGEROUS)


class Roles(commands.Cog):
    """Role tools, temporary roles, auto roles and role restore."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.expire.start()

    async def cog_unload(self):
        self.expire.cancel()

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        if not ctx.author.guild_permissions.manage_roles:
            raise commands.MissingPermissions(["manage_roles"])
        return True

    async def allowed_role(self, ctx, role: discord.Role) -> bool:
        """Staff may only touch roles below their own, so nobody can promote themselves."""
        if not bot_can_give(role):
            problem = "I can't manage that role. Move my role above it."
        elif ctx.author.id != ctx.guild.owner_id and role >= ctx.author.top_role:
            problem = "That role isn't below your own."
        else:
            return True
        await ctx.send(f"❌ {problem}", ephemeral=True)
        return False

    async def reply(self, ctx, text: str):
        await ctx.send(text, ephemeral=True, allowed_mentions=NO_PING)

    # ========== SETTINGS ==========
    async def setting(self, guild_id: int, name: str) -> Optional[str]:
        row = await self.bot.db.fetchone(
            "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = ?", (guild_id, name))
        return row["value"] if row else None

    async def save(self, guild_id: int, name: str, value: str):
        await self.bot.db.execute(
            "INSERT INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, setting) DO UPDATE SET value = excluded.value", (guild_id, name, value))

    async def autoroles(self, guild_id: int) -> list:
        value = await self.setting(guild_id, "autoroles")
        if value is None:  # the old setting could only hold one role
            value = await self.setting(guild_id, "autorole")
        return [int(i) for i in (value or "").split(",") if i.isdecimal()]

    # ========== ROLE COMMANDS ==========
    @commands.hybrid_group(name="role", aliases=["r"], fallback="help")
    @commands.bot_has_permissions(manage_roles=True)
    async def role(self, ctx):
        """Manage roles."""
        p = ctx.clean_prefix
        lines = ("give @member <role>", "take @member <role>", "temp @member <time> <role>", "temps",
                 "create <name> [#color]", "delete <role>", "rename <role> <new name>",
                 "color <role> <#color>", "info <role>", "restore on|off")
        await ctx.send(embed=discord.Embed(title="Role commands", color=Colors.PRIMARY,
                                           description="\n".join(f"`{p}role {x}`" for x in lines)), ephemeral=True)

    @role.command(name="give")
    async def give(self, ctx, member: discord.Member, *, role: discord.Role):
        """Give a member a role."""
        if not await self.allowed_role(ctx, role):
            return
        await member.add_roles(role, reason=f"Given by {ctx.author}")
        await self.bot.db.execute(  # giving it normally makes it permanent
            "DELETE FROM temp_roles WHERE guild_id = ? AND user_id = ? AND role_id = ?",
            (ctx.guild.id, member.id, role.id))
        await self.reply(ctx, f"✅ Gave {role.mention} to {member.mention}.")

    @role.command(name="take")
    async def take(self, ctx, member: discord.Member, *, role: discord.Role):
        """Remove a role from a member."""
        if not await self.allowed_role(ctx, role):
            return
        await member.remove_roles(role, reason=f"Removed by {ctx.author}")
        await self.bot.db.execute(
            "DELETE FROM temp_roles WHERE guild_id = ? AND user_id = ? AND role_id = ?",
            (ctx.guild.id, member.id, role.id))
        await self.reply(ctx, f"✅ Removed {role.mention} from {member.mention}.")

    @role.command(name="temp")
    async def temp(self, ctx, member: discord.Member, duration: Duration, *, role: discord.Role):
        """Give a role that removes itself, e.g. 2h or 7d."""
        if not await self.allowed_role(ctx, role):
            return
        key = (ctx.guild.id, member.id, role.id)
        existing = await self.bot.db.fetchone(
            "SELECT 1 AS x FROM temp_roles WHERE guild_id = ? AND user_id = ? AND role_id = ?", key)
        if role in member.roles and not existing:
            return await self.reply(ctx, "❌ They already have that role permanently.")
        await member.add_roles(role, reason=f"Temporary role from {ctx.author}")
        ends = time.time() + duration
        await self.bot.db.execute(
            "INSERT OR REPLACE INTO temp_roles (guild_id, user_id, role_id, expires_at) VALUES (?, ?, ?, ?)",
            (*key, ends))
        await self.reply(ctx, f"⏳ {member.mention} has {role.mention} until <t:{int(ends)}:f>.")

    @role.command(name="temps")
    async def temps(self, ctx):
        """List temporary roles."""
        rows = await self.bot.db.fetchall(
            "SELECT user_id, role_id, expires_at FROM temp_roles WHERE guild_id = ? ORDER BY expires_at LIMIT 25",
            (ctx.guild.id,))
        lines = [f"<@{r['user_id']}> <@&{r['role_id']}> ends <t:{int(r['expires_at'])}:R>" for r in rows]
        await self.reply(ctx, "\n".join(lines) or "No temporary roles.")

    @role.command(name="create")
    async def create(self, ctx, *, name: str):
        """Create a role. End with a #color if you like."""
        colour = discord.Colour.default()
        head, _, last = name.rpartition(" ")
        if head and last.startswith("#"):
            colour = self.parse_colour(last)
            if colour is None:
                return await self.reply(ctx, "❌ Colors look like `#2d8a4e`.")
            name = head
        role = await ctx.guild.create_role(name=name[:100], colour=colour, reason=f"Created by {ctx.author}")
        await self.reply(ctx, f"✅ Created {role.mention}.")

    @staticmethod
    def parse_colour(text: str) -> Optional[discord.Colour]:
        try:
            value = int(text.lstrip("#"), 16)
        except ValueError:
            return None
        return discord.Colour(value) if 0 <= value <= 0xFFFFFF else None

    @role.command(name="delete")
    async def delete(self, ctx, *, role: discord.Role):
        """Delete a role."""
        if not await self.allowed_role(ctx, role):
            return
        await role.delete(reason=f"Deleted by {ctx.author}")
        await self.reply(ctx, f"✅ Deleted **{role.name}**.")

    @role.command(name="rename")
    async def rename(self, ctx, role: discord.Role, *, name: str):
        """Rename a role."""
        if not await self.allowed_role(ctx, role):
            return
        await role.edit(name=name[:100], reason=f"Renamed by {ctx.author}")
        await self.reply(ctx, f"✅ Renamed to **{name[:100]}**.")

    @role.command(name="color", aliases=["colour"])
    async def color(self, ctx, role: discord.Role, value: str):
        """Change a role's color."""
        colour = self.parse_colour(value)
        if colour is None:
            return await self.reply(ctx, "❌ Colors look like `#2d8a4e`.")
        if not await self.allowed_role(ctx, role):
            return
        await role.edit(colour=colour, reason=f"Color changed by {ctx.author}")
        await self.reply(ctx, f"✅ Color updated for {role.mention}.")

    @role.command(name="info")
    async def info(self, ctx, *, role: discord.Role):
        """Show details about a role."""
        powers = [n.replace("_", " ") for n in DANGEROUS if getattr(role.permissions, n, False)]
        embed = discord.Embed(title=role.name, colour=role.colour, description=(
            f"ID `{role.id}` • color `{role.colour}`\n{len(role.members)} members • position {role.position}\n"
            f"Created {discord.utils.format_dt(role.created_at, 'D')}"))
        embed.add_field(name="Staff powers", value=", ".join(powers) or "None")
        await ctx.send(embed=embed, ephemeral=True)

    @role.command(name="restore")
    async def restore(self, ctx, state: str):
        """Give members their roles back when they rejoin."""
        if state.lower() not in ("on", "off"):
            return await self.reply(ctx, "❌ Use `on` or `off`.")
        if not ctx.author.guild_permissions.manage_guild:
            return await self.reply(ctx, "❌ You need Manage Server for that.")
        await self.save(ctx.guild.id, "role_restore", "1" if state.lower() == "on" else "0")
        await self.reply(ctx, f"✅ Role restore is **{state.lower()}**. Staff roles are never restored.")

    # ========== AUTO ROLE ==========
    @commands.hybrid_command(name="autorole", aliases=["arole"])
    async def autorole(self, ctx, action: str = "list", *, role: Optional[discord.Role] = None):
        """Roles every new member gets: add, remove or list."""
        ids = await self.autoroles(ctx.guild.id)
        action = action.lower()
        if action == "list":
            return await self.reply(ctx, " ".join(f"<@&{i}>" for i in ids) or "No auto roles.")
        if action not in ("add", "remove") or role is None:
            return await self.reply(ctx, "❌ Use `autorole add <role>`, `autorole remove <role>` or `autorole list`.")
        if action == "add":
            if not await self.allowed_role(ctx, role):
                return
            if is_staff_role(role):
                return await self.reply(ctx, "❌ That role has staff powers. Don't hand it to everyone who joins.")
        ids = [i for i in ids if i != role.id] + ([role.id] if action == "add" else [])
        await self.save(ctx.guild.id, "autoroles", ",".join(map(str, ids[:20])))
        await self.reply(ctx, f"✅ Auto role {'added' if action == 'add' else 'removed'}: {role.mention}")

    # ========== LISTENERS ==========
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        guild = member.guild
        wanted = set() if member.bot else set(await self.autoroles(guild.id))
        key = (guild.id, member.id)
        temps = await self.bot.db.fetchall(
            "SELECT role_id FROM temp_roles WHERE guild_id = ? AND user_id = ? AND expires_at > ?",
            (*key, time.time()))
        wanted |= {r["role_id"] for r in temps}

        jailed = await self.bot.db.fetchone(
            "SELECT 1 AS x FROM jailed_users WHERE guild_id = ? AND user_id = ?", key)
        if not jailed and await self.setting(guild.id, "role_restore") == "1":
            saved = await self.bot.db.fetchall(
                "SELECT role_id FROM role_persistence WHERE guild_id = ? AND user_id = ?", key)
            wanted |= {r["role_id"] for r in saved}
            await self.bot.db.execute("DELETE FROM role_persistence WHERE guild_id = ? AND user_id = ?", key)

        roles = [guild.get_role(i) for i in wanted]
        roles = [r for r in roles if bot_can_give(r) and not is_staff_role(r)]
        if roles:
            try:
                await member.add_roles(*roles, reason="Auto role / role restore")
            except discord.HTTPException as e:
                print(f"Could not give join roles to {member.id}: {e}")

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        if member.bot or await self.setting(member.guild.id, "role_restore") != "1":
            return
        config = await self.bot.db.fetchone(
            "SELECT jail_role_id, muted_role_id, image_muted_role_id FROM guild_config WHERE guild_id = ?",
            (member.guild.id,)) or {}
        punishments = set(config.values())
        keep = [r for r in member.roles if not r.is_default() and not r.managed and r.id not in punishments]
        if not keep:
            return  # e.g. jailed: don't overwrite what was saved before
        key = (member.guild.id, member.id)
        await self.bot.db.execute("DELETE FROM role_persistence WHERE guild_id = ? AND user_id = ?", key)
        for role in keep:
            await self.bot.db.execute(
                "INSERT OR IGNORE INTO role_persistence (guild_id, user_id, role_id) VALUES (?, ?, ?)",
                (*key, role.id))

    # ========== EXPIRY ==========
    @tasks.loop(seconds=30)
    async def expire(self):
        rows = await self.bot.db.fetchall("SELECT * FROM temp_roles WHERE expires_at <= ?", (time.time(),))
        for row in rows:
            key = (row["guild_id"], row["user_id"], row["role_id"])
            guild = self.bot.get_guild(row["guild_id"])
            if guild is None:
                continue
            member, role = guild.get_member(row["user_id"]), guild.get_role(row["role_id"])
            try:
                if member and role:
                    await member.remove_roles(role, reason="Temporary role ended")
            except discord.HTTPException as e:
                print(f"Temp role removal failed: {e}")
                continue  # try again next time
            where = "WHERE guild_id = ? AND user_id = ? AND role_id = ?"
            await self.bot.db.execute(f"DELETE FROM role_persistence {where}", key)
            await self.bot.db.execute(f"DELETE FROM temp_roles {where}", key)

    @expire.before_loop
    async def before_expire(self):
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot):
    await bot.add_cog(Roles(bot))
