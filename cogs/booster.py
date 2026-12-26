from typing import Optional

import discord
from discord.ext import commands

from config import Colors

DEFAULT_MESSAGE = "{user.mention} just boosted the server! Thank you!"


def parse_colour(text: str) -> Optional[discord.Colour]:
    try:
        value = int(str(text).lstrip("#"), 16)
    except ValueError:
        return None
    return discord.Colour(value) if 0 <= value <= 0xFFFFFF else None


class Booster(commands.Cog):
    """Thank boosters, give them a role, and let each make one of their own."""

    def __init__(self, bot):
        self.bot = bot

    async def config(self, guild_id: int) -> dict:
        return await self.bot.db.fetchone("SELECT * FROM booster_config WHERE guild_id = ?", (guild_id,)) or {}

    async def save(self, guild_id: int, column: str, value):
        """Change one setting without touching the others. Column names come from this file."""
        await self.bot.db.execute(
            f"INSERT INTO booster_config (guild_id, {column}) VALUES (?, ?) "
            f"ON CONFLICT(guild_id) DO UPDATE SET {column} = excluded.{column}", (guild_id, value))

    async def own_role(self, member) -> Optional[discord.Role]:
        rows = await self.bot.db.fetchall(
            "SELECT role_id FROM booster_roles WHERE guild_id = ? AND owner_id = ?", (member.guild.id, member.id))
        return next((r for r in (member.guild.get_role(row["role_id"]) for row in rows) if r), None)

    # ========== EVENTS ==========
    async def announce(self, member, config: dict, channel):
        guild = member.guild
        text = config.get("message") or DEFAULT_MESSAGE
        boosts = guild.premium_subscription_count or 0
        for key, value in {"{user.mention}": member.mention, "{user.name}": member.name, "{user}": member.mention,
                           "{server}": guild.name, "{boostcount}": boosts}.items():
            text = text.replace(key, str(value))
        embed = discord.Embed(title="🍃 New booster!", description=text[:4000],
                              colour=parse_colour(config.get("color") or "2d8a4e") or Colors.PRIMARY)
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text=f"Total boosts: {boosts}")
        await channel.send(embed=embed)

    async def remove_perks(self, member):
        """Take back the booster role and delete the personal role."""
        config = await self.config(member.guild.id)
        shared = member.guild.get_role(config.get("booster_role_id") or 0)
        personal = await self.own_role(member)
        try:
            if shared and shared in getattr(member, "roles", []) and member.guild.get_member(member.id):
                await member.remove_roles(shared, reason="Stopped boosting")
            if personal:
                await personal.delete(reason="Owner stopped boosting or left")
        except discord.HTTPException as e:
            return print(f"Could not remove booster perks for {member.id}: {e}")
        await self.bot.db.execute(
            "DELETE FROM booster_roles WHERE guild_id = ? AND owner_id = ?", (member.guild.id, member.id))

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        if before.premium_since and not after.premium_since:
            return await self.remove_perks(after)
        if before.premium_since or not after.premium_since:
            return
        config = await self.config(after.guild.id)
        if not config.get("enabled"):
            return
        role = after.guild.get_role(config.get("booster_role_id") or 0)
        try:
            if role and role not in after.roles:
                await after.add_roles(role, reason="Server booster")
            if channel := after.guild.get_channel(config.get("announce_channel") or 0):
                await self.announce(after, config, channel)
        except discord.HTTPException as e:
            print(f"Booster perks failed for {after.id}: {e}")

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        if member.premium_since:
            await self.remove_perks(member)

    # ========== ADMIN COMMANDS ==========
    @commands.hybrid_group(name="booster", aliases=["br"], fallback="status")
    @commands.guild_only()
    async def booster(self, ctx):
        """Show the booster settings."""
        config, p = await self.config(ctx.guild.id), ctx.clean_prefix
        channel, role, base = (config.get(k) for k in ("announce_channel", "booster_role_id", "base_role_id"))
        embed = discord.Embed(title="🍃 Boosters", color=Colors.PRIMARY, description=(
            f"Announcements: **{'on' if config.get('enabled') else 'off'}**\n"
            f"Channel: {f'<#{channel}>' if channel else 'not set'}\n"
            f"Booster role: {f'<@&{role}>' if role else 'not set'}\n"
            f"Personal roles go under: {f'<@&{base}>' if base else 'not set'}\n\n"
            f"Admins: `{p}booster setup #channel [role]`\nBoosters: `{p}boosterc <name> [#color]`"))
        await ctx.send(embed=embed, ephemeral=True)

    async def assignable(self, ctx, role: discord.Role) -> bool:
        if role.is_default() or role.managed or role >= ctx.guild.me.top_role:
            await ctx.send("❌ I can't give that role. Move my role above it.", ephemeral=True)
            return False
        if role.permissions.administrator or role.permissions.manage_guild or role.permissions.manage_roles:
            await ctx.send("❌ Don't give staff powers to boosters.", ephemeral=True)
            return False
        return True

    @booster.command(name="setup")
    @commands.has_permissions(administrator=True)
    async def setup_command(self, ctx, channel: discord.TextChannel, role: Optional[discord.Role] = None):
        """Set the channel (and optional role) and switch it on."""
        if role and not await self.assignable(ctx, role):
            return
        await self.save(ctx.guild.id, "announce_channel", channel.id)
        if role:
            await self.save(ctx.guild.id, "booster_role_id", role.id)
        await self.save(ctx.guild.id, "enabled", 1)
        await ctx.send(f"✅ Boosts will be announced in {channel.mention}.", ephemeral=True)

    @booster.command(name="enable")
    @commands.has_permissions(administrator=True)
    async def enable(self, ctx):
        """Turn booster perks on."""
        await self.save(ctx.guild.id, "enabled", 1)
        await ctx.send("✅ On.", ephemeral=True)

    @booster.command(name="disable")
    @commands.has_permissions(administrator=True)
    async def disable(self, ctx):
        """Turn booster perks off."""
        await self.save(ctx.guild.id, "enabled", 0)
        await ctx.send("✅ Off.", ephemeral=True)

    @booster.command(name="message")
    @commands.has_permissions(administrator=True)
    async def message(self, ctx, *, text: str):
        """Set the message: {user.mention} {user.name} {server} {boostcount}."""
        await self.save(ctx.guild.id, "message", text[:1500])
        await ctx.send("✅ Saved.", ephemeral=True)

    @booster.command(name="color")
    @commands.has_permissions(administrator=True)
    async def color(self, ctx, value: str):
        """Set the announcement color, like #2d8a4e."""
        if parse_colour(value) is None:
            return await ctx.send("❌ Colors look like `#2d8a4e`.", ephemeral=True)
        await self.save(ctx.guild.id, "color", value.lstrip("#"))
        await ctx.send("✅ Saved.", ephemeral=True)

    @booster.command(name="role")
    @commands.has_permissions(administrator=True)
    async def role(self, ctx, role: discord.Role):
        """The role every booster gets."""
        if await self.assignable(ctx, role):
            await self.save(ctx.guild.id, "booster_role_id", role.id)
            await ctx.send(f"✅ Boosters will get {role.name}.", ephemeral=True)

    @booster.command(name="baserole")
    @commands.has_permissions(administrator=True)
    async def baserole(self, ctx, role: discord.Role):
        """Personal booster roles are placed under this role."""
        await self.save(ctx.guild.id, "base_role_id", role.id)
        await ctx.send(f"✅ Personal roles will go under {role.name}.", ephemeral=True)

    @booster.command(name="test")
    @commands.has_permissions(administrator=True)
    async def test(self, ctx):
        """Preview the announcement here."""
        await self.announce(ctx.author, await self.config(ctx.guild.id), ctx.channel)
        if ctx.interaction:
            await ctx.send("✅ Sent.", ephemeral=True)

    # ========== PERSONAL ROLES ==========
    @commands.hybrid_command(name="boosterc", aliases=["brc", "boostcreate"])
    @commands.guild_only()
    @commands.bot_has_permissions(manage_roles=True)
    async def create(self, ctx, *, name: str):
        """Make or update your own role (boosters only). End with a #color."""
        if not ctx.author.premium_since:
            return await ctx.send("❌ Only server boosters can do this.", ephemeral=True)
        colour = None
        head, _, last = name.rpartition(" ")
        if head and last.startswith("#"):
            colour = parse_colour(last)
            if colour is None:
                return await ctx.send("❌ Colors look like `#2d8a4e`.", ephemeral=True)
            name = head
        name = name[:100]
        role = await self.own_role(ctx.author)
        changes = {"name": name, **({"colour": colour} if colour else {})}
        if role:
            await role.edit(**changes, reason=f"Updated by booster {ctx.author}")
        else:
            role = await ctx.guild.create_role(permissions=discord.Permissions.none(),
                                               reason=f"Personal role for {ctx.author}", **changes)
            await self.bot.db.execute(
                "INSERT INTO booster_roles (guild_id, role_id, owner_id, role_name) VALUES (?, ?, ?, ?)",
                (ctx.guild.id, role.id, ctx.author.id, name))
            base = ctx.guild.get_role((await self.config(ctx.guild.id)).get("base_role_id") or 0)
            if base and 1 < base.position <= ctx.guild.me.top_role.position:
                await role.edit(position=base.position - 1)
        if role not in ctx.author.roles:
            await ctx.author.add_roles(role, reason="Personal booster role")
        await ctx.send(f"✅ Your role is **{discord.utils.escape_markdown(name)}**.", ephemeral=True)

    @commands.hybrid_command(name="boosterlist", aliases=["brl", "boostlist"])
    @commands.guild_only()
    async def list_roles(self, ctx):
        """List personal booster roles."""
        rows = await self.bot.db.fetchall(
            "SELECT role_id, owner_id FROM booster_roles WHERE guild_id = ?", (ctx.guild.id,))
        lines = [f"<@&{r['role_id']}> — <@{r['owner_id']}>" for r in rows if ctx.guild.get_role(r["role_id"])]
        await ctx.send(("\n".join(lines) or "No personal booster roles.")[:2000], ephemeral=True,
                       allowed_mentions=discord.AllowedMentions.none())

    @commands.hybrid_command(name="boosterd", aliases=["brd", "boostdelete"])
    @commands.guild_only()
    async def delete(self, ctx, role: Optional[discord.Role] = None):
        """Delete your personal role (admins can name any)."""
        role = role or await self.own_role(ctx.author)
        row = role and await self.bot.db.fetchone(
            "SELECT owner_id FROM booster_roles WHERE role_id = ? AND guild_id = ?", (role.id, ctx.guild.id))
        if not row or (row["owner_id"] != ctx.author.id and not ctx.author.guild_permissions.administrator):
            return await ctx.send("❌ That isn't your booster role.", ephemeral=True)
        await role.delete(reason=f"Deleted by {ctx.author}")
        await self.bot.db.execute("DELETE FROM booster_roles WHERE role_id = ?", (role.id,))
        await ctx.send("✅ Deleted.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Booster(bot))
