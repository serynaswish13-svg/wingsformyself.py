import re
import asyncio
from datetime import datetime, timedelta, timezone
from typing import Optional, Union

import discord
from discord.ext import commands, tasks

from config import Colors
from utils.checks import has_fake_permission

Target = Union[discord.Member, discord.User]

UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
MAX_TIMEOUT = 28 * 86400
DANGEROUS = ("administrator", "manage_guild", "manage_roles", "manage_channels", "kick_members",
             "ban_members", "manage_webhooks", "manage_emojis", "manage_nicknames",
             "manage_threads", "moderate_members", "manage_messages", "mention_everyone")
# guild_config column -> what that role is not allowed to do
RESTRICTIONS = {
    "jail_role_id": dict(view_channel=False, send_messages=False),
    "muted_role_id": dict(send_messages=False, add_reactions=False),
    "image_muted_role_id": dict(attach_files=False, embed_links=False),
}


class Duration(commands.Converter):
    """10s, 30m, 2h, 7d, 1w or a mix like 1h30m. Returns seconds."""

    async def convert(self, ctx, argument: str) -> int:
        text = argument.lower().strip()
        if not re.fullmatch(r"(\d{1,6}[smhdw])+", text):
            raise commands.BadArgument("Use a duration like 30m, 2h or 7d.")
        seconds = sum(int(n) * UNIT_SECONDS[u] for n, u in re.findall(r"(\d+)([smhdw])", text))
        if not 0 < seconds <= 365 * 86400:
            raise commands.BadArgument("Durations must be between 1 second and 1 year.")
        return seconds


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def later(seconds: Optional[int]) -> Optional[str]:
    return (utc_now() + timedelta(seconds=seconds)).isoformat() if seconds else None


def pretty(seconds: Optional[int]) -> str:
    if not seconds:
        return "permanent"
    parts = []
    for name, size in (("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        amount, seconds = divmod(seconds, size)
        if amount:
            parts.append(f"{amount}{name}")
    return " ".join(parts)


def bot_can_give(role: Optional[discord.Role]) -> bool:
    return bool(role) and not role.is_default() and not role.managed and role < role.guild.me.top_role


def allowed(action: str, permission: str):
    """Passes with the Discord permission, or a fake permission of the same action."""
    async def predicate(ctx):
        if getattr(ctx.author.guild_permissions, permission):
            return True
        if await has_fake_permission(ctx.bot, ctx.author, ctx.guild, action):
            return True
        raise commands.MissingPermissions([permission])
    return commands.check(predicate)


async def change_overwrite(channel, target, reason: str, **changes):
    """Change only the named permissions. set_permissions(send_messages=...) on its own
    would erase the others, which can make a private channel public."""
    overwrite = channel.overwrites_for(target)
    overwrite.update(**changes)
    await channel.set_permissions(target, overwrite=None if overwrite.is_empty() else overwrite, reason=reason)


class Moderation(commands.Cog):
    """Bans, mutes, jail, warnings, purges and channel controls. Every action gets a case number."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.expire.start()

    async def cog_unload(self):
        self.expire.cancel()

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        return True

    # ========== HELPERS ==========
    async def check_target(self, ctx, user, action: str, immunity: str = None) -> bool:
        guild = ctx.guild
        problem = None
        if user.id == ctx.author.id:
            problem = f"You can't {action} yourself."
        elif user.id == self.bot.user.id:
            problem = f"I won't {action} myself."
        elif user.id == guild.owner_id:
            problem = f"You can't {action} the server owner."
        elif isinstance(user, discord.Member):
            is_owner = ctx.author.id == guild.owner_id
            if not is_owner and user.top_role >= ctx.author.top_role:
                problem = f"You can't {action} someone with a higher or equal role."
            elif user.top_role >= guild.me.top_role:
                problem = f"My role needs to be above theirs before I can {action} them."
            elif not is_owner and immunity and await has_fake_permission(self.bot, user, guild, immunity):
                problem = f"{user} is immune to this."
        if problem:
            await ctx.send(f"❌ {problem}", ephemeral=True)
        return problem is None

    async def record(self, ctx, action: str, user, reason: str = None, duration: str = None) -> str:
        """Save to mod history and post in the modlog. Returns ' (case #n)'."""
        if not self.bot.logging:
            return ""
        case = await self.bot.logging.log_mod_action(ctx.guild, action, user, ctx.author, reason, duration)
        return f" (case #{case})" if case else ""

    async def notify(self, user, text: str):
        try:
            await user.send(text[:2000])
        except (discord.HTTPException, AttributeError):
            pass  # DMs closed

    async def config(self, guild_id: int) -> dict:
        return await self.bot.db.fetchone("SELECT * FROM guild_config WHERE guild_id = ?", (guild_id,)) or {}

    # ========== EXPIRY (one loop for everything, so restarts lose nothing) ==========
    @tasks.loop(seconds=30)
    async def expire(self):
        now = utc_now().isoformat()
        for table, handler in (("jailed_users", self.end_jail), ("stripped_roles", self.end_strip),
                               ("channel_mutes", self.end_channel_mute)):
            try:
                rows = await self.bot.db.fetchall(
                    f"SELECT * FROM {table} WHERE release_at <= ?" if table != "stripped_roles"
                    else f"SELECT * FROM {table} WHERE restore_at <= ?", (now,))
            except Exception as e:
                print(f"Expiry check failed for {table}: {e}")
                continue
            for row in rows:
                try:
                    await handler(row)
                except Exception as e:  # one bad row must not stop the loop
                    print(f"Expiry failed in {table}: {e}")

    @expire.before_loop
    async def before_expire(self):
        await self.bot.wait_until_ready()

    async def end_jail(self, row):
        guild = self.bot.get_guild(row["guild_id"])
        member = guild.get_member(row["user_id"]) if guild else None
        if member:  # if they left, this is finished when they come back
            await self.release(member, "Jail sentence expired")
            await self.notify(member, f"✅ Your jail sentence in **{guild.name}** is over.")

    async def end_strip(self, row):
        guild = self.bot.get_guild(row["guild_id"])
        member = guild.get_member(row["user_id"]) if guild else None
        if not member:
            return
        await self.give_back(member, (row["role_ids"] or "").split(","), "Strip expired")
        await self.bot.db.execute("DELETE FROM stripped_roles WHERE id = ?", (row["id"],))

    async def end_channel_mute(self, row):
        channel = self.bot.get_channel(row["channel_id"])
        member = channel.guild.get_member(row["user_id"]) if channel else None
        if channel and member:
            await change_overwrite(channel, member, "Channel mute expired", send_messages=None)
        elif channel:  # they left: remove the leftover permission entry
            await change_overwrite(channel, discord.Object(row["user_id"], type=discord.Member),
                                   "Channel mute expired", send_messages=None)
        await self.bot.db.execute("DELETE FROM channel_mutes WHERE channel_id = ? AND user_id = ?",
                                  (row["channel_id"], row["user_id"]))

    async def give_back(self, member, role_ids, reason: str) -> int:
        roles = [member.guild.get_role(int(i)) for i in role_ids if str(i).isdecimal()]
        roles = [r for r in roles if bot_can_give(r) and r not in member.roles]
        if roles:
            await member.add_roles(*roles, reason=reason)
        return len(roles)

    async def release(self, member, reason: str):
        config = await self.config(member.guild.id)
        jail_role = member.guild.get_role(config.get("jail_role_id") or 0)
        if jail_role and jail_role in member.roles:
            await member.remove_roles(jail_role, reason=reason)
        key = (member.id, member.guild.id)
        saved = await self.bot.db.fetchall(
            "SELECT role_id FROM jailed_roles WHERE user_id = ? AND guild_id = ?", key)
        await self.give_back(member, [r["role_id"] for r in saved], reason)
        await self.bot.db.execute("DELETE FROM jailed_roles WHERE user_id = ? AND guild_id = ?", key)
        await self.bot.db.execute("DELETE FROM jailed_users WHERE user_id = ? AND guild_id = ?", key)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        """Leaving and rejoining doesn't get anyone out of jail."""
        row = await self.bot.db.fetchone(
            "SELECT * FROM jailed_users WHERE user_id = ? AND guild_id = ?", (member.id, member.guild.id))
        if not row:
            return
        if row["release_at"] and row["release_at"] <= utc_now().isoformat():
            return await self.release(member, "Jail expired while they were away")
        role = member.guild.get_role(row["jail_role_id"])
        if bot_can_give(role):
            await member.add_roles(role, reason="Still jailed")

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        """New channels get the same jail and mute restrictions as existing ones."""
        config = await self.config(channel.guild.id)
        for column, rules in RESTRICTIONS.items():
            role = channel.guild.get_role(config.get(column) or 0)
            if role:
                try:
                    await change_overwrite(channel, role, "Restrict new channel", **rules)
                except discord.HTTPException:
                    pass

    # ========== SNIPE ==========
    def remember(self, cache: dict, channel_id: int, entry: dict):
        items = cache.setdefault(channel_id, [])
        items.insert(0, entry)
        del items[20:]

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if message.guild and not message.author.bot:
            self.remember(self.bot.snipe_cache, message.channel.id, {
                "author": message.author, "content": message.content,
                "attachments": [a.url for a in message.attachments], "timestamp": discord.utils.utcnow()})

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if before.guild and not before.author.bot and before.content != after.content:
            self.remember(self.bot.esnipe_cache, after.channel.id, {
                "author": before.author, "before": before.content, "after": after.content,
                "timestamp": discord.utils.utcnow()})

    async def show_snipe(self, ctx, cache: dict, index: int, label: str, build):
        items = cache.get(ctx.channel.id, [])
        if not 1 <= index <= len(items):
            return await ctx.send(f"Nothing to snipe. ({len(items)} saved here)", ephemeral=True)
        item = items[index - 1]
        embed = discord.Embed(color=Colors.WARNING, timestamp=item["timestamp"])
        embed.set_author(name=f"{label}: {item['author'].display_name}",
                         icon_url=item["author"].display_avatar.url)
        build(embed, item)
        await ctx.send(embed=embed)

    @commands.hybrid_command()
    async def snipe(self, ctx, index: int = 1):
        """Show a recently deleted message."""
        def build(embed, item):
            embed.description = item["content"][:4000] or "*No text*"
            if item["attachments"]:
                embed.add_field(name="Attachments", value="\n".join(item["attachments"][:3])[:1024])
        await self.show_snipe(ctx, self.bot.snipe_cache, index, "🗑️ Deleted", build)

    @commands.hybrid_command(name="es", aliases=["editsnipe"])
    async def editsnipe(self, ctx, index: int = 1):
        """Show a recently edited message."""
        def build(embed, item):
            embed.add_field(name="Before", value=item["before"][:1024] or "*No text*", inline=False)
            embed.add_field(name="After", value=item["after"][:1024] or "*No text*", inline=False)
        await self.show_snipe(ctx, self.bot.esnipe_cache, index, "✏️ Edited", build)

    @commands.hybrid_command()
    @commands.has_permissions(manage_messages=True)
    async def clearsnipe(self, ctx):
        """Forget this channel's deleted and edited messages."""
        self.bot.snipe_cache.pop(ctx.channel.id, None)
        self.bot.esnipe_cache.pop(ctx.channel.id, None)
        await ctx.send("✅ Snipe cache cleared.", ephemeral=True)

    # ========== PURGE ==========
    @commands.hybrid_command(aliases=["clear", "c"])
    @commands.bot_has_permissions(manage_messages=True, read_message_history=True)
    @allowed("purge_access", "manage_messages")
    async def purge(self, ctx, amount: int, *, filter_type: str = None):
        """Delete messages: purge 50, purge 20 @user, purge 30 links/images/mentions/bots."""
        if not 1 <= amount <= 500:
            return await ctx.send("❌ Choose 1 to 500.", ephemeral=True)
        checks = {
            None: lambda m: True,
            "links": lambda m: bool(re.search(r"https?://|www\.", m.content)),
            "images": lambda m: any((a.content_type or "").startswith("image/") for a in m.attachments),
            "mentions": lambda m: bool(m.mentions or m.role_mentions),
            "bots": lambda m: m.author.bot,
        }
        key = filter_type.lower().strip() if filter_type else None
        user = re.fullmatch(r"<@!?(\d+)>", key or "")
        if user:
            check = lambda m: m.author.id == int(user[1])
        elif key in checks:
            check = checks[key]
        else:
            return await ctx.send("❌ Filter by links, images, mentions, bots or @user.", ephemeral=True)

        await ctx.defer(ephemeral=True)
        before = ctx.message if ctx.interaction is None else None
        picked = []

        def take(message):
            if len(picked) < amount and check(message):
                picked.append(message.id)
                return True
            return False

        deleted = await ctx.channel.purge(limit=amount if key is None else 500, check=take, before=before)
        if ctx.interaction is None:
            try:
                await ctx.message.delete()
            except discord.HTTPException:
                pass
        await ctx.send(f"✅ Deleted {len(deleted)} messages.", delete_after=4, ephemeral=True)

    # ========== STRIP AND RESTORE ==========
    async def do_strip(self, ctx, user, seconds, reason, only_dangerous: bool):
        if not await self.check_target(ctx, user, "strip roles from"):
            return
        roles = [r for r in user.roles if bot_can_give(r)
                 and (not only_dangerous or any(getattr(r.permissions, p) for p in DANGEROUS))]
        if not roles:
            return await ctx.send("❌ They have no roles I can remove.", ephemeral=True)
        await ctx.defer()
        await user.remove_roles(*roles, reason=f"Stripped by {ctx.author}: {reason}")
        await self.bot.db.execute(
            "INSERT INTO stripped_roles (guild_id, user_id, moderator_id, reason, restore_at, role_ids) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (ctx.guild.id, user.id, ctx.author.id, reason, later(seconds), ",".join(str(r.id) for r in roles)))
        case = await self.record(ctx, "role_remove", user, reason, pretty(seconds))
        await ctx.send(f"✅ Removed {len(roles)} roles from {user.mention} for {pretty(seconds)}{case}.")

    @commands.hybrid_command()
    @commands.bot_has_permissions(manage_roles=True)
    @allowed("strip_roles", "manage_roles")
    async def strip(self, ctx, user: discord.Member, duration: Optional[Duration] = None, *, reason: str = "No reason"):
        """Remove all of someone's roles, optionally for a while."""
        await self.do_strip(ctx, user, duration, reason, False)

    @commands.hybrid_command(aliases=["stripdanger"])
    @commands.bot_has_permissions(manage_roles=True)
    @allowed("strip_roles", "manage_roles")
    async def stripdangerous(self, ctx, user: discord.Member, duration: Optional[Duration] = None,
                             *, reason: str = "No reason"):
        """Remove only the roles with staff powers."""
        await self.do_strip(ctx, user, duration, reason, True)

    @commands.hybrid_command(aliases=["restore"])
    @commands.bot_has_permissions(manage_roles=True)
    @allowed("strip_roles", "manage_roles")
    async def restoreroles(self, ctx, user: discord.Member):
        """Give back stripped roles."""
        rows = await self.bot.db.fetchall(
            "SELECT role_ids FROM stripped_roles WHERE guild_id = ? AND user_id = ?", (ctx.guild.id, user.id))
        if not rows:
            return await ctx.send("❌ Nothing to restore.", ephemeral=True)
        ids = {i for row in rows for i in (row["role_ids"] or "").split(",") if i.isdecimal()}
        if ctx.author.id != ctx.guild.owner_id:  # nobody can hand out roles at or above their own
            if any((role := ctx.guild.get_role(int(i))) and role >= ctx.author.top_role for i in ids):
                return await ctx.send("❌ Some of those roles aren't below yours. Ask the owner.", ephemeral=True)
        await ctx.defer()
        count = await self.give_back(user, ids, f"Restored by {ctx.author}")
        await self.bot.db.execute(
            "DELETE FROM stripped_roles WHERE guild_id = ? AND user_id = ?", (ctx.guild.id, user.id))
        case = await self.record(ctx, "role_add", user, "Restored stripped roles")
        await ctx.send(f"✅ Restored {count} roles to {user.mention}{case}.")

    # ========== CHANNEL MUTE ==========
    async def channel_mute_row(self, channel_id: int, user_id: int):
        return await self.bot.db.fetchone(
            "SELECT release_at FROM channel_mutes WHERE channel_id = ? AND user_id = ?", (channel_id, user_id))

    @commands.hybrid_command()
    @commands.bot_has_permissions(manage_channels=True, manage_roles=True)
    @allowed("cmute", "manage_channels")
    async def cmute(self, ctx, user: discord.Member, duration: Optional[Duration] = None, *, reason: str = "No reason"):
        """Mute someone in this channel only."""
        if not await self.check_target(ctx, user, "mute", "immune_mute"):
            return
        await change_overwrite(ctx.channel, user, f"{ctx.author}: {reason}", send_messages=False)
        await self.bot.db.execute(
            "INSERT OR REPLACE INTO channel_mutes (channel_id, user_id, release_at) VALUES (?, ?, ?)",
            (ctx.channel.id, user.id, later(duration)))
        case = await self.record(ctx, "channel_mute", user, reason, pretty(duration))
        await ctx.send(f"🔇 Muted {user.mention} here for {pretty(duration)}{case}.")

    @commands.hybrid_command()
    @commands.bot_has_permissions(manage_channels=True, manage_roles=True)
    @allowed("cunmute", "manage_channels")
    async def cunmute(self, ctx, user: discord.Member):
        """Unmute someone in this channel."""
        if not await self.channel_mute_row(ctx.channel.id, user.id):
            return await ctx.send("❌ They aren't muted here.", ephemeral=True)
        await self.end_channel_mute({"channel_id": ctx.channel.id, "user_id": user.id})
        case = await self.record(ctx, "channel_unmute", user)
        await ctx.send(f"✅ Unmuted {user.mention}{case}.")

    @commands.hybrid_command()
    @allowed("cmuteinfo", "manage_channels")
    async def cmuteinfo(self, ctx, user: discord.Member):
        """Check whether someone is muted here."""
        row = await self.channel_mute_row(ctx.channel.id, user.id)
        await ctx.send(f"{user.mention}: {self.until(row) if row else 'not muted here'}", ephemeral=True)

    def until(self, row) -> str:
        if not row["release_at"]:
            return "muted permanently"
        when = datetime.fromisoformat(row["release_at"]).replace(tzinfo=timezone.utc)
        return f"muted until {discord.utils.format_dt(when)}"

    @commands.hybrid_command()
    @allowed("cmutelist", "manage_channels")
    async def cmutelist(self, ctx):
        """List everyone muted here."""
        rows = await self.bot.db.fetchall(
            "SELECT user_id, release_at FROM channel_mutes WHERE channel_id = ?", (ctx.channel.id,))
        lines = [f"• <@{r['user_id']}>: {self.until(r)}" for r in rows]
        await ctx.send(("\n".join(lines) or "Nobody is muted here.")[:2000], ephemeral=True)

    # ========== JAIL ==========
    @commands.hybrid_command()
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(administrator=True)
    async def modsetup(self, ctx):
        """Create the jail and mute roles and the jail channel."""
        await ctx.defer()
        guild = ctx.guild
        config = await self.config(guild.id)
        roles = {}
        for column, name in (("muted_role_id", "Reaction Muted"), ("image_muted_role_id", "Image Muted"),
                             ("jail_role_id", "Jailed")):
            role = guild.get_role(config.get(column) or 0) or discord.utils.get(guild.roles, name=name)
            roles[column] = role or await guild.create_role(name=name, reason="Mod setup")

        jail = guild.get_channel(config.get("jail_channel_id") or 0) \
            or discord.utils.get(guild.text_channels, name="jail")
        if not jail:
            jail = await guild.create_text_channel("jail", reason="Mod setup", overwrites={
                guild.default_role: discord.PermissionOverwrite(view_channel=False),
                roles["jail_role_id"]: discord.PermissionOverwrite(view_channel=True, send_messages=True),
                guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True)})

        failed = 0
        for channel in guild.channels:
            for column, role in roles.items():
                if channel.id == jail.id and column == "jail_role_id":
                    continue
                try:
                    await change_overwrite(channel, role, "Mod setup", **RESTRICTIONS[column])
                except discord.HTTPException:
                    failed += 1

        await self.bot.db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)", (guild.id,))
        await self.bot.db.execute(
            "UPDATE guild_config SET muted_role_id = ?, image_muted_role_id = ?, jail_role_id = ?, "
            "jail_channel_id = ? WHERE guild_id = ?",
            (roles["muted_role_id"].id, roles["image_muted_role_id"].id, roles["jail_role_id"].id,
             jail.id, guild.id))
        note = f" {failed} permission updates failed." if failed else ""
        await ctx.send(f"✅ Moderation is set up. Jail channel: {jail.mention}.{note}")

    @commands.hybrid_command()
    @commands.bot_has_permissions(manage_roles=True)
    @allowed("jail", "manage_roles")
    async def jail(self, ctx, user: discord.Member, duration: Optional[Duration] = None, *, reason: str = "No reason"):
        """Restrict someone to the jail channel."""
        if not await self.check_target(ctx, user, "jail", "bypass_jail"):
            return
        config = await self.config(ctx.guild.id)
        role = ctx.guild.get_role(config.get("jail_role_id") or 0)
        if not bot_can_give(role):
            return await ctx.send("❌ Run `modsetup` first, and keep my role above the Jailed role.", ephemeral=True)
        if role in user.roles:
            return await ctx.send("❌ They're already jailed.", ephemeral=True)
        await ctx.defer()

        if config.get("strip_roles_on_jail"):
            taken = [r for r in user.roles if bot_can_give(r)]
            for r in taken:
                await self.bot.db.execute(
                    "INSERT OR IGNORE INTO jailed_roles (user_id, guild_id, role_id) VALUES (?, ?, ?)",
                    (user.id, ctx.guild.id, r.id))
            if taken:
                await user.remove_roles(*taken, reason="Jailed")
        await user.add_roles(role, reason=f"Jailed by {ctx.author}: {reason}")
        await self.bot.db.execute(
            "INSERT INTO jailed_users (guild_id, user_id, moderator_id, reason, release_at, jail_role_id, "
            "jail_channel_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (ctx.guild.id, user.id, ctx.author.id, reason, later(duration), role.id, config.get("jail_channel_id")))
        if user.voice:
            try:
                await user.move_to(None)
            except discord.HTTPException:
                pass
        await self.notify(user, f"🔒 You were jailed in **{ctx.guild.name}** ({pretty(duration)}): {reason}")
        case = await self.record(ctx, "jail", user, reason, pretty(duration))
        await ctx.send(f"🔒 Jailed {user.mention} for {pretty(duration)}{case}.")

    @commands.hybrid_command()
    @commands.bot_has_permissions(manage_roles=True)
    @allowed("unjail", "manage_roles")
    async def unjail(self, ctx, user: discord.Member):
        """Release someone from jail."""
        row = await self.bot.db.fetchone(
            "SELECT id FROM jailed_users WHERE user_id = ? AND guild_id = ?", (user.id, ctx.guild.id))
        config = await self.config(ctx.guild.id)
        role = ctx.guild.get_role(config.get("jail_role_id") or 0)
        if not row and role not in user.roles:
            return await ctx.send("❌ They aren't jailed.", ephemeral=True)
        await ctx.defer()
        await self.release(user, f"Unjailed by {ctx.author}")
        await self.notify(user, f"✅ You were released from jail in **{ctx.guild.name}**.")
        case = await self.record(ctx, "unjail", user)
        await ctx.send(f"✅ Released {user.mention}{case}.")

    @commands.hybrid_command()
    @commands.has_permissions(administrator=True)
    async def jailtoggle(self, ctx):
        """Choose whether jailing also removes all roles."""
        new = 0 if (await self.config(ctx.guild.id)).get("strip_roles_on_jail") else 1
        await self.bot.db.execute(
            "INSERT INTO guild_config (guild_id, strip_roles_on_jail) VALUES (?, ?) "
            "ON CONFLICT(guild_id) DO UPDATE SET strip_roles_on_jail = excluded.strip_roles_on_jail",
            (ctx.guild.id, new))
        await ctx.send(f"✅ Removing roles on jail: **{'on' if new else 'off'}**")

    # ========== ROLE MUTES ==========
    async def toggle_role(self, ctx, user, column: str, give: bool, action: str, reason: str):
        if give and not await self.check_target(ctx, user, "mute", "immune_mute"):
            return
        role = ctx.guild.get_role((await self.config(ctx.guild.id)).get(column) or 0)
        if not bot_can_give(role):
            return await ctx.send("❌ Run `modsetup` first, and keep my role above the mute roles.", ephemeral=True)
        if (role in user.roles) == give:
            return await ctx.send(f"❌ They're {'already' if give else 'not'} muted that way.", ephemeral=True)
        change = user.add_roles if give else user.remove_roles
        await change(role, reason=f"{ctx.author}: {reason}")
        case = await self.record(ctx, action, user, reason)
        await ctx.send(f"✅ {'Muted' if give else 'Unmuted'} {user.mention}{case}.")

    @commands.hybrid_command()
    @commands.bot_has_permissions(manage_roles=True)
    @allowed("rmute", "manage_roles")
    async def rmute(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        """Stop someone sending messages and reactions."""
        await self.toggle_role(ctx, user, "muted_role_id", True, "rmute", reason)

    @commands.hybrid_command()
    @commands.bot_has_permissions(manage_roles=True)
    @allowed("unrmute", "manage_roles")
    async def unrmute(self, ctx, user: discord.Member):
        """Remove a reaction mute."""
        await self.toggle_role(ctx, user, "muted_role_id", False, "unmute", "Unmuted")

    @commands.hybrid_command()
    @commands.bot_has_permissions(manage_roles=True)
    @allowed("imute", "manage_roles")
    async def imute(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        """Stop someone posting images and embeds."""
        await self.toggle_role(ctx, user, "image_muted_role_id", True, "imute", reason)

    @commands.hybrid_command()
    @commands.bot_has_permissions(manage_roles=True)
    @allowed("unimute", "manage_roles")
    async def unimute(self, ctx, user: discord.Member):
        """Remove an image mute."""
        await self.toggle_role(ctx, user, "image_muted_role_id", False, "unmute", "Unmuted")

    # ========== BAN, KICK, TIMEOUT ==========
    @commands.hybrid_command()
    @commands.bot_has_permissions(ban_members=True)
    @allowed("ban", "ban_members")
    async def ban(self, ctx, user: Target, *, reason: str = "No reason"):
        """Ban someone, even if they already left."""
        if not await self.check_target(ctx, user, "ban", "immune_ban"):
            return
        if isinstance(user, discord.Member):
            await self.notify(user, f"🔨 You were banned from **{ctx.guild.name}**: {reason}")
        await ctx.guild.ban(user, reason=f"{ctx.author}: {reason}"[:512])
        case = await self.record(ctx, "ban", user, reason)
        await ctx.send(f"🔨 Banned {user.mention}{case}.")

    @commands.hybrid_command()
    @commands.bot_has_permissions(ban_members=True)
    @allowed("ban", "ban_members")
    async def unban(self, ctx, user: discord.User, *, reason: str = "No reason"):
        """Unban someone by ID."""
        if await self.bot.db.fetchone("SELECT 1 FROM hardbans WHERE user_id = ? AND guild_id = ?",
                                      (user.id, ctx.guild.id)):
            return await ctx.send("❌ They're hardbanned. An administrator can use `unhardban`.", ephemeral=True)
        try:
            await ctx.guild.unban(user, reason=f"{ctx.author}: {reason}"[:512])
        except discord.NotFound:
            return await ctx.send("❌ They aren't banned.", ephemeral=True)
        case = await self.record(ctx, "unban", user, reason)
        await ctx.send(f"✅ Unbanned {user.mention}{case}.")

    @commands.hybrid_command()
    @commands.bot_has_permissions(ban_members=True)
    @allowed("softban", "ban_members")
    async def softban(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        """Kick and delete their last week of messages."""
        if not await self.check_target(ctx, user, "softban", "immune_ban"):
            return
        await ctx.guild.ban(user, reason=f"{ctx.author}: {reason}"[:512], delete_message_seconds=604800)
        await ctx.guild.unban(user, reason="Softban")
        case = await self.record(ctx, "softban", user, reason)
        await ctx.send(f"✅ Softbanned {user.mention}{case}.")

    @commands.hybrid_command()
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(ban_members=True)
    async def hardban(self, ctx, user: Target, *, reason: str = "No reason"):
        """Ban permanently: they're re-banned if unbanned and rejoin."""
        if not await self.check_target(ctx, user, "hardban", "immune_ban"):
            return
        await ctx.guild.ban(user, reason=f"Hardban by {ctx.author}: {reason}"[:512], delete_message_seconds=604800)
        await self.bot.db.execute(
            "INSERT OR REPLACE INTO hardbans (user_id, guild_id, reason, moderator_id) VALUES (?, ?, ?, ?)",
            (user.id, ctx.guild.id, reason, ctx.author.id))
        case = await self.record(ctx, "hardban", user, reason)
        await ctx.send(f"🔨 Hardbanned {user.mention}{case}.")

    @commands.hybrid_command()
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(ban_members=True)
    async def unhardban(self, ctx, user: discord.User):
        """Lift a hardban and unban."""
        removed = await self.bot.db.execute(
            "DELETE FROM hardbans WHERE user_id = ? AND guild_id = ?", (user.id, ctx.guild.id))
        if not removed.rowcount:
            return await ctx.send("❌ They aren't hardbanned.", ephemeral=True)
        try:
            await ctx.guild.unban(user, reason=f"Hardban lifted by {ctx.author}")
        except discord.NotFound:
            pass
        case = await self.record(ctx, "unban", user, "Hardban lifted")
        await ctx.send(f"✅ Hardban lifted for {user.mention}{case}.")

    @commands.hybrid_command()
    @commands.bot_has_permissions(kick_members=True)
    @allowed("kick", "kick_members")
    async def kick(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        """Kick someone."""
        if not await self.check_target(ctx, user, "kick", "immune_kick"):
            return
        await self.notify(user, f"👢 You were kicked from **{ctx.guild.name}**: {reason}")
        await user.kick(reason=f"{ctx.author}: {reason}"[:512])
        case = await self.record(ctx, "kick", user, reason)
        await ctx.send(f"👢 Kicked {user.mention}{case}.")

    @commands.hybrid_command()
    @commands.bot_has_permissions(moderate_members=True)
    @allowed("timeout", "moderate_members")
    async def timeout(self, ctx, user: discord.Member, duration: Optional[Duration] = None, *, reason: str = "No reason"):
        """Use Discord's timeout (default 1 hour, max 28 days)."""
        seconds = duration or 3600
        if seconds > MAX_TIMEOUT:
            return await ctx.send("❌ Timeouts can't be longer than 28 days.", ephemeral=True)
        if not await self.check_target(ctx, user, "timeout", "immune_mute"):
            return
        await user.timeout(timedelta(seconds=seconds), reason=f"{ctx.author}: {reason}"[:512])
        case = await self.record(ctx, "timeout", user, reason, pretty(seconds))
        await ctx.send(f"🔇 Timed out {user.mention} for {pretty(seconds)}{case}.")

    @commands.hybrid_command()
    @commands.bot_has_permissions(moderate_members=True)
    @allowed("unmute", "moderate_members")
    async def unmute(self, ctx, user: discord.Member):
        """End a timeout."""
        if not user.is_timed_out():
            return await ctx.send("❌ They aren't timed out.", ephemeral=True)
        await user.timeout(None, reason=f"Unmuted by {ctx.author}")
        case = await self.record(ctx, "unmute", user)
        await ctx.send(f"✅ Unmuted {user.mention}{case}.")

    # ========== WARNINGS ==========
    @commands.hybrid_command()
    @allowed("warn", "manage_messages")
    async def warn(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        """Warn someone. Can trigger an automatic punishment (see warnaction)."""
        if not await self.check_target(ctx, user, "warn", "immune_warn"):
            return
        key = (ctx.guild.id, user.id)
        await self.bot.db.execute(
            "INSERT INTO warnings (guild_id, user_id, moderator_id, reason) VALUES (?, ?, ?, ?)",
            (*key, ctx.author.id, reason))
        count = await self.bot.db.count("warnings", "guild_id = ? AND user_id = ?", key)
        await self.notify(user, f"⚠️ You were warned in **{ctx.guild.name}**: {reason}")
        case = await self.record(ctx, "warn", user, reason)
        extra = await self.escalate(ctx, user, count)
        await ctx.send(f"⚠️ Warned {user.mention}. Warnings: {count}{case}.{extra}")

    async def escalate(self, ctx, user, count: int) -> str:
        rule = await self.bot.db.fetchone(
            "SELECT action, duration FROM warn_thresholds WHERE guild_id = ? AND warn_count = ?",
            (ctx.guild.id, count))
        if not rule:
            return ""
        reason = f"Reached {count} warnings"
        seconds = min(int(rule["duration"] or 3600), MAX_TIMEOUT)
        try:
            if rule["action"] == "timeout":
                await user.timeout(timedelta(seconds=seconds), reason=reason)
            elif rule["action"] == "kick":
                await user.kick(reason=reason)
            elif rule["action"] == "ban":
                await user.ban(reason=reason)
        except discord.HTTPException:
            return f" I couldn't apply the automatic {rule['action']}."
        await self.record(ctx, rule["action"], user, reason,
                          pretty(seconds) if rule["action"] == "timeout" else None)
        return f" Automatic {rule['action']} applied."

    @commands.hybrid_command()
    @commands.has_permissions(administrator=True)
    async def warnaction(self, ctx, count: int, action: str.lower, duration: Optional[Duration] = None):
        """Punish automatically at a warning count: warnaction 3 timeout 1h (or kick, ban, none)."""
        if not 1 <= count <= 100 or action not in ("timeout", "kick", "ban", "none"):
            return await ctx.send("❌ Example: `warnaction 3 timeout 1h`. Actions: timeout, kick, ban, none.",
                                  ephemeral=True)
        if action == "none":
            await self.bot.db.execute(
                "DELETE FROM warn_thresholds WHERE guild_id = ? AND warn_count = ?", (ctx.guild.id, count))
        else:
            await self.bot.db.execute(
                "INSERT OR REPLACE INTO warn_thresholds (guild_id, warn_count, action, duration) VALUES (?,?,?,?)",
                (ctx.guild.id, count, action, duration))
        await ctx.send(f"✅ At {count} warnings: {action}.")

    @commands.hybrid_command()
    @allowed("warnings", "manage_messages")
    async def warnings(self, ctx, user: discord.User):
        """See someone's warnings."""
        rows = await self.bot.db.fetchall(
            "SELECT reason, moderator_id, timestamp FROM warnings WHERE guild_id = ? AND user_id = ? "
            "ORDER BY id DESC", (ctx.guild.id, user.id))
        if not rows:
            return await ctx.send(f"✅ {user} has no warnings.", ephemeral=True)
        lines = [f"**{i}.** {r['reason'][:100]} · <@{r['moderator_id']}> · {r['timestamp'][:10]}"
                 for i, r in enumerate(rows[:10], 1)]
        embed = discord.Embed(title=f"⚠️ Warnings for {user}", description="\n".join(lines), color=Colors.WARNING)
        embed.set_footer(text=f"Total: {len(rows)}")
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command()
    @allowed("clearwarns", "manage_messages")
    async def clearwarns(self, ctx, user: discord.Member):
        """Remove someone's warnings."""
        if user.id == ctx.author.id and ctx.author.id != ctx.guild.owner_id:
            return await ctx.send("❌ You can't clear your own warnings.", ephemeral=True)
        await self.bot.db.execute(
            "DELETE FROM warnings WHERE guild_id = ? AND user_id = ?", (ctx.guild.id, user.id))
        await ctx.send(f"✅ Cleared warnings for {user.mention}.")

    # ========== CHANNELS ==========
    @commands.hybrid_command()
    @commands.bot_has_permissions(manage_channels=True, manage_roles=True)
    @allowed("lock", "manage_channels")
    async def lock(self, ctx, channel: discord.TextChannel = None):
        """Stop members sending messages in a channel."""
        channel = channel or ctx.channel
        await change_overwrite(channel, ctx.guild.default_role, f"Locked by {ctx.author}", send_messages=False)
        await ctx.send(f"🔒 Locked {channel.mention}")

    @commands.hybrid_command()
    @commands.bot_has_permissions(manage_channels=True, manage_roles=True)
    @allowed("unlock", "manage_channels")
    async def unlock(self, ctx, channel: discord.TextChannel = None):
        """Reopen a locked channel."""
        channel = channel or ctx.channel
        await change_overwrite(channel, ctx.guild.default_role, f"Unlocked by {ctx.author}", send_messages=None)
        await ctx.send(f"🔓 Unlocked {channel.mention}")

    @commands.hybrid_command()
    @commands.bot_has_permissions(manage_channels=True)
    @allowed("slowmode", "manage_channels")
    async def slowmode(self, ctx, seconds: int):
        """Set slowmode (0 to 21600 seconds)."""
        if not 0 <= seconds <= 21600:
            return await ctx.send("❌ Choose 0 to 21600.", ephemeral=True)
        await ctx.channel.edit(slowmode_delay=seconds)
        await ctx.send(f"✅ Slowmode: {seconds} seconds.")


async def setup(bot: commands.Bot):
    await bot.add_cog(Moderation(bot))
