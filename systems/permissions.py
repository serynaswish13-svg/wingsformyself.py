from utils.checks import has_fake_permission
from systems.database import Database

AVAILABLE_FAKE_PERMISSIONS = [
    "bypass_jail",
    "immune_warn",
    "immune_ban",
    "immune_mute",
    "immune_kick",
    "view_modlogs",
    "manage_forms",
    "manage_autoresponders",
    "manage_stickies",
    "admin_webhooks",
    "override_hierarchy",
    "purge_access",
    "nickname_bypass",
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
]

class PermissionSystem:
    @staticmethod
    async def get_permissions(bot, guild, target_id, target_type="user"):
        """Get all fake permissions for a target."""
        db = Database()
        perms = await db.fetchall(
            "SELECT permission_name FROM fake_permissions WHERE guild_id = ? AND target_id = ? AND target_type = ?",
            (guild.id, target_id, target_type)
        )
        await db.close()
        return [row[0] for row in perms]

    @staticmethod
    async def add_permission(bot, guild, target_id, target_type, permission_name, granted_by):
        """Add a fake permission."""
        db = Database()
        await db.execute(
            "INSERT OR IGNORE INTO fake_permissions (guild_id, target_id, target_type, permission_name, granted_by) VALUES (?, ?, ?, ?, ?)",
            (guild.id, target_id, target_type, permission_name, granted_by)
        )
        await db.close()

    @staticmethod
    async def remove_permission(bot, guild, target_id, target_type, permission_name):
        """Remove a fake permission."""
        db = Database()
        await db.execute(
            "DELETE FROM fake_permissions WHERE guild_id = ? AND target_id = ? AND target_type = ? AND permission_name = ?",
            (guild.id, target_id, target_type, permission_name)
        )
        await db.close()

    @staticmethod
    async def check_permission(bot, user, guild, permission_name):
        """Check if user has a fake permission (directly or via roles)."""
        return await has_fake_permission(bot, user, guild, permission_name)