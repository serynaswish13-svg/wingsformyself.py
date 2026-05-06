import discord
from discord.ext import commands
from discord.ui import Select, View
from systems.database import Database
from utils.embeds import EmbedBuilder
from utils.formatters import format_duration, format_date, parse_time
from config import Colors, Emojis
from datetime import datetime, timedelta
import asyncio, time, json, random
from collections import deque

# Snipe caches
snipe_cache = {}
esnipe_cache = {}

class HelpSelect(Select):
    def __init__(self, categories, bot):
        self.categories = categories
        self.bot = bot
        options = [discord.SelectOption(label=name, emoji=data['emoji']) for name, data in categories.items()]
        super().__init__(placeholder="Choose a category...", options=options)

    async def callback(self, interaction):
        cat = self.values[0]
        cat_data = self.categories[cat]
        embed = discord.Embed(title=f"{cat_data['emoji']} {cat}", description=cat_data['description'], color=cat_data['color'])
        for cmd, desc, usage in cat_data['commands']:
            embed.add_field(name=f"{cmd} — {desc}", value=usage, inline=False)
        await interaction.response.edit_message(embed=embed, view=self.view)

class HelpView(View):
    def __init__(self, categories, bot):
        super().__init__(timeout=120)
        self.add_item(HelpSelect(categories, bot))

class Utility(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.reminder_task = bot.loop.create_task(self.check_reminders())
        self.start_time = time.time()

    async def cog_unload(self):
        self.reminder_task.cancel()

    async def check_reminders(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                reminders = await db.fetchall(
                    "SELECT * FROM reminders WHERE reminded = 0 AND remind_at <= ?",
                    (datetime.utcnow().isoformat(),)
                )
                for reminder in reminders:
                    user = self.bot.get_user(reminder[1])
                    if user:
                        embed = EmbedBuilder.info("⏰ Reminder", reminder[3])
                        try:
                            await user.send(embed=embed)
                        except:
                            channel = self.bot.get_channel(reminder[2])
                            if channel:
                                try:
                                    await channel.send(f"{user.mention}", embed=embed)
                                except:
                                    pass
                    await db.execute("UPDATE reminders SET reminded = 1 WHERE id = ?", (reminder[0],))
                await db.close()
            except Exception as e:
                print(f"Reminder error: {e}")
            await asyncio.sleep(10)

    # ---- Basic Commands ----
    @commands.hybrid_command(name="ping", description="Check bot latency")
    async def ping(self, ctx):
        latency = round(self.bot.latency * 1000)
        await ctx.send(embed=EmbedBuilder.info("🏓 Pong!", f"**{latency}ms**"))

    @commands.hybrid_command(name="uptime", description="Check bot uptime")
    async def uptime(self, ctx):
        uptime_seconds = int(time.time() - self.start_time)
        await ctx.send(embed=EmbedBuilder.info("⏱️ Uptime", format_duration(uptime_seconds)))

    # ---- User/Server Info ----
    @commands.hybrid_command(name="userinfo", description="Get info about a user")
    async def userinfo(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        embed = discord.Embed(color=target.color if target.color != discord.Color.default() else Colors.PRIMARY)
        embed.set_author(name=str(target), icon_url=target.display_avatar.url)
        embed.set_thumbnail(url=target.display_avatar.url)
        if target.banner:
            embed.set_image(url=target.banner.url)
        embed.add_field(name="ID", value=target.id, inline=True)
        embed.add_field(name="Nickname", value=target.nick or "None", inline=True)
        embed.add_field(name="Created", value=format_date(target.created_at), inline=True)
        embed.add_field(name="Joined", value=format_date(target.joined_at) if target.joined_at else "Unknown", inline=True)
        roles = [r.mention for r in reversed(target.roles) if r.name != "@everyone"]
        embed.add_field(name=f"Roles ({len(roles)})", value=" ".join(roles) if roles else "None", inline=False)
        await ctx.send(embed=embed)

    # ... (include serverinfo, avatar, banner, roleinfo, emoji, invite, afk, remind, suggest, poll – they are the same as before)

    # ---- Economy (basic) ----
    @commands.hybrid_command(name="bal", description="Check your balance")
    async def bal(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        acc = await self.get_account(target.id, ctx.guild.id)
        embed = discord.Embed(title=f"{target.display_name}'s Balance", color=Colors.ECONOMY)
        embed.add_field(name="Wallet", value=f"💰 {acc['wallet']}", inline=True)
        embed.add_field(name="Bank", value=f"🏦 {acc['bank']}", inline=True)
        embed.add_field(name="Net Worth", value=f"💎 {acc['wallet']+acc['bank']}", inline=False)
        await ctx.send(embed=embed)

    async def get_account(self, user_id, guild_id):
        db = Database()
        acc = await db.fetch("SELECT * FROM economy WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        if not acc:
            await db.execute("INSERT INTO economy (user_id, guild_id) VALUES (?,?)", (user_id, guild_id))
            acc = await db.fetch("SELECT * FROM economy WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        return acc

    # ... (daily, work, deposit, withdraw, give, rob – same as previously provided)

    # ---- Snipe / Edit Snipe ----
    @commands.hybrid_command(name="snipe", description="Snipe the last deleted message")
    async def snipe(self, ctx, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        if target.id not in snipe_cache or not snipe_cache[target.id]:
            return await ctx.send(embed=EmbedBuilder.error("Nothing to snipe"), ephemeral=True)
        msgs = snipe_cache[target.id]
        view = SnipeView(msgs, ctx.author)
        embed = view.build_embed(0)
        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(name="es", description="Snipe the last edited message")
    async def es(self, ctx, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        if target.id not in esnipe_cache or not esnipe_cache[target.id]:
            return await ctx.send(embed=EmbedBuilder.error("Nothing to edit-snipe"), ephemeral=True)
        msgs = esnipe_cache[target.id]
        view = ESnipeView(msgs, ctx.author)
        embed = view.build_embed(0)
        await ctx.send(embed=embed, view=view)

    # ---- Embed Builder ----
    @commands.hybrid_command(name="embed", description="Create an embed from JSON")
    async def embed_builder(self, ctx, *, json_input: str):
        try:
            data = json.loads(json_input)
            embed = discord.Embed.from_dict(data)
            await ctx.send(embed=embed, content="Preview:")
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error("Invalid JSON", str(e)), ephemeral=True)

    # ---- Auto-publish ----
    @commands.hybrid_command(name="autopublish", description="Toggle auto-publishing in announcement channels")
    @commands.has_permissions(manage_messages=True)
    async def autopublish(self, ctx, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        if not target.is_news():
            return await ctx.send(embed=EmbedBuilder.error("Not an announcement channel"), ephemeral=True)
        db = Database()
        existing = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='autopublish' AND channel_id=?", (ctx.guild.id, target.id))
        if existing:
            await db.execute("DELETE FROM guild_settings WHERE guild_id=? AND setting='autopublish' AND channel_id=?", (ctx.guild.id, target.id))
            await ctx.send(embed=EmbedBuilder.success("Auto-publish disabled", f"{target.mention}"))
        else:
            await db.execute("INSERT INTO guild_settings (guild_id, setting, channel_id, value) VALUES (?,?,?,?)", (ctx.guild.id, "autopublish", target.id, "1"))
            await ctx.send(embed=EmbedBuilder.success("Auto-publish enabled", f"{target.mention}"))

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.guild and message.channel.is_news():
            db = Database()
            row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='autopublish' AND channel_id=?", (message.guild.id, message.channel.id))
            if row:
                try:
                    await message.publish()
                except:
                    pass

    # ---- Help (Dropdown) ----
    @commands.hybrid_command(name="help", description="Show the help menu")
    async def help(self, ctx):
        categories = {
            "🛡️ Moderation": {"emoji": "🛡️", "color": Colors.MODERATION, "description": "All moderation commands.", "commands": [
                ("ban/unban", "Ban/unban members", "`,,ban @user [reason]`"),
                ("timeout/mute", "Timeout a member", "`,,timeout @user 1h`"),
                ("rmute/imute", "Reaction/Image mutes", "`,,rmute @user` / `,,imute @user`"),
                ("jail/unjail", "Jail system", "`,,jail @user`"),
                ("warn/warnings", "Warning system", "`,,warn @user <reason>`"),
                ("purge/slowmode", "Message cleanup", "`,,purge 10`"),
                ("snipe/clearsnipe/es", "View deleted/edited messages", "`,,snipe`"),
                ("modlogs/modlogschannel", "Moderation history", "`,,modlogs @user`"),
                ("modsetup", "Auto‑setup all moderation", "`,,modsetup`")
            ]},
            # ... (add other categories as before, voice, economy, utility, etc.)
        }
        view = HelpView(categories, self.bot)
        embed = discord.Embed(title="Not sure where to start?", description="Choose a category below to see commands.", color=Colors.PRIMARY)
        await ctx.send(embed=embed, view=view)

    # Keep the old docs command for text‑based help
    @commands.hybrid_command(name="docs", description="Text documentation")
    async def docs(self, ctx, *, category: str = None):
        # same as before
        pass

async def setup(bot):
    await bot.add_cog(Utility(bot))