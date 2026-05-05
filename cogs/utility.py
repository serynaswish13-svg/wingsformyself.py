import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from utils.formatters import format_duration, format_date, parse_time
from config import Colors, Emojis
from datetime import datetime, timedelta
import asyncio
import time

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
                        channel = self.bot.get_channel(reminder[2])
                        embed = EmbedBuilder.info("⏰ Reminder", reminder[3])
                        try:
                            await user.send(embed=embed)
                        except:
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

    @commands.hybrid_command(name="ping", description="Check bot latency")
    async def ping(self, ctx: commands.Context):
        latency = round(self.bot.latency * 1000)
        embed = EmbedBuilder.info("🏓 Pong!", f"**{latency}ms**")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="uptime", description="Check bot uptime")
    async def uptime(self, ctx: commands.Context):
        uptime_seconds = int(time.time() - self.start_time)
        embed = EmbedBuilder.info("⏱️ Uptime", format_duration(uptime_seconds))
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="userinfo", description="Get info about a user")
    async def userinfo(self, ctx: commands.Context, user: discord.Member = None):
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
        
        perms = []
        if target.guild_permissions.administrator: perms.append("Administrator")
        if target.guild_permissions.ban_members: perms.append("Ban Members")
        if target.guild_permissions.kick_members: perms.append("Kick Members")
        if target.guild_permissions.manage_messages: perms.append("Manage Messages")
        embed.add_field(name="Key Permissions", value=", ".join(perms) if perms else "None", inline=False)
        
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="serverinfo", description="Get server info")
    async def serverinfo(self, ctx: commands.Context):
        guild = ctx.guild
        
        embed = discord.Embed(color=Colors.PRIMARY)
        embed.set_author(name=guild.name, icon_url=guild.icon.url if guild.icon else None)
        embed.set_thumbnail(url=guild.icon.url if guild.icon else None)
        
        embed.add_field(name="Owner", value=guild.owner.mention if guild.owner else "Unknown", inline=True)
        embed.add_field(name="Created", value=format_date(guild.created_at), inline=True)
        embed.add_field(name="ID", value=guild.id, inline=True)
        embed.add_field(name="Members", value=str(guild.member_count), inline=True)
        embed.add_field(name="Channels", value=f"{len(guild.text_channels)} text | {len(guild.voice_channels)} voice", inline=True)
        embed.add_field(name="Roles", value=str(len(guild.roles)), inline=True)
        embed.add_field(name="Boosts", value=f"Level {guild.premium_tier} ({guild.premium_subscription_count} boosts)", inline=True)
        
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="avatar", description="Get user's avatar")
    async def avatar(self, ctx: commands.Context, user: discord.Member = None):
        target = user or ctx.author
        embed = discord.Embed(title=f"Avatar: {target.display_name}", color=Colors.PRIMARY)
        embed.set_image(url=target.display_avatar.url)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="banner", description="Get user's banner")
    async def banner(self, ctx: commands.Context, user: discord.Member = None):
        target = user or ctx.author
        fetched = await self.bot.fetch_user(target.id)
        if fetched.banner:
            embed = discord.Embed(title=f"Banner: {target.display_name}", color=Colors.PRIMARY)
            embed.set_image(url=fetched.banner.url)
            await ctx.send(embed=embed)
        else:
            await ctx.send(embed=EmbedBuilder.error("No Banner", f"{target.mention} doesn't have a banner."), ephemeral=True)

    @commands.hybrid_command(name="roleinfo", description="Get info about a role")
    async def roleinfo(self, ctx: commands.Context, role: discord.Role):
        embed = discord.Embed(title=f"Role: {role.name}", color=role.color if role.color != discord.Color.default() else Colors.PRIMARY)
        embed.add_field(name="ID", value=role.id, inline=True)
        embed.add_field(name="Color", value=str(role.color), inline=True)
        embed.add_field(name="Position", value=str(role.position), inline=True)
        embed.add_field(name="Mentionable", value="Yes" if role.mentionable else "No", inline=True)
        embed.add_field(name="Hoisted", value="Yes" if role.hoist else "No", inline=True)
        embed.add_field(name="Members", value=str(len(role.members)), inline=True)
        embed.add_field(name="Created", value=format_date(role.created_at), inline=True)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="emoji", description="Get info about an emoji")
    async def emoji(self, ctx: commands.Context, emoji_input: str):
        emoji_obj = None
        
        if emoji_input.startswith("<") and emoji_input.endswith(">"):
            try:
                emoji_id = int(emoji_input.split(":")[-1].replace(">", ""))
                emoji_obj = self.bot.get_emoji(emoji_id)
            except:
                pass
        
        if emoji_obj:
            embed = discord.Embed(title=f"Emoji: {emoji_obj.name}", color=Colors.PRIMARY)
            embed.set_thumbnail(url=emoji_obj.url)
            embed.add_field(name="ID", value=emoji_obj.id, inline=True)
            embed.add_field(name="Animated", value="Yes" if emoji_obj.animated else "No", inline=True)
            embed.add_field(name="Created", value=format_date(emoji_obj.created_at), inline=True)
            await ctx.send(embed=embed)
        else:
            await ctx.send(embed=EmbedBuilder.info("Emoji", f"Unicode emoji: {emoji_input}"), ephemeral=True)

    @commands.hybrid_command(name="invite", description="Get bot invite link")
    async def invite(self, ctx: commands.Context):
        perms = discord.Permissions(administrator=True)
        invite_url = discord.utils.oauth_url(self.bot.user.id, permissions=perms)
        embed = EmbedBuilder.info("🔗 Invite Me!", f"[Click here to invite me]({invite_url})")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="afk", description="Set your AFK status")
    async def afk(self, ctx: commands.Context, *, reason: str = "AFK"):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO afk_users (user_id, guild_id, reason, since_time, original_nickname) VALUES (?, ?, ?, ?, ?)",
            (ctx.author.id, ctx.guild.id, reason, datetime.utcnow().isoformat(), ctx.author.nick or ctx.author.name)
        )
        await db.close()

        try:
            if not ctx.author.nick or not ctx.author.nick.startswith("[AFK]"):
                new_nick = f"[AFK] {ctx.author.display_name}"
                if len(new_nick) > 32:
                    new_nick = new_nick[:32]
                await ctx.author.edit(nick=new_nick)
        except:
            pass

        await ctx.send(embed=EmbedBuilder.success("AFK Set", f"{ctx.author.mention} is now AFK: {reason}"))

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot:
            return
        if not message.guild:
            return

        db = Database()
        afk = await db.fetch(
            "SELECT * FROM afk_users WHERE user_id = ? AND guild_id = ?",
            (message.author.id, message.guild.id)
        )
        
        if afk:
            await db.execute("DELETE FROM afk_users WHERE user_id = ? AND guild_id = ?", (message.author.id, message.guild.id))
            await db.close()
            
            try:
                original = afk[4]
                if message.author.nick and message.author.nick.startswith("[AFK]"):
                    await message.author.edit(nick=original)
            except:
                pass
            
            embed = EmbedBuilder.success("Welcome Back!", f"{message.author.mention}, your AFK has been removed.")
            await message.channel.send(embed=embed, delete_after=5)
            return

        if message.mentions:
            for mention in message.mentions:
                if mention.id == message.author.id:
                    continue
                
                afk_user = await db.fetch(
                    "SELECT * FROM afk_users WHERE user_id = ? AND guild_id = ?",
                    (mention.id, message.guild.id)
                )
                
                if afk_user:
                    reason = afk_user[2]
                    since = datetime.fromisoformat(afk_user[3]) if isinstance(afk_user[3], str) else afk_user[3]
                    embed = EmbedBuilder.info("💤 AFK", f"{mention.mention} is AFK: {reason}")
                    embed.set_footer(text=f"AFK since {format_date(since)}")
                    await message.channel.send(embed=embed)
        
        await db.close()

    @commands.hybrid_command(name="remind", description="Set a reminder")
    async def remind(self, ctx: commands.Context, time_str: str, *, message: str = "Reminder!"):
        parsed_time = parse_time(time_str)
        if not parsed_time:
            await ctx.send(embed=EmbedBuilder.error("Invalid Time", "Use format: 10m, 2h, 1d, 1w"), ephemeral=True)
            return

        remind_at = datetime.utcnow() + parsed_time
        
        db = Database()
        await db.execute(
            "INSERT INTO reminders (user_id, channel_id, message, remind_at) VALUES (?, ?, ?, ?)",
            (ctx.author.id, ctx.channel.id, message, remind_at.isoformat())
        )
        await db.close()

        embed = EmbedBuilder.success("Reminder Set!", f"I'll remind you {format_date(remind_at)}")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="suggest", description="Submit a suggestion")
    async def suggest(self, ctx: commands.Context, *, suggestion: str):
        db = Database()
        config = await db.fetch("SELECT modlog_channel FROM guild_config WHERE guild_id = ?", (ctx.guild.id,))
        await db.close()

        channel = ctx.guild.get_channel(config[0]) if config else None
        if not channel:
            await ctx.send(embed=EmbedBuilder.error("Not Configured", "No modlog channel set for suggestions."), ephemeral=True)
            return

        embed = discord.Embed(title="💡 New Suggestion", description=suggestion, color=Colors.INFO)
        embed.set_author(name=str(ctx.author), icon_url=ctx.author.display_avatar.url)

        msg = await channel.send(embed=embed)
        await msg.add_reaction("✅")
        await msg.add_reaction("❌")
        
        await ctx.send(embed=EmbedBuilder.success("Submitted!", "Your suggestion has been sent."), ephemeral=True)

    @commands.hybrid_command(name="poll", description="Create a poll")
    @commands.has_permissions(manage_messages=True)
    async def poll(self, ctx: commands.Context, question: str, option1: str, option2: str,
                   option3: str = None, option4: str = None, option5: str = None,
                   option6: str = None, option7: str = None, option8: str = None,
                   option9: str = None, option10: str = None):
        options = [option1, option2]
        for opt in [option3, option4, option5, option6, option7, option8, option9, option10]:
            if opt:
                options.append(opt)
        
        emojis = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
        
        embed = discord.Embed(title=f"📊 {question}", color=Colors.PRIMARY)
        embed.set_author(name=str(ctx.author), icon_url=ctx.author.display_avatar.url)
        
        poll_text = ""
        for i, option in enumerate(options):
            poll_text += f"{emojis[i]} {option}\n"
        
        embed.description = poll_text
        embed.set_footer(text="React to vote!")
        
        await ctx.message.delete()
        msg = await ctx.send(embed=embed)
        
        for i in range(len(options)):
            await msg.add_reaction(emojis[i])

    @commands.hybrid_command(name="help", description="Show all commands")
    async def help(self, ctx: commands.Context, *, category: str = None):
        categories = {
            "🛡 Moderation": "ban, unban, hardban, softban, kick, mute, unmute, warn, warnings, clearwarns, jail, unjail, jailsetup, modlogs, modlogschannel, purge, slowmode, lock, unlock, nuke, warnconfig, hardbanlist, hardbanremove",
            "🎤 Voice": "vcsetup, vcname, vclimit, vclock, vcunlock, vckick, vcmute, vcunmute, vcdeafen, vcundeafen, vcwhitelist, vcunwhitelist, vcblock, vcunblock, vcclaim, vctransfer, vcinfo, vcactivity",
            "🛠 Utility": "ping, uptime, userinfo, serverinfo, avatar, banner, roleinfo, emoji, afk, remind, suggest, poll, invite",
            "📌 Sticky": "sticky add, sticky remove, sticky list, sticky edit, sticky interval, sticky toggle",
            "🤖 Auto": "autoresponder add/remove/list/edit/toggle/cooldown, autoreact add/remove/list/multiple",
            "📝 Forms": "form create, form question add/remove, form channel, form open/close/delete, form responses, form approve/deny, form stats",
            "🎭 FakePerms": "fakeperm add, fakeperm remove, fakeperm list, fakeperm check, fakeperm permissions",
            "🔗 Webhooks": "webhook create, webhook delete, webhook list, webhook send, webhook edit, webhook history",
            "🎉 Events": "events config welcome/goodbye/boost, events test",
        }

        if category:
            found = None
            for cat_name, cmds in categories.items():
                if category.lower() in cat_name.lower():
                    found = (cat_name, cmds)
                    break
            
            if found:
                embed = discord.Embed(title=f"{found[0]} Commands", color=Colors.PRIMARY)
                embed.description = f"Prefix: `,,` or `/`\n\n{found[1]}"
                await ctx.send(embed=embed)
            else:
                await ctx.send(embed=EmbedBuilder.error("Not Found", f"Category '{category}' not found."), ephemeral=True)
            return

        embed = discord.Embed(
            title="🦋 WingsForMyself — Help",
            description=f"Prefix: `,,` or `/`\nUse `,,help <category>` for details.\n",
            color=Colors.PRIMARY
        )
        
        for cat_name, cmds in categories.items():
            cmd_count = len(cmds.split(","))
            embed.add_field(name=cat_name, value=f"{cmd_count} commands — `,,help {cat_name.split()[1]}`", inline=True)
        
        embed.set_footer(text=f"Requested by {ctx.author}", icon_url=ctx.author.display_avatar.url)
        await ctx.send(embed=embed)

async def setup(bot):
    await bot.add_cog(Utility(bot))