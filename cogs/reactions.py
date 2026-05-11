import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
import random
import re

class Reactions(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload):
        if not payload.member or payload.member.bot:
            return
        guild = self.bot.get_guild(payload.guild_id)
        if not guild:
            return
        db = Database()

        # ========== REACTION ROLES ==========
        rr = await db.fetch("SELECT 1 FROM reaction_roles WHERE message_id=?", (payload.message_id,))
        if rr:
            row = await db.fetch(
                "SELECT role_id FROM reaction_role_emojis WHERE message_id=? AND emoji=?",
                (payload.message_id, str(payload.emoji))
            )
            if row:
                role = guild.get_role(row['role_id'])
                if role:
                    try:
                        await payload.member.add_roles(role, reason="Reaction role")
                    except:
                        pass

        # ========== POPULARITY SYSTEM ==========
        enabled = await db.fetch(
            "SELECT value FROM guild_settings WHERE guild_id=? AND setting='popularity_enabled'",
            (guild.id,)
        )
        if not enabled or enabled['value'] != '1':
            await db.close()
            return

        threshold = await db.fetch(
            "SELECT value FROM guild_settings WHERE guild_id=? AND setting='popularity_threshold'",
            (guild.id,)
        )
        limit = int(threshold['value']) if threshold else 5
        pop_role_id = await db.fetch(
            "SELECT value FROM guild_settings WHERE guild_id=? AND setting='popularity_role'",
            (guild.id,)
        )

        track = await db.fetch(
            "SELECT * FROM reaction_tracking WHERE message_id=?",
            (payload.message_id,)
        )
        
        if track:
            new = track['reaction_count'] + 1
            await db.execute(
                "UPDATE reaction_tracking SET reaction_count=?, last_updated=? WHERE message_id=?",
                (new, discord.utils.utcnow().isoformat(), payload.message_id)
            )
            if new >= limit:
                author = guild.get_member(track['author_id'])
                if author:
                    ch = guild.get_channel(payload.channel_id)
                    if ch:
                        msgs = [
                            f"🍃 {author.mention} is popular.",
                            f"{author.mention} has the people's approval.",
                            f"Looks like {author.mention} said something great."
                        ]
                        await ch.send(random.choice(msgs))
                if pop_role_id and author:
                    role = guild.get_role(int(pop_role_id['value']))
                    if role and role not in author.roles:
                        try:
                            await author.add_roles(role, reason="Popularity reward")
                        except:
                            pass
        else:
            try:
                ch = guild.get_channel(payload.channel_id)
                if ch:
                    msg = await ch.fetch_message(payload.message_id)
                    if msg.author.id != payload.member.id:
                        await db.execute(
                            "INSERT INTO reaction_tracking (message_id,channel_id,guild_id,author_id,reaction_count) VALUES (?,?,?,?,1)",
                            (payload.message_id, payload.channel_id, guild.id, msg.author.id)
                        )
            except:
                pass
        
        await db.close()

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload):
        db = Database()
        row = await db.fetch("SELECT 1 FROM reaction_roles WHERE message_id=?", (payload.message_id,))
        if row:
            rr = await db.fetch(
                "SELECT role_id FROM reaction_role_emojis WHERE message_id=? AND emoji=?",
                (payload.message_id, str(payload.emoji))
            )
            if rr:
                guild = self.bot.get_guild(payload.guild_id)
                if guild:
                    member = guild.get_member(payload.user_id)
                    role = guild.get_role(rr['role_id'])
                    if member and role:
                        try:
                            await member.remove_roles(role, reason="Reaction role removed")
                        except:
                            pass
        await db.close()

    # ========== POPULARITY COMMANDS ==========
    @commands.hybrid_group(name="pop", aliases=["popularity", "popstar"])
    @commands.has_permissions(manage_guild=True)
    async def pop(self, ctx):
        """Popularity system commands"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="🍃 Popularity System",
                description="```\n,,pop on|off\n,,pop threshold <n>\n,,pop role @role\n,,pop show\n```",
                color=0x2d8a4e
            )
            await ctx.send(embed=embed, ephemeral=True)

    @pop.command(name="on")
    async def pop_on(self, ctx):
        """Enable popularity system"""
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?,?,?)",
            (ctx.guild.id, "popularity_enabled", "1")
        )
        await db.close()
        await ctx.send("🍃 Popularity system enabled.", ephemeral=True)

    @pop.command(name="off")
    async def pop_off(self, ctx):
        """Disable popularity system"""
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?,?,?)",
            (ctx.guild.id, "popularity_enabled", "0")
        )
        await db.close()
        await ctx.send("Popularity system disabled.", ephemeral=True)

    @pop.command(name="threshold")
    async def pop_threshold(self, ctx, count: int):
        """Set reaction threshold for popularity (1-100)"""
        if count < 1 or count > 100:
            return await ctx.send("Threshold must be between 1 and 100.", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?,?,?)",
            (ctx.guild.id, "popularity_threshold", str(count))
        )
        await db.close()
        await ctx.send(f"Popularity threshold set to `{count}` reactions.", ephemeral=True)

    @pop.command(name="role")
    async def pop_role(self, ctx, role: discord.Role):
        """Set role to give when user becomes popular"""
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?,?,?)",
            (ctx.guild.id, "popularity_role", str(role.id))
        )
        await db.close()
        await ctx.send(f"Popularity role set to {role.mention}", ephemeral=True)

    @pop.command(name="show")
    async def pop_show(self, ctx):
        """Show popularity system configuration"""
        db = Database()
        enabled = await db.fetch(
            "SELECT value FROM guild_settings WHERE guild_id=? AND setting='popularity_enabled'",
            (ctx.guild.id,)
        )
        threshold = await db.fetch(
            "SELECT value FROM guild_settings WHERE guild_id=? AND setting='popularity_threshold'",
            (ctx.guild.id,)
        )
        role_id = await db.fetch(
            "SELECT value FROM guild_settings WHERE guild_id=? AND setting='popularity_role'",
            (ctx.guild.id,)
        )
        await db.close()

        is_enabled = "ON" if (enabled and enabled['value'] == '1') else "OFF"
        thresh = threshold['value'] if threshold else "5"
        
        role = ctx.guild.get_role(int(role_id['value'])) if role_id else None
        
        embed = discord.Embed(
            title="🍃 Popularity System",
            color=0x2d8a4e
        )
        embed.add_field(name="Status", value=f"```\n{is_enabled}\n```", inline=True)
        embed.add_field(name="Threshold", value=f"```\n{thresh}\n```", inline=True)
        embed.add_field(name="Reward Role", value=f"```\n{role.mention if role else 'None'}\n```", inline=True)
        await ctx.send(embed=embed, ephemeral=True)

    # ========== REACTION ROLE COMMANDS ==========
    @commands.hybrid_command(name="rr", aliases=["reactionrole", "reactrole"])
    @commands.has_permissions(manage_roles=True)
    async def rr(self, ctx, message_id: str, emoji: str, role: discord.Role):
        """Set a reaction role - ,,rr 1234567890 :emoji: @role"""
        # Validate message
        try:
            msg = await ctx.channel.fetch_message(int(message_id))
        except:
            return await ctx.send("```\nMessage not found. Make sure the message ID is correct.\n```", ephemeral=True)
        
        # Validate role hierarchy
        if role.position >= ctx.guild.me.top_role.position:
            return await ctx.send(f"```\nMy role is not high enough to assign {role.name}.\n```", ephemeral=True)
        
        db = Database()
        
        # Save reaction role
        await db.execute(
            "INSERT OR IGNORE INTO reaction_roles (message_id, channel_id, guild_id) VALUES (?,?,?)",
            (msg.id, ctx.channel.id, ctx.guild.id)
        )
        await db.execute(
            "INSERT OR IGNORE INTO reaction_role_emojis (message_id, emoji, role_id) VALUES (?,?,?)",
            (msg.id, emoji, role.id)
        )
        await db.close()
        
        # Add reaction to message
        try:
            await msg.add_reaction(emoji)
        except:
            pass
        
        await ctx.send(f"🍃 Reaction role set: {emoji} → {role.mention}", ephemeral=True)

    @commands.hybrid_command(name="reactionrolelist", aliases=["reactionroles", "rrlist"])
    @commands.has_permissions(manage_roles=True)
    async def rr_list(self, ctx):
        """List all reaction roles in this server"""
        db = Database()
        rows = await db.fetchall(
            "SELECT r.message_id, r.channel_id, e.emoji, e.role_id "
            "FROM reaction_roles r "
            "JOIN reaction_role_emojis e ON r.message_id = e.message_id "
            "WHERE r.guild_id = ?",
            (ctx.guild.id,)
        )
        await db.close()
        
        if not rows:
            return await ctx.send("```\nNo reaction roles configured.\n```", ephemeral=True)
        
        embed = discord.Embed(
            title="🍃 Reaction Roles",
            color=0x2d8a4e
        )
        
        for row in rows:
            channel = ctx.guild.get_channel(row['channel_id'])
            role = ctx.guild.get_role(row['role_id'])
            if channel and role:
                embed.add_field(
                    name=f"Message: {row['message_id']}",
                    value=f"Channel: {channel.mention}\nEmoji: {row['emoji']} → {role.mention}",
                    inline=False
                )
        
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="rrremove", aliases=["reactionroleremove", "rrrm"])
    @commands.has_permissions(manage_roles=True)
    async def rr_remove(self, ctx, message_id: int, emoji: str):
        """Remove a reaction role"""
        db = Database()
        
        # Check if exists
        exists = await db.fetch(
            "SELECT 1 FROM reaction_role_emojis WHERE message_id=? AND emoji=?",
            (message_id, emoji)
        )
        
        if not exists:
            await db.close()
            return await ctx.send(f"```\nNo reaction role found for message {message_id} with emoji {emoji}.\n```", ephemeral=True)
        
        await db.execute(
            "DELETE FROM reaction_role_emojis WHERE message_id=? AND emoji=?",
            (message_id, emoji)
        )
        
        # Check if message has any reaction roles left
        remaining = await db.fetch(
            "SELECT 1 FROM reaction_role_emojis WHERE message_id=?",
            (message_id,)
        )
        
        if not remaining:
            await db.execute(
                "DELETE FROM reaction_roles WHERE message_id=?",
                (message_id,)
            )
        
        await db.close()
        await ctx.send(f"🍃 Removed reaction role: {emoji}", ephemeral=True)

    @commands.hybrid_command(name="rrclear", aliases=["reactionroleclear", "rrcl"])
    @commands.has_permissions(administrator=True)
    async def rr_clear(self, ctx, message_id: int):
        """Remove all reaction roles from a message"""
        db = Database()
        
        await db.execute(
            "DELETE FROM reaction_role_emojis WHERE message_id=?",
            (message_id,)
        )
        await db.execute(
            "DELETE FROM reaction_roles WHERE message_id=?",
            (message_id,)
        )
        await db.close()
        
        await ctx.send(f"🍃 Cleared all reaction roles from message {message_id}.", ephemeral=True)

    # ========== STATS COMMANDS ==========
    @commands.hybrid_command(name="popstats", aliases=["popularitystats"])
    @commands.has_permissions(manage_messages=True)
    async def pop_stats(self, ctx):
        """Show popularity statistics"""
        db = Database()
        rows = await db.fetchall(
            "SELECT author_id, reaction_count FROM reaction_tracking WHERE guild_id=? ORDER BY reaction_count DESC LIMIT 10",
            (ctx.guild.id,)
        )
        await db.close()
        
        if not rows:
            return await ctx.send("```\nNo popularity data yet.\n```", ephemeral=True)
        
        embed = discord.Embed(
            title="🍃 Popularity Leaderboard",
            color=0x2d8a4e
        )
        
        for i, row in enumerate(rows, 1):
            user = ctx.guild.get_member(row['author_id'])
            name = user.display_name if user else f"User {row['author_id']}"
            medal = ["🥇", "🥈", "🥉"][i-1] if i <= 3 else f"{i}."
            embed.add_field(
                name=f"{medal} {name}",
                value=f"```\n{row['reaction_count']} reactions\n```",
                inline=False
            )
        
        await ctx.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Reactions(bot))