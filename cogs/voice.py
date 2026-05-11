import discord
from discord.ext import commands
from discord.ui import View, Button, Select, Modal, TextInput
from systems.database import Database
from config import Colors
from datetime import datetime
import asyncio

# ========== CONTROL PANEL VIEW ==========
class VCPanelView(View):
    def __init__(self, bot, channel_id, owner_id):
        super().__init__(timeout=None)
        self.bot = bot
        self.channel_id = channel_id
        self.owner_id = owner_id

    async def get_vc(self, guild):
        return guild.get_channel(self.channel_id)

    @discord.ui.button(label="Lock", style=discord.ButtonStyle.secondary, emoji="🔒", row=0)
    async def lock_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if vc:
            await vc.set_permissions(interaction.guild.default_role, connect=False)
            await interaction.response.send_message("VC locked.", ephemeral=True)

    @discord.ui.button(label="Unlock", style=discord.ButtonStyle.secondary, emoji="🔓", row=0)
    async def unlock_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if vc:
            await vc.set_permissions(interaction.guild.default_role, connect=None)
            await interaction.response.send_message("VC unlocked.", ephemeral=True)

    @discord.ui.button(label="Mute All", style=discord.ButtonStyle.secondary, emoji="🔇", row=0)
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
            await interaction.response.send_message("Muted all members.", ephemeral=True)

    @discord.ui.button(label="Unmute All", style=discord.ButtonStyle.secondary, emoji="🔊", row=0)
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
            await interaction.response.send_message("Unmuted all members.", ephemeral=True)

    @discord.ui.button(label="Rename", style=discord.ButtonStyle.primary, emoji="✏️", row=1)
    async def rename_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        modal = VCRenameModal(self.channel_id, self.owner_id)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Limit", style=discord.ButtonStyle.primary, emoji="👥", row=1)
    async def limit_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        modal = VCLimitModal(self.channel_id, self.owner_id)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Kick", style=discord.ButtonStyle.red, emoji="🚪", row=1)
    async def kick_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if not vc:
            return await interaction.response.send_message("VC not found.", ephemeral=True)
        members = [m for m in vc.members if m.id != self.owner_id]
        if not members:
            return await interaction.response.send_message("No one to kick.", ephemeral=True)
        select = VCUserSelect(self.channel_id, self.owner_id, members, "kick")
        view = View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("Select user to kick:", view=view, ephemeral=True)

    @discord.ui.button(label="Whitelist", style=discord.ButtonStyle.green, emoji="✅", row=2)
    async def whitelist_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        modal = VCUserInputModal(self.channel_id, self.owner_id, "whitelist")
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Block", style=discord.ButtonStyle.red, emoji="🚫", row=2)
    async def block_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        modal = VCUserInputModal(self.channel_id, self.owner_id, "block")
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Transfer", style=discord.ButtonStyle.blurple, emoji="👑", row=3)
    async def transfer_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if not vc:
            return await interaction.response.send_message("VC not found.", ephemeral=True)
        members = [m for m in vc.members if m.id != self.owner_id]
        if not members:
            return await interaction.response.send_message("No one to transfer to.", ephemeral=True)
        select = VCUserSelect(self.channel_id, self.owner_id, members, "transfer")
        view = View(timeout=60)
        view.add_item(select)
        await interaction.response.send_message("Select new owner:", view=view, ephemeral=True)

    @discord.ui.button(label="Info", style=discord.ButtonStyle.secondary, emoji="ℹ️", row=3)
    async def info_btn(self, interaction, button):
        vc = await self.get_vc(interaction.guild)
        if not vc:
            return await interaction.response.send_message("VC not found.", ephemeral=True)
        embed = discord.Embed(title=f"VC Info: {vc.name}", color=Colors.VC)
        embed.add_field(name="Owner", value=f"<@{self.owner_id}>")
        embed.add_field(name="Members", value=len(vc.members))
        embed.add_field(name="Limit", value=vc.user_limit or "Unlimited")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="Refresh", style=discord.ButtonStyle.green, emoji="🔄", row=3)
    async def refresh_btn(self, interaction, button):
        vc = await self.get_vc(interaction.guild)
        if vc:
            embed = discord.Embed(
                title=f"VC Control Panel",
                description=f"**{vc.name}**\nUse the buttons below to control your voice channel.",
                color=Colors.VC,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Owner", value=f"<@{self.owner_id}>")
            embed.add_field(name="Members", value=len(vc.members))
            embed.add_field(name="Limit", value=vc.user_limit or "Unlimited")
            await interaction.response.edit_message(embed=embed, view=self)
        else:
            await interaction.response.send_message("VC no longer exists.", ephemeral=True)


class VCRenameModal(Modal, title="Rename VC"):
    name = TextInput(label="New name", placeholder="My VC", max_length=100, required=True)
    
    def __init__(self, channel_id, owner_id):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Not allowed.", ephemeral=True)
        vc = interaction.guild.get_channel(self.channel_id)
        if vc:
            await vc.edit(name=self.name.value[:100])
            await interaction.response.send_message(f"Renamed to `{self.name.value}`", ephemeral=True)


class VCLimitModal(Modal, title="Set Limit"):
    limit = TextInput(label="Limit (0-99)", placeholder="10", required=True)
    
    def __init__(self, channel_id, owner_id):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Not allowed.", ephemeral=True)
        try:
            val = int(self.limit.value)
            if 0 <= val <= 99:
                vc = interaction.guild.get_channel(self.channel_id)
                if vc:
                    await vc.edit(user_limit=val if val > 0 else None)
                    await interaction.response.send_message(f"Limit set to {val if val > 0 else 'unlimited'}", ephemeral=True)
        except:
            await interaction.response.send_message("Invalid number.", ephemeral=True)


class VCUserInputModal(Modal, title="User Management"):
    user = TextInput(label="User ID or @mention", placeholder="@user", required=True)
    
    def __init__(self, channel_id, owner_id, action):
        super().__init__()
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.action = action
    
    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id:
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
        
        vc = interaction.guild.get_channel(self.channel_id)
        if not vc:
            return await interaction.response.send_message("VC not found.", ephemeral=True)
        
        db = Database()
        if self.action == "whitelist":
            await vc.set_permissions(member, connect=True)
            await db.execute("INSERT OR IGNORE INTO vc_whitelist VALUES (?, ?)", (self.channel_id, member.id))
            msg = f"Added {member.mention} to whitelist."
        else:
            await vc.set_permissions(member, connect=False)
            await db.execute("INSERT OR IGNORE INTO vc_blocked VALUES (?, ?)", (self.channel_id, member.id))
            if member in vc.members:
                await member.move_to(None)
            msg = f"Blocked {member.mention} from joining."
        await db.close()
        await interaction.response.send_message(msg, ephemeral=True)


class VCUserSelect(Select):
    def __init__(self, channel_id, owner_id, members, action):
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.action = action
        options = [discord.SelectOption(label=m.display_name[:100], value=str(m.id)) for m in members[:25]]
        super().__init__(placeholder=f"Select user to {action}...", options=options)
    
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
                await interaction.response.send_message(f"Kicked {member.mention}.", ephemeral=True)
        
        elif self.action == "transfer":
            db = Database()
            await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (member.id, self.channel_id))
            await db.close()
            
            old_owner = interaction.guild.get_member(self.owner_id)
            if old_owner:
                await vc.set_permissions(old_owner, overwrite=None)
            await vc.set_permissions(member, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
            
            await interaction.response.send_message(f"Transferred to {member.mention}.", ephemeral=True)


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
                        await asyncio.sleep(10)
                        vc = guild.get_channel(ch_data[2])
                        if vc and len(vc.members) == 0:
                            await vc.delete()
                            await db.execute("DELETE FROM temp_vc_channels WHERE id=?", (ch_data[0],))
                            await db.execute("DELETE FROM vc_whitelist WHERE channel_id=?", (ch_data[2],))
                            await db.execute("DELETE FROM vc_blocked WHERE channel_id=?", (ch_data[2],))
                await db.close()
            except Exception as e:
                print(f"Cleanup error: {e}")
            await asyncio.sleep(30)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if not after.channel and before.channel:
            db = Database()
            vc_data = await db.fetch("SELECT owner_id, panel_message_id FROM temp_vc_channels WHERE channel_id=?", (before.channel.id,))
            if vc_data:
                owner = member.guild.get_member(vc_data[0])
                if (not owner or owner not in before.channel.members) and before.channel.members:
                    new_owner = before.channel.members[0]
                    await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (new_owner.id, before.channel.id))
                    await before.channel.set_permissions(new_owner, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
                    if vc_data[1]:
                        config = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (member.guild.id,))
                        if config and config['panel_channel_id']:
                            panel_ch = member.guild.get_channel(config['panel_channel_id'])
                            if panel_ch:
                                try:
                                    msg = await panel_ch.fetch_message(vc_data[1])
                                    new_view = VCPanelView(self.bot, before.channel.id, new_owner.id)
                                    await msg.edit(view=new_view)
                                except:
                                    pass
            await db.close()
            return
        
        if not after.channel:
            return
        
        db = Database()
        config = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (member.guild.id,))
        
        if not config or not config.get('creator_channel_id'):
            await db.close()
            return
        
        if after.channel.id != config['creator_channel_id']:
            await db.close()
            return
        
        panel_channel_id = config.get('panel_channel_id')
        default_name = config.get('default_name') or "{user}'s VC"
        name = default_name.replace("{user}", member.display_name)[:100]
        
        try:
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
            
            vc = await member.guild.create_voice_channel(name=name, overwrites=overwrites, reason=f"Temp VC by {member}")
            await member.move_to(vc)
            
            if panel_channel_id:
                panel_channel = member.guild.get_channel(panel_channel_id)
                if panel_channel:
                    view = VCPanelView(self.bot, vc.id, member.id)
                    embed = discord.Embed(
                        title=f"VC Control Panel",
                        description=f"**{vc.name}**\nUse the buttons below to control your voice channel.",
                        color=Colors.VC,
                        timestamp=datetime.utcnow()
                    )
                    embed.add_field(name="Owner", value=member.mention)
                    embed.add_field(name="Members", value="1")
                    embed.add_field(name="Limit", value="Unlimited")
                    panel_msg = await panel_channel.send(embed=embed, view=view)
                    panel_msg_id = panel_msg.id
                else:
                    panel_msg_id = None
            else:
                panel_msg_id = None
            
            await db.execute("INSERT INTO temp_vc_channels (guild_id, channel_id, owner_id, panel_message_id) VALUES (?,?,?,?)", 
                           (member.guild.id, vc.id, member.id, panel_msg_id))
            await db.close()
            print(f"Created VC for {member.display_name}")
        except Exception as e:
            await db.close()
            print(f"Error creating VC: {e}")

    # ========== VC GROUP COMMANDS (`,,vc ...`) ==========
    
    @commands.group(name="vc", invoke_without_command=True)
    async def vc(self, ctx):
        """Voice channel management commands. Use ,,vc help for more info."""
        embed = discord.Embed(
            title="🎤 Voice Commands",
            description="```\n,,vc setup          - Setup the VC system (admin only)\n,,vc info           - Info about your current VC\n,,vc lock           - Lock your VC\n,,vc unlock         - Unlock your VC\n,,vc name <name>    - Rename your VC\n,,vc limit <0-99>   - Set user limit\n,,vc claim          - Claim an abandoned VC\n,,vc transfer @user - Transfer ownership\n,,vc kick @user     - Kick user from your VC\n,,vc whitelist @user - Allow user to join when locked\n,,vc block @user    - Block user from joining\n```",
            color=Colors.VC
        )
        await ctx.send(embed=embed, ephemeral=True)

    @vc.command(name="setup")
    @commands.has_permissions(administrator=True)
    async def vc_setup(self, ctx):
        """Setup the entire VC system"""
        await ctx.defer(ephemeral=True)
        
        db = Database()
        
        creator = discord.utils.get(ctx.guild.voice_channels, name="Create VC")
        if not creator:
            creator = await ctx.guild.create_voice_channel(name="Create VC", reason="VC System Setup")
        
        panel = discord.utils.get(ctx.guild.text_channels, name="vc-panel")
        if not panel:
            overwrites = {
                ctx.guild.default_role: discord.PermissionOverwrite(read_messages=True, send_messages=False),
                ctx.guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
            }
            panel = await ctx.guild.create_text_channel(name="vc-panel", overwrites=overwrites, topic="VC control panel")
        
        existing = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (ctx.guild.id,))
        if existing:
            await db.execute("UPDATE vc_config SET creator_channel_id=?, panel_channel_id=?, default_name=? WHERE guild_id=?", 
                           (creator.id, panel.id, "{user}'s VC", ctx.guild.id))
        else:
            await db.execute("INSERT INTO vc_config (guild_id, creator_channel_id, panel_channel_id, default_name) VALUES (?,?,?,?)", 
                           (ctx.guild.id, creator.id, panel.id, "{user}'s VC"))
        
        await db.close()
        
        embed = discord.Embed(
            title="VC System Ready",
            description=f"Join {creator.mention} to create your own VC!\nControl panel appears in {panel.mention}",
            color=Colors.SUCCESS
        )
        await panel.send(embed=embed)
        await ctx.send(f"VC System setup complete!\nCreator: {creator.mention}\nPanel: {panel.mention}", ephemeral=True)

    @vc.command(name="info")
    async def vc_info(self, ctx):
        """Show info about your current VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        vc = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        await db.close()
        embed = discord.Embed(title=f"VC Info: {vc.name}", color=Colors.VC)
        embed.add_field(name="Owner", value=f"<@{data[0]}>" if data else "Permanent")
        embed.add_field(name="Members", value=len(vc.members))
        embed.add_field(name="Limit", value=vc.user_limit or "Unlimited")
        await ctx.send(embed=embed, ephemeral=True)

    @vc.command(name="lock")
    async def vc_lock(self, ctx):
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
        await ctx.send("VC locked.", ephemeral=True)

    @vc.command(name="unlock")
    async def vc_unlock(self, ctx):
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
        await ctx.send("VC unlocked.", ephemeral=True)

    @vc.command(name="name")
    async def vc_name(self, ctx, *, name: str):
        """Rename your VC - ,,vc name My New VC Name"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        vc = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        await db.close()
        if not data or data[0] != ctx.author.id:
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await vc.edit(name=name[:100])
        await ctx.send(f"Renamed to `{name}`", ephemeral=True)

    @vc.command(name="limit")
    async def vc_limit(self, ctx, limit: int):
        """Set user limit (0-99, 0 = unlimited)"""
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
        await ctx.send(f"Limit set to {limit if limit > 0 else 'unlimited'}", ephemeral=True)

    @vc.command(name="claim")
    async def vc_claim(self, ctx):
        """Claim an abandoned VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        vc = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id, panel_message_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        if not data:
            return await ctx.send("Not a temp VC.", ephemeral=True)
        owner = ctx.guild.get_member(data[0])
        if owner and owner in vc.members:
            return await ctx.send("Owner still in VC.", ephemeral=True)
        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (ctx.author.id, vc.id))
        if owner:
            await vc.set_permissions(owner, overwrite=None)
        await vc.set_permissions(ctx.author, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
        await db.close()
        await ctx.send("You now own this VC!", ephemeral=True)

    @vc.command(name="transfer")
    async def vc_transfer(self, ctx, user: discord.Member):
        """Transfer VC ownership to another member"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        vc = ctx.author.voice.channel
        if user not in vc.members:
            return await ctx.send("User not in your VC.", ephemeral=True)
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        if not data or data[0] != ctx.author.id:
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (user.id, vc.id))
        await vc.set_permissions(ctx.author, overwrite=None)
        await vc.set_permissions(user, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
        await db.close()
        await ctx.send(f"Transferred ownership to {user.mention}", ephemeral=True)

    @vc.command(name="kick")
    async def vc_kick(self, ctx, user: discord.Member):
        """Kick a user from your VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        vc = ctx.author.voice.channel
        if user not in vc.members:
            return await ctx.send("User not in your VC.", ephemeral=True)
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        if not data or data[0] != ctx.author.id:
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await user.move_to(None)
        await ctx.send(f"Kicked {user.mention}", ephemeral=True)

    @vc.command(name="whitelist")
    async def vc_whitelist(self, ctx, user: discord.Member):
        """Allow a user to join when VC is locked"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        vc = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        if not data or data[0] != ctx.author.id:
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await vc.set_permissions(user, connect=True)
        await db.execute("INSERT OR IGNORE INTO vc_whitelist VALUES (?, ?)", (vc.id, user.id))
        await db.close()
        await ctx.send(f"Whitelisted {user.mention}", ephemeral=True)

    @vc.command(name="block")
    async def vc_block(self, ctx, user: discord.Member):
        """Block a user from joining your VC"""
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        vc = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        if not data or data[0] != ctx.author.id:
            return await ctx.send("You don't own this VC.", ephemeral=True)
        await vc.set_permissions(user, connect=False)
        await db.execute("INSERT OR IGNORE INTO vc_blocked VALUES (?, ?)", (vc.id, user.id))
        if user in vc.members:
            await user.move_to(None)
        await db.close()
        await ctx.send(f"Blocked {user.mention}", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Voice(bot))