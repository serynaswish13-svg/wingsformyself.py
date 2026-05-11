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
class StatsSelect(Select):
    def __init__(self, user_id, guild_id):
        self.user_id = user_id
        self.guild_id = guild_id
        options = [
            discord.SelectOption(label="Overview", description="Total stats summary", emoji="📊"),
            discord.SelectOption(label="Messages", description="Message count & activity", emoji="💬"),
            discord.SelectOption(label="Voice", description="Voice time & activity", emoji="🎙️"),
            discord.SelectOption(label="Level", description="XP & level progress", emoji="📈"),
            discord.SelectOption(label="Leaderboard", description="Server rankings", emoji="🏆"),
        ]
        super().__init__(placeholder="Select stats category...", options=options)

    async def callback(self, interaction):
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message("Not your menu.", ephemeral=True)
        
        cog = interaction.client.get_cog("Utility")
        if not cog: return
        
        if self.values[0] == "Overview":
            await cog.stats(interaction, self.user_id, self.guild_id)
        elif self.values[0] == "Messages":
            await cog.messages_stats(interaction, self.user_id, self.guild_id)
        elif self.values[0] == "Voice":
            await cog.voice_stats(interaction, self.user_id, self.guild_id)
        elif self.values[0] == "Level":
            await cog.level_stats(interaction, self.user_id, self.guild_id)
        elif self.values[0] == "Leaderboard":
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
        super().__init__(placeholder="Select a category...", options=options)

    async def callback(self, interaction):
        cat = self.values[0]
        cat_data = self.categories[cat]
        embed = discord.Embed(title=f"🍃 {cat}", description=cat_data['description'], color=cat_data['color'])
        for cmd, desc, usage in cat_data['commands']:
            embed.add_field(name=f"`,,{cmd}`", value=f"{desc}\n{usage}", inline=False)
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
        embed = discord.Embed(description=msg.get('content') or "*No text*", timestamp=msg['timestamp'], color=0x2d8a4e)
        embed.set_author(name=msg['author'].display_name, icon_url=msg['author'].display_avatar.url)
        if msg.get('attachments'): embed.set_image(url=msg['attachments'][0])
        embed.set_footer(text=f"🍃 Snipe {idx+1}/{len(self.messages)}")
        return embed

    @discord.ui.button(label="◀", style=discord.ButtonStyle.secondary)
    async def prev(self, interaction, button):
        if interaction.user != self.user: return await interaction.response.send_message("Not yours.", ephemeral=True)
        self.index -= 1; self.update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.index), view=self)

    @discord.ui.button(label="▶", style=discord.ButtonStyle.secondary)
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
        embed = discord.Embed(timestamp=msg['timestamp'], color=0xff9800)
        embed.set_author(name=msg['author'].display_name, icon_url=msg['author'].display_avatar.url)
        embed.add_field(name="Before", value=msg['before'][:1024] or "None", inline=False)
        embed.add_field(name="After", value=msg['after'][:1024] or "None", inline=False)
        embed.set_footer(text=f"🍃 Edit snipe {idx+1}/{len(self.messages)}")
        return embed

    @discord.ui.button(label="◀", style=discord.ButtonStyle.secondary)
    async def prev(self, interaction, button):
        if interaction.user != self.user: return await interaction.response.send_message("Not yours.", ephemeral=True)
        self.index -= 1; self.update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.index), view=self)

    @discord.ui.button(label="▶", style=discord.ButtonStyle.secondary)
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
        
        stats = await db.fetch("SELECT xp, level FROM user_stats WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        if stats:
            xp, level = stats['xp'], stats['level']
            needed = 5 * (level ** 2) + 50 * level + 100
            if xp >= needed:
                new_level = level + 1
                await db.execute("UPDATE user_stats SET level = ?, xp = 0 WHERE user_id=? AND guild_id=?", (new_level, user_id, guild_id))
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
        await self.add_xp(user_id, guild_id, 10)

    async def add_voice_time(self, user_id, guild_id, seconds):
        db = Database()
        await self.ensure_stats(user_id, guild_id)
        await db.execute("UPDATE user_stats SET voice_time = voice_time + ?, last_active = ? WHERE user_id=? AND guild_id=?", 
                        (seconds, datetime.utcnow().isoformat(), user_id, guild_id))
        await db.close()
        await self.add_xp(user_id, guild_id, seconds // 30)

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
                    if elapsed >= 60:
                        await self.add_voice_time(session['user_id'], session['guild_id'], elapsed)
                        await db.execute("UPDATE voice_sessions SET join_time = ? WHERE user_id=? AND guild_id=?", 
                                       (now.isoformat(), session['user_id'], session['guild_id']))
                await db.close()
            except Exception as e:
                print(f"Voice stats error: {e}")
            await asyncio.sleep(60)

    # ========== LISTENERS ==========
    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild: return
        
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
            await message.channel.send(f"🍃 {message.author.mention} AFK removed.", delete_after=5)
            return
        
        for m in message.mentions:
            if m.id == message.author.id: continue
            afk_u = await db.fetch("SELECT * FROM afk_users WHERE user_id=? AND guild_id=?", (m.id, message.guild.id))
            if afk_u:
                since = datetime.fromisoformat(afk_u[3]) if isinstance(afk_u[3], str) else afk_u[3]
                await message.channel.send(f"💤 {m.mention} AFK: {afk_u[2]} (since {format_date(since)})")
        await db.close()
        await self.add_message(message.author.id, message.guild.id)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if member.bot: return
        db = Database()
        
        if after.channel and (not before.channel or before.channel != after.channel):
            existing = await db.fetch("SELECT 1 FROM voice_sessions WHERE user_id=? AND guild_id=?", (member.id, member.guild.id))
            if not existing:
                await db.execute("INSERT INTO voice_sessions (user_id, guild_id, channel_id, join_time) VALUES (?,?,?,?)",
                               (member.id, member.guild.id, after.channel.id, datetime.utcnow().isoformat()))
        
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
    @commands.hybrid_command(name="stats", aliases=["mystats"])
    async def mystats(self, ctx, user: discord.Member = None):
        """Show user stats with interactive menu"""
        target = user or ctx.author
        await self.ensure_stats(target.id, ctx.guild.id)
        view = StatsView(target.id, ctx.guild.id)
        embed = discord.Embed(title=f"🍃 {target.display_name}", description="Select a category from the dropdown.", color=0x2d8a4e)
        embed.set_thumbnail(url=target.display_avatar.url)
        await ctx.send(embed=embed, view=view)

    async def stats_embed(self, user_id, guild_id, title, fields):
        guild = self.bot.get_guild(guild_id)
        member = guild.get_member(user_id) if guild else None
        embed = discord.Embed(title=f"🍃 {member.display_name if member else 'User'} - {title}", color=0x2d8a4e)
        for name, value in fields:
            embed.add_field(name=name, value=value, inline=False)
        embed.set_thumbnail(url=member.display_avatar.url if member else None)
        return embed

    async def messages_stats(self, interaction, user_id, guild_id):
        db = Database()
        stats = await db.fetch("SELECT messages, last_active FROM user_stats WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        await db.close()
        if not stats:
            embed = await self.stats_embed(user_id, guild_id, "Messages", [("💬 Total", "0")])
        else:
            last = "Never" if not stats['last_active'] else format_date(datetime.fromisoformat(stats['last_active']) if isinstance(stats['last_active'], str) else stats['last_active'])
            embed = await self.stats_embed(user_id, guild_id, "Messages", [
                ("💬 Total", f"```{stats['messages']:,}```"),
                ("🕐 Last Active", f"```{last}```")
            ])
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def voice_stats(self, interaction, user_id, guild_id):
        db = Database()
        stats = await db.fetch("SELECT voice_time FROM user_stats WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        await db.close()
        if not stats or stats['voice_time'] == 0:
            embed = await self.stats_embed(user_id, guild_id, "Voice", [("🎙️ Time", "0 hours")])
        else:
            hours = stats['voice_time'] / 3600
            embed = await self.stats_embed(user_id, guild_id, "Voice", [
                ("🎙️ Total", f"```{format_duration(stats['voice_time'])}```"),
                ("📊 Hours", f"```{hours:.1f} hours```")
            ])
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def level_stats(self, interaction, user_id, guild_id):
        db = Database()
        stats = await db.fetch("SELECT xp, level FROM user_stats WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        await db.close()
        if not stats:
            embed = await self.stats_embed(user_id, guild_id, "Level", [("📈 Level", "1"), ("✨ XP", "0")])
        else:
            needed = 5 * (stats['level'] ** 2) + 50 * stats['level'] + 100
            progress = int((stats['xp'] / needed) * 100)
            bar = "█" * (progress // 5) + "░" * (20 - (progress // 5))
            embed = await self.stats_embed(user_id, guild_id, "Level", [
                ("📈 Level", f"```{stats['level']}```"),
                ("✨ XP", f"```{stats['xp']} / {needed}```"),
                ("📊 Progress", f"```{bar} {progress}%```")
            ])
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def leaderboard_stats(self, interaction, guild_id):
        db = Database()
        rows = await db.fetchall("SELECT user_id, messages, voice_time, level FROM user_stats WHERE guild_id=? ORDER BY level DESC, xp DESC LIMIT 10", (guild_id,))
        await db.close()
        if not rows:
            return await interaction.response.send_message("No stats yet.", ephemeral=True)
        embed = discord.Embed(title="🍃 Leaderboard", color=0x2d8a4e)
        for i, row in enumerate(rows, 1):
            member = interaction.guild.get_member(row['user_id'])
            name = member.display_name if member else f"User {row['user_id']}"
            voice_hours = row['voice_time'] / 3600
            medal = ["🥇", "🥈", "🥉"][i-1] if i <= 3 else f"{i}."
            embed.add_field(name=f"{medal} {name} (Lv {row['level']})", value=f"```💬 {row['messages']:,} msgs | 🎙️ {voice_hours:.1f}h```", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ========== BASIC UTILITY COMMANDS ==========
    @commands.hybrid_command(name="si")
    async def serverinfo(self, ctx):
        """Server information"""
        g = ctx.guild
        embed = discord.Embed(color=0x2d8a4e, timestamp=datetime.utcnow())
        embed.set_author(name=f"🍃 {g.name}", icon_url=g.icon.url if g.icon else None)
        embed.add_field(name="Owner", value=g.owner.mention if g.owner else "Unknown", inline=True)
        embed.add_field(name="Created", value=format_date(g.created_at), inline=True)
        embed.add_field(name="Members", value=f"```{g.member_count:,}```", inline=True)
        embed.add_field(name="Channels", value=f"```{len(g.text_channels)} text / {len(g.voice_channels)} voice```", inline=True)
        embed.add_field(name="Roles", value=f"```{len(g.roles)}```", inline=True)
        embed.add_field(name="Boosts", value=f"```{g.premium_subscription_count or 0}```", inline=True)
        embed.set_thumbnail(url=g.icon.url if g.icon else None)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="av", aliases=["avatar"])
    async def avatar(self, ctx, user: discord.Member = None):
        """Show user avatar"""
        target = user or ctx.author
        embed = discord.Embed(title=f"🍃 Avatar", color=0x2d8a4e)
        embed.set_image(url=target.display_avatar.url)
        embed.set_footer(text=f"ID: {target.id}")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="sav")
    async def server_avatar(self, ctx):
        """Show server icon"""
        g = ctx.guild
        if not g.icon:
            return await ctx.send("No server icon.", ephemeral=True)
        embed = discord.Embed(title=f"🍃 {g.name}", color=0x2d8a4e)
        embed.set_image(url=g.icon.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="banner")
    async def banner(self, ctx, user: discord.Member = None):
        """Show user banner"""
        target = user or ctx.author
        user_data = await self.bot.fetch_user(target.id)
        if not user_data.banner:
            return await ctx.send("No banner set.", ephemeral=True)
        embed = discord.Embed(title=f"🍃 Banner", color=0x2d8a4e)
        embed.set_image(url=user_data.banner.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="sbanner")
    async def server_banner(self, ctx):
        """Show server banner"""
        g = ctx.guild
        if not g.banner:
            return await ctx.send("No server banner.", ephemeral=True)
        embed = discord.Embed(title=f"🍃 {g.name}", color=0x2d8a4e)
        embed.set_image(url=g.banner.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="ping")
    async def ping(self, ctx):
        await ctx.send(f"🍃 Pong `{round(self.bot.latency*1000)}ms`")

    @commands.hybrid_command(name="uptime")
    async def uptime(self, ctx):
        await ctx.send(f"🍃 Uptime `{format_duration(int(time.time()-self.start_time))}`")

    @commands.hybrid_command(name="dashboard")
    async def dashboard(self, ctx):
        embed = discord.Embed(title="🍃 Dashboard", description="Manage your server from your browser.", color=0x2d8a4e)
        embed.add_field(name="Features", value="Prefix, leveling, automod, vanity, voice, modlogs", inline=False)
        view = View(timeout=300)
        view.add_item(Button(label="Open", url="https://wingsformyself-py.onrender.com", style=discord.ButtonStyle.green))
        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(name="userinfo", aliases=["whois", "memberinfo"])
    async def userinfo(self, ctx, user: discord.Member = None):
        """Get user information"""
        t = user or ctx.author
        embed = discord.Embed(color=t.color if t.color.value != 0 else 0x2d8a4e)
        embed.set_author(name=f"🍃 {t}", icon_url=t.display_avatar.url)
        embed.add_field(name="ID", value=f"```{t.id}```", inline=True)
        embed.add_field(name="Created", value=f"```{format_date(t.created_at)}```", inline=True)
        embed.add_field(name="Joined", value=f"```{format_date(t.joined_at) if t.joined_at else 'Unknown'}```", inline=True)
        embed.add_field(name="Roles", value=", ".join([r.mention for r in t.roles[1:8]]) or "None", inline=False)
        embed.set_thumbnail(url=t.display_avatar.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="invite")
    async def invite(self, ctx):
        """Invite the bot to your server"""
        embed = discord.Embed(title="🍃 Invite", color=0x2d8a4e)
        view = View()
        view.add_item(Button(label="Add to Server", url=discord.utils.oauth_url(self.bot.user.id, permissions=discord.Permissions(administrator=True)), style=discord.ButtonStyle.green))
        view.add_item(Button(label="Support", url="https://discord.gg/xtcy", style=discord.ButtonStyle.blurple))
        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(name="afk")
    async def afk(self, ctx, *, reason: str = "AFK"):
        """Set AFK status"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO afk_users (user_id,guild_id,reason,since_time,original_nickname) VALUES (?,?,?,?,?)",
                         (ctx.author.id, ctx.guild.id, reason, datetime.utcnow().isoformat(), ctx.author.nick or ctx.author.name))
        await db.close()
        self.afk_recent[ctx.author.id] = time.time()
        await ctx.send(f"🍃 {ctx.author.mention} AFK: {reason}")

    @commands.hybrid_command(name="remind")
    async def remind(self, ctx, time_str: str, *, msg: str = "Reminder"):
        """Set a reminder - ,,remind 10m Wake up"""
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
        """Snipe deleted messages"""
        ch = channel or ctx.channel
        cache = getattr(self.bot, 'snipe_cache', {})
        if ch.id not in cache or not cache[ch.id]:
            return await ctx.send("Nothing to snipe.", ephemeral=True)
        view = SnipeView(cache[ch.id], ctx.author)
        await ctx.send(embed=view.build_embed(0), view=view)

    @commands.hybrid_command(name="es")
    async def es(self, ctx, channel: discord.TextChannel = None):
        """Edit snipe - see edited messages"""
        ch = channel or ctx.channel
        cache = getattr(self.bot, 'esnipe_cache', {})
        if ch.id not in cache or not cache[ch.id]:
            return await ctx.send("Nothing to edit-snipe.", ephemeral=True)
        view = ESnipeView(cache[ch.id], ctx.author)
        await ctx.send(embed=view.build_embed(0), view=view)

    @commands.hybrid_command(name="clearsnipe")
    @commands.has_permissions(manage_messages=True)
    async def clearsnipe(self, ctx, channel: discord.TextChannel = None):
        """Clear sniped messages"""
        ch = channel or ctx.channel
        cache = getattr(self.bot, 'snipe_cache', {})
        if ch.id in cache:
            del cache[ch.id]
            await ctx.send("🍃 Snipes cleared.", ephemeral=True)
        else:
            await ctx.send("No snipes to clear.", ephemeral=True)

    @commands.hybrid_command(name="embed")
    async def embed_builder(self, ctx, *, json_input: str):
        """Send a custom embed from JSON"""
        try:
            data = json.loads(json_input)
            await ctx.send(embed=discord.Embed.from_dict(data))
        except:
            await ctx.send("Invalid JSON.", ephemeral=True)

    @commands.hybrid_command(name="autopublish")
    @commands.has_permissions(manage_messages=True)
    async def autopublish(self, ctx, channel: discord.TextChannel = None):
        """Auto-publish messages in announcement channels"""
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
        """Check your balance"""
        u = user or ctx.author
        acc = await self.get_account(u.id, ctx.guild.id)
        embed = discord.Embed(title=f"🍃 Balance", color=0xffd700)
        embed.add_field(name="Wallet", value=f"```{acc['wallet']:,} coins```", inline=True)
        embed.add_field(name="Bank", value=f"```{acc['bank']:,} coins```", inline=True)
        embed.add_field(name="Net", value=f"```{acc['wallet'] + acc['bank']:,} coins```", inline=True)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="daily")
    @commands.cooldown(1, 86400, commands.BucketType.user)
    async def daily(self, ctx):
        """Claim daily reward"""
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amount = random.randint(100, 300)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] + amount)
        db = Database()
        await db.execute("UPDATE economy SET last_daily=? WHERE user_id=? AND guild_id=?", (datetime.utcnow().isoformat(), ctx.author.id, ctx.guild.id))
        await db.close()
        await ctx.send(f"🍃 Daily +{amount}")

    @commands.hybrid_command(name="work")
    @commands.cooldown(1, 3600, commands.BucketType.user)
    async def work(self, ctx):
        """Work for coins"""
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amount = random.randint(50, 200)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] + amount)
        await ctx.send(f"🍃 Work +{amount}")

    @commands.hybrid_command(name="deposit")
    async def deposit(self, ctx, amount: str):
        """Deposit coins to bank"""
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amt = acc['wallet'] if amount.lower() == "all" else int(amount)
        if amt > acc['wallet']:
            return await ctx.send("Not enough coins.", ephemeral=True)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] - amt, bank=acc['bank'] + amt)
        await ctx.send(f"🍃 Deposited {amt}")

    @commands.hybrid_command(name="withdraw")
    async def withdraw(self, ctx, amount: str):
        """Withdraw coins from bank"""
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amt = acc['bank'] if amount.lower() == "all" else int(amount)
        if amt > acc['bank']:
            return await ctx.send("Not enough coins.", ephemeral=True)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] + amt, bank=acc['bank'] - amt)
        await ctx.send(f"🍃 Withdrew {amt}")

    @commands.hybrid_command(name="give")
    async def give(self, ctx, user: discord.Member, amount: int):
        """Give coins to another user"""
        if amount <= 0:
            return await ctx.send("Amount must be positive.", ephemeral=True)
        giver = await self.get_account(ctx.author.id, ctx.guild.id)
        if giver['wallet'] < amount:
            return await ctx.send("Not enough coins.", ephemeral=True)
        receiver = await self.get_account(user.id, ctx.guild.id)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=giver['wallet'] - amount)
        await self.update_balance(user.id, ctx.guild.id, wallet=receiver['wallet'] + amount)
        await ctx.send(f"🍃 Gave {amount} to {user.mention}")

    @commands.hybrid_command(name="rob")
    @commands.cooldown(1, 7200, commands.BucketType.user)
    async def rob(self, ctx, user: discord.Member):
        """Try to rob another user"""
        if user.id == ctx.author.id:
            return await ctx.send("Can't rob yourself.", ephemeral=True)
        target = await self.get_account(user.id, ctx.guild.id)
        if target['wallet'] < 50:
            return await ctx.send("Not enough to rob.", ephemeral=True)
        if random.random() < 0.4:
            stolen = random.randint(10, min(100, target['wallet']))
            await self.update_balance(user.id, ctx.guild.id, wallet=target['wallet'] - stolen)
            robber = await self.get_account(ctx.author.id, ctx.guild.id)
            await self.update_balance(ctx.author.id, ctx.guild.id, wallet=robber['wallet'] + stolen)
            await ctx.send(f"🍃 Robbed {stolen} from {user.mention}")
        else:
            fine = random.randint(20, 80)
            robber = await self.get_account(ctx.author.id, ctx.guild.id)
            await self.update_balance(ctx.author.id, ctx.guild.id, wallet=max(0, robber['wallet'] - fine))
            await ctx.send(f"🍃 Caught! Fined {fine}")

    # ========== HELP COMMAND ==========
    @commands.hybrid_command(name="help")
    async def help_cmd(self, ctx):
        """Show help menu"""
        categories = {
            "Stats": {"color": 0x2d8a4e, "description": "Statistics", "commands": [
                ("stats", "User stats with dropdown", "`,,stats @user`"),
                ("si", "Server information", "`,,si`"),
                ("av", "User avatar", "`,,av @user`"),
                ("sav", "Server icon", "`,,sav`"),
                ("banner", "User banner", "`,,banner @user`"),
                ("sbanner", "Server banner", "`,,sbanner`")
            ]},
            "Moderation": {"color": 0xc62828, "description": "Moderation", "commands": [
                ("ban", "Ban user", "`,,ban @user reason`"),
                ("kick", "Kick user", "`,,kick @user reason`"),
                ("timeout", "Timeout user", "`,,timeout @user 1h`"),
                ("rmute", "Reaction mute", "`,,rmute @user reason`"),
                ("imute", "Image mute", "`,,imute @user reason`"),
                ("jail", "Jail user", "`,,jail @user 1h reason`"),
                ("warn", "Warn user", "`,,warn @user reason`"),
                ("purge", "Delete messages", "`,,purge 50`"),
                ("lock", "Lock channel", "`,,lock`"),
                ("modsetup", "Setup mod system", "`,,modsetup`")
            ]},
            "Voice": {"color": 0x2d8a4e, "description": "Temp Voice", "commands": [
                ("vcsetup", "Setup VC system", "`,,vcsetup`"),
                ("vcname", "Rename VC", "`,,vcname Room`"),
                ("vclimit", "Set limit", "`,,vclimit 10`"),
                ("vclock", "Lock VC", "`,,vclock`"),
                ("vckick", "Kick from VC", "`,,vckick @user`"),
                ("vcclaim", "Claim VC", "`,,vcclaim`"),
                ("vctransfer", "Transfer VC", "`,,vctransfer @user`")
            ]},
            "Economy": {"color": 0xffd700, "description": "Economy", "commands": [
                ("bal", "Check balance", "`,,bal`"),
                ("daily", "Daily reward", "`,,daily`"),
                ("work", "Work for coins", "`,,work`"),
                ("deposit", "Deposit to bank", "`,,deposit 100`"),
                ("withdraw", "Withdraw from bank", "`,,withdraw 100`"),
                ("give", "Give coins", "`,,give @user 100`"),
                ("rob", "Rob user", "`,,rob @user`")
            ]},
            "Leveling": {"color": 0x2d8a4e, "description": "Leveling", "commands": [
                ("rank", "Check rank", "`,,rank`"),
                ("lb", "Leaderboard", "`,,lb`"),
                ("lc", "Level config", "`,,lc xp 20`")
            ]},
            "Roles": {"color": 0x2d8a4e, "description": "Roles", "commands": [
                ("r give", "Give role", "`,,r give @user @role`"),
                ("r take", "Take role", "`,,r take @user @role`"),
                ("wl", "Welcome messages", "`,,wl channel #welcome`"),
                ("autorole", "Auto role on join", "`,,autorole add @role`")
            ]},
            "Activity": {"color": 0xff9800, "description": "Activity Roles", "commands": [
                ("ar add", "Add activity role", "`,,ar add @role msg 100`"),
                ("ar remove", "Remove activity role", "`,,ar remove @role`"),
                ("ar check", "Check progress", "`,,ar check @user`")
            ]},
            "Reactions": {"color": 0x2196f3, "description": "Reactions", "commands": [
                ("rr", "Reaction role", "`,,rr <msgID> :emoji: @role`"),
                ("pop", "Popularity system", "`,,pop on`")
            ]},
            "Webhooks": {"color": 0x9c27b0, "description": "Webhooks", "commands": [
                ("webhook", "Webhook UI", "`,,webhook`"),
                ("whcreate", "Create webhook", "`,,whcreate name`"),
                ("whsend", "Send via webhook", "`,,whsend #channel message`"),
                ("whlist", "List webhooks", "`,,whlist`")
            ]},
            "Music": {"color": 0x2d8a4e, "description": "Music", "commands": [
                ("play", "Play a song", "`,,play song name`"),
                ("pause", "Pause playback", "`,,pause`"),
                ("resume", "Resume playback", "`,,resume`"),
                ("skip", "Skip current song", "`,,skip`"),
                ("stop", "Stop and leave", "`,,stop`"),
                ("queue", "Show queue", "`,,queue`"),
                ("np", "Now playing", "`,,np`")
            ]},
            "Utility": {"color": 0x2d8a4e, "description": "Utility", "commands": [
                ("snipe", "Snipe deleted", "`,,snipe`"),
                ("es", "Edit snipe", "`,,es`"),
                ("afk", "AFK status", "`,,afk reason`"),
                ("remind", "Set reminder", "`,,remind 10m text`"),
                ("dashboard", "Web dashboard", "`,,dashboard`"),
                ("embed", "Send embed", "`,,embed {json}`"),
                ("ping", "Bot latency", "`,,ping`")
            ]},
            "Settings": {"color": 0x2d8a4e, "description": "Settings", "commands": [
                ("prefix", "Change prefix", "`,,prefix !`"),
                ("alias", "Command alias", "`,,alias add ban b`"),
                ("fp", "Fake permissions", "`,,fp add @user kick`")
            ]}
        }
        
        view = HelpView(categories, self.bot)
        embed = discord.Embed(title="🍃 Help", description=f"```\n{self.bot.user.name}\nSelect a category below\nPrefix: ,,\n{len(categories)} categories\n```", color=0x2d8a4e, timestamp=datetime.utcnow())
        embed.set_thumbnail(url=self.bot.user.display_avatar.url)
        embed.set_footer(text=f"🍃 {ctx.author.name}", icon_url=ctx.author.display_avatar.url)
        await ctx.send(embed=embed, view=view)


async def setup(bot):
    await bot.add_cog(Utility(bot))