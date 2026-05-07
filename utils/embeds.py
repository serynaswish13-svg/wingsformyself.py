import discord
from config import Colors
from datetime import datetime

class EmbedBuilder:
    @staticmethod
    def base(title=None, description=None, color=Colors.PRIMARY):
        return discord.Embed(title=title, description=description, color=color, timestamp=datetime.utcnow())

    @staticmethod
    def success(title, description=None):
        return EmbedBuilder.base(title=title, description=description, color=Colors.SUCCESS)

    @staticmethod
    def error(title, description=None):
        return EmbedBuilder.base(title=title, description=description, color=Colors.ERROR)

    @staticmethod
    def warning(title, description=None):
        return EmbedBuilder.base(title=title, description=description, color=Colors.WARNING)

    @staticmethod
    def info(title, description=None):
        return EmbedBuilder.base(title=title, description=description, color=Colors.INFO)

    @staticmethod
    def moderation(action, user, moderator, reason=None, duration=None):
        embed = EmbedBuilder.base(title=action.upper(), color=Colors.MODERATION)
        embed.add_field(name="User", value=f"{user.mention} ({user.id})", inline=True)
        embed.add_field(name="Moderator", value=moderator.mention, inline=True)
        if reason:
            embed.add_field(name="Reason", value=reason, inline=False)
        if duration:
            embed.add_field(name="Duration", value=duration, inline=False)
        embed.set_thumbnail(url=user.display_avatar.url)
        return embed