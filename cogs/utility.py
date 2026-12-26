import json
import os
import random
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord.ext import commands, tasks

from cogs.moderation import Duration
from config import Colors

DASHBOARD_URL = os.getenv("RENDER_EXTERNAL_URL") or "https://wingsformyself-py.onrender.com"
MAX_REMINDERS = 25
NO_PING = discord.AllowedMentions.none()


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def stamp(value, style: str = "R") -> str:
    """Discord timestamp from a stored UTC time, shown in each reader's own time zone."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return discord.utils.format_dt(value.replace(tzinfo=timezone.utc), style)


class Utility(commands.Cog):
    """Server info, activity stats, AFK, reminders, auto-publish and coins."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.send_reminders.start()
        self.count_voice.start()

    async def cog_unload(self):
        self.send_reminders.cancel()
        self.count_voice.cancel()

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        return True

    # ========== ACTIVITY ==========
    async def count(self, guild_id: int, user_id: int, column: str, amount: int):
        """column is 'messages' or 'voice_time', never user input."""
        await self.bot.db.execute(
            f"INSERT INTO user_stats (user_id, guild_id, {column}, last_active) VALUES (?, ?, ?, ?) "
            f"ON CONFLICT(user_id, guild_id) DO UPDATE SET {column} = {column} + excluded.{column}, "
            "last_active = excluded.last_active", (user_id, guild_id, amount, utc_now().isoformat()))

    @tasks.loop(seconds=60)
    async def count_voice(self):
        """A minute for everyone talking with someone. Sitting alone or deafened doesn't count."""
        for guild in self.bot.guilds:
            for channel in guild.voice_channels:
                if channel == guild.afk_channel:
                    continue
                people = [m for m in channel.members if not m.bot and m.voice and not m.voice.self_deaf]
                if len(people) >= 2:
                    for member in people:
                        await self.count(guild.id, member.id, "voice_time", 60)

    @count_voice.before_loop
    async def before_voice(self):
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild:
            return
        await self.publish(message)
        if message.author.bot:
            return
        await self.count(message.guild.id, message.author.id, "messages", 1)
        await self.handle_afk(message)

    async def handle_afk(self, message):
        gid = message.guild.id
        mine = await self.bot.db.fetchone(
            "SELECT since_time FROM afk_users WHERE user_id = ? AND guild_id = ?", (message.author.id, gid))
        if mine and utc_now() - datetime.fromisoformat(str(mine["since_time"])) > timedelta(seconds=5):
            await self.bot.db.execute(
                "DELETE FROM afk_users WHERE user_id = ? AND guild_id = ?", (message.author.id, gid))
            await message.channel.send(f"🍃 Welcome back {message.author.mention}, AFK removed.", delete_after=5)
        for user in message.mentions[:5]:
            if user.id == message.author.id:
                continue
            away = await self.bot.db.fetchone(
                "SELECT reason, since_time FROM afk_users WHERE user_id = ? AND guild_id = ?", (user.id, gid))
            if away:
                await message.channel.send(
                    f"💤 **{user.display_name}** is AFK: {away['reason']} ({stamp(away['since_time'])})"[:2000],
                    allowed_mentions=NO_PING)

    @commands.hybrid_command()
    async def afk(self, ctx, *, reason: str = "AFK"):
        """Tell people who ping you that you're away."""
        await self.bot.db.execute(
            "INSERT OR REPLACE INTO afk_users (user_id, guild_id, reason, since_time) VALUES (?, ?, ?, ?)",
            (ctx.author.id, ctx.guild.id, reason[:200], utc_now().isoformat()))
        await ctx.send(f"🍃 {ctx.author.mention} is AFK: {reason[:200]}", allowed_mentions=NO_PING)

    @commands.hybrid_command(aliases=["ms"])
    async def stats(self, ctx, user: Optional[discord.Member] = None):
        """Messages, voice time, level and rank."""
        user = user or ctx.author
        gid = ctx.guild.id
        row = await self.bot.db.fetchone(
            "SELECT messages, voice_time, last_active FROM user_stats WHERE guild_id = ? AND user_id = ?",
            (gid, user.id)) or {}
        level = await self.bot.db.fetchone(
            "SELECT level, xp FROM levels WHERE guild_id = ? AND user_id = ?", (gid, user.id))
        embed = discord.Embed(title=f"🍃 {user.display_name}", color=Colors.PRIMARY)
        embed.set_thumbnail(url=user.display_avatar.url)
        for name, column, value in (("💬 Messages", "messages", row.get("messages") or 0),
                                    ("🎙️ Voice", "voice_time", row.get("voice_time") or 0)):
            rank = 1 + await self.bot.db.fetchval(
                f"SELECT COUNT(*) FROM user_stats WHERE guild_id = ? AND {column} > ?", (gid, value))
            shown = f"{value:,}" if column == "messages" else f"{value // 3600}h {value % 3600 // 60}m"
            embed.add_field(name=name, value=f"{shown}\nRank #{rank}" if value else shown)
        embed.add_field(name="📈 Level", value=f"{level['level']} ({level['xp']} XP)" if level else "—")
        if row.get("last_active"):
            embed.add_field(name="Last active", value=stamp(row["last_active"]), inline=False)
        await ctx.send(embed=embed)

    @commands.hybrid_command()
    async def top(self, ctx, by: str = "messages"):
        """Top members by messages or voice."""
        column = {"messages": "messages", "voice": "voice_time"}.get(by.lower())
        if not column:
            return await ctx.send("❌ Use `top messages` or `top voice`.", ephemeral=True)
        rows = await self.bot.db.fetchall(
            f"SELECT user_id, {column} AS n FROM user_stats WHERE guild_id = ? AND {column} > 0 "
            "ORDER BY n DESC LIMIT 10", (ctx.guild.id,))
        lines = [f"**{i}.** <@{r['user_id']}> — " + (f"{r['n']:,}" if column == "messages"
                 else f"{r['n'] // 3600}h {r['n'] % 3600 // 60}m") for i, r in enumerate(rows, 1)]
        await ctx.send(embed=discord.Embed(title=f"🏆 Top by {by.lower()}", color=Colors.PRIMARY,
                                           description="\n".join(lines) or "No activity yet."))

    # ========== INFO ==========
    @commands.hybrid_command(name="si", aliases=["serverinfo"])
    async def serverinfo(self, ctx):
        """About this server."""
        g = ctx.guild
        embed = discord.Embed(title=g.name, color=Colors.PRIMARY, description=(
            f"Owner: <@{g.owner_id}>\nCreated: {discord.utils.format_dt(g.created_at, 'D')}\n"
            f"Members: {g.member_count:,}\nChannels: {len(g.text_channels)} text, {len(g.voice_channels)} voice\n"
            f"Roles: {len(g.roles)}\nBoosts: {g.premium_subscription_count or 0}"))
        if g.icon:
            embed.set_thumbnail(url=g.icon.url)
        await ctx.send(embed=embed)

    async def picture(self, ctx, title: str, asset):
        if not asset:
            return await ctx.send("❌ There isn't one set.", ephemeral=True)
        embed = discord.Embed(title=title, color=Colors.PRIMARY, url=asset.url)
        embed.set_image(url=asset.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="av", aliases=["avatar"])
    async def avatar(self, ctx, user: Optional[discord.User] = None):
        """Show someone's avatar."""
        user = user or ctx.author
        await self.picture(ctx, f"Avatar: {user.display_name}", user.display_avatar)

    @commands.hybrid_command()
    async def banner(self, ctx, user: Optional[discord.User] = None):
        """Show someone's banner."""
        user = await self.bot.fetch_user((user or ctx.author).id)
        await self.picture(ctx, f"Banner: {user.display_name}", user.banner)

    @commands.hybrid_command(name="sav", aliases=["serveravatar"])
    async def server_icon(self, ctx):
        """Show the server icon."""
        await self.picture(ctx, ctx.guild.name, ctx.guild.icon)

    @commands.hybrid_command(name="sbanner", aliases=["serverbanner"])
    async def server_banner(self, ctx):
        """Show the server banner."""
        await self.picture(ctx, ctx.guild.name, ctx.guild.banner)

    @commands.hybrid_command(aliases=["uio", "whois"])
    async def userinfo(self, ctx, user: Optional[discord.Member] = None):
        """About a member."""
        user = user or ctx.author
        embed = discord.Embed(title=str(user), color=user.color if user.color.value else Colors.PRIMARY)
        embed.set_thumbnail(url=user.display_avatar.url)
        embed.description = (f"ID: `{user.id}`\nAccount made: {discord.utils.format_dt(user.created_at, 'D')}\n"
                             f"Joined: {discord.utils.format_dt(user.joined_at, 'D') if user.joined_at else '?'}")
        roles = [r.mention for r in reversed(user.roles) if not r.is_default()]
        embed.add_field(name=f"Roles ({len(roles)})", value=" ".join(roles[:15]) or "None")
        await ctx.send(embed=embed)

    @commands.hybrid_command()
    async def dashboard(self, ctx):
        """Manage the server from your browser."""
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="Open dashboard", url=DASHBOARD_URL))
        await ctx.send("🍃 Settings for your server:", view=view)

    @commands.hybrid_command(name="embed")
    @commands.has_permissions(manage_messages=True)
    async def embed_command(self, ctx, *, json_input: str):
        """Post an embed from JSON."""
        try:
            await ctx.send(embed=discord.Embed.from_dict(json.loads(json_input)))
        except (ValueError, TypeError, KeyError, AttributeError, discord.HTTPException):
            await ctx.send('❌ That isn\'t valid embed JSON. Try `{"title": "Hi"}`.', ephemeral=True)

    # ========== AUTO-PUBLISH ==========
    async def publish_channels(self, guild_id: int) -> set:
        rows = await self.bot.db.fetchall(
            "SELECT setting, channel_id, value FROM guild_settings WHERE guild_id = ? "
            "AND setting IN ('autopublish', 'autopublish_channels')", (guild_id,))
        saved = {r["setting"]: r for r in rows}
        if "autopublish_channels" in saved:
            return {int(i) for i in saved["autopublish_channels"]["value"].split(",") if i.isdecimal()}
        return {saved["autopublish"]["channel_id"]} if "autopublish" in saved else set()

    async def publish(self, message):
        if getattr(message.channel, "type", None) != discord.ChannelType.news:
            return
        if message.channel.id in await self.publish_channels(message.guild.id):
            try:
                await message.publish()
            except discord.HTTPException as e:
                print(f"Auto-publish failed: {e}")

    @commands.hybrid_command()
    @commands.has_permissions(manage_messages=True)
    async def autopublish(self, ctx, channel: Optional[discord.TextChannel] = None):
        """Toggle auto-publishing in an announcement channel."""
        channel = channel or ctx.channel
        if not channel.is_news():
            return await ctx.send("❌ That isn't an announcement channel.", ephemeral=True)
        ids = await self.publish_channels(ctx.guild.id)
        ids ^= {channel.id}
        await self.bot.db.execute(
            "INSERT INTO guild_settings (guild_id, setting, value) VALUES (?, 'autopublish_channels', ?) "
            "ON CONFLICT(guild_id, setting) DO UPDATE SET value = excluded.value",
            (ctx.guild.id, ",".join(map(str, ids))))
        await ctx.send(f"✅ Auto-publish {'on' if channel.id in ids else 'off'} for {channel.mention}.",
                       ephemeral=True)

    # ========== REMINDERS ==========
    @commands.hybrid_command()
    async def remind(self, ctx, when: Duration, *, message: str = "Reminder"):
        """Remind yourself later, e.g. 30m or 2d."""
        count = await self.bot.db.fetchval(
            "SELECT COUNT(*) FROM reminders WHERE user_id = ? AND reminded = 0", (ctx.author.id,))
        if count >= MAX_REMINDERS:
            return await ctx.send(f"❌ You already have {MAX_REMINDERS} reminders.", ephemeral=True)
        due = utc_now() + timedelta(seconds=when)
        cursor = await self.bot.db.execute(
            "INSERT INTO reminders (user_id, channel_id, message, remind_at) VALUES (?, ?, ?, ?)",
            (ctx.author.id, ctx.channel.id, message[:1500], due.isoformat()))
        await ctx.send(f"⏰ Reminder #{cursor.lastrowid} set for {stamp(due, 'f')}.", ephemeral=True)

    @commands.hybrid_command()
    async def reminders(self, ctx, cancel: Optional[int] = None):
        """List your reminders, or cancel one by its number."""
        if cancel is not None:
            done = await self.bot.db.execute(
                "DELETE FROM reminders WHERE id = ? AND user_id = ? AND reminded = 0", (cancel, ctx.author.id))
            return await ctx.send("✅ Cancelled." if done.rowcount else "❌ No reminder with that number.",
                                  ephemeral=True)
        rows = await self.bot.db.fetchall(
            "SELECT id, message, remind_at FROM reminders WHERE user_id = ? AND reminded = 0 ORDER BY remind_at",
            (ctx.author.id,))
        lines = [f"**#{r['id']}** {stamp(r['remind_at'])}: {r['message'][:60]}" for r in rows[:MAX_REMINDERS]]
        await ctx.send("\n".join(lines)[:2000] or "No reminders.", ephemeral=True, allowed_mentions=NO_PING)

    @tasks.loop(seconds=10)
    async def send_reminders(self):
        rows = await self.bot.db.fetchall(
            "SELECT * FROM reminders WHERE reminded = 0 AND remind_at <= ?", (utc_now().isoformat(),))
        for row in rows:
            await self.bot.db.execute("UPDATE reminders SET reminded = 1 WHERE id = ?", (row["id"],))
            text = f"⏰ Reminder: {row['message']}"[:1900]
            try:
                user = self.bot.get_user(row["user_id"]) or await self.bot.fetch_user(row["user_id"])
                try:
                    await user.send(text)
                except discord.HTTPException:  # DMs closed
                    if channel := self.bot.get_channel(row["channel_id"]):
                        await channel.send(f"{user.mention} {text}", allowed_mentions=discord.AllowedMentions(
                            everyone=False, roles=False, users=True))
            except discord.HTTPException as e:
                print(f"Reminder {row['id']} failed: {e}")

    @send_reminders.before_loop
    async def before_reminders(self):
        await self.bot.wait_until_ready()

    # ========== COINS ==========
    async def account(self, ctx, user_id: int) -> dict:
        key = (user_id, ctx.guild.id)
        await self.bot.db.execute("INSERT OR IGNORE INTO economy (user_id, guild_id) VALUES (?, ?)", key)
        return await self.bot.db.fetchone("SELECT * FROM economy WHERE user_id = ? AND guild_id = ?", key)

    async def add(self, ctx, user_id: int, wallet: int = 0, bank: int = 0) -> bool:
        """Change balances in one step. Refuses if either would drop below zero."""
        await self.account(ctx, user_id)
        done = await self.bot.db.execute(
            "UPDATE economy SET wallet = wallet + ?, bank = bank + ? "
            "WHERE user_id = ? AND guild_id = ? AND wallet + ? >= 0 AND bank + ? >= 0",
            (wallet, bank, user_id, ctx.guild.id, wallet, bank))
        return done.rowcount == 1

    async def wait_left(self, ctx, column: str, hours: int) -> bool:
        """Cooldowns are saved, so restarts don't reset them. True if still waiting."""
        last = (await self.account(ctx, ctx.author.id))[column]
        ready = datetime.fromisoformat(str(last)) + timedelta(hours=hours) if last else None
        if ready and ready > utc_now():
            await ctx.send(f"⏳ Try again {stamp(ready)}.", ephemeral=True)
            return True
        return False

    @commands.hybrid_command(name="bal", aliases=["balance"])
    async def balance(self, ctx, user: Optional[discord.Member] = None):
        """Check coins."""
        user = user or ctx.author
        acc = await self.account(ctx, user.id)
        await ctx.send(f"🍃 **{user.display_name}**: {acc['wallet']:,} in wallet, {acc['bank']:,} in bank.")

    @commands.hybrid_command()
    async def daily(self, ctx):
        """Daily coins. Come back every day to grow a streak."""
        if await self.wait_left(ctx, "last_daily", 20):
            return
        acc = await self.account(ctx, ctx.author.id)
        last = acc["last_daily"]
        kept = last and utc_now() - datetime.fromisoformat(str(last)) < timedelta(hours=48)
        streak = (acc.get("streak") or 0) + 1 if kept else 1
        amount = random.randint(100, 300) + 25 * min(streak - 1, 14)
        await self.add(ctx, ctx.author.id, wallet=amount)
        await self.bot.db.execute(
            "UPDATE economy SET last_daily = ?, streak = ? WHERE user_id = ? AND guild_id = ?",
            (utc_now().isoformat(), streak, ctx.author.id, ctx.guild.id))
        await ctx.send(f"🍃 **+{amount}** coins. 🔥 Streak: {streak} day(s).")

    @commands.hybrid_command()
    async def work(self, ctx):
        """Earn coins once an hour."""
        if await self.wait_left(ctx, "last_work", 1):
            return
        amount = random.randint(50, 200)
        await self.add(ctx, ctx.author.id, wallet=amount)
        await self.bot.db.execute("UPDATE economy SET last_work = ? WHERE user_id = ? AND guild_id = ?",
                                  (utc_now().isoformat(), ctx.author.id, ctx.guild.id))
        await ctx.send(f"🍃 You worked and earned **{amount}** coins.")

    async def move(self, ctx, amount: str, source: str):
        """Move coins between wallet and bank."""
        have = (await self.account(ctx, ctx.author.id))[source]
        value = have if amount.lower() == "all" else int(amount) if amount.isdecimal() else 0
        sign = 1 if source == "wallet" else -1
        if value <= 0 or not await self.add(ctx, ctx.author.id, wallet=-sign * value, bank=sign * value):
            return await ctx.send(f"❌ You have {have:,} there. Use a number or `all`.", ephemeral=True)
        await ctx.send(f"🍃 {'Deposited' if sign == 1 else 'Withdrew'} **{value:,}** coins.")

    @commands.hybrid_command(aliases=["dep"])
    async def deposit(self, ctx, amount: str):
        """Put coins in the bank, safe from robbers."""
        await self.move(ctx, amount, "wallet")

    @commands.hybrid_command()
    async def withdraw(self, ctx, amount: str):
        """Take coins out of the bank."""
        await self.move(ctx, amount, "bank")

    @commands.hybrid_command()
    async def give(self, ctx, user: discord.Member, amount: commands.Range[int, 1]):
        """Give someone coins."""
        if user == ctx.author or user.bot:
            return await ctx.send("❌ Pick another person.", ephemeral=True)
        async with self.bot.db.transaction():
            paid = await self.add(ctx, ctx.author.id, wallet=-amount)
            if paid:
                await self.add(ctx, user.id, wallet=amount)
        await ctx.send(f"🍃 Gave **{amount:,}** coins to {user.display_name}." if paid
                       else "❌ You don't have that many in your wallet.", ephemeral=not paid)

    @commands.hybrid_command()
    @commands.cooldown(1, 7200, commands.BucketType.member)
    async def rob(self, ctx, user: discord.Member):
        """Try to steal from someone's wallet."""
        if user == ctx.author or user.bot:
            ctx.command.reset_cooldown(ctx)
            return await ctx.send("❌ Pick another person.", ephemeral=True)
        target = (await self.account(ctx, user.id))["wallet"]
        if target < 50:
            ctx.command.reset_cooldown(ctx)
            return await ctx.send("❌ They aren't carrying enough to rob.", ephemeral=True)
        if random.random() < 0.4:
            stolen = random.randint(10, min(100, target))
            async with self.bot.db.transaction():
                if await self.add(ctx, user.id, wallet=-stolen):
                    await self.add(ctx, ctx.author.id, wallet=stolen)
            return await ctx.send(f"🍃 You stole **{stolen}** coins from {user.display_name}!")
        fine = min(random.randint(20, 80), (await self.account(ctx, ctx.author.id))["wallet"])
        await self.add(ctx, ctx.author.id, wallet=-fine)
        await ctx.send(f"🚓 Caught! You were fined **{fine}** coins.")


async def setup(bot: commands.Bot):
    await bot.add_cog(Utility(bot))
