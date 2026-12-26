"""Sticky messages that wait for chat to pause, can expire and can repost on a timer."""
import asyncio
import json
import time
from datetime import datetime, timezone
from typing import Optional

import discord
from discord.ext import commands, tasks

from cogs.moderation import Duration
from config import Colors

QUIET_SECONDS = 4   # repost once nobody has spoken for this long
MAX_WAIT = 20       # but don't wait longer than this in a busy channel


class StickyMessages(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.pending: dict = {}     # channel id -> task waiting to repost
        self.last_seen: dict = {}   # channel id -> time of the latest message
        self.locks: dict = {}

    async def cog_load(self):
        self.timer.start()

    async def cog_unload(self):
        self.timer.cancel()
        for task in self.pending.values():
            task.cancel()

    # ========== POSTING ==========
    def render(self, row: dict, guild: discord.Guild, channel) -> dict:
        now = datetime.now(timezone.utc)
        text = row["content"]
        for key, value in {"{server}": guild.name, "{membercount}": guild.member_count,
                           "{channel}": channel.mention, "{time}": discord.utils.format_dt(now, "t"),
                           "{date}": discord.utils.format_dt(now, "D")}.items():
            text = text.replace(key, str(value))
        if row["is_embed"]:
            try:
                data = json.loads(row["embed_json"] or "{}")
                data.setdefault("description", text[:4000])
                data.setdefault("color", Colors.PRIMARY)
                return {"embed": discord.Embed.from_dict(data)}
            except (ValueError, TypeError, AttributeError):
                pass
        return {"content": text[:2000]}

    async def repost(self, channel, row_id: int) -> bool:
        """Send the new copy first, then delete the old one, so it never just vanishes."""
        async with self.locks.setdefault(channel.id, asyncio.Lock()):
            # Read again: it may have been edited, removed or already reposted
            row = await self.bot.db.fetchone(
                "SELECT * FROM sticky_messages WHERE id = ? AND enabled = 1", (row_id,))
            if not row:
                return False
            try:
                new = await channel.send(allowed_mentions=discord.AllowedMentions.none(),
                                         **self.render(row, channel.guild, channel))
            except discord.HTTPException as e:
                print(f"Sticky {row_id} failed: {e}")
                return False
            await self.bot.db.execute("UPDATE sticky_messages SET last_message_id = ? WHERE id = ?",
                                      (new.id, row_id))
            await self.delete_post(channel, row["last_message_id"])
            return True

    async def delete_post(self, channel, message_id: Optional[int]):
        if channel and message_id:
            try:
                await channel.get_partial_message(message_id).delete()
            except discord.HTTPException:
                pass

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        channel = message.channel
        self.last_seen[channel.id] = time.monotonic()
        if channel.id in self.pending:
            return
        if await self.bot.db.fetchone(
                "SELECT 1 FROM sticky_messages WHERE channel_id = ? AND enabled = 1 AND interval = 0",
                (channel.id,)):
            if channel.id not in self.pending:
                self.pending[channel.id] = asyncio.create_task(self.wait_for_quiet(channel))

    async def wait_for_quiet(self, channel):
        started = time.monotonic()
        try:
            while True:
                now = time.monotonic()
                left = min(self.last_seen[channel.id] + QUIET_SECONDS, started + MAX_WAIT) - now
                if left <= 0:
                    break
                await asyncio.sleep(left)
        finally:
            # Cleared before posting, so a message arriving during the post schedules another
            self.pending.pop(channel.id, None)
        rows = await self.bot.db.fetchall(
            "SELECT id FROM sticky_messages WHERE channel_id = ? AND enabled = 1 AND interval = 0 ORDER BY id",
            (channel.id,))
        for row in rows:
            await self.repost(channel, row["id"])

    @tasks.loop(seconds=15)
    async def timer(self):
        expired = await self.bot.db.fetchall(
            "SELECT * FROM sticky_messages WHERE expires_at IS NOT NULL AND expires_at <= ?", (time.time(),))
        for row in expired:
            await self.delete_post(self.bot.get_channel(row["channel_id"]), row["last_message_id"])
            await self.bot.db.execute("DELETE FROM sticky_messages WHERE id = ?", (row["id"],))

        rows = await self.bot.db.fetchall("SELECT * FROM sticky_messages WHERE enabled = 1 AND interval > 0")
        for row in rows:
            channel = self.bot.get_channel(row["channel_id"])
            last = row["last_message_id"]
            if not channel or channel.last_message_id == last and last:
                continue  # already at the bottom
            if last and (discord.utils.utcnow() - discord.utils.snowflake_time(last)).total_seconds() < row["interval"]:
                continue
            await self.repost(channel, row["id"])

    @timer.before_loop
    async def before_timer(self):
        await self.bot.wait_until_ready()

    # ========== COMMANDS ==========
    async def get(self, ctx, sticky_id: int) -> Optional[dict]:
        row = await self.bot.db.fetchone(
            "SELECT * FROM sticky_messages WHERE id = ? AND guild_id = ?", (sticky_id, ctx.guild.id))
        channel = row and ctx.guild.get_channel_or_thread(row["channel_id"])
        if not row or channel and not channel.permissions_for(ctx.author).manage_messages:
            await ctx.send(f"❌ There's no sticky #{sticky_id} you can manage.", ephemeral=True)
            return None
        return row

    async def refresh(self, ctx, row: dict):
        channel = ctx.guild.get_channel_or_thread(row["channel_id"])
        if channel:
            await self.repost(channel, row["id"])

    @commands.hybrid_group(name="sticky", aliases=["st"], fallback="list", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    async def sticky(self, ctx, channel: discord.TextChannel = None):
        """List sticky messages."""
        rows = await self.bot.db.fetchall(
            "SELECT * FROM sticky_messages WHERE guild_id = ? ORDER BY channel_id, id", (ctx.guild.id,))
        lines = []
        for r in rows:
            if channel and r["channel_id"] != channel.id:
                continue
            notes = ["off"] if not r["enabled"] else []
            if r["interval"]:
                notes.append(f"every {r['interval']}s")
            if r["expires_at"]:
                notes.append(f"ends <t:{int(r['expires_at'])}:R>")
            extra = f" ({', '.join(notes)})" if notes else ""
            preview = r["content"][:60].replace("\n", " ")
            lines.append(f"**#{r['id']}** <#{r['channel_id']}>{extra}: {preview}")
        text = "\n".join(lines) or f"No stickies. Add one with `{ctx.clean_prefix}sticky add #channel text`."
        await ctx.send(embed=discord.Embed(title="📌 Sticky messages", description=text[:4000],
                                           color=Colors.PRIMARY), ephemeral=True)

    @sticky.command(name="add")
    async def add(self, ctx, channel: discord.TextChannel, *, message: commands.Range[str, 1, 2000]):
        """Keep a message at the bottom of a channel."""
        if not channel.permissions_for(ctx.author).manage_messages:
            return await ctx.send("❌ You can't manage messages in that channel.", ephemeral=True)
        cursor = await self.bot.db.execute(
            "INSERT INTO sticky_messages (guild_id, channel_id, content) VALUES (?, ?, ?)",
            (ctx.guild.id, channel.id, message))
        if not await self.repost(channel, cursor.lastrowid):
            await self.bot.db.execute("DELETE FROM sticky_messages WHERE id = ?", (cursor.lastrowid,))
            return await ctx.send(f"❌ I can't send messages in {channel.mention}.", ephemeral=True)
        await ctx.send(f"✅ Sticky #{cursor.lastrowid} added to {channel.mention}.", ephemeral=True)

    @sticky.command(name="edit")
    async def edit(self, ctx, sticky_id: int, *, message: commands.Range[str, 1, 2000]):
        """Change a sticky's text."""
        row = await self.get(ctx, sticky_id)
        if not row:
            return
        await self.bot.db.execute("UPDATE sticky_messages SET content = ? WHERE id = ?", (message, sticky_id))
        await self.refresh(ctx, row)
        await ctx.send("✅ Updated.", ephemeral=True)

    @sticky.command(name="box")
    async def box(self, ctx, sticky_id: int, *, title: str = None):
        """Switch a sticky between plain text and a boxed embed with an optional title."""
        row = await self.get(ctx, sticky_id)
        if not row:
            return
        boxed = 1 if title or not row["is_embed"] else 0
        data = json.dumps({"title": title[:256]}) if title else None
        await self.bot.db.execute(
            "UPDATE sticky_messages SET is_embed = ?, embed_json = ? WHERE id = ?", (boxed, data, sticky_id))
        await self.refresh(ctx, row)
        await ctx.send(f"✅ Box **{'on' if boxed else 'off'}**.", ephemeral=True)

    @sticky.command(name="interval")
    async def interval(self, ctx, sticky_id: int, seconds: commands.Range[int, 0, 86400]):
        """Repost on a timer instead of after messages. 0 turns the timer off."""
        if 0 < seconds < 60:
            return await ctx.send("❌ Use 60 seconds or more.", ephemeral=True)
        if await self.get(ctx, sticky_id):
            await self.bot.db.execute(
                "UPDATE sticky_messages SET interval = ? WHERE id = ?", (seconds, sticky_id))
            await ctx.send(f"✅ {f'Reposting every {seconds}s' if seconds else 'Timer off'}.", ephemeral=True)

    @sticky.command(name="expire")
    async def expire(self, ctx, sticky_id: int, after: Duration = None):
        """Remove a sticky automatically, e.g. after 2d. Leave empty to cancel."""
        if not await self.get(ctx, sticky_id):
            return
        ends = time.time() + after if after else None
        await self.bot.db.execute("UPDATE sticky_messages SET expires_at = ? WHERE id = ?", (ends, sticky_id))
        await ctx.send(f"✅ Ends <t:{int(ends)}:R>." if ends else "✅ It no longer expires.", ephemeral=True)

    @sticky.command(name="toggle")
    async def toggle(self, ctx, sticky_id: int):
        """Pause or resume a sticky."""
        row = await self.get(ctx, sticky_id)
        if not row:
            return
        state = 0 if row["enabled"] else 1
        await self.bot.db.execute("UPDATE sticky_messages SET enabled = ? WHERE id = ?", (state, sticky_id))
        if state:
            await self.refresh(ctx, row)
        else:
            await self.delete_post(ctx.guild.get_channel_or_thread(row["channel_id"]), row["last_message_id"])
        await ctx.send(f"✅ Sticky #{sticky_id} {'resumed' if state else 'paused'}.", ephemeral=True)

    @sticky.command(name="remove")
    async def remove(self, ctx, sticky_id: int):
        """Delete a sticky."""
        row = await self.get(ctx, sticky_id)
        if not row:
            return
        await self.bot.db.execute("DELETE FROM sticky_messages WHERE id = ?", (sticky_id,))
        await self.delete_post(ctx.guild.get_channel_or_thread(row["channel_id"]), row["last_message_id"])
        await ctx.send(f"✅ Sticky #{sticky_id} removed.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(StickyMessages(bot))
