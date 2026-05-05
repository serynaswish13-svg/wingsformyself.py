import discord
from discord.ext import commands
from systems.database import Database
from systems.permissions import AVAILABLE_FAKE_PERMISSIONS, PermissionSystem
from utils.embeds import EmbedBuilder
from utils.formatters import paginate_list
from config import Colors

class FakePermissions(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="fakeperm", description="Manage fake permissions")
    @commands.has_permissions(administrator=True)
    async def fakeperm(self, ctx: commands.Context, action: str, target: str, permission: str = None):
        """
        Manage fake permissions.
        Actions: add, remove, list, check, permissions
        Target: @user or @role
        """
        action = action.lower()
        
        if action == "permissions":
            # Show all available fake permissions
            pages = paginate_list(AVAILABLE_FAKE_PERMISSIONS, 15)
            
            for i, page in enumerate(pages, 1):
                embed = EmbedBuilder.info(
                    f"Available Fake Permissions ({i}/{len(pages)})",
                    "\n".join(f"`{p}`" for p in page)
                )
                await ctx.send(embed=embed, ephemeral=True)
            return

        if action == "list":
            # List fake permissions for a target
            target_obj = None
            target_type = None
            
            # Try to get as role
            try:
                target_obj = await commands.RoleConverter().convert(ctx, target)
                target_type = "role"
            except:
                pass
            
            # Try to get as member
            if not target_obj:
                try:
                    target_obj = await commands.MemberConverter().convert(ctx, target)
                    target_type = "user"
                except:
                    pass
            
            if not target_obj:
                await ctx.send(embed=EmbedBuilder.error("Not Found", "Couldn't find that user or role."), ephemeral=True)
                return
            
            perms = await PermissionSystem.get_permissions(self.bot, ctx.guild, target_obj.id, target_type)
            
            if not perms:
                await ctx.send(embed=EmbedBuilder.info("No Permissions", f"{target_obj.mention} has no fake permissions."), ephemeral=True)
                return
            
            embed = EmbedBuilder.info(
                f"Fake Permissions: {target_obj.name}",
                "\n".join(f"`{p}`" for p in perms)
            )
            await ctx.send(embed=embed, ephemeral=True)
            return

        if action == "check":
            # Check if target has specific permission
            if not permission:
                await ctx.send(embed=EmbedBuilder.error("Missing Permission", "Specify a permission to check."), ephemeral=True)
                return
            
            target_obj = None
            try:
                target_obj = await commands.MemberConverter().convert(ctx, target)
            except:
                await ctx.send(embed=EmbedBuilder.error("Not Found", "User not found."), ephemeral=True)
                return
            
            has_perm = await PermissionSystem.check_permission(self.bot, target_obj, ctx.guild, permission)
            
            if has_perm:
                await ctx.send(embed=EmbedBuilder.success("Has Permission", f"{target_obj.mention} has `{permission}`"), ephemeral=True)
            else:
                await ctx.send(embed=EmbedBuilder.error("No Permission", f"{target_obj.mention} does NOT have `{permission}`"), ephemeral=True)
            return

        # add or remove require permission parameter
        if not permission:
            await ctx.send(embed=EmbedBuilder.error("Missing Permission", f"Usage: `,,fakeperm {action} @user/@role permission`"), ephemeral=True)
            return

        if permission not in AVAILABLE_FAKE_PERMISSIONS:
            await ctx.send(embed=EmbedBuilder.error("Invalid Permission", f"`{permission}` is not valid. Use `,,fakeperm permissions` to see all."), ephemeral=True)
            return

        # Find target
        target_obj = None
        target_type = None
        
        try:
            target_obj = await commands.RoleConverter().convert(ctx, target)
            target_type = "role"
        except:
            pass
        
        if not target_obj:
            try:
                target_obj = await commands.MemberConverter().convert(ctx, target)
                target_type = "user"
            except:
                pass
        
        if not target_obj:
            await ctx.send(embed=EmbedBuilder.error("Not Found", "Couldn't find that user or role."), ephemeral=True)
            return

        if action == "add":
            await PermissionSystem.add_permission(self.bot, ctx.guild, target_obj.id, target_type, permission, ctx.author.id)
            await ctx.send(embed=EmbedBuilder.success("Permission Added", f"Granted `{permission}` to {target_obj.mention}"), ephemeral=True)
        
        elif action == "remove":
            await PermissionSystem.remove_permission(self.bot, ctx.guild, target_obj.id, target_type, permission)
            await ctx.send(embed=EmbedBuilder.success("Permission Removed", f"Removed `{permission}` from {target_obj.mention}"), ephemeral=True)
        
        else:
            await ctx.send(embed=EmbedBuilder.error("Invalid Action", "Use: add, remove, list, check, permissions"), ephemeral=True)

async def setup(bot):
    await bot.add_cog(FakePermissions(bot))