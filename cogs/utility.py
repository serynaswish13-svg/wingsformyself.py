import discord
from discord.ext import commands
from discord.ui import Select, View, Button, Modal, TextInput
from systems.database import Database
from utils.formatters import format_duration, format_date, parse_time
from config import Colors
from datetime import datetime, timedelta
import asyncio, time, json, random
from collections import deque

# ========== STATS SYSTEM ==========
# Tables needed:
# CREATE TABLE IF NOT EXISTS user_stats (
#     user_id INTEGER, guild_id INTEGER, 
#     messages INTEGER DEFAULT 0, 
#     voice_time INTEGER DEFAULT 0,  -- in seconds
#     xp INTEGER DEFAULT 0,
#     level INTEGER DEFAULT 1,
#     last_active TIMESTAMP,
#     PRIMARY KEY (user_id, guild_id)
# )
# 
# CREATE TABLE IF NOT EXISTS voice_sessions (
#     user_id INTEGER, guild_id INTEGER, 
#     channel_id INTEGER, join_time TIMESTAMP,
#     PRIMARY KEY (user_id, guild_id)
# )

class StatsSelect(Select):
    def __init__(self, user_id, guild_id):
        self.user_id = user_id
        self.guild_id = guild_id
        options = [
            discord.SelectOption(label="📊 Overview", description="Total stats summary", emoji="📊"),
            discord.SelectOption(label="💬 Messages", description="Message count & activity", emoji="💬"),
            discord.SelectOption(label="🎙️ Voice", description="Voice time & activity", emoji="🎙️"),
            discord.SelectOption(label="📈 Level", description="XP & level progress", emoji="📈"),
            discord.SelectOption(label="🏆 Leaderboard", description="Server rankings", emoji="🏆"),
        ]
        super().__init__(placeholder="🍃 Select stats category...", options=options)

    async def callback(self, interaction):
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message("Not your menu.", ephemeral=True)
        
        cog = interaction.client.get_cog("Utility")
        if not cog: return
        
        if self.values[0] == "📊 Overview":
            await cog.stats(interaction, self.user_id, self.guild_id)
        elif self.values[0] == "💬 Messages":
            await cog.messages_stats(interaction, self.user_id, self.guild_id)
        elif self.values[0] == "🎙️ Voice":
            await cog.voice_stats(interaction, self.user_id, self.guild_id)
        elif self.values[0] == "📈 Level":
            await cog.level_stats(interaction, self.user_id, self.guild_id)
        elif self.values[0] == "🏆 Leaderboard":
            await cog.leaderboard_stats(interaction, self.guild_id)

class StatsView(View):
    def __init__(self, user_id, guild_id):
        super().__init__(timeout=120)
        self.add_item(StatsSelect(user_id, guild_id))

class HelpSelect(Select):
    def __init__(self, categories, bot):
        self.categories = categories
        self.bot = bot
        options = [discord.SelectOption(label=name) for name in categories.keys()]
        super().__init__(placeholder="🍃 Choose a category...", options=options)

    async def callback(self, interaction):
        cat = self.values[0]
        cat_data = self.categories[cat]
        embed = discord.Embed(title=f"🍃 {cat}", description=cat_data['description'], color=cat_data['color'])
        for cmd, desc, usage in cat_data['commands']:
            embed.add_field(name=f"`,,{cmd}` — {desc}", value=usage, inline=False)
        await interaction.response.edit_message(embed=embed, view=self.view)

class HelpView(View):
    def __init__(self, categories, bot):
        super().__init__(timeout=120)
        self.add_item(HelpSelect(categories, bot))

class SnipeView(View):
    def __init__(self, messages, user):
        super().__init__(timeout=60)
        self.messages = messages
        self.user = user
        self.index = 0
        self.update_buttons()

    def update_buttons(self):
        self.children[0].disabled = self.index == 0
        self.children[1].disabled = self.index == len(self.messages)-1

    def build_embed(self, idx):
        msg = self.messages[idx]
        embed = discord.Embed(description=msg.get('content') or "*No text*", timestamp=msg['timestamp'], color=Colors.PRIMARY)
        embed.set_author(name=msg['author'].display_name, icon_url=msg['author'].display_avatar.url)
        if msg.get('attachments'): embed.set_image(url=msg['attachments'][0])
        embed.set_footer(text=f"🍃 Snipe {idx+1}/{len(self.messages)}")
        return embed

    @discord.ui.button(label="◀", style=discord.ButtonStyle.gray)
    async def prev(self, interaction, button):
        if interaction.user != self.user: return await interaction.response.send_message("Not yours.", ephemeral=True)
        self.index -= 1; self.update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.index), view=self)

    @discord.ui.button(label="▶", style=discord.ButtonStyle.gray)
    async def next(self, interaction, button):
        if interaction.user != self.user: return await interaction.response.send_message("Not yours.", ephemeral=True)
        self.index += 1; self.update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.index), view=self)

class ESnipeView(View):
    def __init__(self, messages, user):
        super().__init__(timeout=60)
        self.messages = messages; self.user = user; self.index = 0
        self.update_buttons()

    def update_buttons(self):
        self.children[0].disabled = self.index == 0
        self.children[1].disabled = self.index == len(self.messages)-1

    def build_embed(self, idx):
        msg = self.messages[idx]
        embed = discord.Embed(timestamp=msg['timestamp'], color=Colors.WARNING)
        embed.set_author(name=msg['author'].display_name, icon_url=msg['author'].display_avatar.url)
        embed.add_field(name="Before", value=msg['before'][:1024] or "None", inline=False)
        embed.add_field(name="After", value=msg['after'][:1024] or "None", inline=False)
        embed.set_footer(text=f"🍃 Edit snipe {idx+1}/{len(self.messages)}")
        return embed

    @discord.ui.button(label="◀", style=discord.ButtonStyle.gray)
    async def prev(self, interaction, button):
        if interaction.user != self.user: return await interaction.response.send_message("Not yours.", ephemeral=True)
        self.index -= 1; self.update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.index), view=self)

    @discord.ui.button(label="▶", style=discord.ButtonStyle.gray)
    async def next(self, interaction, button):
        if interaction.user != self.user: return await interaction.response.send_message("Not yours.", ephemeral=True)
        self.index += 1; self.update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.index), view=self)

class Utility(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.reminder_task = bot.loop.create_task(self.check_reminders())
        self.stats_task = bot.loop.create_task(self.update_voice_stats())
        self.start_time = time.time()
        self.afk_recent = {}

    async def cog_unload(self):
        self.reminder_task.cancel()
        self.stats_task.cancel()

    # ========== STATS SYSTEM ==========
    async def ensure_stats(self, user_id, guild_id):
        db = Database()
        exists = await db.fetch("SELECT 1 FROM user_stats WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        if not exists:
            await db.execute("INSERT INTO user_stats (user_id, guild_id, messages, voice_time, xp, level, last_active) VALUES (?,?,0,0,0,1,?)", 
                           (user_id, guild_id, datetime.utcnow().isoformat()))
        await db.close()

    async def add_xp(self, user_id, guild_id, amount=5):
        db = Database()
        await self.ensure_stats(user_id, guild_id)
        await db.execute("UPDATE user_stats SET xp = xp + ?, last_active = ? WHERE user_id=? AND guild_id=?", 
                        (amount, datetime.utcnow().isoformat(), user_id, guild_id))
        
        # Check level up
        stats = await db.fetch("SELECT xp, level FROM user_stats WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        if stats:
            xp = stats['xp']
            level = stats['level']
            needed = 5 * (level ** 2) + 50 * level + 100
            if xp >= needed:
                new_level = level + 1
                await db.execute("UPDATE user_stats SET level = ?, xp = 0 WHERE user_id=? AND guild_id=?", (new_level, user_id, guild_id))
                # Check activity roles
                act = self.bot.get_cog("Activity")
                if act:
                    guild = self.bot.get_guild(guild_id)
                    member = guild.get_member(user_id) if guild else None
                    if member:
                        await act.check_member(member, "level", new_level)
        await db.close()

    async def add_message(self, user_id, guild_id):
        db = Database()
        await self.ensure_stats(user_id, guild_id)
        await db.execute("UPDATE user_stats SET messages = messages + 1, last_active = ? WHERE user_id=? AND guild_id=?", 
                        (datetime.utcnow().isoformat(), user_id, guild_id))
        await db.close()
        await self.add_xp(user_id, guild_id, 10)  # 10 XP per message

    async def add_voice_time(self, user_id, guild_id, seconds):
        db = Database()
        await self.ensure_stats(user_id, guild_id)
        await db.execute("UPDATE user_stats SET voice_time = voice_time + ?, last_active = ? WHERE user_id=? AND guild_id=?", 
                        (seconds, datetime.utcnow().isoformat(), user_id, guild_id))
        await db.close()
        await self.add_xp(user_id, guild_id, seconds // 30)  # 1 XP per 30 seconds

    async def update_voice_stats(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                sessions = await db.fetchall("SELECT user_id, guild_id, join_time FROM voice_sessions")
                now = datetime.utcnow()
                for session in sessions:
                    join = datetime.fromisoformat(session['join_time']) if isinstance(session['join_time'], str) else session['join_time']
                    elapsed = int((now - join).total_seconds())
                    if elapsed >= 60:  # Update every minute
                        await self.add_voice_time(session['user_id'], session['guild_id'], elapsed)
                        await db.execute("UPDATE voice_sessions SET join_time = ? WHERE user_id=? AND guild_id=?", 
                                       (now.isoformat(), session['user_id'], session['guild_id']))
                await db.close()
            except Exception as e:
                print(f"Voice stats error: {e}")
            await asyncio.sleep(60)

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild: return
        
        # AFK check
        if message.author.id in self.afk_recent:
            if time.time() - self.afk_recent[message.author.id] < 2:
                pass
            else:
                del self.afk_recent[message.author.id]
        
        db = Database()
        afk = await db.fetch("SELECT * FROM afk_users WHERE user_id=? AND guild_id=?", (message.author.id, message.guild.id))
        if afk:
            await db.execute("DELETE FROM afk_users WHERE user_id=? AND guild_id=?", (message.author.id, message.guild.id))
            await db.close()
            await message.channel.send(f"🍃 Welcome back {message.author.mention}, AFK removed.", delete_after=5)
            return
        
        # Mention AFK users
        for m in message.mentions:
            if m.id == message.author.id: continue
            afk_u = await db.fetch("SELECT * FROM afk_users WHERE user_id=? AND guild_id=?", (m.id, message.guild.id))
            if afk_u:
                since = datetime.fromisoformat(afk_u[3]) if isinstance(afk_u[3], str) else afk_u[3]
                await message.channel.send(f"💤 {m.mention} is AFK: {afk_u[2]} (since {format_date(since)})")
        await db.close()
        
        # Add message to stats
        await self.add_message(message.author.id, message.guild.id)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if member.bot: return
        
        db = Database()
        
        # User joined a voice channel
        if after.channel and (not before.channel or before.channel != after.channel):
            existing = await db.fetch("SELECT 1 FROM voice_sessions WHERE user_id=? AND guild_id=?", (member.id, member.guild.id))
            if not existing:
                await db.execute("INSERT INTO voice_sessions (user_id, guild_id, channel_id, join_time) VALUES (?,?,?,?)",
                               (member.id, member.guild.id, after.channel.id, datetime.utcnow().isoformat()))
        
        # User left voice channel
        elif before.channel and not after.channel:
            session = await db.fetch("SELECT join_time FROM voice_sessions WHERE user_id=? AND guild_id=?", (member.id, member.guild.id))
            if session:
                join = datetime.fromisoformat(session[0]) if isinstance(session[0], str) else session[0]
                elapsed = int((datetime.utcnow() - join).total_seconds())
                if elapsed > 0:
                    await self.add_voice_time(member.id, member.guild.id, elapsed)
                await db.execute("DELETE FROM voice_sessions WHERE user_id=? AND guild_id=?", (member.id, member.guild.id))
        
        await db.close()

    # ========== STATS COMMANDS ==========
    @commands.hybrid_command(name="stats", aliases=["uio"])
    async def stats(self, ctx, user: discord.Member = None):
        """Show user stats with interactive menu"""
        target = user or ctx.author
        await self.ensure_stats(target.id, ctx.guild.id)
        view = StatsView(target.id, ctx.guild.id)
        embed = discord.Embed(title=f"🍃 {target.display_name}'s Stats", color=Colors.PRIMARY)
        embed.description = "Select a category from the dropdown below."
        embed.set_footer(text="Page will timeout after 2 minutes")
        embed.set_thumbnail(url=target.display_avatar.url)
        await ctx.send(embed=embed, view=view)

    async def stats_embed(self, user_id, guild_id, title, fields):
        guild = self.bot.get_guild(guild_id)
        member = guild.get_member(user_id) if guild else None
        embed = discord.Embed(title=f"🍃 {member.display_name if member else 'User'} - {title}", color=Colors.PRIMARY)
        for name, value in fields:
            embed.add_field(name=name, value=value, inline=False)
        embed.set_thumbnail(url=member.display_avatar.url if member else None)
        return embed

    async def messages_stats(self, interaction, user_id, guild_id):
        db = Database()
        stats = await db.fetch("SELECT messages, last_active FROM user_stats WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        await db.close()
        
        if not stats:
            embed = await self.stats_embed(user_id, guild_id, "Messages", [("Messages", "0")])
        else:
            last_active = "Never" if not stats['last_active'] else format_date(datetime.fromisoformat(stats['last_active']) if isinstance(stats['last_active'], str) else stats['last_active'])
            embed = await self.stats_embed(user_id, guild_id, "Messages", [
                ("💬 Total Messages", f"{stats['messages']:,}"),
                ("🕐 Last Active", last_active)
            ])
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def voice_stats(self, interaction, user_id, guild_id):
        db = Database()
        stats = await db.fetch("SELECT voice_time FROM user_stats WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        await db.close()
        
        if not stats or stats['voice_time'] == 0:
            embed = await self.stats_embed(user_id, guild_id, "Voice", [("🎙️ Voice Time", "0 hours")])
        else:
            hours = stats['voice_time'] / 3600
            embed = await self.stats_embed(user_id, guild_id, "Voice", [
                ("🎙️ Total Voice Time", format_duration(stats['voice_time'])),
                ("📊 Hours", f"{hours:.1f} hours")
            ])
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def level_stats(self, interaction, user_id, guild_id):
        db = Database()
        stats = await db.fetch("SELECT xp, level FROM user_stats WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        await db.close()
        
        if not stats:
            embed = await self.stats_embed(user_id, guild_id, "Level", [("Level", "1"), ("XP", "0")])
        else:
            needed = 5 * (stats['level'] ** 2) + 50 * stats['level'] + 100
            progress = int((stats['xp'] / needed) * 100)
            bar = "█" * (progress // 5) + "░" * (20 - (progress // 5))
            embed = await self.stats_embed(user_id, guild_id, "Level", [
                ("📈 Level", str(stats['level'])),
                ("✨ XP", f"{stats['xp']} / {needed}"),
                ("📊 Progress", f"`{bar}` {progress}%")
            ])
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def leaderboard_stats(self, interaction, guild_id):
        db = Database()
        rows = await db.fetchall("""
            SELECT user_id, messages, voice_time, level 
            FROM user_stats 
            WHERE guild_id=? 
            ORDER BY level DESC, xp DESC 
            LIMIT 10
        """, (guild_id,))
        await db.close()
        
        if not rows:
            return await interaction.response.send_message("No stats yet.", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Server Leaderboard", color=Colors.PRIMARY)
        for i, row in enumerate(rows, 1):
            member = interaction.guild.get_member(row['user_id'])
            name = member.display_name if member else f"User {row['user_id']}"
            voice_hours = row['voice_time'] / 3600
            embed.add_field(
                name=f"{i}. {name} (Lv {row['level']})",
                value=f"💬 {row['messages']:,} msgs | 🎙️ {voice_hours:.1f}h",
                inline=False
            )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="si")
    async def serverinfo(self, ctx):
        """Server information"""
        g = ctx.guild
        embed = discord.Embed(color=Colors.PRIMARY, timestamp=datetime.utcnow())
        embed.set_author(name=g.name, icon_url=g.icon.url if g.icon else None)
        embed.add_field(name="👑 Owner", value=g.owner.mention if g.owner else "Unknown")
        embed.add_field(name="📅 Created", value=format_date(g.created_at))
        embed.add_field(name="👥 Members", value=g.member_count)
        embed.add_field(name="💬 Channels", value=f"{len(g.text_channels)} text / {len(g.voice_channels)} voice")
        embed.add_field(name="🎭 Roles", value=len(g.roles))
        embed.add_field(name="🚀 Boosts", value=g.premium_subscription_count or 0)
        embed.set_thumbnail(url=g.icon.url if g.icon else None)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="av", aliases=["avatar"])
    async def avatar(self, ctx, user: discord.Member = None):
        """Show user avatar"""
        target = user or ctx.author
        embed = discord.Embed(title=f"🍃 {target.display_name}'s Avatar", color=Colors.PRIMARY)
        embed.set_image(url=target.display_avatar.url)
        embed.set_footer(text=f"ID: {target.id}")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="sav")
    async def server_avatar(self, ctx):
        """Show server avatar/icon"""
        g = ctx.guild
        if not g.icon:
            return await ctx.send("This server has no icon.", ephemeral=True)
        embed = discord.Embed(title=f"🍃 {g.name}", color=Colors.PRIMARY)
        embed.set_image(url=g.icon.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="banner")
    async def banner(self, ctx, user: discord.Member = None):
        """Show user banner"""
        target = user or ctx.author
        user_data = await self.bot.fetch_user(target.id)
        
        if not user_data.banner:
            return await ctx.send(f"{target.mention} has no banner set.", ephemeral=True)
        
        embed = discord.Embed(title=f"🍃 {target.display_name}'s Banner", color=Colors.PRIMARY)
        embed.set_image(url=user_data.banner.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="sbanner")
    async def server_banner(self, ctx):
        """Show server banner"""
        g = ctx.guild
        if not g.banner:
            return await ctx.send("This server has no banner.", ephemeral=True)
        
        embed = discord.Embed(title=f"🍃 {g.name}", color=Colors.PRIMARY)
        embed.set_image(url=g.banner.url)
        await ctx.send(embed=embed)

    # ========== OTHER UTILITY COMMANDS ==========
    @commands.hybrid_command(name="ping")
    async def ping(self, ctx):
        await ctx.send(f"🍃 Pong! {round(self.bot.latency*1000)}ms")

    @commands.hybrid_command(name="uptime")
    async def uptime(self, ctx):
        await ctx.send(f"🍃 Uptime: {format_duration(int(time.time()-self.start_time))}")

    @commands.hybrid_command(name="dashboard")
    async def dashboard(self, ctx):
        embed = discord.Embed(
            title="🍃 WingsForMyself Dashboard",
            description="Manage your server from your browser.",
            color=0x2d8a4e
        )
        embed.add_field(name="Features", value="Prefix, leveling, automod, vanity, voice, modlogs & more", inline=False)
        embed.set_footer(text="wingsformyself-py.onrender.com")
        view = View(timeout=300)
        view.add_item(Button(label="Open Dashboard", url="https://wingsformyself-py.onrender.com", style=discord.ButtonStyle.green))
        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(name="userinfo", aliases=["ui"])
    async def userinfo(self, ctx, user: discord.Member = None):
        t = user or ctx.author
        embed = discord.Embed(color=t.color if t.color != discord.Color.default() else Colors.PRIMARY)
        embed.set_author(name=str(t), icon_url=t.display_avatar.url)
        embed.add_field(name="ID", value=t.id)
        embed.add_field(name="Created", value=format_date(t.created_at))
        embed.add_field(name="Joined", value=format_date(t.joined_at) if t.joined_at else "Unknown")
        embed.add_field(name="Roles", value=", ".join([r.mention for r in t.roles[1:10]]) or "None")
        embed.set_thumbnail(url=t.display_avatar.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="invite")
    async def invite(self, ctx):
        await ctx.send(f"🍃 Invite: {discord.utils.oauth_url(self.bot.user.id, permissions=discord.Permissions(administrator=True))}")

    @commands.hybrid_command(name="afk")
    async def afk(self, ctx, *, reason: str = "AFK"):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO afk_users (user_id,guild_id,reason,since_time,original_nickname) VALUES (?,?,?,?,?)",
                         (ctx.author.id, ctx.guild.id, reason, datetime.utcnow().isoformat(), ctx.author.nick or ctx.author.name))
        await db.close()
        self.afk_recent[ctx.author.id] = time.time()
        await ctx.send(f"🍃 {ctx.author.mention} is now AFK: {reason}")

    @commands.hybrid_command(name="remind")
    async def remind(self, ctx, time_str: str, *, msg: str = "Reminder!"):
        parsed = parse_time(time_str)
        if not parsed: return await ctx.send("Invalid time. Use: 10m, 1h, 2d", ephemeral=True)
        db = Database()
        await db.execute("INSERT INTO reminders (user_id,channel_id,message,remind_at) VALUES (?,?,?,?)",
                         (ctx.author.id, ctx.channel.id, msg, (datetime.utcnow()+parsed).isoformat()))
        await db.close()
        await ctx.send(f"🍃 Reminder set for {time_str}.", ephemeral=True)

    async def check_reminders(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                rows = await db.fetchall("SELECT * FROM reminders WHERE reminded=0 AND remind_at<=?", (datetime.utcnow().isoformat(),))
                for r in rows:
                    user = self.bot.get_user(r[1])
                    if user:
                        try:
                            await user.send(f"🍃 Reminder: {r[3]}")
                        except:
                            ch = self.bot.get_channel(r[2])
                            if ch:
                                await ch.send(f"{user.mention} 🍃 Reminder: {r[3]}")
                    await db.execute("UPDATE reminders SET reminded=1 WHERE id=?", (r[0],))
                await db.close()
            except:
                pass
            await asyncio.sleep(10)

    @commands.hybrid_command(name="snipe")
    async def snipe(self, ctx, channel: discord.TextChannel = None):
        ch = channel or ctx.channel
        cache = getattr(self.bot, 'snipe_cache', {})
        if ch.id not in cache or not cache[ch.id]:
            return await ctx.send("Nothing to snipe.", ephemeral=True)
        view = SnipeView(cache[ch.id], ctx.author)
        await ctx.send(embed=view.build_embed(0), view=view)

    @commands.hybrid_command(name="es")
    async def es(self, ctx, channel: discord.TextChannel = None):
        ch = channel or ctx.channel
        cache = getattr(self.bot, 'esnipe_cache', {})
        if ch.id not in cache or not cache[ch.id]:
            return await ctx.send("Nothing to edit-snipe.", ephemeral=True)
        view = ESnipeView(cache[ch.id], ctx.author)
        await ctx.send(embed=view.build_embed(0), view=view)

    @commands.hybrid_command(name="clearsnipe")
    @commands.has_permissions(manage_messages=True)
    async def clearsnipe(self, ctx, channel: discord.TextChannel = None):
        ch = channel or ctx.channel
        cache = getattr(self.bot, 'snipe_cache', {})
        if ch.id in cache:
            del cache[ch.id]
            await ctx.send("🍃 Snipes cleared.", ephemeral=True)
        else:
            await ctx.send("No snipes to clear.", ephemeral=True)

    @commands.hybrid_command(name="embed")
    async def embed_builder(self, ctx, *, json_input: str):
        try:
            data = json.loads(json_input)
            await ctx.send(embed=discord.Embed.from_dict(data))
        except:
            await ctx.send("Invalid JSON. Use valid embed structure.", ephemeral=True)

    @commands.hybrid_command(name="autopublish")
    @commands.has_permissions(manage_messages=True)
    async def autopublish(self, ctx, channel: discord.TextChannel = None):
        ch = channel or ctx.channel
        if not ch.is_news():
            return await ctx.send("Not an announcement channel.", ephemeral=True)
        db = Database()
        row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='autopublish' AND channel_id=?", (ctx.guild.id, ch.id))
        if row:
            await db.execute("DELETE FROM guild_settings WHERE guild_id=? AND setting='autopublish' AND channel_id=?", (ctx.guild.id, ch.id))
            await ctx.send("🍃 Auto-publish disabled.", ephemeral=True)
        else:
            await db.execute("INSERT INTO guild_settings (guild_id,setting,channel_id,value) VALUES (?,?,?,?)", (ctx.guild.id, "autopublish", ch.id, "1"))
            await ctx.send("🍃 Auto-publish enabled.", ephemeral=True)
        await db.close()

    @commands.Cog.listener()
    async def on_message_autopublish(self, message):
        if message.guild and message.channel.is_news():
            db = Database()
            row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='autopublish' AND channel_id=?", (message.guild.id, message.channel.id))
            if row:
                try:
                    await message.publish()
                except:
                    pass
            await db.close()

    # ========== ECONOMY ==========
    async def get_account(self, uid, gid):
        db = Database()
        acc = await db.fetch("SELECT * FROM economy WHERE user_id=? AND guild_id=?", (uid, gid))
        if not acc:
            await db.execute("INSERT INTO economy (user_id,guild_id) VALUES (?,?)", (uid, gid))
            acc = await db.fetch("SELECT * FROM economy WHERE user_id=? AND guild_id=?", (uid, gid))
        await db.close()
        return acc

    async def update_balance(self, uid, gid, wallet=None, bank=None):
        db = Database()
        if wallet is not None:
            await db.execute("UPDATE economy SET wallet=? WHERE user_id=? AND guild_id=?", (wallet, uid, gid))
        if bank is not None:
            await db.execute("UPDATE economy SET bank=? WHERE user_id=? AND guild_id=?", (bank, uid, gid))
        await db.close()

    @commands.hybrid_command(name="bal")
    async def bal(self, ctx, user: discord.Member = None):
        u = user or ctx.author
        acc = await self.get_account(u.id, ctx.guild.id)
        embed = discord.Embed(title=f"🍃 {u.display_name}'s Balance", color=Colors.ECONOMY)
        embed.add_field(name="Wallet", value=f"{acc['wallet']:,} coins")
        embed.add_field(name="Bank", value=f"{acc['bank']:,} coins")
        embed.add_field(name="Net Worth", value=f"{acc['wallet'] + acc['bank']:,} coins")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="daily")
    @commands.cooldown(1, 86400, commands.BucketType.user)
    async def daily(self, ctx):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amount = random.randint(100, 300)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] + amount)
        db = Database()
        await db.execute("UPDATE economy SET last_daily=? WHERE user_id=? AND guild_id=?", (datetime.utcnow().isoformat(), ctx.author.id, ctx.guild.id))
        await db.close()
        await ctx.send(f"🍃 Daily: +{amount} coins!")

    @commands.hybrid_command(name="work")
    @commands.cooldown(1, 3600, commands.BucketType.user)
    async def work(self, ctx):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amount = random.randint(50, 200)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] + amount)
        await ctx.send(f"🍃 Work: +{amount} coins!")

    @commands.hybrid_command(name="deposit")
    async def deposit(self, ctx, amount: str):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amt = acc['wallet'] if amount.lower() == "all" else int(amount)
        if amt > acc['wallet']:
            return await ctx.send("Not enough coins in wallet.", ephemeral=True)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] - amt, bank=acc['bank'] + amt)
        await ctx.send(f"🍃 Deposited {amt} coins to bank.")

    @commands.hybrid_command(name="withdraw")
    async def withdraw(self, ctx, amount: str):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amt = acc['bank'] if amount.lower() == "all" else int(amount)
        if amt > acc['bank']:
            return await ctx.send("Not enough coins in bank.", ephemeral=True)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] + amt, bank=acc['bank'] - amt)
        await ctx.send(f"🍃 Withdrew {amt} coins from bank.")

    @commands.hybrid_command(name="give")
    async def give(self, ctx, user: discord.Member, amount: int):
        if amount <= 0:
            return await ctx.send("Amount must be positive.", ephemeral=True)
        giver = await self.get_account(ctx.author.id, ctx.guild.id)
        if giver['wallet'] < amount:
            return await ctx.send("Not enough coins.", ephemeral=True)
        receiver = await self.get_account(user.id, ctx.guild.id)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=giver['wallet'] - amount)
        await self.update_balance(user.id, ctx.guild.id, wallet=receiver['wallet'] + amount)
        await ctx.send(f"🍃 Gave {amount} coins to {user.mention}.")

    @commands.hybrid_command(name="rob")
    @commands.cooldown(1, 7200, commands.BucketType.user)
    async def rob(self, ctx, user: discord.Member):
        if user.id == ctx.author.id:
            return await ctx.send("You can't rob yourself.", ephemeral=True)
        target = await self.get_account(user.id, ctx.guild.id)
        if target['wallet'] < 50:
            return await ctx.send("That user doesn't have enough to rob.", ephemeral=True)
        if random.random() < 0.4:
            stolen = random.randint(10, min(100, target['wallet']))
            await self.update_balance(user.id, ctx.guild.id, wallet=target['wallet'] - stolen)
            robber = await self.get_account(ctx.author.id, ctx.guild.id)
            await self.update_balance(ctx.author.id, ctx.guild.id, wallet=robber['wallet'] + stolen)
            await ctx.send(f"🍃 Robbed {stolen} coins from {user.mention}!")
        else:
            fine = random.randint(20, 80)
            robber = await self.get_account(ctx.author.id, ctx.guild.id)
            await self.update_balance(ctx.author.id, ctx.guild.id, wallet=max(0, robber['wallet'] - fine))
            await ctx.send(f"🍃 Caught! Fined {fine} coins.")

    # ========== HELP COMMAND ==========
    @commands.hybrid_command(name="help")
    async def help(self, ctx):
        categories = {
            "📊 Stats": {"color": Colors.PRIMARY, "description": "User & server statistics.", "commands": [
                ("stats/ui", "User stats with interactive menu", "`,,stats @user`"),
                ("si", "Server information", "`,,si`"),
                ("av", "User avatar", "`,,av @user`"),
                ("sav", "Server avatar", "`,,sav`"),
                ("banner", "User banner", "`,,banner @user`"),
                ("sbanner", "Server banner", "`,,sbanner`"),
                ("lb", "Leaderboard", "`,,lb`")
            ]},
            "🛡️ Moderation": {"color": Colors.MODERATION, "description": "All moderation commands.", "commands": [
                ("ban/unban", "Ban/unban users", "`,,ban @user [reason]`"),
                ("timeout/mute", "Timeout users", "`,,timeout @user 1h`"),
                ("rmute/imute", "Reaction/Image mute", "`,,rmute @user`"),
                ("jail/unjail", "Jail system", "`,,jail @user 1h`"),
                ("warn/warnings", "Warning system", "`,,warn @user <reason>`"),
                ("purge/slowmode", "Cleanup messages", "`,,purge 10`"),
                ("modsetup", "Auto-setup mod roles", "`,,modsetup`"),
                ("lock/hide/nuke", "Channel tools", "`,,lock`")
            ]},
            "🎙️ Voice": {"color": Colors.VC, "description": "Temporary VCs.", "commands": [
                ("vcsetup", "Setup wizard", "`,,vcsetup`"),
                ("vcname/vclimit", "Rename/limit VC", "`,,vcname <name>`"),
                ("vclock/unlock", "Lock/unlock", "`,,vclock`"),
                ("vckick/vcmute", "Moderate VC", "`,,vckick @user`")
            ]},
            "💰 Economy": {"color": Colors.ECONOMY, "description": "Earn & spend coins.", "commands": [
                ("bal", "Check balance", "`,,bal`"),
                ("daily/work", "Earn coins", "`,,daily`"),
                ("deposit/withdraw", "Bank management", "`,,deposit all`"),
                ("give/rob", "Transfer coins", "`,,give @user 100`")
            ]},
            "📈 Leveling": {"color": Colors.SUCCESS, "description": "XP & ranks.", "commands": [
                ("rank/lb", "Rank & leaderboard", "`,,rank`"),
                ("lc", "Level config", "`,,lc xp 20`")
            ]},
            "🎭 Roles": {"color": Colors.PRIMARY, "description": "Role management.", "commands": [
                ("r give/take", "Assign roles", "`,,r give @user @role`"),
                ("wl/leave", "Welcome/goodbye", "`,,wl channel #ch`"),
                ("autorole", "Auto-assign roles", "`,,autorole add @role`")
            ]},
            "⚡ Activity Roles": {"color": Colors.WARNING, "description": "Auto-roles based on activity.", "commands": [
                ("ar add", "Add condition", "`,,ar add @role msg 100`"),
                ("ar check", "Check progress", "`,,ar check @user`")
            ]},
            "😊 Reactions": {"color": Colors.INFO, "description": "Reaction roles.", "commands": [
                ("rr", "Set reaction role", "`,,rr <msgID> :emoji: @role`"),
                ("pop", "Popularity system", "`,,pop on`")
            ]},
            "🔗 Webhooks": {"color": Colors.WEBHOOK, "description": "Webhook manager.", "commands": [
                ("webhook", "UI panel", "`,,webhook`"),
                ("whcreate/whsend", "Quick commands", "`,,whcreate name`")
            ]},
            "🎵 Audiomack": {"color": Colors.PRIMARY, "description": "Music scrobbling.", "commands": [
                ("scrobble am/sc/sp", "Scrobble a song", "`,,scrobble am Song by Artist`"),
                ("np", "Now playing", "`,,np`"),
                ("recent", "Recent scrobbles", "`,,recent`"),
                ("topsongs", "Top songs", "`,,topsongs week`"),
                ("scrobbles", "Scrobble stats", "`,,scrobbles`"),
                ("topscrobblers", "Leaderboard", "`,,topscrobblers`"),
                ("battle", "Music battle", "`,,battle @user`")
            ]},
            "🔧 Utility": {"color": Colors.PRIMARY, "description": "Useful commands.", "commands": [
                ("snipe/es", "Deleted/edited messages", "`,,snipe`"),
                ("afk", "AFK status", "`,,afk reason`"),
                ("remind", "Set reminder", "`,,remind 10m Wake up`"),
                ("dashboard", "Web panel", "`,,dashboard`"),
                ("embed", "JSON embed sender", "`,,embed <json>`"),
                ("ping/uptime", "Bot status", "`,,ping`")
            ]},
            "⚙️ Settings": {"color": Colors.PRIMARY, "description": "Server settings.", "commands": [
                ("prefix", "Change prefix", "`,,prefix !`"),
                ("alias", "Command aliases", "`,,alias add ban b`"),
                ("fp", "Fake permissions", "`,,fp add @user kick`")
            ]}
        }
        view = HelpView(categories, self.bot)
        embed = discord.Embed(title="🍃 WingsForMyself Help", description="Select a category from the dropdown below.", color=Colors.PRIMARY)
        embed.set_footer(text="Prefix: ,, | Slash commands also available")
        await ctx.send(embed=embed, view=view)

async def setup(bot):
    await bot.add_cog(Utility(bot))