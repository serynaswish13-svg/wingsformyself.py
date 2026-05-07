import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from config import Colors

class Roles(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ========== WELCOME SYSTEM ==========
    @commands.hybrid_group(name="welcome", aliases=["welc"])
    @commands.has_permissions(manage_guild=True)
    async def welcome(self, ctx):
        """Configure welcome messages."""
        if ctx.invoked_subcommand is None:
            embed = EmbedBuilder.info(
                "Welcome Commands",
                "`,,welcome channel <#channel>` – Set welcome channel\n"
                "`,,welcome message <text>` – Set welcome message\n"
                "`,,welcome webhook <name> [avatar_url]` – Enable webhook greeting\n"
                "`,,welcome disable webhook` – Disable webhook greeting\n"
                "`,,welcome selfdestruct <seconds>` – Auto‑delete after X seconds (0 = off)\n"
                "`,,welcome test` – Preview the welcome message\n"
                "`,,welcome disable` – Turn off welcome messages"
            )
            await ctx.send(embed=embed, ephemeral=True)

    @welcome.command(name="channel")
    async def welcome_channel(self, ctx, channel: discord.TextChannel):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_config (guild_id, welcome_channel) VALUES (?, ?)",
            (ctx.guild.id, channel.id)
        )
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Welcome channel set", channel.mention))

    @welcome.command(name="message")
    async def welcome_message(self, ctx, *, message: str):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_config (guild_id, welcome_message) VALUES (?, ?)",
            (ctx.guild.id, message)
        )
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Welcome message set"))

    @welcome.command(name="webhook")
    async def welcome_webhook(self, ctx, webhook_name: str = None, avatar_url: str = None):
        if not webhook_name:
            return await ctx.invoke(self.welcome_disable_webhook)
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, channel_id, value) VALUES (?, 'welcome_webhook_name', 0, ?)",
            (ctx.guild.id, webhook_name)
        )
        if avatar_url:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, channel_id, value) VALUES (?, 'welcome_webhook_avatar', 0, ?)",
                (ctx.guild.id, avatar_url)
            )
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Webhook greeting enabled", f"Name: **{webhook_name}**"))

    @welcome.command(name="disable", with_app_command=False)
    async def welcome_disable(self, ctx):
        db = Database()
        await db.execute("UPDATE guild_config SET welcome_channel = NULL WHERE guild_id = ?", (ctx.guild.id,))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Welcome messages disabled"))

    @welcome.command(name="selfdestruct")
    async def welcome_selfdestruct(self, ctx, seconds: int):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, channel_id, value) VALUES (?, 'welcome_selfdestruct', 0, ?)",
            (ctx.guild.id, str(seconds))
        )
        await db.close()
        if seconds == 0:
            await ctx.send(embed=EmbedBuilder.success("Self‑destruct disabled"))
        else:
            await ctx.send(embed=EmbedBuilder.success(f"Welcome messages will auto‑delete after {seconds} seconds"))

    @welcome.command(name="test")
    async def welcome_test(self, ctx):
        await self.send_welcome(ctx.author, ctx.guild)

    async def send_welcome(self, member, guild):
        db = Database()
        config = await db.fetch("SELECT welcome_channel, welcome_message FROM guild_config WHERE guild_id = ?", (guild.id,))
        if not config or not config['welcome_channel']:
            await db.close()
            return
        channel = guild.get_channel(config['welcome_channel'])
        if not channel:
            await db.close()
            return
        message = config['welcome_message'] or "Welcome {user.mention} to {server}!"
        message = message.replace("{user.mention}", member.mention).replace("{user.name}", member.name).replace("{server}", guild.name).replace("{membercount}", str(guild.member_count))

        # Self‑destruct timer
        sd = await db.fetch("SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'welcome_selfdestruct'", (guild.id,))
        delete_after = int(sd['value']) if sd and sd['value'].isdigit() else 0

        # Webhook greeting
        webhook_name = await db.fetch("SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'welcome_webhook_name'", (guild.id,))
        webhook_avatar = await db.fetch("SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'welcome_webhook_avatar'", (guild.id,))
        await db.close()

        if webhook_name:
            webhooks = await channel.webhooks()
            webhook = discord.utils.get(webhooks, name=webhook_name['value'])
            if not webhook:
                try:
                    webhook = await channel.create_webhook(name=webhook_name['value'], avatar=None, reason="Welcome webhook")
                except:
                    webhook = None
            if webhook:
                avatar_url = webhook_avatar['value'] if webhook_avatar else None
                try:
                    await webhook.send(content=message, avatar_url=avatar_url)
                    # If self‑destruct > 0, we can't easily delete webhook messages; we'll skip that.
                except:
                    pass
            return

        # Normal bot message
        try:
            msg = await channel.send(message)
            if delete_after > 0:
                await msg.delete(delay=delete_after)
        except:
            pass

    # ========== LEAVE SYSTEM ==========
    @commands.hybrid_group(name="leave", aliases=["bye"])
    @commands.has_permissions(manage_guild=True)
    async def leave(self, ctx):
        """Configure leave messages."""
        if ctx.invoked_subcommand is None:
            embed = EmbedBuilder.info(
                "Leave Commands",
                "`,,leave channel <#channel>` – Set leave channel\n"
                "`,,leave message <text>` – Set leave message\n"
                "`,,leave webhook <name> [avatar_url]` – Enable webhook\n"
                "`,,leave disable webhook` – Disable webhook\n"
                "`,,leave selfdestruct <seconds>` – Auto‑delete after X seconds\n"
                "`,,leave test` – Preview leave message\n"
                "`,,leave disable` – Turn off leave messages"
            )
            await ctx.send(embed=embed, ephemeral=True)

    @leave.command(name="channel")
    async def leave_channel(self, ctx, channel: discord.TextChannel):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_config (guild_id, goodbye_channel) VALUES (?, ?)",
            (ctx.guild.id, channel.id)
        )
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Leave channel set", channel.mention))

    @leave.command(name="message")
    async def leave_message(self, ctx, *, message: str):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_config (guild_id, goodbye_message) VALUES (?, ?)",
            (ctx.guild.id, message)
        )
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Leave message set"))

    @leave.command(name="webhook")
    async def leave_webhook(self, ctx, webhook_name: str = None, avatar_url: str = None):
        if not webhook_name:
            return await ctx.invoke(self.leave_disable_webhook)
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, channel_id, value) VALUES (?, 'leave_webhook_name', 0, ?)",
            (ctx.guild.id, webhook_name)
        )
        if avatar_url:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, channel_id, value) VALUES (?, 'leave_webhook_avatar', 0, ?)",
                (ctx.guild.id, avatar_url)
            )
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Webhook leave enabled"))

    @leave.command(name="disable", with_app_command=False)
    async def leave_disable(self, ctx):
        db = Database()
        await db.execute("UPDATE guild_config SET goodbye_channel = NULL WHERE guild_id = ?", (ctx.guild.id,))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Leave messages disabled"))

    @leave.command(name="selfdestruct")
    async def leave_selfdestruct(self, ctx, seconds: int):
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, channel_id, value) VALUES (?, 'leave_selfdestruct', 0, ?)",
            (ctx.guild.id, str(seconds))
        )
        await db.close()
        if seconds == 0:
            await ctx.send(embed=EmbedBuilder.success("Self‑destruct disabled"))
        else:
            await ctx.send(embed=EmbedBuilder.success(f"Leave messages will auto‑delete after {seconds} seconds"))

    @leave.command(name="test")
    async def leave_test(self, ctx):
        await self.send_leave(ctx.author, ctx.guild)

    async def send_leave(self, member, guild):
        db = Database()
        config = await db.fetch("SELECT goodbye_channel, goodbye_message FROM guild_config WHERE guild_id = ?", (guild.id,))
        if not config or not config['goodbye_channel']:
            await db.close()
            return
        channel = guild.get_channel(config['goodbye_channel'])
        if not channel:
            await db.close()
            return
        message = config['goodbye_message'] or "{user.name} has left {server}."
        message = message.replace("{user.mention}", member.mention).replace("{user.name}", member.name).replace("{server}", guild.name).replace("{membercount}", str(guild.member_count))

        sd = await db.fetch("SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'leave_selfdestruct'", (guild.id,))
        delete_after = int(sd['value']) if sd and sd['value'].isdigit() else 0

        webhook_name = await db.fetch("SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'leave_webhook_name'", (guild.id,))
        webhook_avatar = await db.fetch("SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'leave_webhook_avatar'", (guild.id,))
        await db.close()

        if webhook_name:
            webhooks = await channel.webhooks()
            webhook = discord.utils.get(webhooks, name=webhook_name['value'])
            if not webhook:
                try:
                    webhook = await channel.create_webhook(name=webhook_name['value'], avatar=None, reason="Leave webhook")
                except:
                    webhook = None
            if webhook:
                avatar_url = webhook_avatar['value'] if webhook_avatar else None
                try:
                    await webhook.send(content=message, avatar_url=avatar_url)
                except:
                    pass
            return

        try:
            msg = await channel.send(message)
            if delete_after > 0:
                await msg.delete(delay=delete_after)
        except:
            pass

    # ========== MEMBER EVENT LISTENERS ==========
    @commands.Cog.listener()
    async def on_member_join(self, member):
        await self.send_welcome(member, member.guild)
        # Auto‑role
        db = Database()
        rows = await db.fetchall("SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'autorole'", (member.guild.id,))
        for row in rows:
            role_id = int(row['value'])
            role = member.guild.get_role(role_id)
            if role:
                try:
                    await member.add_roles(role)
                except:
                    pass
        # Role persistence restoration
        restore = await db.fetch("SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'role_restore'", (member.guild.id,))
        if restore and restore['value'] == '1':
            persisted = await db.fetchall("SELECT role_id FROM role_persistence WHERE user_id = ? AND guild_id = ?", (member.id, member.guild.id))
            for p in persisted:
                role = member.guild.get_role(p['role_id'])
                if role and not role.managed:
                    try:
                        await member.add_roles(role)
                    except:
                        pass
        await db.close()

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        await self.send_leave(member, member.guild)
        # Role persistence saving
        db = Database()
        restore = await db.fetch("SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'role_restore'", (member.guild.id,))
        if restore and restore['value'] == '1':
            await db.execute("DELETE FROM role_persistence WHERE user_id = ? AND guild_id = ?", (member.id, member.guild.id))
            for role in member.roles:
                if role.name != "@everyone" and not role.managed:
                    await db.execute("INSERT INTO role_persistence (user_id, guild_id, role_id) VALUES (?,?,?)", (member.id, member.guild.id, role.id))
        await db.close()

    # ========== AUTO‑ROLE COMMAND ==========
    @commands.hybrid_command(name="autorole")
    @commands.has_permissions(manage_roles=True)
    async def autorole_cmd(self, ctx, action: str, role: discord.Role = None):
        if action.lower() == "add" and role:
            db = Database()
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'autorole', ?)", (ctx.guild.id, str(role.id)))
            await db.close()
            await ctx.send(embed=EmbedBuilder.success("Auto‑role added", role.mention))
        elif action.lower() == "remove" and role:
            db = Database()
            await db.execute("DELETE FROM guild_settings WHERE guild_id = ? AND setting = 'autorole' AND value = ?", (ctx.guild.id, str(role.id)))
            await db.close()
            await ctx.send(embed=EmbedBuilder.success("Auto‑role removed"))
        elif action.lower() == "list":
            db = Database()
            rows = await db.fetchall("SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'autorole'", (ctx.guild.id,))
            await db.close()
            if not rows:
                return await ctx.send(embed=EmbedBuilder.info("No auto‑roles"))
            roles = []
            for r in rows:
                role_obj = ctx.guild.get_role(int(r['value']))
                if role_obj:
                    roles.append(role_obj.mention)
            embed = discord.Embed(title="Auto‑Roles", description="\n".join(roles), color=Colors.PRIMARY)
            await ctx.send(embed=embed, ephemeral=True)
        else:
            await ctx.send(embed=EmbedBuilder.error("Usage", "`,,autorole add/remove/list`"), ephemeral=True)

    # ========== ROLE MANAGEMENT ==========
    @commands.hybrid_group(name="role")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def role(self, ctx):
        if ctx.invoked_subcommand is None:
            embed = EmbedBuilder.info(
                "Role Commands",
                "`,,role create <name> [hexcolor]`\n"
                "`,,role delete <role>`\n"
                "`,,role rename <role> <new_name>`\n"
                "`,,role color <role> <hex>`\n"
                "`,,role info <role>`\n"
                "`,,role give <member> <role>`\n"
                "`,,role take <member> <role>`\n"
                "`,,role restore toggle`\n"
                "`,,role restore save <member>`"
            )
            await ctx.send(embed=embed, ephemeral=True)

    @role.command(name="create")
    async def role_create(self, ctx, name: str, color: str = None):
        role = await ctx.guild.create_role(name=name, reason=f"Created by {ctx.author}")
        if color:
            try:
                if color.startswith('#'): color = color[1:]
                rgb = int(color, 16)
                await role.edit(color=discord.Color(rgb))
            except:
                pass
        await ctx.send(embed=EmbedBuilder.success("Role Created", f"{role.mention}"))

    @role.command(name="delete")
    async def role_delete(self, ctx, role: discord.Role):
        if role.is_default() or role.managed:
            return await ctx.send(embed=EmbedBuilder.error("Cannot delete", "Default or managed role."), ephemeral=True)
        await role.delete(reason=f"Deleted by {ctx.author}")
        await ctx.send(embed=EmbedBuilder.success("Role Deleted"))

    @role.command(name="rename")
    async def role_rename(self, ctx, role: discord.Role, *, new_name: str):
        await role.edit(name=new_name)
        await ctx.send(embed=EmbedBuilder.success("Renamed", f"Now `{new_name}`"))

    @role.command(name="color")
    async def role_color(self, ctx, role: discord.Role, hex_color: str):
        hex_color = hex_color.lstrip('#')
        try:
            rgb = int(hex_color, 16)
            await role.edit(color=discord.Color(rgb))
            await ctx.send(embed=EmbedBuilder.success("Color updated", f"{role.mention}"))
        except:
            await ctx.send(embed=EmbedBuilder.error("Invalid hex color"), ephemeral=True)

    @role.command(name="info")
    async def role_info(self, ctx, role: discord.Role):
        embed = discord.Embed(title=f"Role: {role.name}", color=role.color)
        embed.add_field(name="ID", value=role.id)
        embed.add_field(name="Color", value=str(role.color))
        embed.add_field(name="Position", value=str(role.position))
        embed.add_field(name="Mentionable", value="Yes" if role.mentionable else "No")
        embed.add_field(name="Members", value=str(len(role.members)))
        await ctx.send(embed=embed, ephemeral=True)

    @role.command(name="give", aliases=["assign"])
    async def role_give(self, ctx, member: discord.Member, role: discord.Role):
        if role in member.roles:
            return await ctx.send(embed=EmbedBuilder.error("Already has role"), ephemeral=True)
        try:
            await member.add_roles(role, reason=f"Given by {ctx.author}")
            await ctx.send(embed=EmbedBuilder.success("Role assigned", f"Gave {role.mention} to {member.mention}"))
        except discord.Forbidden:
            await ctx.send(embed=EmbedBuilder.error("Missing permissions"), ephemeral=True)

    @role.command(name="take", aliases=["remove"])
    async def role_take(self, ctx, member: discord.Member, role: discord.Role):
        if role not in member.roles:
            return await ctx.send(embed=EmbedBuilder.error("Doesn't have role"), ephemeral=True)
        try:
            await member.remove_roles(role, reason=f"Removed by {ctx.author}")
            await ctx.send(embed=EmbedBuilder.success("Role removed", f"Removed {role.mention} from {member.mention}"))
        except discord.Forbidden:
            await ctx.send(embed=EmbedBuilder.error("Missing permissions"), ephemeral=True)

    # ========== ROLE PERSISTENCE ==========
    @role.group(name="restore")
    async def role_restore(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send(embed=EmbedBuilder.info("Restore", "`,,role restore toggle` or `save <member>`"))

    @role_restore.command(name="toggle")
    @commands.has_permissions(administrator=True)
    async def restore_toggle(self, ctx):
        db = Database()
        current = await db.fetch("SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'role_restore'", (ctx.guild.id,))
        if current and current['value'] == '1':
            await db.execute("DELETE FROM guild_settings WHERE guild_id = ? AND setting = 'role_restore'", (ctx.guild.id,))
            await ctx.send(embed=EmbedBuilder.success("Role restore disabled"))
        else:
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'role_restore', '1')", (ctx.guild.id,))
            await ctx.send(embed=EmbedBuilder.success("Role restore enabled – roles saved on leave, restored on rejoin"))
        await db.close()

    @role_restore.command(name="save")
    @commands.has_permissions(manage_roles=True)
    async def restore_save(self, ctx, member: discord.Member):
        db = Database()
        await db.execute("DELETE FROM role_persistence WHERE user_id = ? AND guild_id = ?", (member.id, ctx.guild.id))
        for role in member.roles:
            if role.name != "@everyone" and not role.managed:
                await db.execute("INSERT INTO role_persistence (user_id, guild_id, role_id) VALUES (?,?,?)", (member.id, ctx.guild.id, role.id))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Roles saved", f"Roles for {member.mention} stored."))

async def setup(bot):
    await bot.add_cog(Roles(bot))