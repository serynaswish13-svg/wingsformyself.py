from systems.database import Database
from typing import List, Dict, Any, Optional, Union
import asyncio
from datetime import datetime, timedelta

# ========== AVAILABLE FAKE PERMISSIONS ==========
AVAILABLE_FAKE_PERMISSIONS = [
    # ===== MODERATION OVERRIDES =====
    "bypass_jail",
    "immune_warn",
    "immune_ban",
    "immune_mute",
    "immune_kick",
    "override_hierarchy",
    
    # ===== MODERATION COMMANDS =====
    "strip_roles", "cmute", "cunmute", "cmuteinfo", "cmutelist", "jail", "unjail", "rmute", "unrmute", "imute", "unimute", "ban", "softban", "kick", "timeout", "unmute", "warn", "warnings", "clearwarns", "lock", "unlock", "slowmode",

    # ===== MODERATION TOOLS =====
    "view_modlogs",
    "purge_access",
    
    # ===== MANAGEMENT =====
    "manage_forms",
    "manage_autoresponders",
    "manage_stickies",
    "admin_webhooks",
    
    # ===== NICKNAME =====
    "nickname_bypass",
    
    # ===== VOICE CHANNEL PERMISSIONS =====
    "vc_bypass",
    "vc_admin",
    "vc_create",
    "vc_lock",
    "vc_naming",
    "vc_limit",
    "vc_kick",
    "vc_mute",
    "vc_deafen",
    "vc_move",
    
    # ===== GIVEAWAY PERMISSIONS =====
    "create_giveaway",
    "manage_giveaway",
    "end_giveaway",
    "reroll_giveaway",
    
    # ===== SCHEDULED MESSAGES =====
    "manage_scheduled",
    
    # ===== VANITY SYSTEM =====
    "manage_vanity",
    
    # ===== ANTI-NUKE =====
    "bypass_antinuke",
]

# ========== PERMISSION DESCRIPTIONS ==========
PERMISSION_DESCRIPTIONS = {
    "strip_roles": "Strip and restore roles",
    "cmute": "Mute in a channel",
    "cunmute": "Unmute in a channel",
    "cmuteinfo": "View a channel mute",
    "cmutelist": "List channel mutes",
    "jail": "Jail members",
    "unjail": "Unjail members",
    "rmute": "Reaction-mute",
    "unrmute": "Remove reaction mute",
    "imute": "Image-mute",
    "unimute": "Remove image mute",
    "ban": "Ban and unban",
    "softban": "Softban",
    "kick": "Kick",
    "timeout": "Time members out",
    "unmute": "Remove timeouts",
    "warn": "Warn",
    "warnings": "View warnings",
    "clearwarns": "Clear warnings",
    "lock": "Lock channels",
    "unlock": "Unlock channels",
    "slowmode": "Set slowmode",
    "bypass_jail": "Cannot be jailed",
    "immune_warn": "Cannot be warned",
    "immune_ban": "Cannot be banned",
    "immune_mute": "Cannot be muted",
    "immune_kick": "Cannot be kicked",
    "override_hierarchy": "Can moderate users above their role",
    "view_modlogs": "Can view moderation logs",
    "purge_access": "Can use purge command",
    "manage_forms": "Can manage application forms",
    "manage_autoresponders": "Can manage auto-responders",
    "manage_stickies": "Can manage sticky messages",
    "admin_webhooks": "Full webhook management",
    "nickname_bypass": "Can bypass nickname filters",
    "vc_bypass": "Bypass VC restrictions",
    "vc_admin": "Full VC admin rights",
    "vc_create": "Create temporary VCs",
    "vc_lock": "Lock/unlock VCs",
    "vc_naming": "Rename VCs",
    "vc_limit": "Set VC user limits",
    "vc_kick": "Kick users from VC",
    "vc_mute": "Mute/unmute users in VC",
    "vc_deafen": "Deafen/undeafen users",
    "vc_move": "Move users between VCs",
    "create_giveaway": "Create giveaways",
    "manage_giveaway": "Manage existing giveaways",
    "end_giveaway": "End giveaways early",
    "reroll_giveaway": "Reroll giveaway winners",
    "manage_scheduled": "Manage scheduled messages",
    "manage_vanity": "Manage vanity system",
    "bypass_antinuke": "Bypass anti-nuke protection",
}

# ========== PERMISSION CATEGORIES ==========
PERMISSION_CATEGORIES = {
    "🔨 Mod commands": ["strip_roles", "cmute", "cunmute", "cmuteinfo", "cmutelist", "jail", "unjail", "rmute", "unrmute", "imute", "unimute", "ban", "softban", "kick", "timeout", "unmute", "warn", "warnings", "clearwarns", "lock", "unlock", "slowmode"],
    "🛡️ Moderation": ["bypass_jail", "immune_warn", "immune_ban", "immune_mute", "immune_kick", "override_hierarchy"],
    "🔧 Tools": ["view_modlogs", "purge_access"],
    "📋 Management": ["manage_forms", "manage_autoresponders", "manage_stickies", "admin_webhooks"],
    "📝 Nickname": ["nickname_bypass"],
    "🎵 Voice": ["vc_bypass", "vc_admin", "vc_create", "vc_lock", "vc_naming", "vc_limit", "vc_kick", "vc_mute", "vc_deafen", "vc_move"],
    "🎁 Giveaway": ["create_giveaway", "manage_giveaway", "end_giveaway", "reroll_giveaway"],
    "⏰ Scheduled": ["manage_scheduled"],
    "✨ Vanity": ["manage_vanity"],
    "🛡️ Anti-Nuke": ["bypass_antinuke"],
}


# Permissions that some command actually checks. Add a name here when you wire it up.
ACTIVE_PERMISSIONS = frozenset({
    "strip_roles", "cmute", "cunmute", "cmuteinfo", "cmutelist", "jail", "unjail", "rmute", "unrmute", "imute", "unimute", "ban", "softban", "kick", "timeout", "unmute", "warn", "warnings", "clearwarns", "lock", "unlock", "slowmode", "purge_access", "bypass_jail", "immune_warn", "immune_ban", "immune_mute", "immune_kick", "override_hierarchy", "manage_autoresponders", "bypass_antinuke",
})


class PermissionSystem:
    """Fake permission system for advanced role management with caching"""
    
    _cache: Dict[str, Any] = {}
    _cache_ttl: int = 60  # 60 seconds cache
    _cache_lock = asyncio.Lock()
    
    @staticmethod
    def _get_cache_key(guild_id: int, target_id: int, target_type: str) -> str:
        """Generate cache key for permissions"""
        return f"perms:{guild_id}:{target_type}:{target_id}"
    
    @staticmethod
    def _get_user_cache_key(guild_id: int, user_id: int) -> str:
        """Generate cache key for user permissions (including roles)"""
        return f"user_perms:{guild_id}:{user_id}"
    
    @staticmethod
    async def _get_cached(key: str) -> Optional[List[str]]:
        """Get cached permissions"""
        if key in PermissionSystem._cache:
            data, timestamp = PermissionSystem._cache[key]
            if datetime.utcnow().timestamp() - timestamp < PermissionSystem._cache_ttl:
                return data
            else:
                del PermissionSystem._cache[key]
        return None
    
    @staticmethod
    async def _set_cache(key: str, value: List[str]):
        """Set cached permissions"""
        PermissionSystem._cache[key] = (value, datetime.utcnow().timestamp())
        
        # Clean old cache entries if too many
        if len(PermissionSystem._cache) > 500:
            now = datetime.utcnow().timestamp()
            old_keys = [k for k, (_, ts) in PermissionSystem._cache.items() if now - ts > PermissionSystem._cache_ttl]
            for k in old_keys:
                del PermissionSystem._cache[k]
    
    @staticmethod
    async def _invalidate_cache(guild_id: int, target_id: int = None, target_type: str = None):
        """Invalidate cache for a guild or specific target"""
        keys_to_remove = []
        for key in PermissionSystem._cache.keys():
            if key.startswith(f"perms:{guild_id}"):
                if target_id is None or (target_type and key.endswith(f"{target_type}:{target_id}")):
                    keys_to_remove.append(key)
            elif key.startswith(f"user_perms:{guild_id}:"):
                keys_to_remove.append(key)
        
        for key in keys_to_remove:
            del PermissionSystem._cache[key]
    
    @staticmethod
    async def get_permissions(bot, guild, target_id: int, target_type: str = "user") -> List[str]:
        """
        Get all fake permissions for a user or role.
        
        Args:
            bot: Bot instance
            guild: Guild object
            target_id: User or role ID
            target_type: "user" or "role"
        
        Returns:
            List of permission names
        """
        cache_key = PermissionSystem._get_cache_key(guild.id, target_id, target_type)
        cached = await PermissionSystem._get_cached(cache_key)
        if cached is not None:
            return cached
        
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT permission_name FROM fake_permissions WHERE guild_id = ? AND target_id = ? AND target_type = ?",
                (guild.id, target_id, target_type)
            )
            perms = [row['permission_name'] for row in rows]
            await PermissionSystem._set_cache(cache_key, perms)
            return perms
        finally:
            await db.close()

    @staticmethod
    async def get_user_permissions(bot, user, guild) -> List[str]:
        """
        Get all fake permissions for a user (including from roles).
        Uses cache for performance.
        
        Args:
            bot: Bot instance
            user: User object
            guild: Guild object
        
        Returns:
            List of permission names
        """
        # Admin override
        if user.guild_permissions.administrator:
            return AVAILABLE_FAKE_PERMISSIONS.copy()
        
        cache_key = PermissionSystem._get_user_cache_key(guild.id, user.id)
        cached = await PermissionSystem._get_cached(cache_key)
        if cached is not None:
            return cached
        
        # Get user-specific permissions
        user_perms = await PermissionSystem.get_permissions(bot, guild, user.id, "user")
        
        # Get role-based permissions
        role_perms = set(user_perms)
        for role in user.roles:
            role_perms.update(await PermissionSystem.get_permissions(bot, guild, role.id, "role"))
        
        result = list(role_perms)
        await PermissionSystem._set_cache(cache_key, result)
        return result

    @staticmethod
    async def add_permission(bot, guild, target_id: int, target_type: str, permission_name: str, granted_by: int) -> bool:
        """
        Add a fake permission to a user or role.
        
        Args:
            bot: Bot instance
            guild: Guild object
            target_id: User or role ID
            target_type: "user" or "role"
            permission_name: Name of the permission to add
            granted_by: ID of the user granting the permission
        
        Returns:
            bool: True if successful, False if permission doesn't exist
        """
        if permission_name not in AVAILABLE_FAKE_PERMISSIONS:
            return False
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR IGNORE INTO fake_permissions (guild_id, target_id, target_type, permission_name, granted_by) VALUES (?, ?, ?, ?, ?)",
                (guild.id, target_id, target_type, permission_name, granted_by)
            )
            # Invalidate cache
            await PermissionSystem._invalidate_cache(guild.id, target_id, target_type)
            return True
        finally:
            await db.close()

    @staticmethod
    async def remove_permission(bot, guild, target_id: int, target_type: str, permission_name: str) -> bool:
        """
        Remove a fake permission from a user or role.
        
        Args:
            bot: Bot instance
            guild: Guild object
            target_id: User or role ID
            target_type: "user" or "role"
            permission_name: Name of the permission to remove
        
        Returns:
            bool: True if successful
        """
        db = Database()
        try:
            await db.execute(
                "DELETE FROM fake_permissions WHERE guild_id = ? AND target_id = ? AND target_type = ? AND permission_name = ?",
                (guild.id, target_id, target_type, permission_name)
            )
            # Invalidate cache
            await PermissionSystem._invalidate_cache(guild.id, target_id, target_type)
            return True
        finally:
            await db.close()

    @staticmethod
    async def clear_permissions(bot, guild, target_id: int, target_type: str) -> int:
        """
        Clear all fake permissions from a user or role.
        
        Args:
            bot: Bot instance
            guild: Guild object
            target_id: User or role ID
            target_type: "user" or "role"
        
        Returns:
            int: Number of permissions removed
        """
        db = Database()
        try:
            # Get count first
            rows = await db.fetchall(
                "SELECT permission_name FROM fake_permissions WHERE guild_id = ? AND target_id = ? AND target_type = ?",
                (guild.id, target_id, target_type)
            )
            count = len(rows)
            
            # Delete all
            await db.execute(
                "DELETE FROM fake_permissions WHERE guild_id = ? AND target_id = ? AND target_type = ?",
                (guild.id, target_id, target_type)
            )
            
            # Invalidate cache
            await PermissionSystem._invalidate_cache(guild.id, target_id, target_type)
            return count
        finally:
            await db.close()

    @staticmethod
    async def has_permission(bot, user, guild, permission_name: str) -> bool:
        """
        Check if a user has a specific fake permission.
        
        Args:
            bot: Bot instance
            user: User object
            guild: Guild object
            permission_name: Permission to check
        
        Returns:
            bool: True if user has the permission
        """
        # Admin override
        if user.guild_permissions.administrator:
            return True
        
        user_perms = await PermissionSystem.get_user_permissions(bot, user, guild)
        return permission_name in user_perms

    @staticmethod
    async def get_permissions_with_details(bot, guild, target_id: int, target_type: str = "user") -> List[Dict[str, Any]]:
        """
        Get all fake permissions for a user or role with additional details.
        
        Args:
            bot: Bot instance
            guild: Guild object
            target_id: User or role ID
            target_type: "user" or "role"
        
        Returns:
            List of dicts with permission details
        """
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT permission_name, granted_by FROM fake_permissions WHERE guild_id = ? AND target_id = ? AND target_type = ?",
                (guild.id, target_id, target_type)
            )
            
            result = []
            for row in rows:
                granted_by_user = guild.get_member(row['granted_by']) if row['granted_by'] else None
                result.append({
                    "permission": row['permission_name'],
                    "description": PERMISSION_DESCRIPTIONS.get(row['permission_name'], "No description"),
                    "granted_by_id": row['granted_by'],
                    "granted_by": granted_by_user
                })
            return result
        finally:
            await db.close()

    @staticmethod
    async def get_users_with_permission(bot, guild, permission_name: str) -> List[int]:
        """
        Get all users who have a specific fake permission.
        
        Args:
            bot: Bot instance
            guild: Guild object
            permission_name: Permission to check
        
        Returns:
            List of user IDs
        """
        if permission_name not in AVAILABLE_FAKE_PERMISSIONS:
            return []
        
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT target_id FROM fake_permissions WHERE guild_id = ? AND target_type = 'user' AND permission_name = ?",
                (guild.id, permission_name)
            )
            return [row['target_id'] for row in rows]
        finally:
            await db.close()

    @staticmethod
    async def get_roles_with_permission(bot, guild, permission_name: str) -> List[int]:
        """
        Get all roles that have a specific fake permission.
        
        Args:
            bot: Bot instance
            guild: Guild object
            permission_name: Permission to check
        
        Returns:
            List of role IDs
        """
        if permission_name not in AVAILABLE_FAKE_PERMISSIONS:
            return []
        
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT target_id FROM fake_permissions WHERE guild_id = ? AND target_type = 'role' AND permission_name = ?",
                (guild.id, permission_name)
            )
            return [row['target_id'] for row in rows]
        finally:
            await db.close()

    @staticmethod
    async def export_permissions(bot, guild) -> Dict[str, Any]:
        """
        Export all fake permissions for a guild.
        
        Args:
            bot: Bot instance
            guild: Guild object
        
        Returns:
            Dict containing all permissions
        """
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT target_id, target_type, permission_name, granted_by FROM fake_permissions WHERE guild_id = ?",
                (guild.id,)
            )
            
            export_data = {
                "guild_id": guild.id,
                "guild_name": guild.name,
                "exported_at": datetime.utcnow().isoformat(),
                "permissions": []
            }
            
            for row in rows:
                export_data["permissions"].append({
                    "target_id": row['target_id'],
                    "target_type": row['target_type'],
                    "permission": row['permission_name'],
                    "granted_by": row['granted_by']
                })
            
            return export_data
        finally:
            await db.close()

    @staticmethod
    async def import_permissions(bot, guild, data: Dict[str, Any]) -> int:
        """
        Import fake permissions for a guild.
        
        Args:
            bot: Bot instance
            guild: Guild object
            data: Export data dict
        
        Returns:
            int: Number of permissions imported
        """
        if not data or "permissions" not in data:
            return 0
        
        db = Database()
        count = 0
        try:
            for perm in data["permissions"]:
                # Verify target exists in guild
                if perm["target_type"] == "user":
                    target = guild.get_member(perm["target_id"])
                else:
                    target = guild.get_role(perm["target_id"])
                
                if target and perm["permission"] in AVAILABLE_FAKE_PERMISSIONS:
                    await db.execute(
                        "INSERT OR IGNORE INTO fake_permissions (guild_id, target_id, target_type, permission_name, granted_by) VALUES (?, ?, ?, ?, ?)",
                        (guild.id, perm["target_id"], perm["target_type"], perm["permission"], perm.get("granted_by", 0))
                    )
                    count += 1
            
            # Invalidate all cache for this guild
            await PermissionSystem._invalidate_cache(guild.id)
            return count
        finally:
            await db.close()

    @staticmethod
    async def get_permission_stats(bot, guild) -> Dict[str, Any]:
        """
        Get statistics about fake permissions in a guild.
        
        Args:
            bot: Bot instance
            guild: Guild object
        
        Returns:
            Dict with statistics
        """
        db = Database()
        try:
            total = await db.fetchone(
                "SELECT COUNT(*) as count FROM fake_permissions WHERE guild_id = ?",
                (guild.id,)
            )
            
            user_perms = await db.fetchone(
                "SELECT COUNT(DISTINCT target_id) as count FROM fake_permissions WHERE guild_id = ? AND target_type = 'user'",
                (guild.id,)
            )
            
            role_perms = await db.fetchone(
                "SELECT COUNT(DISTINCT target_id) as count FROM fake_permissions WHERE guild_id = ? AND target_type = 'role'",
                (guild.id,)
            )
            
            # Most common permissions
            top_perms = await db.fetchall(
                "SELECT permission_name, COUNT(*) as count FROM fake_permissions WHERE guild_id = ? GROUP BY permission_name ORDER BY count DESC LIMIT 5",
                (guild.id,)
            )
            
            return {
                "total": total['count'] if total else 0,
                "users_with_perms": user_perms['count'] if user_perms else 0,
                "roles_with_perms": role_perms['count'] if role_perms else 0,
                "top_permissions": [{"name": row['permission_name'], "count": row['count']} for row in top_perms] if top_perms else []
            }
        finally:
            await db.close()


# ========== UTILITY FUNCTION ==========
async def has_fake_permission(bot, user, guild, permission_name: str) -> bool:
    """
    Shortcut function to check fake permissions.
    
    Args:
        bot: Bot instance
        user: User object
        guild: Guild object
        permission_name: Permission to check
    
    Returns:
        bool: True if user has the permission
    """
    return await PermissionSystem.has_permission(bot, user, guild, permission_name)


# ========== DECORATOR FOR COMMAND CHECKS ==========
def fake_permission(permission_name: str):
    """
    Decorator to check fake permissions on commands.
    
    Usage:
        @fake_permission("vc_lock")
        @commands.hybrid_command()
        async def lock_vc(self, ctx):
            ...
    """
    async def predicate(ctx):
        return await has_fake_permission(ctx.bot, ctx.author, ctx.guild, permission_name)
    
    return commands.check(predicate)