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

    @discord.ui.button(label="🔒 Lock", style=discord.ButtonStyle.secondary, row=0)
    async def lock_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if vc:
            await vc.set_permissions(interaction.guild.default_role, connect=False)
            await interaction.response.send_message("VC locked.", ephemeral=True)

    @discord.ui.button(label="🔓 Unlock", style=discord.ButtonStyle.secondary, row=0)
    async def unlock_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        vc = await self.get_vc(interaction.guild)
        if vc:
            await vc.set_permissions(interaction.guild.default_role, connect=None)
            await interaction.response.send_message("VC unlocked.", ephemeral=True)

    @discord.ui.button(label="✏️ Rename", style=discord.ButtonStyle.primary, row=0)
    async def rename_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        modal = VCRenameModal(self.channel_id, self.owner_id)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="👥 Limit", style=discord.ButtonStyle.primary, row=1)
    async def limit_btn(self, interaction, button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("Only the VC owner can do this.", ephemeral=True)
        modal = VCLimitModal(self.channel_id, self.owner_id)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="🚪 Kick", style=discord.ButtonStyle.danger, row=1)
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

    @discord.ui.button(label="👑 Transfer", style=discord.ButtonStyle.blurple, row=1)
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

    @discord.ui.button(label="ℹ️ Info", style=discord.ButtonStyle.secondary, row=2)
    async def info_btn(self, interaction, button):
        vc = await self.get_vc(interaction.guild)
        if not vc:
            return await interaction.response.send_message("VC not found.", ephemeral=True)
        embed = discord.Embed(title=f"VC Info", color=Colors.VC)
        embed.add_field(name="Owner", value=f"<@{self.owner_id}>")
        embed.add_field(name="Members", value=len(vc.members))
        embed.add_field(name="Limit", value=vc.user_limit or "Unlimited")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="🔄 Refresh", style=discord.ButtonStyle.success, row=2)
    async def refresh_btn(self, interaction, button):
        vc = await self.get_vc(interaction.guild)
        if vc:
            embed = discord.Embed(
                title=f"VC Control",
                description=f"**{vc.name}**\nUse the buttons below.",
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


class VCUserSelect(Select):
    def __init__(self, channel_id, owner_id, members, action):
        self.channel_id = channel_id
        self.owner_id = owner_id
        self.action = action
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


# ========== MAIN VOICE COG ==========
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
                            if ch_data[4]:
                                config_res = await db.fetch("SELECT panel_channel_id FROM vc_config WHERE guild_id=?", (guild.id,))
                                if config_res:
                                    panel_ch = guild.get_channel(config_res['panel_channel_id'])
                                    if panel_ch:
                                        try:
                                            msg = await panel_ch.fetch_message(ch_data[4])
                                            await msg.delete()
                                        except:
                                            pass
                            await vc.delete()
                            await db.execute("DELETE FROM temp_vc_channels WHERE id=?", (ch_data[0],))
                            print(f"Deleted empty VC: {vc.name}")
                
                await db.close()
            except Exception as e:
                print(f"Cleanup error: {e}")
            await asyncio.sleep(30)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        """Create temp VC when user joins creator channel"""
        
        if not after.channel:
            return
        
        db = Database()
        config = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (member.guild.id,))
        
        if not config or not config['creator_channel_id']:
            await db.close()
            return
        
        if after.channel.id != config['creator_channel_id']:
            await db.close()
            return
        
        panel_channel_id = config['panel_channel_id']
        default_name = config['default_name'] or "{user}'s VC"
        name = default_name.replace("{user}", member.display_name)[:100]
        
        try:
            print(f"Creating VC for {member.display_name}...")
            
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
            
            print(f"Created VC: {vc.name}")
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
            
            await db.execute("""
                INSERT INTO temp_vc_channels (guild_id, channel_id, owner_id, panel_message_id)
                VALUES (?, ?, ?, ?)
            """, (member.guild.id, vc.id, member.id, panel_msg_id))
            
            await db.close()
            print(f"Complete! {member.display_name} now owns {vc.name}")
            
        except Exception as e:
            await db.close()
            print(f"Error creating VC: {e}")

    @commands.command(name="vcsetup")
    @commands.has_permissions(administrator=True)
    async def vcsetup(self, ctx):
        await ctx.defer(ephemeral=True)
        
        db = Database()
        
        creator = discord.utils.get(ctx.guild.voice_channels, name="➕ Create VC")
        if not creator:
            creator = await ctx.guild.create_voice_channel(name="➕ Create VC", reason="VC System")
            await ctx.send(f"✅ Created creator channel: {creator.mention}", ephemeral=True)
        else:
            await ctx.send(f"✅ Using existing creator channel: {creator.mention}", ephemeral=True)
        
        panel = discord.utils.get(ctx.guild.text_channels, name="🎮 VC Panel")
        if not panel:
            overwrites = {
                ctx.guild.default_role: discord.PermissionOverwrite(read_messages=True, send_messages=False),
                ctx.guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
            }
            panel = await ctx.guild.create_text_channel(name="🎮 VC Panel", overwrites=overwrites, topic="VC control panel appears here")
            await ctx.send(f"✅ Created panel channel: {panel.mention}", ephemeral=True)
        else:
            await ctx.send(f"✅ Using existing panel channel: {panel.mention}", ephemeral=True)
        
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
        
        embed = discord.Embed(
            title="🍃 VC System Ready",
            description=f"**Join {creator.mention} to create your own VC!**\n\n"
                       f"• Your private VC will be created automatically\n"
                       f"• Control panel appears here in {panel.mention}\n"
                       f"• Use buttons to lock, rename, kick, transfer\n"
                       f"• VC auto-deletes when empty",
            color=Colors.SUCCESS
        )
        await panel.send(embed=embed)
        
        await ctx.send(f"✅ VC System setup complete!\nCreator: {creator.mention}\nPanel: {panel.mention}", ephemeral=True)

    @commands.command(name="vcinfo")
    async def vcinfo(self, ctx):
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

    @commands.command(name="vcclaim")
    async def vcclaim(self, ctx):
        if not ctx.author.voice:
            return await ctx.send("Join a VC first.", ephemeral=True)
        
        vc = ctx.author.voice.channel
        db = Database()
        data = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (vc.id,))
        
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
        await ctx.send("You now own this VC!", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Voice(bot))