import discord
from discord.ext import commands
from systems.database import Database
from systems.hierarchy import HierarchyCheck
from utils.formatters import parse_duration, format_duration, format_date, paginate_list
from utils.checks import has_fake_permission
from config import Colors
from datetime import datetime, timedelta
import asyncio
from collections import deque

class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.jail_check = bot.loop.create_task(self.check_jail_releases())

    async def cog_unload(self):
        self.jail_check.cancel()

    async def check_jail_releases(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                rows = await db.fetchall("SELECT * FROM jailed_users WHERE release_at IS NOT NULL AND release_at <= ?", (datetime.utcnow().isoformat(),))
                for r in rows:
                    guild = self.bot.get_guild(r[1])
                    if guild:
                        member = guild.get_member(r[2])
                        role = guild.get_role(r[6])
                        if member and role:
                            try:
                                await member.remove_roles(role, reason="Jail sentence expired")
                            except:
                                pass
                    await db.execute("DELETE FROM jailed_users WHERE id=?", (r[0],))
                await db.close()
            except:
                pass
            await asyncio.sleep(30)

    @commands.Cog.listener()
    async def on_message_delete(self, message):
        if message.author.bot or not message.guild:
            return
        cache = self.bot.snipe_cache
        if message.channel.id not in cache:
            cache[message.channel.id] = deque(maxlen=20)
        cache[message.channel.id].appendleft({
            "author": message.author, "content": message.content,
            "attachments": [att.url for att in message.attachments], "timestamp": datetime.utcnow()
        })

    @commands.Cog.listener()
    async def on_message_edit(self, before, after):
        if before.author.bot or not before.guild or before.content == after.content:
            return
        cache = self.bot.esnipe_cache
        if after.channel.id not in cache:
            cache[after.channel.id] = deque(maxlen=20)
        cache[after.channel.id].appendleft({
            "author": before.author, "before": before.content, "after": after.content, "timestamp": datetime.utcnow()
        })

    # ---------- Helpers ----------
    async def _check(self, ctx, user, action, immune=None):
        if user.id == ctx.author.id:
            await ctx.send(f"You cannot {action} yourself.", ephemeral=True)
            return False
        ok, err = await HierarchyCheck.can_moderate(self.bot, ctx.author, user, ctx.guild, action)
        if not ok:
            await ctx.send(err, ephemeral=True)
            return False
        if immune and await has_fake_permission(self.bot, user, ctx.guild, immune):
            await ctx.send(f"{user.mention} is immune to {action}.", ephemeral=True)
            return False
        return True

    def _dm(self, user, msg):
        try:
            asyncio.ensure_future(user.send(msg))
        except:
            pass

    # ---------- Commands ----------
    @commands.hybrid_command(name="ban")
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def ban(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "ban", "immune_ban"):
            return
        await ctx.guild.ban(user, reason=f"Banned by {ctx.author}: {reason}", delete_message_days=0)
        self._dm(user, f"You were banned from {ctx.guild.name}. Reason: {reason}")
        await self.bot.logging.log_mod_action(ctx.guild, "ban", user, ctx.author, reason)
        await ctx.send(f"Banned {user.mention}.")

    @commands.hybrid_command(name="unban")
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def unban(self, ctx, user_id: str, *, reason: str = "No reason"):
        try:
            user = await self.bot.fetch_user(int(user_id))
        except:
            return await ctx.send("Invalid user ID.", ephemeral=True)
        try:
            await ctx.guild.unban(user, reason=f"Unbanned by {ctx.author}: {reason}")
        except discord.NotFound:
            return await ctx.send("That user is not banned.", ephemeral=True)
        await self.bot.logging.log_mod_action(ctx.guild, "unban", user, ctx.author, reason)
        await ctx.send(f"Unbanned {user}.")

    @commands.hybrid_command(name="hardban")
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def hardban(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "hardban", "immune_ban"):
            return
        db = Database()
        await db.execute("INSERT OR REPLACE INTO hardbans (user_id,guild_id,reason,moderator_id) VALUES (?,?,?,?)", (user.id, ctx.guild.id, reason, ctx.author.id))
        await db.close()
        await ctx.guild.ban(user, reason=f"Hardbanned by {ctx.author}: {reason}", delete_message_days=7)
        self._dm(user, f"You have been hardbanned from {ctx.guild.name}. Reason: {reason}")
        await self.bot.logging.log_mod_action(ctx.guild, "hardban", user, ctx.author, reason)
        await ctx.send(f"Hardbanned {user.mention}.")

    @commands.hybrid_command(name="softban")
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def softban(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "softban"):
            return
        await ctx.guild.ban(user, reason=f"Softbanned by {ctx.author}: {reason}", delete_message_days=7)
        await ctx.guild.unban(user, reason="Softban unban")
        self._dm(user, f"You were softbanned from {ctx.guild.name}. Reason: {reason}")
        await self.bot.logging.log_mod_action(ctx.guild, "softban", user, ctx.author, reason)
        await ctx.send(f"Softbanned {user.mention}.")

    @commands.hybrid_command(name="kick")
    @commands.has_permissions(kick_members=True)
    @commands.bot_has_permissions(kick_members=True)
    async def kick(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "kick", "immune_kick"):
            return
        await ctx.guild.kick(user, reason=f"Kicked by {ctx.author}: {reason}")
        self._dm(user, f"You were kicked from {ctx.guild.name}. Reason: {reason}")
        await self.bot.logging.log_mod_action(ctx.guild, "kick", user, ctx.author, reason)
        await ctx.send(f"Kicked {user.mention}.")

    @commands.hybrid_command(name="timeout")
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def timeout(self, ctx, user: discord.Member, duration: str = "1h", *, reason: str = "No reason"):
        if not await self._check(ctx, user, "timeout", "immune_mute"):
            return
        secs = parse_duration(duration)
        if not secs:
            return await ctx.send("Invalid duration. Use 10m, 2h, 1d, etc.", ephemeral=True)
        if secs > 2419200:
            return await ctx.send("Max timeout is 28 days.", ephemeral=True)
        until = discord.utils.utcnow() + timedelta(seconds=secs)
        await user.timeout(until, reason=f"Timed out by {ctx.author}: {reason}")
        self._dm(user, f"You were timed out in {ctx.guild.name} for {format_duration(secs)}. Reason: {reason}")
        await self.bot.logging.log_mod_action(ctx.guild, "timeout", user, ctx.author, reason, format_duration(secs))
        await ctx.send(f"Timed out {user.mention} for {format_duration(secs)}.")

    @commands.hybrid_command(name="mute")
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def mute(self, ctx, user: discord.Member, duration: str = "1h", *, reason: str = "No reason"):
        await self.timeout(ctx, user, duration, reason=reason)

    @commands.hybrid_command(name="unmute")
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def unmute(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        await user.timeout(None, reason=f"Unmuted by {ctx.author}: {reason}")
        await self.bot.logging.log_mod_action(ctx.guild, "unmute", user, ctx.author, reason)
        await ctx.send(f"Unmuted {user.mention}.")

    @commands.hybrid_command(name="rmute")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def rmute(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "rmute"):
            return
        db = Database()
        config = await db.fetch("SELECT muted_role_id FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        role = ctx.guild.get_role(config[0]) if config and config[0] else None
        if not role:
            role = await ctx.guild.create_role(name="Reaction Muted", permissions=discord.Permissions.none())
            for ch in ctx.guild.channels:
                try:
                    await ch.set_permissions(role, add_reactions=False)
                except:
                    pass
            await db.execute("UPDATE guild_config SET muted_role_id=? WHERE guild_id=?", (role.id, ctx.guild.id))
        await user.add_roles(role, reason=f"Reaction muted by {ctx.author}: {reason}")
        await db.close()
        self._dm(user, f"You were reaction muted in {ctx.guild.name}. Reason: {reason}")
        await self.bot.logging.log_mod_action(ctx.guild, "rmute", user, ctx.author, reason)
        await ctx.send(f"Reaction muted {user.mention}.")

    @commands.hybrid_command(name="unrmute")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def unrmute(self, ctx, user: discord.Member):
        db = Database()
        config = await db.fetch("SELECT muted_role_id FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        if config and config[0]:
            role = ctx.guild.get_role(config[0])
            if role and role in user.roles:
                await user.remove_roles(role, reason=f"Unmuted by {ctx.author}")
        await ctx.send(f"Reaction unmuted {user.mention}.")

    @commands.hybrid_command(name="imute")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def imute(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "imute"):
            return
        role = discord.utils.get(ctx.guild.roles, name="Image Muted")
        if not role:
            role = await ctx.guild.create_role(name="Image Muted", permissions=discord.Permissions.none())
            for ch in ctx.guild.channels:
                try:
                    await ch.set_permissions(role, attach_files=False, embed_links=False)
                except:
                    pass
        await user.add_roles(role, reason=f"Image muted by {ctx.author}: {reason}")
        self._dm(user, f"You were image muted in {ctx.guild.name}. Reason: {reason}")
        await self.bot.logging.log_mod_action(ctx.guild, "imute", user, ctx.author, reason)
        await ctx.send(f"Image muted {user.mention}.")

    @commands.hybrid_command(name="unimute")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def unimute(self, ctx, user: discord.Member):
        role = discord.utils.get(ctx.guild.roles, name="Image Muted")
        if role and role in user.roles:
            await user.remove_roles(role, reason=f"Unmuted by {ctx.author}")
        await ctx.send(f"Image unmuted {user.mention}.")

    @commands.hybrid_command(name="warn")
    @commands.has_permissions(manage_messages=True)
    async def warn(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "warn", "immune_warn"):
            return
        db = Database()
        await db.execute("INSERT INTO warnings (guild_id,user_id,moderator_id,reason) VALUES (?,?,?,?)", (ctx.guild.id, user.id, ctx.author.id, reason))
        count = await db.fetch("SELECT COUNT(*) FROM warnings WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        thresholds = await db.fetchall("SELECT * FROM warn_thresholds WHERE guild_id=? ORDER BY warn_count", (ctx.guild.id,))
        action = None
        dur = None
        if not thresholds:
            for c, (a, d) in {3:("mute","1h"),5:("kick",None),7:("ban",None)}.items():
                if count[0] >= c:
                    action = a
                    dur = d
        else:
            for t in thresholds:
                if count[0] >= t[1]:
                    action = t[2]
                    dur = t[3]
        await db.close()
        self._dm(user, f"Warning in {ctx.guild.name}: {reason}. Total: {count[0]}")
        await self.bot.logging.log_mod_action(ctx.guild, "warn", user, ctx.author, reason)
        msg = f"Warned {user.mention}. Total: {count[0]}"
        if action:
            try:
                if action == "mute":
                    secs = parse_duration(dur or "1h")
                    await user.timeout(discord.utils.utcnow() + timedelta(seconds=secs), reason=f"Auto: {count[0]} warns")
                    msg += f" (auto-muted {dur or '1h'})"
                elif action == "kick":
                    await ctx.guild.kick(user, reason=f"Auto: {count[0]} warns")
                    msg += " (auto-kicked)"
                elif action == "ban":
                    await ctx.guild.ban(user, reason=f"Auto: {count[0]} warns", delete_message_days=1)
                    msg += " (auto-banned)"
            except:
                pass
        await ctx.send(msg)

    @commands.hybrid_command(name="warnings")
    @commands.has_permissions(manage_messages=True)
    async def warnings(self, ctx, user: discord.Member):
        db = Database()
        rows = await db.fetchall("SELECT id,moderator_id,reason,timestamp FROM warnings WHERE guild_id=? AND user_id=? ORDER BY timestamp DESC", (ctx.guild.id, user.id))
        await db.close()
        if not rows:
            return await ctx.send(f"{user.mention} has no warnings.", ephemeral=True)
        pages = paginate_list(rows, 10)
        for i, page in enumerate(pages, 1):
            embed = discord.Embed(title=f"Warnings: {user.name}", color=Colors.WARNING)
            for w in page:
                mod = ctx.guild.get_member(w[1])
                ts = datetime.fromisoformat(w[3]) if isinstance(w[3], str) else w[3]
                embed.add_field(name=f"#{w[0]} by {mod.mention if mod else 'Unknown'}", value=f"{w[2]} | {format_date(ts)}", inline=False)
            embed.set_footer(text=f"Page {i}/{len(pages)}")
            await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="clearwarns")
    @commands.has_permissions(manage_messages=True)
    async def clearwarns(self, ctx, user: discord.Member):
        db = Database()
        await db.execute("DELETE FROM warnings WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        await db.close()
        await ctx.send(f"Warnings cleared for {user.mention}.")

    @commands.hybrid_command(name="jail")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def jail(self, ctx, user: discord.Member, duration: str = None, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "jail", "bypass_jail"):
            return
        db = Database()
        await db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)", (ctx.guild.id,))
        config = await db.fetch("SELECT jail_role_id FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        if not config or not config[0]:
            await db.close()
            return await ctx.send("Jail not set up. Use `,,modsetup`.", ephemeral=True)
        role = ctx.guild.get_role(config[0])
        if not role:
            await db.close()
            return await ctx.send("Jail role missing. Use `,,modsetup`.", ephemeral=True)
        await user.add_roles(role, reason=f"Jailed by {ctx.author}: {reason}")
        release = None
        dur_str = "Permanent"
        if duration:
            secs = parse_duration(duration)
            if secs:
                release = (datetime.utcnow() + timedelta(seconds=secs)).isoformat()
                dur_str = format_duration(secs)
        await db.execute("INSERT INTO jailed_users (guild_id,user_id,moderator_id,reason,release_at,jail_role_id) VALUES (?,?,?,?,?,?)", (ctx.guild.id, user.id, ctx.author.id, reason, release, role.id))
        await db.close()
        self._dm(user, f"Jailed in {ctx.guild.name}. Duration: {dur_str}. Reason: {reason}")
        await self.bot.logging.log_mod_action(ctx.guild, "jail", user, ctx.author, reason, dur_str)
        await ctx.send(f"Jailed {user.mention}. Duration: {dur_str}.")

    @commands.hybrid_command(name="unjail")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def unjail(self, ctx, user: discord.Member):
        db = Database()
        config = await db.fetch("SELECT jail_role_id FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        if config and config[0]:
            role = ctx.guild.get_role(config[0])
            if role and role in user.roles:
                await user.remove_roles(role, reason=f"Unjailed by {ctx.author}")
        await db.execute("DELETE FROM jailed_users WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        await db.close()
        await self.bot.logging.log_mod_action(ctx.guild, "unjail", user, ctx.author, "Released")
        await ctx.send(f"Unjailed {user.mention}.")

    @commands.hybrid_command(name="modsetup")
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(administrator=True)
    async def modsetup(self, ctx):
        await ctx.defer(ephemeral=True)
        results = []
        db = Database()
        await db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)", (ctx.guild.id,))
        jail_role = discord.utils.get(ctx.guild.roles, name="Jailed")
        if not jail_role:
            try:
                jail_role = await ctx.guild.create_role(name="Jailed")
                results.append("Jailed role created.")
            except:
                results.append("Failed to create Jailed role.")
        jail_ch = discord.utils.get(ctx.guild.text_channels, name="jail")
        if not jail_ch:
            try:
                jail_ch = await ctx.guild.create_text_channel("jail")
                results.append("jail channel created.")
            except:
                results.append("Failed to create jail channel.")
        if jail_role and jail_ch:
            for ch in ctx.guild.channels:
                if ch != jail_ch:
                    try:
                        await ch.set_permissions(jail_role, send_messages=False, speak=False)
                    except:
                        pass
        rmute = discord.utils.get(ctx.guild.roles, name="Reaction Muted")
        if not rmute:
            try:
                rmute = await ctx.guild.create_role(name="Reaction Muted", permissions=discord.Permissions.none())
                for ch in ctx.guild.channels:
                    try:
                        await ch.set_permissions(rmute, add_reactions=False)
                    except:
                        pass
                results.append("Reaction Muted role created.")
            except:
                results.append("Failed to create Reaction Muted role.")
        imute = discord.utils.get(ctx.guild.roles, name="Image Muted")
        if not imute:
            try:
                imute = await ctx.guild.create_role(name="Image Muted", permissions=discord.Permissions.none())
                for ch in ctx.guild.channels:
                    try:
                        await ch.set_permissions(imute, attach_files=False, embed_links=False)
                    except:
                        pass
                results.append("Image Muted role created.")
            except:
                results.append("Failed to create Image Muted role.")
        await db.execute("INSERT OR REPLACE INTO guild_config (guild_id,jail_role_id,jail_channel_id,muted_role_id) VALUES (?,?,?,?)", (ctx.guild.id, jail_role.id if jail_role else None, jail_ch.id if jail_ch else None, rmute.id if rmute else None))
        await db.close()
        await ctx.send("Mod setup complete.\n" + "\n".join(results), ephemeral=True)

    @commands.hybrid_command(name="modlogs")
    @commands.has_permissions(manage_messages=True)
    async def modlogs(self, ctx, user: discord.Member):
        db = Database()
        rows = await db.fetchall("SELECT action,moderator_id,reason,duration,timestamp FROM modlogs WHERE guild_id=? AND user_id=? ORDER BY timestamp DESC LIMIT 20", (ctx.guild.id, user.id))
        await db.close()
        if not rows:
            return await ctx.send(f"No mod history for {user.mention}.", ephemeral=True)
        embed = discord.Embed(title=f"Modlogs: {user.name}", color=Colors.MODERATION)
        for r in rows:
            mod = ctx.guild.get_member(r[1])
            detail = f"{r[0].upper()} by {mod.mention if mod else 'Unknown'}\n{r[2] or 'No reason'}"
            if r[3]:
                detail += f" | {r[3]}"
            ts = datetime.fromisoformat(r[4]) if isinstance(r[4], str) else r[4]
            detail += f"\n{format_date(ts)}"
            embed.add_field(name="Action", value=detail, inline=False)
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="modlogschannel")
    @commands.has_permissions(administrator=True)
    async def modlogschannel(self, ctx, channel: discord.TextChannel):
        db = Database()
        await db.execute("UPDATE guild_config SET modlog_channel=? WHERE guild_id=?", (channel.id, ctx.guild.id))
        await db.close()
        await ctx.send(f"Modlog channel set to {channel.mention}.")

    @commands.hybrid_command(name="purge")
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True)
    async def purge(self, ctx, amount: int, user: discord.Member = None, *, contains: str = None):
        if amount < 1 or amount > 500:
            return await ctx.send("Amount must be 1-500.", ephemeral=True)
        await ctx.defer(ephemeral=True)
        deleted = 0
        def check(m):
            if user and m.author.id != user.id: return False
            if contains and contains.lower() not in m.content.lower(): return False
            return True
        while amount > 0:
            chunk = min(amount, 100)
            msgs = await ctx.channel.purge(limit=chunk, check=check, bulk=True)
            deleted += len(msgs)
            amount -= chunk
            if len(msgs) < chunk: break
        await ctx.send(f"Purged {deleted} messages.", delete_after=5)

    @commands.hybrid_command(name="slowmode")
    @commands.has_permissions(manage_channels=True)
    async def slowmode(self, ctx, seconds: int, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        await target.edit(slowmode_delay=seconds)
        await ctx.send(f"Slowmode set to {seconds}s in {target.mention}." if seconds else f"Slowmode off in {target.mention}.")

    @commands.hybrid_command(name="lock")
    @commands.has_permissions(manage_channels=True)
    async def lock(self, ctx, channel: discord.TextChannel = None, *, reason: str = "No reason"):
        target = channel or ctx.channel
        await target.set_permissions(ctx.guild.default_role, send_messages=False)
        await ctx.send(f"Locked {target.mention}.")

    @commands.hybrid_command(name="unlock")
    @commands.has_permissions(manage_channels=True)
    async def unlock(self, ctx, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        await target.set_permissions(ctx.guild.default_role, send_messages=None)
        await ctx.send(f"Unlocked {target.mention}.")

    @commands.hybrid_command(name="nuke")
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def nuke(self, ctx, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        new = await target.clone(reason=f"Nuked by {ctx.author}")
        await new.edit(position=target.position)
        await target.delete()
        await new.send(f"Channel nuked by {ctx.author.mention}.")

    @commands.hybrid_command(name="warnconfig")
    @commands.has_permissions(administrator=True)
    async def warnconfig(self, ctx, warn_count: int, action: str, duration: str = "1h"):
        if action.lower() not in ("mute","kick","ban","none"):
            return await ctx.send("Action: mute, kick, ban, none.", ephemeral=True)
        db = Database()
        if action.lower() == "none":
            await db.execute("DELETE FROM warn_thresholds WHERE guild_id=? AND warn_count=?", (ctx.guild.id, warn_count))
        else:
            await db.execute("INSERT OR REPLACE INTO warn_thresholds (guild_id,warn_count,action,duration) VALUES (?,?,?,?)", (ctx.guild.id, warn_count, action.lower(), duration))
        await db.close()
        await ctx.send(f"Threshold set: {warn_count} warns -> {action}.")

    @commands.hybrid_command(name="hardbanlist")
    @commands.has_permissions(ban_members=True)
    async def hardbanlist(self, ctx):
        db = Database()
        rows = await db.fetchall("SELECT user_id,reason,moderator_id FROM hardbans WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        if not rows:
            return await ctx.send("No hardbanned users.", ephemeral=True)
        embed = discord.Embed(title="Hardbanned Users", color=Colors.ERROR)
        for r in rows:
            user = await self.bot.fetch_user(r[0])
            embed.add_field(name=str(user), value=r[1] or "No reason", inline=False)
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="hardbanremove")
    @commands.has_permissions(ban_members=True)
    async def hardbanremove(self, ctx, user_id: str):
        db = Database()
        await db.execute("DELETE FROM hardbans WHERE guild_id=? AND user_id=?", (ctx.guild.id, int(user_id)))
        await db.close()
        await ctx.send("Hardban removed.", ephemeral=True)

    @commands.command(name="botname")
    @commands.is_owner()
    async def botname(self, ctx, *, name: str):
        await self.bot.user.edit(username=name)
        await ctx.send(f"Bot name changed to {name}.")

    @commands.command(name="botavatar")
    @commands.is_owner()
    async def botavatar(self, ctx, url: str = None):
        if not url and ctx.message.attachments:
            url = ctx.message.attachments[0].url
        if not url:
            return await ctx.send("Provide a URL or attach an image.")
        import aiohttp
        async with aiohttp.ClientSession() as s:
            async with s.get(url) as r:
                if r.status == 200:
                    await self.bot.user.edit(avatar=await r.read())
                    await ctx.send("Avatar updated.")

    @commands.command(name="botstatus")
    @commands.is_owner()
    async def botstatus(self, ctx, status_type: str, *, text: str):
        types = {"playing":0,"watching":1,"listening":2,"streaming":3,"competing":4}
        if status_type.lower() not in types:
            return await ctx.send("Types: playing, watching, listening, streaming, competing.")
        activity = discord.Activity(type=discord.ActivityType(types[status_type.lower()]), name=text)
        await self.bot.change_presence(activity=activity)
        await ctx.send(f"Status set to {status_type} {text}.")

async def setup(bot):
    await bot.add_cog(Moderation(bot))