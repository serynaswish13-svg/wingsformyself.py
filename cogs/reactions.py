import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from config import Colors
import random

class Reactions(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ---------- Reaction Popularity ----------
    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload):
        if payload.member.bot:
            return
        db = Database()
        # Track reaction count per message
        row = await db.fetch("SELECT * FROM reaction_tracking WHERE message_id=? AND guild_id=?", (payload.message_id, payload.guild_id))
        if not row:
            # Get message author
            channel = self.bot.get_channel(payload.channel_id)
            if channel:
                try:
                    msg = await channel.fetch_message(payload.message_id)
                    await db.execute("INSERT INTO reaction_tracking (message_id, channel_id, guild_id, author_id, reaction_count) VALUES (?,?,?,?,1)",
                                     (payload.message_id, payload.channel_id, payload.guild_id, msg.author.id))
                except:
                    pass
        else:
            new_count = row['reaction_count'] + 1
            await db.execute("UPDATE reaction_tracking SET reaction_count=?, last_updated=? WHERE message_id=?",
                             (new_count, discord.utils.utcnow().isoformat(), payload.message_id))
        # Check threshold
        config = await db.fetch("SELECT * FROM guild_settings WHERE guild_id=? AND setting='popularity_threshold'", (payload.guild_id,))
        threshold = int(config['value']) if config else 5
        popular_role_id = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='popularity_role'", (payload.guild_id,))
        if row and row['reaction_count'] >= threshold:
            # Funny message
            funny_msgs = [
                "The people have spoken! {} is now certified cool. 😎",
                "Look at all those reactions! {} must be a wizard. 🧙",
                "Breaking news: {} just got a popularity spike! 📈"
            ]
            author = self.bot.get_user(row['author_id'])
            if author:
                channel = self.bot.get_channel(payload.channel_id)
                if channel:
                    await channel.send(random.choice(funny_msgs).format(author.mention))
            # Assign role if configured
            if popular_role_id:
                role = self.bot.get_guild(payload.guild_id).get_role(int(popular_role_id['value']))
                if role and author:
                    member = payload.member.guild.get_member(author.id)
                    if member and role not in member.roles:
                        try:
                            await member.add_roles(role)
                        except:
                            pass
        await db.close()

    @commands.hybrid_group(name="popularity")
    @commands.has_permissions(manage_guild=True)
    async def popularity(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send(embed=EmbedBuilder.info("Popularity Config",
                "`,,popularity threshold <number>` – reactions needed\n"
                "`,,popularity role <role>` – role to assign"))

    @popularity.command(name="threshold")
    async def popularity_threshold(self, ctx, count: int):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?,?,?)", (ctx.guild.id, "popularity_threshold", str(count)))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Threshold set"))

    @popularity.command(name="role")
    async def popularity_role(self, ctx, role: discord.Role):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?,?,?)", (ctx.guild.id, "popularity_role", str(role.id)))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Popularity role set"))

    # ---------- Reaction Roles ----------
    @commands.hybrid_command(name="rr")
    @commands.has_permissions(manage_roles=True)
    async def rr(self, ctx, message_id: str, emoji: str, role: discord.Role):
        try:
            message = await ctx.channel.fetch_message(int(message_id))
        except:
            return await ctx.send(embed=EmbedBuilder.error("Message not found"), ephemeral=True)
        # Save to DB
        db = Database()
        await db.execute("INSERT OR IGNORE INTO reaction_roles (message_id, channel_id, guild_id) VALUES (?,?,?)", (message.id, ctx.channel.id, ctx.guild.id))
        await db.execute("INSERT OR IGNORE INTO reaction_role_emojis (message_id, emoji, role_id) VALUES (?,?,?)", (message.id, emoji, role.id))
        await db.close()
        # Add reaction
        await message.add_reaction(emoji)
        await ctx.send(embed=EmbedBuilder.success("Reaction role set"), ephemeral=True)

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload):
        if payload.member.bot:
            return
        db = Database()
        row = await db.fetch("SELECT * FROM reaction_roles WHERE message_id=?", (payload.message_id,))
        if not row:
            return
        # Get role
        role_row = await db.fetch("SELECT role_id FROM reaction_role_emojis WHERE message_id=? AND emoji=?", (payload.message_id, str(payload.emoji)))
        await db.close()
        if role_row:
            role = payload.member.guild.get_role(role_row['role_id'])
            if role:
                try:
                    await payload.member.add_roles(role)
                except:
                    pass

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload):
        db = Database()
        row = await db.fetch("SELECT * FROM reaction_roles WHERE message_id=?", (payload.message_id,))
        if not row:
            return
        role_row = await db.fetch("SELECT role_id FROM reaction_role_emojis WHERE message_id=? AND emoji=?", (payload.message_id, str(payload.emoji)))
        await db.close()
        if role_row:
            guild = self.bot.get_guild(payload.guild_id)
            member = guild.get_member(payload.user_id)
            role = guild.get_role(role_row['role_id'])
            if member and role:
                try:
                    await member.remove_roles(role)
                except:
                    pass

async def setup(bot):
    await bot.add_cog(Reactions(bot))