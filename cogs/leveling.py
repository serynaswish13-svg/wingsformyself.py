"""XP and levels: rank cards with a rival to chase, comeback bonuses, XP events and role rewards."""
import math
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord.ext import commands

from cogs.moderation import DANGEROUS, Duration, bot_can_give
from config import Colors

COMEBACK_DAYS = 3
COMEBACK_MULTIPLIER = 5
DEFAULT_MESSAGE = "{user.mention} reached level {level}!"
# level_config column -> value used when it has never been set
DEFAULTS = {"xp_per_message": 15, "xp_cooldown": 60, "level_up_channel": None,
            "level_up_message": DEFAULT_MESSAGE, "enabled": 1, "dm_on_level": 0}


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def xp_needed(level: int) -> int:
    return 5 * level ** 2 + 50 * level + 100


def total_xp(level: int, xp: int) -> int:
    return sum(xp_needed(n) for n in range(1, level)) + xp


class Leveling(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ========== STORAGE ==========
    async def config(self, guild_id: int) -> Optional[dict]:
        """None until the server has set leveling up."""
        row = await self.bot.db.fetchone("SELECT * FROM level_config WHERE guild_id = ?", (guild_id,))
        if not row:
            return None
        return {key: row[key] if row.get(key) is not None else default for key, default in DEFAULTS.items()}

    async def save(self, guild_id: int, column: str, value):
        if column not in DEFAULTS:
            raise ValueError(column)
        await self.bot.db.execute(
            f"INSERT INTO level_config (guild_id, {column}) VALUES (?, ?) "
            f"ON CONFLICT(guild_id) DO UPDATE SET {column} = excluded.{column}", (guild_id, value))

    async def setting(self, guild_id: int, name: str) -> str:
        row = await self.bot.db.fetchone(
            "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = ?", (guild_id, name))
        return row["value"] if row else ""

    async def save_setting(self, guild_id: int, name: str, value: str):
        await self.bot.db.execute(
            "INSERT INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, setting) DO UPDATE SET value = excluded.value", (guild_id, name, value))

    async def rewards(self, guild_id: int) -> list:
        rows = await self.bot.db.fetchall(
            "SELECT setting, value FROM guild_settings WHERE guild_id = ? AND setting LIKE 'level!_reward!_%' "
            "ESCAPE '!'", (guild_id,))
        return sorted((int(r["setting"].rsplit("_", 1)[1]), int(r["value"])) for r in rows)

    async def ignored(self, guild_id: int) -> set:
        return {int(i) for i in (await self.setting(guild_id, "level_ignore")).split(",") if i}

    async def event(self, guild_id: int) -> tuple:
        """(multiplier, ends_at unix time). (1, 0) when no XP event is running."""
        value = await self.setting(guild_id, "level_event")
        if value:
            multiplier, ends = value.split(":")
            if int(ends) > time.time():
                return int(multiplier), int(ends)
        return 1, 0

    # ========== EARNING XP ==========
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        config = await self.config(message.guild.id)
        if not config or not config["enabled"]:
            return
        ignored = await self.ignored(message.guild.id)
        if message.channel.id in ignored or getattr(message.channel, "parent_id", None) in ignored:
            return

        key = (message.author.id, message.guild.id)
        row = await self.bot.db.fetchone(
            "SELECT xp, level, last_xp FROM levels WHERE user_id = ? AND guild_id = ?", key)
        now = utc_now()
        last = datetime.fromisoformat(str(row["last_xp"])) if row and row["last_xp"] else None
        if last and (now - last).total_seconds() < config["xp_cooldown"]:
            return

        gain = config["xp_per_message"] * (await self.event(message.guild.id))[0]
        comeback = bool(last and now - last >= timedelta(days=COMEBACK_DAYS))
        if comeback:
            gain *= COMEBACK_MULTIPLIER
        level = start = row["level"] if row else 1
        xp = (row["xp"] if row else 0) + gain
        while xp >= xp_needed(level):
            xp -= xp_needed(level)
            level += 1
        await self.bot.db.execute(
            "INSERT INTO levels (user_id, guild_id, xp, level, last_xp) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id, guild_id) DO UPDATE SET xp = excluded.xp, level = excluded.level, "
            "last_xp = excluded.last_xp", (*key, xp, level, now.isoformat()))

        if comeback:
            try:
                await message.add_reaction("👋")
            except discord.HTTPException:
                pass
        if level > start:
            await self.level_up(message, config, level)

    async def level_up(self, message, config: dict, level: int):
        member = message.author
        text = (config["level_up_message"].replace("{user.mention}", member.mention)
                .replace("{user.name}", member.name).replace("{level}", str(level)))
        channel = message.guild.get_channel(config["level_up_channel"] or 0) or message.channel
        try:
            await channel.send(f"🎉 {text}")
        except discord.HTTPException:
            pass
        granted = await self.grant(member, level)
        if config["dm_on_level"]:
            extra = f" You earned: {', '.join(r.name for r in granted)}." if granted else ""
            try:
                await member.send(f"🎉 You reached level **{level}** in {message.guild.name}!{extra}")
            except discord.HTTPException:
                pass
        activity = self.bot.get_cog("Activity")
        if activity:
            await activity.check_member(member, "level", level)

    async def grant(self, member: discord.Member, level: int) -> list:
        roles = [member.guild.get_role(role_id) for needed, role_id in await self.rewards(member.guild.id)
                 if level >= needed]
        roles = [r for r in roles if bot_can_give(r) and r not in member.roles]
        if roles:
            try:
                await member.add_roles(*roles, reason=f"Level {level} reward")
            except discord.HTTPException as e:
                print(f"Level reward failed for {member.id}: {e}")
                return []
        return roles

    # ========== RANK ==========
    @commands.hybrid_group(name="level", aliases=["lvl", "rank"], fallback="rank", invoke_without_command=True)
    @commands.guild_only()
    async def level(self, ctx, user: discord.Member = None):
        """Your level, rank and the person you're chasing."""
        user = user or ctx.author
        config = await self.config(ctx.guild.id) or DEFAULTS
        row = await self.bot.db.fetchone(
            "SELECT xp, level FROM levels WHERE user_id = ? AND guild_id = ?", (user.id, ctx.guild.id))
        if not row:
            hint = "" if config is not DEFAULTS else f" An admin can switch it on with `{ctx.clean_prefix}level config toggle`."
            return await ctx.send(f"📊 {user.display_name} has no XP yet.{hint}", ephemeral=True)

        level, xp = row["level"], row["xp"]
        needed, per = xp_needed(level), config["xp_per_message"]
        ahead = (ctx.guild.id, level, level, xp)
        rank = 1 + await self.bot.db.fetchval(
            "SELECT COUNT(*) FROM levels WHERE guild_id = ? AND (level > ? OR (level = ? AND xp > ?))", ahead)
        rival = await self.bot.db.fetchone(
            "SELECT user_id, level, xp FROM levels WHERE guild_id = ? AND (level > ? OR (level = ? AND xp > ?)) "
            "ORDER BY level, xp LIMIT 1", ahead)

        filled = min(15, 15 * xp // needed)
        embed = discord.Embed(title=f"📊 {user.display_name}", color=Colors.PRIMARY,
                              description=f"`{'█' * filled}{'░' * (15 - filled)}` {xp:,} / {needed:,} XP")
        embed.set_thumbnail(url=user.display_avatar.url)
        embed.add_field(name="Level", value=str(level))
        embed.add_field(name="Rank", value=f"#{rank}")
        embed.add_field(name="Next level", value=f"about {math.ceil((needed - xp) / per):,} messages")
        if rival:
            gap = total_xp(rival["level"], rival["xp"]) - total_xp(level, xp)
            embed.add_field(name="🎯 Rival", inline=False,
                            value=f"<@{rival['user_id']}> is {gap:,} XP ahead. "
                                  f"About {gap // per + 1:,} messages to pass them.")
        multiplier, ends = await self.event(ctx.guild.id)
        if ends:
            embed.add_field(name="⚡ XP event", value=f"x{multiplier}, ends <t:{ends}:R>", inline=False)
        await ctx.send(embed=embed)

    @level.command(name="leaderboard", aliases=["lb", "top"])
    async def leaderboard(self, ctx):
        """The top 10."""
        rows = await self.bot.db.fetchall(
            "SELECT user_id, level, xp FROM levels WHERE guild_id = ? ORDER BY level DESC, xp DESC LIMIT 10",
            (ctx.guild.id,))
        if not rows:
            return await ctx.send("📋 Nobody has earned XP yet.", ephemeral=True)
        marks = ["🥇", "🥈", "🥉"]
        lines = [f"{marks[i] if i < 3 else f'`{i + 1}.`'} <@{r['user_id']}> · level {r['level']} · {r['xp']:,} XP"
                 for i, r in enumerate(rows)]
        await ctx.send(embed=discord.Embed(title="🏆 Level leaderboard", description="\n".join(lines),
                                           color=Colors.PRIMARY))

    # ========== EVENTS AND IGNORED CHANNELS ==========
    @level.command(name="event")
    @commands.has_permissions(manage_guild=True)
    async def xp_event(self, ctx, multiplier: commands.Range[int, 1, 5], duration: Duration = 3600):
        """Multiply everyone's XP for a while. Use 1 to stop it."""
        ends = int(time.time()) + duration
        await self.save_setting(ctx.guild.id, "level_event", f"{multiplier}:{ends}" if multiplier > 1 else "")
        await ctx.send(f"⚡ **x{multiplier} XP** until <t:{ends}:f>!" if multiplier > 1 else "✅ XP event stopped.")

    @level.command(name="ignore")
    @commands.has_permissions(manage_guild=True)
    async def ignore(self, ctx, channel: discord.TextChannel):
        """Turn XP off (or back on) in a channel."""
        ids = await self.ignored(ctx.guild.id) ^ {channel.id}
        await self.save_setting(ctx.guild.id, "level_ignore", ",".join(map(str, sorted(ids))))
        state = "no longer give" if channel.id in ids else "give"
        await ctx.send(f"✅ Messages in {channel.mention} now {state} XP.", ephemeral=True)

    # ========== SETTINGS ==========
    @level.group(name="config", aliases=["cfg", "settings"], fallback="show", invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def level_config(self, ctx):
        """Show the leveling settings."""
        config = await self.config(ctx.guild.id)
        if not config:
            return await ctx.send(f"📋 Leveling is off. Turn it on with `{ctx.clean_prefix}level config toggle`.",
                                  ephemeral=True)
        channel = f"<#{config['level_up_channel']}>" if config["level_up_channel"] else "same channel"
        await ctx.send(
            f"**Leveling:** {'on' if config['enabled'] else 'off'}\n"
            f"**XP per message:** {config['xp_per_message']}\n**Cooldown:** {config['xp_cooldown']}s\n"
            f"**Announce in:** {channel}\n**DM on level up:** {'on' if config['dm_on_level'] else 'off'}\n"
            f"**Message:** {config['level_up_message']}", ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none())

    @level_config.command(name="toggle")
    async def cfg_toggle(self, ctx):
        """Turn leveling on or off."""
        config = await self.config(ctx.guild.id)
        state = 0 if config and config["enabled"] else 1
        await self.save(ctx.guild.id, "enabled", state)
        await ctx.send(f"✅ Leveling is **{'on' if state else 'off'}**.", ephemeral=True)

    async def change(self, ctx, column: str, value, done: str):
        # A server that only changes a detail shouldn't have leveling switched on by it
        if not await self.config(ctx.guild.id):
            await self.save(ctx.guild.id, "enabled", 0)
            done += f" Leveling is still off (`{ctx.clean_prefix}level config toggle`)."
        await self.save(ctx.guild.id, column, value)
        await ctx.send(f"✅ {done}", ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @level_config.command(name="xp")
    async def cfg_xp(self, ctx, amount: commands.Range[int, 1, 100]):
        """XP per message."""
        await self.change(ctx, "xp_per_message", amount, f"XP per message: **{amount}**.")

    @level_config.command(name="cooldown")
    async def cfg_cooldown(self, ctx, seconds: commands.Range[int, 5, 300]):
        """Seconds between XP gains."""
        await self.change(ctx, "xp_cooldown", seconds, f"Cooldown: **{seconds}s**.")

    @level_config.command(name="channel")
    async def cfg_channel(self, ctx, channel: discord.TextChannel = None):
        """Where to announce level ups. Leave empty for the same channel."""
        await self.change(ctx, "level_up_channel", channel.id if channel else None,
                          f"Level ups go to {channel.mention if channel else 'the same channel'}.")

    @level_config.command(name="message")
    async def cfg_message(self, ctx, *, message: commands.Range[str, 1, 200]):
        """Use {user.mention}, {user.name} and {level}."""
        await self.change(ctx, "level_up_message", message, "Level-up message saved.")

    @level_config.command(name="dm")
    async def cfg_dm(self, ctx, enabled: bool):
        """DM members when they level up."""
        await self.change(ctx, "dm_on_level", int(enabled), f"DM on level up: **{'on' if enabled else 'off'}**.")

    # ========== ADMIN ==========
    @level.command(name="set")
    @commands.has_permissions(administrator=True)
    async def level_set(self, ctx, user: discord.Member, level: commands.Range[int, 1, 1000], xp: int = 0):
        """Set someone's level."""
        if not 0 <= xp < xp_needed(level):
            return await ctx.send(f"❌ XP must be 0 to {xp_needed(level) - 1}.", ephemeral=True)
        await self.bot.db.execute(
            "INSERT INTO levels (user_id, guild_id, xp, level) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(user_id, guild_id) DO UPDATE SET xp = excluded.xp, level = excluded.level",
            (user.id, ctx.guild.id, xp, level))
        await self.grant(user, level)
        await ctx.send(f"✅ {user.display_name} is now level **{level}**.", ephemeral=True)

    @level.command(name="reset")
    @commands.has_permissions(administrator=True)
    async def level_reset(self, ctx, user: discord.Member, confirm: str = ""):
        """Erase someone's XP. Add the word confirm."""
        if confirm.lower() != "confirm":
            return await ctx.send("⚠️ This erases their XP. Run it again ending with `confirm`.", ephemeral=True)
        await self.bot.db.execute(
            "DELETE FROM levels WHERE user_id = ? AND guild_id = ?", (user.id, ctx.guild.id))
        await ctx.send(f"✅ Reset {user.display_name}.", ephemeral=True)

    # ========== REWARDS ==========
    @level.group(name="reward", fallback="list", invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def level_reward(self, ctx):
        """List the role rewards."""
        rewards = await self.rewards(ctx.guild.id)
        text = "\n".join(f"Level **{n}** → <@&{role_id}>" for n, role_id in rewards)
        await ctx.send(text[:2000] or f"No rewards yet. Add one with `{ctx.clean_prefix}level reward add 5 @role`.",
                       ephemeral=True)

    @level_reward.command(name="add")
    async def reward_add(self, ctx, level: commands.Range[int, 1, 1000], role: discord.Role):
        """Give a role at a level."""
        if not bot_can_give(role) or any(getattr(role.permissions, p) for p in DANGEROUS):
            return await ctx.send("❌ That role has staff permissions, or I can't assign it.", ephemeral=True)
        await self.save_setting(ctx.guild.id, f"level_reward_{level}", str(role.id))
        await ctx.send(f"✅ Level **{level}** → {role.mention}", ephemeral=True)

    @level_reward.command(name="remove")
    async def reward_remove(self, ctx, level: int):
        """Remove the reward for a level."""
        done = await self.bot.db.execute(
            "DELETE FROM guild_settings WHERE guild_id = ? AND setting = ?",
            (ctx.guild.id, f"level_reward_{level}"))
        await ctx.send("✅ Removed." if done.rowcount else "❌ No reward at that level.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Leveling(bot))
