import discord
from discord.ext import commands
from discord.ui import View, Button, Select, Modal, TextInput
from systems.database import Database
from utils.checks import has_fake_permission
from config import Colors
from datetime import datetime
import asyncio

class VCPanelView(View):
    def __init__(self, bot, guild_id, panel_message_id=None):
        super().__init__(timeout=None)
        self.bot = bot
        self.guild_id = guild_id
        self.panel_message_id = panel_message_id

    async def get_current_vc_owner(self, guild):
        """Get the current VC owner (user in a temp VC) or None"""
        db = Database()
        vc_data = await db.fetchall("SELECT channel_id, owner_id FROM temp_vc_channels WHERE guild_id=?", (guild.id,))
        await db.close()
        
        for data in vc_data:
            vc = guild.get_channel(data['channel_id'])
            if vc and data['owner_id'] in [m.id for m in vc.members]:
                return vc, data['owner_id'], data['channel_id']
        return None, None, None

    async def update_panel(self, guild):
        """Update the central panel with current VC info"""
        vc, owner_id, vc_id = await self.get_current_vc_owner(guild)
        
        config = await self.get_config(guild.id)
        if not config or not config.get('panel_channel_id'):
            return
        
        panel_ch = guild.get_channel(config['panel_channel_id'])
        if not panel_ch or not self.panel_message_id:
            return
        
        try:
            msg = await panel_ch.fetch_message(self.panel_message_id)
        except:
            return
        
        if not vc:
            # No one is in a temp VC
            embed = discord.Embed(
                title="🍃 Voice Control Panel",
                description="```\nJoin the creator channel to create your VC!\nControl buttons will appear here once you're in your VC.\n```",
                color=Colors.VC,
                timestamp=datetime.utcnow()
            )
            embed.set_footer(text="🍃 Join a VC to see controls")
            await msg.edit(embed=embed, view=self)
            return
        
        owner = guild.get_member(owner_id)
        embed = discord.Embed(
            title=f"🍃 Your VC: {vc.name}",
            description="Use the buttons below to control your voice channel.",
            color=Colors.VC,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="👑 Owner", value=owner.mention if owner else "Unknown")
        embed.add_field(name="👥 Members", value=str(len(vc.members)))
        embed.add_field(name="🔢 Limit", value=str(vc.user_limit) if vc.user_limit else "Unlimited")
        embed.add_field(name="🎵 Bitrate", value=f"{vc.bitrate//1000}kbps")
        
        if vc.members:
            members_list = "\n".join([f"• {m.display_name}" for m in vc.members[:15]])
            if len(vc.members) > 15:
                members_list += f"\n... +{len(vc.members)-15} more"
            embed.add_field(name="📋 Connected", value=members_list[:1024], inline=False)
        
        embed.set_footer(text="🍃 VC deletes when empty | Buttons only work for VC owner")
        
        # Create a new view with the current VC info
        new_view = VCPanelView(self.bot, self.guild_id, self.panel_message_id)
        await msg.edit(embed=embed, view=new_view)

    async def get_config(self, guild_id):
        db = Database()
        config = await db.fetch("SELECT creator_channel_id, panel_channel_id FROM vc_config WHERE guild_id=?", (guild_id,))
        await db.close()
        return config

    @discord.ui.button(label="🔒 Lock", style=discord.ButtonStyle.secondary, row=0)
    async def lock_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_current_vc_owner(interaction.guild)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        await vc.set_permissions(interaction.guild.default_role, connect=False)
        await self.update_panel(interaction.guild)
        await interaction.response.send_message("🔒 VC locked.", ephemeral=True)

    @discord.ui.button(label="🔓 Unlock", style=discord.ButtonStyle.secondary, row=0)
    async def unlock_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_current_vc_owner(interaction.guild)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        await vc.set_permissions(interaction.guild.default_role, connect=None)
        await self.update_panel(interaction.guild)
        await interaction.response.send_message("🔓 VC unlocked.", ephemeral=True)

    @discord.ui.button(label="🔇 Mute All", style=discord.ButtonStyle.secondary, row=0)
    async def muteall_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_current_vc_owner(interaction.guild)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        for m in vc.members:
            if m.id != owner_id:
                try:
                    await m.edit(mute=True)
                except:
                    pass
        await self.update_panel(interaction.guild)
        await interaction.response.send_message("🔇 Muted all members.", ephemeral=True)

    @discord.ui.button(label="🔊 Unmute All", style=discord.ButtonStyle.secondary, row=0)
    async def unmuteall_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_current_vc_owner(interaction.guild)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        for m in vc.members:
            try:
                await m.edit(mute=False)
            except:
                pass
        await self.update_panel(interaction.guild)
        await interaction.response.send_message("🔊 Unmuted all members.", ephemeral=True)

    @discord.ui.button(label="✏️ Rename", style=discord.ButtonStyle.primary, row=1)
    async def rename_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_current_vc_owner(interaction.guild)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        modal = VCRenameModal(vc_id, owner_id, self.bot, self.panel_message_id, self)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="👥 Limit", style=discord.ButtonStyle.primary, row=1)
    async def limit_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_current_vc_owner(interaction.guild)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        modal = VCLimitModal(vc_id, owner_id, self.bot, self.panel_message_id, self)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="🚪 Kick", style=discord.ButtonStyle.danger, row=1)
    async def kick_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_current_vc_owner(interaction.guild)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        
        members = [m for m in vc.members if m.id != owner_id]
        if not members:
            return await interaction.response.send_message("No one to kick.", ephemeral=True)
        
        select = VCUserSelect(vc_id, owner_id, members, "kick", self.bot, self.panel_message_id, self)
        view = View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("Select user to kick:", view=view, ephemeral=True)

    @discord.ui.button(label="👑 Transfer", style=discord.ButtonStyle.primary, row=1)
    async def transfer_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_current_vc_owner(interaction.guild)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        
        members = [m for m in vc.members if m.id != owner_id]
        if not members:
            return await interaction.response.send_message("No one to transfer to.", ephemeral=True)
        
        select = VCUserSelect(vc_id, owner_id, members, "transfer", self.bot, self.panel_message_id, self)
        view = View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("Select new owner:", view=view, ephemeral=True)

    @discord.ui.button(label="🔄 Refresh", style=discord.ButtonStyle.success, row=2)
    async def refresh_btn(self, interaction, button):
        await self.update_panel(interaction.guild)
        await interaction.response.send_message("🔄 Panel refreshed.", ephemeral=True)


class VCRenameModal(Modal, title="Rename Voice Channel"):
    name = TextInput(label="New name", placeholder="My Awesome VC", max_length=100, required=True)
    
    def __init__(self, channel_id, owner_id, bot, panel_message_id, panel_view):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.bot = bot
        self.panel_message_id = panel_message_id
        self.panel_view = panel_view
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Not allowed.", ephemeral=True)
        vc = interaction.guild.get_channel(self.channel_id)
        if vc:
            await vc.edit(name=self.name.value[:100])
            await self.panel_view.update_panel(interaction.guild)
            await interaction.response.send_message(f"✏️ Renamed to `{self.name.value}`", ephemeral=True)


class VCLimitModal(Modal, title="Set User Limit"):
    limit = TextInput(label="Limit (0-99)", placeholder="10", required=True)
    
    def __init__(self, channel_id, owner_id, bot, panel_message_id, panel_view):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.bot = bot
        self.panel_message_id = panel_message_id
        self.panel_view = panel_view
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Not allowed.", ephemeral=True)
        try:
            val = int(self.limit.value)
            if 0 <= val <= 99:
                vc = interaction.guild.get_channel(self.channel_id)
                if vc:
                    await vc.edit(user_limit=val if val > 0 else None)
                    await self.panel_view.update_panel(interaction.guild)
                    await interaction.response.send_message(f"👥 Limit set to {val if val > 0 else 'unlimited'}.", ephemeral=True)
            else:
                await interaction.response.send_message("Limit must be 0-99.", ephemeral=True)
        except:
            await interaction.response.send_message("Invalid number.", ephemeral=True)


class VCUserSelect(Select):
    def __init__(self, channel_id, owner_id, members, action, bot, panel_message_id, panel_view):
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.action = action
        self.bot = bot
        self.panel_message_id = panel_message_id
        self.panel_view = panel_view
        options = [discord.SelectOption(label=m.display_name[:100], value=str(m.id)) for m in members[:25]]
        super().__init__(placeholder=f"Select user to {action}...", options=options)
    
    async def callback(self, interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only VC owner can do this.", ephemeral=True)
        
        member = interaction.guild.get_member(int(self.values[0]))
        vc = interaction.guild.get_channel(self.channel_id)
        
        if not vc:
            return await interaction.response.send_message("VC not found.", ephemeral=True)
        
        if self.action == "kick":
            if member in vc.members:
                await member.move_to(None)
                await self.panel_view.update_panel(interaction.guild)
                await interaction.response.send_message(f"🚪 Kicked {member.mention}.", ephemeral=True)
        
        elif self.action == "transfer":
            db = Database()
            await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (member.id, self.channel_id))
            await db.close()
            
            old_owner = interaction.guild.get_member(self.owner_id)
            if old_owner:
                await vc.set_permissions(old_owner, overwrite=None)
            await vc.set_permissions(member, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
            
            await self.panel_view.update_panel(interaction.guild)
            await interaction.response.send_message(f"👑 Transferred to {member.mention}.", ephemeral=True)


class Voice(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cleanup_task = bot.loop.create_task(self.cleanup_loop())
        self.panel_update_task = bot.loop.create_task(self.panel_update_loop())

    async def cog_unload(self):
        self.cleanup_task.cancel()
        self.panel_update_task.cancel()

    async def panel_update_loop(self):
        """Auto-update panels every 5 seconds"""
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                configs = await db.fetchall("SELECT guild_id, panel_channel_id FROM vc_config")
                await db.close()
                
                for config in configs:
                    guild = self.bot.get_guild(config['guild_id'])
                    if not guild:
                        continue
                    
                    panel_ch = guild.get_channel(config['panel_channel_id'])
                    if not panel_ch:
                        continue
                    
                    # Find the panel message
                    async for msg in panel_ch.history(limit=50):
                        if msg.author == self.bot.user and msg.embeds:
                            view = VCPanelView(self.bot, guild.id, msg.id)
                            await view.update_panel(guild)
                            break
                            
            except Exception as e:
                print(f"Panel update error: {e}")
            await asyncio.sleep(5)

    async def cleanup_loop(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                channels = await db.fetchall("SELECT * FROM temp_vc_channels")
                
                for ch_data in channels:
                    guild = self.bot.get_guild(ch_data['guild_id'])
                    if not guild:
                        continue
                    
                    vc = guild.get_channel(ch_data['channel_id'])
                    if not vc:
                        await db.execute("DELETE FROM temp_vc_channels WHERE id=?", (ch_data['id'],))
                        continue
                    
                    if len(vc.members) == 0:
                        # Check again after 2 seconds
                        await asyncio.sleep(2)
                        vc = guild.get_channel(ch_data['channel_id'])
                        if vc and len(vc.members) == 0:
                            await vc.delete()
                            await db.execute("DELETE FROM temp_vc_channels WHERE id=?", (ch_data['id'],))
                            
                            # Update the panel
                            config = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (guild.id,))
                            if config and config['panel_channel_id']:
                                panel_ch = guild.get_channel(config['panel_channel_id'])
                                if panel_ch:
                                    async for msg in panel_ch.history(limit=50):
                                        if msg.author == self.bot.user and msg.embeds:
                                            view = VCPanelView(self.bot, guild.id, msg.id)
                                            await view.update_panel(guild)
                                            break
                
                await db.close()
            except Exception as e:
                print(f"Cleanup error: {e}")
            await asyncio.sleep(5)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        # Handle member leaving VC
        if not after.channel and before.channel:
            await self.handle_vc_leave(member, before.channel)
            return
        
        # Handle member joining VC
        if after.channel and (not before.channel or before.channel != after.channel):
            await self.handle_vc_join(member, after.channel)

    async def handle_vc_leave(self, member, channel):
        db = Database()
        vc_data = await db.fetch("SELECT owner_id, id FROM temp_vc_channels WHERE channel_id=?", (channel.id,))
        
        if vc_data:
            # Check if owner left
            if vc_data['owner_id'] == member.id and channel.members:
                # Transfer ownership to first member
                new_owner = channel.members[0]
                await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (new_owner.id, channel.id))
                await channel.set_permissions(member, overwrite=None)
                await channel.set_permissions(new_owner, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
                
                # Update panel
                config = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (member.guild.id,))
                if config and config['panel_channel_id']:
                    panel_ch = member.guild.get_channel(config['panel_channel_id'])
                    if panel_ch:
                        async for msg in panel_ch.history(limit=50):
                            if msg.author == self.bot.user and msg.embeds:
                                view = VCPanelView(self.bot, member.guild.id, msg.id)
                                await view.update_panel(member.guild)
                                break
        
        await db.close()

    async def handle_vc_join(self, member, channel):
        db = Database()
        config = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (member.guild.id,))
        
        if not config or not config['creator_channel_id']:
            await db.close()
            return
        
        # Check if joining the creator channel
        if channel.id == config['creator_channel_id']:
            # Check if user already has a VC
            existing = await db.fetch("SELECT channel_id FROM temp_vc_channels WHERE guild_id=? AND owner_id=?", (member.guild.id, member.id))
            if existing:
                # Move them to their existing VC
                existing_vc = member.guild.get_channel(existing['channel_id'])
                if existing_vc:
                    await member.move_to(existing_vc)
                await db.close()
                return
            
            # Create new VC
            default_name = config.get('default_name') or "{user}'s VC"
            name = default_name.replace("{user}", member.display_name)[:100]
            
            overwrites = {
                member.guild.default_role: discord.PermissionOverwrite(connect=False),
                member: discord.PermissionOverwrite(
                    connect=True,
                    manage_channels=True,
                    mute_members=True,
                    deafen_members=True,
                    move_members=True,
                    priority_speaker=True
                )
            }
            
            vc = await member.guild.create_voice_channel(
                name=name,
                category=channel.category,
                overwrites=overwrites,
                reason=f"Temp VC created by {member}"
            )
            
            await member.move_to(vc)
            
            await db.execute("""
                INSERT INTO temp_vc_channels (guild_id, channel_id, owner_id)
                VALUES (?, ?, ?)
            """, (member.guild.id, vc.id, member.id))
            
            # Update the panel
            if config['panel_channel_id']:
                panel_ch = member.guild.get_channel(config['panel_channel_id'])
                if panel_ch:
                    async for msg in panel_ch.history(limit=50):
                        if msg.author == self.bot.user and msg.embeds:
                            view = VCPanelView(self.bot, member.guild.id, msg.id)
                            await view.update_panel(member.guild)
                            break
        
        await db.close()

    @commands.hybrid_command(name="vcsetup")
    @commands.has_permissions(administrator=True)
    async def vcsetup(self, ctx, creator: discord.VoiceChannel = None, panel: discord.TextChannel = None):
        await ctx.defer(ephemeral=True)
        
        db = Database()
        
        if not creator:
            creator = await ctx.guild.create_voice_channel(
                name="🍃 Create VC",
                reason="Auto-created for VC system"
            )
        
        if not panel:
            overwrites = {
                ctx.guild.default_role: discord.PermissionOverwrite(read_messages=True, send_messages=False),
                ctx.guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
            }
            panel = await ctx.guild.create_text_channel(
                name="🎮 vc-control",
                overwrites=overwrites,
                topic="🍃 Your VC control panel appears here! Join the VC creator channel to start.",
                reason="Auto-created for VC system"
            )
        
        existing = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (ctx.guild.id,))
        
        if existing:
            await db.execute("""
                UPDATE vc_config 
                SET creator_channel_id=?, panel_channel_id=?, default_name=?
                WHERE guild_id=?
            """, (creator.id, panel.id, "{user}'s VC"))
        else:
            await db.execute("""
                INSERT INTO vc_config (guild_id, creator_channel_id, panel_channel_id, default_name)
                VALUES (?, ?, ?, ?)
            """, (ctx.guild.id, creator.id, panel.id, "{user}'s VC"))
        
        await db.close()
        
        # Send initial panel message
        view = VCPanelView(self.bot, ctx.guild.id)
        embed = discord.Embed(
            title="🍃 Voice Control Panel",
            description="```\nJoin the creator channel to create your VC!\nControl buttons will appear here once you're in your VC.\n```",
            color=Colors.VC,
            timestamp=datetime.utcnow()
        )
        embed.set_footer(text="🍃 Join a VC to see controls")
        
        panel_msg = await panel.send(embed=embed, view=view)
        view.panel_message_id = panel_msg.id
        
        embed2 = discord.Embed(
            title="🍃 VC System Ready!",
            description=f"**Creator Channel:** {creator.mention}\n**Control Panel:** {panel.mention}\n\n"
                       f"• Join {creator.mention} to create your temporary VC\n"
                       f"• Controls will appear in {panel.mention}\n"
                       f"• Your VC auto-deletes when empty\n\n"
                       f"**Commands:**\n"
                       f"• `,,vcsetup` - Reconfigure (to change channels)\n"
                       f"• `,,vcinfo` - Show current VC info",
            color=Colors.SUCCESS
        )
        
        await ctx.send(embed=embed2, ephemeral=True)

    @commands.hybrid_command(name="vcinfo")
    async def vcinfo(self, ctx):
        if not ctx.author.voice:
            return await ctx.send("Join a voice channel first.", ephemeral=True)
        
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ctx.author.voice.channel.id,))
        await db.close()
        
        vc = ctx.author.voice.channel
        embed = discord.Embed(title=f"🍃 {vc.name}", color=Colors.VC)
        embed.add_field(name="👑 Owner", value=f"<@{data['owner_id']}>" if data else "Permanent")
        embed.add_field(name="👥 Members", value=len(vc.members))
        embed.add_field(name="🔢 Limit", value=vc.user_limit or "Unlimited")
        embed.add_field(name="🎵 Bitrate", value=f"{vc.bitrate//1000}kbps")
        await ctx.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Voice(bot))