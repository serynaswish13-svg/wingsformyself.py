import asyncio
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional

import discord
from discord.ext import commands

from config import Colors
from systems.database import Database

CACHE_TTL = 30  # seconds; also how long dashboard changes take to apply
SCAN_EVERY = 300
MAX_CODES = 10
DEFAULT_MESSAGE = "🎭 {user} is repping **{code}** and earned {role}. Thank you!"

# Anyone can put a word in their status, so the reward role must not carry any of these
DANGEROUS = (
    "administrator", "manage_guild", "manage_roles", "manage_channels", "manage_webhooks",
    "manage_messages", "manage_nicknames", "manage_expressions", "manage_threads", "manage_events",
    "ban_members", "kick_members", "moderate_members", "mention_everyone", "view_audit_log",
    "move_members", "mute_members", "deafen_members",
)


def split_codes(text: Optional[str]) -> List[str]:
    codes = []
    for part in (text or "").split(","):
        part = part.strip()
        if part and part.lower() not in (c.lower() for c in codes):
            codes.append(part)
    return codes


def is_dangerous(role: discord.Role) -> bool:
    return any(getattr(role.permissions, name, False) for name in DANGEROUS)


def custom_status(member: discord.Member) -> str:
    return " ".join(a.name for a in member.activities
                    if isinstance(a, discord.CustomActivity) and a.name)


def matched_code(member: discord.Member, codes: List[str], strict: bool) -> Optional[str]:
    """Strict: only the custom status counts. Normal: names and activities count too."""
    if strict:
        texts = [custom_status(member)]
    else:
        texts = [a.name for a in member.activities if a.name]
        texts += [member.name, member.global_name, member.nick]
    for code in codes:
        if any(code.casefold() in text.casefold() for text in texts if text):
            return code
    return None


class Vanity(commands.Cog):
    """Vanity role system - rewards members who rep your server"""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._task: Optional[asyncio.Task] = None
        self._cache: Dict[int, tuple] = {}
        self._last_scan: Dict[int, datetime] = {}
        self._busy = set()  # (guild, member) being updated, so nobody is thanked twice
        self._scanning = set()

    async def cog_load(self):
        self._task = asyncio.create_task(self._scan_loop())

    async def cog_unload(self):
        if self._task:
            self._task.cancel()

    # ---------- settings ----------
    async def config(self, guild_id: int) -> dict:
        cached = self._cache.get(guild_id)
        if cached and time.monotonic() - cached[0] < CACHE_TTL:
            return cached[1]
        rows = await Database().fetchall(
            "SELECT setting, value FROM guild_settings WHERE guild_id = ? AND setting LIKE 'vanity_%'",
            (guild_id,))
        raw = {row["setting"][len("vanity_"):]: row["value"] for row in rows}
        config = {
            "enabled": raw.get("enabled") == "1",
            "codes": split_codes(raw.get("code")),
            "role_id": int(raw.get("role") or 0),
            "channel_id": int(raw.get("channel") or 0),
            "strict": raw.get("strict") == "1",
            "message": raw.get("message") or DEFAULT_MESSAGE,
            "ignored": {int(i) for i in (raw.get("ignored") or "").split(",") if i.isdecimal()},
        }
        self._cache[guild_id] = (time.monotonic(), config)
        return config

    async def save(self, guild_id: int, name: str, value: str):
        await Database().execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?)",
            (guild_id, f"vanity_{name}", value))
        self._cache.pop(guild_id, None)

    def reward_role(self, guild: discord.Guild, config: dict) -> Optional[discord.Role]:
        """The configured role, only if it is safe and possible to hand out."""
        role = guild.get_role(config["role_id"])
        if not role or role.is_default() or role.managed or is_dangerous(role):
            return None
        if role >= guild.me.top_role or not guild.me.guild_permissions.manage_roles:
            return None
        return role

    # ---------- giving and removing ----------
    async def update_member(self, member: discord.Member, config: dict, announce: bool = True) -> Optional[str]:
        """Returns "added", "removed" or None."""
        if member.bot or not config["enabled"] or not config["codes"]:
            return None
        role = self.reward_role(member.guild, config)
        key = (member.guild.id, member.id)
        if not role or key in self._busy:
            return None

        code = None if member.id in config["ignored"] else matched_code(member, config["codes"], config["strict"])
        has_role = role in member.roles
        if bool(code) == has_role:
            return None
        # Discord hides the status of offline members, so that is no reason to take the role away
        if has_role and member.status is discord.Status.offline and member.id not in config["ignored"]:
            return None

        self._busy.add(key)
        try:
            if code:
                await member.add_roles(role, reason=f"Vanity reward: {code}")
                if announce:
                    await self.announce(member, role, code, config)
                return "added"
            await member.remove_roles(role, reason="Vanity: no longer repping")
            return "removed"
        except discord.HTTPException as e:
            print(f"[ VANITY ] Could not update {member.id}: {e}")
            return None
        finally:
            self._busy.discard(key)

    def render(self, member: discord.Member, role: discord.Role, code: str, config: dict) -> str:
        values = {
            "{user}": member.mention, "{username}": member.display_name, "{role}": role.name,
            "{code}": code, "{server}": member.guild.name,
            "{count}": str(sum(not m.bot for m in role.members)),
        }
        text = config["message"]
        for placeholder, value in values.items():
            text = text.replace(placeholder, value)
        return text[:2000]

    async def announce(self, member, role, code, config):
        channel = member.guild.get_channel(config["channel_id"])
        if not channel:
            return
        try:
            await channel.send(self.render(member, role, code, config),
                               allowed_mentions=discord.AllowedMentions(users=[member], everyone=False, roles=False))
        except discord.HTTPException as e:
            print(f"[ VANITY ] Could not post in {channel.id}: {e}")

    async def scan(self, guild: discord.Guild) -> Optional[tuple]:
        """Check everyone. Returns (added, removed), or None if a scan is already running."""
        if guild.id in self._scanning:
            return None
        self._scanning.add(guild.id)
        try:
            added, removed = [], []
            config = await self.config(guild.id)
            for member in list(guild.members):
                # Thank only the first few, so a big first scan doesn't flood the channel
                result = await self.update_member(member, config, announce=len(added) < 10)
                if result:
                    (added if result == "added" else removed).append(member.mention)
                    await asyncio.sleep(0.5)  # rate limits
            self._last_scan[guild.id] = datetime.now(timezone.utc)
            return added, removed
        finally:
            self._scanning.discard(guild.id)

    async def _scan_loop(self):
        """Backup for anything the live events missed, such as changes while the bot was down."""
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                rows = await Database().fetchall(
                    "SELECT guild_id FROM guild_settings WHERE setting = 'vanity_enabled' AND value = '1'")
                for row in rows:
                    guild = self.bot.get_guild(row["guild_id"])
                    if guild:
                        await self.scan(guild)
            except Exception as e:
                print(f"[ VANITY ] Scan loop error: {e}")
            await asyncio.sleep(SCAN_EVERY)

    # ---------- live events ----------
    async def refresh(self, member: discord.Member):
        await self.update_member(member, await self.config(member.guild.id))

    @commands.Cog.listener()
    async def on_presence_update(self, before, after):
        if before.activities != after.activities or before.status != after.status:
            await self.refresh(after)

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        if before.nick != after.nick:
            await self.refresh(after)

    @commands.Cog.listener()
    async def on_member_join(self, member):
        await self.refresh(member)

    # ---------- commands ----------
    async def done(self, ctx, title: str, text: str = "", color: int = Colors.SUCCESS):
        await ctx.send(embed=discord.Embed(title=title, description=text[:4000] or None, color=color))

    @commands.group(name="vanity", aliases=["v"], invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_guild=True)
    async def vanity(self, ctx):
        """Vanity role system - rewards members who rep your server"""
        p = ctx.clean_prefix
        lines = (
            ("code <word, word>", "set the keywords"), ("add <word> / delkey <word>", "change one keyword"),
            ("role @role", "reward role"), ("channel #channel", "where thank-you messages go"),
            ("message <text>", "custom thank-you message"), ("strict on/off", "count the custom status only"),
            ("ignore @user / unignore @user", "exclude someone"), ("on / off", "enable or disable"),
            ("check @user", "test one member"), ("list", "who is repping"), ("scan", "check everyone now"),
            ("show / stats", "settings and numbers"), ("reset", "clear everything"))
        await self.done(ctx, "🎭 Vanity Role System",
                        "\n".join(f"`{p}vanity {usage}` - {text}" for usage, text in lines), Colors.PRIMARY)

    async def set_codes(self, ctx, codes: List[str]):
        if len(codes) > MAX_CODES or any(not 2 <= len(c) <= 50 for c in codes):
            return await ctx.send(f"❌ Use up to {MAX_CODES} keywords of 2-50 characters each.")
        await self.save(ctx.guild.id, "code", ",".join(codes))
        shown = ", ".join(f"`{c}`" for c in codes) or "none"
        await self.done(ctx, "✅ Keywords updated", f"Keywords: {shown}")

    @vanity.command(name="code")
    async def v_code(self, ctx, *, words: str):
        """Set the keywords, separated by commas"""
        await self.set_codes(ctx, split_codes(words))

    @vanity.command(name="add")
    async def v_add(self, ctx, *, word: str):
        """Add a keyword"""
        codes = (await self.config(ctx.guild.id))["codes"]
        await self.set_codes(ctx, split_codes(",".join(codes + [word])))

    @vanity.command(name="delkey")
    async def v_delkey(self, ctx, *, word: str):
        """Remove a keyword"""
        codes = (await self.config(ctx.guild.id))["codes"]
        left = [c for c in codes if c.lower() != word.strip().lower()]
        if len(left) == len(codes):
            return await ctx.send("❌ That keyword isn't set.")
        await self.set_codes(ctx, left)

    @vanity.command(name="role")
    async def v_role(self, ctx, *, role: discord.Role):
        """Set the reward role"""
        if role.is_default() or role.managed:
            return await ctx.send("❌ Cannot use that role (default or managed).")
        if is_dangerous(role):
            return await ctx.send("❌ That role has staff permissions. Anyone can edit their status, so pick another.")
        if role >= ctx.guild.me.top_role:
            return await ctx.send("❌ My highest role must be above that role.")
        if ctx.author.id != ctx.guild.owner_id and role >= ctx.author.top_role:
            return await ctx.send("❌ You can only use a role below your own.")
        await self.save(ctx.guild.id, "role", str(role.id))
        await self.done(ctx, "✅ Reward role set", role.mention)

    @vanity.command(name="channel")
    async def v_channel(self, ctx, channel: discord.TextChannel = None):
        """Set the thank-you channel (none turns messages off)"""
        await self.save(ctx.guild.id, "channel", str(channel.id if channel else 0))
        await self.done(ctx, "✅ Channel updated", channel.mention if channel else "Messages are off.")

    @vanity.command(name="message")
    async def v_message(self, ctx, *, text: str = None):
        """Custom thank-you message: {user} {username} {role} {code} {server} {count}"""
        if text and len(text) > 1000:
            return await ctx.send("❌ Keep it under 1000 characters.")
        if text and text.lower() == "reset":
            text = ""
        if text is None:
            current = (await self.config(ctx.guild.id))["message"]
            return await self.done(ctx, "Current message", f"{current}\n\nPlaceholders: `{{user}}` `{{username}}` "
                                   "`{role}` `{code}` `{server}` `{count}`. Use `message reset` for the default.")
        await self.save(ctx.guild.id, "message", text)
        await self.done(ctx, "✅ Message updated", text or DEFAULT_MESSAGE)

    @vanity.command(name="strict")
    async def v_strict(self, ctx, state: bool):
        """Strict mode: only the custom status counts"""
        await self.save(ctx.guild.id, "strict", "1" if state else "0")
        await self.done(ctx, "✅ Strict mode " + ("ON" if state else "OFF"),
                        "Only the custom status counts." if state else "Names, nickname and activities count too.")

    async def set_ignored(self, ctx, member: discord.Member, ignore: bool):
        ignored = set((await self.config(ctx.guild.id))["ignored"])
        (ignored.add if ignore else ignored.discard)(member.id)
        await self.save(ctx.guild.id, "ignored", ",".join(map(str, sorted(ignored))))
        await self.refresh(member)
        await self.done(ctx, "✅ Ignored" if ignore else "✅ No longer ignored", member.mention)

    @vanity.command(name="ignore")
    async def v_ignore(self, ctx, *, member: discord.Member):
        """Exclude a member from the reward"""
        await self.set_ignored(ctx, member, True)

    @vanity.command(name="unignore")
    async def v_unignore(self, ctx, *, member: discord.Member):
        """Stop excluding a member"""
        await self.set_ignored(ctx, member, False)

    @vanity.command(name="on")
    async def v_on(self, ctx):
        """Enable the vanity system"""
        config = await self.config(ctx.guild.id)
        if not config["codes"] or not self.reward_role(ctx.guild, config):
            return await ctx.send("❌ First set a keyword and a reward role I can give "
                                  "(below my role, no staff permissions, and I need Manage Roles).")
        await self.save(ctx.guild.id, "enabled", "1")
        await self.done(ctx, "✅ Vanity enabled", f"Run `{ctx.clean_prefix}vanity scan` to check everyone now.")

    @vanity.command(name="off")
    async def v_off(self, ctx):
        """Disable the vanity system"""
        await self.save(ctx.guild.id, "enabled", "0")
        await self.done(ctx, "✅ Vanity disabled", "Members keep their roles.", Colors.WARNING)

    @vanity.command(name="check")
    async def v_check(self, ctx, *, member: discord.Member):
        """Test whether a member matches"""
        config = await self.config(ctx.guild.id)
        if not config["codes"]:
            return await ctx.send("❌ No keyword set.")
        code = matched_code(member, config["codes"], config["strict"])
        status = discord.utils.escape_markdown(custom_status(member)) or "None"
        lines = [f"**Result:** {'✅ matches `' + code + '`' if code else '❌ no match'}",
                 f"**Custom status:** {status[:200]}", f"**Online:** {member.status}",
                 f"**Ignored:** {'yes' if member.id in config['ignored'] else 'no'}"]
        if member.status is discord.Status.offline:
            lines.append("Offline members' statuses are hidden, so their role is left as it is.")
        await self.done(ctx, f"🎭 {member.display_name}", "\n".join(lines), Colors.PRIMARY)

    @vanity.command(name="list")
    async def v_list(self, ctx, page: int = 1):
        """Show who has the reward role"""
        role = ctx.guild.get_role((await self.config(ctx.guild.id))["role_id"])
        if not role:
            return await ctx.send("❌ No reward role set.")
        members = sorted((m for m in role.members if not m.bot), key=lambda m: m.display_name.lower())
        pages = max(1, (len(members) + 19) // 20)
        page = max(1, min(page, pages))
        text = "\n".join(m.mention for m in members[(page - 1) * 20:page * 20]) or "Nobody yet."
        await self.done(ctx, f"🎭 {len(members)} repping · page {page}/{pages}", text, Colors.PRIMARY)

    @vanity.command(name="scan")
    @commands.has_permissions(administrator=True)
    async def v_scan(self, ctx):
        """Check every member now"""
        config = await self.config(ctx.guild.id)
        if not config["enabled"] or not config["codes"] or not self.reward_role(ctx.guild, config):
            return await ctx.send("❌ Set a keyword and a usable reward role, then turn vanity on.")
        message = await ctx.send("🔄 Scanning...")
        result = await self.scan(ctx.guild)
        if result is None:
            return await message.edit(content="⏳ A scan is already running.")
        await message.edit(content=f"✅ Scan done: **{len(result[0])}** added, **{len(result[1])}** removed.")

    @vanity.command(name="show")
    async def v_show(self, ctx):
        """Show the current settings"""
        config = await self.config(ctx.guild.id)
        role = ctx.guild.get_role(config["role_id"])
        channel = ctx.guild.get_channel(config["channel_id"])
        embed = discord.Embed(title="🎭 Vanity Settings", color=Colors.PRIMARY)
        for name, value in (
            ("Status", "🟢 On" if config["enabled"] else "🔴 Off"),
            ("Keywords", ", ".join(config["codes"]) or "Not set"),
            ("Reward role", role.mention if role else "Not set"),
            ("Channel", channel.mention if channel else "Not set"),
            ("Strict", "On" if config["strict"] else "Off"), ("Ignored", str(len(config["ignored"])))):
            embed.add_field(name=name, value=value[:1024])
        embed.add_field(name="Message", value=config["message"][:1024], inline=False)
        if role and not self.reward_role(ctx.guild, config):
            embed.add_field(name="⚠️ Problem", inline=False,
                            value="I can't give this role. Check my role position, Manage Roles, "
                                  "and that the role has no staff permissions.")
        await ctx.send(embed=embed)

    @vanity.command(name="stats")
    async def v_stats(self, ctx):
        """Show how many members are repping"""
        role = ctx.guild.get_role((await self.config(ctx.guild.id))["role_id"])
        if not role:
            return await ctx.send("❌ No reward role set.")
        total = sum(not m.bot for m in ctx.guild.members)
        repping = sum(not m.bot for m in role.members)
        last = self._last_scan.get(ctx.guild.id)
        text = f"**{repping:,}** of **{total:,}** members ({repping / max(total, 1):.1%})"
        if last:
            text += f"\nLast scan {discord.utils.format_dt(last, 'R')}"
        await self.done(ctx, "🎭 Vanity Stats", text, Colors.PRIMARY)

    @vanity.command(name="reset")
    @commands.has_permissions(administrator=True)
    async def v_reset(self, ctx):
        """Remove the reward role from everyone and clear all settings"""
        await ctx.send("⚠️ This removes the reward role from everyone and clears the settings. "
                       "Reply `yes` within 15 seconds.")

        def check(m):
            return m.author == ctx.author and m.channel == ctx.channel and m.content.lower() == "yes"

        try:
            await self.bot.wait_for("message", timeout=15, check=check)
        except asyncio.TimeoutError:
            return await ctx.send("❌ Reset cancelled.")

        config = await self.config(ctx.guild.id)
        role = self.reward_role(ctx.guild, config)
        await self.save(ctx.guild.id, "enabled", "0")  # stop events re-adding it meanwhile
        removed = 0
        for member in list(role.members) if role else []:
            try:
                await member.remove_roles(role, reason="Vanity system reset")
                removed += 1
                await asyncio.sleep(0.5)
            except discord.HTTPException:
                pass
        await Database().execute(
            "DELETE FROM guild_settings WHERE guild_id = ? AND setting LIKE 'vanity_%'", (ctx.guild.id,))
        self._cache.pop(ctx.guild.id, None)
        self._last_scan.pop(ctx.guild.id, None)
        await self.done(ctx, "✅ Vanity reset", f"Removed the role from {removed} members.", Colors.WARNING)


async def setup(bot: commands.Bot):
    await bot.add_cog(Vanity(bot))
