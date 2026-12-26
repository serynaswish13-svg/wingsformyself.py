import asyncio
import io
import json
from datetime import datetime, timezone
from typing import List, Union

import discord
from discord.ext import commands

from config import Colors
from systems.database import Database
from systems.permissions import (
    ACTIVE_PERMISSIONS, AVAILABLE_FAKE_PERMISSIONS, PERMISSION_CATEGORIES,
    PERMISSION_DESCRIPTIONS, PermissionSystem,
)

# These switch off protections, so an admin must not be able to hand them to themselves
OWNER_ONLY = ("bypass_antinuke", "override_hierarchy")
MAX_IMPORT_BYTES = 200_000

Target = Union[discord.Role, discord.Member]


def kind_of(target) -> str:
    return "role" if isinstance(target, discord.Role) else "user"


def grant_problem(ctx, target, permission: str):
    """Why this grant isn't allowed, or None."""
    if permission in OWNER_ONLY and ctx.author.id != ctx.guild.owner_id:
        return f"only the server owner can grant `{permission}`"
    if isinstance(target, discord.Role) and target.is_default() and not permission.startswith(("immune_", "vc_")):
        return f"`{permission}` can't be given to everyone"
    return None


class FakePermissions(commands.Cog):
    """Give people bot powers without giving them real Discord permissions."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        return True

    async def send(self, ctx, title: str, text: str, color: int = Colors.PRIMARY):
        await ctx.send(embed=discord.Embed(title=title, description=text[:4000] or None, color=color))

    async def grants(self, guild_id: int) -> List[dict]:
        return await Database().fetchall(
            "SELECT target_id, target_type, permission_name, granted_by FROM fake_permissions "
            "WHERE guild_id = ?", (guild_id,))

    async def forget(self, guild: discord.Guild, target_id: int, target_type: str) -> int:
        return await PermissionSystem.clear_permissions(self.bot, guild, target_id, target_type)

    async def confirm(self, ctx, question: str) -> bool:
        await ctx.send(f"⚠️ {question} Reply `yes` within 15 seconds.")

        def check(m):
            return m.author == ctx.author and m.channel == ctx.channel and m.content.lower() == "yes"

        try:
            await self.bot.wait_for("message", timeout=15, check=check)
            return True
        except asyncio.TimeoutError:
            await ctx.send("❌ Cancelled.")
            return False

    def valid(self, names) -> tuple:
        names = list(dict.fromkeys(n.lower().strip(",") for n in names))
        return ([n for n in names if n in AVAILABLE_FAKE_PERMISSIONS],
                [n for n in names if n not in AVAILABLE_FAKE_PERMISSIONS])

    @commands.group(name="permission", aliases=["fp", "fakeperm", "fperm"], invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def permission(self, ctx):
        """Fake permission system"""
        p = ctx.clean_prefix
        lines = (
            ("add @user/@role <perms...>", "grant one or more"), ("remove @user/@role <perms...>", "take away"),
            ("list [@user/@role]", "one target, or the whole server"), ("check @user <perm>", "test and see why"),
            ("copy @from @to", "copy grants"), ("clear @user/@role", "remove all from a target"),
            ("all [category]", "available permissions"), ("info <perm>", "who has it"),
            ("users <perm> / roles <perm>", "list holders"), ("stats", "numbers"),
            ("cleanup", "drop departed members and deleted roles"), ("export / import", "backup file"))
        await self.send(ctx, "🔐 Permission System",
                        "\n".join(f"`{p}fp {usage}` - {text}" for usage, text in lines)
                        + f"\n\nExample: `{p}fp add @Moderator ban kick warn`")

    @permission.command(name="add")
    async def perm_add(self, ctx, target: Target, *permissions: str):
        """Grant one or more permissions"""
        good, bad = self.valid(permissions)
        if not good and not bad:
            return await ctx.send("❌ Name at least one permission.")
        have = await PermissionSystem.get_permissions(self.bot, ctx.guild, target.id, kind_of(target))
        added, notes = [], [f"`{discord.utils.escape_markdown(b)[:30]}` isn't a permission" for b in bad]
        for name in good:
            problem = grant_problem(ctx, target, name)
            if problem:
                notes.append(problem)
            elif name in have:
                notes.append(f"already has `{name}`")
            else:
                await PermissionSystem.add_permission(
                    self.bot, ctx.guild, target.id, kind_of(target), name, ctx.author.id)
                added.append(name)
        text = f"{target.mention}: " + (", ".join(f"`{a}`" for a in added) or "nothing added")
        unused = [a for a in added if a not in ACTIVE_PERMISSIONS]
        if unused:
            text += f"\n⚠️ No command checks these yet, so they do nothing: {', '.join(unused)}"
        if notes:
            text += "\n" + "\n".join(f"• {n}" for n in notes)
        await self.send(ctx, "✅ Permissions added" if added else "Nothing changed", text,
                        Colors.SUCCESS if added else Colors.WARNING)

    @permission.command(name="remove")
    async def perm_remove(self, ctx, target: Target, *permissions: str):
        """Take away one or more permissions"""
        have = await PermissionSystem.get_permissions(self.bot, ctx.guild, target.id, kind_of(target))
        removed = [n for n in self.valid(permissions)[0] if n in have]
        if not removed:
            return await ctx.send("❌ They don't have any of those.")
        for name in removed:
            await PermissionSystem.remove_permission(self.bot, ctx.guild, target.id, kind_of(target), name)
        await self.send(ctx, "✅ Permissions removed",
                        f"{target.mention}: " + ", ".join(f"`{r}`" for r in removed), Colors.WARNING)

    @permission.command(name="list")
    async def perm_list(self, ctx, *, target: Target = None):
        """List grants for one target or the whole server"""
        if target:
            names = await PermissionSystem.get_permissions(self.bot, ctx.guild, target.id, kind_of(target))
            return await self.send(ctx, f"🔐 {target.name}",
                                   "\n".join(f"• `{n}` - {PERMISSION_DESCRIPTIONS.get(n, '')}" for n in sorted(names))
                                   or "No permissions.")
        holders = {}
        for row in await self.grants(ctx.guild.id):
            mention = f"<@&{row['target_id']}>" if row["target_type"] == "role" else f"<@{row['target_id']}>"
            holders.setdefault(mention, []).append(row["permission_name"])
        text = "\n".join(f"{who}: {', '.join(sorted(names))}" for who, names in holders.items())
        await self.send(ctx, "🔐 All grants", text or "Nothing granted yet.")

    @permission.command(name="check")
    async def perm_check(self, ctx, member: discord.Member, permission: str):
        """Test whether someone has a permission, and why"""
        name = permission.lower()
        if name not in AVAILABLE_FAKE_PERMISSIONS:
            return await ctx.send("❌ That isn't a permission.")
        sources = []
        if member.guild_permissions.administrator:
            sources.append("Administrator")
        if name in await PermissionSystem.get_permissions(self.bot, ctx.guild, member.id, "user"):
            sources.append("granted directly")
        for role in member.roles:
            if name in await PermissionSystem.get_permissions(self.bot, ctx.guild, role.id, "role"):
                sources.append(f"role {role.mention}")
        await self.send(ctx, "🔍 Permission check",
                        f"{member.mention} {'**has**' if sources else 'does **not** have'} `{name}`"
                        + (f"\nFrom: {', '.join(sources)}" if sources else ""),
                        Colors.SUCCESS if sources else Colors.ERROR)

    @permission.command(name="copy")
    async def perm_copy(self, ctx, source: Target, target: Target):
        """Copy one target's permissions to another"""
        names = await PermissionSystem.get_permissions(self.bot, ctx.guild, source.id, kind_of(source))
        allowed = [n for n in names if not grant_problem(ctx, target, n)]
        if not allowed:
            return await ctx.send("❌ Nothing that can be copied.")
        for name in allowed:
            await PermissionSystem.add_permission(
                self.bot, ctx.guild, target.id, kind_of(target), name, ctx.author.id)
        await self.send(ctx, "✅ Copied", f"{len(allowed)} permissions from {source.mention} to {target.mention}"
                        + (f" ({len(names) - len(allowed)} not allowed)" if len(allowed) < len(names) else ""),
                        Colors.SUCCESS)

    @permission.command(name="clear")
    async def perm_clear(self, ctx, *, target: Target):
        """Remove every permission from a target"""
        if await self.confirm(ctx, f"Clear all permissions from {target.name}?"):
            count = await self.forget(ctx.guild, target.id, kind_of(target))
            await self.send(ctx, "🗑️ Cleared", f"Removed {count} from {target.mention}", Colors.WARNING)

    @permission.command(name="all")
    async def perm_all(self, ctx, *, category: str = None):
        """List every permission"""
        embed = discord.Embed(title="📋 Available permissions", color=Colors.PRIMARY)
        for title, names in PERMISSION_CATEGORIES.items():
            if category and category.lower() not in title.lower():
                continue
            value = " ".join(f"`{n}`" if n in ACTIVE_PERMISSIONS else f"~~{n}~~" for n in names)
            embed.add_field(name=title, value=value[:1024], inline=False)
        if not embed.fields:
            return await ctx.send("❌ No such category.")
        embed.set_footer(text="Crossed out: not checked by any command yet")
        await ctx.send(embed=embed)

    @permission.command(name="info")
    async def perm_info(self, ctx, permission: str):
        """About one permission"""
        name = permission.lower()
        if name not in AVAILABLE_FAKE_PERMISSIONS:
            close = [p for p in AVAILABLE_FAKE_PERMISSIONS if name in p][:3]
            return await ctx.send("❌ That isn't a permission." + (f" Did you mean: {', '.join(close)}?" if close else ""))
        users = await PermissionSystem.get_users_with_permission(self.bot, ctx.guild, name)
        roles = await PermissionSystem.get_roles_with_permission(self.bot, ctx.guild, name)
        notes = [PERMISSION_DESCRIPTIONS.get(name, ""), f"Granted to {len(users)} users and {len(roles)} roles."]
        if name in OWNER_ONLY:
            notes.append("Only the server owner can grant this.")
        if name not in ACTIVE_PERMISSIONS:
            notes.append("⚠️ No command checks this yet.")
        await self.send(ctx, f"🔐 {name}", "\n".join(notes))

    async def holders(self, ctx, permission: str, target_type: str):
        name = permission.lower()
        ids = [r["target_id"] for r in await self.grants(ctx.guild.id)
               if r["permission_name"] == name and r["target_type"] == target_type]
        mark = "@&" if target_type == "role" else "@"
        await self.send(ctx, f"{len(ids)} {target_type}s with {name[:40]}",
                        "\n".join(f"<{mark}{i}> (`{i}`)" for i in ids[:40]) or "None.")

    @permission.command(name="users")
    async def perm_users(self, ctx, permission: str):
        """Users granted a permission"""
        await self.holders(ctx, permission, "user")

    @permission.command(name="roles")
    async def perm_roles(self, ctx, permission: str):
        """Roles granted a permission"""
        await self.holders(ctx, permission, "role")

    @permission.command(name="stats")
    async def perm_stats(self, ctx):
        """Permission numbers"""
        stats = await PermissionSystem.get_permission_stats(self.bot, ctx.guild)
        top = "\n".join(f"• `{p['name']}` - {p['count']}" for p in stats["top_permissions"])
        await self.send(ctx, "📊 Permission stats",
                        f"Grants: **{stats['total']}**\nUsers: **{stats['users_with_perms']}**\n"
                        f"Roles: **{stats['roles_with_perms']}**\n{top}")

    @permission.command(name="cleanup")
    async def perm_cleanup(self, ctx):
        """Drop grants for departed members and deleted roles"""
        if not ctx.guild.chunked:
            await ctx.guild.chunk()  # otherwise present members could look departed
        stale = set()
        for row in await self.grants(ctx.guild.id):
            find = ctx.guild.get_role if row["target_type"] == "role" else ctx.guild.get_member
            if not find(row["target_id"]):
                stale.add((row["target_id"], row["target_type"]))
        if not stale:
            return await ctx.send("✅ Nothing to clean up.")
        if await self.confirm(ctx, f"Remove grants for {len(stale)} missing users or roles?"):
            for target_id, target_type in stale:
                await self.forget(ctx.guild, target_id, target_type)
            await ctx.send(f"🧹 Cleaned up {len(stale)}.")

    @permission.command(name="export")
    async def perm_export(self, ctx):
        """Save all grants to a file"""
        data = await PermissionSystem.export_permissions(self.bot, ctx.guild)
        file = discord.File(io.BytesIO(json.dumps(data, indent=2).encode()),
                            filename=f"permissions_{ctx.guild.id}.json")
        await ctx.send(f"📦 {len(data['permissions'])} grants", file=file)

    @permission.command(name="import")
    async def perm_import(self, ctx):
        """Restore grants from an attached export file"""
        files = ctx.message.attachments
        if not files or not files[0].filename.endswith(".json") or files[0].size > MAX_IMPORT_BYTES:
            return await ctx.send("❌ Attach an export `.json` file (under 200 KB).")
        try:
            entries = json.loads(await files[0].read())["permissions"]
            entries = [(int(e["target_id"]), e["target_type"], e["permission"]) for e in entries]
        except (ValueError, KeyError, TypeError):
            return await ctx.send("❌ That isn't a permission export file.")
        added = skipped = 0
        for target_id, target_type, name in entries:
            target = (ctx.guild.get_role(target_id) if target_type == "role"
                      else ctx.guild.get_member(target_id) if target_type == "user" else None)
            if not target or name not in AVAILABLE_FAKE_PERMISSIONS or grant_problem(ctx, target, name):
                skipped += 1
                continue
            await PermissionSystem.add_permission(
                self.bot, ctx.guild, target_id, target_type, name, ctx.author.id)
            added += 1
        await self.send(ctx, "📥 Import done", f"Imported {added}, skipped {skipped}.", Colors.SUCCESS)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role):
        await self.forget(role.guild, role.id, "role")


async def setup(bot: commands.Bot):
    await bot.add_cog(FakePermissions(bot))
