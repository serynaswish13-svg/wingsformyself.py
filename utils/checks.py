import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder

async def is_owner(ctx_or_user, bot=None):
    """Check if user is bot owner. Works with both ctx and user+bot."""
    if bot is None:
        ctx = ctx_or_user
        user = ctx.author
        bot = ctx.bot
    else:
        user = ctx_or_user
    
    if user.id == bot.owner_id:
        return True
    
    app_info = await bot.application_info()
    if user.id == app_info.owner.id:
        return True
    
    if bot.owner_ids and user.id in bot.owner_ids:
        return True
    
    return False

async def has_fake_permission(bot, user, guild, permission):
    """Check if user has a fake permission."""
    db = Database()
    user_perms = await db.fetch(
        "SELECT 1 FROM fake_permissions WHERE guild_id = ? AND target_id = ? AND target_type = 'user' AND permission_name = ?",
        (guild.id, user.id, permission)
    )
    if user_perms:
        return True
    
    for role in user.roles:
        role_perms = await db.fetch(
            "SELECT 1 FROM fake_permissions WHERE guild_id = ? AND target_id = ? AND target_type = 'role' AND permission_name = ?",
            (guild.id, role.id, permission)
        )
        if role_perms:
            return True
    
    return False

def mod_command():
    """Check for moderation commands - hierarchy + permissions."""
    async def predicate(ctx):
        if await is_owner(ctx):
            return True
        if ctx.author.id == ctx.guild.owner_id:
            return True
        if await has_fake_permission(ctx.bot, ctx.author, ctx.guild, "override_hierarchy"):
            return True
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