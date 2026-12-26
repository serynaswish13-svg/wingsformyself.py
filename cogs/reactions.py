"""Reaction roles (with pick-one menus) and popularity with a hall of fame."""
import re
from typing import Optional

import discord
from discord.ext import commands

from cogs.moderation import DANGEROUS, bot_can_give
from config import Colors


def safe_role(role: Optional[discord.Role]) -> bool:
    """A role anyone may give themselves: assignable and without staff powers."""
    return bot_can_give(role) and not any(getattr(role.permissions, p) for p in DANGEROUS)


def message_id_from(text: str) -> Optional[int]:
    """Accepts a message ID or a message link."""
    match = re.search(r"(\d{15,21})/?$", (text or "").strip())
    return int(match[1]) if match else None


class Reactions(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def setting(self, guild_id: int, name: str, default: str = "") -> str:
        row = await self.bot.db.fetchone(
            "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = ?", (guild_id, f"popularity_{name}"))
        return row["value"] if row else default

    async def save_setting(self, guild_id: int, name: str, value):
        await self.bot.db.execute(
            "INSERT INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, setting) DO UPDATE SET value = excluded.value",
            (guild_id, f"popularity_{name}", str(value)))

    async def mapping(self, message_id: int) -> list:
        return await self.bot.db.fetchall(
            "SELECT e.emoji, e.role_id, r.pick_one, r.channel_id FROM reaction_role_emojis e "
            "JOIN reaction_roles r ON r.message_id = e.message_id WHERE e.message_id = ?", (message_id,))

    # ========== LISTENERS ==========
    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        member = payload.member
        if not payload.guild_id or not member or member.bot:
            return
        rows = await self.mapping(payload.message_id)
        if rows:
            await self.give_role(payload, member, rows)
        else:
            await self.count_popularity(payload, member)

    async def give_role(self, payload, member: discord.Member, rows: list):
        emoji = str(payload.emoji)
        chosen = next((r for r in rows if r["emoji"] == emoji), None)
        role = member.guild.get_role(chosen["role_id"]) if chosen else None
        if not safe_role(role):
            return
        try:
            await member.add_roles(role, reason="Reaction role")
            if not chosen["pick_one"]:
                return
            others = [r for r in rows if r["emoji"] != emoji]
            old = [member.guild.get_role(r["role_id"]) for r in others]
            old = [r for r in old if r and r != role and r in member.roles and bot_can_give(r)]
            if old:
                await member.remove_roles(*old, reason="Reaction role: pick one")
            # Take their other reactions off so the message shows their real choice
            message = self.bot.get_channel(payload.channel_id).get_partial_message(payload.message_id)
            for r in others:
                if member.guild.get_role(r["role_id"]) in old:
                    await message.remove_reaction(r["emoji"], member)
        except discord.HTTPException as e:
            print(f"Reaction role failed for {member.id}: {e}")

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent):
        rows = await self.mapping(payload.message_id)
        chosen = next((r for r in rows if r["emoji"] == str(payload.emoji)), None)
        guild = self.bot.get_guild(payload.guild_id) if chosen else None
        member = guild.get_member(payload.user_id) if guild else None
        if not member or member.bot:
            return
        role = guild.get_role(chosen["role_id"])
        if safe_role(role) and role in member.roles:
            try:
                await member.remove_roles(role, reason="Reaction role removed")
            except discord.HTTPException as e:
                print(f"Reaction role failed for {member.id}: {e}")

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        await self.forget(payload.message_id)

    async def forget(self, message_id: int):
        await self.bot.db.execute("DELETE FROM reaction_role_emojis WHERE message_id = ?", (message_id,))
        await self.bot.db.execute("DELETE FROM reaction_roles WHERE message_id = ?", (message_id,))

    # ========== POPULARITY ==========
    async def count_popularity(self, payload, member: discord.Member):
        """Each person counts once per message, and authors can't count for themselves."""
        guild = member.guild
        if await self.setting(guild.id, "enabled") != "1":
            return
        channel = guild.get_channel_or_thread(payload.channel_id)
        if not channel:
            return
        track = await self.bot.db.fetchone(
            "SELECT author_id, announced FROM reaction_tracking WHERE message_id = ?", (payload.message_id,))
        message = None
        if not track:
            try:
                message = await channel.fetch_message(payload.message_id)
            except discord.HTTPException:
                return
            if message.author.bot:
                return
            await self.bot.db.execute(
                "INSERT OR IGNORE INTO reaction_tracking (message_id, channel_id, guild_id, author_id) "
                "VALUES (?, ?, ?, ?)", (payload.message_id, channel.id, guild.id, message.author.id))
            track = {"author_id": message.author.id, "announced": 0}
        if member.id == track["author_id"]:
            return
        added = await self.bot.db.execute(
            "INSERT OR IGNORE INTO reaction_voters (message_id, user_id, guild_id) VALUES (?, ?, ?)",
            (payload.message_id, member.id, guild.id))
        if not added.rowcount:
            return
        await self.bot.db.execute(
            "UPDATE reaction_tracking SET reaction_count = reaction_count + 1 WHERE message_id = ?",
            (payload.message_id,))
        count = await self.bot.db.fetchval(
            "SELECT COUNT(*) FROM reaction_voters WHERE message_id = ?", (payload.message_id,))
        if count < int(await self.setting(guild.id, "threshold", "5")):
            return
        # Only one event gets to flip this, so each message is celebrated once
        claimed = await self.bot.db.execute(
            "UPDATE reaction_tracking SET announced = 1 WHERE message_id = ? AND announced = 0",
            (payload.message_id,))
        if claimed.rowcount:
            await self.celebrate(guild, channel, message, payload.message_id, track["author_id"], count)

    async def celebrate(self, guild, channel, message, message_id: int, author_id: int, count: int):
        author = guild.get_member(author_id)
        if not author:
            return
        try:
            message = message or await channel.fetch_message(message_id)
            await message.reply(f"⭐ {author.mention} just became popular!", mention_author=False)
            hall = guild.get_channel(int(await self.setting(guild.id, "hall", "0")))
            # Never copy a private channel's message somewhere everyone can read
            if hall and channel.permissions_for(guild.default_role).view_channel:
                embed = discord.Embed(description=message.content[:4000], color=Colors.WARNING,
                                      timestamp=message.created_at)
                embed.set_author(name=author.display_name, icon_url=author.display_avatar.url)
                embed.add_field(name="Original", value=f"[Jump]({message.jump_url}) · {count} fans")
                image = next((a for a in message.attachments if (a.content_type or "").startswith("image/")), None)
                if image:
                    embed.set_image(url=image.url)
                await hall.send(embed=embed)
            role = guild.get_role(int(await self.setting(guild.id, "role", "0")))
            if safe_role(role) and role not in author.roles:
                await author.add_roles(role, reason="Popularity reward")
        except discord.HTTPException as e:
            print(f"Popularity reward failed: {e}")

    # ========== REACTION ROLE COMMANDS ==========
    @commands.hybrid_group(name="rr", aliases=["reactionrole", "reactrole"], fallback="add",
                           invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def rr(self, ctx, message: str = None, emoji: str = None, role: discord.Role = None):
        """Add a reaction role: rr <message link> <emoji> @role"""
        if not (message and emoji and role):
            return await ctx.send(f"Use `{ctx.clean_prefix}rr <message link> <emoji> @role`.", ephemeral=True)
        if not safe_role(role) or (ctx.author != ctx.guild.owner and role >= ctx.author.top_role):
            return await ctx.send("❌ The role must be below yours and mine, with no staff permissions.",
                                  ephemeral=True)
        message_id = message_id_from(message)
        link = re.search(r"channels/\d+/(\d+)/", message)
        channel = ctx.guild.get_channel_or_thread(int(link[1])) if link else ctx.channel
        if not message_id or not channel or not channel.permissions_for(ctx.author).view_channel:
            return await ctx.send("❌ Message not found. Paste its link.", ephemeral=True)
        try:
            target = await channel.fetch_message(message_id)
            await target.add_reaction(emoji)
        except discord.HTTPException:
            return await ctx.send("❌ I couldn't find that message or use that emoji.", ephemeral=True)
        await self.bot.db.execute(
            "INSERT OR IGNORE INTO reaction_roles (message_id, channel_id, guild_id) VALUES (?, ?, ?)",
            (target.id, channel.id, ctx.guild.id))
        await self.bot.db.execute(
            "INSERT INTO reaction_role_emojis (message_id, emoji, role_id) VALUES (?, ?, ?) "
            "ON CONFLICT(message_id, emoji) DO UPDATE SET role_id = excluded.role_id",
            (target.id, emoji, role.id))
        await ctx.send(f"✅ {emoji} → {role.mention}", ephemeral=True,
                       allowed_mentions=discord.AllowedMentions.none())

    async def owned(self, ctx, message: str) -> Optional[int]:
        """The message ID, only if this server has reaction roles on it."""
        message_id = message_id_from(message)
        if message_id and await self.bot.db.fetchone(
                "SELECT 1 FROM reaction_roles WHERE message_id = ? AND guild_id = ?", (message_id, ctx.guild.id)):
            return message_id
        await ctx.send("❌ That message has no reaction roles here.", ephemeral=True)
        return None

    @rr.command(name="list")
    async def rr_list(self, ctx):
        """All reaction roles in this server."""
        rows = await self.bot.db.fetchall(
            "SELECT r.message_id, r.channel_id, r.pick_one, e.emoji, e.role_id FROM reaction_roles r "
            "JOIN reaction_role_emojis e ON r.message_id = e.message_id WHERE r.guild_id = ? "
            "ORDER BY r.message_id", (ctx.guild.id,))
        groups = {}
        for row in rows:
            link = f"https://discord.com/channels/{ctx.guild.id}/{row['channel_id']}/{row['message_id']}"
            title = f"{link}{' (pick one)' if row['pick_one'] else ''}"
            groups.setdefault(title, []).append(f"{row['emoji']} <@&{row['role_id']}>")
        text = "\n".join(f"{title}\n{' · '.join(items)}" for title, items in groups.items())
        embed = discord.Embed(title="📋 Reaction roles", description=text[:4000] or "None yet.",
                              color=Colors.PRIMARY)
        await ctx.send(embed=embed, ephemeral=True)

    @rr.command(name="pickone")
    async def rr_pickone(self, ctx, message: str, enabled: bool = True):
        """Members can hold only one role from this message."""
        message_id = await self.owned(ctx, message)
        if message_id:
            await self.bot.db.execute(
                "UPDATE reaction_roles SET pick_one = ? WHERE message_id = ?", (int(enabled), message_id))
            await ctx.send(f"✅ Pick-one is **{'on' if enabled else 'off'}**.", ephemeral=True)

    @rr.command(name="remove")
    async def rr_remove(self, ctx, message: str, emoji: str):
        """Remove one emoji's role."""
        message_id = await self.owned(ctx, message)
        if not message_id:
            return
        done = await self.bot.db.execute(
            "DELETE FROM reaction_role_emojis WHERE message_id = ? AND emoji = ?", (message_id, emoji))
        if not await self.mapping(message_id):
            await self.forget(message_id)
        await ctx.send("✅ Removed." if done.rowcount else "❌ That emoji isn't set on it.", ephemeral=True)

    @rr.command(name="clear")
    async def rr_clear(self, ctx, message: str):
        """Remove every reaction role from a message."""
        message_id = await self.owned(ctx, message)
        if message_id:
            await self.forget(message_id)
            await ctx.send("✅ Cleared.", ephemeral=True)

    # ========== POPULARITY COMMANDS ==========
    @commands.hybrid_group(name="pop", aliases=["popularity"], fallback="show", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def pop(self, ctx):
        """Popularity settings."""
        gid = ctx.guild.id
        role, hall = await self.setting(gid, "role", "0"), await self.setting(gid, "hall", "0")
        await ctx.send(
            f"⭐ **Popularity:** {'on' if await self.setting(gid, 'enabled') == '1' else 'off'}\n"
            f"**Fans needed:** {await self.setting(gid, 'threshold', '5')}\n"
            f"**Reward role:** {f'<@&{role}>' if role != '0' else 'none'}\n"
            f"**Hall of fame:** {f'<#{hall}>' if hall != '0' else 'none'}",
            ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @pop.command(name="toggle")
    async def pop_toggle(self, ctx):
        """Turn popularity on or off."""
        state = "0" if await self.setting(ctx.guild.id, "enabled") == "1" else "1"
        await self.save_setting(ctx.guild.id, "enabled", state)
        await ctx.send(f"✅ Popularity is **{'on' if state == '1' else 'off'}**.", ephemeral=True)

    @pop.command(name="threshold")
    async def pop_threshold(self, ctx, people: commands.Range[int, 1, 100]):
        """How many different people must react."""
        await self.save_setting(ctx.guild.id, "threshold", people)
        await ctx.send(f"✅ Fans needed: **{people}**.", ephemeral=True)

    @pop.command(name="role")
    async def pop_role(self, ctx, role: discord.Role = None):
        """Role for popular members. Leave empty to remove."""
        if role and (not safe_role(role) or (ctx.author != ctx.guild.owner and role >= ctx.author.top_role)):
            return await ctx.send("❌ The role must be below yours and mine, with no staff permissions.",
                                  ephemeral=True)
        await self.save_setting(ctx.guild.id, "role", role.id if role else 0)
        await ctx.send("✅ Reward role updated.", ephemeral=True)

    @pop.command(name="hall")
    async def pop_hall(self, ctx, channel: discord.TextChannel = None):
        """Channel that collects popular messages. Leave empty to remove."""
        await self.save_setting(ctx.guild.id, "hall", channel.id if channel else 0)
        await ctx.send(f"✅ Hall of fame: {channel.mention if channel else 'off'}.", ephemeral=True)

    @pop.command(name="top")
    async def pop_top(self, ctx):
        """Members with the most fans."""
        rows = await self.bot.db.fetchall(
            "SELECT author_id, SUM(reaction_count) AS n FROM reaction_tracking WHERE guild_id = ? "
            "GROUP BY author_id HAVING n > 0 ORDER BY n DESC LIMIT 10", (ctx.guild.id,))
        text = "\n".join(f"`{i}.` <@{r['author_id']}> · {r['n']:,} fans" for i, r in enumerate(rows, 1))
        await ctx.send(embed=discord.Embed(title="⭐ Most popular", description=text or "Nothing yet.",
                                           color=Colors.PRIMARY))


async def setup(bot: commands.Bot):
    await bot.add_cog(Reactions(bot))
