import discord
from discord.ext import commands
from systems.database import Database
from datetime import datetime
import asyncio
from typing import Optional, Dict, Any, List

# Try to import Colors, fallback if not available
try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2d8a4e
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c


class Roles(commands.Cog):
    """Complete role management system with welcome/goodbye messages and autorole"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._webhook_cache: Dict[int, Dict[str, discord.Webhook]] = {}

    async def cog_load(self):
        """Called when cog loads"""
        print("✅ Roles cog loaded")

    # ========== HELPER FUNCTIONS ==========
    
    async def _send_message(self, member: discord.Member, event_type: str, default_message: str, guild: discord.Guild):
        """Send welcome/leave/boost message with optional webhook support"""
        db = Database()
        try:
            # Get channel and message from config
            config = await db.fetchone(
                f"SELECT {event_type}_channel, {event_type}_message FROM guild_config WHERE guild_id = ?",
                (guild.id,)
            )
            
            if not config or not config.get(f'{event_type}_channel'):
                return
            
            channel = guild.get_channel(config[f'{event_type}_channel'])
            if not channel:
                return
            
            # Format message with placeholders
            message = config.get(f'{event_type}_message') or default_message
            message = message.replace("{user.mention}", member.mention)
            message = message.replace("{user.name}", member.name)
            message = message.replace("{user.display_name}", member.display_name)
            message = message.replace("{server}", guild.name)
            message = message.replace("{guild}", guild.name)
            message = message.replace("{membercount}", str(guild.member_count))
            
            # Check for self-destruct timer
            selfdestruct = await db.fetchone(
                "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = ?",
                (guild.id, f'{event_type}_selfdestruct')
            )
            delete_after = int(selfdestruct['value']) if selfdestruct and selfdestruct['value'].isdigit() else 0
            
            # Check for webhook
            webhook_name = await db.fetchone(
                "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = ?",
                (guild.id, f'{event_type}_webhook_name')
            )
            
            if webhook_name:
                # Try to get existing webhook
                wh = None
                if guild.id in self._webhook_cache and webhook_name['value'] in self._webhook_cache[guild.id]:
                    wh = self._webhook_cache[guild.id][webhook_name['value']]
                else:
                    wh = discord.utils.get(await channel.webhooks(), name=webhook_name['value'])
                
                # Create webhook if doesn't exist
                if not wh:
                    try:
                        wh = await channel.create_webhook(name=webhook_name['value'])
                        if guild.id not in self._webhook_cache:
                            self._webhook_cache[guild.id] = {}
                        self._webhook_cache[guild.id][webhook_name['value']] = wh
                    except Exception:
                        wh = None
                
                if wh:
                    webhook_avatar = await db.fetchone(
                        "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = ?",
                        (guild.id, f'{event_type}_webhook_avatar')
                    )
                    try:
                        await wh.send(
                            content=message,
                            avatar_url=webhook_avatar['value'] if webhook_avatar else None
                        )
                        return
                    except Exception:
                        pass
            
            # Send as regular message
            try:
                msg = await channel.send(message)
                if delete_after > 0:
                    await msg.delete(delay=delete_after)
            except Exception:
                pass
                
        finally:
            await db.close()

    # ========== WELCOME COMMANDS ==========
    
    @commands.hybrid_group(name="welcome", aliases=["ww", "wl", "greet"])
    @commands.has_permissions(manage_guild=True)
    async def welcome(self, ctx: commands.Context):
        """Welcome message configuration"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="👋 Welcome System",
                description="```\n,,welcome channel #channel [type]   - Set channel (welcome/goodbye/boost)\n,,welcome message [type] <text>     - Set message\n,,welcome webhook <name> [type] [avatar] - Use webhook\n,,welcome selfdestruct <seconds> [type] - Auto-delete\n,,welcome test [type]               - Test message\n,,welcome disable [type]            - Disable\n,,welcome show                      - Show config\n```\n**Types:** welcome (default), goodbye, boost",
                color=Colors.PRIMARY
            )
            embed.add_field(
                name="Placeholders",
                value="`{user.mention}`, `{user.name}`, `{user.display_name}`, `{server}`, `{membercount}`",
                inline=False
            )
            await ctx.send(embed=embed, ephemeral=True)

    @welcome.command(name="channel")
    async def wl_channel(self, ctx: commands.Context, channel: discord.TextChannel, event_type: str = "welcome"):
        """Set welcome/goodbye/boost channel"""
        valid_types = ["welcome", "goodbye", "boost"]
        if event_type.lower() not in valid_types:
            return await ctx.send(f"❌ Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                f"INSERT OR REPLACE INTO guild_config (guild_id, {event_type}_channel) VALUES (?, ?)",
                (ctx.guild.id, channel.id)
            )
            await ctx.send(f"✅ {event_type.title()} channel set to {channel.mention}", ephemeral=True)
        finally:
            await db.close()

    @welcome.command(name="message")
    async def wl_message(self, ctx: commands.Context, event_type: str = "welcome", *, text: str = None):
        """Set welcome/goodbye/boost message"""
        valid_types = ["welcome", "goodbye", "boost"]
        if event_type.lower() not in valid_types:
            return await ctx.send(f"❌ Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        default_messages = {
            "welcome": "Welcome {user.mention} to {server}!",
            "goodbye": "{user.name} left {server}.",
            "boost": "{user.mention} boosted {server}!"
        }
        
        message = text if text else default_messages.get(event_type.lower(), "")
        
        if len(message) > 500:
            return await ctx.send("❌ Message too long. Max 500 characters.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                f"INSERT OR REPLACE INTO guild_config (guild_id, {event_type}_message) VALUES (?, ?)",
                (ctx.guild.id, message)
            )
            
            embed = discord.Embed(
                title=f"✅ {event_type.title()} Message Set",
                description=f"Preview: {message.replace('{user.mention}', ctx.author.mention).replace('{user.name}', ctx.author.name).replace('{server}', ctx.guild.name)}",
                color=Colors.SUCCESS
            )
            embed.set_footer(text="Placeholders: {user.mention}, {user.name}, {user.display_name}, {server}, {membercount}")
            await ctx.send(embed=embed, ephemeral=True)
        finally:
            await db.close()

    @welcome.command(name="webhook")
    async def wl_webhook(self, ctx: commands.Context, name: str, event_type: str = "welcome", avatar: str = None):
        """Use webhook for messages"""
        valid_types = ["welcome", "goodbye", "boost"]
        if event_type.lower() not in valid_types:
            return await ctx.send(f"❌ Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        if len(name) > 80:
            return await ctx.send("❌ Webhook name must be less than 80 characters.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?)",
                (ctx.guild.id, f'{event_type}_webhook_name', name)
            )
            if avatar:
                await db.execute(
                    "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?)",
                    (ctx.guild.id, f'{event_type}_webhook_avatar', avatar)
                )
            await ctx.send(f"✅ {event_type.title()} webhook set to `{name}`", ephemeral=True)
        finally:
            await db.close()

    @welcome.command(name="selfdestruct")
    async def wl_selfdestruct(self, ctx: commands.Context, seconds: int, event_type: str = "welcome"):
        """Auto-delete message after seconds (0 = off)"""
        valid_types = ["welcome", "goodbye", "boost"]
        if event_type.lower() not in valid_types:
            return await ctx.send(f"❌ Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        if seconds < 0 or seconds > 300:
            return await ctx.send("❌ Self-destruct time must be between 0 and 300 seconds.", ephemeral=True)
        
        db = Database()
        try:
            if seconds == 0:
                await db.execute(
                    "DELETE FROM guild_settings WHERE guild_id = ? AND setting = ?",
                    (ctx.guild.id, f'{event_type}_selfdestruct')
                )
                await ctx.send(f"✅ {event_type.title()} self-destruct **disabled**", ephemeral=True)
            else:
                await db.execute(
                    "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?)",
                    (ctx.guild.id, f'{event_type}_selfdestruct', str(seconds))
                )
                await ctx.send(f"✅ {event_type.title()} message will self-destruct after **{seconds}** seconds", ephemeral=True)
        finally:
            await db.close()

    @welcome.command(name="test")
    async def wl_test(self, ctx: commands.Context, event_type: str = "welcome"):
        """Test welcome/goodbye/boost message"""
        valid_types = ["welcome", "goodbye", "boost"]
        if event_type.lower() not in valid_types:
            return await ctx.send(f"❌ Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        default_messages = {
            "welcome": "Welcome {user.mention}!",
            "goodbye": "{user.name} left.",
            "boost": "{user.mention} boosted!"
        }
        await self._send_message(ctx.author, event_type, default_messages.get(event_type.lower(), ""), ctx.guild)

    @welcome.command(name="disable")
    async def wl_disable(self, ctx: commands.Context, event_type: str = "welcome"):
        """Disable welcome/goodbye/boost messages"""
        valid_types = ["welcome", "goodbye", "boost"]
        if event_type.lower() not in valid_types:
            return await ctx.send(f"❌ Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                f"UPDATE guild_config SET {event_type}_channel = NULL, {event_type}_message = NULL WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            await ctx.send(f"✅ {event_type.title()} messages disabled.", ephemeral=True)
        finally:
            await db.close()

    @welcome.command(name="show")
    async def wl_show(self, ctx: commands.Context):
        """Show current welcome/leave/boost configuration"""
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT * FROM guild_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            if not config:
                return await ctx.send("📋 No welcome/leave configuration found.", ephemeral=True)
            
            embed = discord.Embed(
                title="👋 Welcome/Goodbye/Boost Configuration",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            
            for event_type in ["welcome", "goodbye", "boost"]:
                channel_id = config.get(f'{event_type}_channel')
                channel = ctx.guild.get_channel(channel_id) if channel_id else None
                message = config.get(f'{event_type}_message', "Not set")
                
                embed.add_field(
                    name=f"📌 {event_type.title()}",
                    value=f"Channel: {channel.mention if channel else '❌ Not set'}\nMessage: `{message[:80]}{'...' if len(message) > 80 else ''}`",
                    inline=False
                )
            
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    # ========== FAREWELL COMMANDS ==========
    
    @commands.hybrid_group(name="farewell", aliases=["goodbye"])
    @commands.has_permissions(manage_guild=True)
    async def farewell(self, ctx: commands.Context):
        """Goodbye message configuration"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="👋 Farewell System",
                description="```\n,,farewell channel #channel       - Set channel\n,,farewell message <text>         - Set message\n,,farewell webhook <name> [avatar] - Use webhook\n,,farewell selfdestruct <seconds>  - Auto-delete\n,,farewell test                    - Test message\n,,farewell disable                 - Disable\n```",
                color=Colors.PRIMARY
            )
            await ctx.send(embed=embed, ephemeral=True)

    @farewell.command(name="channel")
    async def fw_channel(self, ctx: commands.Context, channel: discord.TextChannel):
        await self.wl_channel(ctx, channel, "goodbye")
    
    @farewell.command(name="message")
    async def fw_message(self, ctx: commands.Context, *, text: str):
        await self.wl_message(ctx, "goodbye", text=text)
    
    @farewell.command(name="webhook")
    async def fw_webhook(self, ctx: commands.Context, name: str, avatar: str = None):
        await self.wl_webhook(ctx, name, "goodbye", avatar)
    
    @farewell.command(name="selfdestruct")
    async def fw_selfdestruct(self, ctx: commands.Context, seconds: int):
        await self.wl_selfdestruct(ctx, seconds, "goodbye")
    
    @farewell.command(name="test")
    async def fw_test(self, ctx: commands.Context):
        await self.wl_test(ctx, "goodbye")
    
    @farewell.command(name="disable")
    async def fw_disable(self, ctx: commands.Context):
        await self.wl_disable(ctx, "goodbye")

    # ========== LISTENERS ==========
    
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        """Handle member join - send welcome, assign autoroles, restore saved roles"""
        if member.bot:
            return
        
        # Send welcome message
        await self._send_message(member, "welcome", "🍃 Welcome {user.mention}!", member.guild)
        
        db = Database()
        try:
            # Assign auto-roles
            auto_roles = await db.fetchall(
                "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'autorole'",
                (member.guild.id,)
            )
            for role_data in auto_roles:
                role = member.guild.get_role(int(role_data['value']))
                if role:
                    try:
                        await member.add_roles(role, reason="Auto-role on join")
                    except Exception:
                        pass
            
            # Restore saved roles if enabled
            restore_setting = await db.fetchone(
                "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'role_restore'",
                (member.guild.id,)
            )
            if restore_setting and restore_setting['value'] == '1':
                saved_roles = await db.fetchall(
                    "SELECT role_id FROM role_persistence WHERE user_id = ? AND guild_id = ?",
                    (member.id, member.guild.id)
                )
                for role_data in saved_roles:
                    role = member.guild.get_role(role_data['role_id'])
                    if role and not role.managed:
                        try:
                            await member.add_roles(role, reason="Restored saved roles")
                        except Exception:
                            pass
                
                # Clean up persistence after restore
                await db.execute(
                    "DELETE FROM role_persistence WHERE user_id = ? AND guild_id = ?",
                    (member.id, member.guild.id)
                )
                
        finally:
            await db.close()

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        """Handle member leave - send goodbye and save roles if enabled"""
        if member.bot:
            return
        
        # Send goodbye message
        await self._send_message(member, "goodbye", "{user.name} left.", member.guild)
        
        db = Database()
        try:
            # Save roles if role restore is enabled
            restore_setting = await db.fetchone(
                "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'role_restore'",
                (member.guild.id,)
            )
            if restore_setting and restore_setting['value'] == '1':
                # Clear existing saved roles
                await db.execute(
                    "DELETE FROM role_persistence WHERE user_id = ? AND guild_id = ?",
                    (member.id, member.guild.id)
                )
                
                # Save current roles (excluding @everyone and managed roles)
                for role in member.roles:
                    if role.name != "@everyone" and not role.managed:
                        await db.execute(
                            "INSERT INTO role_persistence (user_id, guild_id, role_id) VALUES (?, ?, ?)",
                            (member.id, member.guild.id, role.id)
                        )
        finally:
            await db.close()

    # ========== AUTOROLE COMMANDS ==========
    
    @commands.hybrid_command(name="autorole", aliases=["arole"])
    @commands.has_permissions(manage_roles=True)
    async def autorole(self, ctx: commands.Context, action: str = None, role: discord.Role = None):
        """Auto-assign roles to new members - add|remove|list"""
        if not action:
            return await ctx.send("```\nUsage: ,,autorole add @role | ,,autorole remove @role | ,,autorole list\n```", ephemeral=True)
        
        db = Database()
        try:
            if action.lower() == "add" and role:
                # Check if already exists
                existing = await db.fetchone(
                    "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'autorole' AND value = ?",
                    (ctx.guild.id, str(role.id))
                )
                if existing:
                    return await ctx.send(f"⚠️ {role.mention} is already an auto-role.", ephemeral=True)
                
                await db.execute(
                    "INSERT INTO guild_settings (guild_id, setting, value) VALUES (?, 'autorole', ?)",
                    (ctx.guild.id, str(role.id))
                )
                await ctx.send(f"✅ Auto-role added: {role.mention}", ephemeral=True)
                return
            
            if action.lower() == "remove" and role:
                await db.execute(
                    "DELETE FROM guild_settings WHERE guild_id = ? AND setting = 'autorole' AND value = ?",
                    (ctx.guild.id, str(role.id))
                )
                await ctx.send(f"✅ Auto-role removed: {role.mention}", ephemeral=True)
                return
            
            if action.lower() == "list":
                rows = await db.fetchall(
                    "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'autorole'",
                    (ctx.guild.id,)
                )
                
                if not rows:
                    return await ctx.send("📋 No auto-roles configured.", ephemeral=True)
                
                roles = []
                for row in rows:
                    role_obj = ctx.guild.get_role(int(row['value']))
                    if role_obj:
                        roles.append(role_obj.mention)
                
                embed = discord.Embed(
                    title="📋 Auto-Roles",
                    description=", ".join(roles) if roles else "None",
                    color=Colors.PRIMARY,
                    timestamp=datetime.utcnow()
                )
                embed.set_footer(text="New members will get these roles automatically")
                await ctx.send(embed=embed, ephemeral=True)
                return
            
            await ctx.send("❌ Invalid action. Use: `add`, `remove`, or `list`", ephemeral=True)
            
        finally:
            await db.close()

    # ========== ROLE MANAGEMENT COMMANDS ==========
    
    @commands.command(name="role", aliases=["r"])
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def role_command(self, ctx: commands.Context, action: str = None, target: str = None, *, value: str = None):
        """Role management commands - ,,role give @member @role"""
        if not action:
            embed = discord.Embed(
                title="🎭 Role Management",
                description="```\n,,role give @member @role     - Give role\n,,role take @member @role     - Remove role\n,,role create <name> [color]  - Create role\n,,role delete @role           - Delete role\n,,role rename @role <new>     - Rename role\n,,role color @role <hex>      - Change color\n,,role info @role             - Role info\n,,role restore toggle         - Toggle role restore\n,,role restore save @member   - Save member's roles\n```",
                color=Colors.PRIMARY
            )
            await ctx.send(embed=embed, ephemeral=True)
            return
        
        action_lower = action.lower()
        
        # ========== GIVE / TAKE ==========
        if action_lower in ("give", "take"):
            if not target or not value:
                return await ctx.send(f"❌ Usage: `,,role {action_lower} @member @role`", ephemeral=True)
            
            try:
                member = await commands.MemberConverter().convert(ctx, target)
            except commands.BadArgument:
                return await ctx.send("❌ Member not found.", ephemeral=True)
            
            try:
                role = await commands.RoleConverter().convert(ctx, value)
            except commands.BadArgument:
                return await ctx.send("❌ Role not found.", ephemeral=True)
            
            # Check role hierarchy
            if role.position >= ctx.guild.me.top_role.position:
                return await ctx.send(f"❌ My role is not high enough to {action_lower} {role.mention}.", ephemeral=True)
            
            if action_lower == "give":
                if role in member.roles:
                    return await ctx.send(f"❌ {member.mention} already has {role.mention}.", ephemeral=True)
                await member.add_roles(role, reason=f"Given by {ctx.author}")
                await ctx.send(f"✅ Gave {role.mention} to {member.mention}", ephemeral=True)
            else:  # take
                if role not in member.roles:
                    return await ctx.send(f"❌ {member.mention} does not have {role.mention}.", ephemeral=True)
                await member.remove_roles(role, reason=f"Removed by {ctx.author}")
                await ctx.send(f"✅ Removed {role.mention} from {member.mention}", ephemeral=True)
            return
        
        # ========== CREATE ==========
        if action_lower == "create":
            if not target:
                return await ctx.send("❌ Usage: `,,role create <role name> [hex_color]`", ephemeral=True)
            
            role = await ctx.guild.create_role(name=target, reason=f"Created by {ctx.author}")
            
            if value:
                try:
                    color = int(value.lstrip('#'), 16)
                    await role.edit(color=discord.Color(color))
                except ValueError:
                    pass
            
            await ctx.send(f"✅ Created role: {role.mention}", ephemeral=True)
            return
        
        # ========== DELETE ==========
        if action_lower == "delete":
            if not target:
                return await ctx.send("❌ Usage: `,,role delete @role`", ephemeral=True)
            
            try:
                role = await commands.RoleConverter().convert(ctx, target)
            except commands.BadArgument:
                return await ctx.send("❌ Role not found.", ephemeral=True)
            
            if role.is_default() or role.managed:
                return await ctx.send("❌ Cannot delete this role.", ephemeral=True)
            
            await role.delete(reason=f"Deleted by {ctx.author}")
            await ctx.send(f"✅ Deleted role: **{role.name}**", ephemeral=True)
            return
        
        # ========== RENAME ==========
        if action_lower == "rename":
            if not target or not value:
                return await ctx.send("❌ Usage: `,,role rename @role <new name>`", ephemeral=True)
            
            try:
                role = await commands.RoleConverter().convert(ctx, target)
            except commands.BadArgument:
                return await ctx.send("❌ Role not found.", ephemeral=True)
            
            await role.edit(name=value, reason=f"Renamed by {ctx.author}")
            await ctx.send(f"✅ Renamed role to **{value}**", ephemeral=True)
            return
        
        # ========== COLOR ==========
        if action_lower == "color":
            if not target or not value:
                return await ctx.send("❌ Usage: `,,role color @role <hex_color>`", ephemeral=True)
            
            try:
                role = await commands.RoleConverter().convert(ctx, target)
            except commands.BadArgument:
                return await ctx.send("❌ Role not found.", ephemeral=True)
            
            try:
                color = int(value.lstrip('#'), 16)
                await role.edit(color=discord.Color(color), reason=f"Color changed by {ctx.author}")
                await ctx.send(f"✅ Color updated for {role.mention}", ephemeral=True)
            except ValueError:
                await ctx.send("❌ Invalid hex color. Use format: `#RRGGBB`", ephemeral=True)
            return
        
        # ========== INFO ==========
        if action_lower == "info":
            if not target:
                return await ctx.send("❌ Usage: `,,role info @role`", ephemeral=True)
            
            try:
                role = await commands.RoleConverter().convert(ctx, target)
            except commands.BadArgument:
                return await ctx.send("❌ Role not found.", ephemeral=True)
            
            embed = discord.Embed(
                title=f"🎭 {role.name}",
                color=role.color,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="ID", value=f"```\n{role.id}\n```", inline=True)
            embed.add_field(name="Color", value=f"```\n{str(role.color)}\n```", inline=True)
            embed.add_field(name="Position", value=f"```\n{role.position}\n```", inline=True)
            embed.add_field(name="Members", value=f"```\n{len(role.members)}\n```", inline=True)
            embed.add_field(name="Hoist", value=f"```\n{'✅ Yes' if role.hoist else '❌ No'}\n```", inline=True)
            embed.add_field(name="Mentionable", value=f"```\n{'✅ Yes' if role.mentionable else '❌ No'}\n```", inline=True)
            embed.add_field(name="Managed", value=f"```\n{'✅ Yes' if role.managed else '❌ No'}\n```", inline=True)
            
            await ctx.send(embed=embed, ephemeral=True)
            return
        
        # ========== RESTORE ==========
        if action_lower == "restore":
            if not target:
                return await ctx.send("❌ Usage: `,,role restore toggle | ,,role restore save @member`", ephemeral=True)
            
            db = Database()
            try:
                if target.lower() == "toggle":
                    current = await db.fetchone(
                        "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = 'role_restore'",
                        (ctx.guild.id,)
                    )
                    if current and current['value'] == '1':
                        await db.execute(
                            "DELETE FROM guild_settings WHERE guild_id = ? AND setting = 'role_restore'",
                            (ctx.guild.id,)
                        )
                        await ctx.send("✅ Role restore **disabled**.", ephemeral=True)
                    else:
                        await db.execute(
                            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'role_restore', '1')",
                            (ctx.guild.id,)
                        )
                        await ctx.send("✅ Role restore **enabled**. Members will keep roles when rejoining.", ephemeral=True)
                    return
                
                if target.lower() == "save":
                    if not value:
                        return await ctx.send("❌ Usage: `,,role restore save @member`", ephemeral=True)
                    
                    try:
                        member = await commands.MemberConverter().convert(ctx, value)
                    except commands.BadArgument:
                        return await ctx.send("❌ Member not found.", ephemeral=True)
                    
                    # Clear existing saved roles
                    await db.execute(
                        "DELETE FROM role_persistence WHERE user_id = ? AND guild_id = ?",
                        (member.id, ctx.guild.id)
                    )
                    
                    # Save current roles
                    saved_count = 0
                    for role in member.roles:
                        if role.name != "@everyone" and not role.managed:
                            await db.execute(
                                "INSERT INTO role_persistence (user_id, guild_id, role_id) VALUES (?, ?, ?)",
                                (member.id, ctx.guild.id, role.id)
                            )
                            saved_count += 1
                    
                    await ctx.send(f"✅ Saved **{saved_count}** roles for {member.mention}. They will be restored if they rejoin.", ephemeral=True)
                    return
                
                await ctx.send("❌ Invalid subcommand. Use `toggle` or `save`", ephemeral=True)
                
            finally:
                await db.close()
            return
        
        await ctx.send("❌ Invalid action. Use: `give`, `take`, `create`, `delete`, `rename`, `color`, `info`, `restore`", ephemeral=True)


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    await bot.add_cog(Roles(bot))
    print("✅ Roles cog loaded")