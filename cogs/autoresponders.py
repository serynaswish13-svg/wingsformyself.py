import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
import asyncio
import re
import time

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
        responders = await db.fetchall("SELECT * FROM autoresponders WHERE enabled = 1")
        for r in responders:
            guild_id = r[1]
            if guild_id not in self.responder_cache:
                self.responder_cache[guild_id] = []
            self.responder_cache[guild_id].append({
                "id": r[0], "channel_id": r[2], "trigger": r[3],
                "response": r[4], "match_type": r[5], "cooldown": r[6],
                "is_embed": r[7],
            })
        reacts = await db.fetchall("SELECT * FROM autoreacts WHERE enabled = 1")
        for r in reacts:
            guild_id = r[1]
            if guild_id not in self.react_cache:
                self.react_cache[guild_id] = []
            self.react_cache[guild_id].append({
                "id": r[0], "channel_id": r[2], "trigger": r[3],
                "emoji": r[4], "match_type": r[5],
            })
        await db.close()
        self.loaded = True

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        await self.load_cache()
        guild_id = message.guild.id

        # Auto‑responders
        if guild_id in self.responder_cache:
            for r in self.responder_cache[guild_id]:
                if r["channel_id"] and message.channel.id != r["channel_id"]:
                    continue
                if not self.check_match(message.content, r["trigger"], r["match_type"]):
                    continue
                cooldown_key = f"{r['id']}_{message.author.id}"
                now = time.time()
                if cooldown_key in self.cooldowns:
                    if now - self.cooldowns[cooldown_key] < r["cooldown"]:
                        continue
                self.cooldowns[cooldown_key] = now
                try:
                    response = r["response"].replace("{user}", message.author.mention)\
                                             .replace("{username}", message.author.name)\
                                             .replace("{server}", message.guild.name)
                    if r["is_embed"]:
                        embed = discord.Embed(description=response, color=Colors.PRIMARY)
                        await message.channel.send(embed=embed)
                    else:
                        await message.channel.send(response)
                except discord.Forbidden:
                    pass
                break

        # Auto‑reacts
        if guild_id in self.react_cache:
            for r in self.react_cache[guild_id]:
                if r["channel_id"] and message.channel.id != r["channel_id"]:
                    continue
                if self.check_match(message.content, r["trigger"], r["match_type"]):
                    try:
                        await message.add_reaction(r["emoji"])
                    except (discord.Forbidden, discord.NotFound):
                        pass

    def check_match(self, content, trigger, match_type):
        content_lower = content.lower()
        trigger_lower = trigger.lower()
        if match_type == "exact":
            return content_lower == trigger_lower
        if match_type == "contains":
            return trigger_lower in content_lower
        if match_type == "startswith":
            return content_lower.startswith(trigger_lower)
        if match_type == "endswith":
            return content_lower.endswith(trigger_lower)
        if match_type == "regex":
            try:
                return bool(re.search(trigger, content, re.IGNORECASE))
            except re.error:
                return False
        return False

    # ========== Group: autoresponder ==========
    @commands.hybrid_group(name="autoresponder")
    @commands.has_permissions(manage_messages=True)
    async def autoresponder(self, ctx):
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(title="Auto‑Responder Commands", color=Colors.PRIMARY)
            embed.add_field(name="add", value="`,,autoresponder add <trigger> <response>`", inline=False)
            embed.add_field(name="remove", value="`,,autoresponder remove <id>`", inline=False)
            embed.add_field(name="list", value="`,,autoresponder list`", inline=False)
            embed.add_field(name="edit", value="`,,autoresponder edit <id> <new response>`", inline=False)
            embed.add_field(name="toggle", value="`,,autoresponder toggle <id>`", inline=False)
            await ctx.send(embed=embed, ephemeral=True)

    @autoresponder.command(name="add")
    async def autoresponder_add(self, ctx, trigger: str, *, response: str = None):
        if not response:
            return await ctx.send("Usage: `,,autoresponder add <trigger> <response>`", ephemeral=True)
        db = Database()
        await db.execute(
            "INSERT INTO autoresponders (guild_id, trigger_text, response_text) VALUES (?,?,?)",
            (ctx.guild.id, trigger, response)
        )
        await db.close()
        self.loaded = False
        await ctx.send(f"Auto‑responder added: `{trigger}`", ephemeral=True)

    @autoresponder.command(name="remove")
    async def autoresponder_remove(self, ctx, responder_id: int):
        db = Database()
        await db.execute("DELETE FROM autoresponders WHERE id=? AND guild_id=?", (responder_id, ctx.guild.id))
        await db.close()
        self.loaded = False
        await ctx.send(f"Responder #{responder_id} removed.", ephemeral=True)

    @autoresponder.command(name="list")
    async def autoresponder_list(self, ctx):
        db = Database()
        rows = await db.fetchall("SELECT * FROM autoresponders WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        if not rows:
            return await ctx.send("No auto‑responders configured.", ephemeral=True)
        embed = discord.Embed(title="Auto‑Responders", color=Colors.PRIMARY)
        for r in rows:
            status = "On" if r[5] else "Off"
            embed.add_field(
                name=f"#{r[0]} [{status}] Trigger: {r[3]}",
                value=r[4][:100],
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)

    @autoresponder.command(name="edit")
    async def autoresponder_edit(self, ctx, responder_id: int, *, new_response: str):
        db = Database()
        await db.execute("UPDATE autoresponders SET response_text=? WHERE id=? AND guild_id=?", (new_response, responder_id, ctx.guild.id))
        await db.close()
        self.loaded = False
        await ctx.send(f"Responder #{responder_id} updated.", ephemeral=True)

    @autoresponder.command(name="toggle")
    async def autoresponder_toggle(self, ctx, responder_id: int):
        db = Database()
        row = await db.fetch("SELECT enabled FROM autoresponders WHERE id=? AND guild_id=?", (responder_id, ctx.guild.id))
        if not row:
            await db.close()
            return await ctx.send(f"Responder #{responder_id} not found.", ephemeral=True)
        new_state = 0 if row[0] else 1
        await db.execute("UPDATE autoresponders SET enabled=? WHERE id=?", (new_state, responder_id))
        await db.close()
        self.loaded = False
        state = "enabled" if new_state else "disabled"
        await ctx.send(f"Responder #{responder_id} {state}.", ephemeral=True)

    # ========== Group: autoreact ==========
    @commands.hybrid_group(name="autoreact")
    @commands.has_permissions(manage_messages=True)
    async def autoreact(self, ctx):
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(title="Auto‑React Commands", color=Colors.PRIMARY)
            embed.add_field(name="add", value="`,,autoreact add <emoji> <trigger>`", inline=False)
            embed.add_field(name="remove", value="`,,autoreact remove <id>`", inline=False)
            embed.add_field(name="list", value="`,,autoreact list`", inline=False)
            await ctx.send(embed=embed, ephemeral=True)

    @autoreact.command(name="add")
    async def autoreact_add(self, ctx, emoji: str, *, trigger: str):
        db = Database()
        await db.execute(
            "INSERT INTO autoreacts (guild_id, trigger_text, emoji) VALUES (?,?,?)",
            (ctx.guild.id, trigger, emoji)
        )
        await db.close()
        self.loaded = False
        await ctx.send(f"Auto‑react added: {emoji} on `{trigger}`", ephemeral=True)

    @autoreact.command(name="remove")
    async def autoreact_remove(self, ctx, react_id: int):
        db = Database()
        await db.execute("DELETE FROM autoreacts WHERE id=? AND guild_id=?", (react_id, ctx.guild.id))
        await db.close()
        self.loaded = False
        await ctx.send(f"Auto‑react #{react_id} removed.", ephemeral=True)

    @autoreact.command(name="list")
    async def autoreact_list(self, ctx):
        db = Database()
        rows = await db.fetchall("SELECT * FROM autoreacts WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        if not rows:
            return await ctx.send("No auto‑reactions configured.", ephemeral=True)
        embed = discord.Embed(title="Auto‑Reactions", color=Colors.PRIMARY)
        for r in rows:
            embed.add_field(name=f"#{r[0]} {r[4]}", value=f"Trigger: `{r[3]}`", inline=False)
        await ctx.send(embed=embed, ephemeral=True)

async def setup(bot):
    cog = AutoResponders(bot)
    await bot.add_cog(cog)