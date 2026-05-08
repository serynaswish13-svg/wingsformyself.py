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
        if self.loaded: return
        db = Database()
        responders = await db.fetchall("SELECT * FROM autoresponders WHERE enabled=1")
        for r in responders:
            gid = r[1]
            if gid not in self.responder_cache: self.responder_cache[gid] = []
            self.responder_cache[gid].append({"id":r[0],"channel_id":r[2],"trigger":r[3],"response":r[4],"match_type":r[5],"cooldown":r[6],"is_embed":r[7]})
        reacts = await db.fetchall("SELECT * FROM autoreacts WHERE enabled=1")
        for r in reacts:
            gid = r[1]
            if gid not in self.react_cache: self.react_cache[gid] = []
            self.react_cache[gid].append({"id":r[0],"channel_id":r[2],"trigger":r[3],"emoji":r[4],"match_type":r[5]})
        await db.close()
        self.loaded = True

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild: return
        await self.load_cache()
        gid = message.guild.id

        if gid in self.responder_cache:
            for r in self.responder_cache[gid]:
                if r["channel_id"] and message.channel.id != r["channel_id"]: continue
                if not self.check_match(message.content, r["trigger"], r["match_type"]): continue
                key = f"{r['id']}_{message.author.id}"
                now = time.time()
                if key in self.cooldowns and now - self.cooldowns[key] < r["cooldown"]: continue
                self.cooldowns[key] = now
                try:
                    text = r["response"].replace("{user}",message.author.mention).replace("{username}",message.author.name).replace("{server}",message.guild.name)
                    if r["is_embed"]:
                        await message.channel.send(embed=discord.Embed(description=text,color=Colors.PRIMARY))
                    else:
                        await message.channel.send(text)
                except discord.Forbidden: pass
                break

        if gid in self.react_cache:
            for r in self.react_cache[gid]:
                if r["channel_id"] and message.channel.id != r["channel_id"]: continue
                if self.check_match(message.content, r["trigger"], r["match_type"]):
                    try: await message.add_reaction(r["emoji"])
                    except: pass

    def check_match(self, content, trigger, match_type):
        cl = content.lower(); tl = trigger.lower()
        if match_type=="exact": return cl==tl
        if match_type=="contains": return tl in cl
        if match_type=="startswith": return cl.startswith(tl)
        if match_type=="endswith": return cl.endswith(tl)
        if match_type=="regex":
            try: return bool(re.search(trigger, content, re.IGNORECASE))
            except: return False
        return False

    # ========== ar (auto responder) ==========
    @commands.hybrid_group(name="arx", aliases=["autoresponder"])
    @commands.has_permissions(manage_messages=True)
    async def ar(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("🍃 `,,ar add <trigger> <response>` | `,,ar remove <id>` | `,,ar list` | `,,ar edit <id> <new>` | `,,ar toggle <id>`", ephemeral=True)

    @ar.command(name="add")
    async def ar_add(self, ctx, trigger: str, *, response: str):
        db = Database()
        await db.execute("INSERT INTO autoresponders (guild_id,trigger_text,response_text) VALUES (?,?,?)", (ctx.guild.id, trigger, response))
        await db.close()
        self.loaded = False
        await ctx.send(f"🍃 Responder added: `{trigger}`", ephemeral=True)

    @ar.command(name="remove")
    async def ar_remove(self, ctx, rid: int):
        db = Database()
        await db.execute("DELETE FROM autoresponders WHERE id=? AND guild_id=?", (rid, ctx.guild.id))
        await db.close()
        self.loaded = False
        await ctx.send(f"Responder #{rid} removed.", ephemeral=True)

    @ar.command(name="list")
    async def ar_list(self, ctx):
        db = Database()
        rows = await db.fetchall("SELECT * FROM autoresponders WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        if not rows: return await ctx.send("No responders set.", ephemeral=True)
        embed = discord.Embed(title="🍃 Responders", color=Colors.PRIMARY)
        for r in rows:
            embed.add_field(name=f"#{r[0]} [{'On' if r[5] else 'Off'}] `{r[3]}`", value=r[4][:100], inline=False)
        await ctx.send(embed=embed, ephemeral=True)

    @ar.command(name="edit")
    async def ar_edit(self, ctx, rid: int, *, new_text: str):
        db = Database()
        await db.execute("UPDATE autoresponders SET response_text=? WHERE id=? AND guild_id=?", (new_text, rid, ctx.guild.id))
        await db.close()
        self.loaded = False
        await ctx.send(f"Responder #{rid} updated.", ephemeral=True)

    @ar.command(name="toggle")
    async def ar_toggle(self, ctx, rid: int):
        db = Database()
        row = await db.fetch("SELECT enabled FROM autoresponders WHERE id=? AND guild_id=?", (rid, ctx.guild.id))
        if not row: await db.close(); return await ctx.send(f"#{rid} not found.", ephemeral=True)
        new = 0 if row[0] else 1
        await db.execute("UPDATE autoresponders SET enabled=? WHERE id=?", (new, rid))
        await db.close()
        self.loaded = False
        await ctx.send(f"#{rid} {'on' if new else 'off'}.", ephemeral=True)

    # ========== areact (auto react) ==========
    @commands.hybrid_group(name="areact", aliases=["autoreact"])
    @commands.has_permissions(manage_messages=True)
    async def areact(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("🍃 `,,areact add <emoji> <trigger>` | `,,areact remove <id>` | `,,areact list`", ephemeral=True)

    @areact.command(name="add")
    async def areact_add(self, ctx, emoji: str, *, trigger: str):
        db = Database()
        await db.execute("INSERT INTO autoreacts (guild_id,trigger_text,emoji) VALUES (?,?,?)", (ctx.guild.id, trigger, emoji))
        await db.close()
        self.loaded = False
        await ctx.send(f"🍃 React added: {emoji} on `{trigger}`", ephemeral=True)

    @areact.command(name="remove")
    async def areact_remove(self, ctx, rid: int):
        db = Database()
        await db.execute("DELETE FROM autoreacts WHERE id=? AND guild_id=?", (rid, ctx.guild.id))
        await db.close()
        self.loaded = False
        await ctx.send(f"React #{rid} removed.", ephemeral=True)

    @areact.command(name="list")
    async def areact_list(self, ctx):
        db = Database()
        rows = await db.fetchall("SELECT * FROM autoreacts WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        if not rows: return await ctx.send("No reacts set.", ephemeral=True)
        embed = discord.Embed(title="🍃 Reacts", color=Colors.PRIMARY)
        for r in rows: embed.add_field(name=f"#{r[0]} {r[4]}", value=f"Trigger: `{r[3]}`", inline=False)
        await ctx.send(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(AutoResponders(bot))