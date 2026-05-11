import discord
from discord.ext import commands
from discord.ui import Select, View, Button, Modal, TextInput
from systems.database import Database
from config import Colors
from datetime import datetime
import json, aiohttp

class WebhookManager(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="webhook", aliases=["wh"])
    @commands.has_permissions(manage_webhooks=True)
    @commands.bot_has_permissions(manage_webhooks=True)
    async def webhook_panel(self, ctx):
        """Open webhook management panel"""
        embed = discord.Embed(
            title="🍃 Webhook Manager",
            description="```\nSelect an action from the buttons below.\n```",
            color=0x9c27b0
        )
        view = WebhookMainView(ctx)
        await ctx.send(embed=embed, view=view, ephemeral=True)

    @commands.hybrid_command(name="whcreate", aliases=["webhookcreate"])
    @commands.has_permissions(manage_webhooks=True)
    async def whcreate(self, ctx, name: str, channel: discord.TextChannel = None):
        """Create a webhook - ,,whcreate name #channel"""
        target = channel or ctx.channel
        try:
            wh = await target.create_webhook(name=name, reason=f"Created by {ctx.author}")
            await ctx.send(f"Webhook `{wh.name}` created in {target.mention}", ephemeral=True)
        except Exception as e:
            await ctx.send(f"```\nError: {e}\n```", ephemeral=True)

    @commands.hybrid_command(name="whsend", aliases=["webhooksend"])
    @commands.has_permissions(manage_webhooks=True)
    async def whsend(self, ctx, webhook_name: str, *, content: str):
        """Send a message via webhook - ,,whsend name Hello"""
        webhooks = await ctx.guild.webhooks()
        wh = next((w for w in webhooks if w.name.lower() == webhook_name.lower() or str(w.id) == webhook_name), None)
        if not wh:
            return await ctx.send(f"```\nWebhook '{webhook_name}' not found.\n```", ephemeral=True)
        try:
            content = content.replace("{user}", ctx.author.mention)
            content = content.replace("{server}", ctx.guild.name)
            content = content.replace("{time}", datetime.utcnow().strftime("%H:%M"))
            await wh.send(content=content, username=wh.name, avatar_url=wh.avatar.url if wh.avatar else None)
            await ctx.send("✅ Message sent.", ephemeral=True)
        except Exception as e:
            await ctx.send(f"```\nError: {e}\n```", ephemeral=True)

    @commands.hybrid_command(name="whdelete", aliases=["webhookdelete"])
    @commands.has_permissions(manage_webhooks=True)
    async def whdelete(self, ctx, *, name_or_id: str):
        """Delete a webhook - ,,whdelete name or ,,whdelete 123456789"""
        webhooks = await ctx.guild.webhooks()
        wh = next((w for w in webhooks if w.name.lower() == name_or_id.lower() or str(w.id) == name_or_id), None)
        if not wh:
            return await ctx.send("```\nWebhook not found.\n```", ephemeral=True)
        try:
            await wh.delete()
            await ctx.send("Webhook deleted.", ephemeral=True)
        except Exception as e:
            await ctx.send(f"```\nError: {e}\n```", ephemeral=True)

    @commands.hybrid_command(name="whlist", aliases=["webhooklist", "whs"])
    async def whlist(self, ctx):
        """List all webhooks in the server"""
        webhooks = await ctx.guild.webhooks()
        if not webhooks:
            return await ctx.send("```\nNo webhooks found.\n```", ephemeral=True)
        
        embed = discord.Embed(
            title="🍃 Webhooks",
            description=f"```\nTotal: {len(webhooks)}\n```",
            color=0x9c27b0
        )
        for wh in webhooks:
            embed.add_field(
                name=wh.name,
                value=f"Channel: <#{wh.channel_id}>\nID: `{wh.id}`",
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="whinfo", aliases=["webhookinfo"])
    @commands.has_permissions(manage_webhooks=True)
    async def whinfo(self, ctx, *, name_or_id: str):
        """Get info about a webhook"""
        webhooks = await ctx.guild.webhooks()
        wh = next((w for w in webhooks if w.name.lower() == name_or_id.lower() or str(w.id) == name_or_id), None)
        if not wh:
            return await ctx.send("```\nWebhook not found.\n```", ephemeral=True)
        
        embed = discord.Embed(title=f"🍃 {wh.name}", color=0x9c27b0)
        embed.add_field(name="ID", value=f"```\n{wh.id}\n```", inline=True)
        embed.add_field(name="Channel", value=f"```\n<#{wh.channel_id}>\n```", inline=True)
        embed.add_field(name="Created", value=f"```\n{wh.created_at.strftime('%b %d, %Y')}\n```", inline=True)
        if wh.user:
            embed.add_field(name="Created By", value=f"```\n{wh.user}\n```", inline=True)
        await ctx.send(embed=embed, ephemeral=True)


# ========== UI VIEWS ==========

class WebhookMainView(View):
    def __init__(self, ctx):
        super().__init__(timeout=300)
        self.ctx = ctx

    async def interaction_check(self, interaction):
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("Not your menu.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Create", style=discord.ButtonStyle.success, row=0)
    async def create_btn(self, interaction, button):
        """Create a new webhook"""
        await interaction.response.send_modal(WebhookCreateModal(self.ctx))

    @discord.ui.button(label="Send", style=discord.ButtonStyle.primary, row=0)
    async def send_btn(self, interaction, button):
        """Send a message via webhook"""
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("```\nNo webhooks available.\n```", ephemeral=True)
        view = WebhookSelectView(self.ctx, webhooks, "send")
        await interaction.response.send_message("Select a webhook:", view=view, ephemeral=True)

    @discord.ui.button(label="Manage", style=discord.ButtonStyle.secondary, row=0)
    async def manage_btn(self, interaction, button):
        """Manage webhooks (rename/delete)"""
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("```\nNo webhooks available.\n```", ephemeral=True)
        view = WebhookManageView(self.ctx, webhooks)
        await interaction.response.send_message("Select a webhook:", view=view, ephemeral=True)

    @discord.ui.button(label="List", style=discord.ButtonStyle.secondary, row=1)
    async def list_btn(self, interaction, button):
        """List all webhooks"""
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("```\nNo webhooks.\n```", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Webhooks", color=0x9c27b0)
        for wh in webhooks:
            embed.add_field(name=wh.name, value=f"<#{wh.channel_id}>", inline=False)
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Embed", style=discord.ButtonStyle.success, row=1)
    async def embed_btn(self, interaction, button):
        """Create and send an embed via webhook"""
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("```\nNo webhooks available to send embed.\n```", ephemeral=True)
        await interaction.response.send_modal(EmbedCreatorModal(self.ctx, webhooks))

    @discord.ui.button(label="Close", style=discord.ButtonStyle.danger, row=1)
    async def close_btn(self, interaction, button):
        """Close the panel"""
        await interaction.message.delete()
        await interaction.response.send_message("Panel closed.", ephemeral=True, delete_after=3)


class WebhookCreateModal(Modal, title="Create Webhook"):
    name = TextInput(label="Name", placeholder="My Webhook", required=True, max_length=80)
    channel = TextInput(label="Channel (ID or #mention)", placeholder="#general or 123456789", required=False)
    avatar = TextInput(label="Avatar URL", placeholder="https://...", required=False)

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx

    async def on_submit(self, interaction):
        target = self.ctx.channel
        
        if self.channel.value:
            try:
                target = await commands.TextChannelConverter().convert(self.ctx, self.channel.value)
            except:
                try:
                    channel_id = int(self.channel.value.strip())
                    target = self.ctx.guild.get_channel(channel_id)
                    if not target:
                        raise ValueError
                except:
                    return await interaction.response.send_message("```\nInvalid channel.\n```", ephemeral=True)
        
        try:
            wh = await target.create_webhook(name=self.name.value, reason=f"Created by {self.ctx.author}")
            
            if self.avatar.value:
                async with aiohttp.ClientSession() as session:
                    async with session.get(self.avatar.value) as resp:
                        if resp.status == 200:
                            await wh.edit(avatar=await resp.read())
            
            await interaction.response.send_message(f"Webhook `{wh.name}` created in {target.mention}", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"```\nError: {e}\n```", ephemeral=True)


class WebhookSelectView(View):
    def __init__(self, ctx, webhooks, action):
        super().__init__(timeout=120)
        self.ctx = ctx
        self.add_item(WebhookSelect(webhooks, ctx, action))


class WebhookSelect(Select):
    def __init__(self, webhooks, ctx, action):
        self.webhooks = webhooks
        self.ctx = ctx
        self.action = action
        options = [discord.SelectOption(label=w.name[:100], value=str(i)) for i, w in enumerate(webhooks[:25])]
        super().__init__(placeholder="Select a webhook...", options=options)
    
    async def callback(self, interaction):
        wh = self.webhooks[int(self.values[0])]
        
        if self.action == "send":
            await interaction.response.send_modal(WebhookSendModal(self.ctx, wh))
        elif self.action == "manage":
            await interaction.response.edit_message(
                content=f"```\nManaging: {wh.name}\n```",
                view=ManageActionView(self.ctx, wh)
            )


class WebhookSendModal(Modal, title="Send Message"):
    content = TextInput(label="Message", style=discord.TextStyle.paragraph, placeholder="Hello, world!", required=True, max_length=2000)
    
    def __init__(self, ctx, webhook):
        super().__init__()
        self.ctx = ctx
        self.wh = webhook
    
    async def on_submit(self, interaction):
        try:
            content = self.content.value
            content = content.replace("{user}", self.ctx.author.mention)
            content = content.replace("{server}", self.ctx.guild.name)
            
            await self.wh.send(
                content=content,
                username=self.wh.name,
                avatar_url=self.wh.avatar.url if self.wh.avatar else None
            )
            await interaction.response.send_message("✅ Message sent.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"```\nError: {e}\n```", ephemeral=True)


class WebhookManageView(View):
    def __init__(self, ctx, webhooks):
        super().__init__(timeout=120)
        self.ctx = ctx
        self.add_item(ManageSelect(webhooks, ctx))


class ManageSelect(Select):
    def __init__(self, webhooks, ctx):
        self.webhooks = webhooks
        self.ctx = ctx
        options = [discord.SelectOption(label=w.name[:100], value=str(i)) for i, w in enumerate(webhooks[:25])]
        super().__init__(placeholder="Select a webhook...", options=options)
    
    async def callback(self, interaction):
        wh = self.webhooks[int(self.values[0])]
        await interaction.response.edit_message(
            content=f"```\nManaging: {wh.name}\n```",
            view=ManageActionView(self.ctx, wh)
        )


class ManageActionView(View):
    def __init__(self, ctx, webhook):
        super().__init__(timeout=120)
        self.ctx = ctx
        self.wh = webhook
    
    @discord.ui.button(label="Rename", style=discord.ButtonStyle.primary, row=0)
    async def rename_btn(self, interaction, button):
        """Rename the webhook"""
        await interaction.response.send_modal(EditNameModal(self.wh))
    
    @discord.ui.button(label="Change Avatar", style=discord.ButtonStyle.primary, row=0)
    async def avatar_btn(self, interaction, button):
        """Change webhook avatar"""
        await interaction.response.send_modal(EditAvatarModal(self.wh))
    
    @discord.ui.button(label="Change Channel", style=discord.ButtonStyle.primary, row=0)
    async def channel_btn(self, interaction, button):
        """Change webhook channel"""
        await interaction.response.send_modal(EditChannelModal(self.ctx, self.wh))
    
    @discord.ui.button(label="Delete", style=discord.ButtonStyle.danger, row=1)
    async def delete_btn(self, interaction, button):
        """Delete the webhook"""
        try:
            await self.wh.delete()
            await interaction.response.edit_message(content="✅ Webhook deleted.", view=None)
        except Exception as e:
            await interaction.response.send_message(f"```\nError: {e}\n```", ephemeral=True)
    
    @discord.ui.button(label="Back", style=discord.ButtonStyle.secondary, row=1)
    async def back_btn(self, interaction, button):
        """Go back to webhook selection"""
        webhooks = await self.ctx.guild.webhooks()
        view = WebhookManageView(self.ctx, webhooks)
        await interaction.response.edit_message(content="Select a webhook:", view=view)


class EditNameModal(Modal, title="Rename Webhook"):
    name = TextInput(label="New name", placeholder="My Webhook", required=True, max_length=80)
    
    def __init__(self, webhook):
        super().__init__()
        self.wh = webhook
        self.name.default = webhook.name
    
    async def on_submit(self, interaction):
        try:
            await self.wh.edit(name=self.name.value)
            await interaction.response.send_message(f"✅ Renamed to `{self.name.value}`", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"```\nError: {e}\n```", ephemeral=True)


class EditAvatarModal(Modal, title="Change Avatar"):
    url = TextInput(label="Image URL", placeholder="https://...", required=True)
    
    def __init__(self, webhook):
        super().__init__()
        self.wh = webhook
    
    async def on_submit(self, interaction):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.url.value) as resp:
                    if resp.status == 200:
                        await self.wh.edit(avatar=await resp.read())
                        await interaction.response.send_message("✅ Avatar updated.", ephemeral=True)
                    else:
                        await interaction.response.send_message("```\nFailed to download image.\n```", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"```\nError: {e}\n```", ephemeral=True)


class EditChannelModal(Modal, title="Change Channel"):
    channel = TextInput(label="Channel (ID or #mention)", placeholder="#general or 123456789", required=True)
    
    def __init__(self, ctx, webhook):
        super().__init__()
        self.ctx = ctx
        self.wh = webhook
    
    async def on_submit(self, interaction):
        try:
            target = await commands.TextChannelConverter().convert(self.ctx, self.channel.value)
        except:
            try:
                channel_id = int(self.channel.value.strip())
                target = self.ctx.guild.get_channel(channel_id)
                if not target:
                    raise ValueError
            except:
                return await interaction.response.send_message("```\nInvalid channel.\n```", ephemeral=True)
        
        try:
            await self.wh.edit(channel=target)
            await interaction.response.send_message(f"✅ Webhook moved to {target.mention}", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"```\nError: {e}\n```", ephemeral=True)


# ========== EMBED CREATOR ==========

class EmbedCreatorModal(Modal, title="Create Embed"):
    title_input = TextInput(label="Title", placeholder="Embed Title", required=False, max_length=256)
    description = TextInput(label="Description", style=discord.TextStyle.paragraph, placeholder="Embed description...", required=False, max_length=4000)
    color = TextInput(label="Color (hex)", placeholder="#2d8a4e", required=False, default="#2d8a4e")
    image = TextInput(label="Image URL", placeholder="https://...", required=False)
    thumbnail = TextInput(label="Thumbnail URL", placeholder="https://...", required=False)
    footer = TextInput(label="Footer text", placeholder="Footer", required=False, max_length=2048)
    author = TextInput(label="Author name", placeholder="Author", required=False, max_length=256)
    author_icon = TextInput(label="Author Icon URL", placeholder="https://...", required=False)

    def __init__(self, ctx, webhooks):
        super().__init__()
        self.ctx = ctx
        self.webhooks = webhooks

    async def on_submit(self, interaction):
        try:
            embed = discord.Embed(
                title=self.title_input.value or None,
                description=self.description.value or None,
                color=int(self.color.value.lstrip('#'), 16) if self.color.value else 0x2d8a4e,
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

            await interaction.response.send_message("Preview:", embed=embed, ephemeral=True)

            if len(self.webhooks) == 1:
                wh = self.webhooks[0]
                try:
                    await wh.send(embed=embed, username=wh.name, avatar_url=wh.avatar.url if wh.avatar else None)
                    await interaction.followup.send(f"✅ Embed sent via `{wh.name}`.", ephemeral=True)
                except Exception as e:
                    await interaction.followup.send(f"```\nError: {e}\n```", ephemeral=True)
            else:
                view = View(timeout=60)
                view.add_item(EmbedSendSelect(self.ctx, embed, self.webhooks))
                await interaction.followup.send("Send via which webhook?", view=view, ephemeral=True)

        except Exception as e:
            await interaction.response.send_message(f"```\nError: {e}\n```", ephemeral=True)


class EmbedSendSelect(Select):
    def __init__(self, ctx, embed, webhooks):
        self.ctx = ctx
        self.embed = embed
        self.webhooks = webhooks
        options = [discord.SelectOption(label=w.name[:100], value=str(i)) for i, w in enumerate(webhooks[:25])]
        super().__init__(placeholder="Select a webhook...", options=options)

    async def callback(self, interaction):
        wh = self.webhooks[int(self.values[0])]
        try:
            await wh.send(embed=self.embed, username=wh.name, avatar_url=wh.avatar.url if wh.avatar else None)
            await interaction.response.edit_message(content=f"✅ Embed sent via `{wh.name}`.", view=None)
        except Exception as e:
            await interaction.response.edit_message(content=f"```\nError: {e}\n```", view=None)


async def setup(bot):
    await bot.add_cog(WebhookManager(bot))