import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
import random

class Reactions(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ---------- Single reaction listener handles both systems ----------
    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload):
        if not payload.member or payload.member.bot:
            return
        guild = self.bot.get_guild(payload.guild_id)
        if not guild:
            return

        db = Database()

        # --- Reaction Roles ---
        rr = await db.fetch("SELECT 1 FROM reaction_roles WHERE message_id=?", (payload.message_id,))
        if rr:
            row = await db.fetch("SELECT role_id FROM reaction_role_emojis WHERE message_id=? AND emoji=?", (payload.message_id, str(payload.emoji)))
            if row:
                role = guild.get_role(row['role_id'])
                if role:
                    try:
                        await payload.member.add_roles(role)
                    except discord.Forbidden:
                        pass

        # --- Popularity ---
        threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='popularity_threshold'", (guild.id,))
        limit = int(threshold['value']) if threshold else 5
        popular_role_id = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='popularity_role'", (guild.id,))

        track = await db.fetch("SELECT * FROM reaction_tracking WHERE message_id=?", (payload.message_id,))
        if track:
            new_count = track['reaction_count'] + 1
            await db.execute("UPDATE reaction_tracking SET reaction_count=?, last_updated=? WHERE message_id=?", (new_count, discord.utils.utcnow().isoformat(), payload.message_id))
            if new_count >= limit:
                author = guild.get_member(track['author_id'])
                if author:
                    channel = guild.get_channel(payload.channel_id)
                    if channel:
                        msgs = [
                            f"{author.mention} is now officially popular.",
                            f"{author.mention} has gathered the people's approval.",
                            f"Looks like {author.mention} said something everyone agrees with."
                        ]
                        await channel.send(random.choice(msgs))
                if popular_role_id and author:
                    role = guild.get_role(int(popular_role_id['value']))
                    if role and role not in author.roles:
                        try:
                            await author.add_roles(role)
                        except discord.Forbidden:
                            pass
        else:
            try:
                channel = guild.get_channel(payload.channel_id)
                if channel:
                    msg = await channel.fetch_message(payload.message_id)
                    if msg.author.id != payload.member.id:
                        await db.execute("INSERT INTO reaction_tracking (message_id,channel_id,guild_id,author_id,reaction_count) VALUES (?,?,?,?,1)", (payload.message_id, payload.channel_id, guild.id, msg.author.id))
            except:
                pass

        await db.close()

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload):
        db = Database()
        row = await db.fetch("SELECT 1 FROM reaction_roles WHERE message_id=?", (payload.message_id,))
        if row:
            role_row = await db.fetch("SELECT role_id FROM reaction_role_emojis WHERE message_id=? AND emoji=?", (payload.message_id, str(payload.emoji)))
            if role_row:
                guild = self.bot.get_guild(payload.guild_id)
                member = guild.get_member(payload.user_id) if guild else None
                role = guild.get_role(role_row['role_id']) if guild else None
                if member and role:
                    try:
                        await member.remove_roles(role)
                    except discord.Forbidden:
                        pass
        await db.close()

    # ---------- Popularity config ----------
    @commands.hybrid_group(name="popularity")
    @commands.has_permissions(manage_guild=True)
    async def popularity(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("Usage: `,,popularity threshold <number>` or `,,popularity role <role>`", ephemeral=True)

    @popularity.command(name="threshold")
    async def popularity_threshold(self, ctx, count: int):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "popularity_threshold", str(count)))
        await db.close()
        await ctx.send(f"Popularity threshold set to {count}.", ephemeral=True)

    @popularity.command(name="role")
    async def popularity_role(self, ctx, role: discord.Role):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, "popularity_role", str(role.id)))
        await db.close()
        await ctx.send(f"Popularity role set to {role.mention}.", ephemeral=True)

    # ---------- Reaction roles ----------
    @commands.hybrid_command(name="rr")
    @commands.has_permissions(manage_roles=True)
    async def rr(self, ctx, message_id: str, emoji: str, role: discord.Role):
        try:
            message = await ctx.channel.fetch_message(int(message_id))
        except:
            return await ctx.send("Message not found.", ephemeral=True)
        db = Database()
        await db.execute("INSERT OR IGNORE INTO reaction_roles (message_id,channel_id,guild_id) VALUES (?,?,?)", (message.id, ctx.channel.id, ctx.guild.id))
        await db.execute("INSERT OR IGNORE INTO reaction_role_emojis (message_id,emoji,role_id) VALUES (?,?,?)", (message.id, emoji, role.id))
        await db.close()
        try:
            await message.add_reaction(emoji)
        except:
            pass
        await ctx.send("Reaction role set.", ephemeral=True)

async def setup(bot):
    await bot.add_cog(Reactions(bot))