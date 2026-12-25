import json
import re
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands, tasks

from config import Colors

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
CLOCK = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")
GRACE = timedelta(hours=1)  # how late a timed message may still go out after downtime
MAX_PER_SERVER = 25


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def target_today(row: dict, now: datetime, zone: ZoneInfo) -> datetime:
    """Today's send time for a daily/weekly schedule, as naive UTC."""
    hour, minute = map(int, row["time"].split(":"))
    local = now.replace(tzinfo=timezone.utc).astimezone(zone)
    wanted = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return wanted.astimezone(timezone.utc).replace(tzinfo=None)


def is_due(row: dict, now: datetime, zone: ZoneInfo) -> bool:
    last = datetime.fromisoformat(str(row["last_run"])) if row["last_run"] else None
    kind, every = row["interval_type"] or "daily", row["interval_value"] or 1
    if kind in ("minutes", "hourly"):
        gap = timedelta(minutes=every) if kind == "minutes" else timedelta(hours=every)
        return last is None or now - last >= gap
    target = target_today(row, now, zone)
    if not target <= now < target + GRACE or (last and last >= target):
        return False
    today = DAYS[now.replace(tzinfo=timezone.utc).astimezone(zone).weekday()]
    return kind == "daily" or today in (row["days"] or "").split(",")


class ScheduledMessages(commands.Cog):
    """Messages that post themselves, in your server's time zone."""

    def __init__(self, bot):
        self.bot = bot
        self.last_sent = {}  # schedule id -> message id

    async def cog_load(self):
        self.send_due.start()

    async def cog_unload(self):
        self.send_due.cancel()

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        if not ctx.author.guild_permissions.manage_guild:
            raise commands.MissingPermissions(["manage_guild"])
        return True

    async def zone(self, guild_id: int) -> ZoneInfo:
        row = await self.bot.db.fetchone(
            "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'timezone'", (guild_id,))
        try:
            return ZoneInfo(row["value"] if row else "UTC")
        except Exception:
            return ZoneInfo("UTC")

    async def find(self, ctx, schedule_id: int) -> Optional[dict]:
        row = await self.bot.db.fetchone(
            "SELECT * FROM scheduled_messages WHERE id = ? AND guild_id = ?", (schedule_id, ctx.guild.id))
        if not row:
            await ctx.send("❌ No schedule with that ID.", ephemeral=True)
        return row

    # ========== SENDING ==========
    async def deliver(self, row: dict, channel) -> discord.Message:
        guild, now = channel.guild, datetime.now(await self.zone(channel.guild.id))
        text = row["content"]
        for key, value in {"{server}": guild.name, "{membercount}": guild.member_count,
                           "{time}": now.strftime("%I:%M %p"), "{date}": now.strftime("%B %d, %Y")}.items():
            text = text.replace(key, str(value))
        if row["is_embed"]:
            return await channel.send(embed=discord.Embed.from_dict(json.loads(text)))
        author = guild.get_member(row["created_by"])
        may_ping = bool(author and channel.permissions_for(author).mention_everyone)
        return await channel.send(text[:2000], allowed_mentions=discord.AllowedMentions(
            everyone=may_ping, roles=may_ping, users=True))

    @tasks.loop(seconds=30)
    async def send_due(self):
        now = utc_now()
        for row in await self.bot.db.fetchall("SELECT * FROM scheduled_messages WHERE active = 1"):
            guild = self.bot.get_guild(row["guild_id"])
            if not guild:
                continue
            try:
                if not is_due(row, now, await self.zone(guild.id)):
                    continue
                channel = guild.get_channel(row["channel_id"])
                if not channel:
                    await self.bot.db.execute("UPDATE scheduled_messages SET active = 0 WHERE id = ?", (row["id"],))
                    continue
                # Marked first, so a failing send isn't retried every 30 seconds
                await self.bot.db.execute(
                    "UPDATE scheduled_messages SET last_run = ? WHERE id = ?", (now.isoformat(), row["id"]))
                repeating = row["interval_type"] in ("minutes", "hourly")
                if repeating and channel.last_message_id and channel.last_message_id == self.last_sent.get(row["id"]):
                    continue  # nobody has spoken since last time: don't stack copies
                self.last_sent[row["id"]] = (await self.deliver(row, channel)).id
            except Exception as e:  # one bad schedule must not stop the rest
                print(f"[SCHEDULER] #{row['id']} failed: {e}")

    @send_due.before_loop
    async def before_send(self):
        await self.bot.wait_until_ready()

    # ========== COMMANDS ==========
    @commands.hybrid_group(name="schedule", aliases=["sched"], fallback="list")
    async def schedule(self, ctx):
        """Show scheduled messages."""
        rows = await self.bot.db.fetchall(
            "SELECT * FROM scheduled_messages WHERE guild_id = ? ORDER BY id", (ctx.guild.id,))
        zone, p = await self.zone(ctx.guild.id), ctx.clean_prefix
        embed = discord.Embed(title="📅 Scheduled messages", color=Colors.PRIMARY, description=(
            f"Time zone: **{zone.key}**\nAdd one with `{p}schedule daily #channel 09:00 Good morning!`\n"
            f"Other kinds: `weekly`, `hourly`, `minutes`"))
        for row in rows[:MAX_PER_SERVER]:
            kind, every = row["interval_type"], row["interval_value"]
            when = {"daily": f"daily at {row['time']}", "weekly": f"{row['days']} at {row['time']}",
                    "hourly": f"every {every}h", "minutes": f"every {every}m"}.get(kind, kind)
            embed.add_field(name=f"{'▶️' if row['active'] else '⏸️'} #{row['id']} • {when}"[:256], inline=False,
                            value=f"<#{row['channel_id']}> {row['content'][:80]}")
        await ctx.send(embed=embed, ephemeral=True)

    async def add(self, ctx, channel, kind, message, clock="00:00", every=1, days=""):
        if not channel.permissions_for(ctx.author).send_messages:
            return await ctx.send("❌ You can't post in that channel.", ephemeral=True)
        count = await self.bot.db.fetchval(
            "SELECT COUNT(*) FROM scheduled_messages WHERE guild_id = ?", (ctx.guild.id,))
        if count >= MAX_PER_SERVER:
            return await ctx.send(f"❌ Limit of {MAX_PER_SERVER} schedules reached.", ephemeral=True)
        is_embed = 0
        if message.lstrip().startswith("{") and message.rstrip().endswith("}"):
            try:
                if not len(discord.Embed.from_dict(json.loads(message))):
                    raise ValueError("the embed is empty")
                is_embed = 1
            except Exception as e:
                if '"' in message:  # it was meant to be JSON, not a {server} placeholder
                    return await ctx.send(f"❌ Bad embed JSON: {e}", ephemeral=True)
        last_run = None
        if kind in ("daily", "weekly"):
            now = utc_now()
            row = {"time": clock}
            if target_today(row, now, await self.zone(ctx.guild.id)) <= now:
                last_run = now.isoformat()  # today's time has passed: start next time
        cursor = await self.bot.db.execute(
            "INSERT INTO scheduled_messages (guild_id, channel_id, content, time, is_embed, active, days, "
            "created_by, interval_type, interval_value, last_run) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)",
            (ctx.guild.id, channel.id, message, clock, is_embed, days, ctx.author.id, kind, every, last_run))
        await ctx.send(f"✅ Schedule #{cursor.lastrowid} added for {channel.mention}. "
                       f"Preview it with `{ctx.clean_prefix}schedule test {cursor.lastrowid}`.", ephemeral=True)

    async def clock(self, ctx, text: str) -> Optional[str]:
        match = CLOCK.fullmatch(text)
        if match:
            return f"{int(match[1]):02d}:{match[2]}"
        await ctx.send("❌ Use 24-hour time, like 09:00 or 18:30.", ephemeral=True)

    @schedule.command(name="daily")
    async def daily(self, ctx, channel: discord.TextChannel, time: str, *, message: str):
        """Send every day at a time."""
        if clock := await self.clock(ctx, time):
            await self.add(ctx, channel, "daily", message, clock=clock)

    @schedule.command(name="weekly")
    async def weekly(self, ctx, channel: discord.TextChannel, time: str, days: str, *, message: str):
        """Send on certain days, e.g. monday,friday."""
        names = [d.strip().lower() for d in days.split(",") if d.strip()]
        full = [next((day for day in DAYS if len(n) >= 3 and day.startswith(n)), None) for n in names]
        if not full or None in full:
            return await ctx.send("❌ Days look like `monday,friday` or `mon,fri`.", ephemeral=True)
        if clock := await self.clock(ctx, time):
            await self.add(ctx, channel, "weekly", message, clock=clock, days=",".join(full))

    @schedule.command(name="hourly")
    async def hourly(self, ctx, channel: discord.TextChannel, hours: commands.Range[int, 1, 168], *, message: str):
        """Send every few hours."""
        await self.add(ctx, channel, "hourly", message, every=hours)

    @schedule.command(name="minutes")
    async def minutes(self, ctx, channel: discord.TextChannel, minutes: commands.Range[int, 5, 720], *,
                      message: str):
        """Send every few minutes (5 or more)."""
        await self.add(ctx, channel, "minutes", message, every=minutes)

    @schedule.command(name="timezone")
    async def set_timezone(self, ctx, name: str):
        """Set the time zone, e.g. America/Chicago."""
        try:
            ZoneInfo(name)
        except Exception:
            return await ctx.send("❌ Use a name like `America/Chicago` or `Europe/London`.", ephemeral=True)
        await self.bot.db.execute(
            "INSERT INTO guild_settings (guild_id, setting, value) VALUES (?, 'timezone', ?) "
            "ON CONFLICT(guild_id, setting) DO UPDATE SET value = excluded.value", (ctx.guild.id, name))
        await ctx.send(f"✅ Times are now {name}. It's {datetime.now(ZoneInfo(name)):%H:%M} there.", ephemeral=True)

    @schedule.command(name="test")
    async def test(self, ctx, schedule_id: int):
        """Preview a scheduled message here, without pinging."""
        if row := await self.find(ctx, schedule_id):
            row = {**row, "created_by": 0}
            await self.deliver(row, ctx.channel)
            if ctx.interaction:
                await ctx.send("✅ Preview sent.", ephemeral=True)

    @schedule.command(name="toggle")
    async def toggle(self, ctx, schedule_id: int):
        """Pause or resume a schedule."""
        if row := await self.find(ctx, schedule_id):
            await self.bot.db.execute(
                "UPDATE scheduled_messages SET active = ? WHERE id = ?", (0 if row["active"] else 1, schedule_id))
            await ctx.send(f"✅ #{schedule_id} {'paused' if row['active'] else 'resumed'}.", ephemeral=True)

    @schedule.command(name="remove")
    async def remove(self, ctx, schedule_id: int):
        """Delete a schedule."""
        if await self.find(ctx, schedule_id):
            await self.bot.db.execute("DELETE FROM scheduled_messages WHERE id = ?", (schedule_id,))
            await ctx.send(f"✅ Removed #{schedule_id}.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(ScheduledMessages(bot))
