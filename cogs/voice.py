import discord
from discord.ext import commands
from discord.ui import View, Button, Select, Modal, TextInput
from systems.database import Database
from utils.checks import has_fake_permission
from config import Colors
from datetime import datetime
import asyncio
import traceback

class VCPanelView(View):
    def __init__(self, bot, channel_id, owner_id, panel_message_id=None):
        super().__init__(timeout=None)
        self.bot = bot
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.panel_message_id = panel_message_id

    async def update_panel(self, interaction, vc):
        embed = discord.Embed(
            title=f"🍃 Voice Control",
            description=f"**{vc.name}**\nUse the buttons below.",
            color=Colors.VC,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Owner", value=f"<@{self.owner_id}>")
        embed.add_field(name="Members", value=len(vc.members))
        embed.add_field(name="Limit", value=vc.user_limit or "∞")
        embed.add_field(name="Bitrate", value=f"{vc.bitrate//1000}kbps")
        
        if vc.members:
            members_list = "\n".join([f"• {m.mention}" for m in vc.members[:10]])
            if len(vc.members) > 10:
                members_list += f"\n... +{len(vc.members)-10} more"
            embed.add_field(name="Connected", value=members_list, inline=False)
        
        embed.set_footer(text="🍃 VC deletes when empty")
        
        try:
            await interaction.response.edit_message(embed=embed, view=self)
        except:
            pass

    async def get_vc(self, guild):
        return guild.get_channel(self.channel_id)

    @discord.ui.button(label="Lock", emoji="🔒", style=discord.ButtonStyle.secondary, row=0)
    async def lock_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if vc:
            await vc.set_permissions(interaction.guild.default_role, connect=False)
            await interaction.response.send_message("🔒 Locked.", ephemeral=True)

    @discord.ui.button(label="Unlock", emoji="🔓", style=discord.ButtonStyle.secondary, row=0)
    async def unlock_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if vc:
            await vc.set_permissions(interaction.guild.default_role, connect=None)
            await interaction.response.send_message("🔓 Unlocked.", ephemeral=True)

    @discord.ui.button(label="Mute All", emoji="🔇", style=discord.ButtonStyle.secondary, row=0)
    async def muteall_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if vc:
            for m in vc.members:
                if m.id != self.owner_id:
                    try:
                        await m.edit(mute=True)
                    except:
                        pass
            await interaction.response.send_message("🔇 Muted all.", ephemeral=True)

    @discord.ui.button(label="Unmute All", emoji="🔊", style=discord.ButtonStyle.secondary, row=0)
    async def unmuteall_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if vc:
            for m in vc.members:
                try:
                    await m.edit(mute=False)
                except:
                    pass
            await interaction.response.send_message("🔊 Unmuted all.", ephemeral=True)

    @discord.ui.button(label="Rename", emoji="✏️", style=discord.ButtonStyle.primary, row=1)
    async def rename_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only owner can do this.", ephemeral=True)
        modal = VCRenameModal(self.channel_id, self.owner_id, self.bot, self.panel_message_id)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Limit", emoji="👥", style=discord.ButtonStyle.primary, row=1)
    async def limit_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only owner can do this.", ephemeral=True)
        modal = VCLimitModal(self.channel_id, self.owner_id, self.bot, self.panel_message_id)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Kick", emoji="🚪", style=discord.ButtonStyle.danger, row=1)
    async def kick_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if not vc:
            return await interaction.response.send_message("VC not found.", ephemeral=True)
        members = [m for m in vc.members if m.id != self.owner_id]
        if not members:
            return await interaction.response.send_message("No one to kick.", ephemeral=True)
        select = VCUserSelect(self.channel_id, self.owner_id, members, "kick", self.bot, self.panel_message_id)
        view = View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("Select user:", view=view, ephemeral=True)

    @discord.ui.button(label="Transfer", emoji="👑", style=discord.ButtonStyle.primary, row=2)
    async def transfer_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only owner can do this.", ephemeral=True)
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

    @discord.ui.button(label="Info", emoji="ℹ️", style=discord.ButtonStyle.secondary, row=2)
    async def info_btn(self, interaction, button):
        vc = await self.get_vc(interaction.guild)
        if not vc:
            return await interaction.response.send_message("VC not found.", ephemeral=True)
        embed = discord.Embed(title=f"🍃 {vc.name}", color=Colors.VC)
        embed.add_field(name="Owner", value=f"<@{self.owner_id}>")
        embed.add_field(name="Members", value=len(vc.members))
        embed.add_field(name="Limit", value=vc.user_limit or "Unlimited")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="Refresh", emoji="🔄", style=discord.ButtonStyle.success, row=2)
    async def refresh_btn(self, interaction, button):
        vc = await self.get_vc(interaction.guild)
        if vc:
            await self.update_panel(interaction, vc)
        else:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)


class VCRenameModal(Modal, title="Rename VC"):
    name = TextInput(label="New name", placeholder="My VC", max_length=100, required=True)
    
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


class VCLimitModal(Modal, title="Set Limit"):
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
                    await interaction.response.send_message(f"👥 Limit: {val if val > 0 else '∞'}", ephemeral=True)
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
        super().__init__(placeholder=f"Select user...", options=options)
    
    async def callback(self, interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only owner can do this.", ephemeral=True)
        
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
            
            try:
                config = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (interaction.guild.id,))
                if config and config['panel_channel_id']:
                    panel_ch = interaction.guild.get_channel(config['panel_channel_id'])
                    if panel_ch and self.panel_message_id:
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

    async def ensure_db_columns(self):
        """Ensure database has required columns"""
        db = Database()
        try:
            # Check if panel_channel_id exists in vc_config
            try:
                await db.execute("ALTER TABLE vc_config ADD COLUMN panel_channel_id INTEGER")
                print("✅ Added panel_channel_id column to vc_config")
            except:
                pass
            
            # Check if panel_message_id exists in temp_vc_channels
            try:
                await db.execute("ALTER TABLE temp_vc_channels ADD COLUMN panel_message_id INTEGER")
                print("✅ Added panel_message_id column to temp_vc_channels")
            except:
                pass
        except Exception as e:
            print(f"DB check error: {e}")
        finally:
            await db.close()

    async def cleanup_loop(self):
        await self.bot.wait_until_ready()
        await self.ensure_db_columns()
        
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
                        await asyncio.sleep(2)
                        vc = guild.get_channel(ch_data[2])
                        if vc and len(vc.members) == 0:
                            # Delete panel message
                            if len(ch_data) > 4 and ch_data[4]:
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
                            print(f"🗑️ Deleted empty VC: {vc.name}")
                
                await db.close()
            except Exception as e:
                print(f"Cleanup error: {e}")
            await asyncio.sleep(5)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        # Handle owner leaving - transfer ownership
        if not after.channel:
            if before.channel:
                db = Database()
                vc_data = await db.fetch("SELECT owner_id, panel_message_id FROM temp_vc_channels WHERE channel_id=?", (before.channel.id,))
                if vc_data:
                    owner = member.guild.get_member(vc_data[0])
                    if (not owner or owner not in before.channel.members) and before.channel.members:
                        new_owner = before.channel.members[0]
                        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (new_owner.id, before.channel.id))
                        await before.channel.set_permissions(new_owner, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
                        print(f"👑 Transferred VC {before.channel.name} to {new_owner.display_name}")
                await db.close()
            return
        
        # Handle creating new VC
        db = Database()
        
        # Ensure config exists
        config = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (member.guild.id,))
        
        if not config or not config['creator_channel_id']:
            await db.close()
            return
        
        # Check if user joined the creator channel
        if after.channel.id != config['creator_channel_id']:
            await db.close()
            return
        
        panel_channel_id = config.get('panel_channel_id')
        if not panel_channel_id:
            print("❌ No panel_channel_id in config")
            await db.close()
            return
        
        panel_channel = member.guild.get_channel(panel_channel_id)
        if not panel_channel:
            print(f"❌ Panel channel {panel_channel_id} not found")
            await db.close()
            return
        
        default_name = config.get('default_name') or "{user}'s VC"
        name = default_name.replace("{user}", member.display_name)[:100]
        
        try:
            print(f"🎤 Creating VC for {member.display_name}...")
            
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
                reason=f"Temp VC by {member}"
            )
            
            print(f"✅ Created VC: {vc.name}")
            
            # Move member to new VC
            await member.move_to(vc)
            
            # Create panel
            view = VCPanelView(self.bot, vc.id, member.id)
            embed = discord.Embed(
                title=f"🍃 Voice Control",
                description=f"**{vc.name}**\nUse the buttons below to control your VC.",
                color=Colors.VC,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Owner", value=member.mention)
            embed.add_field(name="Members", value="1")
            embed.add_field(name="Limit", value="∞")
            embed.add_field(name="Bitrate", value=f"{vc.bitrate//1000}kbps")
            embed.set_footer(text="🍃 VC deletes when empty")
            
            panel_msg = await panel_channel.send(embed=embed, view=view)
            view.panel_message_id = panel_msg.id
            
            print(f"📝 Sent panel to {panel_channel.name}")
            
            # Save to database
            await db.execute("""
                INSERT INTO temp_vc_channels (guild_id, channel_id, owner_id, panel_message_id)
                VALUES (?, ?, ?, ?)
            """, (member.guild.id, vc.id, member.id, panel_msg.id))
            
            await db.close()
            print(f"✅ Complete! {member.display_name} now owns {vc.name}")
            
        except Exception as e:
            await db.close()
            print(f"❌ Error creating temp VC: {e}")
            traceback.print_exc()

    @commands.hybrid_command(name="vcsetup")
    @commands.has_permissions(administrator=True)
    async def vcsetup(self, ctx, creator: discord.VoiceChannel = None, panel: discord.TextChannel = None):
        """Setup VC system - just type ,,vcsetup"""
        await ctx.defer(ephemeral=True)
        
        await self.ensure_db_columns()
        
        db = Database()
        
        # Create creator channel if not provided
        if not creator:
            creator = await ctx.guild.create_voice_channel(
                name="🎤 Create VC",
                reason="VC System"
            )
            await ctx.send(f"✅ Created creator channel: {creator.mention}", ephemeral=True)
        
        # Create panel channel if not provided
        if not panel:
            overwrites = {
                ctx.guild.default_role: discord.PermissionOverwrite(read_messages=True, send_messages=False),
                ctx.guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
            }
            panel = await ctx.guild.create_text_channel(
                name="🎮 VC Control",
                overwrites=overwrites,
                topic="🍃 VC controls appear here",
                reason="VC System"
            )
            await ctx.send(f"✅ Created panel channel: {panel.mention}", ephemeral=True)
        
        # Save config
        existing = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (ctx.guild.id,))
        
        if existing:
            await db.execute("""
                UPDATE vc_config 
                SET creator_channel_id=?, panel_channel_id=?, default_name=?
                WHERE guild_id=?
            """, (creator.id, panel.id, "{user}'s VC"))
        else:
            await db.execute("""
                INSERT INTO vc_config (guild_id, creator_channel_id, panel_channel_id, default_name, inactive_timeout)
                VALUES (?, ?, ?, ?, 1)
            """, (ctx.guild.id, creator.id, panel.id, "{user}'s VC"))
        
        await db.close()
        
        # Send confirmation
        embed = discord.Embed(
            title="🍃 VC System Ready!",
            description=f"**Join {creator.mention} to create your own VC!**\n\n"
                       f"• Control panel appears in {panel.mention}\n"
                       f"• Use buttons to lock, rename, kick\n"
                       f"• VC auto-deletes when empty",
            color=Colors.SUCCESS
        )
        
        await panel.send(embed=embed)
        
        final_embed = discord.Embed(
            title="✅ VC System Setup Complete",
            description=f"**Creator Channel:** {creator.mention}\n**Panel Channel:** {panel.mention}\n\nJoin {creator.mention} to test it out!",
            color=Colors.SUCCESS
        )
        await ctx.send(embed=final_embed, ephemeral=True)
        
        print(f"✅ VC System setup complete for {ctx.guild.name}")

    @commands.hybrid_command(name="vcinfo")
    async def vcinfo(self, ctx):
        """Show info about current VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        embed = discord.Embed(title=f"🍃 {vc.name}", color=Colors.VC)
        
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        await db.close()
        
        if data:
            embed.add_field(name="Owner", value=f"<@{data[0]}>")
        else:
            embed.add_field(name="Owner", value="Permanent")
        
        embed.add_field(name="Members", value=len(vc.members))
        embed.add_field(name="Limit", value=vc.user_limit or "∞")
        embed.add_field(name="Bitrate", value=f"{vc.bitrate//1000}kbps")
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="vcname")
    async def vcname(self, ctx, *, name: str):
        """Rename your VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        await db.close()
        
        if not data or data[0] != ctx.author.id:
            return await ctx.send("You don't own this VC.", ephemeral=True)
        
        await vc.edit(name=name[:100])
        await ctx.send(f"✏️ Renamed to `{name}`", ephemeral=True)

    @commands.hybrid_command(name="vclimit")
    async def vclimit(self, ctx, limit: int):
        """Set user limit (0-99)"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        
        if limit < 0 or limit > 99:
            return await ctx.send("Limit must be 0-99.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        await db.close()
        
        if not data or data[0] != ctx.author.id:
            return await ctx.send("You don't own this VC.", ephemeral=True)
        
        await vc.edit(user_limit=limit if limit > 0 else None)
        await ctx.send(f"👥 Limit set to {limit if limit > 0 else 'unlimited'}", ephemeral=True)

    @commands.hybrid_command(name="vclock")
    async def vclock(self, ctx):
        """Lock your VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        await db.close()
        
        if not data or data[0] != ctx.author.id:
            return await ctx.send("You don't own this VC.", ephemeral=True)
        
        await vc.set_permissions(ctx.guild.default_role, connect=False)
        await ctx.send("🔒 VC locked.", ephemeral=True)

    @commands.hybrid_command(name="vcunlock")
    async def vcunlock(self, ctx):
        """Unlock your VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        await db.close()
        
        if not data or data[0] != ctx.author.id:
            return await ctx.send("You don't own this VC.", ephemeral=True)
        
        await vc.set_permissions(ctx.guild.default_role, connect=None)
        await ctx.send("🔓 VC unlocked.", ephemeral=True)

    @commands.hybrid_command(name="vckick")
    async def vckick(self, ctx, user: discord.Member):
        """Kick user from your VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        if user not in vc.members:
            return await ctx.send("User not in your VC.", ephemeral=True)
        
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        await db.close()
        
        if not data or data[0] != ctx.author.id:
            return await ctx.send("You don't own this VC.", ephemeral=True)
        
        await user.move_to(None)
        await ctx.send(f"🚪 Kicked {user.mention}", ephemeral=True)

    @commands.hybrid_command(name="vcclaim")
    async def vcclaim(self, ctx):
        """Claim an abandoned VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id, panel_message_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        
        if not data:
            await db.close()
            return await ctx.send("Not a temp VC.", ephemeral=True)
        
        owner = ctx.guild.get_member(data[0])
        if owner and owner in vc.members:
            await db.close()
            return await ctx.send("Owner still in VC.", ephemeral=True)
        
        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (ctx.author.id, vc.id))
        
        if owner:
            await vc.set_permissions(owner, overwrite=None)
        await vc.set_permissions(ctx.author, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
        
        await db.close()
        await ctx.send("🍃 You now own this VC!", ephemeral=True)

    @commands.hybrid_command(name="vctransfer")
    async def vctransfer(self, ctx, user: discord.Member):
        """Transfer VC ownership"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        if user not in vc.members:
            return await ctx.send("User not in your VC.", ephemeral=True)
        
        db = Database()
        data = await db.fetch("SELECT owner_id, panel_message_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        
        if not data or data[0] != ctx.author.id:
            await db.close()
            return await ctx.send("You don't own this VC.", ephemeral=True)
        
        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (user.id, vc.id))
        await vc.set_permissions(ctx.author, overwrite=None)
        await vc.set_permissions(user, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
        await db.close()
        
        await ctx.send(f"👑 Transferred to {user.mention}", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Voice(bot))