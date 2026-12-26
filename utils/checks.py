"""The fake-permission check shared by the cogs."""
from systems.permissions import PermissionSystem


async def is_owner(bot, user) -> bool:
    if user.id == bot.owner_id or user.id in (bot.owner_ids or ()):
        return True
    if not hasattr(bot, "_cached_owner_id"):
        try:
            bot._cached_owner_id = (await bot.application_info()).owner.id
        except Exception:
            return False  # try again next time
    return user.id == bot._cached_owner_id


async def has_fake_permission(bot, user, guild, permission: str) -> bool:
    """Bot owners pass everything; others need the permission directly or through a role."""
    return await is_owner(bot, user) or await PermissionSystem.has_permission(bot, user, guild, permission)
