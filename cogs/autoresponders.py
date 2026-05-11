import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
import asyncio, re, time

class AutoResponders(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.responder_cache = {}
        self.react_cache = {}
        self.cooldowns = {}
        self.loaded = False

    async def load_cache(self):
        if self.loaded:
            return
        
        db = Database()
        
        # Load responders
        responders = await db.fetchall("SELECT * FROM autoresponders WHERE enabled=1")
        for r in responders:
            gid = r[1]
            if gid not in self.responder_cache:
                self.responder_cache[gid] = []
            self.responder_cache[gid].append({
                "id": r[0],
                "channel_id": r[2],
                "trigger": r[3],
                "response": r[4],
                "match_type": r[5],
                "cooldown": r[6],
                "is_embed": r[7]
            })
        
        # Load reacts
        reacts = await db.fetchall("SELECT * FROM autoreacts WHERE enabled=1")
        for r in reacts:
            gid = r[1]
            if gid not in self.react_cache:
                self.react_cache[gid] = []
            self.react_cache[gid].append({
                "id": r[0],
                "channel_id": r[2],
                "trigger": r[3],
                "emoji": r[4],
                "match_type": r[5]
            })
        
        await db.close()
        self.loaded = True

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        
        await self.load_cache()
        gid = message.guild.id

        # Auto responders
        if gid in self.responder_cache:
            for r in self.responder_cache[gid]:
                if r["channel_id"] and message.channel.id != r["channel_id"]:
                    continue
                
                if not self.check_match(message.content, r["trigger"], r["match_type"]):
                    continue
                
                # Cooldown check
                key = f"{r['id']}_{message.author.id}"
                now = time.time()
                if key in self.cooldowns and now - self.cooldowns[key] < r["cooldown"]:
                    continue
                
                self.cooldowns[key] = now
                
                try:
                    text = r["response"].replace("{user}", message.author.mention)
                    text = text.replace("{username}", message.author.name)
                    text = text.replace("{server}", message.guild.name)
                    text = text.replace("{user.id}", str(message.author.id))
                    text = text.replace("{channel}", message.channel.mention)
                    
                    if r["is_embed"]:
                        embed = discord.Embed(description=text, color=0x2d8a4e)
                        await message.channel.send(embed=embed)
                    else:
                        await message.channel.send(text)
                except discord.Forbidden:
                    pass
                break

        # Auto reacts
        if gid in self.react_cache:
            for r in self.react_cache[gid]:
                if r["channel_id"] and message.channel.id != r["channel_id"]:
                    continue
                
                if self.check_match(message.content, r["trigger"], r["match_type"]):
                    try:
                        await message.add_reaction(r["emoji"])
                    except:
                        pass

    def check_match(self, content, trigger, match_type):
        cl = content.lower()
        tl = trigger.lower()
        
        if match_type == "exact":
            return cl == tl
        if match_type == "contains":
            return tl in cl
        if match_type == "startswith":
            return cl.startswith(tl)
        if match_type == "endswith":
            return cl.endswith(tl)
        if match_type == "regex":
            try:
                return bool(re.search(trigger, content, re.IGNORECASE))
            except:
                return False
        return False

    # ========== AUTO RESPONDER COMMANDS ==========
    @commands.hybrid_group(name="autoresponder", aliases=["ar", "ars"])
    @commands.has_permissions(manage_messages=True)
    async def autoresponder(self, ctx):
        """Auto responder commands"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="🍃 Auto Responder",
                description="```\n,,autoresponder add <trigger> <response>\n,,autoresponder remove <id>\n,,autoresponder list\n,,autoresponder edit <id> <new>\n,,autoresponder toggle <id>\n,,autoresponder channel <id> #channel\n,,autoresponder type <id> exact|contains|startswith|endswith|regex\n,,autoresponder cooldown <id> <seconds>\n,,autoresponder embed <id>\n```",
                color=0x2d8a4e
            )
            await ctx.send(embed=embed, ephemeral=True)

    @autoresponder.command(name="add")
    async def ar_add(self, ctx, trigger: str, *, response: str):
        """Add a new auto responder"""
        db = Database()
        await db.execute(
            "INSERT INTO autoresponders (guild_id, trigger_text, response_text) VALUES (?,?,?)",
            (ctx.guild.id, trigger, response)
        )
        await db.close()
        self.loaded = False
        await ctx.send(f"Responder added. Trigger: `{trigger}`", ephemeral=True)

    @autoresponder.command(name="remove")
    async def ar_remove(self, ctx, rid: int):
        """Remove an auto responder by ID"""
        db = Database()
        await db.execute(
            "DELETE FROM autoresponders WHERE id=? AND guild_id=?",
            (rid, ctx.guild.id)
        )
        await db.close()
        self.loaded = False
        await ctx.send(f"Responder `{rid}` removed.", ephemeral=True)

    @autoresponder.command(name="list")
    async def ar_list(self, ctx):
        """List all auto responders"""
        db = Database()
        rows = await db.fetchall(
            "SELECT id, enabled, trigger_text, response_text, match_type, channel_id, cooldown FROM autoresponders WHERE guild_id=?",
            (ctx.guild.id,)
        )
        await db.close()
        
        if not rows:
            return await ctx.send("```\nNo auto responders configured.\nUse ,,autoresponder add <trigger> <response>\n```", ephemeral=True)
        
        embed = discord.Embed(
            title="🍃 Auto Responders",
            description=f"Total: {len(rows)}",
            color=0x2d8a4e
        )
        
        for r in rows:
            status = "ON" if r[1] else "OFF"
            channel = ctx.guild.get_channel(r[5]) if r[5] else None
            channel_text = channel.mention if channel else "Any"
            embed.add_field(
                name=f"ID: {r[0]} [{status}]",
                value=f"```\nTrigger: {r[2][:40]}\nResponse: {r[3][:50]}{'...' if len(r[3]) > 50 else ''}\nType: {r[4]} | Channel: {channel_text} | Cooldown: {r[6]}s\n```",
                inline=False
            )
        
        await ctx.send(embed=embed, ephemeral=True)

    @autoresponder.command(name="edit")
    async def ar_edit(self, ctx, rid: int, *, new_text: str):
        """Edit a responder's response"""
        db = Database()
        await db.execute(
            "UPDATE autoresponders SET response_text=? WHERE id=? AND guild_id=?",
            (new_text, rid, ctx.guild.id)
        )
        await db.close()
        self.loaded = False
        await ctx.send(f"Responder `{rid}` updated.", ephemeral=True)

    @autoresponder.command(name="toggle")
    async def ar_toggle(self, ctx, rid: int):
        """Enable/disable a responder"""
        db = Database()
        row = await db.fetch(
            "SELECT enabled FROM autoresponders WHERE id=? AND guild_id=?",
            (rid, ctx.guild.id)
        )
        if not row:
            await db.close()
            return await ctx.send(f"Responder `{rid}` not found.", ephemeral=True)
        
        new = 0 if row[0] else 1
        await db.execute(
            "UPDATE autoresponders SET enabled=? WHERE id=?",
            (new, rid)
        )
        await db.close()
        self.loaded = False
        await ctx.send(f"Responder `{rid}` turned {'ON' if new else 'OFF'}.", ephemeral=True)

    @autoresponder.command(name="channel")
    async def ar_channel(self, ctx, rid: int, channel: discord.TextChannel = None):
        """Set a specific channel for the responder (leave empty for any channel)"""
        db = Database()
        await db.execute(
            "UPDATE autoresponders SET channel_id=? WHERE id=? AND guild_id=?",
            (channel.id if channel else None, rid, ctx.guild.id)
        )
        await db.close()
        self.loaded = False
        
        if channel:
            await ctx.send(f"Responder `{rid}` will only work in {channel.mention}", ephemeral=True)
        else:
            await ctx.send(f"Responder `{rid}` will work in any channel.", ephemeral=True)

    @autoresponder.command(name="type")
    async def ar_type(self, ctx, rid: int, match_type: str):
        """Set match type: exact, contains, startswith, endswith, regex"""
        valid = ["exact", "contains", "startswith", "endswith", "regex"]
        if match_type.lower() not in valid:
            return await ctx.send(f"Invalid type. Use: {', '.join(valid)}", ephemeral=True)
        
        db = Database()
        await db.execute(
            "UPDATE autoresponders SET match_type=? WHERE id=? AND guild_id=?",
            (match_type.lower(), rid, ctx.guild.id)
        )
        await db.close()
        self.loaded = False
        await ctx.send(f"Responder `{rid}` match type: {match_type}", ephemeral=True)

    @autoresponder.command(name="cooldown")
    async def ar_cooldown(self, ctx, rid: int, seconds: int):
        """Set cooldown between responses (in seconds)"""
        if seconds < 0 or seconds > 300:
            return await ctx.send("Cooldown must be between 0 and 300 seconds.", ephemeral=True)
        
        db = Database()
        await db.execute(
            "UPDATE autoresponders SET cooldown=? WHERE id=? AND guild_id=?",
            (seconds, rid, ctx.guild.id)
        )
        await db.close()
        self.loaded = False
        await ctx.send(f"Responder `{rid}` cooldown: {seconds}s", ephemeral=True)

    @autoresponder.command(name="embed")
    async def ar_embed(self, ctx, rid: int):
        """Toggle embed mode for a responder"""
        db = Database()
        row = await db.fetch(
            "SELECT is_embed FROM autoresponders WHERE id=? AND guild_id=?",
            (rid, ctx.guild.id)
        )
        if not row:
            await db.close()
            return await ctx.send(f"Responder `{rid}` not found.", ephemeral=True)
        
        new = 0 if row[0] else 1
        await db.execute(
            "UPDATE autoresponders SET is_embed=? WHERE id=?",
            (new, rid)
        )
        await db.close()
        self.loaded = False
        await ctx.send(f"Responder `{rid}` embed mode: {'ON' if new else 'OFF'}", ephemeral=True)

    # ========== AUTO REACT COMMANDS ==========
    @commands.hybrid_group(name="autoreact", aliases=["areact"])
    @commands.has_permissions(manage_messages=True)
    async def autoreact(self, ctx):
        """Auto react commands"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="🍃 Auto React",
                description="```\n,,autoreact add <emoji> <trigger>\n,,autoreact remove <id>\n,,autoreact list\n,,autoreact channel <id> #channel\n,,autoreact type <id> exact|contains|startswith|endswith|regex\n,,autoreact toggle <id>\n```",
                color=0x2d8a4e
            )
            await ctx.send(embed=embed, ephemeral=True)

    @autoreact.command(name="add")
    async def areact_add(self, ctx, emoji: str, *, trigger: str):
        """Add a new auto react"""
        db = Database()
        await db.execute(
            "INSERT INTO autoreacts (guild_id, trigger_text, emoji) VALUES (?,?,?)",
            (ctx.guild.id, trigger, emoji)
        )
        await db.close()
        self.loaded = False
        await ctx.send(f"Auto react added. Emoji: {emoji} | Trigger: `{trigger}`", ephemeral=True)

    @autoreact.command(name="remove")
    async def areact_remove(self, ctx, rid: int):
        """Remove an auto react by ID"""
        db = Database()
        await db.execute(
            "DELETE FROM autoreacts WHERE id=? AND guild_id=?",
            (rid, ctx.guild.id)
        )
        await db.close()
        self.loaded = False
        await ctx.send(f"Auto react `{rid}` removed.", ephemeral=True)

    @autoreact.command(name="list")
    async def areact_list(self, ctx):
        """List all auto reacts"""
        db = Database()
        rows = await db.fetchall(
            "SELECT id, enabled, trigger_text, emoji, match_type, channel_id FROM autoreacts WHERE guild_id=?",
            (ctx.guild.id,)
        )
        await db.close()
        
        if not rows:
            return await ctx.send("```\nNo auto reacts configured.\nUse ,,autoreact add :emoji: trigger\n```", ephemeral=True)
        
        embed = discord.Embed(
            title="🍃 Auto Reacts",
            description=f"Total: {len(rows)}",
            color=0x2d8a4e
        )
        
        for r in rows:
            status = "ON" if r[1] else "OFF"
            channel = ctx.guild.get_channel(r[5]) if r[5] else None
            channel_text = channel.mention if channel else "Any"
            embed.add_field(
                name=f"ID: {r[0]} [{status}]",
                value=f"```\nEmoji: {r[3]}\nTrigger: {r[2][:50]}\nType: {r[4]} | Channel: {channel_text}\n```",
                inline=False
            )
        
        await ctx.send(embed=embed, ephemeral=True)

    @autoreact.command(name="channel")
    async def areact_channel(self, ctx, rid: int, channel: discord.TextChannel = None):
        """Set a specific channel for the auto react (leave empty for any channel)"""
        db = Database()
        await db.execute(
            "UPDATE autoreacts SET channel_id=? WHERE id=? AND guild_id=?",
            (channel.id if channel else None, rid, ctx.guild.id)
        )
        await db.close()
        self.loaded = False
        
        if channel:
            await ctx.send(f"Auto react `{rid}` will only work in {channel.mention}", ephemeral=True)
        else:
            await ctx.send(f"Auto react `{rid}` will work in any channel.", ephemeral=True)

    @autoreact.command(name="type")
    async def areact_type(self, ctx, rid: int, match_type: str):
        """Set match type: exact, contains, startswith, endswith, regex"""
        valid = ["exact", "contains", "startswith", "endswith", "regex"]
        if match_type.lower() not in valid:
            return await ctx.send(f"Invalid type. Use: {', '.join(valid)}", ephemeral=True)
        
        db = Database()
        await db.execute(
            "UPDATE autoreacts SET match_type=? WHERE id=? AND guild_id=?",
            (match_type.lower(), rid, ctx.guild.id)
        )
        await db.close()
        self.loaded = False
        await ctx.send(f"Auto react `{rid}` match type: {match_type}", ephemeral=True)

    @autoreact.command(name="toggle")
    async def areact_toggle(self, ctx, rid: int):
        """Enable/disable an auto react"""
        db = Database()
        row = await db.fetch(
            "SELECT enabled FROM autoreacts WHERE id=? AND guild_id=?",
            (rid, ctx.guild.id)
        )
        if not row:
            await db.close()
            return await ctx.send(f"Auto react `{rid}` not found.", ephemeral=True)
        
        new = 0 if row[0] else 1
        await db.execute(
            "UPDATE autoreacts SET enabled=? WHERE id=?",
            (new, rid)
        )
        await db.close()
        self.loaded = False
        await ctx.send(f"Auto react `{rid}` turned {'ON' if new else 'OFF'}.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(AutoResponders(bot))