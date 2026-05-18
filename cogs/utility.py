import discord
from discord.ext import commands
from discord.ui import Select, View, Button
from systems.database import Database
from datetime import datetime, timedelta
import asyncio
import time
import json
import random
import re
from typing import Optional, Dict, List, Any, Tuple

# ========== HELPER FUNCTIONS ==========
def safe_avatar_url(user) -> str:
    try:
        if user and user.display_avatar and user.display_avatar.url:
            return user.display_avatar.url
    except Exception:
        pass
    return "https://cdn.discordapp.com/embed/avatars/0.png"

def format_duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds}s"
    elif seconds < 3600:
        return f"{seconds // 60}m"
    elif seconds < 86400:
        return f"{seconds // 3600}h"
    else:
        return f"{seconds // 86400}d"

def format_date(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M UTC")

def parse_time(time_str: str) -> Optional[timedelta]:
    match = re.match(r'^(\d+)([smhdw])?$', time_str.lower())
    if not match:
        return None
    num = int(match.group(1))
    unit = match.group(2) or 'm'
    multipliers = {'s': 1, 'm': 60, 'h': 3600, 'd': 86400, 'w': 604800}
    return timedelta(seconds=num * multipliers.get(unit, 60))

try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2d8a4e
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c
        INFO = 0x5865f2
        ECONOMY = 0xf1c40f


# ========== STATS VIEWS ==========

class StatsSelect(Select):
    def __init__(self, user_id: int, guild_id: int):
        self.user_id = user_id
        self.guild_id = guild_id
        options = [
            discord.SelectOption(label="Overview", description="Total stats", emoji="📊"),
            discord.SelectOption(label="Messages", description="Message count", emoji="💬"),
            discord.SelectOption(label="Voice", description="Voice time", emoji="🎙️"),
            discord.SelectOption(label="Level", description="XP & level", emoji="📈"),
            discord.SelectOption(label="Leaderboard", description="Server ranks", emoji="🏆"),
        ]
        super().__init__(placeholder="Select a category...", options=options, custom_id="stats_select")

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message("❌ This menu is not for you.", ephemeral=True)
        cog = interaction.client.get_cog("Utility")
        if not cog:
            return
        if self.values[0] == "Overview":
            await cog._stats_embed(interaction, self.user_id, self.guild_id, "Overview", [])
        elif self.values[0] == "Messages":
            await cog._messages_stats(interaction, self.user_id, self.guild_id)
        elif self.values[0] == "Voice":
            await cog._voice_stats(interaction, self.user_id, self.guild_id)
        elif self.values[0] == "Level":
            await cog._level_stats(interaction, self.user_id, self.guild_id)
        elif self.values[0] == "Leaderboard":
            await cog._leaderboard_stats(interaction, self.guild_id)


class StatsView(View):
    def __init__(self, user_id: int, guild_id: int):
        super().__init__(timeout=120)
        self.add_item(StatsSelect(user_id, guild_id))
        self.user_id = user_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("❌ This menu is not for you.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True
        try:
            await self.message.edit(view=self)
        except Exception:
            pass


# ========== MAIN UTILITY COG ==========

class Utility(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.start_time = time.time()
        self.afk_recent: Dict[int, float] = {}
        self._reminder_task: Optional[asyncio.Task] = None
        self._voice_stats_task: Optional[asyncio.Task] = None

    async def cog_load(self):
        self._reminder_task = asyncio.create_task(self._check_reminders())
        self._voice_stats_task = asyncio.create_task(self._update_voice_stats())
        print("✅ Utility background tasks started")

    async def cog_unload(self):
        if self._reminder_task:
            self._reminder_task.cancel()
        if self._voice_stats_task:
            self._voice_stats_task.cancel()
        print("✅ Utility background tasks stopped")

    # ========== STATS HELPERS ==========
    
    async def _ensure_stats(self, user_id: int, guild_id: int):
        db = Database()
        try:
            exists = await db.fetchone(
                "SELECT 1 FROM user_stats WHERE user_id = ? AND guild_id = ?",
                (user_id, guild_id)
            )
            if not exists:
                await db.execute(
                    "INSERT INTO user_stats (user_id, guild_id, messages, voice_time, xp, level, last_active) VALUES (?, ?, 0, 0, 0, 1, ?)",
                    (user_id, guild_id, datetime.utcnow().isoformat())
                )
        finally:
            await db.close()

    async def _add_xp(self, user_id: int, guild_id: int, amount: int = 5):
        db = Database()
        try:
            await self._ensure_stats(user_id, guild_id)
            await db.execute(
                "UPDATE user_stats SET xp = xp + ?, last_active = ? WHERE user_id = ? AND guild_id = ?",
                (amount, datetime.utcnow().isoformat(), user_id, guild_id)
            )
            stats = await db.fetchone(
                "SELECT xp, level FROM user_stats WHERE user_id = ? AND guild_id = ?",
                (user_id, guild_id)
            )
            if stats:
                xp = stats['xp']
                level = stats['level']
                needed = 5 * (level ** 2) + 50 * level + 100
                if xp >= needed:
                    new_level = level + 1
                    await db.execute(
                        "UPDATE user_stats SET level = ?, xp = 0 WHERE user_id = ? AND guild_id = ?",
                        (new_level, user_id, guild_id)
                    )
                    act = self.bot.get_cog("Activity")
                    if act:
                        guild = self.bot.get_guild(guild_id)
                        member = guild.get_member(user_id) if guild else None
                        if member:
                            await act.check_member(member, "level", new_level)
        finally:
            await db.close()

    async def _add_message(self, user_id: int, guild_id: int):
        db = Database()
        try:
            await self._ensure_stats(user_id, guild_id)
            await db.execute(
                "UPDATE user_stats SET messages = messages + 1, last_active = ? WHERE user_id = ? AND guild_id = ?",
                (datetime.utcnow().isoformat(), user_id, guild_id)
            )
        finally:
            await db.close()
        await self._add_xp(user_id, guild_id, 10)

    async def _add_voice_time(self, user_id: int, guild_id: int, seconds: int):
        if seconds <= 0:
            return
        db = Database()
        try:
            await self._ensure_stats(user_id, guild_id)
            await db.execute(
                "UPDATE user_stats SET voice_time = voice_time + ?, last_active = ? WHERE user_id = ? AND guild_id = ?",
                (seconds, datetime.utcnow().isoformat(), user_id, guild_id)
            )
        finally:
            await db.close()
        await self._add_xp(user_id, guild_id, seconds // 30)

    async def _update_voice_stats(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                now = datetime.utcnow()
                sessions = await db.fetchall(
                    "SELECT user_id, guild_id, join_time FROM voice_sessions"
                )
                for session in sessions:
                    join_time = session['join_time']
                    join = datetime.fromisoformat(join_time) if isinstance(join_time, str) else join_time
                    elapsed = int((now - join).total_seconds())
                    if elapsed >= 60:
                        user_id = session['user_id']
                        guild_id = session['guild_id']
                        await self._add_voice_time(user_id, guild_id, elapsed)
                        await db.execute(
                            "UPDATE voice_sessions SET join_time = ? WHERE user_id = ? AND guild_id = ?",
                            (now.isoformat(), user_id, guild_id)
                        )
                await db.close()
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"Voice stats error: {e}")
            await asyncio.sleep(60)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        if member.bot:
            return
        db = Database()
        try:
            if after.channel and (not before.channel or before.channel != after.channel):
                existing = await db.fetchone(
                    "SELECT 1 FROM voice_sessions WHERE user_id = ? AND guild_id = ?",
                    (member.id, member.guild.id)
                )
                if not existing:
                    await db.execute(
                        "INSERT INTO voice_sessions (user_id, guild_id, channel_id, join_time) VALUES (?, ?, ?, ?)",
                        (member.id, member.guild.id, after.channel.id, datetime.utcnow().isoformat())
                    )
            elif before.channel and not after.channel:
                session = await db.fetchone(
                    "SELECT join_time FROM voice_sessions WHERE user_id = ? AND guild_id = ?",
                    (member.id, member.guild.id)
                )
                if session:
                    join_time = session['join_time']
                    join = datetime.fromisoformat(join_time) if isinstance(join_time, str) else join_time
                    elapsed = int((datetime.utcnow() - join).total_seconds())
                    if elapsed > 0:
                        await self._add_voice_time(member.id, member.guild.id, elapsed)
                    await db.execute(
                        "DELETE FROM voice_sessions WHERE user_id = ? AND guild_id = ?",
                        (member.id, member.guild.id)
                    )
        finally:
            await db.close()

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return

        if message.author.id in self.afk_recent:
            if time.time() - self.afk_recent[message.author.id] < 2:
                pass
            else:
                del self.afk_recent[message.author.id]

        db = Database()
        try:
            afk = await db.fetchone(
                "SELECT * FROM afk_users WHERE user_id = ? AND guild_id = ?",
                (message.author.id, message.guild.id)
            )
            if afk:
                await db.execute(
                    "DELETE FROM afk_users WHERE user_id = ? AND guild_id = ?",
                    (message.author.id, message.guild.id)
                )
                await message.channel.send(f"🍃 {message.author.mention} AFK removed.", delete_after=5)

            for mention in message.mentions:
                if mention.id == message.author.id:
                    continue
                afk_user = await db.fetchone(
                    "SELECT * FROM afk_users WHERE user_id = ? AND guild_id = ?",
                    (mention.id, message.guild.id)
                )
                if afk_user:
                    since_time = afk_user['since_time']
                    since = datetime.fromisoformat(since_time) if isinstance(since_time, str) else since_time
                    reason = afk_user['reason']
                    await message.channel.send(f"💤 {mention.mention} AFK: {reason} (since {format_date(since)})")
        finally:
            await db.close()

        await self._add_message(message.author.id, message.guild.id)

    # ========== STATS COMMANDS ==========
    
    @commands.hybrid_command(name="stats", aliases=["ms"])
    async def stats_cmd(self, ctx: commands.Context, user: discord.Member = None):
        target = user or ctx.author
        await self._ensure_stats(target.id, ctx.guild.id)
        view = StatsView(target.id, ctx.guild.id)
        embed = discord.Embed(
            title=f"🍃 {target.display_name}",
            description="Select a category from the dropdown.",
            color=Colors.PRIMARY
        )
        embed.set_thumbnail(url=safe_avatar_url(target))
        view.message = await ctx.send(embed=embed, view=view)

    async def _stats_embed(self, interaction: discord.Interaction, user_id: int, guild_id: int, title: str, fields: List[Tuple[str, str]]):
        embed = await self._build_stats_embed(user_id, guild_id, title, fields)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def _messages_stats(self, interaction: discord.Interaction, user_id: int, guild_id: int):
        db = Database()
        try:
            stats = await db.fetchone(
                "SELECT messages, last_active FROM user_stats WHERE user_id = ? AND guild_id = ?",
                (user_id, guild_id)
            )
            if not stats:
                embed = await self._build_stats_embed(user_id, guild_id, "Messages", [("💬 Total", "```0```")])
            else:
                messages = stats['messages']
                last_active = stats['last_active']
                last = "Never" if not last_active else format_date(datetime.fromisoformat(last_active) if isinstance(last_active, str) else last_active)
                embed = await self._build_stats_embed(user_id, guild_id, "Messages", [
                    ("💬 Total", f"```{messages:,}```"),
                    ("🕐 Last", f"```{last}```")
                ])
            await interaction.response.send_message(embed=embed, ephemeral=True)
        finally:
            await db.close()

    async def _voice_stats(self, interaction: discord.Interaction, user_id: int, guild_id: int):
        db = Database()
        try:
            stats = await db.fetchone(
                "SELECT voice_time FROM user_stats WHERE user_id = ? AND guild_id = ?",
                (user_id, guild_id)
            )
            if not stats or stats['voice_time'] == 0:
                embed = await self._build_stats_embed(user_id, guild_id, "Voice", [("🎙️ Time", "```0 hours```")])
            else:
                voice_time = stats['voice_time']
                hours = voice_time / 3600
                embed = await self._build_stats_embed(user_id, guild_id, "Voice", [
                    ("🎙️ Total", f"```{format_duration(voice_time)}```"),
                    ("📊 Hours", f"```{hours:.1f} hours```")
                ])
            await interaction.response.send_message(embed=embed, ephemeral=True)
        finally:
            await db.close()

    async def _level_stats(self, interaction: discord.Interaction, user_id: int, guild_id: int):
        db = Database()
        try:
            stats = await db.fetchone(
                "SELECT xp, level FROM user_stats WHERE user_id = ? AND guild_id = ?",
                (user_id, guild_id)
            )
            if not stats:
                embed = await self._build_stats_embed(user_id, guild_id, "Level", [
                    ("📈 Level", "```1```"),
                    ("✨ XP", "```0```")
                ])
            else:
                xp = stats['xp']
                level = stats['level']
                needed = 5 * (level ** 2) + 50 * level + 100
                progress = int((xp / needed) * 100)
                bar = "█" * (progress // 5) + "░" * (20 - (progress // 5))
                embed = await self._build_stats_embed(user_id, guild_id, "Level", [
                    ("📈 Level", f"```{level}```"),
                    ("✨ XP", f"```{xp} / {needed}```"),
                    ("📊 Progress", f"```{bar} {progress}%```")
                ])
            await interaction.response.send_message(embed=embed, ephemeral=True)
        finally:
            await db.close()

    async def _leaderboard_stats(self, interaction: discord.Interaction, guild_id: int):
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT user_id, messages, voice_time, level FROM user_stats WHERE guild_id = ? ORDER BY level DESC, xp DESC LIMIT 10",
                (guild_id,)
            )
            if not rows:
                return await interaction.response.send_message("❌ No stats yet.", ephemeral=True)
            embed = discord.Embed(title="🍃 Leaderboard", color=Colors.PRIMARY)
            for i, row in enumerate(rows, 1):
                user_id = row['user_id']
                messages = row['messages']
                voice_time = row['voice_time']
                level = row['level']
                member = interaction.guild.get_member(user_id)
                name = member.display_name if member else f"User {user_id}"
                voice_hours = voice_time / 3600
                medal = ["🥇", "🥈", "🥉"][i-1] if i <= 3 else f"{i}."
                embed.add_field(
                    name=f"{medal} {name} (Lv {level})",
                    value=f"```💬 {messages:,} msgs | 🎙️ {voice_hours:.1f}h```",
                    inline=False
                )
            await interaction.response.send_message(embed=embed, ephemeral=True)
        finally:
            await db.close()

    async def _build_stats_embed(self, user_id: int, guild_id: int, title: str, fields: List[Tuple[str, str]]) -> discord.Embed:
        guild = self.bot.get_guild(guild_id)
        member = guild.get_member(user_id) if guild else None
        embed = discord.Embed(
            title=f"🍃 {member.display_name if member else 'User'} - {title}",
            color=Colors.PRIMARY
        )
        for name, value in fields:
            embed.add_field(name=name, value=value, inline=False)
        embed.set_thumbnail(url=safe_avatar_url(member))
        return embed

    # ========== INFO COMMANDS ==========
    
    @commands.hybrid_command(name="si", aliases=["serverinfo"])
    async def serverinfo(self, ctx: commands.Context):
        g = ctx.guild
        embed = discord.Embed(color=Colors.PRIMARY, timestamp=datetime.utcnow())
        embed.set_author(name=f"🍃 {g.name}", icon_url=g.icon.url if g.icon else None)
        embed.add_field(name="👑 Owner", value=g.owner.mention if g.owner else "Unknown", inline=True)
        embed.add_field(name="📅 Created", value=format_date(g.created_at), inline=True)
        embed.add_field(name="👥 Members", value=f"```{g.member_count:,}```", inline=True)
        embed.add_field(name="📺 Channels", value=f"```{len(g.text_channels)} text / {len(g.voice_channels)} voice```", inline=True)
        embed.add_field(name="🎭 Roles", value=f"```{len(g.roles)}```", inline=True)
        embed.add_field(name="✨ Boosts", value=f"```{g.premium_subscription_count or 0}```", inline=True)
        if g.icon:
            embed.set_thumbnail(url=g.icon.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="av", aliases=["avatar"])
    async def avatar(self, ctx: commands.Context, user: discord.Member = None):
        target = user or ctx.author
        embed = discord.Embed(title=f"🍃 Avatar - {target.display_name}", color=Colors.PRIMARY)
        embed.set_image(url=safe_avatar_url(target))
        embed.set_footer(text=f"ID: {target.id}")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="sav", aliases=["serveravatar"])
    async def server_avatar(self, ctx: commands.Context):
        g = ctx.guild
        if not g.icon:
            return await ctx.send("❌ This server has no icon.", ephemeral=True)
        embed = discord.Embed(title=f"🍃 {g.name}", color=Colors.PRIMARY)
        embed.set_image(url=g.icon.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="banner")
    async def banner(self, ctx: commands.Context, user: discord.Member = None):
        target = user or ctx.author
        try:
            user_data = await self.bot.fetch_user(target.id)
            if not user_data.banner:
                return await ctx.send("❌ This user has no banner.", ephemeral=True)
            embed = discord.Embed(title=f"🍃 Banner - {target.display_name}", color=Colors.PRIMARY)
            embed.set_image(url=user_data.banner.url)
            await ctx.send(embed=embed)
        except Exception as e:
            await ctx.send(f"❌ Could not fetch banner: {e}", ephemeral=True)

    @commands.hybrid_command(name="sbanner", aliases=["serverbanner"])
    async def server_banner(self, ctx: commands.Context):
        g = ctx.guild
        if not g.banner:
            return await ctx.send("❌ This server has no banner.", ephemeral=True)
        embed = discord.Embed(title=f"🍃 {g.name}", color=Colors.PRIMARY)
        embed.set_image(url=g.banner.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="userinfo", aliases=["uio", "whois"])
    async def userinfo(self, ctx: commands.Context, user: discord.Member = None):
        target = user or ctx.author
        embed = discord.Embed(
            color=target.color if target.color.value != 0 else Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        embed.set_author(name=f"🍃 {target}", icon_url=safe_avatar_url(target))
        embed.add_field(name="ID", value=f"```{target.id}```", inline=True)
        embed.add_field(name="📅 Created", value=f"```{format_date(target.created_at)}```", inline=True)
        embed.add_field(name="📥 Joined", value=f"```{format_date(target.joined_at) if target.joined_at else 'Unknown'}```", inline=True)
        roles = [r.mention for r in target.roles[1:9]]
        embed.add_field(name="🎭 Roles", value=", ".join(roles) if roles else "None", inline=False)
        embed.set_thumbnail(url=safe_avatar_url(target))
        await ctx.send(embed=embed)

    # ========== UTILITY COMMANDS ==========
    
    @commands.hybrid_command(name="dashboard")
    async def dashboard(self, ctx: commands.Context):
        embed = discord.Embed(
            title="🍃 Dashboard",
            description="Manage your server from your browser.",
            color=Colors.PRIMARY
        )
        embed.add_field(name="Features", value="Prefix, leveling, automod, vanity, voice, modlogs", inline=False)
        view = View()
        view.add_item(Button(label="🌐 Open Dashboard", url="https://wingsformyself-py.onrender.com", style=discord.ButtonStyle.green))
        await ctx.send(embed=embed, view=view)

    # ========== AFK SYSTEM ==========
    
    @commands.hybrid_command(name="afk")
    async def afk(self, ctx: commands.Context, *, reason: str = "AFK"):
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO afk_users (user_id, guild_id, reason, since_time, original_nickname) VALUES (?, ?, ?, ?, ?)",
                (ctx.author.id, ctx.guild.id, reason, datetime.utcnow().isoformat(), ctx.author.nick or ctx.author.name)
            )
        finally:
            await db.close()
        self.afk_recent[ctx.author.id] = time.time()
        await ctx.send(f"🍃 {ctx.author.mention} is now AFK: {reason}")

    # ========== REMINDER SYSTEM ==========
    
    @commands.hybrid_command(name="remind")
    async def remind(self, ctx: commands.Context, time_str: str, *, message: str = "Reminder"):
        delta = parse_time(time_str)
        if not delta:
            return await ctx.send("❌ Invalid time. Use: 10s, 30m, 1h, 2d, 1w", ephemeral=True)
        remind_at = datetime.utcnow() + delta
        db = Database()
        try:
            await db.execute(
                "INSERT INTO reminders (user_id, channel_id, message, remind_at) VALUES (?, ?, ?, ?)",
                (ctx.author.id, ctx.channel.id, message, remind_at.isoformat())
            )
        finally:
            await db.close()
        await ctx.send(f"🍃 Reminder set for {time_str}.", ephemeral=True)

    async def _check_reminders(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                now = datetime.utcnow().isoformat()
                rows = await db.fetchall(
                    "SELECT * FROM reminders WHERE reminded = 0 AND remind_at <= ?",
                    (now,)
                )
                for row in rows:
                    user_id = row['user_id']
                    channel_id = row['channel_id']
                    message = row['message']
                    user = self.bot.get_user(user_id)
                    if user:
                        try:
                            await user.send(f"🍃 Reminder: {message}")
                        except Exception:
                            channel = self.bot.get_channel(channel_id)
                            if channel:
                                await channel.send(f"{user.mention} 🍃 Reminder: {message}")
                    await db.execute("UPDATE reminders SET reminded = 1 WHERE id = ?", (row['id'],))
                await db.close()
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"Reminder error: {e}")
            await asyncio.sleep(10)

    # ========== EMBED COMMAND ==========
    
    @commands.hybrid_command(name="embed")
    async def embed_builder(self, ctx: commands.Context, *, json_input: str):
        try:
            data = json.loads(json_input)
            embed = discord.Embed.from_dict(data)
            await ctx.send(embed=embed)
        except json.JSONDecodeError:
            await ctx.send("❌ Invalid JSON. Use proper JSON format.", ephemeral=True)
        except Exception as e:
            await ctx.send(f"❌ Error: {e}", ephemeral=True)

    # ========== AUTOPUBLISH ==========
    
    @commands.hybrid_command(name="autopublish")
    @commands.has_permissions(manage_messages=True)
    async def autopublish(self, ctx: commands.Context, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        if not target.is_news():
            return await ctx.send("❌ This is not an announcement channel.", ephemeral=True)
        db = Database()
        try:
            existing = await db.fetchone(
                "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'autopublish' AND channel_id = ?",
                (ctx.guild.id, target.id)
            )
            if existing:
                await db.execute(
                    "DELETE FROM guild_settings WHERE guild_id = ? AND setting = 'autopublish' AND channel_id = ?",
                    (ctx.guild.id, target.id)
                )
                await ctx.send(f"🍃 Auto-publish **disabled** for {target.mention}", ephemeral=True)
            else:
                await db.execute(
                    "INSERT INTO guild_settings (guild_id, setting, channel_id, value) VALUES (?, 'autopublish', ?, '1')",
                    (ctx.guild.id, target.id)
                )
                await ctx.send(f"🍃 Auto-publish **enabled** for {target.mention}", ephemeral=True)
        finally:
            await db.close()

    @commands.Cog.listener()
    async def on_message_autopublish(self, message: discord.Message):
        if message.guild and message.channel.is_news():
            db = Database()
            try:
                row = await db.fetchone(
                    "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'autopublish' AND channel_id = ?",
                    (message.guild.id, message.channel.id)
                )
                if row:
                    try:
                        await message.publish()
                    except Exception:
                        pass
            finally:
                await db.close()

    # ========== ECONOMY SYSTEM ==========
    
    async def _get_account(self, user_id: int, guild_id: int) -> Dict[str, Any]:
        db = Database()
        try:
            acc = await db.fetchone(
                "SELECT * FROM economy WHERE user_id = ? AND guild_id = ?",
                (user_id, guild_id)
            )
            if not acc:
                await db.execute(
                    "INSERT INTO economy (user_id, guild_id) VALUES (?, ?)",
                    (user_id, guild_id)
                )
                acc = await db.fetchone(
                    "SELECT * FROM economy WHERE user_id = ? AND guild_id = ?",
                    (user_id, guild_id)
                )
            return acc
        finally:
            await db.close()

    async def _update_balance(self, user_id: int, guild_id: int, wallet: int = None, bank: int = None):
        db = Database()
        try:
            if wallet is not None:
                await db.execute(
                    "UPDATE economy SET wallet = ? WHERE user_id = ? AND guild_id = ?",
                    (wallet, user_id, guild_id)
                )
            if bank is not None:
                await db.execute(
                    "UPDATE economy SET bank = ? WHERE user_id = ? AND guild_id = ?",
                    (bank, user_id, guild_id)
                )
        finally:
            await db.close()

    @commands.hybrid_command(name="bal", aliases=["balance"])
    async def balance(self, ctx: commands.Context, user: discord.Member = None):
        target = user or ctx.author
        acc = await self._get_account(target.id, ctx.guild.id)
        wallet = acc['wallet']
        bank = acc['bank']
        embed = discord.Embed(title=f"🍃 {target.display_name}'s Balance", color=Colors.ECONOMY)
        embed.add_field(name="💰 Wallet", value=f"```{wallet:,} coins```", inline=True)
        embed.add_field(name="🏦 Bank", value=f"```{bank:,} coins```", inline=True)
        embed.add_field(name="📊 Net Worth", value=f"```{wallet + bank:,} coins```", inline=True)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="daily")
    @commands.cooldown(1, 86400, commands.BucketType.user)
    async def daily(self, ctx: commands.Context):
        acc = await self._get_account(ctx.author.id, ctx.guild.id)
        wallet = acc['wallet']
        amount = random.randint(100, 300)
        await self._update_balance(ctx.author.id, ctx.guild.id, wallet=wallet + amount)
        db = Database()
        try:
            await db.execute(
                "UPDATE economy SET last_daily = ? WHERE user_id = ? AND guild_id = ?",
                (datetime.utcnow().isoformat(), ctx.author.id, ctx.guild.id)
            )
        finally:
            await db.close()
        await ctx.send(f"🍃 Daily reward: **+{amount}** coins!")

    @commands.hybrid_command(name="work")
    @commands.cooldown(1, 3600, commands.BucketType.user)
    async def work(self, ctx: commands.Context):
        acc = await self._get_account(ctx.author.id, ctx.guild.id)
        wallet = acc['wallet']
        amount = random.randint(50, 200)
        await self._update_balance(ctx.author.id, ctx.guild.id, wallet=wallet + amount)
        jobs = ["developer", "designer", "streamer", "moderator", "support agent", "content creator"]
        job = random.choice(jobs)
        await ctx.send(f"🍃 Worked as a **{job}** and earned **+{amount}** coins!")

    @commands.hybrid_command(name="deposit")
    async def deposit(self, ctx: commands.Context, amount: str):
        acc = await self._get_account(ctx.author.id, ctx.guild.id)
        wallet = acc['wallet']
        bank = acc['bank']
        if amount.lower() == "all":
            amt = wallet
        else:
            try:
                amt = int(amount)
            except ValueError:
                return await ctx.send("❌ Please provide a valid number or 'all'.", ephemeral=True)
        if amt <= 0:
            return await ctx.send("❌ Amount must be positive.", ephemeral=True)
        if amt > wallet:
            return await ctx.send(f"❌ You only have {wallet} coins in your wallet.", ephemeral=True)
        await self._update_balance(ctx.author.id, ctx.guild.id, wallet=wallet - amt, bank=bank + amt)
        await ctx.send(f"🍃 Deposited **{amt}** coins into your bank!")

    @commands.hybrid_command(name="withdraw")
    async def withdraw(self, ctx: commands.Context, amount: str):
        acc = await self._get_account(ctx.author.id, ctx.guild.id)
        wallet = acc['wallet']
        bank = acc['bank']
        if amount.lower() == "all":
            amt = bank
        else:
            try:
                amt = int(amount)
            except ValueError:
                return await ctx.send("❌ Please provide a valid number or 'all'.", ephemeral=True)
        if amt <= 0:
            return await ctx.send("❌ Amount must be positive.", ephemeral=True)
        if amt > bank:
            return await ctx.send(f"❌ You only have {bank} coins in your bank.", ephemeral=True)
        await self._update_balance(ctx.author.id, ctx.guild.id, wallet=wallet + amt, bank=bank - amt)
        await ctx.send(f"🍃 Withdrew **{amt}** coins from your bank!")

    @commands.hybrid_command(name="give")
    async def give(self, ctx: commands.Context, user: discord.Member, amount: int):
        if amount <= 0:
            return await ctx.send("❌ Amount must be positive.", ephemeral=True)
        if user.id == ctx.author.id:
            return await ctx.send("❌ You cannot give coins to yourself.", ephemeral=True)
        giver_acc = await self._get_account(ctx.author.id, ctx.guild.id)
        giver_wallet = giver_acc['wallet']
        if giver_wallet < amount:
            return await ctx.send(f"❌ You only have {giver_wallet} coins.", ephemeral=True)
        receiver_acc = await self._get_account(user.id, ctx.guild.id)
        receiver_wallet = receiver_acc['wallet']
        await self._update_balance(ctx.author.id, ctx.guild.id, wallet=giver_wallet - amount)
        await self._update_balance(user.id, ctx.guild.id, wallet=receiver_wallet + amount)
        await ctx.send(f"🍃 Gave **{amount}** coins to {user.mention}!")

    @commands.hybrid_command(name="rob")
    @commands.cooldown(1, 7200, commands.BucketType.user)
    async def rob(self, ctx: commands.Context, user: discord.Member):
        if user.id == ctx.author.id:
            return await ctx.send("❌ You cannot rob yourself.", ephemeral=True)
        target_acc = await self._get_account(user.id, ctx.guild.id)
        target_wallet = target_acc['wallet']
        if target_wallet < 50:
            return await ctx.send(f"❌ {user.mention} doesn't have enough coins to rob.", ephemeral=True)
        if random.random() < 0.4:
            stolen = random.randint(10, min(100, target_wallet))
            await self._update_balance(user.id, ctx.guild.id, wallet=target_wallet - stolen)
            robber_acc = await self._get_account(ctx.author.id, ctx.guild.id)
            robber_wallet = robber_acc['wallet']
            await self._update_balance(ctx.author.id, ctx.guild.id, wallet=robber_wallet + stolen)
            await ctx.send(f"🍃 Successfully robbed **{stolen}** coins from {user.mention}!")
        else:
            fine = random.randint(20, 80)
            robber_acc = await self._get_account(ctx.author.id, ctx.guild.id)
            robber_wallet = robber_acc['wallet']
            await self._update_balance(ctx.author.id, ctx.guild.id, wallet=max(0, robber_wallet - fine))
            await ctx.send(f"🍃 Caught! You were fined **{fine}** coins.")


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    await bot.add_cog(Utility(bot))
    print("✅ Utility cog loaded")