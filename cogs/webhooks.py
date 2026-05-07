import discord
from discord.ext import commands
from discord.ui import Select, View, Button, Modal, TextInput
from systems.database import Database
from utils.embeds import EmbedBuilder
from utils.checks import has_fake_permission
from config import Colors
from datetime import datetime
import json
import aiohttp

class WebhookManager(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ========== UI Command ==========
    @commands.hybrid_command(name="webhook", description="Open the webhook management panel")
    @commands.has_permissions(manage_webhooks=True)
    @commands.bot_has_permissions(manage_webhooks=True)
    async def webhook_panel(self, ctx):
        """Interactive webhook manager."""
        embed = discord.Embed(
            title="🔗 Webhook Manager",
            description="Select an action below to manage your webhooks.",
            color=Colors.WEBHOOK
        )
        view = WebhookMainView(ctx)
        await ctx.send(embed=embed, view=view, ephemeral=True)

    # ========== Legacy Quick Commands ==========
    @commands.hybrid_command(name="whcreate", description="Quickly create a webhook")
    @commands.has_permissions(manage_webhooks=True)
    @commands.bot_has_permissions(manage_webhooks=True)
    async def whcreate(self, ctx, name: str, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        try:
            webhook = await target.create_webhook(name=name, reason=f"Created by {ctx.author}")
            await ctx.send(embed=EmbedBuilder.success("Webhook created", f"Name: `{webhook.name}`"), ephemeral=True)
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error("Failed", str(e)), ephemeral=True)

    @commands.hybrid_command(name="whsend", description="Send a message through a webhook")
    @commands.has_permissions(manage_webhooks=True)
    async def whsend(self, ctx, webhook_name: str, *, content: str):
        webhooks = await ctx.guild.webhooks()
        target = next((wh for wh in webhooks if wh.name.lower() == webhook_name.lower() or str(wh.id) == webhook_name), None)
        if not target:
            return await ctx.send(embed=EmbedBuilder.error("Not found", f"No webhook named `{webhook_name}`"), ephemeral=True)
        try:
            # variable substitution
            content = content.replace("{user}", ctx.author.mention).replace("{server}", ctx.guild.name)
            await target.send(content=content, username=target.name, avatar_url=target.avatar.url if target.avatar else None)
            await ctx.send(embed=EmbedBuilder.success("Message sent"), ephemeral=True)
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error("Failed", str(e)), ephemeral=True)

    @commands.hybrid_command(name="whdelete", description="Delete a webhook")
    @commands.has_permissions(manage_webhooks=True)
    @commands.bot_has_permissions(manage_webhooks=True)
    async def whdelete(self, ctx, *, name_or_id: str):
        webhooks = await ctx.guild.webhooks()
        target = next((wh for wh in webhooks if wh.name.lower() == name_or_id.lower() or str(wh.id) == name_or_id), None)
        if not target:
            return await ctx.send(embed=EmbedBuilder.error("Not found"), ephemeral=True)
        try:
            await target.delete()
            await ctx.send(embed=EmbedBuilder.success("Deleted"), ephemeral=True)
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error("Failed", str(e)), ephemeral=True)

    @commands.hybrid_command(name="whlist", description="List all webhooks")
    async def whlist(self, ctx):
        webhooks = await ctx.guild.webhooks()
        if not webhooks:
            return await ctx.send(embed=EmbedBuilder.info("No webhooks", "This server has no webhooks."), ephemeral=True)
        embed = discord.Embed(title="🔗 Server Webhooks", color=Colors.WEBHOOK)
        for wh in webhooks:
            embed.add_field(name=wh.name, value=f"Channel: <#{wh.channel_id}>", inline=False)
        await ctx.send(embed=embed, ephemeral=True)


# ========== UI Components ==========

class WebhookMainView(View):
    def __init__(self, ctx):
        super().__init__(timeout=300)
        self.ctx = ctx

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("This menu is not for you.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Create", style=discord.ButtonStyle.green, emoji="➕")
    async def create_btn(self, interaction: discord.Interaction, button: Button):
        modal = WebhookCreateModal(self.ctx)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Send Message", style=discord.ButtonStyle.blurple, emoji="✉️")
    async def send_btn(self, interaction: discord.Interaction, button: Button):
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("No webhooks to send to.", ephemeral=True)
        # Let user choose webhook via dropdown
        view = WebhookSelectView(self.ctx, webhooks)
        await interaction.response.send_message("Choose a webhook:", view=view, ephemeral=True)

    @discord.ui.button(label="Manage", style=discord.ButtonStyle.gray, emoji="⚙️")
    async def manage_btn(self, interaction: discord.Interaction, button: Button):
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("No webhooks to manage.", ephemeral=True)
        view = WebhookManageView(self.ctx, webhooks)
        await interaction.response.send_message("Select a webhook to manage:", view=view, ephemeral=True)

    @discord.ui.button(label="List All", style=discord.ButtonStyle.blurple, emoji="📋")
    async def list_btn(self, interaction: discord.Interaction, button: Button):
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("No webhooks.", ephemeral=True)
        embed = discord.Embed(title="🔗 All Webhooks", color=Colors.WEBHOOK)
        for wh in webhooks:
            embed.add_field(name=wh.name, value=f"Channel: <#{wh.channel_id}>", inline=False)
        await interaction.response.edit_message(embed=embed, view=None)


class WebhookCreateModal(Modal, title="Create a Webhook"):
    name = TextInput(label="Webhook Name", required=True)
    channel = TextInput(label="Channel (ID or #mention)", required=False, placeholder="Leave blank for current channel")
    avatar_url = TextInput(label="Avatar URL (optional)", required=False)

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx

    async def on_submit(self, interaction: discord.Interaction):
        target_channel = self.ctx.channel
        if self.channel.value:
            try:
                # try mention
                target_channel = await commands.TextChannelConverter().convert(self.ctx, self.channel.value)
            except:
                # try ID
                target_channel = self.ctx.guild.get_channel(int(self.channel.value.strip()))
                if target_channel is None:
                    return await interaction.response.send_message("Invalid channel.", ephemeral=True)
        try:
            webhook = await target_channel.create_webhook(name=self.name.value, reason=f"Created by {self.ctx.author}")
            if self.avatar_url.value:
                async with aiohttp.ClientSession() as session:
                    async with session.get(self.avatar_url.value) as resp:
                        if resp.status == 200:
                            avatar_bytes = await resp.read()
                            await webhook.edit(avatar=avatar_bytes)
            await interaction.response.send_message(
                embed=EmbedBuilder.success("Webhook created", f"Name: `{webhook.name}`"), ephemeral=True
            )
        except discord.Forbidden:
            await interaction.response.send_message(embed=EmbedBuilder.error("Missing permissions", "I need `Manage Webhooks` permission."), ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(embed=EmbedBuilder.error("Error", str(e)), ephemeral=True)


class WebhookSelectView(View):
    def __init__(self, ctx, webhooks):
        super().__init__(timeout=120)
        self.ctx = ctx
        self.selected_webhook = None
        options = [discord.SelectOption(label=wh.name, value=str(i)) for i, wh in enumerate(webhooks)]
        self.select = WebhookSelect(options, webhooks)
        self.add_item(self.select)

class WebhookSelect(Select):
    def __init__(self, options, webhooks):
        super().__init__(placeholder="Pick a webhook...", options=options[:25])
        self.webhooks = webhooks

    async def callback(self, interaction: discord.Interaction):
        idx = int(self.values[0])
        wh = self.webhooks[idx]
        modal = WebhookSendModal(self.view.ctx, wh)
        await interaction.response.send_modal(modal)


class WebhookSendModal(Modal, title="Send via Webhook"):
    content = TextInput(label="Message content", style=discord.TextStyle.paragraph, required=True)

    def __init__(self, ctx, webhook):
        super().__init__()
        self.ctx = ctx
        self.webhook = webhook

    async def on_submit(self, interaction: discord.Interaction):
        try:
            await self.webhook.send(
                content=self.content.value,
                username=self.webhook.name,
                avatar_url=self.webhook.avatar.url if self.webhook.avatar else None
            )
            await interaction.response.send_message(embed=EmbedBuilder.success("Message sent!"), ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(embed=EmbedBuilder.error("Failed", str(e)), ephemeral=True)


class WebhookManageView(View):
    def __init__(self, ctx, webhooks):
        super().__init__(timeout=120)
        self.ctx = ctx
        options = [discord.SelectOption(label=wh.name, value=str(i)) for i, wh in enumerate(webhooks)]
        select = ManageSelect(options, webhooks, ctx)
        self.add_item(select)

class ManageSelect(Select):
    def __init__(self, options, webhooks, ctx):
        super().__init__(placeholder="Choose webhook to manage...", options=options[:25])
        self.webhooks = webhooks
        self.ctx = ctx

    async def callback(self, interaction: discord.Interaction):
        idx = int(self.values[0])
        wh = self.webhooks[idx]
        view = ManageActionView(self.ctx, wh)
        await interaction.response.edit_message(content=f"Managing **{wh.name}**", view=view)

class ManageActionView(View):
    def __init__(self, ctx, webhook):
        super().__init__(timeout=120)
        self.ctx = ctx
        self.webhook = webhook

    @discord.ui.button(label="Delete", style=discord.ButtonStyle.red)
    async def delete(self, interaction: discord.Interaction, button: Button):
        try:
            await self.webhook.delete(reason=f"Deleted by {self.ctx.author}")
            await interaction.response.edit_message(content="Webhook deleted.", view=None)
        except:
            await interaction.response.send_message("Failed to delete.", ephemeral=True)

    @discord.ui.button(label="Edit Name", style=discord.ButtonStyle.blurple)
    async def edit_name(self, interaction: discord.Interaction, button: Button):
        modal = EditNameModal(self.webhook)
        await interaction.response.send_modal(modal)

class EditNameModal(Modal, title="Edit Webhook Name"):
    new_name = TextInput(label="New name", required=True)

    def __init__(self, webhook):
        super().__init__()
        self.webhook = webhook

    async def on_submit(self, interaction: discord.Interaction):
        try:
            await self.webhook.edit(name=self.new_name.value)
            await interaction.response.send_message(embed=EmbedBuilder.success("Name updated"), ephemeral=True)
        except:
            await interaction.response.send_message(embed=EmbedBuilder.error("Failed"), ephemeral=True)


async def setup(bot):
    await bot.add_cog(WebhookManager(bot))