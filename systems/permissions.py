from systems.database import Database

# ========== AVAILABLE FAKE PERMISSIONS ==========
AVAILABLE_FAKE_PERMISSIONS = [
    # ===== MODERATION OVERRIDES =====
    "bypass_jail",
    "immune_warn",
    "immune_ban",
    "immune_mute",
    "immune_kick",
    "override_hierarchy",
    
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
    "Moderation": ["bypass_jail", "immune_warn", "immune_ban", "immune_mute", "immune_kick", "override_hierarchy"],
    "Tools": ["view_modlogs", "purge_access"],
    "Management": ["manage_forms", "manage_autoresponders", "manage_stickies", "admin_webhooks"],
    "Nickname": ["nickname_bypass"],
    "Voice": ["vc_bypass", "vc_admin", "vc_create", "vc_lock", "vc_naming", "vc_limit", "vc_kick", "vc_mute", "vc_deafen", "vc_move"],
    "Giveaway": ["create_giveaway", "manage_giveaway", "end_giveaway", "reroll_giveaway"],
    "Scheduled": ["manage_scheduled"],
    "Vanity": ["manage_vanity"],
    "Anti-Nuke": ["bypass_antinuke"],
}


class PermissionSystem:
    """Fake permission system for advanced role management"""
    
    @staticmethod
    async def get_permissions(bot, guild, target_id, target_type="user"):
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
        db = Database()
        rows = await db.fetchall(
            "SELECT permission_name FROM fake_permissions WHERE guild_id=? AND target_id=? AND target_type=?",
            (guild.id, target_id, target_type)
        )
        await db.close()
        return [row[0] for row in rows]

    @staticmethod
    async def add_permission(bot, guild, target_id, target_type, permission_name, granted_by):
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
        await db.execute(
            "INSERT OR IGNORE INTO fake_permissions (guild_id, target_id, target_type, permission_name, granted_by) VALUES (?,?,?,?,?)",
            (guild.id, target_id, target_type, permission_name, granted_by)
        )
        await db.close()
        return True

    @staticmethod
    async def remove_permission(bot, guild, target_id, target_type, permission_name):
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
        await db.execute(
            "DELETE FROM fake_permissions WHERE guild_id=? AND target_id=? AND target_type=? AND permission_name=?",
            (guild.id, target_id, target_type, permission_name)
        )
        await db.close()
        return True

    @staticmethod
    async def clear_permissions(bot, guild, target_id, target_type):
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
        # Get count first
        rows = await db.fetchall(
            "SELECT permission_name FROM fake_permissions WHERE guild_id=? AND target_id=? AND target_type=?",
            (guild.id, target_id, target_type)
        )
        count = len(rows)
        
        # Delete all
        await db.execute(
            "DELETE FROM fake_permissions WHERE guild_id=? AND target_id=? AND target_type=?",
            (guild.id, target_id, target_type)
        )
        await db.close()
        return count

    @staticmethod
    async def has_permission(bot, user, guild, permission_name):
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
        
        # Check user-specific permissions
        user_perms = await PermissionSystem.get_permissions(bot, guild, user.id, "user")
        if permission_name in user_perms:
            return True
        
        # Check role-based permissions
        for role in user.roles:
            role_perms = await PermissionSystem.get_permissions(bot, guild, role.id, "role")
            if permission_name in role_perms:
                return True
        
        return False

    @staticmethod
    async def get_permissions_with_details(bot, guild, target_id, target_type="user"):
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
        rows = await db.fetchall(
            "SELECT permission_name, granted_by FROM fake_permissions WHERE guild_id=? AND target_id=? AND target_type=?",
            (guild.id, target_id, target_type)
        )
        await db.close()
        
        result = []
        for row in rows:
            result.append({
                "permission": row[0],
                "description": PERMISSION_DESCRIPTIONS.get(row[0], "No description"),
                "granted_by_id": row[1],
                "granted_by": guild.get_member(row[1]) if row[1] else None
            })
        return result

    @staticmethod
    async def get_users_with_permission(bot, guild, permission_name):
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
        rows = await db.fetchall(
            "SELECT target_id FROM fake_permissions WHERE guild_id=? AND target_type='user' AND permission_name=?",
            (guild.id, permission_name)
        )
        await db.close()
        return [row[0] for row in rows]

    @staticmethod
    async def get_roles_with_permission(bot, guild, permission_name):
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
        rows = await db.fetchall(
            "SELECT target_id FROM fake_permissions WHERE guild_id=? AND target_type='role' AND permission_name=?",
            (guild.id, permission_name)
        )
        await db.close()
        return [row[0] for row in rows]

    @staticmethod
    async def export_permissions(bot, guild):
        """
        Export all fake permissions for a guild.
        
        Args:
            bot: Bot instance
            guild: Guild object
        
        Returns:
            Dict containing all permissions
        """
        db = Database()
        rows = await db.fetchall(
            "SELECT target_id, target_type, permission_name, granted_by FROM fake_permissions WHERE guild_id=?",
            (guild.id,)
        )
        await db.close()
        
        export_data = {
            "guild_id": guild.id,
            "guild_name": guild.name,
            "permissions": []
        }
        
        for row in rows:
            export_data["permissions"].append({
                "target_id": row[0],
                "target_type": row[1],
                "permission": row[2],
                "granted_by": row[3]
            })
        
        return export_data

    @staticmethod
    async def import_permissions(bot, guild, data):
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
        for perm in data["permissions"]:
            # Verify target exists in guild
            if perm["target_type"] == "user":
                target = guild.get_member(perm["target_id"])
            else:
                target = guild.get_role(perm["target_id"])
            
            if target and perm["permission"] in AVAILABLE_FAKE_PERMISSIONS:
                await db.execute(
                    "INSERT OR IGNORE INTO fake_permissions (guild_id, target_id, target_type, permission_name, granted_by) VALUES (?,?,?,?,?)",
                    (guild.id, perm["target_id"], perm["target_type"], perm["permission"], perm["granted_by"])
                )
                count += 1
        
        await db.close()
        return count


# ========== UTILITY FUNCTION ==========
async def has_fake_permission(bot, user, guild, permission_name):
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