import discord
from discord.ext import commands

class HierarchyCheck:
    @staticmethod
    async def can_moderate(bot, moderator, target, guild, action_name="moderate"):
        """
        Check if a moderator can perform an action on a target.
        Returns: (can_moderate: bool, error_message: str or None)
        """
        # ========== BOT OWNER OVERRIDE ==========
        if getattr(bot, 'owner_id', None) and moderator.id == bot.owner_id:
            return True, None
        
        if getattr(bot, 'owner_ids', None) and moderator.id in bot.owner_ids:
            return True, None
        
        try:
            app = await bot.application_info()
            if moderator.id == app.owner.id:
                return True, None
        except:
            pass

        # ========== GUILD OWNER OVERRIDE ==========
        if moderator.id == guild.owner_id:
            return True, None

        # ========== SELF-TARGET ==========
        if moderator.id == target.id:
            return False, f"You cannot {action_name} yourself."

        # ========== TARGET IS BOT ==========
        if target.id == bot.user.id:
            return False, f"I cannot {action_name} myself."

        # ========== FAKE PERMISSION OVERRIDE ==========
        try:
            from utils.checks import has_fake_permission
            if await has_fake_permission(bot, moderator, guild, "override_hierarchy"):
                return True, None
        except:
            pass

        # ========== ROLE HIERARCHY CHECK ==========
        mod_top = moderator.top_role.position
        target_top = target.top_role.position

        # Check if target is above or equal to moderator
        if mod_top <= target_top:
            role_diff = target_top - mod_top
            if role_diff == 0:
                msg = f"You cannot {action_name} {target.mention} — they have the same highest role as you."
            else:
                msg = f"You cannot {action_name} {target.mention} — their highest role is higher than yours."
            return False, msg

        # ========== BOT HIERARCHY CHECK ==========
        bot_member = guild.get_member(bot.user.id)
        if bot_member and bot_member.top_role.position <= target_top:
            role_diff = target_top - bot_member.top_role.position
            if role_diff == 0:
                msg = f"I cannot {action_name} {target.mention} — they have the same highest role as me."
            else:
                msg = f"I cannot {action_name} {target.mention} — their highest role is higher than mine."
            return False, msg

        return True, None

    @staticmethod
    async def can_moderate_silent(bot, moderator, target, guild):
        """
        Silent version - returns boolean only, no error messages.
        """
        # Bot owner
        if getattr(bot, 'owner_id', None) and moderator.id == bot.owner_id:
            return True
        if getattr(bot, 'owner_ids', None) and moderator.id in bot.owner_ids:
            return True
        
        try:
            app = await bot.application_info()
            if moderator.id == app.owner.id:
                return True
        except:
            pass

        # Guild owner
        if moderator.id == guild.owner_id:
            return True

        # Self-target
        if moderator.id == target.id:
            return False

        # Target is bot
        if target.id == bot.user.id:
            return False

        # Fake permission override
        try:
            from utils.checks import has_fake_permission
            if await has_fake_permission(bot, moderator, guild, "override_hierarchy"):
                return True
        except:
            pass

        # Role hierarchy
        mod_top = moderator.top_role.position
        target_top = target.top_role.position

        if mod_top <= target_top:
            return False

        # Bot hierarchy
        bot_member = guild.get_member(bot.user.id)
        if bot_member and bot_member.top_role.position <= target_top:
            return False

        return True

    @staticmethod
    async def check_with_error(bot, ctx, target, action_name="moderate"):
        """
        Check hierarchy and send error if failed.
        Returns True if can moderate, False otherwise.
        """
        can, error = await HierarchyCheck.can_moderate(bot, ctx.author, target, ctx.guild, action_name)
        if not can:
            await ctx.send(f"```\n{error}\n```", ephemeral=True)
            return False
        return True

    @staticmethod
    async def get_hierarchy_info(bot, guild, member):
        """
        Get detailed hierarchy information for a member.
        """
        info = {
            "member_id": member.id,
            "member_name": str(member),
            "is_guild_owner": member.id == guild.owner_id,
            "is_bot_owner": False,
            "is_bot": member.bot,
            "top_role_name": member.top_role.name,
            "top_role_position": member.top_role.position,
            "role_count": len(member.roles),
            "can_be_moderated": True,
            "reason": None
        }
        
        # Check bot owner
        try:
            app = await bot.application_info()
            if member.id == app.owner.id:
                info["is_bot_owner"] = True
                info["can_be_moderated"] = False
                info["reason"] = "Bot owner"
        except:
            pass
        
        if getattr(bot, 'owner_id', None) and member.id == bot.owner_id:
            info["is_bot_owner"] = True
            info["can_be_moderated"] = False
            info["reason"] = "Bot owner"
        
        if getattr(bot, 'owner_ids', None) and member.id in bot.owner_ids:
            info["is_bot_owner"] = True
            info["can_be_moderated"] = False
            info["reason"] = "Bot owner"
        
        # Check guild owner
        if info["is_guild_owner"] and not info["is_bot_owner"]:
            info["can_be_moderated"] = False
            info["reason"] = "Guild owner"
        
        # Check bot
        if info["is_bot"]:
            info["can_be_moderated"] = False
            info["reason"] = "Bot"
        
        return info

    @staticmethod
    async def get_role_position_difference(bot, moderator, target, guild):
        """
        Calculate the role position difference between two members.
        Returns positive if moderator is higher, negative if lower.
        """
        mod_pos = moderator.top_role.position
        target_pos = target.top_role.position
        
        mod_bot = guild.get_member(bot.user.id)
        bot_pos = mod_bot.top_role.position if mod_bot else 0
        
        return {
            "moderator_position": mod_pos,
            "target_position": target_pos,
            "bot_position": bot_pos,
            "difference": mod_pos - target_pos,
            "mod_higher": mod_pos > target_pos,
            "bot_higher_than_target": bot_pos > target_pos,
            "bot_higher_than_mod": bot_pos > mod_pos
        }


async def setup(bot):
    """This cog is just a utility module, no setup needed"""
    pass