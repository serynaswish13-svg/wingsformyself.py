import discord
from discord.ext import commands
from systems.database import Database
from systems.permissions import AVAILABLE_FAKE_PERMISSIONS, PermissionSystem
from config import Colors

class FakePermissions(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="fp", aliases=["fakeperm", "fperm"])
    @commands.has_permissions(administrator=True)
    async def fp(self, ctx, action: str = None, target: str = None, permission: str = None):
        """Manage fake permissions. Actions: add, remove, list, check, perms, clear."""
        if not action:
            embed = discord.Embed(
                title="🍃 Fake Permissions",
                description="```\n,,fp add @user/@role <perm>\n,,fp remove @user/@role <perm>\n,,fp list @user/@role\n,,fp check @user <perm>\n,,fp perms\n,,fp clear @user/@role\n```",
                color=0x2d8a4e
            )
            embed.add_field(
                name="Available Permissions",
                value=f"```\n{', '.join(AVAILABLE_FAKE_PERMISSIONS[:10])}\n... and {len(AVAILABLE_FAKE_PERMISSIONS)-10} more\n```",
                inline=False
            )
            await ctx.send(embed=embed, ephemeral=True)
            return
        
        a = action.lower()

        # ========== LIST ALL AVAILABLE PERMISSIONS ==========
        if a == "perms":
            chunks = [AVAILABLE_FAKE_PERMISSIONS[i:i+15] for i in range(0, len(AVAILABLE_FAKE_PERMISSIONS), 15)]
            embed = discord.Embed(
                title="🍃 Fake Permissions",
                description=f"```\nTotal: {len(AVAILABLE_FAKE_PERMISSIONS)}\n```",
                color=0x2d8a4e
            )
            for i, chunk in enumerate(chunks, 1):
                embed.add_field(
                    name=f"Page {i}",
                    value=f"```\n" + "\n".join(chunk) + "```",
                    inline=True
                )
            await ctx.send(embed=embed, ephemeral=True)
            return

        # ========== LIST PERMS FOR USER/ROLE ==========
        if a == "list":
            if not target:
                return await ctx.send("```\nUsage: ,,fp list @user or ,,fp list @role\n```", ephemeral=True)
            
            obj, typ = await self.resolve(ctx, target)
            if not obj:
                return await ctx.send("```\nTarget not found.\n```", ephemeral=True)
            
            perms = await PermissionSystem.get_permissions(self.bot, ctx.guild, obj.id, typ)
            if not perms:
                return await ctx.send(f"```\n{obj.name} has no fake permissions.\n```", ephemeral=True)
            
            embed = discord.Embed(
                title=f"🍃 Fake Permissions for {obj.name}",
                description=f"```\n" + "\n".join(perms) + "```",
                color=0x2d8a4e
            )
            await ctx.send(embed=embed, ephemeral=True)
            return

        # ========== CHECK IF USER HAS PERMISSION ==========
        if a == "check":
            if not target or not permission:
                return await ctx.send("```\nUsage: ,,fp check @user <permission>\n```", ephemeral=True)
            
            obj, _ = await self.resolve(ctx, target)
            if not obj:
                return await ctx.send("```\nUser not found.\n```", ephemeral=True)
            
            if permission not in AVAILABLE_FAKE_PERMISSIONS:
                return await ctx.send(f"```\n'{permission}' is not a valid fake permission.\n```", ephemeral=True)
            
            has_perm = await PermissionSystem.check_permission(self.bot, obj, ctx.guild, permission)
            
            if has_perm:
                await ctx.send(f"```\n{obj.name} has '{permission}' permission.\n```", ephemeral=True)
            else:
                await ctx.send(f"```\n{obj.name} does NOT have '{permission}' permission.\n```", ephemeral=True)
            return

        # ========== ADD PERMISSION ==========
        if a == "add":
            if not target or not permission:
                return await ctx.send(f"```\nUsage: ,,fp add @user/@role <permission>\n```", ephemeral=True)
            
            if permission not in AVAILABLE_FAKE_PERMISSIONS:
                return await ctx.send(f"```\n'{permission}' is not a valid fake permission.\n```", ephemeral=True)
            
            obj, typ = await self.resolve(ctx, target)
            if not obj:
                return await ctx.send("```\nTarget not found.\n```", ephemeral=True)
            
            await PermissionSystem.add_permission(self.bot, ctx.guild, obj.id, typ, permission, ctx.author.id)
            await ctx.send(f"🍃 Added `{permission}` to {obj.mention}", ephemeral=True)
            return

        # ========== REMOVE PERMISSION ==========
        if a == "remove":
            if not target or not permission:
                return await ctx.send(f"```\nUsage: ,,fp remove @user/@role <permission>\n```", ephemeral=True)
            
            if permission not in AVAILABLE_FAKE_PERMISSIONS:
                return await ctx.send(f"```\n'{permission}' is not a valid fake permission.\n```", ephemeral=True)
            
            obj, typ = await self.resolve(ctx, target)
            if not obj:
                return await ctx.send("```\nTarget not found.\n```", ephemeral=True)
            
            await PermissionSystem.remove_permission(self.bot, ctx.guild, obj.id, typ, permission)
            await ctx.send(f"Removed `{permission}` from {obj.mention}", ephemeral=True)
            return

        # ========== CLEAR ALL PERMISSIONS FOR USER/ROLE ==========
        if a == "clear":
            if not target:
                return await ctx.send("```\nUsage: ,,fp clear @user or ,,fp clear @role\n```", ephemeral=True)
            
            obj, typ = await self.resolve(ctx, target)
            if not obj:
                return await ctx.send("```\nTarget not found.\n```", ephemeral=True)
            
            perms = await PermissionSystem.get_permissions(self.bot, ctx.guild, obj.id, typ)
            if not perms:
                return await ctx.send(f"```\n{obj.name} has no fake permissions to clear.\n```", ephemeral=True)
            
            for perm in perms:
                await PermissionSystem.remove_permission(self.bot, ctx.guild, obj.id, typ, perm)
            
            await ctx.send(f"Cleared all fake permissions from {obj.mention} ({len(perms)} removed)", ephemeral=True)
            return

        # ========== HELP ==========
        embed = discord.Embed(
            title="🍃 Fake Permissions",
            description="```\n,,fp add @user/@role <perm>  - Add permission\n,,fp remove @user/@role <perm> - Remove permission\n,,fp list @user/@role       - List permissions\n,,fp check @user <perm>     - Check permission\n,,fp perms                  - List all available\n,,fp clear @user/@role      - Clear all permissions\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    async def resolve(self, ctx, target):
        """Resolve target as role or member"""
        try:
            return await commands.RoleConverter().convert(ctx, target), "role"
        except:
            pass
        
        try:
            return await commands.MemberConverter().convert(ctx, target), "user"
        except:
            return None, None


async def setup(bot):
    await bot.add_cog(FakePermissions(bot))