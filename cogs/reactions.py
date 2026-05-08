import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
import random

class Reactions(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload):
        if not payload.member or payload.member.bot: return
        guild = self.bot.get_guild(payload.guild_id)
        if not guild: return
        db = Database()

        # Reaction roles
        rr = await db.fetch("SELECT 1 FROM reaction_roles WHERE message_id=?", (payload.message_id,))
        if rr:
            row = await db.fetch("SELECT role_id FROM reaction_role_emojis WHERE message_id=? AND emoji=?", (payload.message_id, str(payload.emoji)))
            if row:
                role = guild.get_role(row['role_id'])
                if role:
                    try: await payload.member.add_roles(role)
                    except: pass

        # Popularity (only if enabled)
        enabled = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='popularity_enabled'", (guild.id,))
        if not enabled or enabled['value'] != '1':
            await db.close(); return

        threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='popularity_threshold'", (guild.id,))
        limit = int(threshold['value']) if threshold else 5
        pop_role_id = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='popularity_role'", (guild.id,))

        track = await db.fetch("SELECT * FROM reaction_tracking WHERE message_id=?", (payload.message_id,))
        if track:
            new = track['reaction_count'] + 1
            await db.execute("UPDATE reaction_tracking SET reaction_count=?, last_updated=? WHERE message_id=?", (new, discord.utils.utcnow().isoformat(), payload.message_id))
            if new >= limit:
                author = guild.get_member(track['author_id'])
                if author:
                    ch = guild.get_channel(payload.channel_id)
                    if ch:
                        msgs = [f"🍃 {author.mention} is popular!", f"{author.mention} has the people's approval.", f"Looks like {author.mention} said something great."]
                        await ch.send(random.choice(msgs))
                if pop_role_id and author:
                    role = guild.get_role(int(pop_role_id['value']))
                    if role and role not in author.roles:
                        try: await author.add_roles(role)
                        except: pass
        else:
            try:
                ch = guild.get_channel(payload.channel_id)
                if ch:
                    msg = await ch.fetch_message(payload.message_id)
                    if msg.author.id != payload.member.id:
                        await db.execute("INSERT INTO reaction_tracking (message_id,channel_id,guild_id,author_id,reaction_count) VALUES (?,?,?,?,1)", (payload.message_id, payload.channel_id, guild.id, msg.author.id))
            except: pass
        await db.close()

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload):
        db = Database()
        row = await db.fetch("SELECT 1 FROM reaction_roles WHERE message_id=?", (payload.message_id,))
        if row:
            rr = await db.fetch("SELECT role_id FROM reaction_role_emojis WHERE message_id=? AND emoji=?", (payload.message_id, str(payload.emoji)))
            if rr:
                guild = self.bot.get_guild(payload.guild_id)
                member = guild.get_member(payload.user_id) if guild else None
                role = guild.get_role(rr['role_id']) if guild else None
                if member and role:
                    try: await member.remove_roles(role)
                    except: pass
        await db.close()

    @commands.hybrid_group(name="pop", aliases=["popularity"])
    @commands.has_permissions(manage_guild=True)
    async def pop(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("🍃 `,,pop on|off` | `,,pop threshold <n>` | `,,pop role @role`", ephemeral=True)

    @pop.command(name="on")
    async def pop_on(self, ctx):
        db = Database(); await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "popularity_enabled", "1")); await db.close()
        await ctx.send("🍃 Popularity on.", ephemeral=True)

    @pop.command(name="off")
    async def pop_off(self, ctx):
        db = Database(); await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "popularity_enabled", "0")); await db.close()
        await ctx.send("Popularity off.", ephemeral=True)

    @pop.command(name="threshold")
    async def pop_threshold(self, ctx, count: int):
        db = Database(); await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "popularity_threshold", str(count))); await db.close()
        await ctx.send(f"Threshold: {count}", ephemeral=True)

    @pop.command(name="role")
    async def pop_role(self, ctx, role: discord.Role):
        db = Database(); await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "popularity_role", str(role.id))); await db.close()
        await ctx.send(f"Role: {role.mention}", ephemeral=True)

    @commands.hybrid_command(name="rr")
    @commands.has_permissions(manage_roles=True)
    async def rr(self, ctx, message_id: str, emoji: str, role: discord.Role):
        try: msg = await ctx.channel.fetch_message(int(message_id))
        except: return await ctx.send("Message not found.", ephemeral=True)
        db = Database()
        await db.execute("INSERT OR IGNORE INTO reaction_roles (message_id,channel_id,guild_id) VALUES (?,?,?)", (msg.id, ctx.channel.id, ctx.guild.id))
        await db.execute("INSERT OR IGNORE INTO reaction_role_emojis (message_id,emoji,role_id) VALUES (?,?,?)", (msg.id, emoji, role.id))
        await db.close()
        try: await msg.add_reaction(emoji)
        except: pass
        await ctx.send("🍃 Reaction role set.", ephemeral=True)

async def setup(bot):
    await bot.add_cog(Reactions(bot))