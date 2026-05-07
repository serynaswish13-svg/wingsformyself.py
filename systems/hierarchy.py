class HierarchyCheck:
    @staticmethod
    async def can_moderate(bot, moderator, target, guild, action_name="moderate"):
        """Returns (can_moderate: bool, error_message: str or None)"""

        # Bot owner
        if getattr(bot, 'owner_id', None) and moderator.id == bot.owner_id:
            return True, None
        if getattr(bot, 'owner_ids', None) and moderator.id in bot.owner_ids:
            return True, None
        app = await bot.application_info()
        if moderator.id == app.owner.id:
            return True, None

        # Guild owner
        if moderator.id == guild.owner_id:
            return True, None

        # Self-target
        if moderator.id == target.id:
            return False, f"You cannot {action_name} yourself."

        # Target bot
        if target.id == bot.user.id:
            return False, f"I cannot {action_name} myself."

        # Fake permission override
        from utils.checks import has_fake_permission
        if await has_fake_permission(bot, moderator, guild, "override_hierarchy"):
            return True, None

        # Role hierarchy
        mod_top = moderator.top_role.position
        target_top = target.top_role.position

        if mod_top <= target_top:
            return False, f"You cannot {action_name} {target.mention} — their highest role is equal to or above yours."

        bot_member = guild.get_member(bot.user.id)
        if bot_member and bot_member.top_role.position <= target_top:
            return False, f"I cannot {action_name} {target.mention} — their highest role is equal to or above mine."

        return True, None

    @staticmethod
    async def check_with_error(bot, ctx, target, action_name="moderate"):
        """Check hierarchy and send error if failed. Returns True if can moderate."""
        can, error = await HierarchyCheck.can_moderate(bot, ctx.author, target, ctx.guild, action_name)
        if not can:
            await ctx.send(error, ephemeral=True)
            return False
        return True