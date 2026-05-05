import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from utils.formatters import format_duration
from utils.checks import has_fake_permission
from config import Colors, Emojis
from datetime import datetime, timedelta
import asyncio

class VCPanelView(discord.ui.View):
    """Persistent view for VC control panel."""
    def __init__(self, bot, channel_id, owner_id):
        super().__init__(timeout=None)
        self.bot = bot
        self.channel_id = channel_id
        self.owner_id = owner_id
    
    @discord.ui.button(label="🔒 Lock", style=discord.ButtonStyle.gray, custom_id="vc_lock", row=0)
    async def lock_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        channel = interaction.guild.get_channel(self.channel_id)
        if not channel:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)
            return
        
        if interaction.user.id != self.owner_id:
            if not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_lock"):
                await interaction.response.send_message("Only the VC owner can lock it.", ephemeral=True)
                return
        
        await channel.set_permissions(interaction.guild.default_role, connect=False)
        try:
            if not channel.name.startswith("🔒 "):
                await channel.edit(name=f"🔒 {channel.name}")
        except:
            pass
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO vc_user_settings (channel_id, is_locked) VALUES (?, 1)",
            (channel.id,)
        )
        await db.close()
        
        await interaction.response.send_message("🔒 VC Locked!", ephemeral=True)
        await self.update_panel(interaction)
    
    @discord.ui.button(label="🔓 Unlock", style=discord.ButtonStyle.gray, custom_id="vc_unlock", row=0)
    async def unlock_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        channel = interaction.guild.get_channel(self.channel_id)
        if not channel:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)
            return
        
        if interaction.user.id != self.owner_id:
            if not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_lock"):
                await interaction.response.send_message("Only the VC owner can unlock it.", ephemeral=True)
                return
        
        await channel.set_permissions(interaction.guild.default_role, connect=None)
        try:
            if channel.name.startswith("🔒 "):
                await channel.edit(name=channel.name[3:])
        except:
            pass
        
        db = Database()
        await db.execute("DELETE FROM vc_user_settings WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        await interaction.response.send_message("🔓 VC Unlocked!", ephemeral=True)
        await self.update_panel(interaction)
    
    @discord.ui.button(label="🔇 Mute All", style=discord.ButtonStyle.gray, custom_id="vc_muteall", row=0)
    async def muteall_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        channel = interaction.guild.get_channel(self.channel_id)
        if not channel:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)
            return
        
        if interaction.user.id != self.owner_id:
            if not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_mute"):
                await interaction.response.send_message("Only the VC owner can mute all.", ephemeral=True)
                return
        
        muted_count = 0
        for member in channel.members:
            if member.id != self.owner_id:
                try:
                    await member.edit(mute=True, reason=f"Mute All by {interaction.user}")
                    muted_count += 1
                except:
                    pass
        
        await interaction.response.send_message(f"🔇 Muted {muted_count} member(s)!", ephemeral=True)
    
    @discord.ui.button(label="🔊 Unmute All", style=discord.ButtonStyle.gray, custom_id="vc_unmuteall", row=0)
    async def unmuteall_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        channel = interaction.guild.get_channel(self.channel_id)
        if not channel:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)
            return
        
        if interaction.user.id != self.owner_id:
            if not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_mute"):
                await interaction.response.send_message("Only the VC owner can unmute all.", ephemeral=True)
                return
        
        unmuted_count = 0
        for member in channel.members:
            try:
                await member.edit(mute=False, reason=f"Unmute All by {interaction.user}")
                unmuted_count += 1
            except:
                pass
        
        await interaction.response.send_message(f"🔊 Unmuted {unmuted_count} member(s)!", ephemeral=True)
    
    @discord.ui.button(label="✏️ Rename", style=discord.ButtonStyle.blurple, custom_id="vc_rename", row=1)
    async def rename_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        modal = VCRenameModal(self.channel_id, self.owner_id, self.bot)
        await interaction.response.send_modal(modal)
    
    @discord.ui.button(label="👥 Set Limit", style=discord.ButtonStyle.blurple, custom_id="vc_limit", row=1)
    async def limit_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        modal = VCLimitModal(self.channel_id, self.owner_id, self.bot)
        await interaction.response.send_modal(modal)
    
    @discord.ui.button(label="🚪 Kick User", style=discord.ButtonStyle.red, custom_id="vc_kick", row=1)
    async def kick_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        channel = interaction.guild.get_channel(self.channel_id)
        if not channel:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)
            return
        
        if interaction.user.id != self.owner_id:
            if not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_kick"):
                await interaction.response.send_message("Only the VC owner can kick users.", ephemeral=True)
                return
        
        # Create dropdown of current members
        members = [m for m in channel.members if m.id != self.owner_id]
        if not members:
            await interaction.response.send_message("No one else is in the VC.", ephemeral=True)
            return
        
        select = VCUserSelect(self.channel_id, self.owner_id, members, "kick")
        view = discord.ui.View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("Select a user to kick:", view=view, ephemeral=True)
    
    @discord.ui.button(label="➕ Whitelist", style=discord.ButtonStyle.green, custom_id="vc_whitelist", row=2)
    async def whitelist_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        modal = VCUserInputModal(self.channel_id, self.owner_id, self.bot, "whitelist")
        await interaction.response.send_modal(modal)
    
    @discord.ui.button(label="➖ Unwhitelist", style=discord.ButtonStyle.green, custom_id="vc_unwhitelist", row=2)
    async def unwhitelist_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        db = Database()
        whitelist = await db.fetchall(
            "SELECT user_id FROM vc_whitelist WHERE channel_id = ?",
            (self.channel_id,)
        )
        await db.close()
        
        if not whitelist:
            await interaction.response.send_message("No users are whitelisted.", ephemeral=True)
            return
        
        members = []
        for w in whitelist:
            member = interaction.guild.get_member(w[0])
            if member:
                members.append(member)
        
        if not members:
            await interaction.response.send_message("Whitelisted users are no longer in the server.", ephemeral=True)
            return
        
        select = VCUserSelect(self.channel_id, self.owner_id, members, "unwhitelist")
        view = discord.ui.View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("Select a user to unwhitelist:", view=view, ephemeral=True)
    
    @discord.ui.button(label="🚫 Block", style=discord.ButtonStyle.red, custom_id="vc_block", row=2)
    async def block_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        modal = VCUserInputModal(self.channel_id, self.owner_id, self.bot, "block")
        await interaction.response.send_modal(modal)
    
    @discord.ui.button(label="✅ Unblock", style=discord.ButtonStyle.red, custom_id="vc_unblock", row=2)
    async def unblock_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        db = Database()
        blocked = await db.fetchall(
            "SELECT user_id FROM vc_blocked WHERE channel_id = ?",
            (self.channel_id,)
        )
        await db.close()
        
        if not blocked:
            await interaction.response.send_message("No users are blocked.", ephemeral=True)
            return
        
        members = []
        for b in blocked:
            member = interaction.guild.get_member(b[0])
            if member:
                members.append(member)
        
        if not members:
            await interaction.response.send_message("Blocked users are no longer in the server.", ephemeral=True)
            return
        
        select = VCUserSelect(self.channel_id, self.owner_id, members, "unblock")
        view = discord.ui.View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("Select a user to unblock:", view=view, ephemeral=True)
    
    @discord.ui.button(label="🔄 Transfer", style=discord.ButtonStyle.blurple, custom_id="vc_transfer", row=3)
    async def transfer_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        channel = interaction.guild.get_channel(self.channel_id)
        if not channel:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)
            return
        
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Only the VC owner can transfer ownership.", ephemeral=True)
            return
        
        members = [m for m in channel.members if m.id != self.owner_id]
        if not members:
            await interaction.response.send_message("No one else is in the VC to transfer to.", ephemeral=True)
            return
        
        select = VCUserSelect(self.channel_id, self.owner_id, members, "transfer")
        view = discord.ui.View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("Select a user to transfer ownership to:", view=view, ephemeral=True)
    
    @discord.ui.button(label="📋 Info", style=discord.ButtonStyle.gray, custom_id="vc_info", row=3)
    async def info_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        channel = interaction.guild.get_channel(self.channel_id)
        if not channel:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)
            return
        
        db = Database()
        temp_vc = await db.fetch(
            "SELECT owner_id, created_at FROM temp_vc_channels WHERE channel_id = ?",
            (self.channel_id,)
        )
        await db.close()
        
        embed = discord.Embed(title=f"📋 {channel.name}", color=Colors.VC)
        embed.add_field(name="Members", value=str(len(channel.members)), inline=True)
        embed.add_field(name="Limit", value=str(channel.user_limit) if channel.user_limit else "Unlimited", inline=True)
        embed.add_field(name="Bitrate", value=f"{channel.bitrate // 1000}kbps", inline=True)
        
        if temp_vc:
            owner = interaction.guild.get_member(temp_vc[0])
            embed.add_field(name="Owner", value=owner.mention if owner else f"<@{temp_vc[0]}>", inline=True)
        
        members_list = "\n".join([m.mention for m in channel.members[:20]])
        if len(channel.members) > 20:
            members_list += f"\n...and {len(channel.members) - 20} more"
        embed.add_field(name="Connected Users", value=members_list or "None", inline=False)
        
        await interaction.response.send_message(embed=embed, ephemeral=True)
    
    async def update_panel(self, interaction):
        """Refresh the panel embed with current info."""
        channel = interaction.guild.get_channel(self.channel_id)
        if not channel:
            return
        
        embed = self.build_panel_embed(interaction.guild, channel)
        try:
            await interaction.message.edit(embed=embed, view=self)
        except:
            pass
    
    def build_panel_embed(self, guild, channel):
        """Build the VC panel embed."""
        owner = guild.get_member(self.owner_id)
        owner_name = owner.display_name if owner else f"User {self.owner_id}"
        
        is_locked = channel.permissions_for(guild.default_role).connect is False
        
        embed = discord.Embed(
            title=f"🎤 {channel.name}",
            description=f"**Control Panel** — Manage your voice channel",
            color=Colors.VC,
            timestamp=datetime.utcnow()
        )
        
        embed.add_field(name="👑 Owner", value=owner.mention if owner else owner_name, inline=True)
        embed.add_field(name="👥 Members", value=f"{len(channel.members)}/{channel.user_limit if channel.user_limit else '∞'}", inline=True)
        embed.add_field(name="🔒 Status", value="Locked" if is_locked else "Open", inline=True)
        embed.add_field(name="📡 Bitrate", value=f"{channel.bitrate // 1000}kbps", inline=True)
        
        # Members list
        members_text = ""
        for i, member in enumerate(channel.members[:15], 1):
            status_emoji = "🔇" if member.voice.mute else "🔊" if not member.voice.deaf else "🔉"
            members_text += f"{status_emoji} {member.mention}\n"
        if len(channel.members) > 15:
            members_text += f"...and {len(channel.members) - 15} more"
        
        embed.add_field(name="Connected", value=members_text or "Empty", inline=False)
        embed.set_footer(text="Use the buttons below to control your VC")
        
        return embed


class VCRenameModal(discord.ui.Modal, title="Rename Voice Channel"):
    def __init__(self, channel_id, owner_id, bot):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.bot = bot
        
        self.name_input = discord.ui.TextInput(
            label="New VC Name",
            placeholder="Enter a new name...",
            max_length=100,
            required=True
        )
        self.add_item(self.name_input)
    
    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            if not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_naming"):
                await interaction.response.send_message("Only the VC owner can rename it.", ephemeral=True)
                return
        
        channel = interaction.guild.get_channel(self.channel_id)
        if not channel:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)
            return
        
        new_name = self.name_input.value[:100]
        try:
            await channel.edit(name=new_name)
            await interaction.response.send_message(f"✅ VC renamed to **{new_name}**", ephemeral=True)
        except:
            await interaction.response.send_message("❌ Failed to rename VC.", ephemeral=True)


class VCLimitModal(discord.ui.Modal, title="Set User Limit"):
    def __init__(self, channel_id, owner_id, bot):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.bot = bot
        
        self.limit_input = discord.ui.TextInput(
            label="User Limit (0-99, 0 = unlimited)",
            placeholder="Enter limit...",
            max_length=2,
            required=True
        )
        self.add_item(self.limit_input)
    
    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            if not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_limit"):
                await interaction.response.send_message("Only the VC owner can change the limit.", ephemeral=True)
                return
        
        try:
            limit = int(self.limit_input.value)
            if limit < 0 or limit > 99:
                raise ValueError
        except:
            await interaction.response.send_message("❌ Invalid limit. Must be 0-99.", ephemeral=True)
            return
        
        channel = interaction.guild.get_channel(self.channel_id)
        if not channel:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)
            return
        
        try:
            await channel.edit(user_limit=limit)
            msg = f"Limit set to **{limit}**" if limit > 0 else "Limit **removed**"
            await interaction.response.send_message(f"✅ {msg}", ephemeral=True)
        except:
            await interaction.response.send_message("❌ Failed to update limit.", ephemeral=True)


class VCUserInputModal(discord.ui.Modal, title="User Management"):
    def __init__(self, channel_id, owner_id, bot, action):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.bot = bot
        self.action = action
        
        action_labels = {
            "whitelist": "User ID or @mention to whitelist",
            "block": "User ID or @mention to block",
        }
        
        self.user_input = discord.ui.TextInput(
            label="User",
            placeholder=action_labels.get(action, "Enter user..."),
            required=True
        )
        self.add_item(self.user_input)
    
    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            if not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_lock"):
                await interaction.response.send_message("Only the VC owner can manage users.", ephemeral=True)
                return
        
        channel = interaction.guild.get_channel(self.channel_id)
        if not channel:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)
            return
        
        # Parse user input
        user_input = self.user_input.value.strip()
        user = None
        
        # Try mention format
        if user_input.startswith("<@") and user_input.endswith(">"):
            user_id = user_input.replace("<@", "").replace(">", "").replace("!", "")
            try:
                user = interaction.guild.get_member(int(user_id))
            except:
                pass
        
        # Try ID
        if not user:
            try:
                user = interaction.guild.get_member(int(user_input))
            except:
                pass
        
        # Try name
        if not user:
            user = discord.utils.get(interaction.guild.members, name=user_input)
        if not user:
            user = discord.utils.get(interaction.guild.members, display_name=user_input)
        
        if not user:
            await interaction.response.send_message("❌ User not found. Use ID or @mention.", ephemeral=True)
            return
        
        db = Database()
        
        if self.action == "whitelist":
            await channel.set_permissions(user, connect=True)
            await db.execute(
                "INSERT OR IGNORE INTO vc_whitelist (channel_id, user_id) VALUES (?, ?)",
                (channel.id, user.id)
            )
            await interaction.response.send_message(f"✅ {user.mention} can now join this VC.", ephemeral=True)
        
        elif self.action == "block":
            await channel.set_permissions(user, connect=False)
            await db.execute(
                "INSERT OR IGNORE INTO vc_blocked (channel_id, user_id) VALUES (?, ?)",
                (channel.id, user.id)
            )
            # Kick them if they're in the VC
            if user in channel.members:
                try:
                    await user.move_to(None)
                except:
                    pass
            await interaction.response.send_message(f"✅ {user.mention} is now blocked from this VC.", ephemeral=True)
        
        await db.close()


class VCUserSelect(discord.ui.Select):
    def __init__(self, channel_id, owner_id, members, action):
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.action = action
        
        options = []
        for member in members[:25]:
            options.append(
                discord.SelectOption(
                    label=member.display_name[:100],
                    value=str(member.id),
                    description=f"ID: {member.id}"
                )
            )
        
        super().__init__(
            placeholder=f"Select a user to {action}...",
            min_values=1,
            max_values=1,
            options=options
        )
    
    async def callback(self, interaction: discord.Interaction):
        user_id = int(self.values[0])
        user = interaction.guild.get_member(user_id)
        
        if not user:
            await interaction.response.send_message("User not found.", ephemeral=True)
            return
        
        channel = interaction.guild.get_channel(self.channel_id)
        if not channel:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)
            return
        
        db = Database()
        
        if self.action == "kick":
            if user not in channel.members:
                await interaction.response.send_message("User is not in this VC.", ephemeral=True)
                return
            try:
                await user.move_to(None)
                await interaction.response.send_message(f"✅ Kicked {user.mention} from VC.", ephemeral=True)
            except:
                await interaction.response.send_message("❌ Failed to kick user.", ephemeral=True)
        
        elif self.action == "unwhitelist":
            await channel.set_permissions(user, overwrite=None)
            await db.execute(
                "DELETE FROM vc_whitelist WHERE channel_id = ? AND user_id = ?",
                (channel.id, user.id)
            )
            await interaction.response.send_message(f"✅ {user.mention} removed from whitelist.", ephemeral=True)
        
        elif self.action == "unblock":
            await channel.set_permissions(user, overwrite=None)
            await db.execute(
                "DELETE FROM vc_blocked WHERE channel_id = ? AND user_id = ?",
                (channel.id, user.id)
            )
            await interaction.response.send_message(f"✅ {user.mention} is no longer blocked.", ephemeral=True)
        
        elif self.action == "transfer":
            # Transfer ownership
            await db.execute(
                "UPDATE temp_vc_channels SET owner_id = ? WHERE channel_id = ?",
                (user.id, channel.id)
            )
            # Update permissions
            old_owner = interaction.guild.get_member(self.owner_id)
            if old_owner:
                try:
                    await channel.set_permissions(old_owner, overwrite=None)
                except:
                    pass
            try:
                await channel.set_permissions(user,
                    connect=True, manage_channels=True, mute_members=True,
                    deafen_members=True, move_members=True, priority_speaker=True)
            except:
                pass
            
            # Update panel ownership
            self.owner_id = user.id
            
            await interaction.response.send_message(f"✅ Ownership transferred to {user.mention}!", ephemeral=True)
        
        await db.close()


class Voice(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.vc_panels = {}  # channel_id -> message_id
        self.vc_cleanup_task = bot.loop.create_task(self.cleanup_inactive_vcs())
        self.panel_update_task = bot.loop.create_task(self.update_panels_loop())
    
    async def cog_unload(self):
        self.vc_cleanup_task.cancel()
        self.panel_update_task.cancel()
    
    async def cleanup_inactive_vcs(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                temp_vcs = await db.fetchall("SELECT * FROM temp_vc_channels")
                
                for vc_data in temp_vcs:
                    guild = self.bot.get_guild(vc_data[1])
                    if not guild:
                        continue
                    
                    channel = guild.get_channel(vc_data[2])
                    if not channel:
                        # Channel already deleted - clean up
                        if vc_data[4]:
                            text_channel = guild.get_channel(vc_data[4])
                            if text_channel:
                                try:
                                    await text_channel.delete()
                                except:
                                    pass
                        await db.execute("DELETE FROM temp_vc_channels WHERE id = ?", (vc_data[0],))
                        await db.execute("DELETE FROM vc_user_settings WHERE channel_id = ?", (vc_data[2],))
                        continue
                    
                    if len(channel.members) == 0:
                        config = await db.fetch(
                            "SELECT inactive_timeout FROM vc_config WHERE guild_id = ?",
                            (guild.id,)
                        )
                        timeout = config[0] if config else 300
                        
                        await asyncio.sleep(min(timeout, 30))  # Check periodically
                        
                        # Re-check
                        if len(channel.members) == 0:
                            channel = guild.get_channel(vc_data[2])
                            if channel and len(channel.members) == 0:
                                try:
                                    if vc_data[4]:
                                        text_channel = guild.get_channel(vc_data[4])
                                        if text_channel:
                                            await text_channel.delete()
                                    await channel.delete()
                                except:
                                    pass
                                
                                await db.execute("DELETE FROM temp_vc_channels WHERE id = ?", (vc_data[0],))
                                await db.execute("DELETE FROM vc_user_settings WHERE channel_id = ?", (vc_data[2],))
                
                await db.close()
            except Exception as e:
                print(f"VC cleanup error: {e}")
            
            await asyncio.sleep(30)
    
    async def update_panels_loop(self):
        """Periodically update all VC control panels."""
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                for channel_id, message_data in list(self.vc_panels.items()):
                    guild_id = message_data.get("guild_id")
                    message_id = message_data.get("message_id")
                    owner_id = message_data.get("owner_id")
                    
                    guild = self.bot.get_guild(guild_id)
                    if not guild:
                        continue
                    
                    channel = guild.get_channel(int(channel_id))
                    if not channel:
                        del self.vc_panels[channel_id]
                        continue
                    
                    text_channel_id = message_data.get("text_channel_id")
                    if not text_channel_id:
                        continue
                    
                    text_channel = guild.get_channel(text_channel_id)
                    if not text_channel:
                        continue
                    
                    try:
                        msg = await text_channel.fetch_message(message_id)
                        view = VCPanelView(self.bot, int(channel_id), owner_id)
                        embed = view.build_panel_embed(guild, channel)
                        await msg.edit(embed=embed, view=view)
                    except:
                        pass
            except Exception as e:
                print(f"Panel update error: {e}")
            
            await asyncio.sleep(10)
    
    async def create_vc_panel(self, voice_channel, text_channel, owner):
        """Create control panel in text channel."""
        view = VCPanelView(self.bot, voice_channel.id, owner.id)
        embed = view.build_panel_embed(voice_channel.guild, voice_channel)
        
        try:
            msg = await text_channel.send(embed=embed, view=view)
            self.vc_panels[str(voice_channel.id)] = {
                "guild_id": voice_channel.guild.id,
                "message_id": msg.id,
                "owner_id": owner.id,
                "text_channel_id": text_channel.id,
            }
            return msg
        except:
            return None
    
    # ==================== VC SETUP ====================
    @commands.hybrid_command(name="vcsetup", description="Set up the voice channel system")
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def vcsetup(self, ctx: commands.Context):
        """Interactive setup wizard for VC system."""
        embed = EmbedBuilder.info("VC Setup Wizard", "Let's configure the voice channel system step by step.")
        
        questions = [
            "First, mention or give the ID of the **Creator Channel** (users join this to get their own VC).\nSay `skip` to use current channel.",
            "Now, mention or give the ID of the **Category** for temp VCs.\nSay `skip` to use no category.",
            "What should be the **default VC name**? Use `{user}` for the owner's name.\nSay `skip` for default: `{user}'s VC`",
            "Should I create a **linked text channel** for each VC? (yes/no)\nSay `skip` for no.",
            "**Inactive timeout** in seconds before empty VC is deleted?\nSay `skip` for 300 seconds (5 min).",
        ]
        
        answers = []
        await ctx.send(embed=embed)
        
        for i, question in enumerate(questions):
            q_embed = EmbedBuilder.info(f"Step {i+1}/5", question)
            await ctx.send(embed=q_embed)
            
            try:
                response = await self.bot.wait_for(
                    'message',
                    timeout=60.0,
                    check=lambda m: m.author == ctx.author and m.channel == ctx.channel
                )
                answers.append(response.content.strip())
            except asyncio.TimeoutError:
                await ctx.send(embed=EmbedBuilder.error("Timeout", "Setup cancelled due to inactivity."))
                return
        
        # Process answers
        db = Database()
        
        # Creator channel
        creator_channel = None
        if answers[0].lower() != "skip":
            try:
                creator_channel = await commands.TextChannelConverter().convert(ctx, answers[0])
            except:
                try:
                    creator_channel = await commands.VoiceChannelConverter().convert(ctx, answers[0])
                except:
                    pass
        
        # Category
        category = None
        if answers[1].lower() != "skip":
            try:
                category = await commands.CategoryChannelConverter().convert(ctx, answers[1])
            except:
                pass
        
        # Default name
        default_name = "{user}'s VC"
        if answers[2].lower() != "skip" and answers[2]:
            default_name = answers[2]
        
        # Text channel
        create_text = answers[3].lower() in ["yes", "y", "true", "1"]
        
        # Timeout
        timeout = 300
        if answers[4].lower() != "skip":
            try:
                timeout = int(answers[4])
            except:
                pass
        
        await db.execute(
            """INSERT OR REPLACE INTO vc_config 
               (guild_id, creator_channel_id, category_id, default_name, default_limit,
                create_text_channel, inactive_timeout)
               VALUES (?, ?, ?, ?, 0, ?, ?)""",
            (ctx.guild.id,
             creator_channel.id if creator_channel else None,
             category.id if category else None,
             default_name,
             1 if create_text else 0,
             timeout)
        )
        await db.close()
        
        result_embed = EmbedBuilder.success("VC System Configured!",
            f"**Creator Channel:** {creator_channel.mention if creator_channel else 'Not set (use current)'}\n"
            f"**Category:** {category.name if category else 'Same as creator channel'}\n"
            f"**Default Name:** `{default_name}`\n"
            f"**Text Channels:** {'✅ Yes' if create_text else '❌ No'}\n"
            f"**Inactive Timeout:** {timeout}s\n\n"
            f"✅ Users can now join the creator channel to get their own temp VC!")
        await ctx.send(embed=result_embed)
    
    # ==================== TEMP VC CREATION ====================
    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if not after.channel:
            return
        
        guild = member.guild
        db = Database()
        config = await db.fetch(
            "SELECT creator_channel_id, category_id, default_name, default_limit, create_text_channel FROM vc_config WHERE guild_id = ?",
            (guild.id,)
        )
        await db.close()
        
        if not config or not config[0]:
            return
        
        creator_channel_id = config[0]
        if after.channel.id != creator_channel_id:
            return
        
        # User joined creator channel - create their temp VC
        category = guild.get_channel(config[1]) if config[1] else after.channel.category
        vc_name = (config[2] or "{user}'s VC").replace("{user}", member.display_name)[:100]
        create_text = config[3] == 1 if config[3] is not None else False
        
        try:
            overwrites = {
                guild.default_role: discord.PermissionOverwrite(connect=True),
                member: discord.PermissionOverwrite(
                    connect=True, manage_channels=True, mute_members=True,
                    deafen_members=True, move_members=True, priority_speaker=True
                )
            }
            
            temp_vc = await guild.create_voice_channel(
                name=vc_name,
                category=category,
                overwrites=overwrites,
                reason=f"Temp VC for {member.name}"
            )
            
            await member.move_to(temp_vc)
            
            # Create linked text channel
            text_channel = None
            if create_text:
                text_name = f"vc-{member.display_name.lower().replace(' ', '-')[:50]}"
                text_overwrites = {
                    guild.default_role: discord.PermissionOverwrite(read_messages=False),
                    member: discord.PermissionOverwrite(read_messages=True, send_messages=True)
                }
                text_channel = await guild.create_text_channel(
                    name=text_name,
                    category=category,
                    overwrites=text_overwrites,
                    reason=f"Text chat for {member.name}'s VC"
                )
            
            # Save to database
            db = Database()
            await db.execute(
                "INSERT INTO temp_vc_channels (guild_id, channel_id, owner_id, text_channel_id, category_id) VALUES (?, ?, ?, ?, ?)",
                (guild.id, temp_vc.id, member.id, text_channel.id if text_channel else None, category.id if category else None)
            )
            await db.close()
            
            # Create control panel if text channel exists
            if text_channel:
                await self.create_vc_panel(temp_vc, text_channel, member)
            
        except discord.Forbidden:
            pass
        except Exception as e:
            print(f"Error creating temp VC: {e}")
    
    # ==================== VC COMMANDS ====================
    @commands.hybrid_command(name="vcname", description="Rename your temporary voice channel")
    async def vcname(self, ctx: commands.Context, *, name: str):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        if not temp_vc:
            await ctx.send(embed=EmbedBuilder.error("Not Your VC", "This isn't a temporary voice channel."), ephemeral=True)
            return
        
        if temp_vc[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_naming"):
            await ctx.send(embed=EmbedBuilder.error("Not Your VC", "You don't own this VC."), ephemeral=True)
            return
        
        try:
            await channel.edit(name=name[:100])
            await ctx.send(embed=EmbedBuilder.success("VC Renamed", f"Renamed to **{name[:100]}**"))
        except:
            await ctx.send(embed=EmbedBuilder.error("Error", "Failed to rename the channel."), ephemeral=True)
    
    @commands.hybrid_command(name="vclimit", description="Set user limit on your voice channel")
    async def vclimit(self, ctx: commands.Context, limit: int):
        if limit < 0 or limit > 99:
            await ctx.send(embed=EmbedBuilder.error("Invalid Limit", "Must be between 0 and 99."), ephemeral=True)
            return
        
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        if not temp_vc or (temp_vc[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_limit")):
            await ctx.send(embed=EmbedBuilder.error("Not Your VC", "You don't own this VC."), ephemeral=True)
            return
        
        try:
            await channel.edit(user_limit=limit)
            msg = f"Limit set to **{limit}**" if limit > 0 else "Limit **removed**"
            await ctx.send(embed=EmbedBuilder.success("VC Limit", msg))
        except:
            await ctx.send(embed=EmbedBuilder.error("Error", "Failed to update limit."), ephemeral=True)
    
    @commands.hybrid_command(name="vclock", description="Lock your voice channel")
    async def vclock(self, ctx: commands.Context):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        if not temp_vc or (temp_vc[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            await ctx.send(embed=EmbedBuilder.error("Not Your VC", "You don't own this VC."), ephemeral=True)
            return
        
        await channel.set_permissions(ctx.guild.default_role, connect=False)
        if not channel.name.startswith("🔒 "):
            await channel.edit(name=f"🔒 {channel.name}")
        
        db = Database()
        await db.execute("INSERT OR REPLACE INTO vc_user_settings (channel_id, is_locked) VALUES (?, 1)", (channel.id,))
        await db.close()
        
        await ctx.send(embed=EmbedBuilder.success("VC Locked", "No one else can join."))
    
    @commands.hybrid_command(name="vcunlock", description="Unlock your voice channel")
    async def vcunlock(self, ctx: commands.Context):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        if not temp_vc or (temp_vc[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            await ctx.send(embed=EmbedBuilder.error("Not Your VC", "You don't own this VC."), ephemeral=True)
            return
        
        await channel.set_permissions(ctx.guild.default_role, connect=None)
        if channel.name.startswith("🔒 "):
            await channel.edit(name=channel.name[3:])
        
        db = Database()
        await db.execute("DELETE FROM vc_user_settings WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        await ctx.send(embed=EmbedBuilder.success("VC Unlocked", "Anyone can join now."))
    
    @commands.hybrid_command(name="vckick", description="Kick a user from your voice channel")
    async def vckick(self, ctx: commands.Context, user: discord.Member):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        
        if user not in channel.members:
            await ctx.send(embed=EmbedBuilder.error("Not Here", f"{user.mention} is not in your VC."), ephemeral=True)
            return
        
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        is_owner = temp_vc and temp_vc[0] == ctx.author.id
        has_perm = is_owner or await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_kick")
        
        if not has_perm:
            await ctx.send(embed=EmbedBuilder.error("No Permission", "You can't kick from this VC."), ephemeral=True)
            return
        
        try:
            await user.move_to(None)
            await ctx.send(embed=EmbedBuilder.success("Kicked", f"{user.mention} removed from VC."))
        except:
            await ctx.send(embed=EmbedBuilder.error("Error", "Failed to kick user."), ephemeral=True)
    
    @commands.hybrid_command(name="vcmute", description="Server mute a user in your VC")
    async def vcmute(self, ctx: commands.Context, user: discord.Member):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        
        if user not in channel.members:
            await ctx.send(embed=EmbedBuilder.error("Not Here", f"{user.mention} is not in your VC."), ephemeral=True)
            return
        
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        is_owner = temp_vc and temp_vc[0] == ctx.author.id
        has_perm = is_owner or await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_mute")
        
        if not has_perm:
            await ctx.send(embed=EmbedBuilder.error("No Permission", "You can't mute in this VC."), ephemeral=True)
            return
        
        try:
            await user.edit(mute=True, reason=f"Muted by {ctx.author}")
            await ctx.send(embed=EmbedBuilder.success("Muted", f"{user.mention} has been server muted."))
        except:
            await ctx.send(embed=EmbedBuilder.error("Error", "Failed to mute user."), ephemeral=True)
    
    @commands.hybrid_command(name="vcunmute", description="Server unmute a user in your VC")
    async def vcunmute(self, ctx: commands.Context, user: discord.Member):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (ctx.author.voice.channel.id,))
        await db.close()
        
        is_owner = temp_vc and temp_vc[0] == ctx.author.id
        has_perm = is_owner or await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_mute")
        
        if not has_perm:
            await ctx.send(embed=EmbedBuilder.error("No Permission", "You can't unmute in this VC."), ephemeral=True)
            return
        
        try:
            await user.edit(mute=False, reason=f"Unmuted by {ctx.author}")
            await ctx.send(embed=EmbedBuilder.success("Unmuted", f"{user.mention} has been unmuted."))
        except:
            await ctx.send(embed=EmbedBuilder.error("Error", "Failed to unmute user."), ephemeral=True)
    
    @commands.hybrid_command(name="vcdeafen", description="Server deafen a user in your VC")
    async def vcdeafen(self, ctx: commands.Context, user: discord.Member):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        
        if user not in channel.members:
            await ctx.send(embed=EmbedBuilder.error("Not Here", f"{user.mention} is not in your VC."), ephemeral=True)
            return
        
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        is_owner = temp_vc and temp_vc[0] == ctx.author.id
        has_perm = is_owner or await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_deafen")
        
        if not has_perm:
            await ctx.send(embed=EmbedBuilder.error("No Permission", "You can't deafen in this VC."), ephemeral=True)
            return
        
        try:
            await user.edit(deafen=True, reason=f"Deafened by {ctx.author}")
            await ctx.send(embed=EmbedBuilder.success("Deafened", f"{user.mention} has been server deafened."))
        except:
            await ctx.send(embed=EmbedBuilder.error("Error", "Failed to deafen user."), ephemeral=True)
    
    @commands.hybrid_command(name="vcundeafen", description="Server undeafen a user in your VC")
    async def vcundeafen(self, ctx: commands.Context, user: discord.Member):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (ctx.author.voice.channel.id,))
        await db.close()
        
        is_owner = temp_vc and temp_vc[0] == ctx.author.id
        has_perm = is_owner or await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_deafen")
        
        if not has_perm:
            await ctx.send(embed=EmbedBuilder.error("No Permission", "You can't undeafen in this VC."), ephemeral=True)
            return
        
        try:
            await user.edit(deafen=False, reason=f"Undeafened by {ctx.author}")
            await ctx.send(embed=EmbedBuilder.success("Undeafened", f"{user.mention} has been undeafened."))
        except:
            await ctx.send(embed=EmbedBuilder.error("Error", "Failed to undeafen user."), ephemeral=True)
    
    @commands.hybrid_command(name="vcwhitelist", description="Whitelist a user to join your locked VC")
    async def vcwhitelist(self, ctx: commands.Context, user: discord.Member):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        if not temp_vc or (temp_vc[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            await ctx.send(embed=EmbedBuilder.error("Not Your VC", "You don't own this VC."), ephemeral=True)
            return
        
        try:
            await channel.set_permissions(user, connect=True)
            db = Database()
            await db.execute("INSERT OR IGNORE INTO vc_whitelist (channel_id, user_id) VALUES (?, ?)", (channel.id, user.id))
            await db.close()
            await ctx.send(embed=EmbedBuilder.success("Whitelisted", f"{user.mention} can now join."))
        except:
            await ctx.send(embed=EmbedBuilder.error("Error", "Failed to whitelist."), ephemeral=True)
    
    @commands.hybrid_command(name="vcunwhitelist", description="Remove a user from your VC whitelist")
    async def vcunwhitelist(self, ctx: commands.Context, user: discord.Member):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        if not temp_vc or (temp_vc[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            await ctx.send(embed=EmbedBuilder.error("Not Your VC", "You don't own this VC."), ephemeral=True)
            return
        
        await channel.set_permissions(user, overwrite=None)
        db = Database()
        await db.execute("DELETE FROM vc_whitelist WHERE channel_id = ? AND user_id = ?", (channel.id, user.id))
        await db.close()
        
        await ctx.send(embed=EmbedBuilder.success("Unwhitelisted", f"{user.mention} removed from whitelist."))
    
    @commands.hybrid_command(name="vcblock", description="Block a user from your VC")
    async def vcblock(self, ctx: commands.Context, user: discord.Member):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        if not temp_vc or (temp_vc[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            await ctx.send(embed=EmbedBuilder.error("Not Your VC", "You don't own this VC."), ephemeral=True)
            return
        
        await channel.set_permissions(user, connect=False)
        if user in channel.members:
            await user.move_to(None)
        
        db = Database()
        await db.execute("INSERT OR IGNORE INTO vc_blocked (channel_id, user_id) VALUES (?, ?)", (channel.id, user.id))
        await db.close()
        
        await ctx.send(embed=EmbedBuilder.success("Blocked", f"{user.mention} cannot join your VC."))
    
    @commands.hybrid_command(name="vcunblock", description="Unblock a user from your VC")
    async def vcunblock(self, ctx: commands.Context, user: discord.Member):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        if not temp_vc or (temp_vc[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            await ctx.send(embed=EmbedBuilder.error("Not Your VC", "You don't own this VC."), ephemeral=True)
            return
        
        await channel.set_permissions(user, overwrite=None)
        db = Database()
        await db.execute("DELETE FROM vc_blocked WHERE channel_id = ? AND user_id = ?", (channel.id, user.id))
        await db.close()
        
        await ctx.send(embed=EmbedBuilder.success("Unblocked", f"{user.mention} is no longer blocked."))
    
    @commands.hybrid_command(name="vcclaim", description="Claim ownership of an abandoned temp VC")
    async def vcclaim(self, ctx: commands.Context):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        if not temp_vc:
            await ctx.send(embed=EmbedBuilder.error("Not a Temp VC", "This isn't a temporary VC."), ephemeral=True)
            return
        
        current_owner = ctx.guild.get_member(temp_vc[0])
        if current_owner and current_owner in channel.members:
            await ctx.send(embed=EmbedBuilder.error("Owner Present", "The owner is still in this VC."), ephemeral=True)
            return
        
        db = Database()
        await db.execute("UPDATE temp_vc_channels SET owner_id = ? WHERE channel_id = ?", (ctx.author.id, channel.id))
        await db.close()
        
        if current_owner:
            await channel.set_permissions(current_owner, overwrite=None)
        await channel.set_permissions(ctx.author, connect=True, manage_channels=True, mute_members=True,
                                       deafen_members=True, move_members=True, priority_speaker=True)
        
        await ctx.send(embed=EmbedBuilder.success("Claimed", "You now own this VC!"))
    
    @commands.hybrid_command(name="vctransfer", description="Transfer ownership of your VC")
    async def vctransfer(self, ctx: commands.Context, user: discord.Member):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        
        if user not in channel.members:
            await ctx.send(embed=EmbedBuilder.error("Not Here", f"{user.mention} is not in your VC."), ephemeral=True)
            return
        
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        if not temp_vc or temp_vc[0] != ctx.author.id:
            await ctx.send(embed=EmbedBuilder.error("Not Your VC", "You don't own this VC."), ephemeral=True)
            return
        
        db = Database()
        await db.execute("UPDATE temp_vc_channels SET owner_id = ? WHERE channel_id = ?", (user.id, channel.id))
        await db.close()
        
        await channel.set_permissions(ctx.author, overwrite=None)
        await channel.set_permissions(user, connect=True, manage_channels=True, mute_members=True,
                                       deafen_members=True, move_members=True, priority_speaker=True)
        
        await ctx.send(embed=EmbedBuilder.success("Transferred", f"Ownership transferred to {user.mention}"))
    
    @commands.hybrid_command(name="vcinfo", description="Get info about your current voice channel")
    async def vcinfo(self, ctx: commands.Context):
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.send(embed=EmbedBuilder.error("Not in VC", "You must be in a voice channel."), ephemeral=True)
            return
        
        channel = ctx.author.voice.channel
        db = Database()
        temp_vc = await db.fetch("SELECT owner_id, created_at FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))
        await db.close()
        
        embed = discord.Embed(title=f"🎤 {channel.name}", color=Colors.VC, timestamp=datetime.utcnow())
        embed.add_field(name="Members", value=str(len(channel.members)), inline=True)
        embed.add_field(name="Limit", value=str(channel.user_limit) if channel.user_limit else "Unlimited", inline=True)
        embed.add_field(name="Bitrate", value=f"{channel.bitrate // 1000}kbps", inline=True)
        
        if temp_vc:
            owner = ctx.guild.get_member(temp_vc[0])
            embed.add_field(name="Owner", value=owner.mention if owner else f"<@{temp_vc[0]}>", inline=True)
        else:
            embed.add_field(name="Type", value="Regular VC", inline=True)
        
        members_list = "\n".join([m.mention for m in channel.members[:20]])
        if len(channel.members) > 20:
            members_list += f"\n...and {len(channel.members) - 20} more"
        embed.add_field(name="Connected", value=members_list or "Empty", inline=False)
        
        await ctx.send(embed=embed)
    
    @commands.hybrid_command(name="vcactivity", description="View VC activity for a user")
    async def vcactivity(self, ctx: commands.Context, user: discord.Member = None):
        target = user or ctx.author
        
        db = Database()
        activity = await db.fetchall(
            "SELECT channel_id, join_time, leave_time, duration FROM vc_activity WHERE guild_id = ? AND user_id = ? ORDER BY id DESC LIMIT 10",
            (ctx.guild.id, target.id)
        )
        total = await db.fetch(
            "SELECT COALESCE(SUM(duration), 0) FROM vc_activity WHERE guild_id = ? AND user_id = ?",
            (ctx.guild.id, target.id)
        )
        await db.close()
        
        embed = discord.Embed(title=f"🎤 VC Activity: {target.display_name}", color=Colors.VC, timestamp=datetime.utcnow())
        embed.set_thumbnail(url=target.display_avatar.url)
        
        if total:
            embed.add_field(name="Total Time in VC", value=format_duration(total[0]), inline=False)
        
        if activity:
            recent = []
            for a in activity:
                channel = ctx.guild.get_channel(a[0])
                channel_name = channel.name if channel else f"Deleted ({a[0]})"
                dur = format_duration(a[3]) if a[3] else "Active now"
                recent.append(f"**{channel_name}** — {dur}")
            embed.add_field(name="Recent Sessions", value="\n".join(recent), inline=False)
        else:
            embed.add_field(name="Recent Sessions", value="No activity yet.", inline=False)
        
        await ctx.send(embed=embed)

async def setup(bot):
    cog = Voice(bot)
    await bot.add_cog(cog)
    
    # Register persistent views
    bot.add_view(VCPanelView(bot, 0, 0))  # Dummy registration for persistence