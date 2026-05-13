import discord
from discord.ext import commands
from discord.ui import View, Button, Select, Modal, TextInput
from systems.database import Database
from config import Colors
from datetime import datetime
import asyncio

# GIF URL - Clean Discord CDN link
PANEL_GIF = "https://cdn.discordapp.com/attachments/1494384133915414680/1503906382418546698/re-zero-ram.gif"

class VCPanelView(View):
    def __init__(self, bot, guild_id, panel_message_id=None):
        super().__init__(timeout=None)
        self.bot = bot
        self.guild_id = guild_id
        self.panel_message_id = panel_message_id
        self.last_update = 0  # Track last update time to prevent flooding

    async def get_all_vcs(self, guild):
        """Get ALL active temporary VCs and their owners"""
        db = Database()
        vc_list = []
        try:
            rows = await db.fetchall("SELECT channel_id, owner_id FROM temp_vc_channels WHERE guild_id=?", (guild.id,))
            for row in rows:
                channel_id = row['channel_id'] if hasattr(row, 'keys') else row[0]
                owner_id = row['owner_id'] if hasattr(row, 'keys') else row[1]
                vc = guild.get_channel(channel_id)
                if vc:
                    vc_list.append((vc, owner_id, channel_id))
        except Exception as e:
            print(f"Error getting all VCs: {e}")
        await db.close()
        return vc_list

    async def update_panel(self, guild):
        """Update the panel - shows ALL VCs, prevents flooding"""
        
        # Prevent updates more than once per 2 seconds
        current_time = asyncio.get_event_loop().time()
        if current_time - self.last_update < 2:
            return
        self.last_update = current_time
        
        db = Database()
        try:
            config_row = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (guild.id,))
            if not config_row:
                await db.close()
                return
            panel_channel_id = config_row['panel_channel_id'] if hasattr(config_row, 'keys') else config_row[0]
        except Exception as e:
            print(f"Error getting config: {e}")
            await db.close()
            return
        await db.close()
        
        if not panel_channel_id:
            return
        
        panel_ch = guild.get_channel(panel_channel_id)
        if not panel_ch or not self.panel_message_id:
            return
        
        try:
            msg = await panel_ch.fetch_message(self.panel_message_id)
        except:
            return
        
        # Get all active VCs
        all_vcs = await self.get_all_vcs(guild)
        
        if not all_vcs:
            # No active VCs - Show waiting panel
            embed = discord.Embed(
                title="🎙️ VOICE CONTROL SYSTEM",
                description="```\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n       JOIN THE CREATOR CHANNEL\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n   🎤 Create your temporary voice channel\n   🎛️ Full control panel with buttons\n   ⏱️ Auto-deletes when empty\n\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n```\n**Status:** ⚪ Waiting for users",
                color=0x2d8a4e,
                timestamp=datetime.utcnow()
            )
            embed.set_footer(text="🎙️ Join the creator channel to begin")
            embed.set_image(url=PANEL_GIF)
            await msg.edit(embed=embed, view=self)
            return
        
        # Show ALL active VCs in a list
        embed = discord.Embed(
            title="🎙️ ACTIVE VOICE CHANNELS",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        
        for vc, owner_id, channel_id in all_vcs:
            owner = guild.get_member(owner_id)
            member_count = len(vc.members)
            # VC starts UNLOCKED by default
            is_locked = not vc.permissions_for(guild.default_role).connect
            lock_status = "🔒 LOCKED" if is_locked else "🔓 UNLOCKED"
            
            # Create member list for this VC
            members_list = []
            for m in vc.members[:10]:
                is_owner = "👑" if m.id == owner_id else "🎤"
                members_list.append(f"{is_owner} {m.display_name}")
            members_str = "\n".join(members_list) if members_list else "   No members"
            if len(vc.members) > 10:
                members_str += f"\n   ... +{len(vc.members)-10} more"
            
            # Show if owner is present
            owner_status = "✅ Present" if owner and owner in vc.members else "❌ Absent"
            
            embed.add_field(
                name=f"{lock_status} | {vc.name}",
                value=f"```\nOwner: {owner.display_name if owner else 'Unknown'} ({owner_status})\nMembers: {member_count}\nLimit: {vc.user_limit if vc.user_limit else '∞'}\n━━━━━━━━━━━━━━━━━━━━━━\n{members_str}\n```",
                inline=False
            )
        
        embed.set_footer(text="🎛️ VC starts UNLOCKED | Use buttons to control YOUR VC")
        embed.set_image(url=PANEL_GIF)
        
        await msg.edit(embed=embed, view=self)

    async def get_user_vc_safe(self, interaction):
        """Get the VC the interacting user is in"""
        vc = interaction.user.voice.channel if interaction.user.voice else None
        if not vc:
            return None, None, None
        
        db = Database()
        row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        await db.close()
        
        if row:
            owner_id = row['owner_id'] if hasattr(row, 'keys') else row[0]
            return vc, owner_id, vc.id
        return None, None, None

    # ========== BUTTONS ==========
    
    @discord.ui.button(label="🔒 LOCK", style=discord.ButtonStyle.secondary, row=0)
    async def lock_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_user_vc_safe(interaction)
        if not vc:
            return await interaction.response.send_message("❌ You're not in a temporary VC.", ephemeral=True)
        if interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can lock it.", ephemeral=True)
        await vc.set_permissions(interaction.guild.default_role, connect=False)
        await self.update_panel(interaction.guild)
        await interaction.response.send_message("🔒 VC locked.", ephemeral=True)

    @discord.ui.button(label="🔓 UNLOCK", style=discord.ButtonStyle.secondary, row=0)
    async def unlock_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_user_vc_safe(interaction)
        if not vc:
            return await interaction.response.send_message("❌ You're not in a temporary VC.", ephemeral=True)
        if interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can unlock it.", ephemeral=True)
        await vc.set_permissions(interaction.guild.default_role, connect=None)
        await self.update_panel(interaction.guild)
        await interaction.response.send_message("🔓 VC unlocked.", ephemeral=True)

    @discord.ui.button(label="🔇 MUTE ALL", style=discord.ButtonStyle.secondary, row=0)
    async def muteall_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_user_vc_safe(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can do this.", ephemeral=True)
        for m in vc.members:
            if m.id != owner_id:
                try:
                    await m.edit(mute=True)
                except:
                    pass
        await self.update_panel(interaction.guild)
        await interaction.response.send_message("🔇 Muted all members.", ephemeral=True)

    @discord.ui.button(label="🔊 UNMUTE ALL", style=discord.ButtonStyle.secondary, row=0)
    async def unmuteall_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_user_vc_safe(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can do this.", ephemeral=True)
        for m in vc.members:
            try:
                await m.edit(mute=False)
            except:
                pass
        await self.update_panel(interaction.guild)
        await interaction.response.send_message("🔊 Unmuted all members.", ephemeral=True)

    @discord.ui.button(label="✏️ RENAME", style=discord.ButtonStyle.primary, row=1)
    async def rename_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_user_vc_safe(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can rename.", ephemeral=True)
        modal = VCRenameModal(vc_id, owner_id, self)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="👥 LIMIT", style=discord.ButtonStyle.primary, row=1)
    async def limit_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_user_vc_safe(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can set limit.", ephemeral=True)
        modal = VCLimitModal(vc_id, owner_id, self)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="🎵 BITRATE", style=discord.ButtonStyle.primary, row=1)
    async def bitrate_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_user_vc_safe(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can change bitrate.", ephemeral=True)
        modal = VCBitrateModal(vc_id, owner_id, self)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="🔄 REFRESH", style=discord.ButtonStyle.success, row=1)
    async def refresh_btn(self, interaction, button):
        await self.update_panel(interaction.guild)
        await interaction.response.send_message("🔄 Panel refreshed.", ephemeral=True)

    @discord.ui.button(label="🚪 KICK", style=discord.ButtonStyle.danger, row=2)
    async def kick_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_user_vc_safe(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can kick.", ephemeral=True)
        
        members = [m for m in vc.members if m.id != owner_id]
        if not members:
            return await interaction.response.send_message("❌ No one to kick.", ephemeral=True)
        
        select = VCUserSelect(vc_id, owner_id, members, "kick", self)
        view = View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("Select user to kick:", view=view, ephemeral=True)

    @discord.ui.button(label="👑 TRANSFER", style=discord.ButtonStyle.primary, row=2)
    async def transfer_btn(self, interaction, button):
        vc, owner_id, vc_id = await self.get_user_vc_safe(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can transfer.", ephemeral=True)
        
        members = [m for m in vc.members if m.id != owner_id]
        if not members:
            return await interaction.response.send_message("❌ No one to transfer to.", ephemeral=True)
        
        select = VCUserSelect(vc_id, owner_id, members, "transfer", self)
        view = View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("Select new owner:", view=view, ephemeral=True)

    @discord.ui.button(label="🎤 CLAIM", style=discord.ButtonStyle.success, row=2)
    async def claim_btn(self, interaction, button):
        vc = interaction.user.voice.channel if interaction.user.voice else None
        if not vc:
            return await interaction.response.send_message("❌ You're not in a voice channel.", ephemeral=True)
        
        db = Database()
        row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        
        if not row:
            await db.close()
            return await interaction.response.send_message("❌ This is not a temporary VC.", ephemeral=True)
        
        owner_id = row['owner_id'] if hasattr(row, 'keys') else row[0]
        owner = interaction.guild.get_member(owner_id)
        
        # Check if owner is actually in the VC
        if owner and owner in vc.members:
            await db.close()
            return await interaction.response.send_message(f"❌ The owner {owner.mention} is still in the VC. You cannot claim it.", ephemeral=True)
        
        # Claim ownership
        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (interaction.user.id, vc.id))
        await db.close()
        
        if owner:
            await vc.set_permissions(owner, overwrite=None)
        await vc.set_permissions(interaction.user, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
        
        await self.update_panel(interaction.guild)
        await interaction.response.send_message("👑 You now own this VC!", ephemeral=True)

    @discord.ui.button(label="📋 INFO", style=discord.ButtonStyle.secondary, row=2)
    async def info_btn(self, interaction, button):
        vc = interaction.user.voice.channel if interaction.user.voice else None
        if not vc:
            return await interaction.response.send_message("❌ You're not in a voice channel.", ephemeral=True)
        
        db = Database()
        row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        await db.close()
        
        owner = None
        if row:
            owner_id = row['owner_id'] if hasattr(row, 'keys') else row[0]
            owner = interaction.guild.get_member(owner_id)
        
        embed = discord.Embed(
            title=f"🎙️ VC INFO: {vc.name}",
            description=f"```\nOwner: {owner.display_name if owner else 'Permanent'}\nMembers: {len(vc.members)}\nLimit: {vc.user_limit if vc.user_limit else 'Unlimited'}\nBitrate: {vc.bitrate // 1000}kbps\nCreated: {vc.created_at.strftime('%Y-%m-%d %H:%M:%S')}\n```",
            color=0x2d8a4e
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)


class VCRenameModal(Modal, title="Rename Channel"):
    name = TextInput(label="New name", placeholder="My Awesome VC", max_length=100, required=True)
    
    def __init__(self, channel_id, owner_id, panel_view):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.panel_view = panel_view
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Not allowed.", ephemeral=True)
        vc = interaction.guild.get_channel(self.channel_id)
        if vc:
            await vc.edit(name=self.name.value[:100])
            await self.panel_view.update_panel(interaction.guild)
            await interaction.response.send_message(f"✏️ Renamed to `{self.name.value}`", ephemeral=True)


class VCLimitModal(Modal, title="Set User Limit"):
    limit = TextInput(label="Limit (0-99)", placeholder="10", required=True)
    
    def __init__(self, channel_id, owner_id, panel_view):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.panel_view = panel_view
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Not allowed.", ephemeral=True)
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


class VCBitrateModal(Modal, title="Set Bitrate"):
    bitrate = TextInput(label="Bitrate (kbps)", placeholder="64, 96, 128", required=True)
    
    def __init__(self, channel_id, owner_id, panel_view):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.panel_view = panel_view
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Not allowed.", ephemeral=True)
        try:
            val = int(self.bitrate.value)
            if 8 <= val <= 384:
                vc = interaction.guild.get_channel(self.channel_id)
                if vc:
                    await vc.edit(bitrate=val * 1000)
                    await self.panel_view.update_panel(interaction.guild)
                    await interaction.response.send_message(f"🎵 Bitrate set to {val}kbps.", ephemeral=True)
            else:
                await interaction.response.send_message("Bitrate must be 8-384 kbps.", ephemeral=True)
        except:
            await interaction.response.send_message("Invalid number.", ephemeral=True)


class VCUserSelect(Select):
    def __init__(self, channel_id, owner_id, members, action, panel_view):
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.action = action
        self.panel_view = panel_view
        options = [discord.SelectOption(label=m.display_name[:100], value=str(m.id)) for m in members[:25]]
        super().__init__(placeholder=f"Select user to {action}...", options=options)
    
    async def callback(self, interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Only VC owner can do this.", ephemeral=True)
        
        member = interaction.guild.get_member(int(self.values[0]))
        vc = interaction.guild.get_channel(self.channel_id)
        
        if not vc:
            return await interaction.response.send_message("❌ VC not found.", ephemeral=True)
        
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
        self.last_panel_update = {}
        self.update_lock = asyncio.Lock()

    async def panel_update_loop(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                async with self.update_lock:
                    db = Database()
                    rows = await db.fetchall("SELECT guild_id, panel_channel_id FROM vc_config")
                    await db.close()
                    
                    for row in rows:
                        guild_id = row['guild_id'] if hasattr(row, 'keys') else row[0]
                        panel_channel_id = row['panel_channel_id'] if hasattr(row, 'keys') else row[1]
                        
                        guild = self.bot.get_guild(guild_id)
                        if not guild:
                            continue
                        
                        panel_ch = guild.get_channel(panel_channel_id)
                        if not panel_ch:
                            continue
                        
                        async for msg in panel_ch.history(limit=50):
                            if msg.author == self.bot.user and msg.embeds:
                                view = VCPanelView(self.bot, guild.id, msg.id)
                                await view.update_panel(guild)
                                break
                                
            except Exception as e:
                pass
            await asyncio.sleep(10)  # Update every 10 seconds (reduced flooding)

    async def cleanup_loop(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                rows = await db.fetchall("SELECT id, guild_id, channel_id FROM temp_vc_channels")
                
                for row in rows:
                    row_id = row['id'] if hasattr(row, 'keys') else row[0]
                    guild_id = row['guild_id'] if hasattr(row, 'keys') else row[1]
                    channel_id = row['channel_id'] if hasattr(row, 'keys') else row[2]
                    
                    guild = self.bot.get_guild(guild_id)
                    if not guild:
                        await db.execute("DELETE FROM temp_vc_channels WHERE id=?", (row_id,))
                        continue
                    
                    vc = guild.get_channel(channel_id)
                    if not vc:
                        await db.execute("DELETE FROM temp_vc_channels WHERE id=?", (row_id,))
                        continue
                    
                    if len(vc.members) == 0:
                        await vc.delete()
                        await db.execute("DELETE FROM temp_vc_channels WHERE id=?", (row_id,))
                await db.close()
            except Exception as e:
                pass
            await asyncio.sleep(5)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if member.bot:
            return
        
        # Handle joining creator channel
        if after.channel:
            db = Database()
            config = await db.fetch("SELECT creator_channel_id, panel_channel_id, default_name FROM vc_config WHERE guild_id=?", (member.guild.id,))
            
            if config:
                creator_id = config['creator_channel_id'] if hasattr(config, 'keys') else config[0]
                panel_id = config['panel_channel_id'] if hasattr(config, 'keys') else config[1]
                default_name = config['default_name'] if hasattr(config, 'keys') and 'default_name' in config else "{user}'s VC"
                
                if after.channel.id == creator_id:
                    await asyncio.sleep(0.5)
                    
                    # Check if user already has a VC
                    existing = await db.fetch("SELECT channel_id FROM temp_vc_channels WHERE guild_id=? AND owner_id=?", (member.guild.id, member.id))
                    
                    if existing:
                        existing_id = existing['channel_id'] if hasattr(existing, 'keys') else existing[0]
                        existing_vc = member.guild.get_channel(existing_id)
                        if existing_vc:
                            await member.move_to(existing_vc)
                        await db.close()
                        return
                    
                    # Create new VC - UNLOCKED BY DEFAULT (no restrictions)
                    name = default_name.replace("{user}", member.display_name)[:100]
                    category = after.channel.category
                    
                    # VC starts unlocked - anyone can join
                    overwrites = {
                        member.guild.default_role: discord.PermissionOverwrite(connect=True),  # Anyone can join
                        member: discord.PermissionOverwrite(
                            connect=True,
                            manage_channels=True,
                            mute_members=True,
                            deafen_members=True,
                            move_members=True
                        )
                    }
                    
                    vc = await member.guild.create_voice_channel(
                        name=name,
                        category=category,
                        overwrites=overwrites,
                        bitrate=96000,
                        reason=f"Temporary VC created by {member}"
                    )
                    
                    await member.move_to(vc)
                    
                    await db.execute("""
                        INSERT INTO temp_vc_channels (guild_id, channel_id, owner_id)
                        VALUES (?, ?, ?)
                    """, (member.guild.id, vc.id, member.id))
                    
                    # Update panel
                    if panel_id:
                        panel_ch = member.guild.get_channel(panel_id)
                        if panel_ch:
                            async for msg in panel_ch.history(limit=50):
                                if msg.author == self.bot.user and msg.embeds:
                                    await msg.delete()
                                    break
                            
                            view = VCPanelView(self.bot, member.guild.id)
                            embed = discord.Embed(
                                title="🎙️ VOICE CONTROL SYSTEM",
                                description=f"```\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n  YOUR VC IS NOW ACTIVE!\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n   VC Name: {vc.name}\n   Owner: {member.display_name}\n\n   Use the buttons below to control your VC!\n   VC is UNLOCKED by default\n\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n```",
                                color=0x2d8a4e,
                                timestamp=datetime.utcnow()
                            )
                            embed.set_image(url=PANEL_GIF)
                            panel_msg = await panel_ch.send(embed=embed, view=view)
                            view.panel_message_id = panel_msg.id
                    
                    await db.close()
                    return
            
            await db.close()
        
        # Handle leaving VC with ownership transfer
        if before.channel and not after.channel:
            db = Database()
            vc_data = await db.fetch("SELECT owner_id, id FROM temp_vc_channels WHERE channel_id=?", (before.channel.id,))
            
            if vc_data:
                owner_id = vc_data['owner_id'] if hasattr(vc_data, 'keys') else vc_data[0]
                vc_id = vc_data['id'] if hasattr(vc_data, 'keys') else vc_data[1]
                vc = before.channel
                
                # If owner left but there are other members, transfer ownership to the first member
                if owner_id == member.id and vc.members:
                    new_owner = vc.members[0]
                    await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE id=?", (new_owner.id, vc_id))
                    await vc.set_permissions(member, overwrite=None)
                    await vc.set_permissions(new_owner, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
            
            await db.close()
        
        # Update panel with rate limiting (once per 2 seconds max)
        current_time = asyncio.get_event_loop().time()
        last_update = getattr(self, '_last_panel_update_time', 0)
        if current_time - last_update >= 2:
            self._last_panel_update_time = current_time
            db = Database()
            config = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (member.guild.id,))
            if config:
                panel_id = config['panel_channel_id'] if hasattr(config, 'keys') else config[0]
                panel_ch = member.guild.get_channel(panel_id)
                if panel_ch:
                    async for msg in panel_ch.history(limit=50):
                        if msg.author == self.bot.user and msg.embeds:
                            view = VCPanelView(self.bot, member.guild.id, msg.id)
                            await view.update_panel(member.guild)
                            break
            await db.close()

    # ========== VC COMMANDS ==========
    
    @commands.group(name="vc", invoke_without_command=True)
    async def vc_group(self, ctx):
        """Voice channel control commands"""
        embed = discord.Embed(
            title="🎙️ VC COMMANDS",
            description="```\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n   VOICE CHANNEL COMMANDS\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n   🎤 ,,vc setup      - Setup VC system (admin)\n   🎤 ,,vc create     - Create your own VC\n   🔒 ,,vc lock       - Lock your VC\n   🔓 ,,vc unlock     - Unlock your VC\n   ✏️ ,,vc rename <n> - Rename your VC\n   👥 ,,vc limit <n>  - Set user limit\n   🎵 ,,vc bitrate <n>- Set bitrate (8-384)\n   👑 ,,vc transfer @u- Transfer ownership\n   🎤 ,,vc claim      - Claim empty VC\n   🚪 ,,vc kick @u    - Kick from VC\n   📋 ,,vc info       - Show VC info\n\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n```",
            color=0x2d8a4e
        )
        embed.set_footer(text="🎙️ Use ,,vc <command> for details")
        await ctx.send(embed=embed, ephemeral=True)

    @vc_group.command(name="setup")
    @commands.has_permissions(administrator=True)
    async def vc_setup(self, ctx, creator: discord.VoiceChannel = None, panel: discord.TextChannel = None):
        """Setup the VC system"""
        await ctx.defer(ephemeral=True)
        
        db = Database()
        
        if not creator:
            creator = await ctx.guild.create_voice_channel(name="🎙️ CREATE VC")
        
        if not panel:
            overwrites = {
                ctx.guild.default_role: discord.PermissionOverwrite(send_messages=False),
                ctx.guild.me: discord.PermissionOverwrite(send_messages=True)
            }
            panel = await ctx.guild.create_text_channel(
                name="🎙️ vc-control",
                overwrites=overwrites,
                topic="Voice control panel - Join the creator channel to start!"
            )
        
        existing = await db.fetch("SELECT guild_id FROM vc_config WHERE guild_id=?", (ctx.guild.id,))
        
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
            title="🎙️ VOICE CONTROL SYSTEM",
            description="```\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n       JOIN THE CREATOR CHANNEL\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n   🎤 Create your temporary voice channel\n   🎛️ Full control panel with buttons\n   ⏱️ Auto-deletes when empty\n   🔓 VC starts UNLOCKED by default\n\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n```\n**Status:** ⚪ Waiting for users",
            color=0x2d8a4e
        )
        embed.set_footer(text="🎙️ Join the creator channel to begin")
        embed.set_image(url=PANEL_GIF)
        panel_msg = await panel.send(embed=embed, view=view)
        view.panel_message_id = panel_msg.id
        
        await ctx.send(f"✅ VC System setup complete!\nCreator: {creator.mention}\nPanel: {panel.mention}", ephemeral=True)

    @vc_group.command(name="create")
    async def vc_create(self, ctx):
        """Create your own voice channel"""
        if ctx.author.voice:
            return await ctx.send("❌ You're already in a voice channel.", ephemeral=True)
        
        db = Database()
        config = await db.fetch("SELECT creator_channel_id, panel_channel_id, default_name FROM vc_config WHERE guild_id=?", (ctx.guild.id,))
        
        if not config:
            await db.close()
            return await ctx.send("❌ VC system not set up. Ask an admin to run `,,vc setup`", ephemeral=True)
        
        creator_id = config['creator_channel_id'] if hasattr(config, 'keys') else config[0]
        panel_id = config['panel_channel_id'] if hasattr(config, 'keys') else config[1]
        default_name = config['default_name'] if hasattr(config, 'keys') and 'default_name' in config else "{user}'s VC"
        
        creator_ch = ctx.guild.get_channel(creator_id)
        if not creator_ch:
            await db.close()
            return await ctx.send("❌ Creator channel not found.", ephemeral=True)
        
        name = default_name.replace("{user}", ctx.author.display_name)[:100]
        
        # VC starts UNLOCKED
        overwrites = {
            ctx.guild.default_role: discord.PermissionOverwrite(connect=True),  # Anyone can join
            ctx.author: discord.PermissionOverwrite(
                connect=True,
                manage_channels=True,
                mute_members=True,
                deafen_members=True,
                move_members=True
            )
        }
        
        vc = await ctx.guild.create_voice_channel(
            name=name,
            category=creator_ch.category,
            overwrites=overwrites,
            bitrate=96000,
            reason=f"Temporary VC created by {ctx.author}"
        )
        
        await ctx.author.move_to(vc)
        
        await db.execute("""
            INSERT INTO temp_vc_channels (guild_id, channel_id, owner_id)
            VALUES (?, ?, ?)
        """, (ctx.guild.id, vc.id, ctx.author.id))
        await db.close()
        
        # Update panel
        if panel_id:
            panel_ch = ctx.guild.get_channel(panel_id)
            if panel_ch:
                async for msg in panel_ch.history(limit=50):
                    if msg.author == self.bot.user and msg.embeds:
                        await msg.delete()
                        break
                
                view = VCPanelView(self.bot, ctx.guild.id)
                embed = discord.Embed(
                    title="🎙️ VOICE CONTROL SYSTEM",
                    description=f"```\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n  YOUR VC IS NOW ACTIVE!\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n   VC Name: {vc.name}\n   Owner: {ctx.author.display_name}\n\n   Use the buttons below to control your VC!\n   VC is UNLOCKED by default\n\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n```",
                    color=0x2d8a4e,
                    timestamp=datetime.utcnow()
                )
                embed.set_image(url=PANEL_GIF)
                panel_msg = await panel_ch.send(embed=embed, view=view)
                view.panel_message_id = panel_msg.id
        
        await ctx.send(f"✅ Created VC: {vc.mention}", ephemeral=True)

    @vc_group.command(name="lock")
    async def vc_lock(self, ctx):
        """Lock your voice channel"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        db = Database()
        row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ctx.author.voice.channel.id,))
        await db.close()
        
        if not row:
            return await ctx.send("❌ You don't own this VC.", ephemeral=True)
        
        owner_id = row['owner_id'] if hasattr(row, 'keys') else row[0]
        if owner_id != ctx.author.id:
            return await ctx.send("❌ You don't own this VC.", ephemeral=True)
        
        await ctx.author.voice.channel.set_permissions(ctx.guild.default_role, connect=False)
        await ctx.send("🔒 VC locked.", ephemeral=True)

    @vc_group.command(name="unlock")
    async def vc_unlock(self, ctx):
        """Unlock your voice channel"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        db = Database()
        row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ctx.author.voice.channel.id,))
        await db.close()
        
        if not row:
            return await ctx.send("❌ You don't own this VC.", ephemeral=True)
        
        owner_id = row['owner_id'] if hasattr(row, 'keys') else row[0]
        if owner_id != ctx.author.id:
            return await ctx.send("❌ You don't own this VC.", ephemeral=True)
        
        await ctx.author.voice.channel.set_permissions(ctx.guild.default_role, connect=None)
        await ctx.send("🔓 VC unlocked.", ephemeral=True)

    @vc_group.command(name="rename")
    async def vc_rename(self, ctx, *, name: str):
        """Rename your voice channel"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        db = Database()
        row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ctx.author.voice.channel.id,))
        await db.close()
        
        if not row:
            return await ctx.send("❌ You don't own this VC.", ephemeral=True)
        
        owner_id = row['owner_id'] if hasattr(row, 'keys') else row[0]
        if owner_id != ctx.author.id:
            return await ctx.send("❌ You don't own this VC.", ephemeral=True)
        
        await ctx.author.voice.channel.edit(name=name[:100])
        await ctx.send(f"✏️ Renamed to `{name}`", ephemeral=True)

    @vc_group.command(name="limit")
    async def vc_limit(self, ctx, limit: int):
        """Set user limit (0-99, 0 = unlimited)"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        if limit < 0 or limit > 99:
            return await ctx.send("❌ Limit must be 0-99.", ephemeral=True)
        
        db = Database()
        row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ctx.author.voice.channel.id,))
        await db.close()
        
        if not row:
            return await ctx.send("❌ You don't own this VC.", ephemeral=True)
        
        owner_id = row['owner_id'] if hasattr(row, 'keys') else row[0]
        if owner_id != ctx.author.id:
            return await ctx.send("❌ You don't own this VC.", ephemeral=True)
        
        await ctx.author.voice.channel.edit(user_limit=limit if limit > 0 else None)
        await ctx.send(f"👥 Limit set to {limit if limit > 0 else 'unlimited'}", ephemeral=True)

    @vc_group.command(name="bitrate")
    async def vc_bitrate(self, ctx, bitrate: int):
        """Set bitrate (8-384 kbps)"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        if bitrate < 8 or bitrate > 384:
            return await ctx.send("❌ Bitrate must be 8-384 kbps.", ephemeral=True)
        
        db = Database()
        row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ctx.author.voice.channel.id,))
        await db.close()
        
        if not row:
            return await ctx.send("❌ You don't own this VC.", ephemeral=True)
        
        owner_id = row['owner_id'] if hasattr(row, 'keys') else row[0]
        if owner_id != ctx.author.id:
            return await ctx.send("❌ You don't own this VC.", ephemeral=True)
        
        await ctx.author.voice.channel.edit(bitrate=bitrate * 1000)
        await ctx.send(f"🎵 Bitrate set to {bitrate}kbps", ephemeral=True)

    @vc_group.command(name="transfer")
    async def vc_transfer(self, ctx, user: discord.Member):
        """Transfer VC ownership"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        
        if user not in vc.members:
            return await ctx.send("❌ User is not in your VC.", ephemeral=True)
        
        db = Database()
        row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        
        if not row:
            await db.close()
            return await ctx.send("❌ You don't own this VC.", ephemeral=True)
        
        owner_id = row['owner_id'] if hasattr(row, 'keys') else row[0]
        if owner_id != ctx.author.id:
            await db.close()
            return await ctx.send("❌ You don't own this VC.", ephemeral=True)
        
        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (user.id, vc.id))
        await db.close()
        
        await vc.set_permissions(ctx.author, overwrite=None)
        await vc.set_permissions(user, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
        
        await ctx.send(f"👑 Transferred to {user.mention}", ephemeral=True)

    @vc_group.command(name="claim")
    async def vc_claim(self, ctx):
        """Claim ownership of an empty VC"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        
        db = Database()
        row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        
        if not row:
            await db.close()
            return await ctx.send("❌ This is not a temporary VC.", ephemeral=True)
        
        owner_id = row['owner_id'] if hasattr(row, 'keys') else row[0]
        owner = ctx.guild.get_member(owner_id)
        
        if owner and owner in vc.members:
            await db.close()
            return await ctx.send(f"❌ The owner {owner.mention} is still in the VC.", ephemeral=True)
        
        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (ctx.author.id, vc.id))
        await db.close()
        
        if owner:
            await vc.set_permissions(owner, overwrite=None)
        await vc.set_permissions(ctx.author, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
        
        await ctx.send("👑 You now own this VC!", ephemeral=True)

    @vc_group.command(name="kick")
    async def vc_kick(self, ctx, user: discord.Member):
        """Kick a user from your VC"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        
        if user not in vc.members:
            return await ctx.send("❌ User not in your VC.", ephemeral=True)
        
        db = Database()
        row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        
        if not row:
            await db.close()
            return await ctx.send("❌ You don't own this VC.", ephemeral=True)
        
        owner_id = row['owner_id'] if hasattr(row, 'keys') else row[0]
        if owner_id != ctx.author.id:
            await db.close()
            return await ctx.send("❌ You don't own this VC.", ephemeral=True)
        
        await db.close()
        await user.move_to(None)
        
        await ctx.send(f"🚪 Kicked {user.mention}", ephemeral=True)

    @vc_group.command(name="info")
    async def vc_info(self, ctx):
        """Show VC info"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        
        db = Database()
        row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        await db.close()
        
        owner = None
        if row:
            owner_id = row['owner_id'] if hasattr(row, 'keys') else row[0]
            owner = ctx.guild.get_member(owner_id)
        
        embed = discord.Embed(
            title=f"🎙️ {vc.name}",
            description=f"```\nOwner: {owner.display_name if owner else 'Permanent'}\nMembers: {len(vc.members)}\nLimit: {vc.user_limit if vc.user_limit else 'Unlimited'}\nBitrate: {vc.bitrate // 1000}kbps\nCreated: {vc.created_at.strftime('%Y-%m-%d %H:%M:%S')}\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Voice(bot))