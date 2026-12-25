import io
from typing import Any, Dict, List, Optional, Union

import discord

from systems.database import Database

try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2b2d31
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c
        INFO = 0x5865f2
        JAIL = 0x9b59b6
        VC = 0x95a5a6
        FORMS = 0x3498db

ACTION_COLORS = {
    Colors.ERROR: ("ban", "hardban"),
    Colors.SUCCESS: ("unban", "unmute", "unjail", "channel_unmute", "voice_unmute", "role_add"),
    Colors.WARNING: ("softban", "kick", "warn", "channel_mute", "role_remove"),
    Colors.INFO: ("mute", "timeout", "rmute", "imute", "voice_mute", "nickname"),
    Colors.JAIL: ("jail",),
}


def block(text: Any, limit: int = 1024, language: str = "") -> str:
    """Put text in a code block that always fits Discord's limits."""
    text = str(text).replace("```", "`\u200b``")
    room = limit - len(language) - 8
    if len(text) > room:
        text = text[: room - 1] + "…"
    return f"```{language}\n{text}\n```"


def mention(user) -> str:
    return f"{user.mention} (`{user.id}`)"


def embed_for(color: int, **options) -> discord.Embed:
    return discord.Embed(color=color, timestamp=discord.utils.utcnow(), **options)


class LoggingSystem:
    """Sends moderation and event logs to each server's modlog channel."""

    def __init__(self, bot):
        self.bot = bot
        self._modlog_cache: Dict[int, int] = {}  # unused; kept so older cogs can still clear it

    async def setup(self):
        print("✅ Logging system ready")

    async def close(self):
        pass  # nothing is buffered, so there is nothing to flush

    # ---------- helpers ----------
    async def _channel(self, guild_id: int, kind: str = None):
        """The server's modlog channel, or None if unset or this log type is off."""
        # Read every time, so changing the modlog channel works immediately
        try:
            row = await Database().fetchone(
                "SELECT modlog_channel FROM guild_config WHERE guild_id = ?", (guild_id,))
            if kind and await Database().fetchval(
                    "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = ?",
                    (guild_id, f"log_{kind}")) == "0":
                return None
        except Exception as e:
            print(f"Could not read modlog channel: {e}")
            return None
        channel_id = row.get("modlog_channel") if row else None
        return self.bot.get_channel(channel_id) if channel_id else None

    async def _save(self, query: str, params: tuple):
        try:
            return await Database().execute(query, params)
        except Exception as e:
            print(f"Could not save log: {e}")
            return None

    async def _send(self, channel, embed: discord.Embed, **options) -> Optional[discord.Message]:
        if channel is None:
            return None
        try:
            return await channel.send(embed=embed, **options)
        except discord.HTTPException as e:
            print(f"Could not send log to #{channel}: {e}")
            return None

    # ---------- moderation ----------
    async def log_mod_action(self, guild: discord.Guild, action: str,
                             user: Union[discord.User, discord.Member],
                             moderator: Union[discord.User, discord.Member],
                             reason: str = None, duration: str = None) -> Optional[int]:
        """Record the action (even with no modlog channel) and return its case number."""
        saved = await self._save(
            "INSERT INTO modlogs (guild_id, user_id, moderator_id, action, reason, duration) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (guild.id, user.id, moderator.id, action, reason, duration))

        case, prior = None, 0
        if saved:
            db = Database()
            case = await db.fetchval(
                "SELECT COUNT(*) FROM modlogs WHERE guild_id = ? AND id <= ?", (guild.id, saved.lastrowid))
            prior = await db.fetchval(
                "SELECT COUNT(*) FROM modlogs WHERE guild_id = ? AND user_id = ? AND id < ?",
                (guild.id, user.id, saved.lastrowid))

        color = next((c for c, names in ACTION_COLORS.items() if action.lower() in names), Colors.PRIMARY)
        embed = embed_for(color)
        embed.set_author(name=f"{action.upper()} | {user}", icon_url=user.display_avatar.url)
        embed.add_field(name="User", value=mention(user))
        embed.add_field(name="Moderator", value=mention(moderator))
        embed.add_field(name="Case", value=f"#{case}" if case else "not saved")
        if reason:
            embed.add_field(name="Reason", value=block(reason), inline=False)
        if duration:
            embed.add_field(name="Duration", value=block(duration), inline=False)
        if prior:
            embed.add_field(name="History", value=f"⚠️ {prior} earlier action(s) against this user", inline=False)
        embed.set_footer(text=f"User ID: {user.id}")
        await self._send(await self._channel(guild.id, "mod"), embed)
        return case

    # ---------- general events and errors ----------
    async def log_event(self, guild: discord.Guild, event_type: str, message: str,
                        color: int = None, kind: str = None):
        embed = embed_for(color or Colors.INFO, description=message[:4000])
        embed.set_author(name=event_type[:256])
        await self._send(await self._channel(guild.id, kind), embed)

    async def log_system(self, event: str, details: dict):
        """Events about the bot itself, not any one server."""
        print(f"[SYSTEM] {event}: {details}")

    async def log_error(self, error_type: str, error_message: Any, guild_id: Any = None,
                        command: str = None, user: discord.User = None):
        """error_message can be text or an exception; guild_id can be an ID, ctx, or a label."""
        text = (f"{type(error_message).__name__}: {error_message}"
                if isinstance(error_message, BaseException) else str(error_message))
        source = guild_id
        if getattr(source, "guild", None):  # a ctx or message was passed
            command = command or getattr(getattr(source, "message", source), "content", None)
            user = user or getattr(source, "author", None)
            guild_id = source.guild.id
        print(f"[ERROR] [{source if isinstance(source, str) else guild_id}] {error_type}: {text}")
        if not isinstance(guild_id, int):
            return

        embed = embed_for(Colors.ERROR, title=f"❌ Error: {error_type}"[:256],
                          description=block(text, 2000, "py"))
        if command:
            embed.add_field(name="Command", value=block(command, 500), inline=False)
        if user:
            embed.add_field(name="User", value=mention(user), inline=False)
        await self._send(await self._channel(guild_id, "error"), embed)

    async def log_voice(self, guild: discord.Guild, user: discord.Member,
                        channel: discord.VoiceChannel, action: str):
        await self._save("INSERT INTO vc_logs (guild_id, user_id, channel_id, action) VALUES (?, ?, ?, ?)",
                         (guild.id, user.id, channel.id, action))
        embed = embed_for(Colors.VC, description=f"🎤 {user.mention} **{action}** {channel.mention}")
        embed.set_author(name="Voice Activity", icon_url=user.display_avatar.url)
        await self._send(await self._channel(guild.id, "voice"), embed)

    async def log_webhook(self, guild: discord.Guild, webhook: discord.Webhook, user: discord.User,
                          channel: discord.TextChannel, content: str):
        await self._save(
            "INSERT INTO webhook_logs (webhook_id, webhook_name, user_id, channel_id, message_content) "
            "VALUES (?, ?, ?, ?, ?)",
            (webhook.id, webhook.name, user.id, channel.id, content[:1000] if content else None))

    # ---------- messages ----------
    async def log_message_event(self, guild: discord.Guild, event_type: str,
                                message: discord.Message, before: discord.Message = None):
        if event_type == "edit":
            if before is None or before.content == message.content:  # link previews also fire edits
                return
        elif event_type != "delete":
            return
        channel = await self._channel(guild.id, "message")
        if channel is None:
            return

        deleted = event_type == "delete"
        embed = embed_for(Colors.WARNING if deleted else Colors.INFO,
                          title="🗑️ Message Deleted" if deleted else "✏️ Message Edited")
        embed.add_field(name="Author", value=mention(message.author))
        embed.add_field(name="Channel", value=message.channel.mention)

        if deleted:
            embed.add_field(name="Content", inline=False,
                            value=block(message.content) if message.content.strip() else "*No text content*")
            if message.attachments:
                files = "\n".join(f"📎 {a.filename}" for a in message.attachments[:5])
                embed.add_field(name="Attachments", value=block(files), inline=False)
            pinged = [m.mention for m in message.mentions if m.id != message.author.id and not m.bot]
            if pinged:
                embed.add_field(name="👻 Ghost ping", value=" ".join(pinged[:20]), inline=False)
        else:
            embed.add_field(name="Before", value=block(before.content or "No content"), inline=False)
            embed.add_field(name="After", value=block(message.content or "No content"), inline=False)
            embed.add_field(name="Jump", value=f"[Go to message]({message.jump_url})", inline=False)
            await self._save(
                "INSERT OR REPLACE INTO message_edits (channel_id, message_id, author_id, old_content, new_content) "
                "VALUES (?, ?, ?, ?, ?)",
                (message.channel.id, message.id, message.author.id, before.content, message.content))

        embed.set_footer(text=f"Message ID: {message.id}")
        await self._send(channel, embed)

    async def log_bulk_delete(self, guild: discord.Guild, channel: discord.TextChannel,
                              message_count: int, messages: List[discord.Message]):
        """One summary with a readable transcript of what was purged."""
        log_channel = await self._channel(guild.id, "message")
        if log_channel is None:
            return
        embed = embed_for(Colors.WARNING, title="🧹 Bulk Delete",
                          description=f"**{message_count}** messages deleted in {channel.mention}")
        options = {}
        if messages:
            lines = []
            for m in sorted(messages, key=lambda m: m.id):
                files = "".join(f" [file: {a.filename}]" for a in m.attachments)
                lines.append(f"[{m.created_at:%Y-%m-%d %H:%M} UTC] {m.author} ({m.author.id}): {m.content}{files}")
            data = "\n".join(lines).encode()
            options["file"] = discord.File(io.BytesIO(data), f"deleted-{channel.id}.txt")
        await self._send(log_channel, embed, **options)

    # ---------- forms ----------
    async def log_form_submission(self, guild: discord.Guild, form_name: str, user: discord.User,
                                  responses: Dict[str, str], log_channel_id: int) -> Optional[int]:
        channel = self.bot.get_channel(log_channel_id)
        embed = embed_for(Colors.FORMS, title=f"📝 Form: {form_name}"[:256])
        embed.add_field(name="Submitted by", value=mention(user), inline=False)
        for i, (question, answer) in enumerate(list(responses.items())[:10], 1):
            # 400 each keeps ten answers under Discord's 6000-character embed limit
            embed.add_field(name=f"Q{i}: {question[:100]}",
                            value=str(answer or "No answer")[:400], inline=False)
        if len(responses) > 10:
            embed.set_footer(text=f"+ {len(responses) - 10} more questions")
        embed.set_thumbnail(url=user.display_avatar.url)

        message = await self._send(channel, embed)
        if message is None:
            return None
        try:
            await message.add_reaction("✅")
            await message.add_reaction("❌")
        except discord.HTTPException:
            pass  # the submission was still posted
        return message.id

    # ---------- server changes ----------
    async def log_join_leave(self, guild: discord.Guild, member: discord.Member, event_type: str):
        joined = event_type == "join"
        embed = embed_for(Colors.SUCCESS if joined else Colors.ERROR,
                          title="🟢 📥 Member Joined" if joined else "🔴 📤 Member Left")
        embed.add_field(name="User", value=mention(member))
        age = discord.utils.format_dt(member.created_at, "R")
        embed.add_field(name="Account Created", value=age)
        if joined:
            embed.add_field(name="Member Count", value=f"`{guild.member_count}`")
        embed.set_thumbnail(url=member.display_avatar.url)
        await self._send(await self._channel(guild.id, "join"), embed)

    async def _log_change(self, guild, kind: str, title: str, event_type: str, moderator, fields: list):
        embed = embed_for(Colors.SUCCESS if event_type == "create" else Colors.ERROR, title=title)
        for name, value in fields:
            embed.add_field(name=name, value=value)
        if moderator:
            embed.add_field(name="Moderator", value=mention(moderator))
        await self._send(await self._channel(guild.id, kind), embed)

    async def log_channel_event(self, guild: discord.Guild, channel: discord.abc.GuildChannel,
                                event_type: str, moderator: discord.Member = None):
        title = "📝 Channel Created" if event_type == "create" else "🗑️ Channel Deleted"
        await self._log_change(guild, "channel", title, event_type, moderator, [
            ("Channel", f"{channel.mention} (`{channel.name}`)" if event_type == "create" else f"`{channel.name}`"),
            ("Type", type(channel).__name__.replace("Channel", "")),
            ("ID", f"`{channel.id}`")])

    async def log_role_event(self, guild: discord.Guild, role: discord.Role,
                             event_type: str, moderator: discord.Member = None):
        title = "🏷️ Role Created" if event_type == "create" else "🗑️ Role Deleted"
        await self._log_change(guild, "role", title, event_type, moderator, [
            ("Role", f"{role.mention} (`{role.name}`)" if event_type == "create" else f"`{role.name}`"),
            ("Color", str(role.color)),
            ("ID", f"`{role.id}`")])
