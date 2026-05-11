import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
from datetime import datetime

class Roles(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ========== HELPERS ==========
    async def _send(self, member, key, default, guild):
        """Send welcome/leave message with webhook support"""
        db = Database()
        cfg = await db.fetch(f"SELECT {key}_channel, {key}_message FROM guild_config WHERE guild_id=?", (guild.id,))
        
        if not cfg or not cfg[f'{key}_channel']:
            await db.close()
            return
        
        ch = guild.get_channel(cfg[f'{key}_channel'])
        if not ch:
            await db.close()
            return
        
        msg = (cfg[f'{key}_message'] or default)
        msg = msg.replace("{user.mention}", member.mention)
        msg = msg.replace("{user.name}", member.name)
        msg = msg.replace("{server}", guild.name)
        msg = msg.replace("{membercount}", str(guild.member_count))
        
        sd = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (guild.id, f'{key}_selfdestruct'))
        delete = int(sd['value']) if sd and sd['value'].isdigit() else 0
        
        wh_name = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (guild.id, f'{key}_webhook_name'))
        wh_av = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (guild.id, f'{key}_webhook_avatar'))
        await db.close()
        
        if wh_name:
            wh = discord.utils.get(await ch.webhooks(), name=wh_name['value'])
            if not wh:
                try:
                    wh = await ch.create_webhook(name=wh_name['value'])
                except:
                    wh = None
            if wh:
                try:
                    await wh.send(content=msg, avatar_url=wh_av['value'] if wh_av else None)
                except:
                    pass
            return
        
        try:
            m = await ch.send(msg)
            if delete:
                await m.delete(delay=delete)
        except:
            pass

    # ========== WELCOME / FAREWELL ==========
    @commands.hybrid_group(name="welcome", aliases=["wl", "greet"])
    @commands.has_permissions(manage_guild=True)
    async def welcome(self, ctx):
        """Welcome message configuration"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="🍃 Welcome System",
                description="```\n,,welcome channel #channel [type]\n,,welcome message <text> [type]\n,,welcome webhook <name> [type] [avatar]\n,,welcome selfdestruct <seconds> [type]\n,,welcome test [type]\n,,welcome disable [type]\n```\nTypes: welcome (default), goodbye, boost",
                color=0x2d8a4e
            )
            await ctx.send(embed=embed, ephemeral=True)

    @welcome.command(name="channel")
    async def wl_channel(self, ctx, channel: discord.TextChannel, type: str = "welcome"):
        """Set welcome/goodbye/boost channel"""
        valid_types = ["welcome", "goodbye", "boost"]
        if type.lower() not in valid_types:
            return await ctx.send(f"Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        db = Database()
        await db.execute(f"INSERT OR REPLACE INTO guild_config (guild_id, {type}_channel) VALUES (?,?)", (ctx.guild.id, channel.id))
        await db.close()
        await ctx.send(f"{type.title()} channel → {channel.mention}", ephemeral=True)

    @welcome.command(name="message")
    async def wl_message(self, ctx, type: str = "welcome", *, text: str = ""):
        """Set welcome/goodbye/boost message"""
        valid_types = ["welcome", "goodbye", "boost"]
        if type.lower() not in valid_types:
            return await ctx.send(f"Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        if not text:
            default_msgs = {
                "welcome": "Welcome {user.mention} to {server}!",
                "goodbye": "{user.name} left {server}.",
                "boost": "{user.mention} boosted {server}!"
            }
            text = default_msgs.get(type.lower(), "")
        
        db = Database()
        await db.execute(f"INSERT OR REPLACE INTO guild_config (guild_id, {type}_message) VALUES (?,?)", (ctx.guild.id, text))
        await db.close()
        await ctx.send(f"{type.title()} message set.\nPlaceholders: `{{user.mention}}`, `{{user.name}}`, `{{server}}`, `{{membercount}}`", ephemeral=True)

    @welcome.command(name="webhook")
    async def wl_webhook(self, ctx, name: str, type: str = "welcome", avatar: str = None):
        """Use webhook for messages"""
        valid_types = ["welcome", "goodbye", "boost"]
        if type.lower() not in valid_types:
            return await ctx.send(f"Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?,?,?)",
            (ctx.guild.id, f'{type}_webhook_name', name)
        )
        if avatar:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?,?,?)",
                (ctx.guild.id, f'{type}_webhook_avatar', avatar)
            )
        await db.close()
        await ctx.send(f"{type.title()} webhook set to `{name}`", ephemeral=True)

    @welcome.command(name="selfdestruct")
    async def wl_selfdestruct(self, ctx, seconds: int, type: str = "welcome"):
        """Auto-delete message after seconds (0 = off)"""
        valid_types = ["welcome", "goodbye", "boost"]
        if type.lower() not in valid_types:
            return await ctx.send(f"Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?,?,?)",
            (ctx.guild.id, f'{type}_selfdestruct', str(seconds))
        )
        await db.close()
        await ctx.send(f"{type.title()} message will self-destruct after `{seconds}` seconds", ephemeral=True)

    @welcome.command(name="test")
    async def wl_test(self, ctx, type: str = "welcome"):
        """Test welcome/goodbye/boost message"""
        valid_types = ["welcome", "goodbye", "boost"]
        if type.lower() not in valid_types:
            return await ctx.send(f"Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        default_msgs = {
            "welcome": "Welcome {user.mention}!",
            "goodbye": "{user.name} left.",
            "boost": "{user.mention} boosted!"
        }
        await self._send(ctx.author, type, default_msgs.get(type.lower(), ""), ctx.guild)

    @welcome.command(name="disable")
    async def wl_disable(self, ctx, type: str = "welcome"):
        """Disable welcome/goodbye/boost messages"""
        valid_types = ["welcome", "goodbye", "boost"]
        if type.lower() not in valid_types:
            return await ctx.send(f"Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        db = Database()
        await db.execute(f"UPDATE guild_config SET {type}_channel=NULL, {type}_message=NULL WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send(f"{type.title()} messages disabled.", ephemeral=True)

    @welcome.command(name="show")
    async def wl_show(self, ctx):
        """Show current welcome/leave/boost configuration"""
        db = Database()
        config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not config:
            return await ctx.send("```\nNo configuration found.\n```", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Welcome/Leave/Boost Config", color=0x2d8a4e)
        
        for t in ["welcome", "goodbye", "boost"]:
            ch_id = config.get(f'{t}_channel')
            channel = ctx.guild.get_channel(ch_id) if ch_id else None
            msg = config.get(f'{t}_message', "Not set")
            embed.add_field(
                name=f"{t.title()}",
                value=f"Channel: {channel.mention if channel else 'Not set'}\nMessage: `{msg[:50]}{'...' if len(msg) > 50 else ''}`",
                inline=False
            )
        
        await ctx.send(embed=embed, ephemeral=True)

    # ========== FAREWELL (formerly leave) ==========
    @commands.hybrid_group(name="farewell", aliases=["goodbye"])
    @commands.has_permissions(manage_guild=True)
    async def farewell(self, ctx):
        """Goodbye message configuration"""
        if ctx.invoked_subcommand is None:
            await ctx.send("```\n,,farewell channel #channel\n,,farewell message <text>\n,,farewell webhook <name>\n,,farewell selfdestruct <seconds>\n,,farewell test\n,,farewell disable\n```", ephemeral=True)

    @farewell.command(name="channel")
    async def fw_channel(self, ctx, channel: discord.TextChannel):
        await self.wl_channel(ctx, channel, "goodbye")
    
    @farewell.command(name="message")
    async def fw_message(self, ctx, *, text: str):
        await self.wl_message(ctx, "goodbye", text=text)
    
    @farewell.command(name="webhook")
    async def fw_webhook(self, ctx, name: str, avatar: str = None):
        await self.wl_webhook(ctx, name, "goodbye", avatar)
    
    @farewell.command(name="selfdestruct")
    async def fw_selfdestruct(self, ctx, seconds: int):
        await self.wl_selfdestruct(ctx, seconds, "goodbye")
    
    @farewell.command(name="test")
    async def fw_test(self, ctx):
        await self.wl_test(ctx, "goodbye")
    
    @farewell.command(name="disable")
    async def fw_disable(self, ctx):
        await self.wl_disable(ctx, "goodbye")

    # ========== LISTENERS ==========
    @commands.Cog.listener()
    async def on_member_join(self, member):
        if member.bot:
            return
        
        await self._send(member, "welcome", "🍃 Welcome {user.mention}!", member.guild)
        
        db = Database()
        
        for r in await db.fetchall("SELECT value FROM guild_settings WHERE guild_id=? AND setting='autorole'", (member.guild.id,)):
            role = member.guild.get_role(int(r['value']))
            if role:
                try:
                    await member.add_roles(role, reason="Auto-role on join")
                except:
                    pass
        
        restore = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (member.guild.id,))
        if restore and restore['value'] == '1':
            for p in await db.fetchall("SELECT role_id FROM role_persistence WHERE user_id=? AND guild_id=?", (member.id, member.guild.id)):
                role = member.guild.get_role(p['role_id'])
                if role and not role.managed:
                    try:
                        await member.add_roles(role, reason="Restored roles")
                    except:
                        pass
        
        await db.close()

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        if member.bot:
            return
        
        await self._send(member, "goodbye", "{user.name} left.", member.guild)
        
        db = Database()
        
        restore = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (member.guild.id,))
        if restore and restore['value'] == '1':
            await db.execute("DELETE FROM role_persistence WHERE user_id=? AND guild_id=?", (member.id, member.guild.id))
            for role in member.roles:
                if role.name != "@everyone" and not role.managed:
                    await db.execute(
                        "INSERT INTO role_persistence (user_id, guild_id, role_id) VALUES (?,?,?)",
                        (member.id, member.guild.id, role.id)
                    )
        
        await db.close()

    # ========== AUTOROLE ==========
    @commands.hybrid_command(name="autorole", aliases=["arole"])
    @commands.has_permissions(manage_roles=True)
    async def autorole(self, ctx, action: str, role: discord.Role = None):
        """Auto-assign roles to new members - add|remove|list"""
        db = Database()
        
        if action.lower() == "add" and role:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'autorole', ?)",
                (ctx.guild.id, str(role.id))
            )
            await db.close()
            return await ctx.send(f"🍃 Auto-role added: {role.mention}", ephemeral=True)
        
        if action.lower() == "remove" and role:
            await db.execute(
                "DELETE FROM guild_settings WHERE guild_id=? AND setting='autorole' AND value=?",
                (ctx.guild.id, str(role.id))
            )
            await db.close()
            return await ctx.send(f"Auto-role removed: {role.mention}", ephemeral=True)
        
        if action.lower() == "list":
            rows = await db.fetchall("SELECT value FROM guild_settings WHERE guild_id=? AND setting='autorole'", (ctx.guild.id,))
            await db.close()
            
            if not rows:
                return await ctx.send("```\nNo auto-roles configured.\n```", ephemeral=True)
            
            roles = []
            for r in rows:
                role_obj = ctx.guild.get_role(int(r['value']))
                if role_obj:
                    roles.append(role_obj.mention)
            await ctx.send(f"🍃 Auto-roles: {', '.join(roles)}", ephemeral=True)
            return
        
        await db.close()
        await ctx.send("```\nUsage: ,,autorole add @role | ,,autorole remove @role | ,,autorole list\n```", ephemeral=True)

    # ========== ROLE MANAGEMENT ==========
    @commands.command(name="role", aliases=["r"])
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def role(self, ctx, action: str = None, target: str = None, *, value: str = None):
        """Role management commands - ,,role give @member @role"""
        if not action:
            embed = discord.Embed(
                title="🍃 Role Management",
                description="```\n,,role give @member @role\n,,role take @member @role\n,,role create <name> [color]\n,,role delete @role\n,,role rename @role <new name>\n,,role color @role <hex>\n,,role info @role\n,,role restore toggle\n,,role restore save @member\n```",
                color=0x2d8a4e
            )
            await ctx.send(embed=embed, ephemeral=True)
            return
        
        a = action.lower()

        if a in ("give", "take"):
            if not target or not value:
                return await ctx.send(f"```\nUsage: ,,role {a} @member @role\n```", ephemeral=True)
            
            try:
                member = await commands.MemberConverter().convert(ctx, target)
            except:
                return await ctx.send("```\nMember not found.\n```", ephemeral=True)
            
            try:
                role = await commands.RoleConverter().convert(ctx, value)
            except:
                return await ctx.send("```\nRole not found.\n```", ephemeral=True)
            
            if role.position >= ctx.guild.me.top_role.position:
                return await ctx.send(f"```\nMy role is not high enough to {a} {role.name}.\n```", ephemeral=True)
            
            if a == "give":
                if role in member.roles:
                    return await ctx.send(f"```\n{member.name} already has {role.name}.\n```", ephemeral=True)
                await member.add_roles(role, reason=f"Given by {ctx.author}")
                await ctx.send(f"🍃 Gave {role.mention} to {member.mention}", ephemeral=True)
            else:
                if role not in member.roles:
                    return await ctx.send(f"```\n{member.name} does not have {role.name}.\n```", ephemeral=True)
                await member.remove_roles(role, reason=f"Removed by {ctx.author}")
                await ctx.send(f"Removed {role.mention} from {member.mention}", ephemeral=True)
            return

        if a == "create":
            if not target:
                return await ctx.send("```\nUsage: ,,role create <role name> [hex_color]\n```", ephemeral=True)
            
            role = await ctx.guild.create_role(name=target, reason=f"Created by {ctx.author}")
            
            if value:
                try:
                    color = int(value.lstrip('#'), 16)
                    await role.edit(color=discord.Color(color))
                except:
                    pass
            
            await ctx.send(f"🍃 Created role: {role.mention}", ephemeral=True)
            return

        if a == "delete":
            if not target:
                return await ctx.send("```\nUsage: ,,role delete @role\n```", ephemeral=True)
            
            try:
                role = await commands.RoleConverter().convert(ctx, target)
            except:
                return await ctx.send("```\nRole not found.\n```", ephemeral=True)
            
            if role.is_default() or role.managed:
                return await ctx.send("```\nCannot delete this role.\n```", ephemeral=True)
            
            await role.delete(reason=f"Deleted by {ctx.author}")
            await ctx.send(f"Deleted role: {role.name}", ephemeral=True)
            return

        if a == "rename":
            if not target or not value:
                return await ctx.send("```\nUsage: ,,role rename @role <new name>\n```", ephemeral=True)
            
            try:
                role = await commands.RoleConverter().convert(ctx, target)
            except:
                return await ctx.send("```\nRole not found.\n```", ephemeral=True)
            
            await role.edit(name=value, reason=f"Renamed by {ctx.author}")
            await ctx.send(f"Renamed role to `{value}`", ephemeral=True)
            return

        if a == "color":
            if not target or not value:
                return await ctx.send("```\nUsage: ,,role color @role <hex_color>\n```", ephemeral=True)
            
            try:
                role = await commands.RoleConverter().convert(ctx, target)
            except:
                return await ctx.send("```\nRole not found.\n```", ephemeral=True)
            
            try:
                color = int(value.lstrip('#'), 16)
                await role.edit(color=discord.Color(color), reason=f"Color changed by {ctx.author}")
                await ctx.send(f"Color updated for {role.mention}", ephemeral=True)
            except:
                await ctx.send("```\nInvalid hex color. Use #RRGGBB\n```", ephemeral=True)
            return

        if a == "info":
            if not target:
                return await ctx.send("```\nUsage: ,,role info @role\n```", ephemeral=True)
            
            try:
                role = await commands.RoleConverter().convert(ctx, target)
            except:
                return await ctx.send("```\nRole not found.\n```", ephemeral=True)
            
            embed = discord.Embed(title=f"🍃 {role.name}", color=role.color)
            embed.add_field(name="ID", value=f"```\n{role.id}\n```", inline=True)
            embed.add_field(name="Color", value=f"```\n{str(role.color)}\n```", inline=True)
            embed.add_field(name="Position", value=f"```\n{role.position}\n```", inline=True)
            embed.add_field(name="Members", value=f"```\n{len(role.members)}\n```", inline=True)
            embed.add_field(name="Hoist", value=f"```\n{'Yes' if role.hoist else 'No'}\n```", inline=True)
            embed.add_field(name="Mentionable", value=f"```\n{'Yes' if role.mentionable else 'No'}\n```", inline=True)
            await ctx.send(embed=embed, ephemeral=True)
            return

        if a == "restore":
            if not target:
                return await ctx.send("```\nUsage: ,,role restore toggle | ,,role restore save @member\n```", ephemeral=True)
            
            if target == "toggle":
                db = Database()
                cur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (ctx.guild.id,))
                if cur and cur['value'] == '1':
                    await db.execute("DELETE FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (ctx.guild.id,))
                    await ctx.send("Role restore disabled.", ephemeral=True)
                else:
                    await db.execute(
                        "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'role_restore', '1')",
                        (ctx.guild.id,)
                    )
                    await ctx.send("🍃 Role restore enabled. Members will keep roles when rejoining.", ephemeral=True)
                await db.close()
                return
            
            if target == "save":
                if not value:
                    return await ctx.send("```\nUsage: ,,role restore save @member\n```", ephemeral=True)
                
                try:
                    member = await commands.MemberConverter().convert(ctx, value)
                except:
                    return await ctx.send("```\nMember not found.\n```", ephemeral=True)
                
                db = Database()
                await db.execute("DELETE FROM role_persistence WHERE user_id=? AND guild_id=?", (member.id, ctx.guild.id))
                for role in member.roles:
                    if role.name != "@everyone" and not role.managed:
                        await db.execute(
                            "INSERT INTO role_persistence (user_id, guild_id, role_id) VALUES (?,?,?)",
                            (member.id, ctx.guild.id, role.id)
                        )
                await db.close()
                await ctx.send(f"🍃 Saved roles for {member.mention} ({len(member.roles)-1} roles)", ephemeral=True)
                return

        await ctx.send("```\nInvalid action. Use: give, take, create, delete, rename, color, info, restore\n```", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Roles(bot))