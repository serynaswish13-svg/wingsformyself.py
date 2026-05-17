import discord
from discord.ext import commands
from systems.database import Database
from datetime import datetime
import asyncio
import re
import time
from typing import Dict, List, Optional, Any, Tuple

# Try to import Colors, fallback if not available
try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2d8a4e
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c


class AutoResponders(commands.Cog):
    """Auto responders and auto reactions system"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.responder_cache: Dict[int, List[Dict[str, Any]]] = {}
        self.react_cache: Dict[int, List[Dict[str, Any]]] = {}
        self.cooldowns: Dict[str, float] = {}
        self._loaded = False
        self._load_lock = asyncio.Lock()

    async def cog_load(self):
        """Load caches when cog loads"""
        await self.load_cache()
        print("✅ AutoResponders cog loaded")

    async def cog_unload(self):
        """Clean up when cog unloads"""
        self._loaded = False
        self.responder_cache.clear()
        self.react_cache.clear()
        self.cooldowns.clear()

    async def load_cache(self):
        """Load all auto responders and auto reacts into cache"""
        if self._loaded:
            return
        
        async with self._load_lock:
            db = Database()
            try:
                # Load responders
                responders = await db.fetchall(
                    "SELECT * FROM autoresponders WHERE enabled = 1"
                )
                self.responder_cache.clear()
                for row in responders:
                    guild_id = row['guild_id']
                    if guild_id not in self.responder_cache:
                        self.responder_cache[guild_id] = []
                    
                    self.responder_cache[guild_id].append({
                        "id": row['id'],
                        "channel_id": row['channel_id'],
                        "trigger": row['trigger_text'],
                        "response": row['response_text'],
                        "match_type": row['match_type'],
                        "cooldown": row['cooldown'],
                        "is_embed": row['is_embed'],
                        "enabled": row['enabled']
                    })
                
                # Load reacts
                reacts = await db.fetchall(
                    "SELECT * FROM autoreacts WHERE enabled = 1"
                )
                self.react_cache.clear()
                for row in reacts:
                    guild_id = row['guild_id']
                    if guild_id not in self.react_cache:
                        self.react_cache[guild_id] = []
                    
                    self.react_cache[guild_id].append({
                        "id": row['id'],
                        "channel_id": row['channel_id'],
                        "trigger": row['trigger_text'],
                        "emoji": row['emoji'],
                        "match_type": row['match_type'],
                        "enabled": row['enabled']
                    })
                
                self._loaded = True
                
            finally:
                await db.close()

    def _check_match(self, content: str, trigger: str, match_type: str) -> bool:
        """Check if content matches trigger based on match type"""
        if not content or not trigger:
            return False
        
        content_lower = content.lower()
        trigger_lower = trigger.lower()
        
        try:
            if match_type == "exact":
                return content_lower == trigger_lower
            elif match_type == "contains":
                return trigger_lower in content_lower
            elif match_type == "startswith":
                return content_lower.startswith(trigger_lower)
            elif match_type == "endswith":
                return content_lower.endswith(trigger_lower)
            elif match_type == "regex":
                return bool(re.search(trigger, content, re.IGNORECASE))
            else:
                return False
        except Exception:
            return False

    def _format_response(self, response: str, message: discord.Message) -> str:
        """Format response with placeholders"""
        replacements = {
            "{user}": message.author.mention,
            "{username}": message.author.name,
            "{user.name}": message.author.name,
            "{user.display_name}": message.author.display_name,
            "{server}": message.guild.name,
            "{guild}": message.guild.name,
            "{user.id}": str(message.author.id),
            "{channel}": message.channel.mention,
            "{channel.name}": message.channel.name,
            "{time}": datetime.utcnow().strftime("%H:%M"),
            "{date}": datetime.utcnow().strftime("%Y-%m-%d")
        }
        for key, value in replacements.items():
            response = response.replace(key, value)
        return response

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        """Handle auto responders and auto reacts"""
        if message.author.bot or not message.guild:
            return
        
        await self.load_cache()
        guild_id = message.guild.id
        
        # Process auto responders
        if guild_id in self.responder_cache:
            for responder in self.responder_cache[guild_id]:
                # Check channel restriction
                if responder["channel_id"] and message.channel.id != responder["channel_id"]:
                    continue
                
                # Check match
                if not self._check_match(message.content, responder["trigger"], responder["match_type"]):
                    continue
                
                # Check cooldown
                cooldown_key = f"resp_{responder['id']}_{message.author.id}"
                now = time.time()
                if cooldown_key in self.cooldowns:
                    if now - self.cooldowns[cooldown_key] < responder["cooldown"]:
                        continue
                
                self.cooldowns[cooldown_key] = now
                
                # Send response
                try:
                    formatted = self._format_response(responder["response"], message)
                    
                    if responder["is_embed"]:
                        embed = discord.Embed(
                            description=formatted,
                            color=Colors.PRIMARY,
                            timestamp=datetime.utcnow()
                        )
                        embed.set_footer(text=f"Auto response • Triggered by {message.author.display_name}")
                        await message.channel.send(embed=embed)
                    else:
                        await message.channel.send(formatted)
                        
                except discord.Forbidden:
                    pass
                except Exception as e:
                    print(f"Auto responder error: {e}")
                
                # Only trigger first matching responder
                break
        
        # Process auto reacts
        if guild_id in self.react_cache:
            for react in self.react_cache[guild_id]:
                # Check channel restriction
                if react["channel_id"] and message.channel.id != react["channel_id"]:
                    continue
                
                # Check match
                if self._check_match(message.content, react["trigger"], react["match_type"]):
                    try:
                        await message.add_reaction(react["emoji"])
                    except discord.Forbidden:
                        pass
                    except discord.HTTPException:
                        pass
                    
                    # Only react with first matching

    # ========== AUTO RESPONDER COMMANDS ==========
    
    @commands.hybrid_group(name="autoresponder", aliases=["ar", "ars"])
    @commands.has_permissions(manage_messages=True)
    async def autoresponder(self, ctx: commands.Context):
        """Auto responder commands"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="🤖 Auto Responder Commands",
                description="```\n,,autoresponder add <trigger> <response>     - Add responder\n,,autoresponder remove <id>                - Remove responder\n,,autoresponder list                       - List all responders\n,,autoresponder edit <id> <new>            - Edit response\n,,autoresponder toggle <id>                - Enable/disable\n,,autoresponder channel <id> [#channel]    - Set channel\n,,autoresponder type <id> <type>           - Set match type\n,,autoresponder cooldown <id> <seconds>    - Set cooldown\n,,autoresponder embed <id>                 - Toggle embed mode\n```",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            embed.add_field(
                name="Match Types",
                value="`exact`, `contains`, `startswith`, `endswith`, `regex`",
                inline=False
            )
            embed.add_field(
                name="Placeholders",
                value="`{user}`, `{username}`, `{server}`, `{channel}`, `{time}`, `{date}`",
                inline=False
            )
            await ctx.send(embed=embed, ephemeral=True)

    @autoresponder.command(name="add")
    async def ar_add(self, ctx: commands.Context, trigger: str, *, response: str):
        """Add a new auto responder"""
        if len(trigger) > 200:
            return await ctx.send("❌ Trigger too long (max 200 characters).", ephemeral=True)
        if len(response) > 2000:
            return await ctx.send("❌ Response too long (max 2000 characters).", ephemeral=True)
        
        db = Database()
        try:
            cursor = await db.execute(
                "INSERT INTO autoresponders (guild_id, trigger_text, response_text) VALUES (?, ?, ?)",
                (ctx.guild.id, trigger, response)
            )
            responder_id = cursor.lastrowid
        finally:
            await db.close()
        
        self._loaded = False
        
        embed = discord.Embed(
            title="✅ Auto Responder Added",
            description=f"ID: `{responder_id}`",
            color=Colors.SUCCESS,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Trigger", value=f"```\n{trigger[:100]}\n```", inline=False)
        embed.add_field(name="Response", value=f"```\n{response[:200]}{'...' if len(response) > 200 else ''}\n```", inline=False)
        await ctx.send(embed=embed, ephemeral=True)

    @autoresponder.command(name="remove")
    async def ar_remove(self, ctx: commands.Context, responder_id: int):
        """Remove an auto responder by ID"""
        db = Database()
        try:
            # Check if exists
            row = await db.fetchone(
                "SELECT id FROM autoresponders WHERE id = ? AND guild_id = ?",
                (responder_id, ctx.guild.id)
            )
            if not row:
                return await ctx.send(f"❌ Auto responder `{responder_id}` not found.", ephemeral=True)
            
            await db.execute(
                "DELETE FROM autoresponders WHERE id = ? AND guild_id = ?",
                (responder_id, ctx.guild.id)
            )
        finally:
            await db.close()
        
        self._loaded = False
        await ctx.send(f"✅ Auto responder `{responder_id}` removed.", ephemeral=True)

    @autoresponder.command(name="list")
    async def ar_list(self, ctx: commands.Context):
        """List all auto responders"""
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT id, enabled, trigger_text, response_text, match_type, channel_id, cooldown, is_embed FROM autoresponders WHERE guild_id = ? ORDER BY id",
                (ctx.guild.id,)
            )
            
            if not rows:
                embed = discord.Embed(
                    title="🤖 Auto Responders",
                    description="No auto responders configured.\nUse `,,autoresponder add <trigger> <response>` to add one.",
                    color=Colors.PRIMARY
                )
                return await ctx.send(embed=embed, ephemeral=True)
            
            embed = discord.Embed(
                title="🤖 Auto Responders",
                description=f"Total: **{len(rows)}**",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            
            for row in rows:
                status = "🟢 ON" if row['enabled'] else "🔴 OFF"
                channel = ctx.guild.get_channel(row['channel_id']) if row['channel_id'] else None
                channel_text = channel.mention if channel else "Any"
                embed_type = "📝 Text" if not row['is_embed'] else "🎨 Embed"
                
                embed.add_field(
                    name=f"#{row['id']} [{status}]",
                    value=f"```\nTrigger: {row['trigger_text'][:50]}\nResponse: {row['response_text'][:80]}{'...' if len(row['response_text']) > 80 else ''}\nType: {row['match_type']} | {embed_type}\nChannel: {channel_text} | Cooldown: {row['cooldown']}s\n```",
                    inline=False
                )
            
            embed.set_footer(text="Use ,,autoresponder info <id> for details")
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @autoresponder.command(name="edit")
    async def ar_edit(self, ctx: commands.Context, responder_id: int, *, new_response: str):
        """Edit a responder's response"""
        if len(new_response) > 2000:
            return await ctx.send("❌ Response too long (max 2000 characters).", ephemeral=True)
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT id FROM autoresponders WHERE id = ? AND guild_id = ?",
                (responder_id, ctx.guild.id)
            )
            if not row:
                return await ctx.send(f"❌ Auto responder `{responder_id}` not found.", ephemeral=True)
            
            await db.execute(
                "UPDATE autoresponders SET response_text = ? WHERE id = ? AND guild_id = ?",
                (new_response, responder_id, ctx.guild.id)
            )
        finally:
            await db.close()
        
        self._loaded = False
        await ctx.send(f"✅ Auto responder `{responder_id}` response updated.", ephemeral=True)

    @autoresponder.command(name="toggle")
    async def ar_toggle(self, ctx: commands.Context, responder_id: int):
        """Enable/disable a responder"""
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT enabled FROM autoresponders WHERE id = ? AND guild_id = ?",
                (responder_id, ctx.guild.id)
            )
            if not row:
                return await ctx.send(f"❌ Auto responder `{responder_id}` not found.", ephemeral=True)
            
            new_state = 0 if row['enabled'] else 1
            await db.execute(
                "UPDATE autoresponders SET enabled = ? WHERE id = ?",
                (new_state, responder_id)
            )
        finally:
            await db.close()
        
        self._loaded = False
        await ctx.send(f"✅ Auto responder `{responder_id}` turned **{'ON' if new_state else 'OFF'}**.", ephemeral=True)

    @autoresponder.command(name="channel")
    async def ar_channel(self, ctx: commands.Context, responder_id: int, channel: discord.TextChannel = None):
        """Set a specific channel for the responder (leave empty for any channel)"""
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT id FROM autoresponders WHERE id = ? AND guild_id = ?",
                (responder_id, ctx.guild.id)
            )
            if not row:
                return await ctx.send(f"❌ Auto responder `{responder_id}` not found.", ephemeral=True)
            
            await db.execute(
                "UPDATE autoresponders SET channel_id = ? WHERE id = ? AND guild_id = ?",
                (channel.id if channel else None, responder_id, ctx.guild.id)
            )
        finally:
            await db.close()
        
        self._loaded = False
        
        if channel:
            await ctx.send(f"✅ Auto responder `{responder_id}` will only work in {channel.mention}", ephemeral=True)
        else:
            await ctx.send(f"✅ Auto responder `{responder_id}` will work in **any channel**.", ephemeral=True)

    @autoresponder.command(name="type")
    async def ar_type(self, ctx: commands.Context, responder_id: int, match_type: str):
        """Set match type: exact, contains, startswith, endswith, regex"""
        valid = ["exact", "contains", "startswith", "endswith", "regex"]
        match_type_lower = match_type.lower()
        
        if match_type_lower not in valid:
            return await ctx.send(f"❌ Invalid type. Use: {', '.join(valid)}", ephemeral=True)
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT id FROM autoresponders WHERE id = ? AND guild_id = ?",
                (responder_id, ctx.guild.id)
            )
            if not row:
                return await ctx.send(f"❌ Auto responder `{responder_id}` not found.", ephemeral=True)
            
            await db.execute(
                "UPDATE autoresponders SET match_type = ? WHERE id = ? AND guild_id = ?",
                (match_type_lower, responder_id, ctx.guild.id)
            )
        finally:
            await db.close()
        
        self._loaded = False
        await ctx.send(f"✅ Auto responder `{responder_id}` match type: **{match_type_lower}**", ephemeral=True)

    @autoresponder.command(name="cooldown")
    async def ar_cooldown(self, ctx: commands.Context, responder_id: int, seconds: int):
        """Set cooldown between responses (in seconds)"""
        if seconds < 0 or seconds > 300:
            return await ctx.send("❌ Cooldown must be between 0 and 300 seconds.", ephemeral=True)
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT id FROM autoresponders WHERE id = ? AND guild_id = ?",
                (responder_id, ctx.guild.id)
            )
            if not row:
                return await ctx.send(f"❌ Auto responder `{responder_id}` not found.", ephemeral=True)
            
            await db.execute(
                "UPDATE autoresponders SET cooldown = ? WHERE id = ? AND guild_id = ?",
                (seconds, responder_id, ctx.guild.id)
            )
        finally:
            await db.close()
        
        self._loaded = False
        
        status = f"{seconds} seconds" if seconds > 0 else "disabled"
        await ctx.send(f"✅ Auto responder `{responder_id}` cooldown: **{status}**", ephemeral=True)

    @autoresponder.command(name="embed")
    async def ar_embed(self, ctx: commands.Context, responder_id: int):
        """Toggle embed mode for a responder"""
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT is_embed FROM autoresponders WHERE id = ? AND guild_id = ?",
                (responder_id, ctx.guild.id)
            )
            if not row:
                return await ctx.send(f"❌ Auto responder `{responder_id}` not found.", ephemeral=True)
            
            new_state = 0 if row['is_embed'] else 1
            await db.execute(
                "UPDATE autoresponders SET is_embed = ? WHERE id = ?",
                (new_state, responder_id)
            )
        finally:
            await db.close()
        
        self._loaded = False
        await ctx.send(f"✅ Auto responder `{responder_id}` embed mode: **{'ON' if new_state else 'OFF'}**", ephemeral=True)

    @autoresponder.command(name="info")
    async def ar_info(self, ctx: commands.Context, responder_id: int):
        """Show detailed information about an auto responder"""
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT * FROM autoresponders WHERE id = ? AND guild_id = ?",
                (responder_id, ctx.guild.id)
            )
            if not row:
                return await ctx.send(f"❌ Auto responder `{responder_id}` not found.", ephemeral=True)
            
            channel = ctx.guild.get_channel(row['channel_id']) if row['channel_id'] else None
            
            embed = discord.Embed(
                title=f"🤖 Auto Responder #{responder_id}",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Status", value="🟢 Enabled" if row['enabled'] else "🔴 Disabled", inline=True)
            embed.add_field(name="Match Type", value=row['match_type'], inline=True)
            embed.add_field(name="Channel", value=channel.mention if channel else "Any", inline=True)
            embed.add_field(name="Cooldown", value=f"{row['cooldown']}s", inline=True)
            embed.add_field(name="Embed Mode", value="✅ On" if row['is_embed'] else "❌ Off", inline=True)
            embed.add_field(name="Trigger", value=f"```\n{row['trigger_text'][:200]}\n```", inline=False)
            embed.add_field(name="Response", value=f"```\n{row['response_text'][:500]}{'...' if len(row['response_text']) > 500 else ''}\n```", inline=False)
            
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()


    # ========== AUTO REACT COMMANDS ==========
    
    @commands.hybrid_group(name="autoreact", aliases=["areact"])
    @commands.has_permissions(manage_messages=True)
    async def autoreact(self, ctx: commands.Context):
        """Auto react commands"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="😊 Auto React Commands",
                description="```\n,,autoreact add <emoji> <trigger>     - Add auto react\n,,autoreact remove <id>                - Remove auto react\n,,autoreact list                       - List all auto reacts\n,,autoreact channel <id> [#channel]    - Set channel\n,,autoreact type <id> <type>           - Set match type\n,,autoreact toggle <id>                - Enable/disable\n```",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            embed.add_field(
                name="Match Types",
                value="`exact`, `contains`, `startswith`, `endswith`, `regex`",
                inline=False
            )
            await ctx.send(embed=embed, ephemeral=True)

    @autoreact.command(name="add")
    async def areact_add(self, ctx: commands.Context, emoji: str, *, trigger: str):
        """Add a new auto react"""
        if len(trigger) > 200:
            return await ctx.send("❌ Trigger too long (max 200 characters).", ephemeral=True)
        
        # Validate emoji
        try:
            # Try to convert to emoji (will raise if invalid)
            await ctx.message.add_reaction(emoji)
            await ctx.message.remove_reaction(emoji, ctx.bot.user)
        except Exception:
            return await ctx.send("❌ Invalid emoji. Please provide a valid emoji.", ephemeral=True)
        
        db = Database()
        try:
            cursor = await db.execute(
                "INSERT INTO autoreacts (guild_id, trigger_text, emoji) VALUES (?, ?, ?)",
                (ctx.guild.id, trigger, emoji)
            )
            react_id = cursor.lastrowid
        finally:
            await db.close()
        
        self._loaded = False
        
        embed = discord.Embed(
            title="✅ Auto React Added",
            description=f"ID: `{react_id}`",
            color=Colors.SUCCESS,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Emoji", value=emoji, inline=True)
        embed.add_field(name="Trigger", value=f"```\n{trigger[:100]}\n```", inline=False)
        await ctx.send(embed=embed, ephemeral=True)

    @autoreact.command(name="remove")
    async def areact_remove(self, ctx: commands.Context, react_id: int):
        """Remove an auto react by ID"""
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT id FROM autoreacts WHERE id = ? AND guild_id = ?",
                (react_id, ctx.guild.id)
            )
            if not row:
                return await ctx.send(f"❌ Auto react `{react_id}` not found.", ephemeral=True)
            
            await db.execute(
                "DELETE FROM autoreacts WHERE id = ? AND guild_id = ?",
                (react_id, ctx.guild.id)
            )
        finally:
            await db.close()
        
        self._loaded = False
        await ctx.send(f"✅ Auto react `{react_id}` removed.", ephemeral=True)

    @autoreact.command(name="list")
    async def areact_list(self, ctx: commands.Context):
        """List all auto reacts"""
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT id, enabled, trigger_text, emoji, match_type, channel_id FROM autoreacts WHERE guild_id = ? ORDER BY id",
                (ctx.guild.id,)
            )
            
            if not rows:
                embed = discord.Embed(
                    title="😊 Auto Reacts",
                    description="No auto reacts configured.\nUse `,,autoreact add :emoji: trigger` to add one.",
                    color=Colors.PRIMARY
                )
                return await ctx.send(embed=embed, ephemeral=True)
            
            embed = discord.Embed(
                title="😊 Auto Reacts",
                description=f"Total: **{len(rows)}**",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            
            for row in rows:
                status = "🟢 ON" if row['enabled'] else "🔴 OFF"
                channel = ctx.guild.get_channel(row['channel_id']) if row['channel_id'] else None
                channel_text = channel.mention if channel else "Any"
                
                embed.add_field(
                    name=f"#{row['id']} [{status}]",
                    value=f"```\nEmoji: {row['emoji']}\nTrigger: {row['trigger_text'][:80]}{'...' if len(row['trigger_text']) > 80 else ''}\nType: {row['match_type']} | Channel: {channel_text}\n```",
                    inline=False
                )
            
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @autoreact.command(name="channel")
    async def areact_channel(self, ctx: commands.Context, react_id: int, channel: discord.TextChannel = None):
        """Set a specific channel for the auto react (leave empty for any channel)"""
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT id FROM autoreacts WHERE id = ? AND guild_id = ?",
                (react_id, ctx.guild.id)
            )
            if not row:
                return await ctx.send(f"❌ Auto react `{react_id}` not found.", ephemeral=True)
            
            await db.execute(
                "UPDATE autoreacts SET channel_id = ? WHERE id = ? AND guild_id = ?",
                (channel.id if channel else None, react_id, ctx.guild.id)
            )
        finally:
            await db.close()
        
        self._loaded = False
        
        if channel:
            await ctx.send(f"✅ Auto react `{react_id}` will only work in {channel.mention}", ephemeral=True)
        else:
            await ctx.send(f"✅ Auto react `{react_id}` will work in **any channel**.", ephemeral=True)

    @autoreact.command(name="type")
    async def areact_type(self, ctx: commands.Context, react_id: int, match_type: str):
        """Set match type: exact, contains, startswith, endswith, regex"""
        valid = ["exact", "contains", "startswith", "endswith", "regex"]
        match_type_lower = match_type.lower()
        
        if match_type_lower not in valid:
            return await ctx.send(f"❌ Invalid type. Use: {', '.join(valid)}", ephemeral=True)
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT id FROM autoreacts WHERE id = ? AND guild_id = ?",
                (react_id, ctx.guild.id)
            )
            if not row:
                return await ctx.send(f"❌ Auto react `{react_id}` not found.", ephemeral=True)
            
            await db.execute(
                "UPDATE autoreacts SET match_type = ? WHERE id = ? AND guild_id = ?",
                (match_type_lower, react_id, ctx.guild.id)
            )
        finally:
            await db.close()
        
        self._loaded = False
        await ctx.send(f"✅ Auto react `{react_id}` match type: **{match_type_lower}**", ephemeral=True)

    @autoreact.command(name="toggle")
    async def areact_toggle(self, ctx: commands.Context, react_id: int):
        """Enable/disable an auto react"""
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT enabled FROM autoreacts WHERE id = ? AND guild_id = ?",
                (react_id, ctx.guild.id)
            )
            if not row:
                return await ctx.send(f"❌ Auto react `{react_id}` not found.", ephemeral=True)
            
            new_state = 0 if row['enabled'] else 1
            await db.execute(
                "UPDATE autoreacts SET enabled = ? WHERE id = ?",
                (new_state, react_id)
            )
        finally:
            await db.close()
        
        self._loaded = False
        await ctx.send(f"✅ Auto react `{react_id}` turned **{'ON' if new_state else 'OFF'}**.", ephemeral=True)

    @autoreact.command(name="info")
    async def areact_info(self, ctx: commands.Context, react_id: int):
        """Show detailed information about an auto react"""
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT * FROM autoreacts WHERE id = ? AND guild_id = ?",
                (react_id, ctx.guild.id)
            )
            if not row:
                return await ctx.send(f"❌ Auto react `{react_id}` not found.", ephemeral=True)
            
            channel = ctx.guild.get_channel(row['channel_id']) if row['channel_id'] else None
            
            embed = discord.Embed(
                title=f"😊 Auto React #{react_id}",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Status", value="🟢 Enabled" if row['enabled'] else "🔴 Disabled", inline=True)
            embed.add_field(name="Emoji", value=row['emoji'], inline=True)
            embed.add_field(name="Match Type", value=row['match_type'], inline=True)
            embed.add_field(name="Channel", value=channel.mention if channel else "Any", inline=True)
            embed.add_field(name="Trigger", value=f"```\n{row['trigger_text'][:200]}\n```", inline=False)
            
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    cog = AutoResponders(bot)
    await bot.add_cog(cog)
    await cog.load_cache()
    print("✅ AutoResponders cog loaded")