import discord
from discord.ext import commands
from systems.database import Database
from systems.permissions import AVAILABLE_FAKE_PERMISSIONS, PermissionSystem
from config import Colors

class FakePermissions(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="fp", aliases=["fakeperm"])
    @commands.has_permissions(administrator=True)
    async def fp(self, ctx, action: str = None, target: str = None, permission: str = None):
        """Manage fake permissions. Actions: add, remove, list, check, perms."""
        if not action:
            return await ctx.send("🍃 `,,fp add|remove|list|check|perms`", ephemeral=True)
        a = action.lower()

        if a == "perms":
            embed = discord.Embed(title="🍃 Fake Permissions", color=Colors.PRIMARY)
            embed.description = "\n".join(f"`{p}`" for p in AVAILABLE_FAKE_PERMISSIONS)
            return await ctx.send(embed=embed, ephemeral=True)

        if a == "list":
            if not target:
                return await ctx.send("`,,fp list @user` or `,,fp list @role`", ephemeral=True)
            obj, typ = await self.resolve(ctx, target)
            if not obj: return await ctx.send("Not found.", ephemeral=True)
            perms = await PermissionSystem.get_permissions(self.bot, ctx.guild, obj.id, typ)
            if not perms: return await ctx.send(f"{obj.mention} has no fake perms.", ephemeral=True)
            embed = discord.Embed(title=f"🍃 {obj.name}", color=Colors.PRIMARY, description="\n".join(f"`{p}`" for p in perms))
            return await ctx.send(embed=embed, ephemeral=True)

        if a == "check":
            if not target or not permission:
                return await ctx.send("`,,fp check @user <perm>`", ephemeral=True)
            obj, _ = await self.resolve(ctx, target)
            if not obj: return await ctx.send("User not found.", ephemeral=True)
            has = await PermissionSystem.check_permission(self.bot, obj, ctx.guild, permission)
            return await ctx.send(f"{obj.mention} {'has' if has else 'does not have'} `{permission}`.", ephemeral=True)

        if a in ("add", "remove"):
            if not target or not permission:
                return await ctx.send(f"`,,fp {a} @user/@role <perm>`", ephemeral=True)
            if permission not in AVAILABLE_FAKE_PERMISSIONS:
                return await ctx.send(f"`{permission}` is invalid.", ephemeral=True)
            obj, typ = await self.resolve(ctx, target)
            if not obj: return await ctx.send("Target not found.", ephemeral=True)
            if a == "add":
                await PermissionSystem.add_permission(self.bot, ctx.guild, obj.id, typ, permission, ctx.author.id)
                return await ctx.send(f"🍃 Gave `{permission}` to {obj.mention}.", ephemeral=True)
            else:
                await PermissionSystem.remove_permission(self.bot, ctx.guild, obj.id, typ, permission)
                return await ctx.send(f"Removed `{permission}` from {obj.mention}.", ephemeral=True)

        return await ctx.send("Action: add, remove, list, check, perms.", ephemeral=True)

    async def resolve(self, ctx, target):
        try: return await commands.RoleConverter().convert(ctx, target), "role"
        except: pass
        try: return await commands.MemberConverter().convert(ctx, target), "user"
        except: return None, None

async def setup(bot):
    await bot.add_cog(FakePermissions(bot))