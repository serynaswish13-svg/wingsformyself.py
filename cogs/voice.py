import discord
from discord.ext import commands
from discord.ui import View, Button, Modal, TextInput
from systems.database import Database
from utils.checks import has_fake_permission
from config import Colors
from datetime import datetime
import asyncio

class VCPanelView(View):
    def __init__(self, bot, channel_id, owner_id, panel_message_id=None):
        super().__init__(timeout=None)
        self.bot = bot
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.panel_message_id = panel_message_id

    async def update_panel(self, interaction, vc):
        embed = discord.Embed(
            title=f"🍃 Voice Channel Control",
            description=f"**{vc.name}**\nUse the buttons below to control your voice channel.",
            color=Colors.VC,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="👑 Owner", value=f"<@{self.owner_id}>")
        embed.add_field(name="👥 Members", value=len(vc.members))
        embed.add_field(name="🔢 Limit", value=vc.user_limit or "Unlimited")
        embed.add_field(name="🎵 Bitrate", value=f"{vc.bitrate//1000}kbps")
        
        if vc.members:
            members_list = "\n".join([f"• {m.mention}" for m in vc.members[:10]])
            if len(vc.members) > 10:
                members_list += f"\n... +{len(vc.members)-10} more"
            embed.add_field(name="📋 Connected", value=members_list, inline=False)
        
        embed.set_footer(text="🍃 VC deletes when empty")
        
        try:
            await interaction.response.edit_message(embed=embed, view=self)
        except:
            pass

    async def get_vc(self, guild):
        return guild.get_channel(self.channel_id)

    @discord.ui.button(label="🔒 Lock", style=discord.ButtonStyle.gray, row=0)
    async def lock_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if vc:
            await vc.set_permissions(interaction.guild.default_role, connect=False)
            await interaction.response.send_message("🔒 VC locked.", ephemeral=True)

    @discord.ui.button(label="🔓 Unlock", style=discord.ButtonStyle.gray, row=0)
    async def unlock_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if vc:
            await vc.set_permissions(interaction.guild.default_role, connect=None)
            await interaction.response.send_message("🔓 VC unlocked.", ephemeral=True)

    @discord.ui.button(label="🔇 Mute All", style=discord.ButtonStyle.gray, row=0)
    async def muteall_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if vc:
            for m in vc.members:
                if m.id != self.owner_id:
                    try:
                        await m.edit(mute=True)
                    except:
                        pass
            await interaction.response.send_message("🔇 Muted all members.", ephemeral=True)

    @discord.ui.button(label="🔊 Unmute All", style=discord.ButtonStyle.gray, row=0)
    async def unmuteall_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if vc:
            for m in vc.members:
                try:
                    await m.edit(mute=False)
                except:
                    pass
            await interaction.response.send_message("🔊 Unmuted all members.", ephemeral=True)

    @discord.ui.button(label="✏️ Rename", style=discord.ButtonStyle.blurple, row=1)
    async def rename_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        modal = VCRenameModal(self.channel_id, self.owner_id, self.bot, self.panel_message_id)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="👥 Limit", style=discord.ButtonStyle.blurple, row=1)
    async def limit_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        modal = VCLimitModal(self.channel_id, self.owner_id, self.bot, self.panel_message_id)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="🚪 Kick", style=discord.ButtonStyle.red, row=1)
    async def kick_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if not vc:
            return await interaction.response.send_message("VC not found.", ephemeral=True)
        members = [m for m in vc.members if m.id != self.owner_id]
        if not members:
            return await interaction.response.send_message("No one to kick.", ephemeral=True)
        select = VCUserSelect(self.channel_id, self.owner_id, members, "kick", self.bot, self.panel_message_id)
        view = View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("Select user to kick:", view=view, ephemeral=True)

    @discord.ui.button(label="👑 Transfer", style=discord.ButtonStyle.blurple, row=2)
    async def transfer_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if not vc:
            return await interaction.response.send_message("VC not found.", ephemeral=True)
        members = [m for m in vc.members if m.id != self.owner_id]
        if not members:
            return await interaction.response.send_message("No one to transfer to.", ephemeral=True)
        select = VCUserSelect(self.channel_id, self.owner_id, members, "transfer", self.bot, self.panel_message_id)
        view = View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("Select new owner:", view=view, ephemeral=True)

    @discord.ui.button(label="ℹ️ Info", style=discord.ButtonStyle.gray, row=2)
    async def info_btn(self, interaction, button):
        vc = await self.get_vc(interaction.guild)
        if not vc:
            return await interaction.response.send_message("VC not found.", ephemeral=True)
        embed = discord.Embed(title=f"🍃 {vc.name}", color=Colors.VC)
        embed.add_field(name="👑 Owner", value=f"<@{self.owner_id}>")
        embed.add_field(name="👥 Members", value=len(vc.members))
        embed.add_field(name="🔢 Limit", value=vc.user_limit or "Unlimited")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="🔄 Refresh", style=discord.ButtonStyle.green, row=2)
    async def refresh_btn(self, interaction, button):
        vc = await self.get_vc(interaction.guild)
        if vc:
            await self.update_panel(interaction, vc)
        else:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)


class VCRenameModal(Modal, title="Rename Voice Channel"):
    name = TextInput(label="New name", placeholder="My Awesome VC", max_length=100, required=True)
    
    def __init__(self, channel_id, owner_id, bot, panel_message_id):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.bot = bot
        self.panel_message_id = panel_message_id
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Not allowed.", ephemeral=True)
        vc = interaction.guild.get_channel(self.channel_id)
        if vc:
            await vc.edit(name=self.name.value[:100])
            await interaction.response.send_message(f"✏️ Renamed to `{self.name.value}`", ephemeral=True)


class VCLimitModal(Modal, title="Set User Limit"):
    limit = TextInput(label="Limit (0-99)", placeholder="10", required=True)
    
    def __init__(self, channel_id, owner_id, bot, panel_message_id):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.bot = bot
        self.panel_message_id = panel_message_id
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Not allowed.", ephemeral=True)
        try:
            val = int(self.limit.value)
            if 0 <= val <= 99:
                vc = interaction.guild.get_channel(self.channel_id)
                if vc:
                    await vc.edit(user_limit=val if val > 0 else None)
                    await interaction.response.send_message(f"👥 Limit set to {val if val > 0 else 'unlimited'}.", ephemeral=True)
            else:
                await interaction.response.send_message("Limit must be 0-99.", ephemeral=True)
        except:
            await interaction.response.send_message("Invalid number.", ephemeral=True)


class VCUserSelect(Select):
    def __init__(self, channel_id, owner_id, members, action, bot, panel_message_id):
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.action = action
        self.bot = bot
        self.panel_message_id = panel_message_id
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
                await interaction.response.send_message(f"🚪 Kicked {member.mention}.", ephemeral=True)
        
        elif self.action == "transfer":
            db = Database()
            await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (member.id, self.channel_id))
            await db.close()
            
            old_owner = interaction.guild.get_member(self.owner_id)
            if old_owner:
                await vc.set_permissions(old_owner, overwrite=None)
            await vc.set_permissions(member, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
            
            # Update panel
            db_config = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (interaction.guild.id,))
            if db_config and db_config['panel_channel_id']:
                panel_ch = interaction.guild.get_channel(db_config['panel_channel_id'])
                if panel_ch and self.panel_message_id:
                    try:
                        msg = await panel_ch.fetch_message(self.panel_message_id)
                        new_view = VCPanelView(self.bot, self.channel_id, member.id, self.panel_message_id)
                        await msg.edit(view=new_view)
                    except:
                        pass
            
            await interaction.response.send_message(f"👑 Transferred to {member.mention}.", ephemeral=True)


class Voice(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cleanup_task = bot.loop.create_task(self.cleanup_loop())

    async def cog_unload(self):
        self.cleanup_task.cancel()

    async def cleanup_loop(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                channels = await db.fetchall("SELECT * FROM temp_vc_channels")
                
                for ch_data in channels:
                    guild = self.bot.get_guild(ch_data[1])
                    if not guild:
                        continue
                    
                    vc = guild.get_channel(ch_data[2])
                    if not vc:
                        await db.execute("DELETE FROM temp_vc_channels WHERE id=?", (ch_data[0],))
                        continue
                    
                    if len(vc.members) == 0:
                        await asyncio.sleep(1)
                        vc = guild.get_channel(ch_data[2])
                        if vc and len(vc.members) == 0:
                            # Delete panel message
                            if ch_data[4]:
                                config = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (guild.id,))
                                if config and config['panel_channel_id']:
                                    panel_ch = guild.get_channel(config['panel_channel_id'])
                                    if panel_ch:
                                        try:
                                            msg = await panel_ch.fetch_message(ch_data[4])
                                            await msg.delete()
                                        except:
                                            pass
                            await vc.delete()
                            await db.execute("DELETE FROM temp_vc_channels WHERE id=?", (ch_data[0],))
                            await db.execute("DELETE FROM vc_whitelist WHERE channel_id=?", (ch_data[2],))
                            await db.execute("DELETE FROM vc_blocked WHERE channel_id=?", (ch_data[2],))
                
                await db.close()
            except:
                pass
            await asyncio.sleep(2)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        """Create temp VC when user joins creator channel"""
        if not after.channel:
            # Transfer ownership if owner leaves
            if before.channel:
                db = Database()
                vc_data = await db.fetch("SELECT owner_id, panel_message_id FROM temp_vc_channels WHERE channel_id=?", (before.channel.id,))
                if vc_data:
                    owner = member.guild.get_member(vc_data[0])
                    if (not owner or owner not in before.channel.members) and before.channel.members:
                        new_owner = before.channel.members[0]
                        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (new_owner.id, before.channel.id))
                        await before.channel.set_permissions(new_owner, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
                        
                        # Update panel
                        config = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (member.guild.id,))
                        if config and config['panel_channel_id'] and vc_data[1]:
                            panel_ch = member.guild.get_channel(config['panel_channel_id'])
                            if panel_ch:
                                try:
                                    msg = await panel_ch.fetch_message(vc_data[1])
                                    new_view = VCPanelView(self.bot, before.channel.id, new_owner.id, vc_data[1])
                                    await msg.edit(view=new_view)
                                except:
                                    pass
                await db.close()
            return
        
        # Check if user joined creator channel
        db = Database()
        config = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (member.guild.id,))
        
        if not config or not config['creator_channel_id']:
            await db.close()
            return
        
        if after.channel.id != config['creator_channel_id']:
            await db.close()
            return
        
        panel_channel_id = config.get('panel_channel_id')
        if not panel_channel_id:
            await db.close()
            return
        
        panel_channel = member.guild.get_channel(panel_channel_id)
        if not panel_channel:
            await db.close()
            return
        
        # Create temporary voice channel
        default_name = config.get('default_name') or "{user}'s VC"
        name = default_name.replace("{user}", member.display_name)[:100]
        
        try:
            # Create voice channel
            overwrites = {
                member.guild.default_role: discord.PermissionOverwrite(connect=True),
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
                overwrites=overwrites,
                reason=f"Temp VC created by {member}"
            )
            
            # Move member to new VC
            await member.move_to(vc)
            
            # Send panel message
            view = VCPanelView(self.bot, vc.id, member.id)
            embed = discord.Embed(
                title=f"🍃 Voice Channel Control",
                description=f"**{vc.name}**\nUse the buttons below to control your voice channel.",
                color=Colors.VC,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="👑 Owner", value=member.mention)
            embed.add_field(name="👥 Members", value="1")
            embed.add_field(name="🔢 Limit", value="Unlimited")
            embed.add_field(name="🎵 Bitrate", value=f"{vc.bitrate//1000}kbps")
            embed.set_footer(text="🍃 VC deletes when empty")
            
            panel_msg = await panel_channel.send(embed=embed, view=view)
            view.panel_message_id = panel_msg.id
            
            # Save to database
            await db.execute("""
                INSERT INTO temp_vc_channels (guild_id, channel_id, owner_id, panel_message_id)
                VALUES (?, ?, ?, ?)
            """, (member.guild.id, vc.id, member.id, panel_msg.id))
            
            await db.close()
            
        except Exception as e:
            await db.close()
            print(f"Error creating temp VC: {e}")

    @commands.hybrid_command(name="vcsetup")
    @commands.has_permissions(administrator=True)
    async def vcsetup(self, ctx, creator: discord.VoiceChannel = None, panel: discord.TextChannel = None):
        """Easy VC setup - ,,vcsetup to auto-create channels"""
        await ctx.defer(ephemeral=True)
        
        db = Database()
        
        # Create creator channel if not provided
        if not creator:
            creator = await ctx.guild.create_voice_channel(
                name="🎤 Create VC",
                reason="Auto-created for VC system"
            )
        
        # Create panel channel if not provided
        if not panel:
            overwrites = {
                ctx.guild.default_role: discord.PermissionOverwrite(read_messages=True, send_messages=False),
                ctx.guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
            }
            panel = await ctx.guild.create_text_channel(
                name="🎮 VC Control",
                overwrites=overwrites,
                topic="🍃 Your VC control panel appears here!",
                reason="Auto-created for VC system"
            )
        
        # Check if config exists
        existing = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (ctx.guild.id,))
        
        if existing:
            await db.execute("""
                UPDATE vc_config 
                SET creator_channel_id=?, panel_channel_id=?, default_name=?, inactive_timeout=?
                WHERE guild_id=?
            """, (creator.id, panel.id, "{user}'s VC", 1))
        else:
            await db.execute("""
                INSERT INTO vc_config (guild_id, creator_channel_id, panel_channel_id, default_name, inactive_timeout)
                VALUES (?, ?, ?, ?, ?)
            """, (ctx.guild.id, creator.id, panel.id, "{user}'s VC", 1))
        
        await db.close()
        
        # Send info message
        embed = discord.Embed(
            title="🍃 VC System Ready!",
            description=f"**Join {creator.mention} to create your own temporary voice channel!**\n\n"
                       f"• A control panel will appear here in {panel.mention}\n"
                       f"• Use the buttons to lock, rename, kick, or transfer your VC\n"
                       f"• **VC auto-deletes when everyone leaves**\n\n"
                       f"**Commands:**\n"
                       f"• `,,vcsetup` - Reconfigure (to change channels)\n"
                       f"• `,,vcinfo` - Show VC info",
            color=Colors.SUCCESS
        )
        
        await panel.send(embed=embed)
        await ctx.send(f"🍃 VC System setup complete!\n• Creator Channel: {creator.mention}\n• Panel Channel: {panel.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcinfo")
    async def vcinfo(self, ctx):
        """Show info about your current VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a voice channel first.", ephemeral=True)
        
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ctx.author.voice.channel.id,))
        await db.close()
        
        vc = ctx.author.voice.channel
        embed = discord.Embed(title=f"🍃 {vc.name}", color=Colors.VC)
        embed.add_field(name="👑 Owner", value=f"<@{data[0]}>" if data else "Permanent")
        embed.add_field(name="👥 Members", value=len(vc.members))
        embed.add_field(name="🔢 Limit", value=vc.user_limit or "Unlimited")
        embed.add_field(name="🎵 Bitrate", value=f"{vc.bitrate//1000}kbps")
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="vcclaim")
    async def vcclaim(self, ctx):
        """Claim an abandoned VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a voice channel first.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id, panel_message_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        
        if not data:
            await db.close()
            return await ctx.send("This is not a temporary VC.", ephemeral=True)
        
        owner = ctx.guild.get_member(data[0])
        if owner and owner in vc.members:
            await db.close()
            return await ctx.send("The owner is still in the VC.", ephemeral=True)
        
        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (ctx.author.id, vc.id))
        
        # Update permissions
        if owner:
            await vc.set_permissions(owner, overwrite=None)
        await vc.set_permissions(ctx.author, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
        
        # Update panel
        config = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (ctx.guild.id,))
        if config and config['panel_channel_id'] and data[1]:
            panel_ch = ctx.guild.get_channel(config['panel_channel_id'])
            if panel_ch:
                try:
                    msg = await panel_ch.fetch_message(data[1])
                    new_view = VCPanelView(self.bot, vc.id, ctx.author.id, data[1])
                    await msg.edit(view=new_view)
                except:
                    pass
        
        await db.close()
        await ctx.send("🍃 You now own this VC!", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Voice(bot))