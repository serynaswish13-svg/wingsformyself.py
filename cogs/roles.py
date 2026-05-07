import discord
from discord.ext import commands
from systems.database import Database
from config import Colors

class Roles(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ========== HELPERS ==========
    async def _send(self, member, config_key, default_msg, guild):
        db = Database()
        config = await db.fetch(f"SELECT {config_key}_channel, {config_key}_message FROM guild_config WHERE guild_id=?", (guild.id,))
        if not config or not config[f'{config_key}_channel']:
            await db.close()
            return
        channel = guild.get_channel(config[f'{config_key}_channel'])
        if not channel:
            await db.close()
            return
        msg = config[f'{config_key}_message'] or default_msg
        msg = msg.replace("{user.mention}", member.mention).replace("{user.name}", member.name).replace("{server}", guild.name).replace("{membercount}", str(guild.member_count))
        sd = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (guild.id, f'{config_key}_selfdestruct'))
        delete_after = int(sd['value']) if sd and sd['value'].isdigit() else 0
        webhook_name = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (guild.id, f'{config_key}_webhook_name'))
        webhook_avatar = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (guild.id, f'{config_key}_webhook_avatar'))
        await db.close()
        if webhook_name:
            webhooks = await channel.webhooks()
            wh = discord.utils.get(webhooks, name=webhook_name['value'])
            if not wh:
                try:
                    wh = await channel.create_webhook(name=webhook_name['value'])
                except:
                    wh = None
            if wh:
                try:
                    await wh.send(content=msg, avatar_url=webhook_avatar['value'] if webhook_avatar else None)
                except:
                    pass
            return
        try:
            m = await channel.send(msg)
            if delete_after:
                await m.delete(delay=delete_after)
        except:
            pass

    # ========== WELCOME ==========
    @commands.hybrid_group(name="welcome")
    @commands.has_permissions(manage_guild=True)
    async def welcome(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("Usage: `,,welcome channel|message|webhook|selfdestruct|test|disable`", ephemeral=True)

    @welcome.command(name="channel")
    async def w_channel(self, ctx, channel: discord.TextChannel):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_config (guild_id,welcome_channel) VALUES (?,?)", (ctx.guild.id, channel.id))
        await db.close()
        await ctx.send(f"Welcome channel set to {channel.mention}.", ephemeral=True)

    @welcome.command(name="message")
    async def w_message(self, ctx, *, text: str):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_config (guild_id,welcome_message) VALUES (?,?)", (ctx.guild.id, text))
        await db.close()
        await ctx.send("Welcome message set.", ephemeral=True)

    @welcome.command(name="webhook")
    async def w_webhook(self, ctx, name: str, avatar_url: str = None):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,'welcome_webhook_name',?)", (ctx.guild.id, name))
        if avatar_url:
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,'welcome_webhook_avatar',?)", (ctx.guild.id, avatar_url))
        await db.close()
        await ctx.send("Welcome webhook set.", ephemeral=True)

    @welcome.command(name="selfdestruct")
    async def w_selfdestruct(self, ctx, seconds: int):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,'welcome_selfdestruct',?)", (ctx.guild.id, str(seconds)))
        await db.close()
        await ctx.send(f"Welcome selfdestruct set to {seconds}s.", ephemeral=True)

    @welcome.command(name="test")
    async def w_test(self, ctx):
        await self._send(ctx.author, "welcome", "Welcome {user.mention} to {server}!", ctx.guild)

    @welcome.command(name="disable")
    async def w_disable(self, ctx):
        db = Database()
        await db.execute("UPDATE guild_config SET welcome_channel=NULL WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send("Welcome messages disabled.", ephemeral=True)

    # ========== LEAVE ==========
    @commands.hybrid_group(name="leave")
    @commands.has_permissions(manage_guild=True)
    async def leave(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("Usage: `,,leave channel|message|webhook|selfdestruct|test|disable`", ephemeral=True)

    @leave.command(name="channel")
    async def l_channel(self, ctx, channel: discord.TextChannel):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_config (guild_id,goodbye_channel) VALUES (?,?)", (ctx.guild.id, channel.id))
        await db.close()
        await ctx.send(f"Leave channel set to {channel.mention}.", ephemeral=True)

    @leave.command(name="message")
    async def l_message(self, ctx, *, text: str):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_config (guild_id,goodbye_message) VALUES (?,?)", (ctx.guild.id, text))
        await db.close()
        await ctx.send("Leave message set.", ephemeral=True)

    @leave.command(name="webhook")
    async def l_webhook(self, ctx, name: str, avatar_url: str = None):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,'leave_webhook_name',?)", (ctx.guild.id, name))
        if avatar_url:
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,'leave_webhook_avatar',?)", (ctx.guild.id, avatar_url))
        await db.close()
        await ctx.send("Leave webhook set.", ephemeral=True)

    @leave.command(name="selfdestruct")
    async def l_selfdestruct(self, ctx, seconds: int):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,'leave_selfdestruct',?)", (ctx.guild.id, str(seconds)))
        await db.close()
        await ctx.send(f"Leave selfdestruct set to {seconds}s.", ephemeral=True)

    @leave.command(name="test")
    async def l_test(self, ctx):
        await self._send(ctx.author, "goodbye", "{user.name} has left {server}.", ctx.guild)

    @leave.command(name="disable")
    async def l_disable(self, ctx):
        db = Database()
        await db.execute("UPDATE guild_config SET goodbye_channel=NULL WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send("Leave messages disabled.", ephemeral=True)

    # ========== LISTENERS ==========
    @commands.Cog.listener()
    async def on_member_join(self, member):
        if not member.bot:
            await self._send(member, "welcome", "Welcome {user.mention} to {server}!", member.guild)
        db = Database()
        # Auto‑role
        rows = await db.fetchall("SELECT value FROM guild_settings WHERE guild_id=? AND setting='autorole'", (member.guild.id,))
        for r in rows:
            role = member.guild.get_role(int(r['value']))
            if role:
                try:
                    await member.add_roles(role)
                except:
                    pass
        # Restore
        restore = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (member.guild.id,))
        if restore and restore['value'] == '1':
            persisted = await db.fetchall("SELECT role_id FROM role_persistence WHERE user_id=? AND guild_id=?", (member.id, member.guild.id))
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
        if not member.bot:
            await self._send(member, "goodbye", "{user.name} has left {server}.", member.guild)
        db = Database()
        restore = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (member.guild.id,))
        if restore and restore['value'] == '1':
            await db.execute("DELETE FROM role_persistence WHERE user_id=? AND guild_id=?", (member.id, member.guild.id))
            for role in member.roles:
                if role.name != "@everyone" and not role.managed:
                    await db.execute("INSERT INTO role_persistence (user_id,guild_id,role_id) VALUES (?,?,?)", (member.id, member.guild.id, role.id))
        await db.close()

    # ========== AUTOROLE ==========
    @commands.hybrid_command(name="autorole")
    @commands.has_permissions(manage_roles=True)
    async def autorole(self, ctx, action: str, role: discord.Role = None):
        if action == "add" and role:
            db = Database()
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,'autorole',?)", (ctx.guild.id, str(role.id)))
            await db.close()
            return await ctx.send(f"Auto‑role added: {role.mention}.", ephemeral=True)
        if action == "remove" and role:
            db = Database()
            await db.execute("DELETE FROM guild_settings WHERE guild_id=? AND setting='autorole' AND value=?", (ctx.guild.id, str(role.id)))
            await db.close()
            return await ctx.send("Auto‑role removed.", ephemeral=True)
        if action == "list":
            db = Database()
            rows = await db.fetchall("SELECT value FROM guild_settings WHERE guild_id=? AND setting='autorole'", (ctx.guild.id,))
            await db.close()
            if not rows:
                return await ctx.send("No auto‑roles.", ephemeral=True)
            roles = [ctx.guild.get_role(int(r['value'])).mention for r in rows if ctx.guild.get_role(int(r['value']))]
            return await ctx.send("Auto‑roles:\n" + "\n".join(roles), ephemeral=True)
        await ctx.send("Usage: `,,autorole add|remove|list`", ephemeral=True)

    # ========== ROLE MANAGEMENT ==========
    @commands.hybrid_group(name="role")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def role(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("Usage: `,,role create|delete|rename|color|info|give|take|restore`", ephemeral=True)

    @role.command(name="create")
    async def r_create(self, ctx, name: str, color: str = None):
        role = await ctx.guild.create_role(name=name)
        if color:
            try:
                rgb = int(color.lstrip('#'), 16)
                await role.edit(color=discord.Color(rgb))
            except:
                pass
        await ctx.send(f"Role created: {role.mention}.", ephemeral=True)

    @role.command(name="delete")
    async def r_delete(self, ctx, role: discord.Role):
        if role.is_default() or role.managed:
            return await ctx.send("Cannot delete that role.", ephemeral=True)
        await role.delete()
        await ctx.send("Role deleted.", ephemeral=True)

    @role.command(name="rename")
    async def r_rename(self, ctx, role: discord.Role, *, name: str):
        await role.edit(name=name)
        await ctx.send("Role renamed.", ephemeral=True)

    @role.command(name="color")
    async def r_color(self, ctx, role: discord.Role, hex_color: str):
        try:
            await role.edit(color=discord.Color(int(hex_color.lstrip('#'), 16)))
            await ctx.send("Color updated.", ephemeral=True)
        except:
            await ctx.send("Invalid hex.", ephemeral=True)

    @role.command(name="info")
    async def r_info(self, ctx, role: discord.Role):
        embed = discord.Embed(title=role.name, color=role.color)
        embed.add_field(name="ID", value=role.id)
        embed.add_field(name="Color", value=str(role.color))
        embed.add_field(name="Position", value=role.position)
        embed.add_field(name="Members", value=len(role.members))
        await ctx.send(embed=embed, ephemeral=True)

    @role.command(name="give")
    async def r_give(self, ctx, member: discord.Member, role: discord.Role):
        if role in member.roles:
            return await ctx.send("Already has role.", ephemeral=True)
        await member.add_roles(role)
        await ctx.send(f"Gave {role.mention} to {member.mention}.", ephemeral=True)

    @role.command(name="take")
    async def r_take(self, ctx, member: discord.Member, role: discord.Role):
        if role not in member.roles:
            return await ctx.send("Doesn't have role.", ephemeral=True)
        await member.remove_roles(role)
        await ctx.send(f"Removed {role.mention} from {member.mention}.", ephemeral=True)

    @role.group(name="restore")
    async def r_restore(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("Usage: `,,role restore toggle` or `,,role restore save @member`", ephemeral=True)

    @r_restore.command(name="toggle")
    @commands.has_permissions(administrator=True)
    async def restore_toggle(self, ctx):
        db = Database()
        cur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (ctx.guild.id,))
        if cur and cur['value'] == '1':
            await db.execute("DELETE FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (ctx.guild.id,))
            await ctx.send("Role restore disabled.", ephemeral=True)
        else:
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,'role_restore','1')", (ctx.guild.id,))
            await ctx.send("Role restore enabled.", ephemeral=True)
        await db.close()

    @r_restore.command(name="save")
    @commands.has_permissions(manage_roles=True)
    async def restore_save(self, ctx, member: discord.Member):
        db = Database()
        await db.execute("DELETE FROM role_persistence WHERE user_id=? AND guild_id=?", (member.id, ctx.guild.id))
        for role in member.roles:
            if role.name != "@everyone" and not role.managed:
                await db.execute("INSERT INTO role_persistence (user_id,guild_id,role_id) VALUES (?,?,?)", (member.id, ctx.guild.id, role.id))
        await db.close()
        await ctx.send(f"Roles saved for {member.mention}.", ephemeral=True)

async def setup(bot):
    await bot.add_cog(Roles(bot))