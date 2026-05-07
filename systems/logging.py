import discord
from systems.database import Database
from config import Colors
from datetime import datetime

class LoggingSystem:
    def __init__(self, bot):
        self.bot = bot

    async def _modlog_channel(self, guild_id):
        db = Database()
        config = await db.fetch("SELECT modlog_channel FROM guild_config WHERE guild_id=?", (guild_id,))
        await db.close()
        if config and config[0]:
            return self.bot.get_channel(config[0])
        return None

    async def log_mod_action(self, guild, action, user, moderator, reason=None, duration=None):
        ch = await self._modlog_channel(guild.id)
        if not ch:
            return

        embed = discord.Embed(color=self._action_color(action), timestamp=datetime.utcnow())
        embed.set_author(name=f"{action.upper()} | {user}")
        embed.add_field(name="User", value=f"{user.mention} ({user.id})")
        embed.add_field(name="Moderator", value=f"{moderator.mention} ({moderator.id})")
        if reason:
            embed.add_field(name="Reason", value=reason, inline=False)
        if duration:
            embed.add_field(name="Duration", value=duration, inline=False)
        embed.set_footer(text=f"Case #{await self._case_number(guild.id)}")
        await ch.send(embed=embed)

        db = Database()
        await db.execute("INSERT INTO modlogs (guild_id,user_id,moderator_id,action,reason,duration) VALUES (?,?,?,?,?,?)",
                         (guild.id, user.id, moderator.id, action, reason, duration))
        await db.close()

    async def log_event(self, guild, event_type, message, color=None):
        ch = await self._modlog_channel(guild.id)
        if not ch:
            return
        embed = discord.Embed(description=message, color=color or Colors.INFO, timestamp=datetime.utcnow())
        embed.set_author(name=event_type)
        await ch.send(embed=embed)

    async def log_error(self, guild, error_type, error_message, command=None, user=None):
        ch = await self._modlog_channel(guild.id)
        if not ch:
            return
        embed = discord.Embed(title=f"Error: {error_type}", description=f"```{error_message[:1900]}```", color=Colors.ERROR, timestamp=datetime.utcnow())
        if command:
            embed.add_field(name="Command", value=command)
        if user:
            embed.add_field(name="User", value=f"{user.mention} ({user.id})")
        await ch.send(embed=embed)
        print(f"[ERROR] [{guild.name}] {error_type}: {error_message}")

    async def log_voice(self, guild, user, channel, action):
        db = Database()
        await db.execute("INSERT INTO vc_logs (guild_id,user_id,channel_id,action) VALUES (?,?,?,?)",
                         (guild.id, user.id, channel.id, action))
        await db.close()
        ch = await self._modlog_channel(guild.id)
        if ch:
            embed = discord.Embed(description=f"{user.mention} {action} in {channel.mention}", color=Colors.VC, timestamp=datetime.utcnow())
            embed.set_author(name="Voice")
            await ch.send(embed=embed)

    async def log_webhook(self, guild, webhook, user, channel, content):
        db = Database()
        await db.execute("INSERT INTO webhook_logs (webhook_id,webhook_name,user_id,channel_id,message_content) VALUES (?,?,?,?,?)",
                         (webhook.id, webhook.name, user.id, channel.id, content[:1000] if content else None))
        await db.close()

    async def log_message_event(self, guild, event_type, message, before=None):
        ch = await self._modlog_channel(guild.id)
        if not ch:
            return
        if event_type == "delete":
            embed = discord.Embed(title="Message Deleted", color=Colors.WARNING, timestamp=datetime.utcnow())
            embed.add_field(name="Author", value=f"{message.author.mention} ({message.author.id})")
            embed.add_field(name="Channel", value=message.channel.mention)
            if message.content:
                embed.add_field(name="Content", value=message.content[:1024], inline=False)
        elif event_type == "edit" and before:
            embed = discord.Embed(title="Message Edited", color=Colors.INFO, timestamp=datetime.utcnow())
            embed.add_field(name="Author", value=f"{message.author.mention} ({message.author.id})")
            embed.add_field(name="Channel", value=message.channel.mention)
            embed.add_field(name="Before", value=before.content[:1024], inline=False)
            embed.add_field(name="After", value=message.content[:1024], inline=False)
        else:
            return
        await ch.send(embed=embed)

    async def log_form_submission(self, guild, form_name, user, responses, log_channel_id):
        ch = self.bot.get_channel(log_channel_id)
        if not ch:
            return
        embed = discord.Embed(title=f"Form: {form_name}", color=Colors.FORMS, timestamp=datetime.utcnow())
        embed.add_field(name="Submitted by", value=f"{user.mention} ({user.id})", inline=False)
        for i, (q, a) in enumerate(responses.items(), 1):
            embed.add_field(name=f"Q{i}: {q}", value=a[:1024] or "No answer", inline=False)
        embed.set_thumbnail(url=user.display_avatar.url)
        msg = await ch.send(embed=embed)
        await msg.add_reaction("+")
        await msg.add_reaction("-")
        return msg.id

    # --- helpers ---
    def _action_color(self, action):
        return {
            "ban": Colors.ERROR, "hardban": Colors.ERROR, "softban": Colors.WARNING,
            "kick": Colors.WARNING, "mute": Colors.INFO, "unmute": Colors.SUCCESS,
            "warn": Colors.WARNING, "jail": Colors.JAIL, "unjail": Colors.SUCCESS,
            "unban": Colors.SUCCESS, "timeout": Colors.INFO, "rmute": Colors.INFO,
            "imute": Colors.INFO
        }.get(action.lower(), Colors.PRIMARY)

    async def _case_number(self, guild_id):
        db = Database()
        count = await db.fetch("SELECT COUNT(*) FROM modlogs WHERE guild_id=?", (guild_id,))
        await db.close()
        return (count[0] if count else 0) + 1