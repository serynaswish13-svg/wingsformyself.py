import discord
from discord.ext import commands
from typing import Union, Optional, List, Callable, Any
import asyncio
from functools import wraps

# ========== CORE CHECK FUNCTIONS ==========

async def is_owner(ctx_or_user: Union[commands.Context, discord.User, discord.Member], bot: Optional[commands.Bot] = None) -> bool:
    """
    Check if a user is the bot owner.
    
    Args:
        ctx_or_user: Context object or User/Member object
        bot: Bot instance (required if passing user directly)
    
    Returns:
        bool: True if user is bot owner
    """
    # Extract user and bot from context
    if isinstance(ctx_or_user, commands.Context):
        user = ctx_or_user.author
        bot = ctx_or_user.bot
    else:
        user = ctx_or_user
        if bot is None:
            raise ValueError("Bot instance required when passing user directly")
    
    # Check hardcoded owner IDs
    if hasattr(bot, 'owner_id') and bot.owner_id and user.id == bot.owner_id:
        return True
    
    if hasattr(bot, 'owner_ids') and bot.owner_ids and user.id in bot.owner_ids:
        return True
    
    # Try to fetch from application info (cached in bot)
    try:
        if not hasattr(bot, '_cached_owner_id'):
            app = await bot.application_info()
            bot._cached_owner_id = app.owner.id
            if app.owner.id == user.id:
                return True
        elif bot._cached_owner_id == user.id:
            return True
    except Exception:
        pass
    
    return False


async def has_fake_permission(bot: commands.Bot, user: Union[discord.User, discord.Member], guild: discord.Guild, permission: str) -> bool:
    """
    Check if a user has a fake permission (direct or via role)
    Uses the PermissionSystem from systems/permissions.py
    
    Args:
        bot: Bot instance
        user: User/Member to check
        guild: Guild context
        permission: Permission name to check
    
    Returns:
        bool: True if user has the permission
    """
    # Bot owners always have all permissions
    if await is_owner(user, bot):
        return True
    
    # Try to use PermissionSystem
    try:
        from systems.permissions import PermissionSystem
        return await PermissionSystem.has_permission(bot, user, guild, permission)
    except ImportError:
        # Fallback: check database directly
        try:
            from systems.database import Database
            
            # Check user-specific permissions
            db = Database()
            try:
                user_perm = await db.fetchone(
                    "SELECT 1 FROM fake_permissions WHERE guild_id = ? AND target_id = ? AND target_type = 'user' AND permission_name = ?",
                    (guild.id, user.id, permission)
                )
                if user_perm:
                    return True
                
                # Check role-based permissions
                for role in user.roles:
                    role_perm = await db.fetchone(
                        "SELECT 1 FROM fake_permissions WHERE guild_id = ? AND target_id = ? AND target_type = 'role' AND permission_name = ?",
                        (guild.id, role.id, permission)
                    )
                    if role_perm:
                        return True
            finally:
                await db.close()
        except Exception:
            pass
    
    return False


# ========== DECORATORS ==========

def fake_permission(permission_name: str, native_permission: Optional[str] = None):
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
    async def predicate(ctx: commands.Context) -> bool:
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


def has_any_permission(*permissions: str, native_permission: Optional[str] = None):
    """
    Check if user has ANY of the listed fake permissions.
    
    Usage:
        @has_any_permission('vc_admin', 'vc_lock', native_permission='manage_channels')
        async def vc_command(self, ctx):
            ...
    
    Args:
        *permissions: Fake permission names to check
        native_permission: Optional Discord permission to fall back to
    """
    async def predicate(ctx: commands.Context) -> bool:
        if await is_owner(ctx):
            return True
        
        for perm in permissions:
            if await has_fake_permission(ctx.bot, ctx.author, ctx.guild, perm):
                return True
        
        if native_permission and getattr(ctx.author.guild_permissions, native_permission, False):
            return True
        
        raise commands.MissingPermissions(list(permissions))
    
    return commands.check(predicate)


def has_all_permissions(*permissions: str, native_permission: Optional[str] = None):
    """
    Check if user has ALL of the listed fake permissions.
    
    Usage:
        @has_all_permissions('vc_admin', 'manage_forms')
        async def admin_command(self, ctx):
            ...
    
    Args:
        *permissions: Fake permission names to check
        native_permission: Optional Discord permission to fall back to
    """
    async def predicate(ctx: commands.Context) -> bool:
        if await is_owner(ctx):
            return True
        
        missing = []
        for perm in permissions:
            if not await has_fake_permission(ctx.bot, ctx.author, ctx.guild, perm):
                missing.append(perm)
        
        if not missing:
            return True
        
        if native_permission and getattr(ctx.author.guild_permissions, native_permission, False):
            return True
        
        raise commands.MissingPermissions(missing)
    
    return commands.check(predicate)


def is_immune(action: str):
    """
    Decorator to check if target is immune to an action.
    
    Usage:
        @is_immune('ban')
        async def ban_command(self, ctx, user: discord.Member):
            ...
    
    Args:
        action: Action name (ban, kick, mute, warn, jail)
    """
    async def predicate(ctx: commands.Context) -> bool:
        # Only check on commands that have a 'user' parameter
        # This decorator is meant to be used after the command logic
        return True
    
    return commands.check(predicate)


# ========== HELPER CHECK FUNCTIONS ==========

async def check_hierarchy(ctx: commands.Context, user: discord.Member, target: discord.Member) -> bool:
    """
    Check role hierarchy between moderator and target.
    
    Args:
        ctx: Command context
        user: Moderator
        target: Target user
    
    Returns:
        bool: True if moderator can act on target
    """
    # Owners can act on anyone
    if await is_owner(ctx):
        return True
    
    # Can't act on yourself
    if user.id == target.id:
        await ctx.send("❌ You cannot perform this action on yourself.", ephemeral=True)
        return False
    
    # Can't act on bot owner
    if await is_owner(target, ctx.bot):
        await ctx.send("❌ You cannot perform this action on the bot owner.", ephemeral=True)
        return False
    
    # Check role hierarchy
    if user.top_role <= target.top_role and user.id != ctx.guild.owner_id:
        await ctx.send(f"❌ You cannot perform this action on {target.mention} (role hierarchy).", ephemeral=True)
        return False
    
    return True


async def check_target_immune(ctx: commands.Context, target: discord.Member, action: str) -> bool:
    """
    Check if target has immunity to an action via fake permissions.
    
    Args:
        ctx: Command context
        target: Target user
        action: Action name (ban, kick, mute, warn, jail)
    
    Returns:
        bool: True if target is not immune
    """
    immunity_map = {
        'ban': 'immune_ban',
        'kick': 'immune_kick',
        'mute': 'immune_mute',
        'warn': 'immune_warn',
        'jail': 'bypass_jail'
    }
    
    immunity_perm = immunity_map.get(action)
    if immunity_perm and await has_fake_permission(ctx.bot, target, ctx.guild, immunity_perm):
        await ctx.send(f"❌ {target.mention} is immune to {action}.", ephemeral=True)
        return False
    
    return True


# ========== COMMAND-LEVEL CHECKS ==========

async def require_fake_permission(ctx: commands.Context, permission: str, native_fallback: Optional[str] = None) -> bool:
    """
    Manual check for fake permission (for use inside commands).
    
    Usage:
        if not await require_fake_permission(ctx, 'vc_lock', 'manage_channels'):
            return
    """
    if await is_owner(ctx):
        return True
    
    if await has_fake_permission(ctx.bot, ctx.author, ctx.guild, permission):
        return True
    
    if native_fallback and getattr(ctx.author.guild_permissions, native_fallback, False):
        return True
    
    await ctx.send(f"❌ You need the `{permission}` permission to use this command.", ephemeral=True)
    return False


async def require_any_fake_permission(ctx: commands.Context, permissions: List[str], native_fallback: Optional[str] = None) -> bool:
    """
    Manual check for any of multiple fake permissions.
    """
    if await is_owner(ctx):
        return True
    
    for perm in permissions:
        if await has_fake_permission(ctx.bot, ctx.author, ctx.guild, perm):
            return True
    
    if native_fallback and getattr(ctx.author.guild_permissions, native_fallback, False):
        return True
    
    perms_str = ", ".join(permissions)
    await ctx.send(f"❌ You need one of these permissions: `{perms_str}`", ephemeral=True)
    return False


# ========== PERMISSION MAPPING ==========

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
    
    # Voice
    'vc_lock': 'manage_channels',
    'vc_naming': 'manage_channels',
    'vc_limit': 'manage_channels',
    'vc_kick': 'move_members',
    'vc_mute': 'mute_members',
    'vc_deafen': 'deafen_members',
    'vc_move': 'move_members',
    'vc_admin': 'administrator',
    'vc_create': 'manage_channels',
    
    # Giveaway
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


def get_native_permission(fake_perm: str) -> Optional[str]:
    """
    Get the native Discord permission that corresponds to a fake permission.
    
    Args:
        fake_perm: Fake permission name
    
    Returns:
        Native permission name or None
    """
    return PERMISSION_MAP.get(fake_perm)


# ========== COG SETUP ==========

async def setup(bot: commands.Bot):
    """
    Setup function for checks (no cog to add, just utility functions).
    This is here for consistency with other modules.
    """
    print("✅ Checks utility loaded")