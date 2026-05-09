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
    def __init__(self, bot, channel_id, owner_id, text_channel_id=None):
        super().__init__(timeout=None)
        self.bot = bot
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.text_channel_id = text_channel_id

    async def _check_owner(self, interaction, perm=None):
        if interaction.user.id == self.owner_id:
            return True
        if perm and await has_fake_permission(self.bot, interaction.user, interaction.guild, perm):
            return True
        await interaction.response.send_message("🍃 Only the VC owner can do that.", ephemeral=True)
        return False

    def _get_channel(self, guild):
        return guild.get_channel(self.channel_id)

    async def _update_panel(self, guild):
        """Update the panel embed with current info"""
        if not self.text_channel_id:
            return
        text_ch = guild.get_channel(self.text_channel_id)
        if not text_ch:
            return
        vc = self._get_channel(guild)
        if not vc:
            return
        
        embed = discord.Embed(
            title=f"🍃 {vc.name}",
            description="Use the buttons below to control your voice channel.",
            color=Colors.VC,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Owner", value=f"<@{self.owner_id}>")
        embed.add_field(name="Members", value=len(vc.members))
        embed.add_field(name="Limit", value=vc.user_limit or "Unlimited")
        embed.add_field(name="Bitrate", value=f"{vc.bitrate//1000}kbps")
        
        members_list = "\n".join([f"• {m.mention}" for m in vc.members[:15]])
        if len(vc.members) > 15:
            members_list += f"\n... +{len(vc.members)-15} more"
        embed.add_field(name="Connected", value=members_list or "None", inline=False)
        
        # Get whitelist/block lists
        db = Database()
        whitelist = await db.fetchall("SELECT user_id FROM vc_whitelist WHERE channel_id=?", (self.channel_id,))
        blocked = await db.fetchall("SELECT user_id FROM vc_blocked WHERE channel_id=?", (self.channel_id,))
        await db.close()
        
        if whitelist:
            embed.add_field(name="Whitelisted", value=", ".join([f"<@{w[0]}>" for w in whitelist[:5]]), inline=False)
        if blocked:
            embed.add_field(name="Blocked", value=", ".join([f"<@{b[0]}>" for b in blocked[:5]]), inline=False)
        
        embed.set_footer(text="🍃 Temp Voice Channel")
        
        # Try to update the message, or send new one
        try:
            async for msg in text_ch.history(limit=5):
                if msg.author == self.bot.user and msg.embeds and msg.embeds[0].title == f"🍃 {vc.name}":
                    await msg.edit(embed=embed, view=self)
                    return
            await text_ch.send(embed=embed, view=self)
        except:
            pass

    @discord.ui.button(label="🔒 Lock", style=discord.ButtonStyle.gray, row=0)
    async def lock_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_lock"):
            return
        ch = self._get_channel(interaction.guild)
        if not ch:
            return await interaction.response.send_message("VC no longer exists.", ephemeral=True)
        await ch.set_permissions(interaction.guild.default_role, connect=False)
        await interaction.response.send_message("🍃 VC locked. Only whitelisted users can join.", ephemeral=True)
        await self._update_panel(interaction.guild)

    @discord.ui.button(label="🔓 Unlock", style=discord.ButtonStyle.gray, row=0)
    async def unlock_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_lock"):
            return
        ch = self._get_channel(interaction.guild)
        if not ch:
            return await interaction.response.send_message("VC no longer exists.", ephemeral=True)
        await ch.set_permissions(interaction.guild.default_role, connect=None)
        await interaction.response.send_message("🍃 VC unlocked. Anyone can join.", ephemeral=True)
        await self._update_panel(interaction.guild)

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
        await interaction.response.send_message("🍃 Muted all members.", ephemeral=True)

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
        await interaction.response.send_message("🍃 Unmuted all members.", ephemeral=True)

    @discord.ui.button(label="✏️ Rename", style=discord.ButtonStyle.blurple, row=1)
    async def rename_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_naming"):
            return
        await interaction.response.send_modal(VCRenameModal(self.channel_id, self.owner_id, self.bot, self))

    @discord.ui.button(label="👥 Limit", style=discord.ButtonStyle.blurple, row=1)
    async def limit_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_limit"):
            return
        await interaction.response.send_modal(VCLimitModal(self.channel_id, self.owner_id, self.bot, self))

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
        view.add_item(VCUserSelect(self.channel_id, self.owner_id, members, "kick", self.bot, self))
        await interaction.response.send_message("Select user to kick:", view=view, ephemeral=True)

    @discord.ui.button(label="✅ Whitelist", style=discord.ButtonStyle.green, row=2)
    async def whitelist_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_lock"):
            return
        await interaction.response.send_modal(VCUserInputModal(self.channel_id, self.owner_id, self.bot, self, "whitelist"))

    @discord.ui.button(label="🚫 Block", style=discord.ButtonStyle.red, row=2)
    async def block_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_lock"):
            return
        await interaction.response.send_modal(VCUserInputModal(self.channel_id, self.owner_id, self.bot, self, "block"))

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
        view.add_item(VCUserSelect(self.channel_id, self.owner_id, members, "transfer", self.bot, self))
        await interaction.response.send_message("Select new owner:", view=view, ephemeral=True)

    @discord.ui.button(label="ℹ️ Info", style=discord.ButtonStyle.gray, row=3)
    async def info_btn(self, interaction, button):
        ch = self._get_channel(interaction.guild)
        if not ch:
            return await interaction.response.send_message("VC no longer exists.", ephemeral=True)
        embed = discord.Embed(title=f"🍃 {ch.name}", color=Colors.VC, timestamp=datetime.utcnow())
        embed.add_field(name="Owner", value=f"<@{self.owner_id}>")
        embed.add_field(name="Members", value=len(ch.members))
        embed.add_field(name="Limit", value=ch.user_limit or "Unlimited")
        embed.add_field(name="Bitrate", value=f"{ch.bitrate//1000}kbps")
        members = "\n".join([f"• {m.mention}" for m in ch.members[:20]])
        if len(ch.members) > 20:
            members += f"\n... +{len(ch.members)-20} more"
        embed.add_field(name="Connected", value=members or "None", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="🔄 Refresh", style=discord.ButtonStyle.green, row=3)
    async def refresh_btn(self, interaction, button):
        await self._update_panel(interaction.guild)
        await interaction.response.send_message("🍃 Panel refreshed.", ephemeral=True)


# ========== MODALS ==========
class VCRenameModal(Modal, title="Rename Voice Channel"):
    name = TextInput(label="New name", placeholder="My Awesome VC", max_length=100, required=True)
    
    def __init__(self, channel_id, owner_id, bot, panel_view):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.bot = bot
        self.panel_view = panel_view
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id and not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_naming"):
            return await interaction.response.send_message("Not allowed.", ephemeral=True)
        ch = interaction.guild.get_channel(self.channel_id)
        if ch:
            await ch.edit(name=self.name.value[:100])
            await self.panel_view._update_panel(interaction.guild)
            await interaction.response.send_message(f"🍃 Renamed to `{self.name.value}`", ephemeral=True)
        else:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)


class VCLimitModal(Modal, title="Set User Limit"):
    limit = TextInput(label="Limit (0-99, 0 = unlimited)", placeholder="10", required=True)
    
    def __init__(self, channel_id, owner_id, bot, panel_view):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.bot = bot
        self.panel_view = panel_view
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id and not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_limit"):
            return await interaction.response.send_message("Not allowed.", ephemeral=True)
        try:
            val = int(self.limit.value)
            if 0 <= val <= 99:
                ch = interaction.guild.get_channel(self.channel_id)
                if ch:
                    await ch.edit(user_limit=val)
                    await self.panel_view._update_panel(interaction.guild)
                    await interaction.response.send_message(f"🍃 Limit set to {val if val > 0 else 'unlimited'}.", ephemeral=True)
                else:
                    await interaction.response.send_message("VC no longer exists.", ephemeral=True)
            else:
                await interaction.response.send_message("Limit must be 0-99.", ephemeral=True)
        except:
            await interaction.response.send_message("Invalid number.", ephemeral=True)


class VCUserInputModal(Modal, title="User Management"):
    user = TextInput(label="User ID or @mention", placeholder="@user or 123456789", required=True)
    
    def __init__(self, channel_id, owner_id, bot, panel_view, action):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.bot = bot
        self.panel_view = panel_view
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
            msg = f"🍃 Added {member.mention} to whitelist."
        else:  # block
            await ch.set_permissions(member, connect=False)
            await db.execute("INSERT OR IGNORE INTO vc_blocked VALUES (?, ?)", (self.channel_id, member.id))
            if member in ch.members:
                await member.move_to(None)
            msg = f"🍃 Blocked {member.mention} from joining."
        await db.close()
        
        await self.panel_view._update_panel(interaction.guild)
        await interaction.response.send_message(msg, ephemeral=True)


class VCUserSelect(Select):
    def __init__(self, channel_id, owner_id, members, action, bot, panel_view):
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.action = action
        self.bot = bot
        self.panel_view = panel_view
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
                await interaction.response.send_message(f"🍃 Kicked {member.mention}.", ephemeral=True)
        
        elif self.action == "transfer":
            db = Database()
            await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (member.id, self.channel_id))
            await db.close()
            
            # Update permissions
            old_owner = interaction.guild.get_member(self.owner_id)
            if old_owner:
                await ch.set_permissions(old_owner, overwrite=None)
            await ch.set_permissions(member, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
            
            # Update panel view
            self.panel_view.owner_id = member.id
            
            await self.panel_view._update_panel(interaction.guild)
            await interaction.response.edit_message(content=f"🍃 Transferred to {member.mention}.", view=None)


# ========== MAIN VOICE COG ==========
class Voice(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cleanup_task = bot.loop.create_task(self.cleanup_loop())

    async def cog_unload(self):
        self.cleanup_task.cancel()

    async def cleanup_loop(self):
        """Delete empty temporary voice channels"""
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
                        # Clean up orphaned records
                        if ch_data[4]:
                            tc = guild.get_channel(ch_data[4])
                            if tc:
                                await tc.delete()
                        await db.execute("DELETE FROM temp_vc_channels WHERE id=?", (ch_data[0],))
                        continue
                    
                    if len(vc.members) == 0:
                        # Get timeout from config
                        config = await db.fetch("SELECT inactive_timeout FROM vc_config WHERE guild_id=?", (guild.id,))
                        timeout = config[0] if config else 300
                        
                        await asyncio.sleep(min(timeout, 60))
                        
                        # Re-check after waiting
                        vc = guild.get_channel(ch_data[2])
                        if vc and len(vc.members) == 0:
                            # Delete text channel if exists
                            if ch_data[4]:
                                tc = guild.get_channel(ch_data[4])
                                if tc:
                                    await tc.delete()
                            await vc.delete()
                            await db.execute("DELETE FROM temp_vc_channels WHERE id=?", (ch_data[0],))
                
                await db.close()
            except Exception as e:
                print(f"VC cleanup error: {e}")
            await asyncio.sleep(30)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        """Create temp VC when user joins creator channel"""
        if not after.channel:
            # Check for orphaned VC where owner left
            if before.channel:
                db = Database()
                vc_data = await db.fetch("SELECT owner_id, text_channel_id FROM temp_vc_channels WHERE channel_id=?", (before.channel.id,))
                if vc_data:
                    owner = member.guild.get_member(vc_data[0])
                    if not owner or owner not in before.channel.members:
                        # Owner left, transfer to another member
                        if before.channel.members:
                            new_owner = before.channel.members[0]
                            await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (new_owner.id, before.channel.id))
                            await before.channel.set_permissions(new_owner, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
                            # Update panel
                            panel_text = member.guild.get_channel(vc_data[1]) if vc_data[1] else None
                            if panel_text:
                                async for msg in panel_text.history(limit=10):
                                    if msg.author == self.bot.user and msg.embeds:
                                        for child in msg.components:
                                            pass  # View will be recreated on next interaction
                                # The panel will auto-update when someone clicks it
                await db.close()
            return
        
        db = Database()
        config = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (member.guild.id,))
        
        if not config or not config['creator_channel_id']:
            await db.close()
            return
        
        # Check if user joined the creator channel
        if after.channel.id != config['creator_channel_id']:
            await db.close()
            return
        
        # Create temporary voice channel
        category = member.guild.get_channel(config['category_id']) if config.get('category_id') else after.channel.category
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
                category=category,
                overwrites=overwrites,
                reason=f"Temp VC created by {member}"
            )
            
            await member.move_to(vc)
            
            # Create text control panel if configured
            text_channel_id = None
            if config.get('create_text_channel', 0):
                panel_name = f"vc-{member.display_name.lower().replace(' ', '-')[:50]}"
                text_ch = await member.guild.create_text_channel(
                    name=panel_name,
                    category=category,
                    topic=f"🍃 Control panel for {member.display_name}'s voice channel",
                    reason=f"VC panel for {member}",
                    overwrites={
                        member.guild.default_role: discord.PermissionOverwrite(read_messages=True, send_messages=False),
                        member: discord.PermissionOverwrite(read_messages=True, send_messages=True)
                    }
                )
                text_channel_id = text_ch.id
                
                # Send initial panel
                view = VCPanelView(self.bot, vc.id, member.id, text_ch.id)
                embed = discord.Embed(
                    title=f"🍃 {vc.name}",
                    description="Use the buttons below to control your voice channel.",
                    color=Colors.VC,
                    timestamp=datetime.utcnow()
                )
                embed.add_field(name="Owner", value=member.mention)
                embed.add_field(name="Members", value="1")
                embed.add_field(name="Limit", value="Unlimited")
                embed.add_field(name="Bitrate", value=f"{vc.bitrate//1000}kbps")
                embed.set_footer(text="🍃 Temp Voice Channel")
                
                await text_ch.send(embed=embed, view=view)
            
            # Save to database
            await db.execute("""
                INSERT INTO temp_vc_channels (guild_id, channel_id, owner_id, text_channel_id, category_id)
                VALUES (?, ?, ?, ?, ?)
            """, (member.guild.id, vc.id, member.id, text_channel_id, category.id if category else None))
            
            await db.close()
            
        except discord.Forbidden as e:
            await db.close()
            print(f"Permission error creating VC: {e}")
            await member.send("I don't have permission to create voice channels. Please check my permissions.")
        except Exception as e:
            await db.close()
            print(f"Error creating temp VC: {e}")

    # ========== VC COMMANDS ==========
    
    @commands.hybrid_command(name="vcsetup")
    @commands.has_permissions(administrator=True)
    async def vcsetup(self, ctx, creator: discord.VoiceChannel = None, category: discord.CategoryChannel = None, 
                      default_name: str = "{user}'s VC", create_panel: bool = True, timeout: int = 300):
        """Setup temporary voice channels. `,,vcsetup #Creator Category "Name" true 300`"""
        db = Database()
        
        # Check if config exists
        existing = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (ctx.guild.id,))
        
        if existing:
            await db.execute("""
                UPDATE vc_config 
                SET creator_channel_id=?, category_id=?, default_name=?, create_text_channel=?, inactive_timeout=?
                WHERE guild_id=?
            """, (creator.id if creator else None, category.id if category else None, default_name, 
                 1 if create_panel else 0, timeout, ctx.guild.id))
        else:
            await db.execute("""
                INSERT INTO vc_config (guild_id, creator_channel_id, category_id, default_name, create_text_channel, inactive_timeout)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (ctx.guild.id, creator.id if creator else None, category.id if category else None, default_name,
                  1 if create_panel else 0, timeout))
        
        await db.close()
        
        embed = discord.Embed(title="🍃 VC System Setup", color=Colors.SUCCESS)
        embed.add_field(name="Creator Channel", value=creator.mention if creator else "Not set")
        embed.add_field(name="Category", value=category.name if category else "Same as creator")
        embed.add_field(name="Default Name", value=default_name)
        embed.add_field(name="Create Panel", value="Yes" if create_panel else "No")
        embed.add_field(name="Timeout", value=f"{timeout} seconds")
        
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="vcpanel")
    @commands.has_permissions(administrator=True)
    async def vcpanel(self, ctx, channel: discord.TextChannel = None):
        """Send VC control panel to a specific text channel"""
        target = channel or ctx.channel
        
        db = Database()
        vc_config = await db.fetch("SELECT creator_channel_id FROM vc_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not vc_config or not vc_config['creator_channel_id']:
            return await ctx.send("VC system not set up. Use `,,vcsetup` first.", ephemeral=True)
        
        embed = discord.Embed(
            title="🍃 Temporary Voice Channels",
            description=f"Join <#{vc_config['creator_channel_id']}> to create your own temporary voice channel!\n\n"
                       f"You'll get a control panel where you can:\n"
                       f"• 🔒 Lock/Unlock your VC\n"
                       f"• ✏️ Rename your VC\n"
                       f"• 👥 Set member limit\n"
                       f"• 🚪 Kick members\n"
                       f"• ✅ Whitelist users\n"
                       f"• 👑 Transfer ownership\n"
                       f"• And more!",
            color=Colors.VC
        )
        embed.set_footer(text="🍃 Your VC, your rules")
        
        await target.send(embed=embed)
        await ctx.send(f"🍃 Panel sent to {target.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcname")
    async def vcname(self, ctx, *, name: str):
        """Rename your temporary voice channel"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_naming")):
            return await ctx.send("You don't own this voice channel.", ephemeral=True)
        
        await ch.edit(name=name[:100])
        await ctx.send(f"🍃 Renamed to `{name}`", ephemeral=True)

    @commands.hybrid_command(name="vclimit")
    async def vclimit(self, ctx, limit: int):
        """Set user limit for your temporary voice channel (0-99)"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        if limit < 0 or limit > 99:
            return await ctx.send("Limit must be between 0 and 99.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_limit")):
            return await ctx.send("You don't own this voice channel.", ephemeral=True)
        
        await ch.edit(user_limit=limit if limit > 0 else None)
        await ctx.send(f"🍃 Limit set to {limit if limit > 0 else 'unlimited'}", ephemeral=True)

    @commands.hybrid_command(name="vclock")
    async def vclock(self, ctx):
        """Lock your temporary voice channel"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            return await ctx.send("You don't own this voice channel.", ephemeral=True)
        
        await ch.set_permissions(ctx.guild.default_role, connect=False)
        await ctx.send("🍃 VC locked. Only whitelisted users can join.", ephemeral=True)

    @commands.hybrid_command(name="vcunlock")
    async def vcunlock(self, ctx):
        """Unlock your temporary voice channel"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            return await ctx.send("You don't own this voice channel.", ephemeral=True)
        
        await ch.set_permissions(ctx.guild.default_role, connect=None)
        await ctx.send("🍃 VC unlocked. Anyone can join.", ephemeral=True)

    @commands.hybrid_command(name="vckick")
    async def vckick(self, ctx, user: discord.Member):
        """Kick a user from your temporary voice channel"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        if user not in ch.members:
            return await ctx.send("That user is not in your voice channel.", ephemeral=True)
        
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_kick")):
            return await ctx.send("You don't own this voice channel.", ephemeral=True)
        
        await user.move_to(None)
        await ctx.send(f"🍃 Kicked {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcmute")
    async def vcmute(self, ctx, user: discord.Member):
        """Mute a user in your temporary voice channel"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        if user not in ch.members:
            return await ctx.send("That user is not in your voice channel.", ephemeral=True)
        
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_mute")):
            return await ctx.send("You don't own this voice channel.", ephemeral=True)
        
        await user.edit(mute=True)
        await ctx.send(f"🍃 Muted {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcunmute")
    async def vcunmute(self, ctx, user: discord.Member):
        """Unmute a user in your temporary voice channel"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        if user not in ch.members:
            return await ctx.send("That user is not in your voice channel.", ephemeral=True)
        
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_mute")):
            return await ctx.send("You don't own this voice channel.", ephemeral=True)
        
        await user.edit(mute=False)
        await ctx.send(f"🍃 Unmuted {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcdeafen")
    async def vcdeafen(self, ctx, user: discord.Member):
        """Deafen a user in your temporary voice channel"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        if user not in ch.members:
            return await ctx.send("That user is not in your voice channel.", ephemeral=True)
        
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_deafen")):
            return await ctx.send("You don't own this voice channel.", ephemeral=True)
        
        await user.edit(deafen=True)
        await ctx.send(f"🍃 Deafened {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcundeafen")
    async def vcundeafen(self, ctx, user: discord.Member):
        """Undeafen a user in your temporary voice channel"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        if user not in ch.members:
            return await ctx.send("That user is not in your voice channel.", ephemeral=True)
        
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        await db.close()
        
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_deafen")):
            return await ctx.send("You don't own this voice channel.", ephemeral=True)
        
        await user.edit(deafen=False)
        await ctx.send(f"🍃 Undeafened {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcwhitelist")
    async def vcwhitelist(self, ctx, user: discord.Member):
        """Whitelist a user to join your locked voice channel"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            await db.close()
            return await ctx.send("You don't own this voice channel.", ephemeral=True)
        
        await ch.set_permissions(user, connect=True)
        await db.execute("INSERT OR IGNORE INTO vc_whitelist VALUES (?, ?)", (ch.id, user.id))
        await db.close()
        
        await ctx.send(f"🍃 Whitelisted {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcunwhitelist")
    async def vcunwhitelist(self, ctx, user: discord.Member):
        """Remove a user from whitelist"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            await db.close()
            return await ctx.send("You don't own this voice channel.", ephemeral=True)
        
        await ch.set_permissions(user, overwrite=None)
        await db.execute("DELETE FROM vc_whitelist WHERE channel_id=? AND user_id=?", (ch.id, user.id))
        await db.close()
        
        await ctx.send(f"🍃 Removed {user.mention} from whitelist", ephemeral=True)

    @commands.hybrid_command(name="vcblock")
    async def vcblock(self, ctx, user: discord.Member):
        """Block a user from joining your voice channel"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            await db.close()
            return await ctx.send("You don't own this voice channel.", ephemeral=True)
        
        await ch.set_permissions(user, connect=False)
        await db.execute("INSERT OR IGNORE INTO vc_blocked VALUES (?, ?)", (ch.id, user.id))
        if user in ch.members:
            await user.move_to(None)
        await db.close()
        
        await ctx.send(f"🍃 Blocked {user.mention} from joining.", ephemeral=True)

    @commands.hybrid_command(name="vcunblock")
    async def vcunblock(self, ctx, user: discord.Member):
        """Unblock a user from your voice channel"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        
        if not data or (data[0] != ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")):
            await db.close()
            return await ctx.send("You don't own this voice channel.", ephemeral=True)
        
        await ch.set_permissions(user, overwrite=None)
        await db.execute("DELETE FROM vc_blocked WHERE channel_id=? AND user_id=?", (ch.id, user.id))
        await db.close()
        
        await ctx.send(f"🍃 Unblocked {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcclaim")
    async def vcclaim(self, ctx):
        """Claim an abandoned temporary voice channel"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id, text_channel_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        
        if not data:
            await db.close()
            return await ctx.send("This is not a temporary voice channel.", ephemeral=True)
        
        owner = ctx.guild.get_member(data[0])
        if owner and owner in ch.members:
            await db.close()
            return await ctx.send("The owner is still in the channel.", ephemeral=True)
        
        # Transfer ownership
        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (ctx.author.id, ch.id))
        
        # Update permissions
        if owner:
            await ch.set_permissions(owner, overwrite=None)
        await ch.set_permissions(ctx.author, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
        
        # Update panel if exists
        if data[1]:
            text_ch = ctx.guild.get_channel(data[1])
            if text_ch:
                # Send update notification
                await text_ch.send(f"🍃 VC claimed by {ctx.author.mention}")
        
        await db.close()
        await ctx.send("🍃 You are now the owner of this voice channel!", ephemeral=True)

    @commands.hybrid_command(name="vctransfer")
    async def vctransfer(self, ctx, user: discord.Member):
        """Transfer ownership of your temporary voice channel"""
        if not ctx.author.voice:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        
        ch = ctx.author.voice.channel
        if user not in ch.members:
            return await ctx.send("That user is not in your voice channel.", ephemeral=True)
        
        db = Database()
        data = await db.fetch("SELECT owner_id, text_channel_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        
        if not data or data[0] != ctx.author.id:
            await db.close()
            return await ctx.send("You don't own this voice channel.", ephemeral=True)
        
        # Transfer ownership
        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (user.id, ch.id))
        
        # Update permissions
        await ch.set_permissions(ctx.author, overwrite=None)
        await ch.set_permissions(user, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
        
        # Update panel if exists
        if data[1]:
            text_ch = ctx.guild.get_channel(data[1])
            if text_ch:
                await text_ch.send(f"🍃 VC transferred from {ctx.author.mention} to {user.mention}")
        
        await db.close()
        await ctx.send(f"🍃 Transferred ownership to {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcinfo")
    async def vcinfo(self, ctx, channel: discord.VoiceChannel = None):
        """Get information about a voice channel"""
        target = channel or (ctx.author.voice.channel if ctx.author.voice else None)
        
        if not target:
            return await ctx.send("Join a voice channel or specify one.", ephemeral=True)
        
        db = Database()
        vc_data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (target.id,))
        await db.close()
        
        embed = discord.Embed(title=f"🍃 {target.name}", color=Colors.VC, timestamp=datetime.utcnow())
        embed.add_field(name="Owner", value=f"<@{vc_data[0]}>" if vc_data else "Permanent channel")
        embed.add_field(name="Members", value=len(target.members))
        embed.add_field(name="Limit", value=target.user_limit or "Unlimited")
        embed.add_field(name="Bitrate", value=f"{target.bitrate//1000}kbps")
        
        if target.members:
            members = "\n".join([f"• {m.mention}" for m in target.members[:20]])
            if len(target.members) > 20:
                members += f"\n... +{len(target.members)-20} more"
            embed.add_field(name="Connected", value=members, inline=False)
        
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="vcactivity")
    @commands.has_permissions(administrator=True)
    async def vcactivity(self, ctx):
        """Show all active temporary voice channels"""
        db = Database()
        channels = await db.fetchall("SELECT channel_id, owner_id, text_channel_id, created_at FROM temp_vc_channels WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not channels:
            return await ctx.send("No active temporary voice channels.", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Active VC Channels", color=Colors.VC)
        for ch_data in channels:
            vc = ctx.guild.get_channel(ch_data[0])
            if vc:
                owner = ctx.guild.get_member(ch_data[1])
                embed.add_field(
                    name=vc.name,
                    value=f"Owner: {owner.mention if owner else 'Unknown'}\nMembers: {len(vc.members)}\nLimit: {vc.user_limit or 'Unlimited'}",
                    inline=False
                )
        
        await ctx.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Voice(bot))