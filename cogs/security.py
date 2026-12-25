import asyncio
import json
import time

import discord
from discord.ext import commands

from cogs.moderation import DANGEROUS, change_overwrite
from config import Colors
from utils.checks import has_fake_permission

WINDOW = 60  # seconds
Action = discord.AuditLogAction
WATCHED = {
    Action.ban: "bans", Action.kick: "kicks", Action.member_prune: "member prune",
    Action.channel_delete: "channel deletes", Action.channel_create: "channel creates",
    Action.role_delete: "role deletes", Action.role_create: "role creates",
    Action.webhook_create: "webhook creates",
}
PUNISHMENTS = ("strip", "kick", "ban", "none")
LOCKED = ("send_messages", "send_messages_in_threads")


class Security(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.history = {}  # (guild_id, user_id) -> [(time, action, target)]
        self.deleted = {}  # channel/role id -> (time, object, member ids)
        self.tripped = {}  # (guild_id, user_id) -> time

    # ========== DATA ==========
    async def setting(self, guild_id: int, name: str, default: str = "") -> str:
        row = await self.bot.db.fetchone(
            "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = ?", (guild_id, name))
        return row["value"] if row and row["value"] else default

    async def save(self, guild_id: int, name: str, value: str):
        await self.bot.db.execute(
            "INSERT INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, setting) DO UPDATE SET value = excluded.value", (guild_id, name, value))

    async def enabled(self, guild_id: int) -> bool:
        row = await self.bot.db.fetchone("SELECT raid_mode FROM guild_config WHERE guild_id = ?", (guild_id,))
        return bool(row and row["raid_mode"])

    async def threshold(self, guild_id: int) -> int:
        value = await self.setting(guild_id, "raid_threshold")
        return int(value) if value.isdecimal() else 5

    async def trusted(self, guild_id: int) -> set:
        ids = await self.setting(guild_id, "antinuke_trusted") or await self.setting(guild_id, "whitelist_user")
        return {int(i) for i in ids.split(",") if i.isdecimal()}

    async def record(self, guild_id: int, user_id: int, text: str):
        await self.bot.db.execute(
            "INSERT INTO security_logs (guild_id, user_id, action) VALUES (?, ?, ?)", (guild_id, user_id, text))

    # ========== DETECTION ==========
    def remember(self, item, member_ids=()):
        now = time.monotonic()
        self.deleted = {k: v for k, v in self.deleted.items() if now - v[0] < 600}
        self.deleted[item.id] = (now, item, list(member_ids))

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        self.remember(channel)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role):
        self.remember(role, [m.id for m in role.members])

    @commands.Cog.listener()
    async def on_audit_log_entry_create(self, entry):
        """Discord tells us who did it, so only that person is counted and punished."""
        guild, user_id = entry.guild, entry.user_id
        if entry.action not in WATCHED or user_id in (None, self.bot.user.id, guild.owner_id):
            return
        if not await self.enabled(guild.id) or user_id in await self.trusted(guild.id):
            return

        now, key = time.monotonic(), (guild.id, user_id)
        history = [h for h in self.history.get(key, []) if now - h[0] < WINDOW]
        history.append((now, entry.action, getattr(entry.target, "id", None)))
        self.history[key] = history

        if now - self.tripped.get(key, -WINDOW) < WINDOW:  # still attacking: keep undoing
            return await self.undo(guild, [history[-1]])

        count = sum(1 for h in history if h[1] == entry.action)
        if entry.action != Action.member_prune and count < await self.threshold(guild.id):
            return

        member = guild.get_member(user_id)
        if member is None:
            try:
                member = await guild.fetch_member(user_id)
            except discord.HTTPException:
                member = None
        if member and await has_fake_permission(self.bot, member, guild, "bypass_antinuke"):
            return

        self.tripped[key] = now
        punishment = await self.setting(guild.id, "raid_punishment", "strip")
        result = await self.punish(guild, user_id, member, punishment)
        undone = await self.undo(guild, history) if punishment != "none" else 0
        text = f"{count} {WATCHED[entry.action]} in {WINDOW}s. {result}. Undid {undone or 0} change(s)."
        await self.record(guild.id, user_id, text)
        await self.alert(guild, f"<@{user_id}>: {text}")

    async def punish(self, guild, user_id, member, punishment: str) -> str:
        if punishment == "none":
            return "Alert only"
        reason = "Anti-nuke: too many destructive actions"
        try:
            if punishment == "ban":
                await guild.ban(discord.Object(user_id), reason=reason)
                return "Banned"
            if member is None:
                return "They already left"
            if punishment == "strip":
                roles = [r for r in member.roles
                         if not r.is_default() and not r.managed and r < guild.me.top_role
                         and any(getattr(r.permissions, p, False) for p in DANGEROUS)]
                if roles:
                    await member.remove_roles(*roles, reason=reason)
                if not member.bot:
                    return f"Removed {len(roles)} staff role(s)" if roles else "No removable staff roles"
            await member.kick(reason=reason)  # a bot's own role can't be removed
            return "Kicked"
        except discord.HTTPException:
            return "⚠️ I couldn't punish them (move my role higher)"

    async def undo(self, guild, history) -> int:
        """Unban people and recreate deleted channels and roles."""
        if await self.setting(guild.id, "raid_punishment", "strip") == "none":
            return 0
        await asyncio.sleep(2)  # let the delete events arrive
        # categories first, so their channels have somewhere to go back to
        history = sorted(history, key=lambda h: not isinstance(
            self.deleted.get(h[2], (0, None))[1], discord.CategoryChannel))
        done, categories = 0, {}
        for _, action, target in history:
            try:
                if action == Action.ban:
                    await guild.unban(discord.Object(target), reason="Anti-nuke rollback")
                elif action in (Action.channel_delete, Action.role_delete) and target in self.deleted:
                    _, item, member_ids = self.deleted.pop(target)
                    if isinstance(item, discord.Role):
                        await self.restore_role(guild, item, member_ids)
                    else:
                        new = await item.clone(reason="Anti-nuke rollback")
                        if isinstance(item, discord.CategoryChannel):
                            categories[item.id] = new
                        elif item.category_id in categories:
                            await new.edit(category=categories[item.category_id])
                else:
                    continue
                done += 1
            except discord.HTTPException as e:
                print(f"Anti-nuke rollback failed: {e}")
        return done

    async def restore_role(self, guild, old, member_ids):
        if old.managed:
            return
        mine = guild.me.guild_permissions.value
        role = await guild.create_role(
            name=old.name, colour=old.colour, hoist=old.hoist, mentionable=old.mentionable,
            permissions=discord.Permissions(old.permissions.value & mine), reason="Anti-nuke rollback")
        for member_id in member_ids:
            member = guild.get_member(member_id)
            if member:
                try:
                    await member.add_roles(role, reason="Anti-nuke rollback")
                except discord.HTTPException:
                    pass

    async def alert(self, guild, text: str):
        embed = discord.Embed(title="🛡️ Anti-nuke triggered", description=text[:4000], color=Colors.ERROR)
        if guild.owner:
            try:
                await guild.owner.send(f"Server: **{guild.name}**", embed=embed)
            except discord.HTTPException:
                pass
        await self.bot.logging.log_event(guild, "SECURITY", text, color=Colors.ERROR, kind="mod")

    # ========== COMMANDS ==========
    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        if not ctx.author.guild_permissions.administrator:
            raise commands.MissingPermissions(["administrator"])
        return True

    async def owner_only(self, ctx) -> bool:
        """A stolen admin account must not be able to switch protection off."""
        if ctx.author.id == ctx.guild.owner_id:
            return True
        await ctx.send("❌ Only the server owner can change anti-nuke settings.", ephemeral=True)
        return False

    @commands.hybrid_group(name="antinuke", aliases=["an"], fallback="status")
    async def antinuke(self, ctx):
        """Show anti-nuke status."""
        gid = ctx.guild.id
        on = await self.enabled(gid)
        embed = discord.Embed(title="🛡️ Anti-nuke", color=Colors.PRIMARY, description=(
            f"**{'On' if on else 'Off'}**\n"
            f"Trips at {await self.threshold(gid)} of one action in {WINDOW}s by one person\n"
            f"Punishment: **{await self.setting(gid, 'raid_punishment', 'strip')}**\n"
            f"Trusted: {' '.join(f'<@{i}>' for i in await self.trusted(gid)) or 'only the owner'}"))
        missing = [n for n in ("view_audit_log", "manage_roles", "manage_channels", "ban_members", "kick_members")
                   if not getattr(ctx.guild.me.guild_permissions, n)]
        if missing:
            embed.add_field(name="⚠️ I'm missing permissions", value=", ".join(missing), inline=False)
        embed.set_footer(text="Put my role above your staff roles, or I can't stop them.")
        await ctx.send(embed=embed, ephemeral=True)

    async def switch(self, ctx, on: bool):
        if not await self.owner_only(ctx):
            return
        await self.bot.db.execute(
            "INSERT INTO guild_config (guild_id, raid_mode) VALUES (?, ?) "
            "ON CONFLICT(guild_id) DO UPDATE SET raid_mode = excluded.raid_mode", (ctx.guild.id, int(on)))
        await ctx.send(f"✅ Anti-nuke is now **{'on' if on else 'off'}**.", ephemeral=True)

    @antinuke.command(name="on")
    async def on(self, ctx):
        """Turn anti-nuke on."""
        await self.switch(ctx, True)

    @antinuke.command(name="off")
    async def off(self, ctx):
        """Turn anti-nuke off."""
        await self.switch(ctx, False)

    @antinuke.command(name="threshold")
    async def set_threshold(self, ctx, count: commands.Range[int, 2, 20]):
        """How many of one action in a minute trips it."""
        if await self.owner_only(ctx):
            await self.save(ctx.guild.id, "raid_threshold", str(count))
            await ctx.send(f"✅ Threshold set to {count}.", ephemeral=True)

    @antinuke.command(name="punish")
    async def set_punishment(self, ctx, action: str):
        """strip, kick, ban, or none (alert only, no rollback)."""
        if action.lower() not in PUNISHMENTS:
            return await ctx.send("❌ Choose strip, kick, ban or none.", ephemeral=True)
        if await self.owner_only(ctx):
            await self.save(ctx.guild.id, "raid_punishment", action.lower())
            await ctx.send(f"✅ Punishment set to **{action.lower()}**.", ephemeral=True)

    @antinuke.command(name="trust")
    async def trust(self, ctx, member: discord.Member):
        """Add or remove a trusted member or bot."""
        if not await self.owner_only(ctx):
            return
        ids = await self.trusted(ctx.guild.id)
        ids ^= {member.id}
        # "0" keeps an emptied list from falling back to the old whitelist
        await self.save(ctx.guild.id, "antinuke_trusted", ",".join(map(str, ids)) or "0")
        state = "now trusted" if member.id in ids else "no longer trusted"
        await ctx.send(f"✅ {member.mention} is {state}.", ephemeral=True,
                       allowed_mentions=discord.AllowedMentions.none())

    @antinuke.command(name="logs")
    async def logs(self, ctx):
        """Show recent security events."""
        rows = await self.bot.db.fetchall(
            "SELECT user_id, action, timestamp FROM security_logs WHERE guild_id = ? ORDER BY id DESC LIMIT 10",
            (ctx.guild.id,))
        lines = [f"`{str(r['timestamp'])[:16]}` " + (f"<@{r['user_id']}> " if r["user_id"] else "")
                 + r["action"][:150] for r in rows]
        await ctx.send(("\n".join(lines) or "No security events.")[:2000], ephemeral=True,
                       allowed_mentions=discord.AllowedMentions.none())

    @antinuke.command(name="lockdown")
    async def lockdown(self, ctx):
        """Stop everyone talking, remembering how each channel was."""
        await ctx.defer(ephemeral=True)
        saved = json.loads(await self.setting(ctx.guild.id, "lockdown_state", "{}"))
        everyone = ctx.guild.default_role
        for channel in ctx.guild.text_channels:
            current = channel.overwrites_for(everyone)
            if str(channel.id) in saved or current.send_messages is False or current.view_channel is False:
                continue  # already read-only or private: leave it alone
            try:
                before = {p: getattr(current, p) for p in LOCKED}
                await change_overwrite(channel, everyone, f"Lockdown by {ctx.author}",
                                       **{p: False for p in LOCKED})
                saved[str(channel.id)] = before
            except discord.HTTPException:
                pass
        await self.save(ctx.guild.id, "lockdown_state", json.dumps(saved))
        await self.record(ctx.guild.id, ctx.author.id, "Locked the server")
        await ctx.send(f"🔒 {len(saved)} channels locked. Use `antinuke unlock` to undo.", ephemeral=True)

    @antinuke.command(name="unlock")
    async def unlock(self, ctx):
        """Undo a lockdown, restoring each channel as it was."""
        await ctx.defer(ephemeral=True)
        saved = json.loads(await self.setting(ctx.guild.id, "lockdown_state", "{}"))
        failed, count = {}, 0
        for channel_id, before in saved.items():
            channel = ctx.guild.get_channel(int(channel_id))
            if not channel:
                continue
            try:
                await change_overwrite(channel, ctx.guild.default_role, f"Unlock by {ctx.author}", **before)
                count += 1
            except discord.HTTPException:
                failed[channel_id] = before
        await self.save(ctx.guild.id, "lockdown_state", json.dumps(failed))
        await self.record(ctx.guild.id, ctx.author.id, "Unlocked the server")
        await ctx.send(f"🔓 Unlocked {count} channels.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Security(bot))
