import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
from datetime import datetime
import random

class Booster(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        """Detect when someone boosts"""
        if not before.guild or not after.guild:
            return
        
        # Check if user started boosting
        if not before.premium_since and after.premium_since:
            db = Database()
            config = await db.fetch("SELECT * FROM booster_config WHERE guild_id=?", (after.guild.id,))
            
            if config and config.get('enabled', 0):
                # Get booster role
                booster_role_id = config.get('booster_role_id')
                if booster_role_id:
                    role = after.guild.get_role(booster_role_id)
                    if role and role not in after.roles:
                        try:
                            await after.add_roles(role, reason="Server booster")
                        except:
                            pass
                
                # Send congratulation message
                channel = after.guild.get_channel(config.get('announce_channel'))
                if channel:
                    message = config.get('message') or "{user.mention} just boosted the server! Thank you!"
                    
                    # Parse message
                    message = message.replace("{user}", after.mention)
                    message = message.replace("{user.name}", after.name)
                    message = message.replace("{server}", after.guild.name)
                    message = message.replace("{boostcount}", str(after.guild.premium_subscription_count or 0))
                    
                    # Get color (gradient or solid)
                    color_mode = config.get('color_mode', 'solid')
                    color = config.get('color') or Colors.SUCCESS
                    
                    if color_mode == 'gradient':
                        color = discord.Color.from_rgb(
                            random.randint(35, 45),
                            random.randint(120, 160),
                            random.randint(35, 45)
                        )
                    else:
                        try:
                            color = int(str(color).lstrip('#'), 16)
                        except:
                            color = 0x2d8a4e
                    
                    embed = discord.Embed(
                        title="🍃 New Booster!",
                        description=message,
                        color=color,
                        timestamp=datetime.utcnow()
                    )
                    embed.set_thumbnail(url=after.display_avatar.url)
                    embed.set_footer(text=f"Total boosts: {after.guild.premium_subscription_count}")
                    
                    await channel.send(embed=embed)
            
            await db.close()

    # ========== BOOSTER COMMANDS ==========
    @commands.group(name="booster", aliases=["br"], invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def booster(self, ctx):
        """Booster system commands - ,,booster setup to get started"""
        embed = discord.Embed(
            title="🍃 Booster System",
            description="```\n,,booster setup           - Quick setup wizard\n,,booster enable|disable   - Turn system on/off\n,,booster channel #channel - Set announcement channel\n,,booster message <text>   - Set custom message\n,,booster role @role       - Set auto-role for boosters\n,,booster test             - Test announcement\n\n,,booster create <name>    - Create custom booster role\n,,booster list             - List booster roles\n,,booster delete <id>      - Delete your booster role\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @booster.command(name="setup")
    async def br_setup(self, ctx, channel: discord.TextChannel = None, role: discord.Role = None):
        """Quick setup wizard for booster system"""
        db = Database()
        
        # Set channel
        if channel:
            await db.execute("INSERT OR REPLACE INTO booster_config (guild_id, announce_channel) VALUES (?, ?)", (ctx.guild.id, channel.id))
            await ctx.send(f"✅ Announcement channel set to {channel.mention}", ephemeral=True)
        else:
            await ctx.send("❌ Please specify a channel: `,,booster setup #channel`", ephemeral=True)
            return
        
        # Set role
        if role:
            await db.execute("INSERT OR REPLACE INTO booster_config (guild_id, booster_role_id) VALUES (?, ?)", (ctx.guild.id, role.id))
            await ctx.send(f"✅ Booster role set to {role.mention}", ephemeral=True)
        
        # Enable system
        await db.execute("INSERT OR REPLACE INTO booster_config (guild_id, enabled) VALUES (?, 1)", (ctx.guild.id,))
        
        await db.close()
        
        embed = discord.Embed(
            title="🍃 Booster System Setup Complete",
            description=f"Announcement Channel: {channel.mention}\n" + (f"Booster Role: {role.mention}" if role else "Booster Role: Not set"),
            color=Colors.SUCCESS
        )
        await ctx.send(embed=embed, ephemeral=True)

    @booster.command(name="enable")
    async def br_enable(self, ctx):
        """Enable booster system"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO booster_config (guild_id, enabled) VALUES (?, 1)", (ctx.guild.id,))
        await db.close()
        await ctx.send("🍃 Booster system enabled.", ephemeral=True)

    @booster.command(name="disable")
    async def br_disable(self, ctx):
        """Disable booster system"""
        db = Database()
        await db.execute("UPDATE booster_config SET enabled=0 WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send("Booster system disabled.", ephemeral=True)

    @booster.command(name="channel")
    async def br_channel(self, ctx, channel: discord.TextChannel):
        """Set announcement channel"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO booster_config (guild_id, announce_channel) VALUES (?, ?)", (ctx.guild.id, channel.id))
        await db.close()
        await ctx.send(f"Announcement channel set to {channel.mention}", ephemeral=True)

    @booster.command(name="message")
    async def br_message(self, ctx, *, message: str):
        """Set congratulation message"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO booster_config (guild_id, message) VALUES (?, ?)", (ctx.guild.id, message))
        await db.close()
        await ctx.send("Message set. Placeholders: `{user}` `{user.name}` `{server}` `{boostcount}`", ephemeral=True)

    @booster.command(name="role")
    async def br_role(self, ctx, role: discord.Role):
        """Set auto-role for boosters"""
        if role.position >= ctx.guild.me.top_role.position:
            return await ctx.send(f"My role is not high enough to assign {role.name}.", ephemeral=True)
        
        db = Database()
        await db.execute("INSERT OR REPLACE INTO booster_config (guild_id, booster_role_id) VALUES (?, ?)", (ctx.guild.id, role.id))
        await db.close()
        await ctx.send(f"Booster role set to {role.mention}", ephemeral=True)

    @booster.command(name="baserole")
    async def br_baserole(self, ctx, role: discord.Role):
        """Set base role (all booster roles go under this)"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO booster_config (guild_id, base_role_id) VALUES (?, ?)", (ctx.guild.id, role.id))
        await db.close()
        await ctx.send(f"Base role set to {role.mention}", ephemeral=True)

    @booster.command(name="color")
    async def br_color(self, ctx, hex_color: str):
        """Set solid color for embeds"""
        try:
            color = int(hex_color.lstrip('#'), 16)
            db = Database()
            await db.execute("INSERT OR REPLACE INTO booster_config (guild_id, color_mode, color) VALUES (?, 'solid', ?)", (ctx.guild.id, hex_color))
            await db.close()
            await ctx.send(f"Color set to `{hex_color}`", ephemeral=True)
        except:
            await ctx.send("Invalid hex color. Use `#RRGGBB`", ephemeral=True)

    @booster.command(name="gradient")
    async def br_gradient(self, ctx):
        """Use gradient colors"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO booster_config (guild_id, color_mode) VALUES (?, 'gradient')", (ctx.guild.id,))
        await db.close()
        await ctx.send("Gradient mode enabled. Colors will vary!", ephemeral=True)

    @booster.command(name="solid")
    async def br_solid(self, ctx):
        """Use solid colors"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO booster_config (guild_id, color_mode) VALUES (?, 'solid')", (ctx.guild.id,))
        await db.close()
        await ctx.send("Solid mode enabled. Use `,,booster color #hex` to set color.", ephemeral=True)

    @booster.command(name="test")
    async def br_test(self, ctx):
        """Test boost announcement"""
        db = Database()
        config = await db.fetch("SELECT * FROM booster_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not config or not config.get('announce_channel'):
            return await ctx.send("Announcement channel not set.", ephemeral=True)
        
        channel = ctx.guild.get_channel(config['announce_channel'])
        if not channel:
            return await ctx.send("Channel not found.", ephemeral=True)
        
        message = config.get('message') or "{user.mention} just boosted the server! Thank you!"
        message = message.replace("{user}", ctx.author.mention)
        message = message.replace("{user.name}", ctx.author.name)
        message = message.replace("{server}", ctx.guild.name)
        message = message.replace("{boostcount}", str(ctx.guild.premium_subscription_count or 0))
        
        color_mode = config.get('color_mode', 'solid')
        if color_mode == 'gradient':
            color = discord.Color.from_rgb(
                random.randint(35, 45),
                random.randint(120, 160),
                random.randint(35, 45)
            )
        else:
            color_hex = config.get('color') or "2d8a4e"
            try:
                color = int(color_hex.lstrip('#'), 16)
            except:
                color = 0x2d8a4e
        
        embed = discord.Embed(
            title="🍃 New Booster!",
            description=message,
            color=color,
            timestamp=datetime.utcnow()
        )
        embed.set_thumbnail(url=ctx.author.display_avatar.url)
        embed.set_footer(text=f"Total boosts: {ctx.guild.premium_subscription_count or 0}")
        
        await channel.send(embed=embed)
        await ctx.send("Test announcement sent!", ephemeral=True)

    @booster.command(name="status")
    async def br_status(self, ctx):
        """Show booster system status"""
        db = Database()
        config = await db.fetch("SELECT * FROM booster_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not config:
            return await ctx.send("Booster system not configured. Use `,,booster setup`", ephemeral=True)
        
        channel = ctx.guild.get_channel(config.get('announce_channel')) if config.get('announce_channel') else None
        role = ctx.guild.get_role(config.get('booster_role_id')) if config.get('booster_role_id') else None
        base_role = ctx.guild.get_role(config.get('base_role_id')) if config.get('base_role_id') else None
        
        embed = discord.Embed(title="🍃 Booster System Status", color=0x2d8a4e)
        embed.add_field(name="Enabled", value="✅ Yes" if config.get('enabled') else "❌ No", inline=True)
        embed.add_field(name="Announcement Channel", value=channel.mention if channel else "Not set", inline=True)
        embed.add_field(name="Booster Role", value=role.mention if role else "Not set", inline=True)
        embed.add_field(name="Base Role", value=base_role.mention if base_role else "Not set", inline=True)
        embed.add_field(name="Color Mode", value=config.get('color_mode', 'solid').title(), inline=True)
        embed.add_field(name="Custom Color", value=config.get('color', 'Not set'), inline=True)
        
        await ctx.send(embed=embed, ephemeral=True)

    # ========== BOOSTER ROLE CREATION (Only for boosters) ==========
    @commands.command(name="boosterc", aliases=["brc", "boostcreate"])
    async def br_create(self, ctx, name: str, color: str = None):
        """Create a custom booster role (Only boosters can use)"""
        # Check if user is booster
        if not ctx.author.premium_since:
            return await ctx.send("❌ Only server boosters can create roles.", ephemeral=True)
        
        db = Database()
        config = await db.fetch("SELECT base_role_id FROM booster_config WHERE guild_id=?", (ctx.guild.id,))
        
        # Create role
        try:
            if color:
                color_int = int(color.lstrip('#'), 16)
                role = await ctx.guild.create_role(
                    name=name,
                    color=discord.Color(color_int),
                    reason=f"Created by booster {ctx.author}"
                )
            else:
                role = await ctx.guild.create_role(
                    name=name,
                    color=discord.Color.green(),
                    reason=f"Created by booster {ctx.author}"
                )
            
            # Position under base role if set
            if config and config.get('base_role_id'):
                base_role = ctx.guild.get_role(config['base_role_id'])
                if base_role:
                    await role.edit(position=base_role.position - 1)
            
            # Store in database
            await db.execute("""
                INSERT INTO booster_roles (guild_id, role_id, owner_id, role_name, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (ctx.guild.id, role.id, ctx.author.id, name, datetime.utcnow().isoformat()))
            
            await db.close()
            await ctx.send(f"✅ Role `{name}` created! Use `,,booster delete {role.id}` to delete.", ephemeral=True)
            
        except Exception as e:
            await db.close()
            await ctx.send(f"Error: {e}", ephemeral=True)

    @commands.command(name="boosterlist", aliases=["brl", "boostlist"])
    async def br_list(self, ctx):
        """List all booster-created roles"""
        db = Database()
        roles = await db.fetchall("SELECT * FROM booster_roles WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not roles:
            return await ctx.send("No booster-created roles.", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Booster Roles", color=0x2d8a4e)
        for r in roles:
            role = ctx.guild.get_role(r['role_id'])
            owner = ctx.guild.get_member(r['owner_id'])
            if role:
                embed.add_field(
                    name=role.name,
                    value=f"Owner: {owner.mention if owner else 'Unknown'}\nCreated: {r['created_at'][:10]}",
                    inline=False
                )
        await ctx.send(embed=embed, ephemeral=True)

    @commands.command(name="boosterd", aliases=["brd", "boostdelete"])
    async def br_delete(self, ctx, role_id: int):
        """Delete your booster role"""
        role = ctx.guild.get_role(role_id)
        if not role:
            return await ctx.send("Role not found.", ephemeral=True)
        
        db = Database()
        role_data = await db.fetch("SELECT owner_id FROM booster_roles WHERE role_id=? AND guild_id=?", (role_id, ctx.guild.id))
        
        if not role_data or (role_data['owner_id'] != ctx.author.id and not ctx.author.guild_permissions.administrator):
            await db.close()
            return await ctx.send("You don't own this role.", ephemeral=True)
        
        await role.delete()
        await db.execute("DELETE FROM booster_roles WHERE role_id=?", (role_id,))
        await db.close()
        
        await ctx.send(f"✅ Role `{role.name}` deleted.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Booster(bot))