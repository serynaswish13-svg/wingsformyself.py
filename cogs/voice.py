import discord
from discord.ext import commands
from discord.ui import View, Button, Select, Modal, TextInput
from systems.database import Database
from utils.checks import has_fake_permission
from config import Colors
from datetime import datetime
import asyncio

class VCPanelView(View):
    def __init__(self, bot, channel_id, owner_id):
        super().__init__(timeout=None)
        self.bot = bot
        self.channel_id = channel_id
        self.owner_id = owner_id

    async def _check_owner(self, interaction, perm=None):
        if interaction.user.id == self.owner_id: return True
        if perm and await has_fake_permission(self.bot, interaction.user, interaction.guild, perm): return True
        await interaction.response.send_message("Only VC owner can do that.", ephemeral=True)
        return False

    def _get_channel(self, guild): return guild.get_channel(self.channel_id)

    @discord.ui.button(label="Lock", style=discord.ButtonStyle.gray, row=0)
    async def lock_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_lock"): return
        ch = self._get_channel(interaction.guild)
        if not ch: return await interaction.response.send_message("VC deleted.", ephemeral=True)
        await ch.set_permissions(interaction.guild.default_role, connect=False)
        await interaction.response.send_message("🍃 Locked.", ephemeral=True)

    @discord.ui.button(label="Unlock", style=discord.ButtonStyle.gray, row=0)
    async def unlock_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_lock"): return
        ch = self._get_channel(interaction.guild)
        if not ch: return await interaction.response.send_message("VC deleted.", ephemeral=True)
        await ch.set_permissions(interaction.guild.default_role, connect=None)
        await interaction.response.send_message("Unlocked.", ephemeral=True)

    @discord.ui.button(label="Mute All", style=discord.ButtonStyle.gray, row=0)
    async def muteall_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_mute"): return
        ch = self._get_channel(interaction.guild)
        if not ch: return await interaction.response.send_message("VC deleted.", ephemeral=True)
        c = sum(1 for m in ch.members if m.id != self.owner_id and not (setattr(m, 'edit', None) or True))
        for m in ch.members:
            if m.id != self.owner_id:
                try: await m.edit(mute=True); c = c
                except: pass
        await interaction.response.send_message(f"Muted members.", ephemeral=True)

    @discord.ui.button(label="Unmute All", style=discord.ButtonStyle.gray, row=0)
    async def unmuteall_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_mute"): return
        ch = self._get_channel(interaction.guild)
        if not ch: return await interaction.response.send_message("VC deleted.", ephemeral=True)
        for m in ch.members:
            try: await m.edit(mute=False)
            except: pass
        await interaction.response.send_message("Unmuted.", ephemeral=True)

    @discord.ui.button(label="Rename", style=discord.ButtonStyle.blurple, row=1)
    async def rename_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_naming"): return
        await interaction.response.send_modal(VCRenameModal(self.channel_id, self.owner_id, self.bot))

    @discord.ui.button(label="Limit", style=discord.ButtonStyle.blurple, row=1)
    async def limit_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_limit"): return
        await interaction.response.send_modal(VCLimitModal(self.channel_id, self.owner_id, self.bot))

    @discord.ui.button(label="Kick", style=discord.ButtonStyle.red, row=1)
    async def kick_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_kick"): return
        ch = self._get_channel(interaction.guild)
        if not ch: return await interaction.response.send_message("VC deleted.", ephemeral=True)
        members = [m for m in ch.members if m.id != self.owner_id]
        if not members: return await interaction.response.send_message("No one else.", ephemeral=True)
        view = View(timeout=60); view.add_item(VCUserSelect(self.channel_id, self.owner_id, members, "kick"))
        await interaction.response.send_message("Select user to kick:", view=view, ephemeral=True)

    @discord.ui.button(label="Whitelist", style=discord.ButtonStyle.green, row=2)
    async def whitelist_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_lock"): return
        await interaction.response.send_modal(VCUserInputModal(self.channel_id, self.owner_id, self.bot, "whitelist"))

    @discord.ui.button(label="Block", style=discord.ButtonStyle.red, row=2)
    async def block_btn(self, interaction, button):
        if not await self._check_owner(interaction, "vc_lock"): return
        await interaction.response.send_modal(VCUserInputModal(self.channel_id, self.owner_id, self.bot, "block"))

    @discord.ui.button(label="Transfer", style=discord.ButtonStyle.blurple, row=3)
    async def transfer_btn(self, interaction, button):
        if not await self._check_owner(interaction): return
        ch = self._get_channel(interaction.guild)
        if not ch: return await interaction.response.send_message("VC deleted.", ephemeral=True)
        members = [m for m in ch.members if m.id != self.owner_id]
        if not members: return await interaction.response.send_message("No one to transfer to.", ephemeral=True)
        view = View(timeout=60); view.add_item(VCUserSelect(self.channel_id, self.owner_id, members, "transfer"))
        await interaction.response.send_message("Select new owner:", view=view, ephemeral=True)

    @discord.ui.button(label="Info", style=discord.ButtonStyle.gray, row=3)
    async def info_btn(self, interaction, button):
        ch = self._get_channel(interaction.guild)
        if not ch: return await interaction.response.send_message("VC deleted.", ephemeral=True)
        embed = discord.Embed(title=f"🍃 {ch.name}", color=Colors.VC)
        embed.add_field(name="Members", value=len(ch.members))
        embed.add_field(name="Limit", value=ch.user_limit or "Unlimited")
        embed.add_field(name="Bitrate", value=f"{ch.bitrate//1000}kbps")
        members = "\n".join(m.mention for m in ch.members[:20])
        if len(ch.members) > 20: members += f"\n... +{len(ch.members)-20}"
        embed.add_field(name="Connected", value=members or "None", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

class VCRenameModal(Modal, title="Rename VC"):
    name = TextInput(label="New name", max_length=100, required=True)
    def __init__(self, cid, oid, bot): super().__init__(); self.cid, self.oid, self.bot = cid, oid, bot
    async def on_submit(self, interaction):
        if interaction.user.id != self.oid and not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_naming"):
            return await interaction.response.send_message("Not allowed.", ephemeral=True)
        ch = interaction.guild.get_channel(self.cid)
        if ch: await ch.edit(name=self.name.value[:100]); await interaction.response.send_message("🍃 Renamed.", ephemeral=True)

class VCLimitModal(Modal, title="Set Limit"):
    limit = TextInput(label="Limit (0-99)", required=True)
    def __init__(self, cid, oid, bot): super().__init__(); self.cid, self.oid, self.bot = cid, oid, bot
    async def on_submit(self, interaction):
        if interaction.user.id != self.oid and not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_limit"):
            return await interaction.response.send_message("Not allowed.", ephemeral=True)
        try:
            val = int(self.limit.value)
            if 0 <= val <= 99:
                ch = interaction.guild.get_channel(self.cid)
                if ch: await ch.edit(user_limit=val); await interaction.response.send_message(f"Limit: {val}.", ephemeral=True)
        except: await interaction.response.send_message("Invalid.", ephemeral=True)

class VCUserInputModal(Modal, title="User"):
    user = TextInput(label="User ID or @mention", required=True)
    def __init__(self, cid, oid, bot, action): super().__init__(); self.cid, self.oid, self.bot, self.action = cid, oid, bot, action
    async def on_submit(self, interaction):
        if interaction.user.id != self.oid and not await has_fake_permission(self.bot, interaction.user, interaction.guild, "vc_lock"):
            return await interaction.response.send_message("Not allowed.", ephemeral=True)
        raw = self.user.value.strip()
        if raw.startswith("<@"): raw = raw.replace("<@","").replace(">","").replace("!","")
        try: member = interaction.guild.get_member(int(raw))
        except: return await interaction.response.send_message("User not found.", ephemeral=True)
        ch = interaction.guild.get_channel(self.cid)
        if not ch: return
        db = Database()
        if self.action == "whitelist":
            await ch.set_permissions(member, connect=True)
            await db.execute("INSERT OR IGNORE INTO vc_whitelist VALUES (?,?)", (self.cid, member.id))
        else:
            await ch.set_permissions(member, connect=False)
            await db.execute("INSERT OR IGNORE INTO vc_blocked VALUES (?,?)", (self.cid, member.id))
            if member in ch.members: await member.move_to(None)
        await db.close()
        await interaction.response.send_message(f"{self.action.title()}ed {member.mention}.", ephemeral=True)

class VCUserSelect(Select):
    def __init__(self, cid, oid, members, action):
        self.cid, self.oid, self.action = cid, oid, action
        opts = [discord.SelectOption(label=m.display_name, value=str(m.id)) for m in members[:25]]
        super().__init__(placeholder=f"Select user to {action}...", options=opts)
    async def callback(self, interaction):
        member = interaction.guild.get_member(int(self.values[0]))
        if not member: return await interaction.response.send_message("Not found.", ephemeral=True)
        ch = interaction.guild.get_channel(self.cid)
        if not ch: return
        if self.action == "kick":
            if member in ch.members: await member.move_to(None); await interaction.response.send_message(f"Kicked {member.mention}.", ephemeral=True)
        elif self.action == "transfer":
            db = Database(); await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (member.id, self.cid)); await db.close()
            if ch:
                old = interaction.guild.get_member(self.oid)
                if old: await ch.set_permissions(old, overwrite=None)
                await ch.set_permissions(member, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
            await interaction.response.edit_message(content=f"🍃 Transferred to {member.mention}.", view=None)

class Voice(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cleanup = bot.loop.create_task(self.cleanup_loop())

    async def cog_unload(self): self.cleanup.cancel()

    async def cleanup_loop(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                for r in await db.fetchall("SELECT * FROM temp_vc_channels"):
                    guild = self.bot.get_guild(r[1])
                    if not guild: continue
                    ch = guild.get_channel(r[2])
                    if not ch:
                        if r[4]:
                            tc = guild.get_channel(r[4])
                            if tc: await tc.delete()
                        await db.execute("DELETE FROM temp_vc_channels WHERE id=?", (r[0],)); continue
                    if len(ch.members) == 0:
                        cfg = await db.fetch("SELECT inactive_timeout FROM vc_config WHERE guild_id=?", (guild.id,))
                        timeout = cfg[0] if cfg else 300
                        await asyncio.sleep(min(timeout, 30))
                        ch = guild.get_channel(r[2])
                        if ch and len(ch.members) == 0:
                            if r[4]:
                                tc = guild.get_channel(r[4])
                                if tc: await tc.delete()
                            await ch.delete()
                            await db.execute("DELETE FROM temp_vc_channels WHERE id=?", (r[0],))
                await db.close()
            except: pass
            await asyncio.sleep(30)

        @commands.Cog.listener()
        async def on_voice_state_update(self, member, before, after):
        if not after.channel: return
        db = Database()
        cfg = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (member.guild.id,))
        await db.close()
        if not cfg or not cfg['creator_channel_id'] or after.channel.id != cfg['creator_channel_id']: return
        
        cat = member.guild.get_channel(cfg['category_id']) or after.channel.category
        name = (cfg['default_name'] or "{user}'s VC").replace("{user}", member.display_name)[:100]
        
        try:
            # Create the voice channel
            ch = await member.guild.create_voice_channel(
                name=name,
                category=cat,
                overwrites={
                    member.guild.default_role: discord.PermissionOverwrite(connect=True),
                    member: discord.PermissionOverwrite(
                        connect=True, manage_channels=True, mute_members=True,
                        deafen_members=True, move_members=True, priority_speaker=True
                    )
                }
            )
            await member.move_to(ch)
            
            # Save to database
            db = Database()
            
            # Always create a text channel for the panel
            text_ch_name = f"vc-{member.display_name.lower().replace(' ', '-')[:50]}"
            text_ch = await member.guild.create_text_channel(
                name=text_ch_name,
                category=cat,
                topic=f"Control panel for {member.display_name}'s VC",
                overwrites={
                    member.guild.default_role: discord.PermissionOverwrite(
                        read_messages=True, send_messages=False  # Everyone can see, only owner can use buttons
                    ),
                    member: discord.PermissionOverwrite(
                        read_messages=True, send_messages=True
                    )
                }
            )
            
            # Post the interactive panel once
            view = VCPanelView(self.bot, ch.id, member.id)
            embed = discord.Embed(
                title=f"🍃 {member.display_name}'s VC",
                description="Use the buttons below to control your voice channel.",
                color=Colors.VC
            )
            embed.add_field(name="Channel", value=ch.mention)
            embed.add_field(name="Owner", value=member.mention)
            embed.set_footer(text="This panel updates automatically")
            
            await text_ch.send(embed=embed, view=view)
            
            # Save both channel IDs
            await db.execute(
                "INSERT INTO temp_vc_channels (guild_id, channel_id, owner_id, text_channel_id, category_id) VALUES (?,?,?,?,?)",
                (member.guild.id, ch.id, member.id, text_ch.id, cat.id if cat else None)
            )
            await db.close()
            
        except discord.Forbidden:
            pass
        except Exception as e:
            print(f"Error creating temp VC: {e}")

    @commands.hybrid_command(name="vcsetup")
    @commands.has_permissions(administrator=True)
    async def vcsetup(self, ctx, creator: discord.VoiceChannel = None, category: discord.CategoryChannel = None):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO vc_config (guild_id,creator_channel_id,category_id,default_name,create_text_channel,inactive_timeout) VALUES (?,?,?,?,?,?)",
                         (ctx.guild.id, creator.id if creator else None, category.id if category else None, "{user}'s VC", 0, 300))
        await db.close()
        await ctx.send(f"🍃 VC system: Creator={creator.mention if creator else 'None'}, Category={category.name if category else 'Default'}", ephemeral=True)

    @commands.hybrid_command(name="vcname")
    async def vcname(self, ctx, *, name: str):
        if not ctx.author.voice: return await ctx.send("Join VC.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database(); row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,)); await db.close()
        if not row or (row[0]!=ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_naming")): return await ctx.send("Not your VC.", ephemeral=True)
        await ch.edit(name=name[:100]); await ctx.send("🍃 Renamed.")

    @commands.hybrid_command(name="vclimit")
    async def vclimit(self, ctx, limit: int):
        if not ctx.author.voice: return await ctx.send("Join VC.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database(); row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,)); await db.close()
        if not row or (row[0]!=ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_limit")): return await ctx.send("Not your VC.", ephemeral=True)
        await ch.edit(user_limit=max(0,min(99,limit))); await ctx.send(f"Limit: {limit}.")

    @commands.hybrid_command(name="vclock")
    async def vclock(self, ctx):
        if not ctx.author.voice: return await ctx.send("Join VC.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database(); row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,)); await db.close()
        if not row or (row[0]!=ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")): return await ctx.send("Not your VC.", ephemeral=True)
        await ch.set_permissions(ctx.guild.default_role, connect=False); await ctx.send("🔒 Locked.")

    @commands.hybrid_command(name="vcunlock")
    async def vcunlock(self, ctx):
        if not ctx.author.voice: return await ctx.send("Join VC.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database(); row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,)); await db.close()
        if not row or (row[0]!=ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_lock")): return await ctx.send("Not your VC.", ephemeral=True)
        await ch.set_permissions(ctx.guild.default_role, connect=None); await ctx.send("Unlocked.")

    @commands.hybrid_command(name="vckick")
    async def vckick(self, ctx, user: discord.Member):
        if not ctx.author.voice or user not in ctx.author.voice.channel.members: return await ctx.send("Join same VC.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database(); row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,)); await db.close()
        if not row or (row[0]!=ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_kick")): return await ctx.send("Not your VC.", ephemeral=True)
        await user.move_to(None); await ctx.send(f"Kicked {user.mention}.")

    @commands.hybrid_command(name="vcmute")
    async def vcmute(self, ctx, user: discord.Member):
        if not ctx.author.voice or user not in ctx.author.voice.channel.members: return await ctx.send("Join same VC.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database(); row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,)); await db.close()
        if not row or (row[0]!=ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_mute")): return await ctx.send("Not your VC.", ephemeral=True)
        await user.edit(mute=True); await ctx.send(f"Muted {user.mention}.")

    @commands.hybrid_command(name="vcunmute")
    async def vcunmute(self, ctx, user: discord.Member):
        if not ctx.author.voice: return await ctx.send("Join VC.", ephemeral=True)
        db = Database(); row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ctx.author.voice.channel.id,)); await db.close()
        if not row or (row[0]!=ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_mute")): return await ctx.send("Not your VC.", ephemeral=True)
        await user.edit(mute=False); await ctx.send(f"Unmuted {user.mention}.")

    @commands.hybrid_command(name="vcdeafen")
    async def vcdeafen(self, ctx, user: discord.Member):
        if not ctx.author.voice or user not in ctx.author.voice.channel.members: return await ctx.send("Join same VC.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database(); row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,)); await db.close()
        if not row or (row[0]!=ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_deafen")): return await ctx.send("Not your VC.", ephemeral=True)
        await user.edit(deafen=True); await ctx.send(f"Deafened {user.mention}.")

    @commands.hybrid_command(name="vcundeafen")
    async def vcundeafen(self, ctx, user: discord.Member):
        if not ctx.author.voice: return await ctx.send("Join VC.", ephemeral=True)
        db = Database(); row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ctx.author.voice.channel.id,)); await db.close()
        if not row or (row[0]!=ctx.author.id and not await has_fake_permission(self.bot, ctx.author, ctx.guild, "vc_deafen")): return await ctx.send("Not your VC.", ephemeral=True)
        await user.edit(deafen=False); await ctx.send(f"Undeafened {user.mention}.")

    @commands.hybrid_command(name="vcclaim")
    async def vcclaim(self, ctx):
        if not ctx.author.voice: return await ctx.send("Join VC.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database(); row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,))
        if not row: await db.close(); return await ctx.send("Not a temp VC.", ephemeral=True)
        owner = ctx.guild.get_member(row[0])
        if owner and owner in ch.members: await db.close(); return await ctx.send("Owner present.", ephemeral=True)
        await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (ctx.author.id, ch.id)); await db.close()
        await ch.set_permissions(ctx.author, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
        await ctx.send("🍃 VC claimed.")

    @commands.hybrid_command(name="vctransfer")
    async def vctransfer(self, ctx, user: discord.Member):
        if not ctx.author.voice or user not in ctx.author.voice.channel.members: return await ctx.send("Join same VC.", ephemeral=True)
        ch = ctx.author.voice.channel
        db = Database(); row = await db.fetch("SELECT owner_id FROM temp_vc_channels WHERE channel_id=?", (ch.id,)); await db.close()
        if not row or row[0]!=ctx.author.id: return await ctx.send("Not your VC.", ephemeral=True)
        db = Database(); await db.execute("UPDATE temp_vc_channels SET owner_id=? WHERE channel_id=?", (user.id, ch.id)); await db.close()
        await ch.set_permissions(ctx.author, overwrite=None)
        await ch.set_permissions(user, connect=True, manage_channels=True, mute_members=True, deafen_members=True, move_members=True)
        await ctx.send(f"🍃 Transferred to {user.mention}.")

    @commands.hybrid_command(name="vcinfo")
    async def vcinfo(self, ctx):
        if not ctx.author.voice: return await ctx.send("Join VC.", ephemeral=True)
        ch = ctx.author.voice.channel
        embed = discord.Embed(title=f"🍃 {ch.name}", color=Colors.VC)
        embed.add_field(name="Members", value=len(ch.members))
        embed.add_field(name="Limit", value=ch.user_limit or "Unlimited")
        embed.add_field(name="Bitrate", value=f"{ch.bitrate//1000}kbps")
        members = "\n".join(m.mention for m in ch.members[:20])
        if len(ch.members) > 20: members += f"\n... +{len(ch.members)-20}"
        embed.add_field(name="Connected", value=members or "None", inline=False)
        await ctx.send(embed=embed)

async def setup(bot):
    await bot.add_cog(Voice(bot))