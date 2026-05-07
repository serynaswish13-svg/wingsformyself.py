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

# ------------------ Help UI ------------------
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

# ------------------ Snipe UI ------------------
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
        embed = discord.Embed(description=msg.get('content') or "*No text*", timestamp=msg['timestamp'])
        embed.set_author(name=msg['author'].display_name, icon_url=msg['author'].display_avatar.url)
        if msg.get('attachments'):
            embed.set_image(url=msg['attachments'][0])
        embed.set_footer(text=f"Snipe {idx+1}/{len(self.messages)}")
        return embed

    @discord.ui.button(label="◀", style=discord.ButtonStyle.gray)
    async def prev(self, interaction, button):
        if interaction.user != self.user:
            return await interaction.response.send_message("Not your snipe!", ephemeral=True)
        self.index -= 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.index), view=self)

    @discord.ui.button(label="▶", style=discord.ButtonStyle.gray)
    async def next(self, interaction, button):
        if interaction.user != self.user:
            return await interaction.response.send_message("Not your snipe!", ephemeral=True)
        self.index += 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.index), view=self)

class ESnipeView(View):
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
        embed = discord.Embed(timestamp=msg['timestamp'])
        embed.set_author(name=msg['author'].display_name, icon_url=msg['author'].display_avatar.url)
        embed.add_field(name="Before", value=msg['before'][:1024] or "None", inline=False)
        embed.add_field(name="After", value=msg['after'][:1024] or "None", inline=False)
        embed.set_footer(text=f"Edit snipe {idx+1}/{len(self.messages)}")
        return embed

    @discord.ui.button(label="◀", style=discord.ButtonStyle.gray)
    async def prev(self, interaction, button):
        if interaction.user != self.user:
            return await interaction.response.send_message("Not your snipe!", ephemeral=True)
        self.index -= 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.index), view=self)

    @discord.ui.button(label="▶", style=discord.ButtonStyle.gray)
    async def next(self, interaction, button):
        if interaction.user != self.user:
            return await interaction.response.send_message("Not your snipe!", ephemeral=True)
        self.index += 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.index), view=self)

class Utility(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.reminder_task = bot.loop.create_task(self.check_reminders())
        self.start_time = time.time()
        # AFK recent-sets to avoid instant welcome back
        self.afk_recent = {}  # user_id -> timestamp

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

    # ---------- Basic ----------
    @commands.hybrid_command(name="ping")
    async def ping(self, ctx):
        latency = round(self.bot.latency * 1000)
        await ctx.send(embed=EmbedBuilder.info("🏓 Pong!", f"**{latency}ms**"))

    @commands.hybrid_command(name="uptime")
    async def uptime(self, ctx):
        uptime_seconds = int(time.time() - self.start_time)
        await ctx.send(embed=EmbedBuilder.info("⏱️ Uptime", format_duration(uptime_seconds)))

    @commands.hybrid_command(name="userinfo")
    async def userinfo(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        embed = discord.Embed(color=target.color if target.color != discord.Color.default() else Colors.PRIMARY)
        embed.set_author(name=str(target), icon_url=target.display_avatar.url)
        embed.set_thumbnail(url=target.display_avatar.url)
        if target.banner:
            embed.set_image(url=target.banner.url)
        embed.add_field(name="ID", value=target.id, inline=True)
        embed.add_field(name="Created", value=format_date(target.created_at), inline=True)
        embed.add_field(name="Joined", value=format_date(target.joined_at) if target.joined_at else "Unknown", inline=True)
        roles = [r.mention for r in reversed(target.roles) if r.name != "@everyone"]
        embed.add_field(name=f"Roles ({len(roles)})", value=" ".join(roles) if roles else "None", inline=False)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="serverinfo")
    async def serverinfo(self, ctx):
        guild = ctx.guild
        embed = discord.Embed(color=Colors.PRIMARY)
        embed.set_author(name=guild.name, icon_url=guild.icon.url if guild.icon else None)
        embed.set_thumbnail(url=guild.icon.url if guild.icon else None)
        embed.add_field(name="Owner", value=guild.owner.mention if guild.owner else "Unknown", inline=True)
        embed.add_field(name="Created", value=format_date(guild.created_at), inline=True)
        embed.add_field(name="Members", value=str(guild.member_count), inline=True)
        embed.add_field(name="Channels", value=f"{len(guild.text_channels)} text | {len(guild.voice_channels)} voice", inline=True)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="avatar")
    async def avatar(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        embed = discord.Embed(title=f"Avatar: {target.display_name}", color=Colors.PRIMARY)
        embed.set_image(url=target.display_avatar.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="invite")
    async def invite(self, ctx):
        invite_url = discord.utils.oauth_url(self.bot.user.id, permissions=discord.Permissions(administrator=True))
        await ctx.send(embed=EmbedBuilder.info("🔗 Invite", f"[Click here]({invite_url})"))

    # ---------- AFK (fixed) ----------
    @commands.hybrid_command(name="afk")
    async def afk(self, ctx, *, reason: str = "AFK"):
        db = Database()
        now = datetime.utcnow()
        await db.execute(
            "INSERT OR REPLACE INTO afk_users (user_id, guild_id, reason, since_time, original_nickname) VALUES (?,?,?,?,?)",
            (ctx.author.id, ctx.guild.id, reason, now.isoformat(), ctx.author.nick or ctx.author.name)
        )
        await db.close()
        # Prevent triggering the on_message auto-remove for this command's own message
        self.afk_recent[ctx.author.id] = time.time()
        try:
            if not ctx.author.nick or not ctx.author.nick.startswith("[AFK]"):
                await ctx.author.edit(nick=f"[AFK] {ctx.author.display_name}"[:32])
        except:
            pass
        embed = discord.Embed(
            description=f"{ctx.author.mention} is now AFK: **{reason}**",
            color=Colors.SUCCESS
        )
        embed.set_footer(text="I'll let people know when they mention you.")
        await ctx.send(embed=embed)

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        # AFK return check (with recent filter)
        now = time.time()
        if message.author.id in self.afk_recent:
            # If set less than 2 seconds ago, ignore
            if now - self.afk_recent[message.author.id] < 2.0:
                return
            else:
                del self.afk_recent[message.author.id]

        db = Database()
        afk = await db.fetch("SELECT * FROM afk_users WHERE user_id=? AND guild_id=?", (message.author.id, message.guild.id))
        if afk:
            await db.execute("DELETE FROM afk_users WHERE user_id=? AND guild_id=?", (message.author.id, message.guild.id))
            await db.close()
            try:
                if message.author.nick and message.author.nick.startswith("[AFK]"):
                    await message.author.edit(nick=afk[4])
            except:
                pass
            embed = discord.Embed(
                description=f"👋 Welcome back, {message.author.mention}! Your AFK has been removed.",
                color=Colors.SUCCESS
            )
            await message.channel.send(embed=embed, delete_after=5)
            return

        # AFK mentions
        if message.mentions:
            for mention in message.mentions:
                if mention.id == message.author.id:
                    continue
                afk_user = await db.fetch("SELECT * FROM afk_users WHERE user_id=? AND guild_id=?", (mention.id, message.guild.id))
                if afk_user:
                    since = datetime.fromisoformat(afk_user[3]) if isinstance(afk_user[3], str) else afk_user[3]
                    embed = discord.Embed(
                        description=f"💤 {mention.mention} is AFK: **{afk_user[2]}**",
                        color=Colors.INFO
                    )
                    embed.set_footer(text=f"AFK since {format_date(since)}")
                    await message.channel.send(embed=embed)
        await db.close()

    # ---------- Remind ----------
    @commands.hybrid_command(name="remind")
    async def remind(self, ctx, time_str: str, *, message: str = "Reminder!"):
        parsed = parse_time(time_str)
        if not parsed:
            return await ctx.send(embed=EmbedBuilder.error("Invalid Time", "Use format like: 10m, 2h, 1d"), ephemeral=True)
        remind_at = datetime.utcnow() + parsed
        db = Database()
        await db.execute(
            "INSERT INTO reminders (user_id, channel_id, message, remind_at) VALUES (?, ?, ?, ?)",
            (ctx.author.id, ctx.channel.id, message, remind_at.isoformat())
        )
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Reminder Set!", f"I'll remind you {format_date(remind_at)}"))

    # ---------- Economy (unchanged) ----------
    async def get_account(self, user_id, guild_id):
        db = Database()
        acc = await db.fetch("SELECT * FROM economy WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        if not acc:
            await db.execute("INSERT INTO economy (user_id, guild_id) VALUES (?,?)", (user_id, guild_id))
            acc = await db.fetch("SELECT * FROM economy WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        return acc

    async def update_balance(self, user_id, guild_id, wallet=None, bank=None):
        db = Database()
        if wallet is not None:
            await db.execute("UPDATE economy SET wallet=? WHERE user_id=? AND guild_id=?", (wallet, user_id, guild_id))
        if bank is not None:
            await db.execute("UPDATE economy SET bank=? WHERE user_id=? AND guild_id=?", (bank, user_id, guild_id))

    @commands.hybrid_command(name="bal")
    async def bal(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        acc = await self.get_account(target.id, ctx.guild.id)
        embed = discord.Embed(title=f"{target.display_name}'s Balance", color=Colors.ECONOMY)
        embed.add_field(name="Wallet", value=f"💰 {acc['wallet']}", inline=True)
        embed.add_field(name="Bank", value=f"🏦 {acc['bank']}", inline=True)
        embed.add_field(name="Net Worth", value=f"💎 {acc['wallet']+acc['bank']}", inline=False)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="daily")
    @commands.cooldown(1, 86400, commands.BucketType.user)
    async def daily(self, ctx):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        now = datetime.utcnow()
        last = acc['last_daily']
        if last:
            last = datetime.fromisoformat(last) if isinstance(last, str) else last
            if (now - last).total_seconds() < 86400:
                remain = timedelta(seconds=86400 - (now - last).total_seconds())
                return await ctx.send(embed=EmbedBuilder.error("Already claimed", f"Try again in {remain}"), ephemeral=True)
        amount = random.randint(100, 300)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] + amount)
        db = Database()
        await db.execute("UPDATE economy SET last_daily=? WHERE user_id=? AND guild_id=?", (now.isoformat(), ctx.author.id, ctx.guild.id))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Daily", f"You received {amount} coins!"))

    @commands.hybrid_command(name="work")
    @commands.cooldown(1, 3600, commands.BucketType.user)
    async def work(self, ctx):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amount = random.randint(50, 200)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] + amount)
        await ctx.send(embed=EmbedBuilder.success("Work", f"You earned {amount} coins!"))

    @commands.hybrid_command(name="deposit")
    async def deposit(self, ctx, amount: str):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        if amount.lower() == "all":
            amount = acc['wallet']
        else:
            amount = int(amount)
        if amount > acc['wallet']:
            return await ctx.send(embed=EmbedBuilder.error("Not enough", "Wallet balance insufficient."), ephemeral=True)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] - amount, bank=acc['bank'] + amount)
        await ctx.send(embed=EmbedBuilder.success("Deposited", f"{amount} coins moved to bank."))

    @commands.hybrid_command(name="withdraw")
    async def withdraw(self, ctx, amount: str):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        if amount.lower() == "all":
            amount = acc['bank']
        else:
            amount = int(amount)
        if amount > acc['bank']:
            return await ctx.send(embed=EmbedBuilder.error("Not enough", "Bank balance insufficient."), ephemeral=True)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet'] + amount, bank=acc['bank'] - amount)
        await ctx.send(embed=EmbedBuilder.success("Withdrawn", f"{amount} coins withdrawn."))

    @commands.hybrid_command(name="give")
    async def give(self, ctx, user: discord.Member, amount: int):
        if amount <= 0:
            return await ctx.send(embed=EmbedBuilder.error("Invalid amount", "Amount must be positive."), ephemeral=True)
        giver = await self.get_account(ctx.author.id, ctx.guild.id)
        if giver['wallet'] < amount:
            return await ctx.send(embed=EmbedBuilder.error("Not enough coins", "Your wallet doesn't have that many coins."), ephemeral=True)
        receiver = await self.get_account(user.id, ctx.guild.id)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=giver['wallet'] - amount)
        await self.update_balance(user.id, ctx.guild.id, wallet=receiver['wallet'] + amount)
        await ctx.send(embed=EmbedBuilder.success("Sent", f"Gave {amount} coins to {user.mention}"))

    @commands.hybrid_command(name="rob")
    @commands.cooldown(1, 7200, commands.BucketType.user)
    async def rob(self, ctx, user: discord.Member):
        if user == ctx.author:
            return await ctx.send(embed=EmbedBuilder.error("Nope", "You can't rob yourself."), ephemeral=True)
        target = await self.get_account(user.id, ctx.guild.id)
        if target['wallet'] < 50:
            return await ctx.send(embed=EmbedBuilder.error("Not worth it", "That user has less than 50 coins."), ephemeral=True)
        success = random.random() < 0.4
        if success:
            stolen = random.randint(10, min(100, target['wallet']))
            await self.update_balance(user.id, ctx.guild.id, wallet=target['wallet'] - stolen)
            robber = await self.get_account(ctx.author.id, ctx.guild.id)
            await self.update_balance(ctx.author.id, ctx.guild.id, wallet=robber['wallet'] + stolen)
            await ctx.send(embed=EmbedBuilder.success("Robbery", f"You stole {stolen} coins from {user.mention}!"))
        else:
            fine = random.randint(20, 80)
            robber = await self.get_account(ctx.author.id, ctx.guild.id)
            new_wallet = max(0, robber['wallet'] - fine)
            await self.update_balance(ctx.author.id, ctx.guild.id, wallet=new_wallet)
            await ctx.send(embed=EmbedBuilder.error("Caught", f"You were caught and fined {fine} coins."))

    # ---------- Snipe ----------
    @commands.hybrid_command(name="snipe")
    async def snipe(self, ctx, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        cache = getattr(self.bot, 'snipe_cache', {})
        if target.id not in cache or not cache[target.id]:
            return await ctx.send(embed=EmbedBuilder.error("Nothing to snipe", "No recently deleted messages."), ephemeral=True)
        msgs = cache[target.id]
        view = SnipeView(msgs, ctx.author)
        await ctx.send(embed=view.build_embed(0), view=view)

    @commands.hybrid_command(name="es")
    async def es(self, ctx, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        cache = getattr(self.bot, 'esnipe_cache', {})
        if target.id not in cache or not cache[target.id]:
            return await ctx.send(embed=EmbedBuilder.error("Nothing to edit-snipe", "No recently edited messages."), ephemeral=True)
        msgs = cache[target.id]
        view = ESnipeView(msgs, ctx.author)
        await ctx.send(embed=view.build_embed(0), view=view)

    @commands.hybrid_command(name="clearsnipe")
    @commands.has_permissions(manage_messages=True)
    async def clearsnipe(self, ctx, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        cache = getattr(self.bot, 'snipe_cache', {})
        if target.id in cache:
            del cache[target.id]
            await ctx.send(embed=EmbedBuilder.success("Snipes Cleared", f"Cache cleared for {target.mention}"), ephemeral=True)
        else:
            await ctx.send(embed=EmbedBuilder.info("Already Clear", "No snipes to clear."), ephemeral=True)

    # ---------- Embed Builder ----------
    @commands.hybrid_command(name="embed")
    async def embed_builder(self, ctx, *, json_input: str):
        try:
            data = json.loads(json_input)
            embed = discord.Embed.from_dict(data)
            await ctx.send(embed=embed, content="Preview:")
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error("Invalid JSON", str(e)), ephemeral=True)

    # ---------- Auto-publish ----------
    @commands.hybrid_command(name="autopublish")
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
    async def on_autopublish_message(self, message):
        if message.guild and message.channel.is_news():
            db = Database()
            row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='autopublish' AND channel_id=?", (message.guild.id, message.channel.id))
            if row:
                try:
                    await message.publish()
                except:
                    pass

    # ---------- Help (Dropdown) ----------
    @commands.hybrid_command(name="help")
    async def help(self, ctx):
        categories = {
            "🛡️ Moderation": {"emoji": "🛡️", "color": Colors.MODERATION, "description": "All moderation commands.", "commands": [
                ("ban/unban", "Ban/unban members", "`,,ban @user [reason]`"),
                ("timeout/mute", "Timeout a member", "`,,timeout @user 1h`"),
                ("rmute/imute", "Reaction/Image mutes", "`,,rmute @user` / `,,imute @user`"),
                ("jail/unjail", "Jail system", "`,,jail @user`"),
                ("warn/warnings", "Warning system", "`,,warn @user <reason>`"),
                ("purge/slowmode", "Message cleanup", "`,,purge 10`"),
                ("modsetup", "Auto‑setup all moderation", "`,,modsetup`")
            ]},
            "🎤 Voice": {"emoji": "🎤", "color": Colors.VC, "description": "Temporary voice channels.", "commands": [
                ("vcsetup", "Create the VC system", "`,,vcsetup`"),
                ("vcname/vclimit", "Rename/limit your VC", "`,,vcname <name>`"),
                ("vclock/unlock", "Lock/unlock VC", "`,,vclock`")
            ]},
            "💰 Economy": {"emoji": "💰", "color": Colors.ECONOMY, "description": "Earn and spend coins.", "commands": [
                ("bal", "Check balance", "`,,bal`"),
                ("daily", "Daily reward", "`,,daily`"),
                ("work", "Work for coins", "`,,work`"),
                ("deposit/withdraw", "Bank management", "`,,deposit all`"),
                ("give/rob", "Transfer coins", "`,,give @user 100`")
            ]},
            "📈 Leveling": {"emoji": "📈", "color": Colors.SUCCESS, "description": "XP & ranking system.", "commands": [
                ("rank", "Check your rank", "`,,rank`"),
                ("leaderboard", "Top members", "`,,lb`"),
                ("levelconfig", "Configure leveling", "`,,levelconfig xp 20`")
            ]},
            "👥 Roles": {"emoji": "👥", "color": Colors.PRIMARY, "description": "Role management.", "commands": [
                ("role create/delete", "Create/delete roles", "`,,role create Member`"),
                ("role color/rename", "Edit roles", "`,,role color @role ff0000`"),
                ("role restore", "Auto‑restore on rejoin", "`,,role restore toggle`")
            ]},
            "🏆 Activity Roles": {"emoji": "🏆", "color": Colors.WARNING, "description": "Auto‑roles by activity.", "commands": [
                ("activityrole add", "Add condition", "`,,activityrole add @Active level 10`"),
                ("activityrole list", "List activity roles", "`,,activityrole list`")
            ]},
            "🎯 Reactions": {"emoji": "🎯", "color": Colors.INFO, "description": "Reaction roles & popularity.", "commands": [
                ("rr", "Set reaction role", "`,,rr <msgID> :emoji: @role`"),
                ("popularity", "Configure popularity", "`,,popularity threshold 10`")
            ]},
            "🔗 Webhooks": {"emoji": "🔗", "color": Colors.WEBHOOK, "description": "Webhook manager (UI).", "commands": [
                ("webhook", "Open webhook UI", "`,,webhook`"),
                ("whcreate/whsend", "Quick webhook commands", "`,,whcreate myhook`")
            ]},
            "📌 Other": {"emoji": "📌", "color": Colors.PRIMARY, "description": "Snipe, embed, AFK, etc.", "commands": [
                ("snipe/es", "View deleted/edited messages", "`,,snipe` / `,,es`"),
                ("embed", "Create embed from JSON", "`,,embed <json>`"),
                ("autopublish", "Auto‑publish announcements", "`,,autopublish`"),
                ("afk", "Set AFK status", "`,,afk <reason>`"),
                ("remind", "Set a reminder", "`,,remind 1h <msg>`"),
                ("userinfo/serverinfo", "Info commands", "`,,userinfo`")
            ]},
            "⚙️ Settings": {"emoji": "⚙️", "color": Colors.PRIMARY, "description": "Server settings.", "commands": [
                ("settings", "Open settings menu", "`,,settings`"),
                ("prefix", "Change prefix", "`,,prefix !`"),
                ("alias", "Command aliases", "`,,alias add ban b`")
            ]}
        }
        view = HelpView(categories, self.bot)
        embed = discord.Embed(title="🦋 WingsForMyself Help", description="Choose a category below to see commands.", color=Colors.PRIMARY)
        await ctx.send(embed=embed, view=view)

async def setup(bot):
    await bot.add_cog(Utility(bot))