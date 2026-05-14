from discord.ext import commands
from systems.database import Database
from systems.permissions import PermissionSystem, has_fake_permission as check_fake_perm

async def is_owner(ctx_or_user, bot=None):
    """Check if a user is the bot owner"""
    if bot is None:
        ctx = ctx_or_user
        user = ctx.author
        bot = ctx.bot
    else:
        user = ctx_or_user
    
    if bot.owner_id and user.id == bot.owner_id:
        return True
    if bot.owner_ids and user.id in bot.owner_ids:
        return True
    
    try:
        app = await bot.application_info()
        if user.id == app.owner.id:
            return True
    except:
        pass
    
    return False

async def has_fake_permission(bot, user, guild, permission):
    """
    Check if a user has a fake permission (direct or via role)
    Uses the PermissionSystem from systems/permissions.py
    """
    return await PermissionSystem.has_permission(bot, user, guild, permission)

def fake_permission(permission_name, native_permission=None):
    """
    Decorator that checks fake permission first, then native Discord permission.
    
    Usage:
        @fake_permission('vc_lock', 'manage_channels')
        async def vc_lock(self, ctx):
            ...
    
    Args:
        permission_name: The fake permission name (from AVAILABLE_FAKE_PERMISSIONS)
        native_permission: Optional Discord permission to fall back to
    """
    async def predicate(ctx):
        # Bot owners always have permission
        if await is_owner(ctx):
            return True
        
        # Check fake permission first
        if await has_fake_permission(ctx.bot, ctx.author, ctx.guild, permission_name):
            return True
        
        # Fall back to native Discord permission
        if native_permission and getattr(ctx.author.guild_permissions, native_permission, False):
            return True
        
        # No permission - raise error
        raise commands.MissingPermissions([permission_name])
    
    return commands.check(predicate)

def has_any_permission(*permissions, native_permission=None):
    """
    Check if user has ANY of the listed fake permissions.
    
    Usage:
        @has_any_permission('vc_admin', 'vc_lock', native_permission='manage_channels')
        async def vc_command(self, ctx):
            ...
    """
    async def predicate(ctx):
        if await is_owner(ctx):
            return True
        
        for perm in permissions:
            if await has_fake_permission(ctx.bot, ctx.author, ctx.guild, perm):
                return True
        
        if native_permission and getattr(ctx.author.guild_permissions, native_permission, False):
            return True
        
        raise commands.MissingPermissions(list(permissions))
    
    return commands.check(predicate)

# ========== PERMISSION MAPPING FOR QUICK REFERENCE ==========
PERMISSION_MAP = {
    # Moderation
    'ban': 'ban_members',
    'kick': 'kick_members',
    'timeout': 'moderate_members',
    'warn': 'manage_messages',
    'purge': 'manage_messages',
    'lock': 'manage_channels',
    'unlock': 'manage_channels',
    'slowmode': 'manage_channels',
    
    # Jail
    'jail': 'manage_roles',
    'unjail': 'manage_roles',
    'jailtoggle': 'administrator',
    
    # Mutes
    'rmute': 'manage_roles',
    'unrmute': 'manage_roles',
    'imute': 'manage_roles',
    'unimute': 'manage_roles',
    
    # Channel mutes
    'cmute': 'manage_channels',
    'cunmute': 'manage_channels',
    
    # Voice (using your permission names)
    'vc_lock': 'manage_channels',
    'vc_naming': 'manage_channels',
    'vc_limit': 'manage_channels',
    'vc_kick': 'move_members',
    'vc_mute': 'mute_members',
    'vc_deafen': 'deafen_members',
    'vc_move': 'move_members',
    'vc_admin': 'administrator',
    'vc_create': 'manage_channels',
    
    # Giveaway (your permission names)
    'create_giveaway': 'administrator',
    'manage_giveaway': 'administrator',
    'end_giveaway': 'administrator',
    'reroll_giveaway': 'administrator',
    
    # Management
    'manage_forms': 'administrator',
    'manage_autoresponders': 'manage_messages',
    'manage_stickies': 'manage_messages',
    'admin_webhooks': 'manage_webhooks',
    'manage_vanity': 'administrator',
    'manage_scheduled': 'administrator',
    
    # Tools
    'view_modlogs': 'view_audit_log',
    'purge_access': 'manage_messages',
    
    # Nickname
    'nickname_bypass': 'manage_nicknames',
    
    # Anti-nuke
    'bypass_antinuke': 'administrator',
    
    # Immunities
    'bypass_jail': None,
    'immune_warn': None,
    'immune_ban': None,
    'immune_mute': None,
    'immune_kick': None,
    'override_hierarchy': None,
}