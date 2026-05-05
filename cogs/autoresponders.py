import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from utils.checks import has_fake_permission
from config import Colors
import asyncio
import re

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
        responders = await db.fetchall("SELECT * FROM autoresponders WHERE enabled = 1")
        for r in responders:
            guild_id = r[1]
            if guild_id not in self.responder_cache:
                self.responder_cache[guild_id] = []
            self.responder_cache[guild_id].append({
                "id": r[0],
                "channel_id": r[2],
                "trigger": r[3],
                "response": r[4],
                "match_type": r[5],
                "cooldown": r[6],
                "is_embed": r[7],
            })
        
        # Load reacts
        reacts = await db.fetchall("SELECT * FROM autoreacts WHERE enabled = 1")
        for r in reacts:
            guild_id = r[1]
            if guild_id not in self.react_cache:
                self.react_cache[guild_id] = []
            self.react_cache[guild_id].append({
                "id": r[0],
                "channel_id": r[2],
                "trigger": r[3],
                "emoji": r[4],
                "match_type": r[5],
            })
        
        await db.close()
        self.loaded = True

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot:
            return
        if not message.guild:
            return
        
        await self.load_cache()
        guild_id = message.guild.id
        
        # Check auto-responders
        if guild_id in self.responder_cache:
            for responder in self.responder_cache[guild_id]:
                # Channel filter
                if responder["channel_id"] and message.channel.id != responder["channel_id"]:
                    continue
                
                # Match check
                if self.check_match(message.content, responder["trigger"], responder["match_type"]):
                    # Cooldown check
                    cooldown_key = f"{responder['id']}_{message.author.id}"
                    if cooldown_key in self.cooldowns:
                        if asyncio.get_event_loop().time() - self.cooldowns[cooldown_key] < responder["cooldown"]:
                            continue
                    
                    self.cooldowns[cooldown_key] = asyncio.get_event_loop().time()
                    
                    # Send response
                    try:
                        response = responder["response"]
                        response = response.replace("{user}", message.author.mention)
                        response = response.replace("{username}", message.author.name)
                        response = response.replace("{server}", message.guild.name)
                        
                        if responder["is_embed"]:
                            embed = discord.Embed(description=response, color=Colors.PRIMARY)
                            await message.channel.send(embed=embed)
                        else:
                            await message.channel.send(response)
                    except:
                        pass
                    break  # Only first match
        
        # Check auto-reacts
        if guild_id in self.react_cache:
            for react in self.react_cache[guild_id]:
                if react["channel_id"] and message.channel.id != react["channel_id"]:
                    continue
                
                if self.check_match(message.content, react["trigger"], react["match_type"]):
                    try:
                        await message.add_reaction(react["emoji"])
                    except:
                        pass

    def check_match(self, content, trigger, match_type):
        """Check if content matches trigger based on match type."""
        content_lower = content.lower()
        trigger_lower = trigger.lower()
        
        if match_type == "exact":
            return content_lower == trigger_lower
        elif match_type == "contains":
            return trigger_lower in content_lower
        elif match_type == "startswith":
            return content_lower.startswith(trigger_lower)
        elif match_type == "endswith":
            return content_lower.endswith(trigger_lower)
        elif match_type == "regex":
            try:
                return bool(re.search(trigger, content, re.IGNORECASE))
            except:
                return False
        return False

    @commands.hybrid_group(name="autoresponder", description="Manage auto-responders")
    @commands.has_permissions(manage_messages=True)
    async def autoresponder(self, ctx: commands.Context):
        if ctx.invoked_subcommand is None:
            await ctx.send(embed=EmbedBuilder.error("Usage", "Use `,,autoresponder add/remove/list/edit/toggle`"), ephemeral=True)

    @autoresponder.command(name="add", description="Add an auto-responder")
    async def autoresponder_add(self, ctx: commands.Context, trigger: str, *, response: str = None):
        if not response:
            await ctx.send(embed=EmbedBuilder.error("Usage", "`,,autoresponder add <trigger> <response> [channel] [match_type]`"), ephemeral=True)
            return
        
        # Parse optional args from response string
        parts = response.rsplit(" ", 2)
        channel = None
        match_type = "exact"
        
        if len(parts) >= 2:
            if parts[-1] in ["exact", "contains", "startswith", "endswith", "regex"]:
                match_type = parts[-1]
                response = " ".join(parts[:-1])
        
        # Check if last part is channel mention
        if parts and parts[-1].startswith("<#") and parts[-1].endswith(">"):
            try:
                channel_id = int(parts[-1].replace("<#", "").replace(">", ""))
                channel = ctx.guild.get_channel(channel_id)
                if channel:
                    response = " ".join(parts[:-1])
            except:
                pass
        
        db = Database()
        await db.execute(
            "INSERT INTO autoresponders (guild_id, channel_id, trigger_text, response_text, match_type) VALUES (?, ?, ?, ?, ?)",
            (ctx.guild.id, channel.id if channel else None, trigger, response, match_type)
        )
        await db.close()
        
        # Reload cache
        self.loaded = False
        
        await ctx.send(embed=EmbedBuilder.success("Auto-Responder Added", f"Trigger: `{trigger}`\nType: `{match_type}`"), ephemeral=True)

    @autoresponder.command(name="remove", description="Remove an auto-responder")
    async def autoresponder_remove(self, ctx: commands.Context, responder_id: int):
        db = Database()
        await db.execute("DELETE FROM autoresponders WHERE id = ? AND guild_id = ?", (responder_id, ctx.guild.id))
        await db.close()
        
        self.loaded = False
        await ctx.send(embed=EmbedBuilder.success("Removed", f"Auto-responder #{responder_id} deleted."), ephemeral=True)

    @autoresponder.command(name="list", description="List auto-responders")
    async def autoresponder_list(self, ctx: commands.Context):
        db = Database()
        responders = await db.fetchall("SELECT * FROM autoresponders WHERE guild_id = ?", (ctx.guild.id,))
        await db.close()
        
        if not responders:
            await ctx.send(embed=EmbedBuilder.info("None", "No auto-responders."), ephemeral=True)
            return
        
        embed = discord.Embed(title="🤖 Auto-Responders", color=Colors.PRIMARY)
        for r in responders[:25]:
            status = "✅" if r[5] else "❌"
            channel_text = f"<#{r[2]}>" if r[2] else "All channels"
            embed.add_field(
                name=f"#{r[0]} {status} — {channel_text}",
                value=f"**Trigger:** `{r[3]}`\n**Type:** `{r[4]}`\n**Response:** {r[4][:100]}",
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)

    @autoresponder.command(name="edit", description="Edit an auto-responder")
    async def autoresponder_edit(self, ctx: commands.Context, responder_id: int, *, new_response: str):
        db = Database()
        await db.execute("UPDATE autoresponders SET response_text = ? WHERE id = ? AND guild_id = ?", (new_response, responder_id, ctx.guild.id))
        await db.close()
        
        self.loaded = False
        await ctx.send(embed=EmbedBuilder.success("Edited", f"Auto-responder #{responder_id} updated."), ephemeral=True)

    @autoresponder.command(name="toggle", description="Enable/disable an auto-responder")
    async def autoresponder_toggle(self, ctx: commands.Context, responder_id: int):
        db = Database()
        responder = await db.fetch("SELECT enabled FROM autoresponders WHERE id = ? AND guild_id = ?", (responder_id, ctx.guild.id))
        
        if not responder:
            await db.close()
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No responder #{responder_id}."), ephemeral=True)
            return
        
        new_state = 0 if responder[0] else 1
        await db.execute("UPDATE autoresponders SET enabled = ? WHERE id = ?", (new_state, responder_id))
        await db.close()
        
        self.loaded = False
        state = "enabled" if new_state else "disabled"
        await ctx.send(embed=EmbedBuilder.success("Toggled", f"Auto-responder #{responder_id} {state}."), ephemeral=True)

    @autoresponder.command(name="cooldown", description="Set cooldown for an auto-responder")
    async def autoresponder_cooldown(self, ctx: commands.Context, responder_id: int, seconds: int):
        db = Database()
        await db.execute("UPDATE autoresponders SET cooldown = ? WHERE id = ? AND guild_id = ?", (seconds, responder_id, ctx.guild.id))
        await db.close()
        
        self.loaded = False
        await ctx.send(embed=EmbedBuilder.success("Cooldown Set", f"Responder #{responder_id}: {seconds}s cooldown."), ephemeral=True)

    # ==================== AUTO-REACT ====================
    @commands.hybrid_group(name="autoreact", description="Manage auto-reactions")
    @commands.has_permissions(manage_messages=True)
    async def autoreact(self, ctx: commands.Context):
        if ctx.invoked_subcommand is None:
            await ctx.send(embed=EmbedBuilder.error("Usage", "`,,autoreact add/remove/list/multiple`"), ephemeral=True)

    @autoreact.command(name="add", description="Add an auto-reaction")
    async def autoreact_add(self, ctx: commands.Context, emoji: str, trigger: str, channel: discord.TextChannel = None, match_type: str = "exact"):
        if match_type not in ["exact", "contains", "startswith", "endswith", "regex"]:
            await ctx.send(embed=EmbedBuilder.error("Invalid Type", "Use: exact, contains, startswith, endswith, regex"), ephemeral=True)
            return
        
        db = Database()
        await db.execute(
            "INSERT INTO autoreacts (guild_id, channel_id, trigger_text, emoji, match_type) VALUES (?, ?, ?, ?, ?)",
            (ctx.guild.id, channel.id if channel else None, trigger, emoji, match_type)
        )
        await db.close()
        
        self.loaded = False
        await ctx.send(embed=EmbedBuilder.success("Auto-React Added", f"`{trigger}` → {emoji}"), ephemeral=True)

    @autoreact.command(name="remove", description="Remove an auto-reaction")
    async def autoreact_remove(self, ctx: commands.Context, react_id: int):
        db = Database()
        await db.execute("DELETE FROM autoreacts WHERE id = ? AND guild_id = ?", (react_id, ctx.guild.id))
        await db.close()
        
        self.loaded = False
        await ctx.send(embed=EmbedBuilder.success("Removed", f"Auto-react #{react_id} deleted."), ephemeral=True)

    @autoreact.command(name="list", description="List auto-reactions")
    async def autoreact_list(self, ctx: commands.Context):
        db = Database()
        reacts = await db.fetchall("SELECT * FROM autoreacts WHERE guild_id = ?", (ctx.guild.id,))
        await db.close()
        
        if not reacts:
            await ctx.send(embed=EmbedBuilder.info("None", "No auto-reactions."), ephemeral=True)
            return
        
        embed = discord.Embed(title="🎯 Auto-Reactions", color=Colors.PRIMARY)
        for r in reacts[:25]:
            channel_text = f"<#{r[2]}>" if r[2] else "All channels"
            status = "✅" if r[5] else "❌"
            embed.add_field(
                name=f"#{r[0]} {status} — {channel_text}",
                value=f"**Trigger:** `{r[3]}`\n**Emoji:** {r[4]}\n**Type:** `{r[5]}`",
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)

    @autoreact.command(name="multiple", description="Add multiple emojis to one trigger")
    async def autoreact_multiple(self, ctx: commands.Context, react_id: int, *, emojis: str):
        # emojis should be comma-separated
        emoji_list = [e.strip() for e in emojis.split(",")]
        
        db = Database()
        react = await db.fetch("SELECT * FROM autoreacts WHERE id = ? AND guild_id = ?", (react_id, ctx.guild.id))
        
        if not react:
            await db.close()
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No auto-react #{react_id}."), ephemeral=True)
            return
        
        # Add additional emojis as new entries with same trigger
        for emoji in emoji_list:
            if emoji:
                await db.execute(
                    "INSERT INTO autoreacts (guild_id, channel_id, trigger_text, emoji, match_type) VALUES (?, ?, ?, ?, ?)",
                    (ctx.guild.id, react[2], react[3], emoji, react[5])
                )
        
        await db.close()
        self.loaded = False
        
        await ctx.send(embed=EmbedBuilder.success("Emojis Added", f"Added {len(emoji_list)} emojis to trigger `{react[3]}`"), ephemeral=True)

async def setup(bot):
    cog = AutoResponders(bot)
    await bot.add_cog(cog)