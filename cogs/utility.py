import discord
from discord.ext import commands
from discord.ui import Select, View
from systems.database import Database
from utils.formatters import format_duration, format_date, parse_time
from config import Colors
from datetime import datetime, timedelta
import asyncio, time, json, random
from collections import deque

class HelpSelect(Select):
    def __init__(self, categories, bot):
        self.categories = categories
        self.bot = bot
        options = [discord.SelectOption(label=name) for name in categories]
        super().__init__(placeholder="Choose a category...", options=options)

    async def callback(self, interaction):
        cat = self.values[0]
        cat_data = self.categories[cat]
        embed = discord.Embed(title=cat, description=cat_data['description'], color=cat_data['color'])
        for cmd, desc, usage in cat_data['commands']:
            embed.add_field(name=f"{cmd} — {desc}", value=usage, inline=False)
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
        embed = discord.Embed(description=msg.get('content') or "*No text*", timestamp=msg['timestamp'])
        embed.set_author(name=msg['author'].display_name, icon_url=msg['author'].display_avatar.url)
        if msg.get('attachments'):
            embed.set_image(url=msg['attachments'][0])
        embed.set_footer(text=f"Snipe {idx+1}/{len(self.messages)}")
        return embed

    @discord.ui.button(label="<", style=discord.ButtonStyle.gray)
    async def prev(self, interaction, button):
        if interaction.user != self.user: return await interaction.response.send_message("Not yours.", ephemeral=True)
        self.index -= 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.index), view=self)

    @discord.ui.button(label=">", style=discord.ButtonStyle.gray)
    async def next(self, interaction, button):
        if interaction.user != self.user: return await interaction.response.send_message("Not yours.", ephemeral=True)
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

    @discord.ui.button(label="<", style=discord.ButtonStyle.gray)
    async def prev(self, interaction, button):
        if interaction.user != self.user: return await interaction.response.send_message("Not yours.", ephemeral=True)
        self.index -= 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.index), view=self)

    @discord.ui.button(label=">", style=discord.ButtonStyle.gray)
    async def next(self, interaction, button):
        if interaction.user != self.user: return await interaction.response.send_message("Not yours.", ephemeral=True)
        self.index += 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.index), view=self)

class Utility(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.reminder_task = bot.loop.create_task(self.check_reminders())
        self.start_time = time.time()
        self.afk_recent = {}

    async def cog_unload(self):
        self.reminder_task.cancel()

    async def check_reminders(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                rows = await db.fetchall("SELECT * FROM reminders WHERE reminded=0 AND remind_at <= ?", (datetime.utcnow().isoformat(),))
                for r in rows:
                    user = self.bot.get_user(r[1])
                    if user:
                        try:
                            await user.send(f"Reminder: {r[3]}")
                        except:
                            ch = self.bot.get_channel(r[2])
                            if ch: await ch.send(f"{user.mention} Reminder: {r[3]}")
                    await db.execute("UPDATE reminders SET reminded=1 WHERE id=?", (r[0],))
                await db.close()
            except: pass
            await asyncio.sleep(10)

    @commands.hybrid_command(name="ping")
    async def ping(self, ctx):
        await ctx.send(f"Pong! {round(self.bot.latency*1000)}ms")

    @commands.hybrid_command(name="uptime")
    async def uptime(self, ctx):
        await ctx.send(f"Uptime: {format_duration(int(time.time()-self.start_time))}")
        
        @commands.hybrid_command(name="dashboard")
async def dashboard(self, ctx):
    """Send a link to the bot's web dashboard."""
    await ctx.send("Dashboard: https://wingsformyself-py.onrender.com")

    @commands.hybrid_command(name="userinfo")
    async def userinfo(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        embed = discord.Embed(color=target.color if target.color != discord.Color.default() else Colors.PRIMARY)
        embed.set_author(name=str(target), icon_url=target.display_avatar.url)
        embed.add_field(name="ID", value=target.id)
        embed.add_field(name="Created", value=format_date(target.created_at))
        embed.add_field(name="Joined", value=format_date(target.joined_at) if target.joined_at else "Unknown")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="serverinfo")
    async def serverinfo(self, ctx):
        g = ctx.guild
        embed = discord.Embed(color=Colors.PRIMARY)
        embed.set_author(name=g.name, icon_url=g.icon.url if g.icon else None)
        embed.add_field(name="Owner", value=g.owner.mention if g.owner else "Unknown")
        embed.add_field(name="Created", value=format_date(g.created_at))
        embed.add_field(name="Members", value=g.member_count)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="avatar")
    async def avatar(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        embed = discord.Embed(title=target.display_name)
        embed.set_image(url=target.display_avatar.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="invite")
    async def invite(self, ctx):
        await ctx.send(f"Invite: {discord.utils.oauth_url(self.bot.user.id, permissions=discord.Permissions(administrator=True))}")

    @commands.hybrid_command(name="afk")
    async def afk(self, ctx, *, reason: str = "AFK"):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO afk_users (user_id,guild_id,reason,since_time,original_nickname) VALUES (?,?,?,?,?)",
            (ctx.author.id, ctx.guild.id, reason, datetime.utcnow().isoformat(), ctx.author.nick or ctx.author.name)
        )
        await db.close()
        self.afk_recent[ctx.author.id] = time.time()
        await ctx.send(f"{ctx.author.mention} is now AFK: {reason}")

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return

        # Skip if user just set AFK (within 2 seconds)
        if message.author.id in self.afk_recent:
            if time.time() - self.afk_recent[message.author.id] < 2:
                return
            else:
                del self.afk_recent[message.author.id]

        db = Database()
        afk = await db.fetch("SELECT * FROM afk_users WHERE user_id=? AND guild_id=?", (message.author.id, message.guild.id))
        if afk:
            await db.execute("DELETE FROM afk_users WHERE user_id=? AND guild_id=?", (message.author.id, message.guild.id))
            await db.close()
            await message.channel.send(f"Welcome back {message.author.mention}, AFK removed.", delete_after=5)
            return

        for m in message.mentions:
            if m.id == message.author.id:
                continue
            afk_u = await db.fetch("SELECT * FROM afk_users WHERE user_id=? AND guild_id=?", (m.id, message.guild.id))
            if afk_u:
                since = datetime.fromisoformat(afk_u[3]) if isinstance(afk_u[3], str) else afk_u[3]
                await message.channel.send(f"{m.mention} is AFK: {afk_u[2]} (since {format_date(since)})")
        await db.close()

    @commands.hybrid_command(name="remind")
    async def remind(self, ctx, time_str: str, *, msg: str = "Reminder!"):
        parsed = parse_time(time_str)
        if not parsed: return await ctx.send("Invalid time. Use 10m, 2h, 1d.", ephemeral=True)
        db = Database()
        await db.execute("INSERT INTO reminders (user_id,channel_id,message,remind_at) VALUES (?,?,?,?)", (ctx.author.id, ctx.channel.id, msg, (datetime.utcnow()+parsed).isoformat()))
        await db.close()
        await ctx.send("Reminder set.", ephemeral=True)

    async def get_account(self, uid, gid):
        db = Database()
        acc = await db.fetch("SELECT * FROM economy WHERE user_id=? AND guild_id=?", (uid, gid))
        if not acc:
            await db.execute("INSERT INTO economy (user_id,guild_id) VALUES (?,?)", (uid, gid))
            acc = await db.fetch("SELECT * FROM economy WHERE user_id=? AND guild_id=?", (uid, gid))
        return acc

    async def update_balance(self, uid, gid, wallet=None, bank=None):
        db = Database()
        if wallet is not None: await db.execute("UPDATE economy SET wallet=? WHERE user_id=? AND guild_id=?", (wallet, uid, gid))
        if bank is not None: await db.execute("UPDATE economy SET bank=? WHERE user_id=? AND guild_id=?", (bank, uid, gid))

    @commands.hybrid_command(name="bal")
    async def bal(self, ctx, user: discord.Member = None):
        u = user or ctx.author
        acc = await self.get_account(u.id, ctx.guild.id)
        await ctx.send(f"{u.display_name}: Wallet {acc['wallet']} | Bank {acc['bank']} | Net {acc['wallet']+acc['bank']}")

    @commands.hybrid_command(name="daily")
    @commands.cooldown(1, 86400, commands.BucketType.user)
    async def daily(self, ctx):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amount = random.randint(100, 300)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet']+amount)
        db = Database()
        await db.execute("UPDATE economy SET last_daily=? WHERE user_id=? AND guild_id=?", (datetime.utcnow().isoformat(), ctx.author.id, ctx.guild.id))
        await db.close()
        await ctx.send(f"Daily: +{amount} coins.")

    @commands.hybrid_command(name="work")
    @commands.cooldown(1, 3600, commands.BucketType.user)
    async def work(self, ctx):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amount = random.randint(50, 200)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet']+amount)
        await ctx.send(f"Work: +{amount} coins.")

    @commands.hybrid_command(name="deposit")
    async def deposit(self, ctx, amount: str):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amt = acc['wallet'] if amount.lower() == "all" else int(amount)
        if amt > acc['wallet']: return await ctx.send("Not enough.", ephemeral=True)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet']-amt, bank=acc['bank']+amt)
        await ctx.send(f"Deposited {amt}.")

    @commands.hybrid_command(name="withdraw")
    async def withdraw(self, ctx, amount: str):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amt = acc['bank'] if amount.lower() == "all" else int(amount)
        if amt > acc['bank']: return await ctx.send("Not enough.", ephemeral=True)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet']+amt, bank=acc['bank']-amt)
        await ctx.send(f"Withdrew {amt}.")

    @commands.hybrid_command(name="give")
    async def give(self, ctx, user: discord.Member, amount: int):
        giver = await self.get_account(ctx.author.id, ctx.guild.id)
        if giver['wallet'] < amount: return await ctx.send("Not enough.", ephemeral=True)
        receiver = await self.get_account(user.id, ctx.guild.id)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=giver['wallet']-amount)
        await self.update_balance(user.id, ctx.guild.id, wallet=receiver['wallet']+amount)
        await ctx.send(f"Gave {amount} to {user.mention}.")

    @commands.hybrid_command(name="rob")
    @commands.cooldown(1, 7200, commands.BucketType.user)
    async def rob(self, ctx, user: discord.Member):
        target = await self.get_account(user.id, ctx.guild.id)
        if target['wallet'] < 50: return await ctx.send("Not worth it.", ephemeral=True)
        if random.random() < 0.4:
            stolen = random.randint(10, min(100, target['wallet']))
            await self.update_balance(user.id, ctx.guild.id, wallet=target['wallet']-stolen)
            robber = await self.get_account(ctx.author.id, ctx.guild.id)
            await self.update_balance(ctx.author.id, ctx.guild.id, wallet=robber['wallet']+stolen)
            await ctx.send(f"Robbed {stolen} from {user.mention}.")
        else:
            fine = random.randint(20, 80)
            robber = await self.get_account(ctx.author.id, ctx.guild.id)
            await self.update_balance(ctx.author.id, ctx.guild.id, wallet=max(0, robber['wallet']-fine))
            await ctx.send(f"Caught! Fined {fine}.")

    @commands.hybrid_command(name="snipe")
    async def snipe(self, ctx, channel: discord.TextChannel = None):
        ch = channel or ctx.channel
        cache = getattr(self.bot, 'snipe_cache', {})
        if ch.id not in cache or not cache[ch.id]: return await ctx.send("Nothing to snipe.", ephemeral=True)
        msgs = cache[ch.id]
        view = SnipeView(msgs, ctx.author)
        await ctx.send(embed=view.build_embed(0), view=view)

    @commands.hybrid_command(name="es")
    async def es(self, ctx, channel: discord.TextChannel = None):
        ch = channel or ctx.channel
        cache = getattr(self.bot, 'esnipe_cache', {})
        if ch.id not in cache or not cache[ch.id]: return await ctx.send("Nothing to edit-snipe.", ephemeral=True)
        msgs = cache[ch.id]
        view = ESnipeView(msgs, ctx.author)
        await ctx.send(embed=view.build_embed(0), view=view)

    @commands.hybrid_command(name="clearsnipe")
    @commands.has_permissions(manage_messages=True)
    async def clearsnipe(self, ctx, channel: discord.TextChannel = None):
        ch = channel or ctx.channel
        cache = getattr(self.bot, 'snipe_cache', {})
        if ch.id in cache:
            del cache[ch.id]
            await ctx.send("Snipes cleared.", ephemeral=True)
        else:
            await ctx.send("No snipes to clear.", ephemeral=True)

    @commands.hybrid_command(name="embed")
    async def embed_builder(self, ctx, *, json_input: str):
        try:
            embed = discord.Embed.from_dict(json.loads(json_input))
            await ctx.send(embed=embed)
        except:
            await ctx.send("Invalid JSON.", ephemeral=True)

    @commands.hybrid_command(name="autopublish")
    @commands.has_permissions(manage_messages=True)
    async def autopublish(self, ctx, channel: discord.TextChannel = None):
        ch = channel or ctx.channel
        if not ch.is_news(): return await ctx.send("Not an announcement channel.", ephemeral=True)
        db = Database()
        row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='autopublish' AND channel_id=?", (ctx.guild.id, ch.id))
        if row:
            await db.execute("DELETE FROM guild_settings WHERE guild_id=? AND setting='autopublish' AND channel_id=?", (ctx.guild.id, ch.id))
            await ctx.send("Auto-publish off.")
        else:
            await db.execute("INSERT INTO guild_settings (guild_id,setting,channel_id,value) VALUES (?,?,?,?)", (ctx.guild.id, "autopublish", ch.id, "1"))
            await ctx.send("Auto-publish on.")

    @commands.Cog.listener()
    async def on_message_autopublish(self, message):
        if message.guild and message.channel.is_news():
            db = Database()
            row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='autopublish' AND channel_id=?", (message.guild.id, message.channel.id))
            if row:
                try: await message.publish()
                except: pass

    @commands.hybrid_command(name="help")
    async def help(self, ctx):
        categories = {
            "Moderation": {"color": Colors.MODERATION, "description": "All moderation commands.", "commands": [
                ("ban/unban", "Ban/unban members", "`,,ban @user [reason]`"),
                ("timeout/mute", "Timeout a member", "`,,timeout @user 1h`"),
                ("rmute/imute", "Reaction/Image mutes", "`,,rmute @user`"),
                ("jail/unjail", "Jail system", "`,,jail @user`"),
                ("warn/warnings", "Warning system", "`,,warn @user <reason>`"),
                ("purge/slowmode", "Message cleanup", "`,,purge 10`"),
                ("modsetup", "Auto-setup moderation", "`,,modsetup`")
            ]},
            "Voice": {"color": Colors.VC, "description": "Temporary voice channels.", "commands": [
                ("vcsetup", "VC system setup", "`,,vcsetup`"),
                ("vcname/vclimit", "Rename/limit VC", "`,,vcname <name>`"),
                ("vclock/unlock", "Lock/unlock VC", "`,,vclock`")
            ]},
            "Economy": {"color": Colors.ECONOMY, "description": "Earn and spend coins.", "commands": [
                ("bal", "Check balance", "`,,bal`"),
                ("daily", "Daily reward", "`,,daily`"),
                ("work", "Work for coins", "`,,work`"),
                ("deposit/withdraw", "Bank", "`,,deposit all`"),
                ("give/rob", "Transfer coins", "`,,give @user 100`")
            ]},
            "Leveling": {"color": Colors.SUCCESS, "description": "XP & ranking.", "commands": [
                ("rank", "Check rank", "`,,rank`"),
                ("leaderboard", "Top members", "`,,lb`"),
                ("levelconfig", "Configure leveling", "`,,levelconfig xp 20`")
            ]},
            "Roles": {"color": Colors.PRIMARY, "description": "Role management.", "commands": [
                ("role create/delete", "Create/delete roles", "`,,role create Member`"),
                ("role color/rename", "Edit roles", "`,,role color @role ff0000`"),
                ("role restore", "Auto-restore roles", "`,,role restore toggle`"),
                ("welcome/leave", "Welcome/leave messages", "`,,welcome channel #channel`")
            ]},
            "Activity Roles": {"color": Colors.WARNING, "description": "Auto-roles by activity.", "commands": [
                ("activityrole add", "Add condition", "`,,activityrole add @Active level 10`"),
                ("activityrole list", "List", "`,,activityrole list`")
            ]},
            "Reactions": {"color": Colors.INFO, "description": "Reaction roles & popularity.", "commands": [
                ("rr", "Set reaction role", "`,,rr <msgID> :emoji: @role`"),
                ("popularity", "Configure", "`,,popularity threshold 10`")
            ]},
            "Webhooks": {"color": Colors.WEBHOOK, "description": "Webhook manager.", "commands": [
                ("webhook", "Open UI", "`,,webhook`"),
                ("whcreate/whsend", "Quick commands", "`,,whcreate myhook`")
            ]},
            "Other": {"color": Colors.PRIMARY, "description": "Snipe, AFK, etc.", "commands": [
                ("snipe/es", "Deleted/edited msgs", "`,,snipe`"),
                ("embed", "JSON embed", "`,,embed <json>`"),
                ("afk", "Set AFK", "`,,afk <reason>`"),
                ("remind", "Reminders", "`,,remind 1h <msg>`"),
                ("userinfo/serverinfo", "Info", "`,,userinfo`")
            ]},
            "Settings": {"color": Colors.PRIMARY, "description": "Server settings.", "commands": [
                ("settings", "Settings menu", "`,,settings`"),
                ("prefix", "Change prefix", "`,,prefix !`"),
                ("alias", "Aliases", "`,,alias add ban b`")
            ]}
        }
        view = HelpView(categories, self.bot)
        embed = discord.Embed(title="Help", description="Select a category.", color=Colors.PRIMARY)
        await ctx.send(embed=embed, view=view)

async def setup(bot):
    await bot.add_cog(Utility(bot))