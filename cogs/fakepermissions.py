import discord
from discord.ext import commands
from systems.database import Database
from systems.permissions import AVAILABLE_FAKE_PERMISSIONS, PERMISSION_DESCRIPTIONS, PermissionSystem
from config import Colors

class FakePermissions(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.group(name="permission", aliases=["fp", "fakeperm", "fperm"], invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def permission(self, ctx):
        """Fake permission system - ,,permission help for commands"""
        embed = discord.Embed(
            title="🍃 Permission System",
            description="```\n,,permission add @user/@role <perm>  - Add permission\n,,permission remove @user/@role <perm> - Remove permission\n,,permission list @user/@role       - List permissions\n,,permission check @user <perm>    - Check permission\n,,permission all                    - List all available\n,,permission clear @user/@role      - Clear all permissions\n,,permission info <perm>            - Show permission info\n```",
            color=0x2d8a4e
        )
        embed.add_field(
            name="Example",
            value="```\n,,permission add @Moderator kick\n,,permission add @User bypass_jail\n,,permission check @User bypass_jail\n```",
            inline=False
        )
        await ctx.send(embed=embed, ephemeral=True)

    @permission.command(name="add")
    async def perm_add(self, ctx, target: str, permission: str):
        """Add a permission - ,,permission add @user/@role <perm>"""
        if permission not in AVAILABLE_FAKE_PERMISSIONS:
            return await ctx.send(f"❌ `{permission}` is not a valid permission.\nUse `,,permission all` to see all.", ephemeral=True)
        
        obj, typ = await self.resolve(ctx, target)
        if not obj:
            return await ctx.send("❌ Target not found.", ephemeral=True)
        
        await PermissionSystem.add_permission(self.bot, ctx.guild, obj.id, typ, permission, ctx.author.id)
        await ctx.send(f"✅ Added `{permission}` to {obj.mention}", ephemeral=True)

    @permission.command(name="remove")
    async def perm_remove(self, ctx, target: str, permission: str):
        """Remove a permission - ,,permission remove @user/@role <perm>"""
        if permission not in AVAILABLE_FAKE_PERMISSIONS:
            return await ctx.send(f"❌ `{permission}` is not a valid permission.", ephemeral=True)
        
        obj, typ = await self.resolve(ctx, target)
        if not obj:
            return await ctx.send("❌ Target not found.", ephemeral=True)
        
        await PermissionSystem.remove_permission(self.bot, ctx.guild, obj.id, typ, permission)
        await ctx.send(f"✅ Removed `{permission}` from {obj.mention}", ephemeral=True)

    @permission.command(name="list")
    async def perm_list(self, ctx, target: str):
        """List permissions for a user or role - ,,permission list @user/@role"""
        obj, typ = await self.resolve(ctx, target)
        if not obj:
            return await ctx.send("❌ Target not found.", ephemeral=True)
        
        perms = await PermissionSystem.get_permissions(self.bot, ctx.guild, obj.id, typ)
        if not perms:
            return await ctx.send(f"📋 {obj.mention} has no permissions.", ephemeral=True)
        
        # Group permissions by category
        from systems.permissions import PERMISSION_CATEGORIES
        categorized = {cat: [] for cat in PERMISSION_CATEGORIES.keys()}
        categorized["Other"] = []
        
        for perm in perms:
            found = False
            for cat, cat_perms in PERMISSION_CATEGORIES.items():
                if perm in cat_perms:
                    categorized[cat].append(perm)
                    found = True
                    break
            if not found:
                categorized["Other"].append(perm)
        
        embed = discord.Embed(
            title=f"🍃 Permissions for {obj.name}",
            color=0x2d8a4e
        )
        
        for cat, perms_list in categorized.items():
            if perms_list:
                embed.add_field(
                    name=cat,
                    value=f"```\n" + "\n".join(perms_list) + "```",
                    inline=True
                )
        
        await ctx.send(embed=embed, ephemeral=True)

    @permission.command(name="check")
    async def perm_check(self, ctx, user: discord.Member, permission: str):
        """Check if user has a permission - ,,permission check @user <perm>"""
        if permission not in AVAILABLE_FAKE_PERMISSIONS:
            return await ctx.send(f"❌ `{permission}` is not a valid permission.", ephemeral=True)
        
        has_perm = await PermissionSystem.has_permission(self.bot, user, ctx.guild, permission)
        
        if has_perm:
            await ctx.send(f"✅ {user.mention} **has** `{permission}` permission.", ephemeral=True)
        else:
            await ctx.send(f"❌ {user.mention} **does NOT have** `{permission}` permission.", ephemeral=True)

    @permission.command(name="all")
    async def perm_all(self, ctx):
        """List all available permissions by category"""
        from systems.permissions import PERMISSION_CATEGORIES, PERMISSION_DESCRIPTIONS
        
        embed = discord.Embed(
            title="🍃 Available Permissions",
            description=f"Total: {len(AVAILABLE_FAKE_PERMISSIONS)} permissions",
            color=0x2d8a4e
        )
        
        for cat, perms in PERMISSION_CATEGORIES.items():
            perm_list = []
            for perm in perms:
                desc = PERMISSION_DESCRIPTIONS.get(perm, "")
                perm_list.append(f"`{perm}` - {desc}")
            if perm_list:
                embed.add_field(
                    name=f"📁 {cat}",
                    value="\n".join(perm_list[:8]),
                    inline=False
                )
                if len(perm_list) > 8:
                    embed.add_field(name="", value=f"... and {len(perm_list)-8} more", inline=False)
        
        await ctx.send(embed=embed, ephemeral=True)

    @permission.command(name="clear")
    async def perm_clear(self, ctx, target: str):
        """Clear all permissions from a user or role - ,,permission clear @user/@role"""
        obj, typ = await self.resolve(ctx, target)
        if not obj:
            return await ctx.send("❌ Target not found.", ephemeral=True)
        
        perms = await PermissionSystem.get_permissions(self.bot, ctx.guild, obj.id, typ)
        if not perms:
            return await ctx.send(f"📋 {obj.mention} has no permissions to clear.", ephemeral=True)
        
        for perm in perms:
            await PermissionSystem.remove_permission(self.bot, ctx.guild, obj.id, typ, perm)
        
        await ctx.send(f"✅ Cleared {len(perms)} permissions from {obj.mention}", ephemeral=True)

    @permission.command(name="info")
    async def perm_info(self, ctx, permission: str):
        """Show information about a specific permission"""
        if permission not in AVAILABLE_FAKE_PERMISSIONS:
            return await ctx.send(f"❌ `{permission}` is not a valid permission.", ephemeral=True)
        
        from systems.permissions import PERMISSION_DESCRIPTIONS, PERMISSION_CATEGORIES
        
        description = PERMISSION_DESCRIPTIONS.get(permission, "No description available")
        
        # Find which category this permission belongs to
        category = "Other"
        for cat, perms in PERMISSION_CATEGORIES.items():
            if permission in perms:
                category = cat
                break
        
        # Count how many users/roles have this permission
        users = await PermissionSystem.get_users_with_permission(self.bot, ctx.guild, permission)
        roles = await PermissionSystem.get_roles_with_permission(self.bot, ctx.guild, permission)
        
        embed = discord.Embed(
            title=f"🍃 Permission: {permission}",
            description=description,
            color=0x2d8a4e
        )
        embed.add_field(name="Category", value=category, inline=True)
        embed.add_field(name="Users with this permission", value=len(users), inline=True)
        embed.add_field(name="Roles with this permission", value=len(roles), inline=True)
        
        await ctx.send(embed=embed, ephemeral=True)

    @permission.command(name="users")
    async def perm_users(self, ctx, permission: str):
        """List all users with a specific permission"""
        if permission not in AVAILABLE_FAKE_PERMISSIONS:
            return await ctx.send(f"❌ `{permission}` is not a valid permission.", ephemeral=True)
        
        user_ids = await PermissionSystem.get_users_with_permission(self.bot, ctx.guild, permission)
        
        if not user_ids:
            return await ctx.send(f"No users have the `{permission}` permission.", ephemeral=True)
        
        users = []
        for uid in user_ids:
            user = ctx.guild.get_member(uid)
            if user:
                users.append(user.mention)
        
        embed = discord.Embed(
            title=f"🍃 Users with `{permission}`",
            description="\n".join(users[:25]) + ("\n..." if len(users) > 25 else ""),
            color=0x2d8a4e
        )
        embed.set_footer(text=f"Total: {len(users)} users")
        await ctx.send(embed=embed, ephemeral=True)

    @permission.command(name="roles")
    async def perm_roles(self, ctx, permission: str):
        """List all roles with a specific permission"""
        if permission not in AVAILABLE_FAKE_PERMISSIONS:
            return await ctx.send(f"❌ `{permission}` is not a valid permission.", ephemeral=True)
        
        role_ids = await PermissionSystem.get_roles_with_permission(self.bot, ctx.guild, permission)
        
        if not role_ids:
            return await ctx.send(f"No roles have the `{permission}` permission.", ephemeral=True)
        
        roles = []
        for rid in role_ids:
            role = ctx.guild.get_role(rid)
            if role:
                roles.append(role.mention)
        
        embed = discord.Embed(
            title=f"🍃 Roles with `{permission}`",
            description="\n".join(roles[:25]) + ("\n..." if len(roles) > 25 else ""),
            color=0x2d8a4e
        )
        embed.set_footer(text=f"Total: {len(roles)} roles")
        await ctx.send(embed=embed, ephemeral=True)

    async def resolve(self, ctx, target):
        """Resolve target as role or member"""
        # Try as role first
        try:
            return await commands.RoleConverter().convert(ctx, target), "role"
        except:
            pass
        
        # Try as member
        try:
            return await commands.MemberConverter().convert(ctx, target), "user"
        except:
            return None, None


async def setup(bot):
    await bot.add_cog(FakePermissions(bot))