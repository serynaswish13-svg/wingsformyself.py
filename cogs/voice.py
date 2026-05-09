import discord
from discord.ext import commands
from discord.ui import View, Button, Select, Modal, TextInput
from systems.database import Database
from utils.checks import has_fake_permission
from config import Colors
from datetime import datetime
import asyncio

# ========== VC PANEL VIEW (Interactive Control Panel) ==========
class VCPanelView(View):
    def __init__(self, bot, channel_id, owner_id):
        super().__init__(timeout=None)
        self.bot = bot
        self.channel_id = channel_id
        self.owner_id = owner_id

    async def _check_owner(self, interaction, perm=None):
        if interaction.user.id == self.owner_id:
            return True
        if perm and await has_fake_permission(self.bot, interaction.user, interaction.guild, perm):
            return True
        await interaction.response.send_message("🍃 Only the VC owner can do that.", ephemeral=True)
        return False

    def _get_channel(self, guild):
        return guild.get_channel(self.channel_id)

    async def _update_panel_message(self, guild, panel_channel, message_id=None):
        if not panel_channel:
            return
        
        vc = self._get_channel(guild)
        if not vc:
            try:
                if message_id:
                    msg = await panel_channel.fetch_message(message_id)
                    await msg.delete()
            except:
                pass
            return
        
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
            members_list = "\n".join([f"• {m.mention}" for m in vc.members[:15]])
            if len(vc.members) > 15:
                members_list += f"\n... +{len(vc.members)-15} more"
            embed.add_field(name="📋 Connected", value=members_list, inline=False)
        
        embed.set_footer(text="🍃 VC deletes 1 second after empty | Click 🔄 to refresh")
        
        try:
            if message_id:
                msg = await panel_channel.fetch_message(message_id)
                await msg.edit(embed=embed, view=self)
            else:
                msg = await panel_channel.send(embed=embed, view=self)
                db = Database()
                await db.execute("UPDATE temp_vc_channels SET panel_message_id=? WHERE channel_id=?", (msg.id, self.channel_id))
                await db.close()
        except Exception as e:
            print(f"Panel update error: {e}")

    @discord.ui.button(label="🔒 Lock", style=discord.ButtonStyle.gray, row=0)
    async def lock_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_lock"):
            return
        ch = self._get_channel(interaction.guild)
        if not ch:
            return await interaction.response.send_message("VC no longer exists.", ephemeral=True)
        await ch.set_permissions(interaction.guild.default_role, connect=False)
        await interaction.response.send_message("🔒 VC locked.", ephemeral=True)
        await self._update_panel_message(interaction.guild, interaction.channel, interaction.message.id)

    @discord.ui.button(label="🔓 Unlock", style=discord.ButtonStyle.gray, row=0)
    async def unlock_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_lock"):
            return
        ch = self._get_channel(interaction.guild)
        if not ch:
            return await interaction.response.send_message("VC no longer exists.", ephemeral=True)
        await ch.set_permissions(interaction.guild.default_role, connect=None)
        await interaction.response.send_message("🔓 VC unlocked.", ephemeral=True)
        await self._update_panel_message(interaction.guild, interaction.channel, interaction.message.id)

    @discord.ui.button(label="🔇 Mute All", style=discord.ButtonStyle.gray, row=0)
    async def muteall_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_mute"):
            return
        ch = self._get_channel(interaction.guild)
        if not ch:
            return await interaction.response.send_message("VC no longer exists.", ephemeral=True)
        for m in ch.members:
            if m.id != self.owner_id:
                try:
                    await m.edit(mute=True)
                except:
                    pass
        await interaction.response.send_message("🔇 Muted all members.", ephemeral=True)

    @discord.ui.button(label="🔊 Unmute All", style=discord.ButtonStyle.gray, row=0)
    async def unmuteall_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_mute"):
            return
        ch = self._get_channel(interaction.guild)
        if not ch:
            return await interaction.response.send_message("VC no longer exists.", ephemeral=True)
        for m in ch.members:
            try:
                await m.edit(mute=False)
            except:
                pass
        await interaction.response.send_message("🔊 Unmuted all members.", ephemeral=True)

    @discord.ui.button(label="✏️ Rename", style=discord.ButtonStyle.blurple, row=1)
    async def rename_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_naming"):
            return
        await interaction.response.send_modal(VCRenameModal(self.channel_id, self.owner_id, self.bot, interaction.message.id, interaction.channel))

    @discord.ui.button(label="👥 Limit", style=discord.ButtonStyle.blurple, row=1)
    async def limit_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_limit"):
            return
        await interaction.response.send_modal(VCLimitModal(self.channel_id, self.owner_id, self.bot, interaction.message.id, interaction.channel))

    @discord.ui.button(label="🚪 Kick", style=discord.ButtonStyle.red, row=1)
    async def kick_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_kick"):
            return
        ch = self._get_channel(interaction.guild)
        if not ch:
            return await interaction.response.send_message("VC no longer exists.", ephemeral=True)
        members = [m for m in ch.members if m.id != self.owner_id]
        if not members:
            return await interaction.response.send_message("No one else to kick.", ephemeral=True)
        view = View(timeout=60)
        view.add_item(VCUserSelect(self.channel_id, self.owner_id, members, "kick", self.bot, interaction.message.id, interaction.channel))
        await interaction.response.send_message("Select user to kick:", view=view, ephemeral=True)

    @discord.ui.button(label="✅ Whitelist", style=discord.ButtonStyle.green, row=2)
    async def whitelist_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_lock"):
            return
        await interaction.response.send_modal(VCUserInputModal(self.channel_id, self.owner_id, self.bot, interaction.message.id, interaction.channel, "whitelist"))

    @discord.ui.button(label="🚫 Block", style=discord.ButtonStyle.red, row=2)
    async def block_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_lock"):
            return
        await interaction.response.send_modal(VCUserInputModal(self.channel_id, self.owner_id, self.bot, interaction.message.id, interaction.channel, "block"))

    @discord.ui.button(label="👑 Transfer", style=discord.ButtonStyle.blurple, row=3)
    async def transfer_btn(self, interaction, button):
        if not await self._check_owner(interaction):
            return
        ch = self._get_channel(interaction.guild)
        if not ch:
            return await interaction.response.send_message("VC no longer exists.", ephemeral=True)
        members = [m for m in ch.members if m.id != self.owner_id]
        if not members:
            return await interaction.response.send_message("No one to transfer to.", ephemeral=True)
        view = View(timeout=60)
        view.add_item(VCUserSelect(self.channel_id, self.owner_id, members, "transfer", self.bot, interaction.message.id, interaction.channel))
        await interaction.response.send_message("Select new owner:", view=view, ephemeral=True)

    @discord.ui.button(label="ℹ️ Info", style=discord.ButtonStyle.gray, row=3)
    async def info_btn(self, interaction, button):
        ch = self._get_channel(interaction.guild)
        if not ch:
            return await interaction.response.send_message("VC no longer exists.", ephemeral=True)
        embed = discord.Embed(title=f"🍃 {ch.name}", color=Colors.VC, timestamp=datetime.utcnow())
        embed.add_field(name="👑 Owner", value=f"<@{self.owner_id}>")
        embed.add_field(name="👥 Members", value=len(ch.members))
        embed.add_field(name="🔢 Limit", value=ch.user_limit or "Unlimited")
        embed.add_field(name="🎵 Bitrate", value=f"{ch.bitrate//1000}kbps")
        if ch.members:
            members = "\n".join([f"• {m.mention}" for m in ch.members[:20]])
            if len(ch.members) > 20:
                members += f"\n... +{len(ch.members)-20} more"
            embed.add_field(name="📋 Connected", value=members, inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="🔄 Refresh", style=discord.ButtonStyle.green, row=3)
    async def refresh_btn(self, interaction, button):
        await self._update_panel_message(interaction.guild, interaction.channel, interaction.message.id)
        await interaction.response.send_message("🔄 Panel refreshed.", ephemeral=True)


# ========== MODALS ==========
class VCRenameModal(Modal, title="Rename Voice Channel"):
    name = TextInput(label="New name", placeholder="My Awesome VC", max_length=100, required=True)
    
    def __init__(self, channel_id, owner_id, bot, message_id, panel_channel):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.bot = bot
        self.message_id = message_id
        self.panel_channel = panel_channel
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id and not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_naming"):
            return await interaction.response.send_message("Not allowed.", ephemeral=True)
        ch = interaction.guild.get_channel(self.channel_id)
        if ch:
            await ch.edit(name=self.name.value[:100])
            view = VCPanelView(self.bot, self.channel_id, self.owner_id)
            await view._update_panel_message(interaction.guild, self.panel_channel, self.message_id)
            await interaction.response.send_message(f"✏️ Renamed to `{self.name.value}`", ephemeral=True)
        else:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)


class VCLimitModal(Modal, title="Set User Limit"):
    limit = TextInput(label="Limit (0-99)", placeholder="10", required=True)
    
    def __init__(self, channel_id, owner_id, bot, message_id, panel_channel):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.bot = bot
        self.message_id = message_id
        self.panel_channel = panel_channel
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id and not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_limit"):
            return await interaction.response.send_message("Not allowed.", ephemeral=True)
        try:
            val = int(self.limit.value)
            if 0 <= val <= 99:
                ch = interaction.guild.get_channel(self.channel_id)
                if ch:
                    await ch.edit(user_limit=val)
                    view = VCPanelView(self.bot, self.channel_id, self.owner_id)
                    await view._update_panel_message(interaction.guild, self.panel_channel, self.message_id)
                    await interaction.response.send_message(f"👥 Limit set to {val if val > 0 else 'unlimited'}.", ephemeral=True)
                else:
                    await interaction.response.send_message("VC no longer exists.", ephemeral=True)
            else:
                await interaction.response.send_message("Limit must be 0-99.", ephemeral=True)
        except:
            await interaction.response.send_message("Invalid number.", ephemeral=True)


class VCUserInputModal(Modal, title="User Management"):
    user = TextInput(label="User ID or @mention", placeholder="@user", required=True)
    
    def __init__(self, channel_id, owner_id, bot, message_id, panel_channel, action):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.bot = bot
        self.message_id = message_id
        self.panel_channel = panel_channel
        self.action = action
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id and not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_lock"):
            return await interaction.response.send_message("Not allowed.", ephemeral=True)
        
        raw = self.user.value.strip()
        if raw.startswith("<@"):
            raw = raw.replace("<@", "").replace(">", "").replace("!", "")
        
        try:
            member = interaction.guild.get_member(int(raw))
            if not member:
                return await interaction.response.send_message("User not found.", ephemeral=True)
        except:
            return await interaction.response.send_message("Invalid user.", ephemeral=True)
        
        ch = interaction.guild.get_channel(self.channel_id)
        if not ch:
            return await interaction.response.send_message("VC no longer exists.", ephemeral=True)
        
        db = Database()
        if self.action == "whitelist":
            await ch.set_permissions(member, connect=True)
            await db.execute("INSERT OR IGNORE INTO vc_whitelist VALUES (?, ?)", (self.channel_id, member.id))
            msg = f"✅ Added {member.mention} to whitelist."
        else:
            await ch.set_permissions(member, connect=False)
            await db.execute("INSERT OR IGNORE INTO vc_blocked VALUES (?, ?)", (self.channel_id, member.id))
            if member in ch.members:
                await member.move_to(None)
            msg = f"🚫 Blocked {member.mention} from joining."
        await db.close()
        
        view = VCPanelView(self.bot, self.channel_id, self.owner_id)
        await view._update_panel_message(interaction.guild, self.panel_channel, self.message_id)
        await interaction.response.send_message(msg, ephemeral=True)


class VCUserSelect(Select):
    def __init__(self, channel_id, owner_id, members, action, bot, message_id, panel_channel):
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.action = action
        self.bot = bot
        self.message_id = message_id
        self.panel_channel = panel_channel
        options = [discord.SelectOption(label=m.display_name[:100], value=str(m.id)) for m in members[:25]]
        super().__init__(placeholder=f"Select user to {action}...", options=options)
    
    async def callback(self, interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only VC owner can do this.", ephemeral=True)
        
        member = interaction.guild.get_member(int(self.values[0]))
        if not member:
            return await interaction.response.send_message("User not found.", ephemeral=True)
        
        ch = interaction.guild.get_channel(self.channel_id)
        if not ch:
            return await interaction.response.send_message("VC no longer exists.", ephemeral=True)
        
        if self.action == "kick":
            if member in ch.members:
                await member.move_to(None)
                await interaction.response.send_message(f"🚪 Kicked {member.mention}.", ephemeral=True)
        
        elif self.action == "transfer":
            db = Database()
            await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (member.id, self.channel_id))
            await db.close()
            
            old_owner = interaction.guild.get_member(self.owner_id)
            if old_owner:
                await ch.set_permissions(old_owner, overwrite=None)
            await ch.set_permissions(member, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
            
            view = VCPanelView(self.bot, self.channel_id, member.id)
            await view._update_panel_message(interaction.guild, self.panel_channel, self.message_id)
            await interaction.response.edit_message(content=f"👑 Transferred to {member.mention}.", view=None)


# ========== MAIN VOICE COG ==========
class Voice(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cleanup_task = bot.loop.create_task(self.cleanup_loop())

    async def cog_unload(self):
        self.cleanup_task.cancel()

    async def cleanup_loop(self):
        """Delete empty temporary voice channels after 1 second"""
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
                            if ch_data[4]:
                                db_config = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (guild.id,))
                                if db_config and db_config.get('panel_channel_id'):
                                    panel_ch = guild.get_channel(db_config['panel_channel_id'])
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
            except Exception as e:
                print(f"VC cleanup error: {e}")
            await asyncio.sleep(2)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        """Create temp VC when user joins creator channel"""
        if not after.channel:
            if before.channel:
                db = Database()
                vc_data = await db.fetch("SELECT owner_id, panel_message_id FROM temp_vc_channels WHERE channel_id=?", (before.channel.id,))
                if vc_data:
                    owner = member.guild.get_member(vc_data[0])
                    if not owner or owner not in before.channel.members:
                        if before.channel.members:
                            new_owner = before.channel.members[0]
                            await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (new_owner.id, before.channel.id))
                            await before.channel.set_permissions(new_owner, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
                            if vc_data[1]:
                                db_config = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (member.guild.id,))
                                if db_config and db_config.get('panel_channel_id'):
                                    panel_ch = member.guild.get_channel(db_config['panel_channel_id'])
                                    if panel_ch:
                                        try:
                                            view = VCPanelView(self.bot, before.channel.id, new_owner.id)
                                            await view._update_panel_message(member.guild, panel_ch, vc_data[1])
                                        except:
                                            pass
                await db.close()
            return
        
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
        
        category = member.guild.get_channel(config['category_id']) if config.get('category_id') else after.channel.category
        default_name = config.get('default_name') or "{user}'s VC"
        name = default_name.replace("{user}", member.display_name)[:100]
        
        try:
            overwrites = {
                member.guild.default_role: discord.PermissionOverwrite(connect=True),
                member: discord.PermissionOverwrite(
                    connect=True, manage_channels=True, mute_members=True,
                    deafen_members=True, move_members=True, priority_speaker=True
                )
            }
            
            vc = await member.guild.create_voice_channel(
                name=name, category=category, overwrites=overwrites,
                reason=f"Temp VC created by {member}"
            )
            
            await member.move_to(vc)
            
            view = VCPanelView(self.bot, vc.id, member.id)
            embed = discord.Embed(
                title=f"🍃 Voice Channel Control",
                description=f"**{vc.name}**\nUse the buttons below to control your voice channel.",
                color=Colors.VC, timestamp=datetime.utcnow()
            )
            embed.add_field(name="👑 Owner", value=member.mention)
            embed.add_field(name="👥 Members", value="1")
            embed.add_field(name="🔢 Limit", value="Unlimited")
            embed.add_field(name="🎵 Bitrate", value=f"{vc.bitrate//1000}kbps")
            embed.set_footer(text="🍃 VC deletes 1 second after empty")
            
            panel_msg = await panel_channel.send(embed=embed, view=view)
            
            await db.execute("""
                INSERT INTO temp_vc_channels (guild_id, channel_id, owner_id, panel_message_id, category_id)
                VALUES (?, ?, ?, ?, ?)
            """, (member.guild.id, vc.id, member.id, panel_msg.id, category.id if category else None))
            
            await db.close()
            
        except Exception as e:
            await db.close()
            print(f"Error creating temp VC: {e}")

    # ========== EASY VC SETUP ==========
    @commands.hybrid_command(name="vcsetup")
    @commands.has_permissions(administrator=True)
    async def vcsetup(self, ctx, creator: discord.VoiceChannel = None, panel: discord.TextChannel = None):
        """Easy VC setup - just type ,,vcsetup and done!"""
        await ctx.defer(ephemeral=True)
        
        db = Database()
        
        # Auto-create creator channel if not provided
        if not creator:
            creator_overwrites = {
                ctx.guild.default_role: discord.PermissionOverwrite(connect=True, view_channel=True)
            }
            creator = await ctx.guild.create_voice_channel(
                name="🎤 Create VC",
                category=None,
                overwrites=creator_overwrites,
                reason="Auto-created for VC system"
            )
        
        # Auto-create panel channel if not provided
        if not panel:
            panel_overwrites = {
                ctx.guild.default_role: discord.PermissionOverwrite(read_messages=True, send_messages=False),
                ctx.guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
            }
            panel = await ctx.guild.create_text_channel(
                name="🎮 VC Control",
                overwrites=panel_overwrites,
                topic="🍃 All temporary voice channel controls appear here!",
                reason="Auto-created for VC system"
            )
        
        # Check if config exists
        existing = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (ctx.guild.id,))
        
        if existing:
            await db.execute("""
                UPDATE vc_config 
                SET creator_channel_id=?, panel_channel_id=?, category_id=?, default_name=?, inactive_timeout=?
                WHERE guild_id=?
            """, (creator.id, panel.id, None, "{user}'s VC", 1))
        else:
            await db.execute("""
                INSERT INTO vc_config (guild_id, creator_channel_id, panel_channel_id, category_id, default_name, inactive_timeout)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (ctx.guild.id, creator.id, panel.id, None, "{user}'s VC", 1))
        
        await db.close()
        
        # Send info message
        embed = discord.Embed(
            title="🍃 VC System Ready!",
            description=f"**Join {creator.mention} to create your own temporary voice channel!**\n\n"
                       f"• Your VC will appear in the same category as {creator.mention}\n"
                       f"• A control panel will appear here in {panel.mention}\n"
                       f"• Use the buttons to lock, rename, kick, or transfer your VC\n"
                       f"• **VC auto-deletes 1 second after everyone leaves**\n\n"
                       f"**Need to customize?**\n"
                       f"Use `,,vcsetup #creator-channel #panel-channel` to change channels",
            color=Colors.SUCCESS
        )
        
        await panel.send(embed=embed)
        await ctx.send(f"🍃 VC System setup complete!\n• Creator Channel: {creator.mention}\n• Panel Channel: {panel.mention}", ephemeral=True)

    # ========== OTHER VC COMMANDS ==========
    @commands.hybrid_command(name="vcpanel")
    @commands.has_permissions(administrator=True)
    async def vcpanel(self, ctx):
        """Show current VC setup info"""
        db = Database()
        config = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not config or not config['creator_channel_id']:
            return await ctx.send("VC system not set up. Use `,,vcsetup` first.", ephemeral=True)
        
        creator = ctx.guild.get_channel(config['creator_channel_id'])
        panel = ctx.guild.get_channel(config['panel_channel_id'])
        
        embed = discord.Embed(title="🍃 VC System Status", color=Colors.VC)
        embed.add_field(name="🎤 Creator Channel", value=creator.mention if creator else "Not set")
        embed.add_field(name="🎮 Panel Channel", value=panel.mention if panel else "Not set")
        embed.add_field(name="⏱️ Auto-Delete", value="1 second after empty")
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="vcname")
    async def vcname(self, ctx, *, name: str):
        """Rename your VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_naming")):
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await ch.edit(name=name[:100])
        await ctx.send(f"✏️ Renamed to `{name}`", ephemeral=True)

    @commands.hybrid_command(name="vclimit")
    async def vclimit(self, ctx, limit: int):
        """Set user limit (0-99)"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        if limit < 0 or limit > 99:
            return await ctx.send("Limit must be 0-99.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_limit")):
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await ch.edit(user_limit=limit if limit > 0 else None)
        await ctx.send(f"👥 Limit set to {limit if limit > 0 else 'unlimited'}", ephemeral=True)

    @commands.hybrid_command(name="vclock")
    async def vclock(self, ctx):
        """Lock your VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await ch.set_permissions(ctx.guild.default_role, connect=False)
        await ctx.send("🔒 VC locked.", ephemeral=True)

    @commands.hybrid_command(name="vcunlock")
    async def vcunlock(self, ctx):
        """Unlock your VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await ch.set_permissions(ctx.guild.default_role, connect=None)
        await ctx.send("🔓 VC unlocked.", ephemeral=True)

    @commands.hybrid_command(name="vckick")
    async def vckick(self, ctx, user: discord.Member):
        """Kick user from your VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        ch = ctx.author.voice.channel
        if user not in ch.members:
            return await ctx.send("User not in your VC.", ephemeral=True)
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_kick")):
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await user.move_to(None)
        await ctx.send(f"🚪 Kicked {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcmute")
    async def vcmute(self, ctx, user: discord.Member):
        """Mute user in your VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        ch = ctx.author.voice.channel
        if user not in ch.members:
            return await ctx.send("User not in your VC.", ephemeral=True)
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_mute")):
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await user.edit(mute=True)
        await ctx.send(f"🔇 Muted {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcunmute")
    async def vcunmute(self, ctx, user: discord.Member):
        """Unmute user in your VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        ch = ctx.author.voice.channel
        if user not in ch.members:
            return await ctx.send("User not in your VC.", ephemeral=True)
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_mute")):
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await user.edit(mute=False)
        await ctx.send(f"🔊 Unmuted {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcwhitelist")
    async def vcwhitelist(self, ctx, user: discord.Member):
        """Allow user to join when locked"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            await db.close()
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await ch.set_permissions(user, connect=True)
        await db.execute("INSERT OR IGNORE INTO vc_whitelist VALUES (?, ?)", (ch.id, user.id))
        await db.close()
        await ctx.send(f"✅ Whitelisted {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcblock")
    async def vcblock(self, ctx, user: discord.Member):
        """Block user from joining your VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            await db.close()
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await ch.set_permissions(user, connect=False)
        await db.execute("INSERT OR IGNORE INTO vc_blocked VALUES (?, ?)", (ch.id, user.id))
        if user in ch.members:
            await user.move_to(None)
        await db.close()
        await ctx.send(f"🚫 Blocked {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcclaim")
    async def vcclaim(self, ctx):
        """Claim an abandoned VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id, panel_message_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        if not data:
            await db.close()
            return await ctx.send("Not a temp VC.", ephemeral=True)
        owner = ctx.guild.get_member(data[0])
        if owner and owner in ch.members:
            await db.close()
            return await ctx.send("Owner still in VC.", ephemeral=True)
        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (ctx.author.id, ch.id))
        if owner:
            await ch.set_permissions(owner, overwrite=None)
        await ch.set_permissions(ctx.author, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
        if data[1]:
            db_config = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (ctx.guild.id,))
            if db_config and db_config.get('panel_channel_id'):
                panel_ch = ctx.guild.get_channel(db_config['panel_channel_id'])
                if panel_ch:
                    try:
                        view = VCPanelView(self.bot, ch.id, ctx.author.id)
                        await view._update_panel_message(ctx.guild, panel_ch, data[1])
                    except:
                        pass
        await db.close()
        await ctx.send("👑 You now own this VC!", ephemeral=True)

    @commands.hybrid_command(name="vctransfer")
    async def vctransfer(self, ctx, user: discord.Member):
        """Transfer VC ownership"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        ch = ctx.author.voice.channel
        if user not in ch.members:
            return await ctx.send("User not in your VC.", ephemeral=True)
        db = Database()
        data = await db.fetch("SELECT owner_id, panel_message_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        if not data or data[0] != ctx.author.id:
            await db.close()
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (user.id, ch.id))
        await ch.set_permissions(ctx.author, overwrite=None)
        await ch.set_permissions(user, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
        if data[1]:
            db_config = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (ctx.guild.id,))
            if db_config and db_config.get('panel_channel_id'):
                panel_ch = ctx.guild.get_channel(db_config['panel_channel_id'])
                if panel_ch:
                    try:
                        view = VCPanelView(self.bot, ch.id, user.id)
                        await view._update_panel_message(ctx.guild, panel_ch, data[1])
                    except:
                        pass
        await db.close()
        await ctx.send(f"👑 Transferred to {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcinfo")
    async def vcinfo(self, ctx, channel: discord.VoiceChannel = None):
        """Get VC info"""
        target = channel or (ctx.author.voice.channel if ctx.author.voice else None)
        if not target:
            return await ctx.send("Join a VC or specify one.", ephemeral=True)
        db = Database()
        vc_data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (target.id,))
        await db.close()
        embed = discord.Embed(title=f"🍃 {target.name}", color=Colors.VC)
        embed.add_field(name="👑 Owner", value=f"<@{vc_data[0]}>" if vc_data else "Permanent")
        embed.add_field(name="👥 Members", value=len(target.members))
        embed.add_field(name="🔢 Limit", value=target.user_limit or "Unlimited")
        embed.add_field(name="🎵 Bitrate", value=f"{target.bitrate//1000}kbps")
        if target.members:
            embed.add_field(name="📋 Connected", value="\n".join([f"• {m.mention}" for m in target.members[:15]]), inline=False)
        await ctx.send(embed=embed)


# ========== SETUP ==========
async def setup(bot):
    await bot.add_cog(Voice(bot))