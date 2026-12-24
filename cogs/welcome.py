from typing import Optional

import discord
from discord.ext import commands

from config import Colors

WEBHOOK_NAME = "wings-welcome"


class Welcome(commands.Cog):
    """Extra welcome system: leave messages, webhooks, greet channels and an auto role."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        if not ctx.author.guild_permissions.administrator:
            raise commands.MissingPermissions(["administrator"])
        return True

    # ========== HELPERS ==========
    def parse_message(self, text: str, member: discord.Member) -> str:
        guild = member.guild
        values = {
            "{user}": member.name, "{user.mention}": member.mention, "{user.name}": member.name,
            "{user.display_name}": member.display_name, "{user.id}": member.id, "{user.tag}": member,
            "{server}": guild.name, "{guild}": guild.name, "{server.id}": guild.id,
            "{membercount}": guild.member_count, "{member_count}": guild.member_count,
        }
        for key, value in values.items():
            text = text.replace(key, str(value))
        return text[:2000]

    async def config(self, guild_id: int) -> dict:
        return await self.bot.db.fetchone("SELECT * FROM welcome_config WHERE guild_id = ?", (guild_id,)) or {}

    async def save(self, guild_id: int, **values):
        """Change only the given settings. Column names come from this file, never from users."""
        columns = ", ".join(values)
        marks = ", ".join("?" * len(values))
        updates = ", ".join(f"{c} = excluded.{c}" for c in values)
        await self.bot.db.execute(
            f"INSERT INTO welcome_config (guild_id, {columns}) VALUES (?, {marks}) "
            f"ON CONFLICT(guild_id) DO UPDATE SET {updates}", (guild_id, *values.values()))

    async def deliver(self, channel, text: str, options: dict, delete_after: int = 0) -> bool:
        """Send normally or through a webhook, as configured."""
        delete_after = delete_after or None
        try:
            if not options.get("use_webhook"):
                await channel.send(text, delete_after=delete_after)
                return True
            webhook = discord.utils.get(await channel.webhooks(), name=WEBHOOK_NAME, user=self.bot.user)
            webhook = webhook or await channel.create_webhook(name=WEBHOOK_NAME)
            sent = await webhook.send(
                text, wait=True, username=options.get("webhook_name") or "WingsForMyself",
                avatar_url=options.get("webhook_avatar") or self.bot.user.display_avatar.url,
                allowed_mentions=self.bot.allowed_mentions)
            if delete_after:
                await sent.delete(delay=delete_after)
            return True
        except discord.HTTPException as e:
            print(f"Welcome message failed in #{channel}: {e}")
            return False

    # ========== LISTENERS ==========
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.bot:
            return
        config = await self.config(member.guild.id)
        if not config.get("enabled"):
            return

        role = member.guild.get_role(config.get("auto_role_id") or 0)
        if role and role < member.guild.me.top_role:
            try:
                await member.add_roles(role, reason="Auto role on join")
            except discord.HTTPException as e:
                print(f"Auto role failed: {e}")

        channel = member.guild.get_channel(config.get("welcome_channel") or 0)
        if channel:
            text = config.get("welcome_message") or "Welcome {user.mention} to {server}!"
            await self.deliver(channel, self.parse_message(text, member), config, config.get("selfdestruct") or 0)

        greets = await self.bot.db.fetchall(
            "SELECT * FROM welcome_greets WHERE guild_id = ?", (member.guild.id,))
        for greet in greets:
            channel = member.guild.get_channel(greet["channel_id"])
            if channel:
                await self.deliver(channel, self.parse_message(greet["message"], member), greet)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        if member.bot:
            return
        config = await self.config(member.guild.id)
        channel = member.guild.get_channel(config.get("leave_channel") or 0)
        if config.get("enabled") and channel:
            text = config.get("leave_message") or "{user.tag} left {server}."
            await self.deliver(channel, self.parse_message(text, member), config)

    # ========== COMMANDS ==========
    @commands.group(name="wel", aliases=["welcomesys"], invoke_without_command=True)
    async def wel(self, ctx):
        """Extra welcome system."""
        p = ctx.clean_prefix
        lines = ("enable | disable", "channel #channel", "message <text>", "leave #channel", "leavemsg <text>",
                 "webhook <name> [avatar url]", "selfdestruct <seconds>", "autorole @role", "test",
                 "greet add #channel <text>", "greet remove <id>", "greet list")
        await ctx.send(embed=discord.Embed(
            title="🍃 Welcome system", color=Colors.PRIMARY,
            description="\n".join(f"`{p}wel {line}`" for line in lines)))

    @wel.command(name="enable")
    async def wl_enable(self, ctx):
        await self.save(ctx.guild.id, enabled=1)
        await ctx.send("✅ Welcome system enabled.")

    @wel.command(name="disable")
    async def wl_disable(self, ctx):
        await self.save(ctx.guild.id, enabled=0)
        await ctx.send("✅ Welcome system disabled.")

    @wel.command(name="channel")
    async def wl_channel(self, ctx, channel: discord.TextChannel):
        await self.save(ctx.guild.id, welcome_channel=channel.id)
        await ctx.send(f"✅ Welcome channel set to {channel.mention}")

    @wel.command(name="leave")
    async def wl_leave(self, ctx, channel: discord.TextChannel):
        await self.save(ctx.guild.id, leave_channel=channel.id)
        await ctx.send(f"✅ Leave channel set to {channel.mention}")

    async def save_text(self, ctx, column: str, message: str):
        if len(message) > 500:
            return await ctx.send("❌ Message too long (max 500 characters).")
        await self.save(ctx.guild.id, **{column: message})
        await ctx.send("✅ Saved. Placeholders: `{user}` `{user.mention}` `{server}` `{membercount}`")

    @wel.command(name="message")
    async def wl_message(self, ctx, *, message: str):
        await self.save_text(ctx, "welcome_message", message)

    @wel.command(name="leavemsg")
    async def wl_leavemsg(self, ctx, *, message: str):
        await self.save_text(ctx, "leave_message", message)

    @wel.command(name="webhook")
    async def wl_webhook(self, ctx, name: str, avatar_url: Optional[str] = None):
        if len(name) > 80:
            return await ctx.send("❌ Webhook name too long (max 80 characters).")
        if avatar_url and not avatar_url.startswith("https://"):
            return await ctx.send("❌ The avatar must be an https:// link.")
        await self.save(ctx.guild.id, use_webhook=1, webhook_name=name, webhook_avatar=avatar_url)
        await ctx.send("✅ Webhook set.")

    @wel.command(name="selfdestruct")
    async def wl_selfdestruct(self, ctx, seconds: int):
        if not 0 <= seconds <= 300:
            return await ctx.send("❌ Choose 0 to 300 seconds.")
        await self.save(ctx.guild.id, selfdestruct=seconds)
        await ctx.send(f"✅ Welcome messages delete after {seconds} seconds." if seconds else "✅ Self-destruct off.")

    @wel.command(name="autorole")
    async def wl_autorole(self, ctx, role: discord.Role):
        if role.is_default() or role.managed or role >= ctx.guild.me.top_role:
            return await ctx.send("❌ I can't assign that role.")
        if ctx.author.id != ctx.guild.owner_id and role >= ctx.author.top_role:
            return await ctx.send("❌ That role is not below your own.")
        await self.save(ctx.guild.id, auto_role_id=role.id)
        await ctx.send(f"✅ Auto role set to **{role.name}**")

    @wel.command(name="test")
    async def wl_test(self, ctx):
        config = await self.config(ctx.guild.id)
        channel = ctx.guild.get_channel(config.get("welcome_channel") or 0)
        if not channel:
            return await ctx.send("❌ Welcome channel not set.")
        text = config.get("welcome_message") or "Welcome {user.mention} to {server}!"
        sent = await self.deliver(channel, self.parse_message(text, ctx.author), config)
        await ctx.send("✅ Test sent." if sent else "❌ Couldn't send. Check my permissions there.")

    @wel.group(name="greet", invoke_without_command=True)
    async def wl_greet(self, ctx):
        p = ctx.clean_prefix
        await ctx.send(f"`{p}wel greet add #channel <text>` · `{p}wel greet remove <id>` · `{p}wel greet list`")

    @wl_greet.command(name="add")
    async def greet_add(self, ctx, channel: discord.TextChannel, *, message: str):
        if len(message) > 500:
            return await ctx.send("❌ Message too long (max 500 characters).")
        cursor = await self.bot.db.execute(
            "INSERT INTO welcome_greets (guild_id, channel_id, message) VALUES (?, ?, ?)",
            (ctx.guild.id, channel.id, message))
        await ctx.send(f"✅ Greet #{cursor.lastrowid} added to {channel.mention}")

    @wl_greet.command(name="remove")
    async def greet_remove(self, ctx, greet_id: int):
        cursor = await self.bot.db.execute(
            "DELETE FROM welcome_greets WHERE id = ? AND guild_id = ?", (greet_id, ctx.guild.id))
        await ctx.send("✅ Removed." if cursor.rowcount else "❌ No greet with that ID.")

    @wl_greet.command(name="list")
    async def greet_list(self, ctx):
        greets = await self.bot.db.fetchall(
            "SELECT * FROM welcome_greets WHERE guild_id = ?", (ctx.guild.id,))
        if not greets:
            return await ctx.send("📋 No greets configured.")
        embed = discord.Embed(title="🍃 Greet channels", color=Colors.PRIMARY)
        for greet in greets[:25]:
            channel = ctx.guild.get_channel(greet["channel_id"])
            embed.add_field(name=f"ID {greet['id']}", inline=False, value=(
                f"{channel.mention if channel else 'Deleted channel'}: {greet['message'][:100]}"))
        await ctx.send(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(Welcome(bot))
