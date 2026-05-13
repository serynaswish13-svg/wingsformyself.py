import discord
from discord.ext import commands
from systems.database import Database
from datetime import datetime, timedelta
import asyncio
import aiohttp
import re

NSFW_KEYWORDS = [
    'porn', 'xxx', 'nsfw', 'nude', 'naked', 'sex', 'fuck', 'dick', 'cock',
    'pussy', 'vagina', 'penis', 'boobs', 'tits', 'ass', 'anal', 'blowjob',
    'handjob', 'cum', 'orgasm', 'rape', 'bestiality', 'incest', 'gore', 'blood',
    'kill', 'murder', 'violent', 'corpse', 'decap', 'mutilat', 'dismember',
    'dead body', 'execution', 'torture', 'self harm', 'suicide', 'death',
    '18+', 'not safe for work', 'gore warning', 'blood warning'
]

class AutoMod(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.spam_cache = {}
        self.nsfw_api_url = "https://nsfwcheckers.com/api/check"

    # ========== WHITELIST/BLACKLIST HELPERS ==========
    
    async def is_whitelisted(self, guild_id, target_id, target_type):
        """Check if a user/role/channel is whitelisted"""
        db = Database()
        result = await db.fetch(
            "SELECT * FROM automod_whitelist WHERE guild_id=? AND target_id=? AND target_type=?",
            (guild_id, target_id, target_type)
        )
        await db.close()
        return result is not None

    async def is_blacklisted(self, guild_id, target_id, target_type):
        """Check if a user/role/channel is blacklisted"""
        db = Database()
        result = await db.fetch(
            "SELECT * FROM automod_blacklist WHERE guild_id=? AND target_id=? AND target_type=?",
            (guild_id, target_id, target_type)
        )
        await db.close()
        return result is not None

    async def should_scan_message(self, message):
        """Check if message should be scanned based on whitelist/blacklist"""
        # Check user blacklist
        if await self.is_blacklisted(message.guild.id, message.author.id, 'user'):
            return False
        
        # Check channel blacklist
        if await self.is_blacklisted(message.guild.id, message.channel.id, 'channel'):
            return False
        
        # Check role blacklist for user
        for role in message.author.roles:
            if await self.is_blacklisted(message.guild.id, role.id, 'role'):
                return False
        
        # Check user whitelist (overrides)
        if await self.is_whitelisted(message.guild.id, message.author.id, 'user'):
            return True
        
        # Check channel whitelist
        if await self.is_whitelisted(message.guild.id, message.channel.id, 'channel'):
            return True
        
        # Check role whitelist for user
        for role in message.author.roles:
            if await self.is_whitelisted(message.guild.id, role.id, 'role'):
                return True
        
        # Default: scan if no whitelist/blacklist rules
        return True

    async def scan_image_for_nsfw(self, image_url):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.nsfw_api_url,
                    json={"url": image_url},
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return data.get("nsfw", False), data.get("confidence", 0)
        except:
            pass
        return False, 0

    async def check_message_for_nsfw(self, message):
        content_lower = message.content.lower()
        for keyword in NSFW_KEYWORDS:
            if keyword in content_lower:
                return True, f"Keyword: {keyword}"
        
        if message.attachments:
            for attachment in message.attachments:
                url_lower = attachment.url.lower()
                for keyword in NSFW_KEYWORDS:
                    if keyword in url_lower:
                        return True, f"URL: {keyword}"
                
                if attachment.content_type and attachment.content_type.startswith('image/'):
                    is_nsfw, confidence = await self.scan_image_for_nsfw(attachment.url)
                    if is_nsfw and confidence > 0.6:
                        return True, f"Image ({confidence:.0%})"
        return False, None

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        if message.author.guild_permissions.manage_messages:
            return
        
        # Check whitelist/blacklist first
        if not await self.should_scan_message(message):
            return
        
        db = Database()
        config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (message.guild.id,))
        if not config:
            await db.close()
            return
        
        config_dict = dict(config) if config else {}
        
        # Jail check
        jail_role_id = config_dict.get('jail_role_id')
        if jail_role_id:
            jail_role = message.guild.get_role(jail_role_id)
            if jail_role and jail_role in message.author.roles:
                jail_channel_id = config_dict.get('jail_channel_id')
                if not jail_channel_id or message.channel.id != jail_channel_id:
                    try:
                        await message.delete()
                    except:
                        pass
                    await db.close()
                    return
        
        # NSFW filter
        if config_dict.get('automod_nsfw', 0):
            is_violation, reason = await self.check_message_for_nsfw(message)
            if is_violation:
                try:
                    await message.delete()
                    await message.channel.send(f"{message.author.mention} 🚫 NSFW/gore blocked.", delete_after=5)
                except:
                    pass
                await db.close()
                return
        
        # Blacklist word filter
        if config_dict.get('automod_blacklist', 0):
            words = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (message.guild.id,))
            if words:
                words_dict = dict(words) if words else {}
                blacklist_words = words_dict.get('value', '')
                for word in blacklist_words.lower().split(','):
                    word = word.strip()
                    if word and word in message.content.lower():
                        try:
                            await message.delete()
                        except:
                            pass
                        await message.channel.send(f"{message.author.mention} That word is blacklisted.", delete_after=5)
                        await db.close()
                        return
        
        # Spam filter
        if config_dict.get('automod_spam', 0):
            await self._check_spam(message)
        
        # Caps filter
        if config_dict.get('automod_caps', 0):
            await self._check_caps(message)
        
        # Links filter
        if config_dict.get('automod_links', 0):
            await self._check_links(message)
        
        # Invites filter
        if config_dict.get('automod_invites', 0):
            await self._check_invites(message)
        
        await db.close()

    async def _check_spam(self, message):
        key = f"{message.guild.id}-{message.author.id}"
        now = datetime.utcnow()
        db = Database()
        threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_threshold'", (message.guild.id,))
        if not threshold:
            await db.close()
            return
        
        threshold_dict = dict(threshold) if threshold else {}
        limit = int(threshold_dict.get('value', 5))
        
        if key not in self.spam_cache:
            self.spam_cache[key] = []
        
        self.spam_cache[key] = [t for t in self.spam_cache[key] if (now - t).total_seconds() < 5]
        self.spam_cache[key].append(now)
        
        if len(self.spam_cache[key]) >= limit:
            self.spam_cache[key] = []
            action_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_action'", (message.guild.id,))
            action_dict = dict(action_data) if action_data else {}
            action = action_dict.get('value', 'delete')
            
            if action == "delete":
                try:
                    await message.delete()
                except:
                    pass
            elif action == "mute":
                dur_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_duration'", (message.guild.id,))
                from utils.formatters import parse_duration
                dur_dict = dict(dur_data) if dur_data else {}
                secs = parse_duration(dur_dict.get('value', '10m')) if dur_data else 600
                if secs:
                    await message.author.timeout(discord.utils.utcnow() + timedelta(seconds=secs), reason="Spam")
            elif action == "kick":
                await message.author.kick(reason="Spam")
            elif action == "ban":
                await message.author.ban(reason="Spam", delete_message_days=1)
            
            warn_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_warning'", (message.guild.id,))
            warn_dict = dict(warn_data) if warn_data else {}
            warning = warn_dict.get('value', 'Stop spamming.')
            await message.channel.send(f"{message.author.mention} {warning}", delete_after=5)
        
        await db.close()

    async def _check_caps(self, message):
        db = Database()
        caps_threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_threshold'", (message.guild.id,))
        if not caps_threshold:
            await db.close()
            return
        
        caps_dict = dict(caps_threshold) if caps_threshold else {}
        threshold = int(caps_dict.get('value', 30))
        
        if len(message.content) >= threshold:
            percent_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_percent'", (message.guild.id,))
            percent_dict = dict(percent_data) if percent_data else {}
            required = int(percent_dict.get('value', 70))
            caps = sum(1 for c in message.content if c.isupper())
            if len(message.content) > 0 and (caps / len(message.content)) * 100 >= required:
                try:
                    await message.delete()
                except:
                    pass
                warn_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_warning'", (message.guild.id,))
                warn_dict = dict(warn_data) if warn_data else {}
                warning = warn_dict.get('value', 'Too many caps.')
                await message.channel.send(f"{message.author.mention} {warning}", delete_after=5)
        
        await db.close()

    async def _check_links(self, message):
        if "http" in message.content or "discord.gg" in message.content:
            try:
                await message.delete()
            except:
                pass
            await message.channel.send(f"{message.author.mention} Links are not allowed.", delete_after=5)

    async def _check_invites(self, message):
        if "discord.gg/" in message.content:
            try:
                await message.delete()
            except:
                pass
            await message.channel.send(f"{message.author.mention} Invites are not allowed.", delete_after=5)

    # ========== WHITELIST COMMANDS ==========
    
    @commands.group(name="wlist", invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def whitelist(self, ctx):
        """Whitelist management - ,,wl add user/@role/#channel"""
        embed = discord.Embed(
            title="🍃 Whitelist Commands",
            description="```\n,,wl add user <@user>     - Whitelist a user\n,,wl add role <@role>     - Whitelist a role\n,,wl add channel <#channel> - Whitelist a channel\n,,wl remove user <@user>  - Remove from whitelist\n,,wl remove role <@role>  - Remove from whitelist\n,,wl remove channel <#channel> - Remove from whitelist\n,,wl list                 - List all whitelisted items\n```",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        await ctx.send(embed=embed, ephemeral=True)

    @whitelist.group(name="add", invoke_without_command=True)
    async def whitelist_add(self, ctx):
        embed = discord.Embed(
            description="Usage: `,,wl add user/@role/#channel <target>`",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @whitelist_add.command(name="user")
    @commands.has_permissions(administrator=True)
    async def whitelist_add_user(self, ctx, user: discord.Member):
        """Whitelist a user"""
        db = Database()
        await db.execute("""
            INSERT OR IGNORE INTO automod_whitelist (guild_id, target_id, target_type, added_by, added_at)
            VALUES (?, ?, ?, ?, ?)
        """, (ctx.guild.id, user.id, 'user', ctx.author.id, datetime.utcnow().isoformat()))
        await db.close()
        await ctx.send(f"✅ Whitelisted {user.mention}", ephemeral=True)

    @whitelist_add.command(name="role")
    @commands.has_permissions(administrator=True)
    async def whitelist_add_role(self, ctx, role: discord.Role):
        """Whitelist a role"""
        db = Database()
        await db.execute("""
            INSERT OR IGNORE INTO automod_whitelist (guild_id, target_id, target_type, added_by, added_at)
            VALUES (?, ?, ?, ?, ?)
        """, (ctx.guild.id, role.id, 'role', ctx.author.id, datetime.utcnow().isoformat()))
        await db.close()
        await ctx.send(f"✅ Whitelisted {role.mention}", ephemeral=True)

    @whitelist_add.command(name="channel")
    @commands.has_permissions(administrator=True)
    async def whitelist_add_channel(self, ctx, channel: discord.TextChannel):
        """Whitelist a channel"""
        db = Database()
        await db.execute("""
            INSERT OR IGNORE INTO automod_whitelist (guild_id, target_id, target_type, added_by, added_at)
            VALUES (?, ?, ?, ?, ?)
        """, (ctx.guild.id, channel.id, 'channel', ctx.author.id, datetime.utcnow().isoformat()))
        await db.close()
        await ctx.send(f"✅ Whitelisted {channel.mention}", ephemeral=True)

    @whitelist.group(name="remove", invoke_without_command=True)
    async def whitelist_remove(self, ctx):
        embed = discord.Embed(
            description="Usage: `,,wl remove user/@role/#channel <target>`",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @whitelist_remove.command(name="user")
    @commands.has_permissions(administrator=True)
    async def whitelist_remove_user(self, ctx, user: discord.Member):
        """Remove user from whitelist"""
        db = Database()
        await db.execute("DELETE FROM automod_whitelist WHERE guild_id=? AND target_id=? AND target_type=?", 
                        (ctx.guild.id, user.id, 'user'))
        await db.close()
        await ctx.send(f"✅ Removed {user.mention} from whitelist", ephemeral=True)

    @whitelist_remove.command(name="role")
    @commands.has_permissions(administrator=True)
    async def whitelist_remove_role(self, ctx, role: discord.Role):
        """Remove role from whitelist"""
        db = Database()
        await db.execute("DELETE FROM automod_whitelist WHERE guild_id=? AND target_id=? AND target_type=?", 
                        (ctx.guild.id, role.id, 'role'))
        await db.close()
        await ctx.send(f"✅ Removed {role.mention} from whitelist", ephemeral=True)

    @whitelist_remove.command(name="channel")
    @commands.has_permissions(administrator=True)
    async def whitelist_remove_channel(self, ctx, channel: discord.TextChannel):
        """Remove channel from whitelist"""
        db = Database()
        await db.execute("DELETE FROM automod_whitelist WHERE guild_id=? AND target_id=? AND target_type=?", 
                        (ctx.guild.id, channel.id, 'channel'))
        await db.close()
        await ctx.send(f"✅ Removed {channel.mention} from whitelist", ephemeral=True)

    @whitelist.command(name="list")
    @commands.has_permissions(administrator=True)
    async def whitelist_list(self, ctx):
        """List all whitelisted items"""
        db = Database()
        rows = await db.fetchall("SELECT target_id, target_type FROM automod_whitelist WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not rows:
            return await ctx.send("📋 No whitelisted items.", ephemeral=True)
        
        users = []
        roles = []
        channels = []
        
        for row in rows:
            row_dict = dict(row) if row else {}
            target_id = int(row_dict.get('target_id', 0))
            target_type = row_dict.get('target_type')
            
            if target_type == 'user':
                user = ctx.guild.get_member(target_id)
                if user:
                    users.append(f"👤 {user.mention}")
            elif target_type == 'role':
                role = ctx.guild.get_role(target_id)
                if role:
                    roles.append(f"🎭 {role.mention}")
            elif target_type == 'channel':
                channel = ctx.guild.get_channel(target_id)
                if channel:
                    channels.append(f"📢 {channel.mention}")
        
        embed = discord.Embed(title="🍃 Whitelist", color=0x2d8a4e, timestamp=datetime.utcnow())
        if users:
            embed.add_field(name="Users", value="\n".join(users[:20]), inline=False)
        if roles:
            embed.add_field(name="Roles", value="\n".join(roles[:20]), inline=False)
        if channels:
            embed.add_field(name="Channels", value="\n".join(channels[:20]), inline=False)
        
        await ctx.send(embed=embed, ephemeral=True)

    # ========== BLACKLIST COMMANDS ==========
    
    @commands.group(name="bl", invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def blacklist(self, ctx):
        """Blacklist management - ,,bl add user/@role/#channel"""
        embed = discord.Embed(
            title="🍃 Blacklist Commands",
            description="```\n,,bl add user <@user>     - Blacklist a user\n,,bl add role <@role>     - Blacklist a role\n,,bl add channel <#channel> - Blacklist a channel\n,,bl remove user <@user>  - Remove from blacklist\n,,bl remove role <@role>  - Remove from blacklist\n,,bl remove channel <#channel> - Remove from blacklist\n,,bl list                 - List all blacklisted items\n\nNote: Blacklisted users/roles/channels will be ignored by automod.\n```",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        await ctx.send(embed=embed, ephemeral=True)

    @blacklist.group(name="add", invoke_without_command=True)
    async def blacklist_add(self, ctx):
        embed = discord.Embed(
            description="Usage: `,,bl add user/@role/#channel <target>`",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @blacklist_add.command(name="user")
    @commands.has_permissions(administrator=True)
    async def blacklist_add_user(self, ctx, user: discord.Member):
        """Blacklist a user"""
        db = Database()
        await db.execute("""
            INSERT OR IGNORE INTO automod_blacklist (guild_id, target_id, target_type, added_by, added_at)
            VALUES (?, ?, ?, ?, ?)
        """, (ctx.guild.id, user.id, 'user', ctx.author.id, datetime.utcnow().isoformat()))
        await db.close()
        await ctx.send(f"✅ Blacklisted {user.mention}. Automod will ignore them.", ephemeral=True)

    @blacklist_add.command(name="role")
    @commands.has_permissions(administrator=True)
    async def blacklist_add_role(self, ctx, role: discord.Role):
        """Blacklist a role"""
        db = Database()
        await db.execute("""
            INSERT OR IGNORE INTO automod_blacklist (guild_id, target_id, target_type, added_by, added_at)
            VALUES (?, ?, ?, ?, ?)
        """, (ctx.guild.id, role.id, 'role', ctx.author.id, datetime.utcnow().isoformat()))
        await db.close()
        await ctx.send(f"✅ Blacklisted {role.mention}. Automod will ignore members with this role.", ephemeral=True)

    @blacklist_add.command(name="channel")
    @commands.has_permissions(administrator=True)
    async def blacklist_add_channel(self, ctx, channel: discord.TextChannel):
        """Blacklist a channel"""
        db = Database()
        await db.execute("""
            INSERT OR IGNORE INTO automod_blacklist (guild_id, target_id, target_type, added_by, added_at)
            VALUES (?, ?, ?, ?, ?)
        """, (ctx.guild.id, channel.id, 'channel', ctx.author.id, datetime.utcnow().isoformat()))
        await db.close()
        await ctx.send(f"✅ Blacklisted {channel.mention}. Automod will ignore this channel.", ephemeral=True)

    @blacklist.group(name="remove", invoke_without_command=True)
    async def blacklist_remove(self, ctx):
        embed = discord.Embed(
            description="Usage: `,,bl remove user/@role/#channel <target>`",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @blacklist_remove.command(name="user")
    @commands.has_permissions(administrator=True)
    async def blacklist_remove_user(self, ctx, user: discord.Member):
        """Remove user from blacklist"""
        db = Database()
        await db.execute("DELETE FROM automod_blacklist WHERE guild_id=? AND target_id=? AND target_type=?", 
                        (ctx.guild.id, user.id, 'user'))
        await db.close()
        await ctx.send(f"✅ Removed {user.mention} from blacklist", ephemeral=True)

    @blacklist_remove.command(name="role")
    @commands.has_permissions(administrator=True)
    async def blacklist_remove_role(self, ctx, role: discord.Role):
        """Remove role from blacklist"""
        db = Database()
        await db.execute("DELETE FROM automod_blacklist WHERE guild_id=? AND target_id=? AND target_type=?", 
                        (ctx.guild.id, role.id, 'role'))
        await db.close()
        await ctx.send(f"✅ Removed {role.mention} from blacklist", ephemeral=True)

    @blacklist_remove.command(name="channel")
    @commands.has_permissions(administrator=True)
    async def blacklist_remove_channel(self, ctx, channel: discord.TextChannel):
        """Remove channel from blacklist"""
        db = Database()
        await db.execute("DELETE FROM automod_blacklist WHERE guild_id=? AND target_id=? AND target_type=?", 
                        (ctx.guild.id, channel.id, 'channel'))
        await db.close()
        await ctx.send(f"✅ Removed {channel.mention} from blacklist", ephemeral=True)

    @blacklist.command(name="list")
    @commands.has_permissions(administrator=True)
    async def blacklist_list(self, ctx):
        """List all blacklisted items"""
        db = Database()
        rows = await db.fetchall("SELECT target_id, target_type FROM automod_blacklist WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not rows:
            return await ctx.send("📋 No blacklisted items.", ephemeral=True)
        
        users = []
        roles = []
        channels = []
        
        for row in rows:
            row_dict = dict(row) if row else {}
            target_id = int(row_dict.get('target_id', 0))
            target_type = row_dict.get('target_type')
            
            if target_type == 'user':
                user = ctx.guild.get_member(target_id)
                if user:
                    users.append(f"👤 {user.mention}")
            elif target_type == 'role':
                role = ctx.guild.get_role(target_id)
                if role:
                    roles.append(f"🎭 {role.mention}")
            elif target_type == 'channel':
                channel = ctx.guild.get_channel(target_id)
                if channel:
                    channels.append(f"📢 {channel.mention}")
        
        embed = discord.Embed(title="🍃 Blacklist", color=0x2d8a4e, timestamp=datetime.utcnow())
        if users:
            embed.add_field(name="Users", value="\n".join(users[:20]), inline=False)
        if roles:
            embed.add_field(name="Roles", value="\n".join(roles[:20]), inline=False)
        if channels:
            embed.add_field(name="Channels", value="\n".join(channels[:20]), inline=False)
        
        embed.set_footer(text="Blacklisted items are ignored by automod")
        await ctx.send(embed=embed, ephemeral=True)

    # ========== TEST COMMANDS ==========
    
    @commands.command(name="testnsfw")
    @commands.has_permissions(administrator=True)
    async def test_nsfw(self, ctx):
        """Test the NSFW filter - Admin only"""
        embed = discord.Embed(
            title="🧪 NSFW Filter Test",
            description="The bot will now test the NSFW filter.\n\n"
                       "**Test Cases:**\n"
                       "1. Try sending a message with the word `porn`\n"
                       "2. Try sending an NSFW image\n"
                       "3. Try sending a gore image\n\n"
                       "**Expected Result:** Bot should delete the message and warn you.\n\n"
                       "_This test will auto-delete in 30 seconds._",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        embed.set_footer(text="Test will auto-delete")
        await ctx.send(embed=embed, delete_after=30)

    @commands.command(name="testautomod")
    @commands.has_permissions(administrator=True)
    async def test_automod(self, ctx):
        """Test all automod features - Admin only"""
        embed = discord.Embed(
            title="🧪 AutoMod Test Panel",
            description="```\nTest these commands in this channel:\n\n1. ,,testnsfw - Test NSFW filter\n2. Send \"http://test.com\" - Test link filter\n3. Send \"discord.gg/test\" - Test invite filter\n4. Send \"HELLO THIS IS ALL CAPS\" - Test caps filter\n5. Send the same message 5 times fast - Test spam filter\n\nIf automod is working, messages will be deleted.\n```",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        await ctx.send(embed=embed, delete_after=60)

    @commands.command(name="automodstatus")
    @commands.has_permissions(administrator=True)
    async def automod_status(self, ctx):
        """Check current automod settings - Admin only"""
        db = Database()
        config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        
        if not config:
            await db.close()
            return await ctx.send("❌ No configuration found. Run `,,modsetup` first.", ephemeral=True)
        
        config_dict = dict(config)
        
        status = []
        status.append(f"NSFW Filter: {'✅ ON' if config_dict.get('automod_nsfw', 0) else '❌ OFF'}")
        status.append(f"Spam Filter: {'✅ ON' if config_dict.get('automod_spam', 0) else '❌ OFF'}")
        status.append(f"Caps Filter: {'✅ ON' if config_dict.get('automod_caps', 0) else '❌ OFF'}")
        status.append(f"Links Filter: {'✅ ON' if config_dict.get('automod_links', 0) else '❌ OFF'}")
        status.append(f"Invites Filter: {'✅ ON' if config_dict.get('automod_invites', 0) else '❌ OFF'}")
        status.append(f"Blacklist: {'✅ ON' if config_dict.get('automod_blacklist', 0) else '❌ OFF'}")
        
        embed = discord.Embed(
            title="🤖 AutoMod Status",
            description="```\n" + "\n".join(status) + "\n```",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        embed.set_footer(text="Use dashboard to change these settings")
        
        await db.close()
        await ctx.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(AutoMod(bot))