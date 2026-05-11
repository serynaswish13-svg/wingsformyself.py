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

    # ========== WELCOME / LEAVE (shortcut wl) ==========
    @commands.hybrid_group(name="wl", aliases=["welcome", "greet"])
    @commands.has_permissions(manage_guild=True)
    async def wl(self, ctx):
        """Welcome message configuration"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="🍃 Welcome System",
                description="```\n,,wl channel #channel [type]\n,,wl message <text> [type]\n,,wl webhook <name> [type] [avatar]\n,,wl selfdestruct <seconds> [type]\n,,wl test [type]\n,,wl disable [type]\n```\nTypes: welcome (default), goodbye, boost",
                color=0x2d8a4e
            )
            await ctx.send(embed=embed, ephemeral=True)

    @wl.command(name="channel")
    async def wl_channel(self, ctx, channel: discord.TextChannel, type: str = "welcome"):
        """Set welcome/goodbye/boost channel"""
        valid_types = ["welcome", "goodbye", "boost"]
        if type.lower() not in valid_types:
            return await ctx.send(f"Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        db = Database()
        await db.execute(f"INSERT OR REPLACE INTO guild_config (guild_id, {type}_channel) VALUES (?,?)", (ctx.guild.id, channel.id))
        await db.close()
        await ctx.send(f"{type.title()} channel → {channel.mention}", ephemeral=True)

    @wl.command(name="message")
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

    @wl.command(name="webhook")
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

    @wl.command(name="selfdestruct")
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

    @wl.command(name="test")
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

    @wl.command(name="disable")
    async def wl_disable(self, ctx, type: str = "welcome"):
        """Disable welcome/goodbye/boost messages"""
        valid_types = ["welcome", "goodbye", "boost"]
        if type.lower() not in valid_types:
            return await ctx.send(f"Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        db = Database()
        await db.execute(f"UPDATE guild_config SET {type}_channel=NULL, {type}_message=NULL WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send(f"{type.title()} messages disabled.", ephemeral=True)

    @wl.command(name="show")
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

    # ========== LEAVE (alias) ==========
    @commands.hybrid_group(name="leave")
    @commands.has_permissions(manage_guild=True)
    async def leave(self, ctx):
        """Goodbye message configuration"""
        if ctx.invoked_subcommand is None:
            await ctx.send("```\n,,leave channel #channel\n,,leave message <text>\n,,leave webhook <name>\n,,leave selfdestruct <seconds>\n,,leave test\n,,leave disable\n```", ephemeral=True)

    @leave.command(name="channel")
    async def lv_channel(self, ctx, channel: discord.TextChannel):
        await self.wl_channel(ctx, channel, "goodbye")
    
    @leave.command(name="message")
    async def lv_message(self, ctx, *, text: str):
        await self.wl_message(ctx, "goodbye", text=text)
    
    @leave.command(name="webhook")
    async def lv_webhook(self, ctx, name: str, avatar: str = None):
        await self.wl_webhook(ctx, name, "goodbye", avatar)
    
    @leave.command(name="selfdestruct")
    async def lv_selfdestruct(self, ctx, seconds: int):
        await self.wl_selfdestruct(ctx, seconds, "goodbye")
    
    @leave.command(name="test")
    async def lv_test(self, ctx):
        await self.wl_test(ctx, "goodbye")
    
    @leave.command(name="disable")
    async def lv_disable(self, ctx):
        await self.wl_disable(ctx, "goodbye")

    # ========== LISTENERS ==========
    @commands.Cog.listener()
    async def on_member_join(self, member):
        if member.bot:
            return
        
        # Send welcome message
        await self._send(member, "welcome", "🍃 Welcome {user.mention}!", member.guild)
        
        db = Database()
        
        # Auto-role
        for r in await db.fetchall("SELECT value FROM guild_settings WHERE guild_id=? AND setting='autorole'", (member.guild.id,)):
            role = member.guild.get_role(int(r['value']))
            if role:
                try:
                    await member.add_roles(role, reason="Auto-role on join")
                except:
                    pass
        
        # Role restore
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
        
        # Send goodbye message
        await self._send(member, "goodbye", "{user.name} left.", member.guild)
        
        db = Database()
        
        # Save roles for restore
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
            
            embed = discord.Embed(title="🍃 Auto-Roles", color=0x2d8a4e)
            embed.description = "```\n" + "\n".join(roles) + "\n```"
            return await ctx.send(embed=embed, ephemeral=True)
        
        await db.close()
        await ctx.send("```\nUsage: ,,autorole add @role | ,,autorole remove @role | ,,autorole list\n```", ephemeral=True)

    # ========== ROLE MANAGEMENT (shortcut r) ==========
    @commands.hybrid_command(name="r", aliases=["role", "roles"])
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def r(self, ctx, action: str = None, target: str = None, *, value: str = None):
        """Role management commands"""
        if not action:
            embed = discord.Embed(
                title="🍃 Role Management",
                description="```\n,,r give @member @role\n,,r take @member @role\n,,r create <name> [color]\n,,r delete @role\n,,r rename @role <new name>\n,,r color @role <hex>\n,,r info @role\n,,r restore toggle\n,,r restore save @member\n```",
                color=0x2d8a4e
            )
            await ctx.send(embed=embed, ephemeral=True)
            return
        
        a = action.lower()

        # ========== GIVE/TAKE ROLES ==========
        if a in ("give", "take"):
            if not target or not value:
                return await ctx.send(f"```\nUsage: ,,r {a} @member @role\n```", ephemeral=True)
            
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

        # ========== CREATE ROLE ==========
        if a == "create":
            if not target:
                return await ctx.send("```\nUsage: ,,r create <role name> [hex_color]\n```", ephemeral=True)
            
            role = await ctx.guild.create_role(name=target, reason=f"Created by {ctx.author}")
            
            if value:
                try:
                    color = int(value.lstrip('#'), 16)
                    await role.edit(color=discord.Color(color))
                except:
                    pass
            
            await ctx.send(f"🍃 Created role: {role.mention}", ephemeral=True)
            return

        # ========== DELETE ROLE ==========
        if a == "delete":
            if not target:
                return await ctx.send("```\nUsage: ,,r delete @role\n```", ephemeral=True)
            
            try:
                role = await commands.RoleConverter().convert(ctx, target)
            except:
                return await ctx.send("```\nRole not found.\n```", ephemeral=True)
            
            if role.is_default() or role.managed:
                return await ctx.send("```\nCannot delete this role.\n```", ephemeral=True)
            
            await role.delete(reason=f"Deleted by {ctx.author}")
            await ctx.send(f"Deleted role: {role.name}", ephemeral=True)
            return

        # ========== RENAME ROLE ==========
        if a == "rename":
            if not target or not value:
                return await ctx.send("```\nUsage: ,,r rename @role <new name>\n```", ephemeral=True)
            
            try:
                role = await commands.RoleConverter().convert(ctx, target)
            except:
                return await ctx.send("```\nRole not found.\n```", ephemeral=True)
            
            await role.edit(name=value, reason=f"Renamed by {ctx.author}")
            await ctx.send(f"Renamed role to `{value}`", ephemeral=True)
            return

        # ========== COLOR ROLE ==========
        if a == "color":
            if not target or not value:
                return await ctx.send("```\nUsage: ,,r color @role <hex_color>\n```", ephemeral=True)
            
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

        # ========== INFO ROLE ==========
        if a == "info":
            if not target:
                return await ctx.send("```\nUsage: ,,r info @role\n```", ephemeral=True)
            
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

        # ========== RESTORE SYSTEM ==========
        if a == "restore":
            if not target:
                return await ctx.send("```\nUsage: ,,r restore toggle | ,,r restore save @member\n```", ephemeral=True)
            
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
                    return await ctx.send("```\nUsage: ,,r restore save @member\n```", ephemeral=True)
                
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