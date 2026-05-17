import discord
from discord.ext import commands
from discord.ui import Select, View, Button, Modal, TextInput
from datetime import datetime
import aiohttp
import asyncio
from typing import List, Optional, Dict, Any

# Try to import Colors, fallback if not available
try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2d8a4e
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c
        WEBHOOK = 0x9c27b0


class WebhookManager(commands.Cog):
    """Complete webhook management system with interactive UI"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._webhook_cache: Dict[int, List[discord.Webhook]] = {}
        self._cache_time: Dict[int, float] = {}
        self._cache_ttl = 60  # Cache webhooks for 60 seconds

    async def cog_load(self):
        """Called when cog loads"""
        print("✅ WebhookManager cog loaded")

    async def _get_webhooks(self, guild: discord.Guild, force_refresh: bool = False) -> List[discord.Webhook]:
        """Get webhooks with caching"""
        now = datetime.utcnow().timestamp()
        
        if not force_refresh and guild.id in self._webhook_cache:
            if now - self._cache_time.get(guild.id, 0) < self._cache_ttl:
                return self._webhook_cache[guild.id]
        
        webhooks = await guild.webhooks()
        self._webhook_cache[guild.id] = webhooks
        self._cache_time[guild.id] = now
        return webhooks

    async def _find_webhook(self, guild: discord.Guild, name_or_id: str) -> Optional[discord.Webhook]:
        """Find webhook by name or ID"""
        webhooks = await self._get_webhooks(guild)
        
        # Try as ID first
        if name_or_id.isdigit():
            wh = discord.utils.get(webhooks, id=int(name_or_id))
            if wh:
                return wh
        
        # Try as name (case-insensitive)
        return discord.utils.get(webhooks, name=name_or_id)

    @commands.group(name="webhook", aliases=["wh"], invoke_without_command=True)
    @commands.has_permissions(manage_webhooks=True)
    @commands.bot_has_permissions(manage_webhooks=True)
    async def webhook(self, ctx: commands.Context):
        """Webhook management commands"""
        embed = discord.Embed(
            title="🔗 Webhook Management",
            description="```\n,,webhook create <name> [#channel]   - Create webhook\n,,webhook send <name> <message>       - Send via webhook\n,,webhook list                        - List webhooks\n,,webhook info <name/id>              - Webhook info\n,,webhook delete <name/id>            - Delete webhook\n,,webhook rename <name/id> <new>      - Rename webhook\n,,webhook panel                       - Open interactive panel\n```",
            color=Colors.WEBHOOK,
            timestamp=datetime.utcnow()
        )
        embed.set_footer(text="Webhooks are powerful tools - use responsibly!")
        await ctx.send(embed=embed, ephemeral=True)

    @webhook.command(name="create", aliases=["new"])
    async def wh_create(self, ctx: commands.Context, name: str, channel: discord.TextChannel = None):
        """Create a webhook - ,,webhook create MyWebhook #channel"""
        target = channel or ctx.channel
        
        # Validate name
        if len(name) < 1 or len(name) > 80:
            return await ctx.send("❌ Webhook name must be between 1 and 80 characters.", ephemeral=True)
        
        try:
            wh = await target.create_webhook(name=name, reason=f"Created by {ctx.author}")
            # Clear cache
            self._webhook_cache.pop(ctx.guild.id, None)
            
            embed = discord.Embed(
                title="✅ Webhook Created",
                description=f"**Name:** {wh.name}\n**Channel:** {target.mention}\n**ID:** `{wh.id}`",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            embed.set_footer(text=f"Created by {ctx.author}")
            await ctx.send(embed=embed, ephemeral=True)
            
        except discord.Forbidden:
            await ctx.send("❌ I don't have permission to create webhooks in that channel.", ephemeral=True)
        except discord.HTTPException as e:
            await ctx.send(f"❌ Failed to create webhook: {e}", ephemeral=True)

    @webhook.command(name="send")
    async def wh_send(self, ctx: commands.Context, webhook_name: str, *, content: str):
        """Send a message via webhook - ,,webhook send MyWebhook Hello"""
        wh = await self._find_webhook(ctx.guild, webhook_name)
        
        if not wh:
            return await ctx.send(f"❌ Webhook '{webhook_name}' not found.", ephemeral=True)
        
        # Format content with placeholders
        content = content.replace("{user}", ctx.author.mention)
        content = content.replace("{user.name}", ctx.author.name)
        content = content.replace("{server}", ctx.guild.name)
        content = content.replace("{guild}", ctx.guild.name)
        content = content.replace("{time}", datetime.utcnow().strftime("%H:%M"))
        content = content.replace("{date}", datetime.utcnow().strftime("%Y-%m-%d"))
        
        try:
            await wh.send(
                content=content,
                username=wh.name,
                avatar_url=wh.avatar.url if wh.avatar else None
            )
            await ctx.send("✅ Message sent via webhook.", ephemeral=True)
        except discord.Forbidden:
            await ctx.send("❌ I don't have permission to use that webhook.", ephemeral=True)
        except discord.HTTPException as e:
            await ctx.send(f"❌ Failed to send message: {e}", ephemeral=True)

    @webhook.command(name="delete", aliases=["remove"])
    async def wh_delete(self, ctx: commands.Context, *, name_or_id: str):
        """Delete a webhook - ,,webhook delete MyWebhook"""
        wh = await self._find_webhook(ctx.guild, name_or_id)
        
        if not wh:
            return await ctx.send("❌ Webhook not found.", ephemeral=True)
        
        # Confirm deletion
        confirm_msg = await ctx.send(
            f"⚠️ Are you sure you want to delete webhook **{wh.name}**?\n"
            f"Reply with `yes` within 15 seconds to confirm.",
            ephemeral=True
        )
        
        def check(m):
            return m.author == ctx.author and m.content.lower() == 'yes' and m.channel == ctx.channel
        
        try:
            await self.bot.wait_for('message', timeout=15.0, check=check)
        except asyncio.TimeoutError:
            await ctx.send("❌ Webhook deletion cancelled.", ephemeral=True)
            return
        
        try:
            await wh.delete()
            # Clear cache
            self._webhook_cache.pop(ctx.guild.id, None)
            await ctx.send(f"✅ Webhook **{wh.name}** deleted.", ephemeral=True)
        except discord.HTTPException as e:
            await ctx.send(f"❌ Failed to delete webhook: {e}", ephemeral=True)

    @webhook.command(name="list", aliases=["ls"])
    async def wh_list(self, ctx: commands.Context):
        """List all webhooks in the server"""
        webhooks = await self._get_webhooks(ctx.guild, force_refresh=True)
        
        if not webhooks:
            embed = discord.Embed(
                title="🔗 Webhooks",
                description="No webhooks found in this server.",
                color=Colors.WEBHOOK
            )
            return await ctx.send(embed=embed, ephemeral=True)
        
        embed = discord.Embed(
            title="🔗 Webhooks",
            description=f"Total: **{len(webhooks)}**",
            color=Colors.WEBHOOK,
            timestamp=datetime.utcnow()
        )
        
        for wh in webhooks[:20]:  # Limit to 20 per embed
            channel = ctx.guild.get_channel(wh.channel_id)
            embed.add_field(
                name=f"📌 {wh.name}",
                value=f"Channel: {channel.mention if channel else 'Unknown'}\nID: `{wh.id}`",
                inline=False
            )
        
        if len(webhooks) > 20:
            embed.set_footer(text=f"Showing 20 of {len(webhooks)} webhooks")
        
        await ctx.send(embed=embed, ephemeral=True)

    @webhook.command(name="info")
    async def wh_info(self, ctx: commands.Context, *, name_or_id: str):
        """Get info about a webhook - ,,webhook info MyWebhook"""
        wh = await self._find_webhook(ctx.guild, name_or_id)
        
        if not wh:
            return await ctx.send("❌ Webhook not found.", ephemeral=True)
        
        channel = ctx.guild.get_channel(wh.channel_id)
        
        embed = discord.Embed(
            title=f"🔗 {wh.name}",
            color=Colors.WEBHOOK,
            timestamp=wh.created_at
        )
        embed.add_field(name="ID", value=f"`{wh.id}`", inline=True)
        embed.add_field(name="Channel", value=channel.mention if channel else "Unknown", inline=True)
        embed.add_field(name="Created", value=wh.created_at.strftime("%b %d, %Y • %H:%M"), inline=True)
        
        if wh.user:
            embed.add_field(name="Created By", value=f"{wh.user.mention}", inline=True)
        
        if wh.avatar:
            embed.set_thumbnail(url=wh.avatar.url)
        
        await ctx.send(embed=embed, ephemeral=True)

    @webhook.command(name="rename")
    async def wh_rename(self, ctx: commands.Context, name_or_id: str, *, new_name: str):
        """Rename a webhook - ,,webhook rename MyWebhook NewName"""
        if len(new_name) < 1 or len(new_name) > 80:
            return await ctx.send("❌ Webhook name must be between 1 and 80 characters.", ephemeral=True)
        
        wh = await self._find_webhook(ctx.guild, name_or_id)
        
        if not wh:
            return await ctx.send("❌ Webhook not found.", ephemeral=True)
        
        try:
            old_name = wh.name
            await wh.edit(name=new_name)
            # Clear cache
            self._webhook_cache.pop(ctx.guild.id, None)
            await ctx.send(f"✅ Webhook renamed from **{old_name}** to **{new_name}**.", ephemeral=True)
        except discord.HTTPException as e:
            await ctx.send(f"❌ Failed to rename webhook: {e}", ephemeral=True)

    @webhook.command(name="panel")
    async def wh_panel(self, ctx: commands.Context):
        """Open interactive webhook panel"""
        # Check if server has webhooks
        webhooks = await self._get_webhooks(ctx.guild)
        
        embed = discord.Embed(
            title="🔗 Webhook Control Panel",
            description="```\nSelect an action from the buttons below.\n```",
            color=Colors.WEBHOOK,
            timestamp=datetime.utcnow()
        )
        embed.add_field(
            name="Available Actions",
            value="• Create new webhooks\n• Send messages via webhooks\n• Manage existing webhooks\n• Create and send embeds",
            inline=False
        )
        
        view = WebhookMainView(ctx, self.bot)
        await ctx.send(embed=embed, view=view, ephemeral=True)


# ========== UI VIEWS ==========

class WebhookMainView(View):
    """Main webhook panel view"""
    
    def __init__(self, ctx: commands.Context, bot: commands.Bot):
        super().__init__(timeout=300)
        self.ctx = ctx
        self.bot = bot

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("❌ This panel is not for you.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True
        try:
            await self.message.edit(view=self)
        except Exception:
            pass

    @discord.ui.button(label="📝 Create", style=discord.ButtonStyle.success, row=0)
    async def create_btn(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_modal(WebhookCreateModal(self.ctx))

    @discord.ui.button(label="📤 Send", style=discord.ButtonStyle.primary, row=0)
    async def send_btn(self, interaction: discord.Interaction, button: Button):
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("❌ No webhooks available in this server.", ephemeral=True)
        
        view = WebhookSelectView(self.ctx, webhooks, "send")
        await interaction.response.send_message("📌 Select a webhook to send a message:", view=view, ephemeral=True)

    @discord.ui.button(label="⚙️ Manage", style=discord.ButtonStyle.secondary, row=0)
    async def manage_btn(self, interaction: discord.Interaction, button: Button):
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("❌ No webhooks available in this server.", ephemeral=True)
        
        view = WebhookSelectView(self.ctx, webhooks, "manage")
        await interaction.response.send_message("⚙️ Select a webhook to manage:", view=view, ephemeral=True)

    @discord.ui.button(label="📋 List", style=discord.ButtonStyle.secondary, row=1)
    async def list_btn(self, interaction: discord.Interaction, button: Button):
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("❌ No webhooks in this server.", ephemeral=True)
        
        embed = discord.Embed(
            title="🔗 Webhooks",
            color=Colors.WEBHOOK,
            timestamp=datetime.utcnow()
        )
        for wh in webhooks[:15]:
            channel = self.ctx.guild.get_channel(wh.channel_id)
            embed.add_field(
                name=wh.name,
                value=f"Channel: {channel.mention if channel else 'Unknown'}\nID: `{wh.id}`",
                inline=False
            )
        
        if len(webhooks) > 15:
            embed.set_footer(text=f"Showing 15 of {len(webhooks)} webhooks")
        
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="🎨 Embed", style=discord.ButtonStyle.success, row=1)
    async def embed_btn(self, interaction: discord.Interaction, button: Button):
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("❌ No webhooks available.", ephemeral=True)
        
        await interaction.response.send_modal(EmbedCreatorModal(self.ctx, webhooks))

    @discord.ui.button(label="❌ Close", style=discord.ButtonStyle.danger, row=1)
    async def close_btn(self, interaction: discord.Interaction, button: Button):
        await interaction.message.delete()
        await interaction.response.send_message("✅ Panel closed.", ephemeral=True, delete_after=3)


class WebhookCreateModal(Modal, title="Create Webhook"):
    """Modal for creating a new webhook"""
    
    name = TextInput(label="Webhook Name", placeholder="My Awesome Webhook", required=True, max_length=80)
    channel = TextInput(label="Channel", placeholder="#general or channel ID (optional)", required=False)
    avatar = TextInput(label="Avatar URL", placeholder="https://example.com/image.png (optional)", required=False)

    def __init__(self, ctx: commands.Context):
        super().__init__()
        self.ctx = ctx

    async def on_submit(self, interaction: discord.Interaction):
        # Determine target channel
        target = self.ctx.channel
        
        if self.channel.value:
            # Try to parse as mention or ID
            channel_input = self.channel.value.strip()
            if channel_input.startswith('<#') and channel_input.endswith('>'):
                channel_id = int(channel_input[2:-1])
                target = self.ctx.guild.get_channel(channel_id)
            elif channel_input.isdigit():
                target = self.ctx.guild.get_channel(int(channel_input))
            else:
                # Try to find by name
                target = discord.utils.get(self.ctx.guild.text_channels, name=channel_input.lstrip('#'))
            
            if not target:
                return await interaction.response.send_message("❌ Invalid channel. Please mention a channel or provide a valid channel ID.", ephemeral=True)
        
        try:
            wh = await target.create_webhook(name=self.name.value, reason=f"Created by {self.ctx.author}")
            
            # Set avatar if provided
            if self.avatar.value:
                try:
                    async with aiohttp.ClientSession() as session:
                        async with session.get(self.avatar.value) as resp:
                            if resp.status == 200:
                                await wh.edit(avatar=await resp.read())
                except Exception:
                    pass  # Avatar update failed, but webhook still created
            
            embed = discord.Embed(
                title="✅ Webhook Created",
                description=f"**Name:** {wh.name}\n**Channel:** {target.mention}\n**ID:** `{wh.id}`",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            
        except discord.Forbidden:
            await interaction.response.send_message("❌ I don't have permission to create webhooks in that channel.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"❌ Failed to create webhook: {e}", ephemeral=True)


class WebhookSelectView(View):
    """View for selecting a webhook from dropdown"""
    
    def __init__(self, ctx: commands.Context, webhooks: List[discord.Webhook], action: str):
        super().__init__(timeout=120)
        self.ctx = ctx
        self.add_item(WebhookSelectDropdown(webhooks, ctx, action))


class WebhookSelectDropdown(Select):
    """Dropdown for webhook selection"""
    
    def __init__(self, webhooks: List[discord.Webhook], ctx: commands.Context, action: str):
        self.webhooks = webhooks
        self.ctx = ctx
        self.action = action
        
        options = []
        for i, wh in enumerate(webhooks[:25]):
            label = wh.name[:100]
            options.append(discord.SelectOption(label=label, value=str(i)))
        
        super().__init__(placeholder="Select a webhook...", options=options)

    async def callback(self, interaction: discord.Interaction):
        wh = self.webhooks[int(self.values[0])]
        
        if self.action == "send":
            await interaction.response.send_modal(WebhookSendModal(self.ctx, wh))
        elif self.action == "manage":
            await interaction.response.edit_message(
                content=f"⚙️ Managing: **{wh.name}**",
                view=ManageActionView(self.ctx, wh)
            )


class WebhookSendModal(Modal, title="Send Message via Webhook"):
    """Modal for sending a message via webhook"""
    
    content = TextInput(
        label="Message",
        style=discord.TextStyle.paragraph,
        placeholder="Hello, world!\n\nPlaceholders: {user}, {server}, {time}, {date}",
        required=True,
        max_length=2000
    )
    
    def __init__(self, ctx: commands.Context, webhook: discord.Webhook):
        super().__init__()
        self.ctx = ctx
        self.wh = webhook
    
    async def on_submit(self, interaction: discord.Interaction):
        try:
            content = self.content.value
            content = content.replace("{user}", self.ctx.author.mention)
            content = content.replace("{user.name}", self.ctx.author.name)
            content = content.replace("{server}", self.ctx.guild.name)
            content = content.replace("{guild}", self.ctx.guild.name)
            content = content.replace("{time}", datetime.utcnow().strftime("%H:%M"))
            content = content.replace("{date}", datetime.utcnow().strftime("%Y-%m-%d"))
            
            await self.wh.send(
                content=content,
                username=self.wh.name,
                avatar_url=self.wh.avatar.url if self.wh.avatar else None
            )
            await interaction.response.send_message("✅ Message sent successfully!", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"❌ Failed to send message: {e}", ephemeral=True)


class ManageActionView(View):
    """View for managing a selected webhook"""
    
    def __init__(self, ctx: commands.Context, webhook: discord.Webhook):
        super().__init__(timeout=120)
        self.ctx = ctx
        self.wh = webhook

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("❌ This menu is not for you.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="✏️ Rename", style=discord.ButtonStyle.primary, row=0)
    async def rename_btn(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_modal(RenameWebhookModal(self.wh))

    @discord.ui.button(label="🖼️ Avatar", style=discord.ButtonStyle.primary, row=0)
    async def avatar_btn(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_modal(AvatarWebhookModal(self.wh))

    @discord.ui.button(label="📺 Channel", style=discord.ButtonStyle.primary, row=0)
    async def channel_btn(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_modal(ChannelWebhookModal(self.ctx, self.wh))

    @discord.ui.button(label="🗑️ Delete", style=discord.ButtonStyle.danger, row=1)
    async def delete_btn(self, interaction: discord.Interaction, button: Button):
        # Confirm deletion
        confirm_msg = await interaction.response.send_message(
            f"⚠️ Are you sure you want to delete webhook **{self.wh.name}**?\nReply with `yes` to confirm.",
            ephemeral=True
        )
        
        def check(m):
            return m.author == interaction.user and m.content.lower() == 'yes' and m.channel == interaction.channel
        
        try:
            await self.ctx.bot.wait_for('message', timeout=15.0, check=check)
        except asyncio.TimeoutError:
            await interaction.followup.send("❌ Deletion cancelled.", ephemeral=True)
            return
        
        try:
            await self.wh.delete()
            await interaction.followup.send(f"✅ Webhook **{self.wh.name}** deleted.", ephemeral=True)
            # Close the view
            for item in self.children:
                item.disabled = True
            await interaction.edit_original_response(view=self)
        except Exception as e:
            await interaction.followup.send(f"❌ Failed to delete: {e}", ephemeral=True)

    @discord.ui.button(label="◀ Back", style=discord.ButtonStyle.secondary, row=1)
    async def back_btn(self, interaction: discord.Interaction, button: Button):
        webhooks = await self.ctx.guild.webhooks()
        view = WebhookSelectView(self.ctx, webhooks, "manage")
        await interaction.response.edit_message(content="⚙️ Select a webhook to manage:", view=view)


class RenameWebhookModal(Modal, title="Rename Webhook"):
    """Modal for renaming a webhook"""
    
    name = TextInput(label="New Name", placeholder="Enter new webhook name", required=True, max_length=80)
    
    def __init__(self, webhook: discord.Webhook):
        super().__init__()
        self.wh = webhook
        self.name.default = webhook.name
    
    async def on_submit(self, interaction: discord.Interaction):
        try:
            old_name = self.wh.name
            await self.wh.edit(name=self.name.value)
            await interaction.response.send_message(f"✅ Webhook renamed from **{old_name}** to **{self.name.value}**.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"❌ Failed to rename: {e}", ephemeral=True)


class AvatarWebhookModal(Modal, title="Change Webhook Avatar"):
    """Modal for changing webhook avatar"""
    
    url = TextInput(label="Image URL", placeholder="https://example.com/avatar.png", required=True)
    
    def __init__(self, webhook: discord.Webhook):
        super().__init__()
        self.wh = webhook
    
    async def on_submit(self, interaction: discord.Interaction):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.url.value) as resp:
                    if resp.status == 200:
                        await self.wh.edit(avatar=await resp.read())
                        await interaction.response.send_message("✅ Webhook avatar updated!", ephemeral=True)
                    else:
                        await interaction.response.send_message("❌ Failed to download image. Status: {resp.status}", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"❌ Failed to update avatar: {e}", ephemeral=True)


class ChannelWebhookModal(Modal, title="Move Webhook to Channel"):
    """Modal for moving webhook to a different channel"""
    
    channel = TextInput(label="Channel", placeholder="#general or channel ID", required=True)
    
    def __init__(self, ctx: commands.Context, webhook: discord.Webhook):
        super().__init__()
        self.ctx = ctx
        self.wh = webhook
    
    async def on_submit(self, interaction: discord.Interaction):
        channel_input = self.channel.value.strip()
        
        # Parse channel
        if channel_input.startswith('<#') and channel_input.endswith('>'):
            channel_id = int(channel_input[2:-1])
            target = self.ctx.guild.get_channel(channel_id)
        elif channel_input.isdigit():
            target = self.ctx.guild.get_channel(int(channel_input))
        else:
            target = discord.utils.get(self.ctx.guild.text_channels, name=channel_input.lstrip('#'))
        
        if not target:
            return await interaction.response.send_message("❌ Invalid channel. Please mention a channel or provide a valid channel ID.", ephemeral=True)
        
        try:
            await self.wh.edit(channel=target)
            await interaction.response.send_message(f"✅ Webhook moved to {target.mention}", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"❌ Failed to move webhook: {e}", ephemeral=True)


# ========== EMBED CREATOR ==========

class EmbedCreatorModal(Modal, title="Create Custom Embed"):
    """Modal for creating and sending embeds via webhook"""
    
    title = TextInput(label="Title", placeholder="Embed title (optional)", required=False, max_length=256)
    description = TextInput(label="Description", style=discord.TextStyle.paragraph, placeholder="Embed description (optional)", required=False, max_length=4000)
    color = TextInput(label="Color (hex)", placeholder="#2d8a4e", required=False, default="#2d8a4e")
    image = TextInput(label="Image URL", placeholder="https://... (optional)", required=False)
    thumbnail = TextInput(label="Thumbnail URL", placeholder="https://... (optional)", required=False)
    footer = TextInput(label="Footer", placeholder="Footer text (optional)", required=False, max_length=2048)
    author = TextInput(label="Author Name", placeholder="Author (optional)", required=False, max_length=256)
    author_icon = TextInput(label="Author Icon URL", placeholder="https://... (optional)", required=False)

    def __init__(self, ctx: commands.Context, webhooks: List[discord.Webhook]):
        super().__init__()
        self.ctx = ctx
        self.webhooks = webhooks

    async def on_submit(self, interaction: discord.Interaction):
        try:
            # Parse color
            color_value = 0x2d8a4e
            if self.color.value:
                try:
                    color_value = int(self.color.value.lstrip('#'), 16)
                except ValueError:
                    pass
            
            embed = discord.Embed(
                title=self.title.value or None,
                description=self.description.value or None,
                color=color_value,
                timestamp=datetime.utcnow()
            )
            
            if self.image.value:
                embed.set_image(url=self.image.value)
            if self.thumbnail.value:
                embed.set_thumbnail(url=self.thumbnail.value)
            if self.footer.value:
                embed.set_footer(text=self.footer.value)
            if self.author.value:
                embed.set_author(name=self.author.value, icon_url=self.author_icon.value or None)
            
            # Show preview
            await interaction.response.send_message("📎 **Embed Preview:**", embed=embed, ephemeral=True)
            
            if len(self.webhooks) == 1:
                wh = self.webhooks[0]
                try:
                    await wh.send(embed=embed, username=wh.name, avatar_url=wh.avatar.url if wh.avatar else None)
                    await interaction.followup.send(f"✅ Embed sent via **{wh.name}**!", ephemeral=True)
                except Exception as e:
                    await interaction.followup.send(f"❌ Failed to send embed: {e}", ephemeral=True)
            else:
                view = View(timeout=60)
                view.add_item(EmbedSendSelect(self.ctx, embed, self.webhooks))
                await interaction.followup.send("📌 Send via which webhook?", view=view, ephemeral=True)
                
        except Exception as e:
            await interaction.response.send_message(f"❌ Failed to create embed: {e}", ephemeral=True)


class EmbedSendSelect(Select):
    """Dropdown for selecting webhook to send embed"""
    
    def __init__(self, ctx: commands.Context, embed: discord.Embed, webhooks: List[discord.Webhook]):
        self.ctx = ctx
        self.embed = embed
        self.webhooks = webhooks
        
        options = []
        for i, wh in enumerate(webhooks[:25]):
            options.append(discord.SelectOption(label=wh.name[:100], value=str(i)))
        
        super().__init__(placeholder="Select a webhook...", options=options)

    async def callback(self, interaction: discord.Interaction):
        wh = self.webhooks[int(self.values[0])]
        try:
            await wh.send(embed=self.embed, username=wh.name, avatar_url=wh.avatar.url if wh.avatar else None)
            await interaction.response.edit_message(content=f"✅ Embed sent via **{wh.name}**!", view=None)
        except Exception as e:
            await interaction.response.edit_message(content=f"❌ Failed to send embed: {e}", view=None)


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    await bot.add_cog(WebhookManager(bot))
    print("✅ WebhookManager cog loaded")