import discord
from discord.ext import commands
from systems.database import Database
from systems.permissions import AVAILABLE_FAKE_PERMISSIONS, PermissionSystem
from config import Colors

class FakePermissions(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="fakeperm")
    @commands.has_permissions(administrator=True)
    async def fakeperm(self, ctx, action: str, target: str = None, permission: str = None):
        """Manage fake permissions. Actions: add, remove, list, check, permissions."""
        action = action.lower()

        # Show all available permissions
        if action == "permissions":
            embed = discord.Embed(title="Available Fake Permissions", color=Colors.PRIMARY)
            embed.description = "\n".join(f"`{p}`" for p in AVAILABLE_FAKE_PERMISSIONS)
            await ctx.send(embed=embed, ephemeral=True)
            return

        # List permissions for a user or role
        if action == "list":
            if not target:
                return await ctx.send("Usage: `,,fakeperm list @user` or `,,fakeperm list @role`", ephemeral=True)
            target_obj, target_type = await self.resolve_target(ctx, target)
            if not target_obj:
                return await ctx.send("Target not found.", ephemeral=True)
            perms = await PermissionSystem.get_permissions(self.bot, ctx.guild, target_obj.id, target_type)
            if not perms:
                return await ctx.send(f"{target_obj.mention} has no fake permissions.", ephemeral=True)
            embed = discord.Embed(title=f"Fake Permissions: {target_obj.name}", color=Colors.PRIMARY)
            embed.description = "\n".join(f"`{p}`" for p in perms)
            await ctx.send(embed=embed, ephemeral=True)
            return

        # Check if user has a specific permission
        if action == "check":
            if not target or not permission:
                return await ctx.send("Usage: `,,fakeperm check @user <permission>`", ephemeral=True)
            target_obj, _ = await self.resolve_target(ctx, target)
            if not target_obj:
                return await ctx.send("User not found.", ephemeral=True)
            has = await PermissionSystem.check_permission(self.bot, target_obj, ctx.guild, permission)
            await ctx.send(f"{target_obj.mention} {'has' if has else 'does not have'} `{permission}`.", ephemeral=True)
            return

        # Add / remove require both target and permission
        if action not in ("add", "remove"):
            return await ctx.send("Action must be: add, remove, list, check, permissions.", ephemeral=True)
        if not target or not permission:
            return await ctx.send(f"Usage: `,,fakeperm {action} @user/@role <permission>`", ephemeral=True)
        if permission not in AVAILABLE_FAKE_PERMISSIONS:
            return await ctx.send(f"`{permission}` is not a valid fake permission.", ephemeral=True)

        target_obj, target_type = await self.resolve_target(ctx, target)
        if not target_obj:
            return await ctx.send("Target not found.", ephemeral=True)

        if action == "add":
            await PermissionSystem.add_permission(self.bot, ctx.guild, target_obj.id, target_type, permission, ctx.author.id)
            await ctx.send(f"Granted `{permission}` to {target_obj.mention}.", ephemeral=True)
        else:
            await PermissionSystem.remove_permission(self.bot, ctx.guild, target_obj.id, target_type, permission)
            await ctx.send(f"Removed `{permission}` from {target_obj.mention}.", ephemeral=True)

    async def resolve_target(self, ctx, target_str):
        """Try to resolve target as role first, then member."""
        try:
            role = await commands.RoleConverter().convert(ctx, target_str)
            return role, "role"
        except:
            pass
        try:
            member = await commands.MemberConverter().convert(ctx, target_str)
            return member, "user"
        except:
            return None, None

async def setup(bot):
    await bot.add_cog(FakePermissions(bot))