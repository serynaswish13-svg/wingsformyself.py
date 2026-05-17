import discord
from discord.ext import commands
from discord.ui import View, Button, Select, Modal, TextInput
from systems.database import Database
from datetime import datetime
import asyncio
from typing import Optional, List, Dict, Any, Tuple

# Try to import Colors, fallback if not available
try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2d8a4e
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c

# GIF URL - Clean Discord CDN link
PANEL_GIF = "https://cdn.discordapp.com/attachments/1494384133915414680/1503906382418546698/re-zero-ram.gif"


# ========== VC PANEL VIEW ==========

class VCPanelView(View):
    """Interactive panel for controlling temporary voice channels"""
    
    def __init__(self, bot: commands.Bot, guild_id: int, panel_message_id: Optional[int] = None):
        super().__init__(timeout=None)
        self.bot = bot
        self.guild_id = guild_id
        self.panel_message_id = panel_message_id
        self._last_update: float = 0
        self._update_lock = asyncio.Lock()

    async def _get_all_vcs(self, guild: discord.Guild) -> List[Tuple[discord.VoiceChannel, int, int]]:
        """Get ALL active temporary VCs and their owners"""
        db = Database()
        try:
            rows = await db.fetchall(
                "SELECT channel_id, owner_id FROM temp_vc_channels WHERE guild_id = ?",
                (guild.id,)
            )
            
            vc_list = []
            for row in rows:
                channel_id = row['channel_id']
                owner_id = row['owner_id']
                vc = guild.get_channel(channel_id)
                if vc and isinstance(vc, discord.VoiceChannel):
                    vc_list.append((vc, owner_id, channel_id))
            return vc_list
        finally:
            await db.close()

    async def _update_panel(self, guild: discord.Guild) -> bool:
        """Update the panel - shows ALL VCs with rate limiting"""
        
        # Rate limit: once per 2 seconds
        now = asyncio.get_event_loop().time()
        if now - self._last_update < 2:
            return False
        self._last_update = now
        
        async with self._update_lock:
            db = Database()
            try:
                config = await db.fetchone(
                    "SELECT panel_channel_id FROM vc_config WHERE guild_id = ?",
                    (guild.id,)
                )
                if not config or not config.get('panel_channel_id'):
                    return False
                
                panel_channel_id = config['panel_channel_id']
            finally:
                await db.close()
            
            panel_ch = guild.get_channel(panel_channel_id)
            if not panel_ch or not self.panel_message_id:
                return False
            
            try:
                msg = await panel_ch.fetch_message(self.panel_message_id)
            except (discord.NotFound, discord.Forbidden):
                return False
            
            # Get all active VCs
            all_vcs = await self._get_all_vcs(guild)
            
            if not all_vcs:
                # No active VCs - Show waiting panel
                embed = discord.Embed(
                    title="🎙️ VOICE CONTROL SYSTEM",
                    description="```\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n       JOIN THE CREATOR CHANNEL\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n   🎤 Create your temporary voice channel\n   🎛️ Full control panel with buttons\n   ⏱️ Auto-deletes when empty\n\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n```\n**Status:** ⚪ Waiting for users",
                    color=Colors.PRIMARY,
                    timestamp=datetime.utcnow()
                )
                embed.set_footer(text="🎙️ Join the creator channel to begin")
                embed.set_image(url=PANEL_GIF)
                await msg.edit(embed=embed, view=self)
                return True
            
            # Show ALL active VCs in a list
            embed = discord.Embed(
                title="🎙️ ACTIVE VOICE CHANNELS",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            
            for vc, owner_id, channel_id in all_vcs:
                owner = guild.get_member(owner_id)
                member_count = len(vc.members)
                
                # Check lock status (VC starts UNLOCKED by default)
                is_locked = False
                if guild.default_role in vc.overwrites:
                    overwrite = vc.overwrites[guild.default_role]
                    is_locked = overwrite.connect is False
                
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
            return True

    async def _get_user_vc(self, interaction: discord.Interaction) -> Tuple[Optional[discord.VoiceChannel], Optional[int], Optional[int]]:
        """Get the VC the interacting user is in and its owner"""
        if not interaction.user.voice:
            return None, None, None
        
        vc = interaction.user.voice.channel
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (vc.id,)
            )
            if row:
                return vc, row['owner_id'], vc.id
            return None, None, None
        finally:
            await db.close()

    # ========== BUTTONS ==========
    
    @discord.ui.button(label="🔒 LOCK", style=discord.ButtonStyle.secondary, row=0)
    async def lock_btn(self, interaction: discord.Interaction, button: Button):
        vc, owner_id, vc_id = await self._get_user_vc(interaction)
        if not vc:
            return await interaction.response.send_message("❌ You're not in a temporary VC.", ephemeral=True)
        if interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can lock it.", ephemeral=True)
        
        await vc.set_permissions(interaction.guild.default_role, connect=False)
        await self._update_panel(interaction.guild)
        await interaction.response.send_message("🔒 VC locked. Others cannot join.", ephemeral=True)

    @discord.ui.button(label="🔓 UNLOCK", style=discord.ButtonStyle.secondary, row=0)
    async def unlock_btn(self, interaction: discord.Interaction, button: Button):
        vc, owner_id, vc_id = await self._get_user_vc(interaction)
        if not vc:
            return await interaction.response.send_message("❌ You're not in a temporary VC.", ephemeral=True)
        if interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can unlock it.", ephemeral=True)
        
        await vc.set_permissions(interaction.guild.default_role, overwrite=None)
        await self._update_panel(interaction.guild)
        await interaction.response.send_message("🔓 VC unlocked. Anyone can now join.", ephemeral=True)

    @discord.ui.button(label="🔇 MUTE ALL", style=discord.ButtonStyle.secondary, row=0)
    async def muteall_btn(self, interaction: discord.Interaction, button: Button):
        vc, owner_id, vc_id = await self._get_user_vc(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can do this.", ephemeral=True)
        
        muted = 0
        for m in vc.members:
            if m.id != owner_id and not m.voice.mute:
                try:
                    await m.edit(mute=True)
                    muted += 1
                except Exception:
                    pass
        
        await self._update_panel(interaction.guild)
        await interaction.response.send_message(f"🔇 Muted {muted} members.", ephemeral=True)

    @discord.ui.button(label="🔊 UNMUTE ALL", style=discord.ButtonStyle.secondary, row=0)
    async def unmuteall_btn(self, interaction: discord.Interaction, button: Button):
        vc, owner_id, vc_id = await self._get_user_vc(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can do this.", ephemeral=True)
        
        unmuted = 0
        for m in vc.members:
            if m.voice.mute:
                try:
                    await m.edit(mute=False)
                    unmuted += 1
                except Exception:
                    pass
        
        await self._update_panel(interaction.guild)
        await interaction.response.send_message(f"🔊 Unmuted {unmuted} members.", ephemeral=True)

    @discord.ui.button(label="✏️ RENAME", style=discord.ButtonStyle.primary, row=1)
    async def rename_btn(self, interaction: discord.Interaction, button: Button):
        vc, owner_id, vc_id = await self._get_user_vc(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can rename.", ephemeral=True)
        
        modal = VCRenameModal(vc_id, owner_id, self)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="👥 LIMIT", style=discord.ButtonStyle.primary, row=1)
    async def limit_btn(self, interaction: discord.Interaction, button: Button):
        vc, owner_id, vc_id = await self._get_user_vc(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can set limit.", ephemeral=True)
        
        modal = VCLimitModal(vc_id, owner_id, self)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="🎵 BITRATE", style=discord.ButtonStyle.primary, row=1)
    async def bitrate_btn(self, interaction: discord.Interaction, button: Button):
        vc, owner_id, vc_id = await self._get_user_vc(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can change bitrate.", ephemeral=True)
        
        modal = VCBitrateModal(vc_id, owner_id, self)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="🔄 REFRESH", style=discord.ButtonStyle.success, row=1)
    async def refresh_btn(self, interaction: discord.Interaction, button: Button):
        await self._update_panel(interaction.guild)
        await interaction.response.send_message("🔄 Panel refreshed.", ephemeral=True)

    @discord.ui.button(label="🚪 KICK VC", style=discord.ButtonStyle.danger, row=2)
    async def kick_from_vc_btn(self, interaction: discord.Interaction, button: Button):
        """Kick a user from your VC (from panel)"""
        vc, owner_id, vc_id = await self._get_user_vc(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can kick users.", ephemeral=True)
        
        # Get members in the VC (excluding owner)
        members_in_vc = [m for m in vc.members if m.id != owner_id]
        if not members_in_vc:
            return await interaction.response.send_message("❌ No other users in your VC to kick.", ephemeral=True)
        
        select = VCUserSelect(vc_id, owner_id, members_in_vc, "kick", self)
        view = View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("🚪 Select user to kick from your VC:", view=view, ephemeral=True)

    @discord.ui.button(label="👑 TRANSFER", style=discord.ButtonStyle.primary, row=2)
    async def transfer_btn(self, interaction: discord.Interaction, button: Button):
        vc, owner_id, vc_id = await self._get_user_vc(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can transfer.", ephemeral=True)
        
        members = [m for m in vc.members if m.id != owner_id]
        if not members:
            return await interaction.response.send_message("❌ No one to transfer to.", ephemeral=True)
        
        select = VCUserSelect(vc_id, owner_id, members, "transfer", self)
        view = View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("👑 Select new owner:", view=view, ephemeral=True)

    @discord.ui.button(label="🎤 CLAIM", style=discord.ButtonStyle.success, row=2)
    async def claim_btn(self, interaction: discord.Interaction, button: Button):
        if not interaction.user.voice:
            return await interaction.response.send_message("❌ You're not in a voice channel.", ephemeral=True)
        
        vc = interaction.user.voice.channel
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (vc.id,)
            )
            
            if not row:
                return await interaction.response.send_message("❌ This is not a temporary VC.", ephemeral=True)
            
            owner_id = row['owner_id']
            owner = interaction.guild.get_member(owner_id)
            
            # Check if owner is actually in the VC
            if owner and owner in vc.members:
                return await interaction.response.send_message(f"❌ The owner {owner.mention} is still in the VC. You cannot claim it.", ephemeral=True)
            
            # Claim ownership
            await db.execute(
                "UPDATE temp_vc_channels SET owner_id = ? WHERE channel_id = ?",
                (interaction.user.id, vc.id)
            )
            
            if owner:
                await vc.set_permissions(owner, overwrite=None)
            await vc.set_permissions(
                interaction.user,
                connect=True,
                manage_channels=True,
                mute_members=True,
                deafen_members=True,
                move_members=True
            )
            
            await self._update_panel(interaction.guild)
            await interaction.response.send_message("👑 You now own this VC!", ephemeral=True)
            
        finally:
            await db.close()

    @discord.ui.button(label="📋 INFO", style=discord.ButtonStyle.secondary, row=2)
    async def info_btn(self, interaction: discord.Interaction, button: Button):
        if not interaction.user.voice:
            return await interaction.response.send_message("❌ You're not in a voice channel.", ephemeral=True)
        
        vc = interaction.user.voice.channel
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (vc.id,)
            )
            
            owner = None
            if row:
                owner = interaction.guild.get_member(row['owner_id'])
            
            embed = discord.Embed(
                title=f"🎙️ VC INFO: {vc.name}",
                description=f"```\nOwner: {owner.display_name if owner else 'Permanent'}\nMembers: {len(vc.members)}\nLimit: {vc.user_limit if vc.user_limit else 'Unlimited'}\nBitrate: {vc.bitrate // 1000}kbps\nCreated: {vc.created_at.strftime('%Y-%m-%d %H:%M:%S')}\n```",
                color=Colors.PRIMARY
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
        finally:
            await db.close()

    # ========== NEW PERMIT BUTTONS (ROW 3) ==========
    
    @discord.ui.button(label="✅ PERMIT", style=discord.ButtonStyle.success, row=3)
    async def permit_btn(self, interaction: discord.Interaction, button: Button):
        """Permit a specific user to join your locked VC"""
        vc, owner_id, vc_id = await self._get_user_vc(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can permit users.", ephemeral=True)
        
        # Check if VC is locked
        is_locked = False
        if interaction.guild.default_role in vc.overwrites:
            overwrite = vc.overwrites[interaction.guild.default_role]
            is_locked = overwrite.connect is False
        
        if not is_locked:
            return await interaction.response.send_message("❌ Your VC is not locked. Lock it first with the 🔒 LOCK button.", ephemeral=True)
        
        # Get members in the VC
        members_in_vc = [m for m in vc.members if m.id != owner_id]
        if not members_in_vc:
            return await interaction.response.send_message("❌ No other users in your VC to permit.", ephemeral=True)
        
        select = VCUserSelect(vc_id, owner_id, members_in_vc, "permit", self)
        view = View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("✅ Select user to permit (allow them to join even when locked):", view=view, ephemeral=True)

    @discord.ui.button(label="🚫 UNPERMIT", style=discord.ButtonStyle.danger, row=3)
    async def unpermit_btn(self, interaction: discord.Interaction, button: Button):
        """Remove permit from a user"""
        vc, owner_id, vc_id = await self._get_user_vc(interaction)
        if not vc or interaction.user.id != owner_id:
            return await interaction.response.send_message("❌ Only the VC owner can unpermit users.", ephemeral=True)
        
        # Find users with permit overrides
        permitted_users = []
        for target, overwrite in vc.overwrites.items():
            if isinstance(target, discord.Member) and target.id != owner_id:
                if overwrite.connect is True:
                    permitted_users.append(target)
        
        if not permitted_users:
            return await interaction.response.send_message("📋 No users have been permitted to join your locked VC.", ephemeral=True)
        
        select = VCUserSelect(vc_id, owner_id, permitted_users, "unpermit", self)
        view = View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("🚫 Select user to remove permit from:", view=view, ephemeral=True)


# ========== MODALS ==========

class VCRenameModal(Modal, title="Rename Channel"):
    name = TextInput(label="New name", placeholder="My Awesome VC", max_length=100, required=True)
    
    def __init__(self, channel_id: int, owner_id: int, panel_view: VCPanelView):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.panel_view = panel_view
    
    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Not allowed.", ephemeral=True)
        
        vc = interaction.guild.get_channel(self.channel_id)
        if vc:
            await vc.edit(name=self.name.value[:100])
            await self.panel_view._update_panel(interaction.guild)
            await interaction.response.send_message(f"✏️ Renamed to `{self.name.value}`", ephemeral=True)


class VCLimitModal(Modal, title="Set User Limit"):
    limit = TextInput(label="Limit (0-99)", placeholder="10", required=True)
    
    def __init__(self, channel_id: int, owner_id: int, panel_view: VCPanelView):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.panel_view = panel_view
    
    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Not allowed.", ephemeral=True)
        
        try:
            val = int(self.limit.value)
            if 0 <= val <= 99:
                vc = interaction.guild.get_channel(self.channel_id)
                if vc:
                    await vc.edit(user_limit=val if val > 0 else None)
                    await self.panel_view._update_panel(interaction.guild)
                    await interaction.response.send_message(f"👥 Limit set to {val if val > 0 else 'unlimited'}.", ephemeral=True)
            else:
                await interaction.response.send_message("❌ Limit must be 0-99.", ephemeral=True)
        except ValueError:
            await interaction.response.send_message("❌ Invalid number.", ephemeral=True)


class VCBitrateModal(Modal, title="Set Bitrate"):
    bitrate = TextInput(label="Bitrate (kbps)", placeholder="64, 96, 128", required=True)
    
    def __init__(self, channel_id: int, owner_id: int, panel_view: VCPanelView):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.panel_view = panel_view
    
    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Not allowed.", ephemeral=True)
        
        try:
            val = int(self.bitrate.value)
            if 8 <= val <= 384:
                vc = interaction.guild.get_channel(self.channel_id)
                if vc:
                    await vc.edit(bitrate=val * 1000)
                    await self.panel_view._update_panel(interaction.guild)
                    await interaction.response.send_message(f"🎵 Bitrate set to {val}kbps.", ephemeral=True)
            else:
                await interaction.response.send_message("❌ Bitrate must be 8-384 kbps.", ephemeral=True)
        except ValueError:
            await interaction.response.send_message("❌ Invalid number.", ephemeral=True)


class VCUserSelect(Select):
    def __init__(self, channel_id: int, owner_id: int, members: List[discord.Member], action: str, panel_view: VCPanelView):
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.action = action
        self.panel_view = panel_view
        options = [discord.SelectOption(label=m.display_name[:100], value=str(m.id)) for m in members[:25]]
        super().__init__(placeholder=f"Select user to {action}...", options=options)
    
    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Only VC owner can do this.", ephemeral=True)
        
        member = interaction.guild.get_member(int(self.values[0]))
        vc = interaction.guild.get_channel(self.channel_id)
        
        if not vc:
            return await interaction.response.send_message("❌ VC not found.", ephemeral=True)
        
        if self.action == "kick":
            if member in vc.members:
                await member.move_to(None)
                await self.panel_view._update_panel(interaction.guild)
                await interaction.response.send_message(f"🚪 Kicked {member.mention} from the VC.", ephemeral=True)
            else:
                await interaction.response.send_message(f"❌ {member.mention} is not in your VC.", ephemeral=True)
        
        elif self.action == "transfer":
            db = Database()
            try:
                await db.execute(
                    "UPDATE temp_vc_channels SET owner_id = ? WHERE channel_id = ?",
                    (member.id, self.channel_id)
                )
                
                old_owner = interaction.guild.get_member(self.owner_id)
                if old_owner:
                    await vc.set_permissions(old_owner, overwrite=None)
                await vc.set_permissions(
                    member,
                    connect=True,
                    manage_channels=True,
                    mute_members=True,
                    deafen_members=True,
                    move_members=True
                )
                
                await self.panel_view._update_panel(interaction.guild)
                await interaction.response.send_message(f"👑 Transferred ownership to {member.mention}.", ephemeral=True)
            finally:
                await db.close()
        
        elif self.action == "permit":
            # Check if VC is locked
            is_locked = False
            if interaction.guild.default_role in vc.overwrites:
                overwrite = vc.overwrites[interaction.guild.default_role]
                is_locked = overwrite.connect is False
            
            if not is_locked:
                return await interaction.response.send_message("❌ Your VC is not locked. Lock it first with the 🔒 LOCK button.", ephemeral=True)
            
            if member in vc.members:
                return await interaction.response.send_message(f"❌ {member.mention} is already in the VC.", ephemeral=True)
            
            # Create an allow override for this specific user
            await vc.set_permissions(member, connect=True)
            
            await self.panel_view._update_panel(interaction.guild)
            await interaction.response.send_message(f"✅ {member.mention} has been permitted to join your locked VC.", ephemeral=True)
        
        elif self.action == "unpermit":
            # Remove permit from user
            if member in vc.overwrites:
                await vc.set_permissions(member, overwrite=None)
                await self.panel_view._update_panel(interaction.guild)
                await interaction.response.send_message(f"✅ Removed permit from {member.mention}. They can no longer join your locked VC.", ephemeral=True)
            else:
                await interaction.response.send_message(f"❌ {member.mention} does not have a permit for your VC.", ephemeral=True)


# ========== MAIN VOICE COG ==========

class Voice(commands.Cog):
    """Temporary voice channel system with full control panel"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._cleanup_task: Optional[asyncio.Task] = None
        self._panel_update_task: Optional[asyncio.Task] = None
        self._last_panel_update_time: float = 0
        self._update_lock = asyncio.Lock()

    async def cog_load(self):
        """Start background tasks when cog loads"""
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())
        self._panel_update_task = asyncio.create_task(self._panel_update_loop())
        print("✅ Voice cog loaded")

    async def cog_unload(self):
        """Cancel background tasks when cog unloads"""
        if self._cleanup_task:
            self._cleanup_task.cancel()
        if self._panel_update_task:
            self._panel_update_task.cancel()

    async def _panel_update_loop(self):
        """Background task to periodically update panels"""
        await self.bot.wait_until_ready()
        
        while not self.bot.is_closed():
            try:
                db = Database()
                rows = await db.fetchall("SELECT guild_id, panel_channel_id FROM vc_config")
                await db.close()
                
                for row in rows:
                    guild_id = row['guild_id']
                    panel_channel_id = row['panel_channel_id']
                    
                    guild = self.bot.get_guild(guild_id)
                    if not guild:
                        continue
                    
                    panel_ch = guild.get_channel(panel_channel_id)
                    if not panel_ch:
                        continue
                    
                    # Find the panel message
                    async for msg in panel_ch.history(limit=50):
                        if msg.author == self.bot.user and msg.embeds:
                            view = VCPanelView(self.bot, guild.id, msg.id)
                            await view._update_panel(guild)
                            break
                            
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"Panel update error: {e}")
            
            await asyncio.sleep(15)  # Update every 15 seconds

    async def _cleanup_loop(self):
        """Background task to delete empty temporary VCs"""
        await self.bot.wait_until_ready()
        
        while not self.bot.is_closed():
            try:
                db = Database()
                rows = await db.fetchall("SELECT id, guild_id, channel_id FROM temp_vc_channels")
                
                for row in rows:
                    row_id = row['id']
                    guild_id = row['guild_id']
                    channel_id = row['channel_id']
                    
                    guild = self.bot.get_guild(guild_id)
                    if not guild:
                        await db.execute("DELETE FROM temp_vc_channels WHERE id = ?", (row_id,))
                        continue
                    
                    vc = guild.get_channel(channel_id)
                    if not vc:
                        await db.execute("DELETE FROM temp_vc_channels WHERE id = ?", (row_id,))
                        continue
                    
                    if len(vc.members) == 0:
                        try:
                            await vc.delete(reason="Empty temporary VC")
                        except Exception:
                            pass
                        await db.execute("DELETE FROM temp_vc_channels WHERE id = ?", (row_id,))
                
                await db.close()
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"Cleanup error: {e}")
            
            await asyncio.sleep(10)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        """Handle VC creation, deletion, and ownership transfer"""
        if member.bot:
            return
        
        # Handle joining creator channel
        if after.channel:
            db = Database()
            try:
                config = await db.fetchone(
                    "SELECT creator_channel_id, panel_channel_id, default_name FROM vc_config WHERE guild_id = ?",
                    (member.guild.id,)
                )
                
                if config and after.channel.id == config.get('creator_channel_id'):
                    creator_id = config['creator_channel_id']
                    panel_id = config.get('panel_channel_id')
                    default_name = config.get('default_name', "{user}'s VC")
                    
                    await asyncio.sleep(0.5)
                    
                    # Check if user already has a VC
                    existing = await db.fetchone(
                        "SELECT channel_id FROM temp_vc_channels WHERE guild_id = ? AND owner_id = ?",
                        (member.guild.id, member.id)
                    )
                    
                    if existing:
                        existing_vc = member.guild.get_channel(existing['channel_id'])
                        if existing_vc:
                            await member.move_to(existing_vc)
                        return
                    
                    # Create new VC - UNLOCKED BY DEFAULT
                    name = default_name.replace("{user}", member.display_name)[:100]
                    category = after.channel.category
                    
                    # VC starts unlocked - anyone can join
                    overwrites = {
                        member.guild.default_role: discord.PermissionOverwrite(connect=True),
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
                    
                    await db.execute(
                        "INSERT INTO temp_vc_channels (guild_id, channel_id, owner_id) VALUES (?, ?, ?)",
                        (member.guild.id, vc.id, member.id)
                    )
                    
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
                                color=Colors.PRIMARY,
                                timestamp=datetime.utcnow()
                            )
                            embed.set_image(url=PANEL_GIF)
                            panel_msg = await panel_ch.send(embed=embed, view=view)
                            view.panel_message_id = panel_msg.id
                    
            finally:
                await db.close()
        
        # Handle leaving VC with ownership transfer
        if before.channel and not after.channel:
            db = Database()
            try:
                vc_data = await db.fetchone(
                    "SELECT owner_id, id FROM temp_vc_channels WHERE channel_id = ?",
                    (before.channel.id,)
                )
                
                if vc_data:
                    owner_id = vc_data['owner_id']
                    vc_id = vc_data['id']
                    vc = before.channel
                    
                    # If owner left but there are other members, transfer ownership
                    if owner_id == member.id and vc.members:
                        new_owner = vc.members[0]
                        await db.execute(
                            "UPDATE temp_vc_channels SET owner_id = ? WHERE id = ?",
                            (new_owner.id, vc_id)
                        )
                        await vc.set_permissions(member, overwrite=None)
                        await vc.set_permissions(
                            new_owner,
                            connect=True,
                            manage_channels=True,
                            mute_members=True,
                            deafen_members=True,
                            move_members=True
                        )
            finally:
                await db.close()
        
        # Update panel with rate limiting (once per 2 seconds max)
        now = asyncio.get_event_loop().time()
        if now - self._last_panel_update_time >= 2:
            self._last_panel_update_time = now
            db = Database()
            try:
                config = await db.fetchone(
                    "SELECT panel_channel_id FROM vc_config WHERE guild_id = ?",
                    (member.guild.id,)
                )
                if config and config.get('panel_channel_id'):
                    panel_ch = member.guild.get_channel(config['panel_channel_id'])
                    if panel_ch:
                        async for msg in panel_ch.history(limit=50):
                            if msg.author == self.bot.user and msg.embeds:
                                view = VCPanelView(self.bot, member.guild.id, msg.id)
                                await view._update_panel(member.guild)
                                break
            finally:
                await db.close()

    # ========== VC COMMANDS ==========
    
    @commands.group(name="vc", invoke_without_command=True)
    async def vc_group(self, ctx: commands.Context):
        """Voice channel control commands"""
        embed = discord.Embed(
            title="🎙️ VC COMMANDS",
            description="```\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n   VOICE CHANNEL COMMANDS\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n   🎤 ,,vc setup      - Setup VC system (admin)\n   🎤 ,,vc create     - Create your own VC\n   🔒 ,,vc lock       - Lock your VC\n   🔓 ,,vc unlock     - Unlock your VC\n   ✏️ ,,vc rename <n> - Rename your VC\n   👥 ,,vc limit <n>  - Set user limit\n   🎵 ,,vc bitrate <n>- Set bitrate (8-384)\n   👑 ,,vc transfer @u- Transfer ownership\n   🎤 ,,vc claim      - Claim empty VC\n   🚪 ,,vc kick @u    - Kick user from VC\n   ✅ ,,vc permit @u  - Permit user to join locked VC\n   🚫 ,,vc unpermit @u- Remove permit from user\n   📋 ,,vc permitlist - List permitted users\n   📋 ,,vc info       - Show VC info\n\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n```",
            color=Colors.PRIMARY
        )
        embed.set_footer(text="🎙️ Use ,,vc <command> for details")
        await ctx.send(embed=embed, ephemeral=True)

    @vc_group.command(name="setup")
    @commands.has_permissions(administrator=True)
    async def vc_setup(self, ctx: commands.Context, creator: discord.VoiceChannel = None, panel: discord.TextChannel = None):
        """Setup the VC system"""
        await ctx.defer(ephemeral=True)
        
        db = Database()
        try:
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
            
            existing = await db.fetchone(
                "SELECT guild_id FROM vc_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            if existing:
                await db.execute("""
                    UPDATE vc_config 
                    SET creator_channel_id = ?, panel_channel_id = ?, default_name = ?
                    WHERE guild_id = ?
                """, (creator.id, panel.id, "{user}'s VC", ctx.guild.id))
            else:
                await db.execute("""
                    INSERT INTO vc_config (guild_id, creator_channel_id, panel_channel_id, default_name)
                    VALUES (?, ?, ?, ?)
                """, (ctx.guild.id, creator.id, panel.id, "{user}'s VC"))
            
            # Send initial panel message
            view = VCPanelView(self.bot, ctx.guild.id)
            embed = discord.Embed(
                title="🎙️ VOICE CONTROL SYSTEM",
                description="```\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n       JOIN THE CREATOR CHANNEL\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n   🎤 Create your temporary voice channel\n   🎛️ Full control panel with buttons\n   ⏱️ Auto-deletes when empty\n   🔓 VC starts UNLOCKED by default\n\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n```\n**Status:** ⚪ Waiting for users",
                color=Colors.PRIMARY
            )
            embed.set_footer(text="🎙️ Join the creator channel to begin")
            embed.set_image(url=PANEL_GIF)
            panel_msg = await panel.send(embed=embed, view=view)
            view.panel_message_id = panel_msg.id
            
            await ctx.send(f"✅ VC System setup complete!\n**Creator Channel:** {creator.mention}\n**Control Panel:** {panel.mention}", ephemeral=True)
            
        finally:
            await db.close()

    @vc_group.command(name="create")
    async def vc_create(self, ctx: commands.Context):
        """Create your own voice channel"""
        if ctx.author.voice:
            return await ctx.send("❌ You're already in a voice channel. Leave it first to create a new one.", ephemeral=True)
        
        db = Database()
        try:
            config = await db.fetchone(
                "SELECT creator_channel_id, panel_channel_id, default_name FROM vc_config WHERE guild_id = ?",
                (ctx.guild.id,)
            )
            
            if not config:
                return await ctx.send("❌ VC system not set up. Ask an admin to run `,,vc setup`", ephemeral=True)
            
            creator_id = config['creator_channel_id']
            panel_id = config.get('panel_channel_id')
            default_name = config.get('default_name', "{user}'s VC")
            
            creator_ch = ctx.guild.get_channel(creator_id)
            if not creator_ch:
                return await ctx.send("❌ Creator channel not found.", ephemeral=True)
            
            name = default_name.replace("{user}", ctx.author.display_name)[:100]
            
            # VC starts UNLOCKED
            overwrites = {
                ctx.guild.default_role: discord.PermissionOverwrite(connect=True),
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
            
            await db.execute(
                "INSERT INTO temp_vc_channels (guild_id, channel_id, owner_id) VALUES (?, ?, ?)",
                (ctx.guild.id, vc.id, ctx.author.id)
            )
            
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
                        color=Colors.PRIMARY,
                        timestamp=datetime.utcnow()
                    )
                    embed.set_image(url=PANEL_GIF)
                    panel_msg = await panel_ch.send(embed=embed, view=view)
                    view.panel_message_id = panel_msg.id
            
            await ctx.send(f"✅ Created VC: {vc.mention}", ephemeral=True)
            
        finally:
            await db.close()

    @vc_group.command(name="lock")
    async def vc_lock(self, ctx: commands.Context):
        """Lock your voice channel"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (ctx.author.voice.channel.id,)
            )
            
            if not row or row['owner_id'] != ctx.author.id:
                return await ctx.send("❌ You don't own this VC.", ephemeral=True)
            
            await ctx.author.voice.channel.set_permissions(ctx.guild.default_role, connect=False)
            await ctx.send("🔒 VC locked. Others cannot join.", ephemeral=True)
        finally:
            await db.close()

    @vc_group.command(name="unlock")
    async def vc_unlock(self, ctx: commands.Context):
        """Unlock your voice channel"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (ctx.author.voice.channel.id,)
            )
            
            if not row or row['owner_id'] != ctx.author.id:
                return await ctx.send("❌ You don't own this VC.", ephemeral=True)
            
            await ctx.author.voice.channel.set_permissions(ctx.guild.default_role, overwrite=None)
            await ctx.send("🔓 VC unlocked. Anyone can now join.", ephemeral=True)
        finally:
            await db.close()

    @vc_group.command(name="rename")
    async def vc_rename(self, ctx: commands.Context, *, name: str):
        """Rename your voice channel"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (ctx.author.voice.channel.id,)
            )
            
            if not row or row['owner_id'] != ctx.author.id:
                return await ctx.send("❌ You don't own this VC.", ephemeral=True)
            
            await ctx.author.voice.channel.edit(name=name[:100])
            await ctx.send(f"✏️ Renamed to `{name[:100]}`", ephemeral=True)
        finally:
            await db.close()

    @vc_group.command(name="limit")
    async def vc_limit(self, ctx: commands.Context, limit: int):
        """Set user limit (0-99, 0 = unlimited)"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        if limit < 0 or limit > 99:
            return await ctx.send("❌ Limit must be between 0 and 99.", ephemeral=True)
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (ctx.author.voice.channel.id,)
            )
            
            if not row or row['owner_id'] != ctx.author.id:
                return await ctx.send("❌ You don't own this VC.", ephemeral=True)
            
            await ctx.author.voice.channel.edit(user_limit=limit if limit > 0 else None)
            await ctx.send(f"👥 Limit set to {limit if limit > 0 else 'unlimited'}", ephemeral=True)
        finally:
            await db.close()

    @vc_group.command(name="bitrate")
    async def vc_bitrate(self, ctx: commands.Context, bitrate: int):
        """Set bitrate (8-384 kbps)"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        if bitrate < 8 or bitrate > 384:
            return await ctx.send("❌ Bitrate must be between 8 and 384 kbps.", ephemeral=True)
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (ctx.author.voice.channel.id,)
            )
            
            if not row or row['owner_id'] != ctx.author.id:
                return await ctx.send("❌ You don't own this VC.", ephemeral=True)
            
            await ctx.author.voice.channel.edit(bitrate=bitrate * 1000)
            await ctx.send(f"🎵 Bitrate set to {bitrate} kbps", ephemeral=True)
        finally:
            await db.close()

    @vc_group.command(name="transfer")
    async def vc_transfer(self, ctx: commands.Context, user: discord.Member):
        """Transfer VC ownership"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        
        if user not in vc.members:
            return await ctx.send("❌ That user is not in your VC.", ephemeral=True)
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (vc.id,)
            )
            
            if not row or row['owner_id'] != ctx.author.id:
                return await ctx.send("❌ You don't own this VC.", ephemeral=True)
            
            await db.execute(
                "UPDATE temp_vc_channels SET owner_id = ? WHERE channel_id = ?",
                (user.id, vc.id)
            )
            
            await vc.set_permissions(ctx.author, overwrite=None)
            await vc.set_permissions(
                user,
                connect=True,
                manage_channels=True,
                mute_members=True,
                deafen_members=True,
                move_members=True
            )
            
            await ctx.send(f"👑 Transferred ownership to {user.mention}", ephemeral=True)
        finally:
            await db.close()

    @vc_group.command(name="claim")
    async def vc_claim(self, ctx: commands.Context):
        """Claim ownership of an empty VC"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (vc.id,)
            )
            
            if not row:
                return await ctx.send("❌ This is not a temporary VC.", ephemeral=True)
            
            owner_id = row['owner_id']
            owner = ctx.guild.get_member(owner_id)
            
            if owner and owner in vc.members:
                return await ctx.send(f"❌ The owner {owner.mention} is still in the VC. You cannot claim it.", ephemeral=True)
            
            await db.execute(
                "UPDATE temp_vc_channels SET owner_id = ? WHERE channel_id = ?",
                (ctx.author.id, vc.id)
            )
            
            if owner:
                await vc.set_permissions(owner, overwrite=None)
            await vc.set_permissions(
                ctx.author,
                connect=True,
                manage_channels=True,
                mute_members=True,
                deafen_members=True,
                move_members=True
            )
            
            await ctx.send("👑 You now own this VC!", ephemeral=True)
        finally:
            await db.close()

    @vc_group.command(name="kick")
    async def vc_kick(self, ctx: commands.Context, user: discord.Member):
        """Kick a user from your VC"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        
        if user not in vc.members:
            return await ctx.send("❌ That user is not in your VC.", ephemeral=True)
        
        if user.id == ctx.author.id:
            return await ctx.send("❌ You cannot kick yourself.", ephemeral=True)
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (vc.id,)
            )
            
            if not row or row['owner_id'] != ctx.author.id:
                return await ctx.send("❌ You don't own this VC.", ephemeral=True)
            
            await user.move_to(None)
            await ctx.send(f"🚪 Kicked {user.mention} from your VC.", ephemeral=True)
        finally:
            await db.close()

    @vc_group.command(name="permit")
    async def vc_permit(self, ctx: commands.Context, user: discord.Member):
        """Permit a user to join your locked VC"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (vc.id,)
            )
            
            if not row or row['owner_id'] != ctx.author.id:
                return await ctx.send("❌ You don't own this VC.", ephemeral=True)
            
            # Check if VC is locked
            is_locked = False
            if ctx.guild.default_role in vc.overwrites:
                overwrite = vc.overwrites[ctx.guild.default_role]
                is_locked = overwrite.connect is False
            
            if not is_locked:
                return await ctx.send("❌ Your VC is not locked. Lock it first with `,,vc lock`", ephemeral=True)
            
            if user in vc.members:
                return await ctx.send(f"❌ {user.mention} is already in your VC.", ephemeral=True)
            
            # Create an allow override for this specific user
            await vc.set_permissions(user, connect=True)
            
            await ctx.send(f"✅ {user.mention} has been permitted to join your locked VC.", ephemeral=True)
            
        finally:
            await db.close()

    @vc_group.command(name="unpermit")
    async def vc_unpermit(self, ctx: commands.Context, user: discord.Member):
        """Remove permit from a user (they can no longer join locked VC)"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (vc.id,)
            )
            
            if not row or row['owner_id'] != ctx.author.id:
                return await ctx.send("❌ You don't own this VC.", ephemeral=True)
            
            # Check if user has a permit override
            if user in vc.overwrites:
                await vc.set_permissions(user, overwrite=None)
                await ctx.send(f"✅ Removed permit from {user.mention}. They can no longer join your locked VC.", ephemeral=True)
            else:
                await ctx.send(f"❌ {user.mention} does not have a permit for your VC.", ephemeral=True)
            
        finally:
            await db.close()

    @vc_group.command(name="permitlist")
    async def vc_permit_list(self, ctx: commands.Context):
        """List all users permitted to join your locked VC"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (vc.id,)
            )
            
            if not row or row['owner_id'] != ctx.author.id:
                return await ctx.send("❌ You don't own this VC.", ephemeral=True)
            
            # Find users with permit overrides
            permitted_users = []
            for target, overwrite in vc.overwrites.items():
                if isinstance(target, discord.Member) and target.id != ctx.author.id:
                    if overwrite.connect is True:
                        permitted_users.append(target)
            
            if not permitted_users:
                return await ctx.send("📋 No users have been permitted to join your locked VC.", ephemeral=True)
            
            embed = discord.Embed(
                title=f"✅ Permitted Users for {vc.name}",
                description="\n".join([f"• {u.mention}" for u in permitted_users]),
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            embed.set_footer(text="Use `,,vc unpermit @user` to remove access")
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @vc_group.command(name="info")
    async def vc_info(self, ctx: commands.Context):
        """Show VC info"""
        if not ctx.author.voice:
            return await ctx.send("❌ You're not in a voice channel.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        
        db = Database()
        try:
            row = await db.fetchone(
                "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?",
                (vc.id,)
            )
            
            owner = None
            if row:
                owner = ctx.guild.get_member(row['owner_id'])
            
            embed = discord.Embed(
                title=f"🎙️ {vc.name}",
                description=f"```\nOwner: {owner.display_name if owner else 'Permanent'}\nMembers: {len(vc.members)}\nLimit: {vc.user_limit if vc.user_limit else 'Unlimited'}\nBitrate: {vc.bitrate // 1000}kbps\nCreated: {vc.created_at.strftime('%Y-%m-%d %H:%M:%S')}\n```",
                color=Colors.PRIMARY
            )
            await ctx.send(embed=embed, ephemeral=True)
        finally:
            await db.close()


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    await bot.add_cog(Voice(bot))
    print("✅ Voice cog loaded")