from systems.database import Database

async def is_owner(ctx_or_user, bot=None):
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
    app = await bot.application_info()
    if user.id == app.owner.id:
        return True
    return False

async def has_fake_permission(bot, user, guild, permission):
    db = Database()
    row = await db.fetch(
        "SELECT 1 FROM fake_permissions WHERE guild_id=? AND target_id=? AND target_type='user' AND permission_name=?",
        (guild.id, user.id, permission)
    )
    if row:
        return True
    for role in user.roles:
        row = await db.fetch(
            "SELECT 1 FROM fake_permissions WHERE guild_id=? AND target_id=? AND target_type='role' AND permission_name=?",
            (guild.id, role.id, permission)
        )
        if row:
            return True
    return False