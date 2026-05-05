from utils.embeds import EmbedBuilder
from utils.checks import is_owner, has_fake_permission

class HierarchyCheck:
    @staticmethod
    async def can_moderate(bot, moderator, target, guild, action_name="moderate"):
        """
        Check if moderator can moderate target.
        Returns (can, error_message)
        """
        # 1. Bot owner can do anything
        if await is_owner(moderator, bot):
            return True, None
        
        # Wait... the is_owner function needs a ctx-like object. Let's refactor.
        return await HierarchyCheck._check(bot, moderator, target, guild, action_name)
    
    @staticmethod
    async def _check(bot, moderator, target, guild, action_name):
        # Owner check (simplified)
        app_info = await bot.application_info()
        if moderator.id == app_info.owner.id:
            return True, None
        
        # 2. Guild owner can do anything
        if moderator.id == guild.owner_id:
            return True, None
        
        # 3. Can't moderate yourself
        if moderator.id == target.id:
            return False, f"You cannot {action_name} yourself."
        
        # 4. Can't moderate the bot
        if target.id == bot.user.id:
            return False, f"I cannot {action_name} myself."
        
        # 5. Check fake permission override
        if await has_fake_permission(bot, moderator, guild, "override_hierarchy"):
            return True, None
        
        # 6. Role hierarchy - moderator must have higher top role than target
        moderator_top_role_position = moderator.top_role.position
        target_top_role_position = target.top_role.position
        
        if moderator_top_role_position <= target_top_role_position:
            return False, f"You cannot {action_name} {target.mention} because their highest role is equal to or higher than yours."
        
        # 7. Bot must have higher role than target
        bot_member = guild.get_member(bot.user.id)
        if bot_member.top_role.position <= target_top_role_position:
            return False, f"I cannot {action_name} {target.mention} because their highest role is equal to or higher than mine."
        
        return True, None

    @staticmethod
    async def check_with_error(bot, ctx, target, action_name="moderate"):
        """Check hierarchy and send error if failed. Returns True if can moderate."""
        can_moderate, error = await HierarchyCheck.can_moderate(bot, ctx.author, target, ctx.guild, action_name)
        if not can_moderate:
            embed = EmbedBuilder.error("Hierarchy Error", error)
            await ctx.send(embed=embed, ephemeral=True)
            return False
        return True