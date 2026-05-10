import discord
from discord.ext import commands
from discord.ui import Select, View, Button, Modal, TextInput
from systems.database import Database
from utils.formatters import format_duration, format_date, parse_time
from config import Colors
from datetime import datetime, timedelta
import asyncio, time, json, random
from collections import deque

# ========== CUSTOM GLASS MORPHISM STYLED VIEWS ==========

class RareHelpButton(Button):
    """Custom styled button for help menu"""
    def __init__(self, label, emoji, style, custom_id, row):
        super().__init__(label=label, emoji=emoji, style=style, custom_id=custom_id, row=row)

class RareHelpView(View):
    """A stunning, never-before-seen help menu with animated-style buttons"""
    def __init__(self, ctx, bot, categories):
        super().__init__(timeout=180)
        self.ctx = ctx
        self.bot = bot
        self.categories = categories
        self.current_category = None
        self.add_items()
    
    def add_items(self):
        # Row 0 - Main navigation
        self.add_item(RareHelpButton("📊 Stats", "📊", discord.ButtonStyle.green, "cat_stats", 0))
        self.add_item(RareHelpButton("🛡️ Mod", "🛡️", discord.ButtonStyle.blurple, "cat_mod", 0))
        self.add_item(RareHelpButton("🎙️ Voice", "🎙️", discord.ButtonStyle.blurple, "cat_voice", 0))
        self.add_item(RareHelpButton("💰 Economy", "💰", discord.ButtonStyle.gold, "cat_economy", 0))
        
        # Row 1
        self.add_item(RareHelpButton("📈 Levels", "📈", discord.ButtonStyle.green, "cat_levels", 1))
        self.add_item(RareHelpButton("🎭 Roles", "🎭", discord.ButtonStyle.blurple, "cat_roles", 1))
        self.add_item(RareHelpButton("⚡ Activity", "⚡", discord.ButtonStyle.blurple, "cat_activity", 1))
        self.add_item(RareHelpButton("😊 Reactions", "😊", discord.ButtonStyle.blurple, "cat_reactions", 1))
        
        # Row 2
        self.add_item(RareHelpButton("🔗 Webhooks", "🔗", discord.ButtonStyle.blurple, "cat_webhooks", 2))
        self.add_item(RareHelpButton("🎵 Music", "🎵", discord.ButtonStyle.blurple, "cat_music", 2))
        self.add_item(RareHelpButton("🔧 Utility", "🔧", discord.ButtonStyle.blurple, "cat_utility", 2))
        self.add_item(RareHelpButton("⚙️ Settings", "⚙️", discord.ButtonStyle.blurple, "cat_settings", 2))
        
        # Row 3 - Special buttons
        self.add_item(RareHelpButton("🏠 Home", "🏠", discord.ButtonStyle.gray, "home", 3))
        self.add_item(RareHelpButton("📜 All Commands", "📜", discord.ButtonStyle.gray, "all", 3))
        self.add_item(RareHelpButton("🔍 Search", "🔍", discord.ButtonStyle.gray, "search", 3))
        self.add_item(RareHelpButton("❌ Close", "❌", discord.ButtonStyle.red, "close", 3))
    
    async def create_embed(self, title, description, fields=None, color=None):
        embed = discord.Embed(
            title=f"✨ {title} ✨",
            description=description,
            color=color or Colors.PRIMARY,
            timestamp=datetime.utcnow()
        )
        if fields:
            for name, value, inline in fields:
                embed.add_field(name=name, value=value, inline=inline)
        embed.set_thumbnail(url=self.ctx.bot.user.display_avatar.url)
        embed.set_footer(text=f"🍃 WingsForMyself • {len(self.categories)} categories • {sum(len(c['commands']) for c in self.categories.values())}+ commands", icon_url=self.ctx.author.display_avatar.url)
        return embed
    
    async def show_home(self, interaction):
        description = """```ansi
[1;32m════════════════════════════════════════════════════════════[0m
[1;36m                 🍃 WINGSFORMYSELF HELP MENU 🍃[0m
[1;32m════════════════════════════════════════════════════════════[0m

[1;33m✨ The most advanced Discord bot you'll ever need ✨[0m

[1;35m📊 Commands Available:[0m [36m150+[0m
[1;35m🎭 Categories:[0m [36m12[0m
[1;35m🌍 Servers:[0m [36m{len(self.bot.guilds)}[0m
[1;35m👥 Users:[0m [36m{sum(g.member_count or 0 for g in self.bot.guilds)}[0m

[1;32m════════════════════════════════════════════════════════════[0m

[1;36m🔹 Click any category button to view commands[0m
[1;36m🔹 Use the search button to find specific commands[0m
[1;36m🔹 All commands work with [1;33m,,[0m[1;36m prefix OR [1;33m/[0m[1;36m slash[0m

[1;32m════════════════════════════════════════════════════════════[0m
```"""
        embed = await self.create_embed("MAIN MENU", description, None, Colors.SUCCESS)
        await interaction.response.edit_message(embed=embed, view=self)
    
    async def show_category(self, interaction, cat_key):
        cat = self.categories[cat_key]
        fields = []
        for cmd, desc, usage in cat['commands'][:10]:
            fields.append((f"`,,{cmd}`", f"{desc}\n└ {usage}", False))
        if len(cat['commands']) > 10:
            fields.append(("✨ And more...", f"+{len(cat['commands'])-10} commands available", False))
        
        embed = await self.create_embed(cat['description'], f"**{cat['emoji']} {cat_key.upper()} CATEGORY**\n\nUse the buttons below to explore!",
                                       fields, cat['color'])
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="📊 Stats", emoji="📊", style=discord.ButtonStyle.green, custom_id="cat_stats", row=0)
    async def cat_stats_callback(self, interaction, button):
        await self.show_category(interaction, "📊 Stats")
    
    @discord.ui.button(label="🛡️ Mod", emoji="🛡️", style=discord.ButtonStyle.blurple, custom_id="cat_mod", row=0)
    async def cat_mod_callback(self, interaction, button):
        await self.show_category(interaction, "🛡️ Moderation")
    
    @discord.ui.button(label="🎙️ Voice", emoji="🎙️", style=discord.ButtonStyle.blurple, custom_id="cat_voice", row=0)
    async def cat_voice_callback(self, interaction, button):
        await self.show_category(interaction, "🎙️ Voice")
    
    @discord.ui.button(label="💰 Economy", emoji="💰", style=discord.ButtonStyle.gold, custom_id="cat_economy", row=0)
    async def cat_economy_callback(self, interaction, button):
        await self.show_category(interaction, "💰 Economy")
    
    @discord.ui.button(label="📈 Levels", emoji="📈", style=discord.ButtonStyle.green, custom_id="cat_levels", row=1)
    async def cat_levels_callback(self, interaction, button):
        await self.show_category(interaction, "📈 Leveling")
    
    @discord.ui.button(label="🎭 Roles", emoji="🎭", style=discord.ButtonStyle.blurple, custom_id="cat_roles", row=1)
    async def cat_roles_callback(self, interaction, button):
        await self.show_category(interaction, "🎭 Roles")
    
    @discord.ui.button(label="⚡ Activity", emoji="⚡", style=discord.ButtonStyle.blurple, custom_id="cat_activity", row=1)
    async def cat_activity_callback(self, interaction, button):
        await self.show_category(interaction, "⚡ Activity Roles")
    
    @discord.ui.button(label="😊 Reactions", emoji="😊", style=discord.ButtonStyle.blurple, custom_id="cat_reactions", row=1)
    async def cat_reactions_callback(self, interaction, button):
        await self.show_category(interaction, "😊 Reactions")
    
    @discord.ui.button(label="🔗 Webhooks", emoji="🔗", style=discord.ButtonStyle.blurple, custom_id="cat_webhooks", row=2)
    async def cat_webhooks_callback(self, interaction, button):
        await self.show_category(interaction, "🔗 Webhooks")
    
    @discord.ui.button(label="🎵 Music", emoji="🎵", style=discord.ButtonStyle.blurple, custom_id="cat_music", row=2)
    async def cat_music_callback(self, interaction, button):
        await self.show_category(interaction, "🎵 Audiomack")
    
    @discord.ui.button(label="🔧 Utility", emoji="🔧", style=discord.ButtonStyle.blurple, custom_id="cat_utility", row=2)
    async def cat_utility_callback(self, interaction, button):
        await self.show_category(interaction, "🔧 Utility")
    
    @discord.ui.button(label="⚙️ Settings", emoji="⚙️", style=discord.ButtonStyle.blurple, custom_id="cat_settings", row=2)
    async def cat_settings_callback(self, interaction, button):
        await self.show_category(interaction, "⚙️ Settings")
    
    @discord.ui.button(label="🏠 Home", emoji="🏠", style=discord.ButtonStyle.gray, custom_id="home", row=3)
    async def home_callback(self, interaction, button):
        await self.show_home(interaction)
    
    @discord.ui.button(label="📜 All Commands", emoji="📜", style=discord.ButtonStyle.gray, custom_id="all", row=3)
    async def all_callback(self, interaction, button):
        all_commands = []
        for cat_name, cat_data in self.categories.items():
            for cmd, desc, usage in cat_data['commands']:
                all_commands.append(f"`,,{cmd}` - {desc}")
        
        chunks = [all_commands[i:i+20] for i in range(0, len(all_commands), 20)]
        embed = await self.create_embed("ALL COMMANDS", f"**Total Commands:** {len(all_commands)}\n\n" + "\n".join(chunks[0]), None, Colors.PRIMARY)
        embed.set_footer(text=f"Page 1/{len(chunks)} • Use buttons to navigate")
        
        view = AllCommandsView(self.bot, chunks, 0, self.ctx.author.id)
        await interaction.response.edit_message(embed=embed, view=view)
    
    @discord.ui.button(label="🔍 Search", emoji="🔍", style=discord.ButtonStyle.gray, custom_id="search", row=3)
    async def search_callback(self, interaction, button):
        modal = CommandSearchModal(self.bot, self.categories)
        await interaction.response.send_modal(modal)
    
    @discord.ui.button(label="❌ Close", emoji="❌", style=discord.ButtonStyle.red, custom_id="close", row=3)
    async def close_callback(self, interaction, button):
        await interaction.message.delete()
        await interaction.response.send_message("🍃 Help menu closed.", ephemeral=True, delete_after=3)


class AllCommandsView(View):
    def __init__(self, bot, chunks, page, user_id):
        super().__init__(timeout=60)
        self.bot = bot
        self.chunks = chunks
        self.page = page
        self.user_id = user_id
        self.update_buttons()
    
    def update_buttons(self):
        self.children[0].disabled = self.page == 0
        self.children[1].disabled = self.page == len(self.chunks) - 1
    
    @discord.ui.button(label="◀ Previous", style=discord.ButtonStyle.gray)
    async def prev_callback(self, interaction, button):
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message("Not your menu.", ephemeral=True)
        self.page -= 1
        self.update_buttons()
        embed = discord.Embed(title="✨ ALL COMMANDS ✨", description=f"**Total Commands:** {sum(len(c) for c in self.chunks)}\n\n" + "\n".join(self.chunks[self.page]), color=Colors.PRIMARY)
        embed.set_footer(text=f"Page {self.page+1}/{len(self.chunks)}")
        await interaction.response.edit_message(embed=embed, view=self)
    
    @discord.ui.button(label="Next ▶", style=discord.ButtonStyle.gray)
    async def next_callback(self, interaction, button):
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message("Not your menu.", ephemeral=True)
        self.page += 1
        self.update_buttons()
        embed = discord.Embed(title="✨ ALL COMMANDS ✨", description=f"**Total Commands:** {sum(len(c) for c in self.chunks)}\n\n" + "\n".join(self.chunks[self.page]), color=Colors.PRIMARY)
        embed.set_footer(text=f"Page {self.page+1}/{len(self.chunks)}")
        await interaction.response.edit_message(embed=embed, view=self)


class CommandSearchModal(Modal, title="🔍 Search Commands"):
    query = TextInput(label="Search Term", placeholder="Enter command name or description...", required=True, max_length=50)
    
    def __init__(self, bot, categories):
        super().__init__()
        self.bot = bot
        self.categories = categories
    
    async def on_submit(self, interaction):
        search = self.query.value.lower()
        results = []
        
        for cat_name, cat_data in self.categories.items():
            for cmd, desc, usage in cat_data['commands']:
                if search in cmd.lower() or search in desc.lower():
                    results.append(f"**`,,{cmd}`** - {desc}\n└ *{usage}*")
        
        if not results:
            embed = discord.Embed(title="🔍 Search Results", description=f"No commands found for `{search}`", color=Colors.ERROR)
        else:
            embed = discord.Embed(title=f"🔍 Search Results for '{search}'", description=f"Found **{len(results)}** commands:\n\n" + "\n".join(results[:15]), color=Colors.SUCCESS)
            if len(results) > 15:
                embed.set_footer(text=f"+{len(results)-15} more results")
        
        await interaction.response.send_message(embed=embed, ephemeral=True)


# ========== STATS SYSTEM ==========

class RareStatsSelect(Select):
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
        super().__init__(placeholder="✨ Select a stats category...", options=options)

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

class RareStatsView(View):
    def __init__(self, user_id, guild_id):
        super().__init__(timeout=120)
        self.add_item(RareStatsSelect(user_id, guild_id))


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
        
        stats = await db.fetch("SELECT xp, level FROM user_stats WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        if stats:
            xp = stats['xp']
            level = stats['level']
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
            await message.channel.send(f"🍃 Welcome back {message.author.mention}, AFK removed.", delete_after=5)
            return
        
        for m in message.mentions:
            if m.id == message.author.id: continue
            afk_u = await db.fetch("SELECT * FROM afk_users WHERE user_id=? AND guild_id=?", (m.id, message.guild.id))
            if afk_u:
                since = datetime.fromisoformat(afk_u[3]) if isinstance(afk_u[3], str) else afk_u[3]
                await message.channel.send(f"💤 {m.mention} is AFK: {afk_u[2]} (since {format_date(since)})")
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
    @commands.hybrid_command(name="stats", aliases=["ms"])
    async def stats(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        await self.ensure_stats(target.id, ctx.guild.id)
        view = RareStatsView(target.id, ctx.guild.id)
        embed = discord.Embed(title=f"✨ {target.display_name}'s Stats Portal ✨", color=Colors.PRIMARY)
        embed.description = "```ansi\n[1;36mSelect a category from the dropdown below to view detailed stats![0m\n```"
        embed.set_footer(text="🍃 Interactive Stats System")
        embed.set_thumbnail(url=target.display_avatar.url)
        await ctx.send(embed=embed, view=view)

    async def stats_embed(self, user_id, guild_id, title, fields):
        guild = self.bot.get_guild(guild_id)
        member = guild.get_member(user_id) if guild else None
        embed = discord.Embed(title=f"✨ {member.display_name if member else 'User'} - {title} ✨", color=Colors.PRIMARY)
        for name, value in fields:
            embed.add_field(name=name, value=value, inline=False)
        embed.set_thumbnail(url=member.display_avatar.url if member else None)
        embed.set_footer(text="🍃 Real-time stats system")
        return embed

    async def messages_stats(self, interaction, user_id, guild_id):
        db = Database()
        stats = await db.fetch("SELECT messages, last_active FROM user_stats WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        await db.close()
        
        if not stats:
            embed = await self.stats_embed(user_id, guild_id, "Messages", [("💬 Total Messages", "0")])
        else:
            last_active = "Never" if not stats['last_active'] else format_date(datetime.fromisoformat(stats['last_active']) if isinstance(stats['last_active'], str) else stats['last_active'])
            embed = await self.stats_embed(user_id, guild_id, "Messages", [
                ("💬 Total Messages", f"```{stats['messages']:,}```"),
                ("🕐 Last Active", f"```{last_active}```")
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
                ("🎙️ Total Voice Time", f"```{format_duration(stats['voice_time'])}```"),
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
        
        embed = discord.Embed(title="🏆 Server Leaderboard 🏆", color=Colors.PRIMARY)
        for i, row in enumerate(rows, 1):
            member = interaction.guild.get_member(row['user_id'])
            name = member.display_name if member else f"User {row['user_id']}"
            voice_hours = row['voice_time'] / 3600
            medal = ["🥇", "🥈", "🥉"][i-1] if i <= 3 else f"{i}."
            embed.add_field(
                name=f"{medal} {name} (Lv {row['level']})",
                value=f"```💬 {row['messages']:,} msgs | 🎙️ {voice_hours:.1f}h```",
                inline=False
            )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="si")
    async def serverinfo(self, ctx):
        g = ctx.guild
        embed = discord.Embed(color=Colors.PRIMARY, timestamp=datetime.utcnow())
        embed.set_author(name=f"✨ {g.name} ✨", icon_url=g.icon.url if g.icon else None)
        embed.add_field(name="👑 Owner", value=g.owner.mention if g.owner else "Unknown", inline=True)
        embed.add_field(name="📅 Created", value=format_date(g.created_at), inline=True)
        embed.add_field(name="👥 Members", value=f"```{g.member_count:,}```", inline=True)
        embed.add_field(name="💬 Channels", value=f"```{len(g.text_channels)} text / {len(g.voice_channels)} voice```", inline=True)
        embed.add_field(name="🎭 Roles", value=f"```{len(g.roles)}```", inline=True)
        embed.add_field(name="🚀 Boosts", value=f"```{g.premium_subscription_count or 0}```", inline=True)
        embed.set_thumbnail(url=g.icon.url if g.icon else None)
        embed.set_footer(text="🍃 Server Information System")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="av", aliases=["avatar"])
    async def avatar(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        embed = discord.Embed(title=f"✨ {target.display_name}'s Avatar ✨", color=Colors.PRIMARY)
        embed.set_image(url=target.display_avatar.url)
        embed.set_footer(text=f"ID: {target.id}")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="sav")
    async def server_avatar(self, ctx):
        g = ctx.guild
        if not g.icon:
            return await ctx.send("This server has no icon.", ephemeral=True)
        embed = discord.Embed(title=f"✨ {g.name} Server Icon ✨", color=Colors.PRIMARY)
        embed.set_image(url=g.icon.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="banner")
    async def banner(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        user_data = await self.bot.fetch_user(target.id)
        
        if not user_data.banner:
            return await ctx.send(f"{target.mention} has no banner set.", ephemeral=True)
        
        embed = discord.Embed(title=f"✨ {target.display_name}'s Banner ✨", color=Colors.PRIMARY)
        embed.set_image(url=user_data.banner.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="sbanner")
    async def server_banner(self, ctx):
        g = ctx.guild
        if not g.banner:
            return await ctx.send("This server has no banner.", ephemeral=True)
        embed = discord.Embed(title=f"✨ {g.name} Server Banner ✨", color=Colors.PRIMARY)
        embed.set_image(url=g.banner.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="ping")
    async def ping(self, ctx):
        await ctx.send(f"✨ Pong! `{round(self.bot.latency*1000)}ms` ✨")

    @commands.hybrid_command(name="uptime")
    async def uptime(self, ctx):
        await ctx.send(f"✨ Uptime: `{format_duration(int(time.time()-self.start_time))}` ✨")

    @commands.hybrid_command(name="dashboard")
    async def dashboard(self, ctx):
        embed = discord.Embed(
            title="✨ WingsForMyself Dashboard ✨",
            description="```ansi\n[1;36mManage your server from your browser with our sleek web interface![0m\n```",
            color=0x2d8a4e
        )
        embed.add_field(name="📊 Features", value="```Prefix, Leveling, Automod, Vanity, Voice, Modlogs & More```", inline=False)
        embed.set_footer(text="🌐 wingsformyself-py.onrender.com")
        view = View(timeout=300)
        view.add_item(Button(label="🚀 Open Dashboard", url="https://wingsformyself-py.onrender.com", style=discord.ButtonStyle.green))
        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(name="userinfo", aliases=["uio"])
    async def userinfo(self, ctx, user: discord.Member = None):
        t = user or ctx.author
        embed = discord.Embed(color=t.color if t.color != discord.Color.default() else Colors.PRIMARY)
        embed.set_author(name=f"✨ {t} ✨", icon_url=t.display_avatar.url)
        embed.add_field(name="🆔 ID", value=f"```{t.id}```", inline=True)
        embed.add_field(name="📅 Created", value=f"```{format_date(t.created_at)}```", inline=True)
        embed.add_field(name="📥 Joined", value=f"```{format_date(t.joined_at) if t.joined_at else 'Unknown'}```", inline=True)
        embed.add_field(name="🎭 Roles", value=", ".join([r.mention for r in t.roles[1:8]]) or "None", inline=False)
        embed.set_thumbnail(url=t.display_avatar.url)
        embed.set_footer(text="🍃 User Information System")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="invite")
    async def invite(self, ctx):
        embed = discord.Embed(
            title="✨ Invite WingsForMyself ✨",
            description="```ansi\n[1;32mClick the button below to add me to your server![0m\n```",
            color=Colors.SUCCESS
        )
        view = View()
        view.add_item(Button(label="🤖 Invite Bot", url=discord.utils.oauth_url(self.bot.user.id, permissions=discord.Permissions(administrator=True)), style=discord.ButtonStyle.green))
        view.add_item(Button(label="💬 Support Server", url="https://discord.gg/xtcy", style=discord.ButtonStyle.blurple))
        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(name="afk")
    async def afk(self, ctx, *, reason: str = "AFK"):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO afk_users (user_id,guild_id,reason,since_time,original_nickname) VALUES (?,?,?,?,?)",
                         (ctx.author.id, ctx.guild.id, reason, datetime.utcnow().isoformat(), ctx.author.nick or ctx.author.name))
        await db.close()
        self.afk_recent[ctx.author.id] = time.time()
        await ctx.send(f"✨ {ctx.author.mention} is now AFK: `{reason}` ✨")

    @commands.hybrid_command(name="remind")
    async def remind(self, ctx, time_str: str, *, msg: str = "Reminder!"):
        parsed = parse_time(time_str)
        if not parsed: return await ctx.send("Invalid time. Use: `10m`, `1h`, `2d`", ephemeral=True)
        db = Database()
        await db.execute("INSERT INTO reminders (user_id,channel_id,message,remind_at) VALUES (?,?,?,?)",
                         (ctx.author.id, ctx.channel.id, msg, (datetime.utcnow()+parsed).isoformat()))
        await db.close()
        await ctx.send(f"✨ Reminder set for `{time_str}`! ✨", ephemeral=True)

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
                            await user.send(f"✨ Reminder: {r[3]} ✨")
                        except:
                            ch = self.bot.get_channel(r[2])
                            if ch:
                                await ch.send(f"{user.mention} ✨ Reminder: {r[3]} ✨")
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
            await ctx.send("✨ Snipes cleared! ✨", ephemeral=True)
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
            await ctx.send("✨ Auto-publish disabled! ✨", ephemeral=True)
        else:
            await db.execute("INSERT INTO guild_settings (guild_id,setting,channel_id,value) VALUES (?,?,?,?)", (ctx.guild.id, "autopublish", ch.id, "1"))
            await ctx.send("✨ Auto-publish enabled! ✨", ephemeral=True)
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
        embed = discord.Embed(title=f"✨ {u.display_name}'s Balance ✨", color=Colors.ECONOMY)
        embed.add_field(name="💰 Wallet", value=f"```{acc['wallet']:,} coins```", inline=True)
        embed.add_field(name="🏦 Bank", value=f"```{acc['bank']:,} coins```", inline=True)
        embed.add_field(name="💎 Net Worth", value=f"```{acc['wallet'] + acc['bank']:,} coins```", inline=True)
        embed.set_footer(text="🍃 Economy System")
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
        await ctx.send(f"✨ Daily Reward: `+{amount}` coins! ✨")

    @commands.hybrid_command(name="work")
    @commands.cooldown(1, 3600, commands.BucketType.user)
    async def work(self, ctx):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amount = random.randint(50, 200)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] + amount)
        await ctx.send(f"✨ Worked hard: `+{amount}` coins! ✨")

    @commands.hybrid_command(name="deposit")
    async def deposit(self, ctx, amount: str):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amt = acc['wallet'] if amount.lower() == "all" else int(amount)
        if amt > acc['wallet']:
            return await ctx.send("Not enough coins in wallet.", ephemeral=True)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] - amt, bank=acc['bank'] + amt)
        await ctx.send(f"✨ Deposited `{amt}` coins to bank! ✨")

    @commands.hybrid_command(name="withdraw")
    async def withdraw(self, ctx, amount: str):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amt = acc['bank'] if amount.lower() == "all" else int(amount)
        if amt > acc['bank']:
            return await ctx.send("Not enough coins in bank.", ephemeral=True)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] + amt, bank=acc['bank'] - amt)
        await ctx.send(f"✨ Withdrew `{amt}` coins from bank! ✨")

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
        await ctx.send(f"✨ Gave `{amount}` coins to {user.mention}! ✨")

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
            await ctx.send(f"✨ Robbed `{stolen}` coins from {user.mention}! ✨")
        else:
            fine = random.randint(20, 80)
            robber = await self.get_account(ctx.author.id, ctx.guild.id)
            await self.update_balance(ctx.author.id, ctx.guild.id, wallet=max(0, robber['wallet'] - fine))
            await ctx.send(f"✨ Caught! Fined `{fine}` coins. ✨")

    # ========== HELP COMMAND (THE RARE ONE) ==========
    @commands.hybrid_command(name="help")
    async def help(self, ctx):
        categories = {
            "📊 Stats": {"color": Colors.PRIMARY, "emoji": "📊", "description": "User & Server Statistics", "commands": [
                ("stats/ui", "Interactive user stats with dropdown menu", "`,,stats @user`"),
                ("si", "Detailed server information", "`,,si`"),
                ("av", "Show user avatar in full resolution", "`,,av @user`"),
                ("sav", "Show server icon", "`,,sav`"),
                ("banner", "Show user banner", "`,,banner @user`"),
                ("sbanner", "Show server banner", "`,,sbanner`")
            ]},
            "🛡️ Moderation": {"color": Colors.MODERATION, "emoji": "🛡️", "description": "Powerful Moderation Tools", "commands": [
                ("ban/unban", "Ban/unban users", "`,,ban @user [reason]`"),
                ("timeout/mute", "Timeout users", "`,,timeout @user 1h`"),
                ("rmute", "Reaction mute (can't send messages)", "`,,rmute @user reason`"),
                ("imute", "Image mute (can't send images)", "`,,imute @user reason`"),
                ("jail/unjail", "Jail system with auto-restore", "`,,jail @user 1h reason`"),
                ("warn/clearwarns", "Warning system", "`,,warn @user reason`"),
                ("purge", "Bulk delete messages", "`,,purge 50`"),
                ("lock/unlock", "Lock/unlock channels", "`,,lock`"),
                ("modsetup", "Auto-setup all moderation roles", "`,,modsetup`")
            ]},
            "🎙️ Voice": {"color": Colors.VC, "emoji": "🎙️", "description": "Temporary Voice Channels", "commands": [
                ("vcsetup", "Easy VC system setup", "`,,vcsetup`"),
                ("vcname", "Rename your VC", "`,,vcname My Room`"),
                ("vclimit", "Set user limit", "`,,vclimit 10`"),
                ("vclock/unlock", "Lock/unlock VC", "`,,vclock`"),
                ("vckick", "Kick user from VC", "`,,vckick @user`"),
                ("vcmute/unmute", "Mute/unmute user", "`,,vcmute @user`"),
                ("vcwhitelist", "Whitelist user", "`,,vcwhitelist @user`"),
                ("vcblock", "Block user", "`,,vcblock @user`"),
                ("vcclaim", "Claim abandoned VC", "`,,vcclaim`"),
                ("vctransfer", "Transfer ownership", "`,,vctransfer @user`")
            ]},
            "💰 Economy": {"color": Colors.ECONOMY, "emoji": "💰", "description": "Earn & Spend Coins", "commands": [
                ("bal", "Check your balance", "`,,bal`"),
                ("daily", "Claim daily reward", "`,,daily`"),
                ("work", "Work for coins", "`,,work`"),
                ("deposit/withdraw", "Bank management", "`,,deposit 100`"),
                ("give", "Give coins to others", "`,,give @user 100`"),
                ("rob", "Try to rob someone", "`,,rob @user`")
            ]},
            "📈 Leveling": {"color": Colors.SUCCESS, "emoji": "📈", "description": "XP & Ranking System", "commands": [
                ("rank", "Check your rank", "`,,rank`"),
                ("lb/leaderboard", "Server leaderboard", "`,,lb`"),
                ("lc", "Level configuration", "`,,lc xp 20`")
            ]},
            "🎭 Roles": {"color": Colors.PRIMARY, "emoji": "🎭", "description": "Advanced Role Management", "commands": [
                ("r give/take", "Give/take roles", "`,,r give @user @role`"),
                ("wl/leave", "Welcome/goodbye messages", "`,,wl channel #welcome`"),
                ("autorole", "Auto-assign roles on join", "`,,autorole add @role`"),
                ("roleall", "Mass assign role", "`,,roleall @role`")
            ]},
            "⚡ Activity Roles": {"color": Colors.WARNING, "emoji": "⚡", "description": "Auto-roles Based on Activity", "commands": [
                ("ar add", "Add activity condition", "`,,ar add @role msg 100`"),
                ("ar remove", "Remove activity role", "`,,ar remove @role`"),
                ("ar check", "Check user progress", "`,,ar check @user`"),
                ("ar list", "List all activity roles", "`,,ar list`")
            ]},
            "😊 Reactions": {"color": Colors.INFO, "emoji": "😊", "description": "Reaction Roles & Popularity", "commands": [
                ("rr", "Set up reaction role", "`,,rr <msgID> :emoji: @role`"),
                ("pop", "Popularity system", "`,,pop on`"),
                ("pop threshold", "Set popularity threshold", "`,,pop threshold 10`")
            ]},
            "🔗 Webhooks": {"color": Colors.WEBHOOK, "emoji": "🔗", "description": "Webhook Manager", "commands": [
                ("webhook", "Open webhook UI", "`,,webhook`"),
                ("whcreate", "Create webhook", "`,,whcreate name`"),
                ("whsend", "Send via webhook", "`,,whsend #channel message`"),
                ("whlist", "List webhooks", "`,,whlist`"),
                ("whdelete", "Delete webhook", "`,,whdelete <id>`")
            ]},
            "🎵 Audiomack": {"color": Colors.PRIMARY, "emoji": "🎵", "description": "Music Scrobbling", "commands": [
                ("scrobble", "Scrobble a song", "`,,scrobble am Song by Artist`"),
                ("np", "Now playing", "`,,np`"),
                ("recent", "Recent scrobbles", "`,,recent`"),
                ("topsongs", "Top songs", "`,,topsongs week`"),
                ("scrobbles", "Scrobble stats", "`,,scrobbles`"),
                ("topscrobblers", "Leaderboard", "`,,topscrobblers`"),
                ("battle", "Music taste battle", "`,,battle @user`")
            ]},
            "🔧 Utility": {"color": Colors.PRIMARY, "emoji": "🔧", "description": "Useful Utilities", "commands": [
                ("snipe/es", "View deleted/edited messages", "`,,snipe`"),
                ("afk", "Set AFK status", "`,,afk eating lunch`"),
                ("remind", "Set a reminder", "`,,remind 10m Meeting`"),
                ("dashboard", "Open web dashboard", "`,,dashboard`"),
                ("embed", "Send custom embed", "`,,embed {json}`"),
                ("ping/uptime", "Bot status", "`,,ping`"),
                ("invite", "Invite the bot", "`,,invite`")
            ]},
            "⚙️ Settings": {"color": Colors.PRIMARY, "emoji": "⚙️", "description": "Server Configuration", "commands": [
                ("prefix", "Change bot prefix", "`,,prefix !`"),
                ("alias", "Command aliases", "`,,alias add ban b`"),
                ("fp", "Fake permissions", "`,,fp add @user kick`"),
                ("settings", "Open settings menu", "`,,settings`")
            ]}
        }
        
        view = RareHelpView(ctx, self.bot, categories)
        embed = discord.Embed(
            title="✨ WELCOME TO WINGSFORMYSELF ✨",
            description="```ansi\n[1;36mThe most advanced Discord bot you'll ever experience.[0m\n\n[1;33m✨ 150+ Commands\n✨ 12 Categories\n✨ Fully Interactive UI\n✨ Real-time Updates[0m\n\n[1;32mClick any button below to explore commands![0m```",
            color=Colors.SUCCESS,
            timestamp=datetime.utcnow()
        )
        embed.set_thumbnail(url=self.bot.user.display_avatar.url)
        embed.set_footer(text=f"🍃 Requested by {ctx.author.name} • Prefix: ,,", icon_url=ctx.author.display_avatar.url)
        await ctx.send(embed=embed, view=view)


async def setup(bot):
    await bot.add_cog(Utility(bot))