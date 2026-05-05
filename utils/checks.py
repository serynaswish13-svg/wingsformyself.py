import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder

# Cached owner check
_owner_id = None

async def is_owner(ctx):
    global _owner_id
    if _owner_id is None:
        if ctx.bot.owner_id:
            _owner_id = ctx.bot.owner_id
        elif ctx.bot.owner_ids:
            _owner_id = list(ctx.bot.owner_ids)[0]
        else:
            app_info = await ctx.bot.application_info()
            _owner_id = app_info.owner.id
    return ctx.author.id == _owner_id

async def has_fake_permission(bot, user, guild, permission):
    """Check if user has a fake permission."""
    db = Database()
    # Check direct user permissions
    user_perms = await db.fetch(
        "SELECT 1 FROM fake_permissions WHERE guild_id = ? AND target_id = ? AND target_type = 'user' AND permission_name = ?",
        (guild.id, user.id, permission)
    )
    if user_perms:
        await db.close()
        return True
    
    # Check role permissions
    for role in user.roles:
        role_perms = await db.fetch(
            "SELECT 1 FROM fake_permissions WHERE guild_id = ? AND target_id = ? AND target_type = 'role' AND permission_name = ?",
            (guild.id, role.id, permission)
        )
        if role_perms:
            await db.close()
            return True
    
    await db.close()
    return False

def mod_command():
    """Check for moderation commands - hierarchy + permissions."""
    async def predicate(ctx):
        # Bot owner bypasses everything
        if await is_owner(ctx):
            return True
        
        # Guild owner bypasses everything
        if ctx.author.id == ctx.guild.owner_id:
            return True
        
        # Check if user has override_hierarchy fake perm
        if await has_fake_permission(ctx.bot, ctx.author, ctx.guild, "override_hierarchy"):
            return True
        
        # Check Discord permissions
        if not ctx.author.guild_permissions.manage_messages:
            raise commands.MissingPermissions(["manage_messages"])
        
        return True
    
    return commands.check(predicate)

def admin_command():
    """Check for admin-level commands."""
    async def predicate(ctx):
        if await is_owner(ctx):
            return True
        if ctx.author.id == ctx.guild.owner_id:
            return True
        if not ctx.author.guild_permissions.administrator:
            raise commands.MissingPermissions(["administrator"])
        return True
    return commands.check(predicate)