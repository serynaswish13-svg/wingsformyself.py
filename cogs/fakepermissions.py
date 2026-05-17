import discord
from discord.ext import commands
from systems.database import Database
from systems.permissions import (
    AVAILABLE_FAKE_PERMISSIONS, 
    PERMISSION_DESCRIPTIONS, 
    PERMISSION_CATEGORIES,
    PermissionSystem
)
from utils.checks import has_fake_permission, fake_permission, is_owner
from datetime import datetime
from typing import Optional, Tuple, Union
import asyncio

# Try to import Colors, fallback if not available
try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2d8a4e
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c


class FakePermissions(commands.Cog):
    """Fake permission system for advanced role management"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._resolve_cache = {}  # Cache for resolve lookups

    async def cog_load(self):
        """Called when cog is loaded"""
        print("✅ FakePermissions cog loaded")

    async def cog_unload(self):
        """Called when cog is unloaded"""
        self._resolve_cache.clear()

    @commands.group(name="permission", aliases=["fp", "fakeperm", "fperm"], invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def permission(self, ctx: commands.Context):
        """Fake permission system - ,,permission help for commands"""
        embed = discord.Embed(
            title="🔐 PERMISSION SYSTEM",
            description="```\n,,permission add @user/@role <perm>  - Add permission\n,,permission remove @user/@role <perm> - Remove permission\n,,permission list @user/@role       - List permissions\n,,permission check @user <perm>    - Check permission\n,,permission all                    - List all available\n,,permission clear @user/@role      - Clear all permissions\n,,permission info <perm>            - Show permission info\n,,permission users <perm>           - List users with permission\n,,permission roles <perm>           - List roles with permission\n```",
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        embed.add_field(
            name="📝 Example",
            value="```\n,,permission add @Moderator vc_lock\n,,permission add @User bypass_jail\n,,permission check @User bypass_jail\n```",
            inline=False
        )
        embed.set_footer(text="Fake permissions work alongside Discord permissions")
        await ctx.send(embed=embed, ephemeral=True)

    @permission.command(name="add")
    async def perm_add(self, ctx: commands.Context, target: str, permission: str):
        """Add a permission - ,,permission add @user/@role <perm>"""
        # Validate permission
        if permission not in AVAILABLE_FAKE_PERMISSIONS:
            # Suggest similar permissions
            suggestions = [p for p in AVAILABLE_FAKE_PERMISSIONS if permission in p][:3]
            suggestion_text = f"\n\n💡 Did you mean: {', '.join(f'`{s}`' for s in suggestions)}" if suggestions else ""
            return await ctx.send(f"❌ `{permission}` is not a valid permission.\nUse `,,permission all` to see all.{suggestion_text}", ephemeral=True)
        
        # Resolve target
        obj, typ = await self._resolve_target(ctx, target)
        if not obj:
            return await ctx.send("❌ Target not found. Please mention a valid user or role.", ephemeral=True)
        
        # Check if permission already exists
        existing = await PermissionSystem.get_permissions(self.bot, ctx.guild, obj.id, typ)
        if permission in existing:
            return await ctx.send(f"⚠️ {obj.mention} already has `{permission}`.", ephemeral=True)
        
        # Add permission
        success = await PermissionSystem.add_permission(
            self.bot, ctx.guild, obj.id, typ, permission, ctx.author.id
        )
        
        if success:
            embed = discord.Embed(
                title="✅ Permission Added",
                description=f"Added `{permission}` to {obj.mention}",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Description", value=PERMISSION_DESCRIPTIONS.get(permission, "No description"), inline=False)
            embed.set_footer(text=f"Granted by {ctx.author}")
            await ctx.send(embed=embed, ephemeral=True)
        else:
            await ctx.send(f"❌ Failed to add permission.", ephemeral=True)

    @permission.command(name="remove")
    async def perm_remove(self, ctx: commands.Context, target: str, permission: str):
        """Remove a permission - ,,permission remove @user/@role <perm>"""
        # Validate permission
        if permission not in AVAILABLE_FAKE_PERMISSIONS:
            return await ctx.send(f"❌ `{permission}` is not a valid permission.", ephemeral=True)
        
        # Resolve target
        obj, typ = await self._resolve_target(ctx, target)
        if not obj:
            return await ctx.send("❌ Target not found. Please mention a valid user or role.", ephemeral=True)
        
        # Check if permission exists
        existing = await PermissionSystem.get_permissions(self.bot, ctx.guild, obj.id, typ)
        if permission not in existing:
            return await ctx.send(f"⚠️ {obj.mention} does not have `{permission}`.", ephemeral=True)
        
        # Remove permission
        success = await PermissionSystem.remove_permission(self.bot, ctx.guild, obj.id, typ, permission)
        
        if success:
            embed = discord.Embed(
                title="✅ Permission Removed",
                description=f"Removed `{permission}` from {obj.mention}",
                color=Colors.WARNING,
                timestamp=datetime.utcnow()
            )
            embed.set_footer(text=f"Removed by {ctx.author}")
            await ctx.send(embed=embed, ephemeral=True)
        else:
            await ctx.send(f"❌ Failed to remove permission.", ephemeral=True)

    @permission.command(name="list")
    async def perm_list(self, ctx: commands.Context, target: str):
        """List permissions for a user or role - ,,permission list @user/@role"""
        # Resolve target
        obj, typ = await self._resolve_target(ctx, target)
        if not obj:
            return await ctx.send("❌ Target not found. Please mention a valid user or role.", ephemeral=True)
        
        # Get permissions with details
        perms_with_details = await PermissionSystem.get_permissions_with_details(
            self.bot, ctx.guild, obj.id, typ
        )
        
        if not perms_with_details:
            return await ctx.send(f"📋 {obj.mention} has no permissions.", ephemeral=True)
        
        # Group permissions by category
        categorized = {cat: [] for cat in PERMISSION_CATEGORIES.keys()}
        categorized["Other"] = []
        
        for perm_info in perms_with_details:
            perm = perm_info['permission']
            found = False
            for cat, cat_perms in PERMISSION_CATEGORIES.items():
                if perm in cat_perms:
                    categorized[cat].append(perm_info)
                    found = True
                    break
            if not found:
                categorized["Other"].append(perm_info)
        
        # Build embed
        embed = discord.Embed(
            title=f"🔐 Permissions for {obj.name}",
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        
        # Determine if target is user or role for display
        if typ == "user":
            embed.set_thumbnail(url=obj.display_avatar.url if hasattr(obj, 'display_avatar') else None)
        
        for cat, perms_list in categorized.items():
            if perms_list:
                # Clean category name (remove emojis for display)
                clean_cat = cat.split(' ', 1)[-1] if ' ' in cat else cat
                perm_text = "\n".join([f"• `{p['permission']}` - {p['description'][:40]}" for p in perms_list[:10]])
                if len(perms_list) > 10:
                    perm_text += f"\n... and {len(perms_list) - 10} more"
                embed.add_field(
                    name=f"📁 {clean_cat}",
                    value=perm_text,
                    inline=True
                )
        
        embed.set_footer(text=f"Total: {len(perms_with_details)} permissions")
        await ctx.send(embed=embed, ephemeral=True)

    @permission.command(name="check")
    async def perm_check(self, ctx: commands.Context, user: discord.Member, permission: str):
        """Check if user has a permission - ,,permission check @user <perm>"""
        # Validate permission
        if permission not in AVAILABLE_FAKE_PERMISSIONS:
            return await ctx.send(f"❌ `{permission}` is not a valid permission.", ephemeral=True)
        
        # Check permission
        has_perm = await has_fake_permission(self.bot, user, ctx.guild, permission)
        
        embed = discord.Embed(
            title="🔍 Permission Check",
            color=Colors.SUCCESS if has_perm else Colors.ERROR,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="User", value=user.mention, inline=True)
        embed.add_field(name="Permission", value=f"`{permission}`", inline=True)
        embed.add_field(name="Result", value="✅ **HAS** permission" if has_perm else "❌ **DOES NOT HAVE** permission", inline=False)
        embed.add_field(name="Description", value=PERMISSION_DESCRIPTIONS.get(permission, "No description"), inline=False)
        embed.set_footer(text=f"Checked by {ctx.author}")
        
        await ctx.send(embed=embed, ephemeral=True)

    @permission.command(name="all")
    async def perm_all(self, ctx: commands.Context, category: str = None):
        """List all available permissions by category - ,,permission all [category]"""
        embed = discord.Embed(
            title="📋 Available Permissions",
            description=f"Total: **{len(AVAILABLE_FAKE_PERMISSIONS)}** permissions",
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        
        if category:
            # Show specific category
            category_lower = category.lower()
            for cat, perms in PERMISSION_CATEGORIES.items():
                clean_cat = cat.split(' ', 1)[-1].lower() if ' ' in cat else cat.lower()
                if category_lower in clean_cat:
                    perm_list = []
                    for perm in perms:
                        desc = PERMISSION_DESCRIPTIONS.get(perm, "")
                        perm_list.append(f"`{perm}` - {desc}")
                    embed.add_field(
                        name=f"📁 {cat}",
                        value="\n".join(perm_list) if perm_list else "No permissions",
                        inline=False
                    )
                    break
            else:
                return await ctx.send(f"❌ Category `{category}` not found.", ephemeral=True)
        else:
            # Show all categories (condensed)
            for cat, perms in PERMISSION_CATEGORIES.items():
                perm_list = []
                for perm in perms[:5]:  # Show first 5 per category
                    perm_list.append(f"`{perm}`")
                value = " ".join(perm_list)
                if len(perms) > 5:
                    value += f"\n*... and {len(perms) - 5} more*"
                embed.add_field(
                    name=f"📁 {cat}",
                    value=value,
                    inline=True
                )
        
        embed.set_footer(text="Use ,,permission info <perm> for details")
        await ctx.send(embed=embed, ephemeral=True)

    @permission.command(name="clear")
    async def perm_clear(self, ctx: commands.Context, target: str):
        """Clear all permissions from a user or role - ,,permission clear @user/@role"""
        # Resolve target
        obj, typ = await self._resolve_target(ctx, target)
        if not obj:
            return await ctx.send("❌ Target not found. Please mention a valid user or role.", ephemeral=True)
        
        # Get current permissions count
        perms = await PermissionSystem.get_permissions(self.bot, ctx.guild, obj.id, typ)
        
        if not perms:
            return await ctx.send(f"📋 {obj.mention} has no permissions to clear.", ephemeral=True)
        
        # Confirm with user
        confirm_msg = await ctx.send(
            f"⚠️ Are you sure you want to clear **{len(perms)}** permissions from {obj.mention}?\n"
            f"Reply with `yes` within 15 seconds to confirm.",
            ephemeral=True
        )
        
        def check(m):
            return m.author == ctx.author and m.content.lower() == 'yes' and m.channel == ctx.channel
        
        try:
            await self.bot.wait_for('message', timeout=15.0, check=check)
        except asyncio.TimeoutError:
            await ctx.send("❌ Permission clear cancelled.", ephemeral=True)
            return
        
        # Clear permissions
        count = await PermissionSystem.clear_permissions(self.bot, ctx.guild, obj.id, typ)
        
        embed = discord.Embed(
            title="🗑️ Permissions Cleared",
            description=f"Cleared **{count}** permissions from {obj.mention}",
            color=Colors.WARNING,
            timestamp=datetime.utcnow()
        )
        embed.set_footer(text=f"Cleared by {ctx.author}")
        await ctx.send(embed=embed, ephemeral=True)

    @permission.command(name="info")
    async def perm_info(self, ctx: commands.Context, permission: str):
        """Show information about a specific permission"""
        # Validate permission
        if permission not in AVAILABLE_FAKE_PERMISSIONS:
            suggestions = [p for p in AVAILABLE_FAKE_PERMISSIONS if permission in p][:3]
            suggestion_text = f"\n\n💡 Did you mean: {', '.join(f'`{s}`' for s in suggestions)}" if suggestions else ""
            return await ctx.send(f"❌ `{permission}` is not a valid permission.{suggestion_text}", ephemeral=True)
        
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
        
        # Get native permission mapping
        from utils.checks import get_native_permission
        native_perm = get_native_permission(permission)
        
        embed = discord.Embed(
            title=f"🔐 Permission: {permission}",
            description=description,
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="📁 Category", value=category, inline=True)
        embed.add_field(name="👥 Users", value=f"```{len(users)}```", inline=True)
        embed.add_field(name="🎭 Roles", value=f"```{len(roles)}```", inline=True)
        
        if native_perm:
            embed.add_field(name="🔗 Native Fallback", value=f"`{native_perm}`", inline=True)
        
        embed.set_footer(text="Fake permissions can be granted to users and roles")
        
        await ctx.send(embed=embed, ephemeral=True)

    @permission.command(name="users")
    async def perm_users(self, ctx: commands.Context, permission: str):
        """List all users with a specific permission"""
        # Validate permission
        if permission not in AVAILABLE_FAKE_PERMISSIONS:
            return await ctx.send(f"❌ `{permission}` is not a valid permission.", ephemeral=True)
        
        user_ids = await PermissionSystem.get_users_with_permission(self.bot, ctx.guild, permission)
        
        if not user_ids:
            return await ctx.send(f"📋 No users have the `{permission}` permission.", ephemeral=True)
        
        users = []
        for uid in user_ids:
            user = ctx.guild.get_member(uid)
            if user:
                users.append(f"{user.mention} (`{user.id}`)")
        
        embed = discord.Embed(
            title=f"👥 Users with `{permission}`",
            description="\n".join(users[:25]),
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        
        if len(users) > 25:
            embed.set_footer(text=f"Showing 25 of {len(users)} users")
        else:
            embed.set_footer(text=f"Total: {len(users)} users")
        
        await ctx.send(embed=embed, ephemeral=True)

    @permission.command(name="roles")
    async def perm_roles(self, ctx: commands.Context, permission: str):
        """List all roles with a specific permission"""
        # Validate permission
        if permission not in AVAILABLE_FAKE_PERMISSIONS:
            return await ctx.send(f"❌ `{permission}` is not a valid permission.", ephemeral=True)
        
        role_ids = await PermissionSystem.get_roles_with_permission(self.bot, ctx.guild, permission)
        
        if not role_ids:
            return await ctx.send(f"📋 No roles have the `{permission}` permission.", ephemeral=True)
        
        roles = []
        for rid in role_ids:
            role = ctx.guild.get_role(rid)
            if role:
                roles.append(f"{role.mention} (`{role.name}`)")
        
        embed = discord.Embed(
            title=f"🎭 Roles with `{permission}`",
            description="\n".join(roles[:25]),
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        
        if len(roles) > 25:
            embed.set_footer(text=f"Showing 25 of {len(roles)} roles")
        else:
            embed.set_footer(text=f"Total: {len(roles)} roles")
        
        await ctx.send(embed=embed, ephemeral=True)

    @permission.command(name="stats")
    @commands.has_permissions(administrator=True)
    async def perm_stats(self, ctx: commands.Context):
        """Show permission system statistics"""
        stats = await PermissionSystem.get_permission_stats(self.bot, ctx.guild)
        
        embed = discord.Embed(
            title="📊 Permission System Stats",
            color=Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Total Permissions Granted", value=f"```{stats['total']}```", inline=True)
        embed.add_field(name="Users with Permissions", value=f"```{stats['users_with_perms']}```", inline=True)
        embed.add_field(name="Roles with Permissions", value=f"```{stats['roles_with_perms']}```", inline=True)
        
        if stats['top_permissions']:
            top_text = "\n".join([f"• `{p['name']}` - {p['count']} grants" for p in stats['top_permissions']])
            embed.add_field(name="Top Permissions", value=top_text, inline=False)
        
        embed.set_footer(text=f"Guild: {ctx.guild.name}")
        await ctx.send(embed=embed, ephemeral=True)

    @permission.command(name="export")
    @commands.has_permissions(administrator=True)
    async def perm_export(self, ctx: commands.Context):
        """Export all permissions for this guild"""
        await ctx.defer(ephemeral=True)
        
        export_data = await PermissionSystem.export_permissions(self.bot, ctx.guild)
        
        # Create JSON file
        import json
        json_str = json.dumps(export_data, indent=2, default=str)
        
        # Send as file
        import io
        file = discord.File(
            io.BytesIO(json_str.encode()),
            filename=f"permissions_export_{ctx.guild.id}.json"
        )
        
        embed = discord.Embed(
            title="📦 Permission Export",
            description=f"Exported **{len(export_data['permissions'])}** permissions",
            color=Colors.SUCCESS,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Guild", value=ctx.guild.name, inline=True)
        embed.add_field(name="Export Time", value=export_data['exported_at'], inline=True)
        
        await ctx.send(embed=embed, file=file, ephemeral=True)

    @permission.command(name="import")
    @commands.has_permissions(administrator=True)
    async def perm_import(self, ctx: commands.Context):
        """Import permissions from a JSON file - attach a file with the command"""
        if not ctx.message.attachments:
            return await ctx.send("❌ Please attach a JSON export file with this command.", ephemeral=True)
        
        await ctx.defer(ephemeral=True)
        
        attachment = ctx.message.attachments[0]
        if not attachment.filename.endswith('.json'):
            return await ctx.send("❌ Please attach a JSON file.", ephemeral=True)
        
        try:
            import json
            content = await attachment.read()
            data = json.loads(content)
            
            count = await PermissionSystem.import_permissions(self.bot, ctx.guild, data)
            
            embed = discord.Embed(
                title="📥 Permission Import",
                description=f"Imported **{count}** permissions",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)
            
        except json.JSONDecodeError:
            await ctx.send("❌ Invalid JSON file.", ephemeral=True)
        except Exception as e:
            await ctx.send(f"❌ Import failed: {e}", ephemeral=True)

    async def _resolve_target(self, ctx: commands.Context, target: str) -> Tuple[Optional[Union[discord.Member, discord.Role]], Optional[str]]:
        """Resolve target as role or member with caching"""
        cache_key = f"{ctx.guild.id}:{target}"
        
        # Check cache
        if cache_key in self._resolve_cache:
            return self._resolve_cache[cache_key]
        
        # Try as role first
        try:
            role = await commands.RoleConverter().convert(ctx, target)
            result = (role, "role")
            self._resolve_cache[cache_key] = result
            return result
        except commands.BadArgument:
            pass
        
        # Try as member
        try:
            member = await commands.MemberConverter().convert(ctx, target)
            result = (member, "user")
            self._resolve_cache[cache_key] = result
            return result
        except commands.BadArgument:
            pass
        
        return (None, None)


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    await bot.add_cog(FakePermissions(bot))
    print("✅ FakePermissions cog loaded")