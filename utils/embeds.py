import discord
from config import Colors, Emojis
from datetime import datetime

class EmbedBuilder:
    @staticmethod
    def base(title=None, description=None, color=Colors.PRIMARY):
        embed = discord.Embed(
            title=title,
            description=description,
            color=color,
            timestamp=datetime.utcnow()
        )
        return embed

    @staticmethod
    def success(title, description=None):
        embed = EmbedBuilder.base(
            title=f"{Emojis.CHECK} {title}",
            description=description,
            color=Colors.SUCCESS
        )
        return embed

    @staticmethod
    def error(title, description=None):
        embed = EmbedBuilder.base(
            title=f"{Emojis.CROSS} {title}",
            description=description,
            color=Colors.ERROR
        )
        return embed

    @staticmethod
    def warning(title, description=None):
        embed = EmbedBuilder.base(
            title=f"{Emojis.WARN} {title}",
            description=description,
            color=Colors.WARNING
        )
        return embed

    @staticmethod
    def info(title, description=None):
        embed = EmbedBuilder.base(
            title=f"{Emojis.INFO} {title}",
            description=description,
            color=Colors.INFO
        )
        return embed

    @staticmethod
    def moderation(action, user, moderator, reason=None, duration=None):
        emoji_map = {
            "ban": Emojis.BAN, "hardban": Emojis.BAN, "softban": Emojis.BAN,
            "kick": Emojis.KICK, "mute": Emojis.MUTE, "warn": Emojis.WARN,
            "jail": Emojis.JAIL, "unjail": Emojis.UNJAIL, "unban": Emojis.CHECK,
            "unmute": Emojis.CHECK
        }
        emoji = emoji_map.get(action, Emojis.BULLET)
        
        embed = EmbedBuilder.base(
            title=f"{emoji} {action.upper()}",
            color=Colors.MODERATION
        )
        embed.add_field(name="User", value=f"{user.mention} ({user.id})", inline=True)
        embed.add_field(name="Moderator", value=f"{moderator.mention}", inline=True)
        if reason:
            embed.add_field(name="Reason", value=reason, inline=False)
        if duration:
            embed.add_field(name="Duration", value=duration, inline=False)
        embed.set_thumbnail(url=user.display_avatar.url)
        return embed

    @staticmethod
    def modlog(action, user, moderator, reason=None, duration=None):
        embed = EmbedBuilder.moderation(action, user, moderator, reason, duration)
        embed.set_footer(text=f"User ID: {user.id} | {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')}")
        return embed

    @staticmethod
    def paginated_field(embed, name, value, inline=False):
        embed.add_field(name=name, value=value, inline=inline)
        return embed