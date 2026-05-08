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

    @commands.hybrid_command(name="webhook")
    @commands.has_permissions(manage_webhooks=True)
    @commands.bot_has_permissions(manage_webhooks=True)
    async def webhook_panel(self, ctx):
        embed = discord.Embed(title="🍃 Webhook Manager", description="Select an action.", color=Colors.WEBHOOK)
        view = WebhookMainView(ctx)
        await ctx.send(embed=embed, view=view, ephemeral=True)

    @commands.hybrid_command(name="whcreate")
    @commands.has_permissions(manage_webhooks=True)
    async def whcreate(self, ctx, name: str, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        try:
            wh = await target.create_webhook(name=name, reason=f"Created by {ctx.author}")
            await ctx.send(f"Webhook `{wh.name}` created.", ephemeral=True)
        except Exception as e:
            await ctx.send(f"Failed: {e}", ephemeral=True)

    @commands.hybrid_command(name="whsend")
    @commands.has_permissions(manage_webhooks=True)
    async def whsend(self, ctx, webhook_name: str, *, content: str):
        webhooks = await ctx.guild.webhooks()
        wh = next((w for w in webhooks if w.name.lower() == webhook_name.lower() or str(w.id) == webhook_name), None)
        if not wh:
            return await ctx.send(f"Webhook `{webhook_name}` not found.", ephemeral=True)
        try:
            content = content.replace("{user}", ctx.author.mention).replace("{server}", ctx.guild.name)
            await wh.send(content=content, username=wh.name, avatar_url=wh.avatar.url if wh.avatar else None)
            await ctx.send("Sent.", ephemeral=True)
        except Exception as e:
            await ctx.send(f"Failed: {e}", ephemeral=True)

    @commands.hybrid_command(name="whdelete")
    @commands.has_permissions(manage_webhooks=True)
    async def whdelete(self, ctx, *, name_or_id: str):
        webhooks = await ctx.guild.webhooks()
        wh = next((w for w in webhooks if w.name.lower() == name_or_id.lower() or str(w.id) == name_or_id), None)
        if not wh:
            return await ctx.send("Webhook not found.", ephemeral=True)
        try:
            await wh.delete()
            await ctx.send("Deleted.", ephemeral=True)
        except Exception as e:
            await ctx.send(f"Failed: {e}", ephemeral=True)

    @commands.hybrid_command(name="whlist")
    async def whlist(self, ctx):
        webhooks = await ctx.guild.webhooks()
        if not webhooks:
            return await ctx.send("No webhooks.", ephemeral=True)
        embed = discord.Embed(title="🍃 Webhooks", color=Colors.WEBHOOK)
        for wh in webhooks:
            embed.add_field(name=wh.name, value=f"<#{wh.channel_id}>", inline=False)
        await ctx.send(embed=embed, ephemeral=True)

# ========== UI ==========

class WebhookMainView(View):
    def __init__(self, ctx):
        super().__init__(timeout=300)
        self.ctx = ctx

    async def interaction_check(self, interaction):
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("Not your menu.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Create", style=discord.ButtonStyle.green)
    async def create_btn(self, interaction, button):
        await interaction.response.send_modal(WebhookCreateModal(self.ctx))

    @discord.ui.button(label="Send", style=discord.ButtonStyle.blurple)
    async def send_btn(self, interaction, button):
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("No webhooks.", ephemeral=True)
        view = WebhookSelectView(self.ctx, webhooks)
        await interaction.response.send_message("Choose a webhook:", view=view, ephemeral=True)

    @discord.ui.button(label="Manage", style=discord.ButtonStyle.gray)
    async def manage_btn(self, interaction, button):
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("No webhooks.", ephemeral=True)
        view = WebhookManageView(self.ctx, webhooks)
        await interaction.response.send_message("Select a webhook:", view=view, ephemeral=True)

    @discord.ui.button(label="List", style=discord.ButtonStyle.blurple)
    async def list_btn(self, interaction, button):
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("No webhooks.", ephemeral=True)
        embed = discord.Embed(title="🍃 Webhooks", color=Colors.WEBHOOK)
        for wh in webhooks:
            embed.add_field(name=wh.name, value=f"<#{wh.channel_id}>", inline=False)
        await interaction.response.edit_message(embed=embed, view=None)

    @discord.ui.button(label="Embed Creator", style=discord.ButtonStyle.green)
    async def embed_btn(self, interaction, button):
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.send_message("No webhooks to send embed.", ephemeral=True)
        await interaction.response.send_modal(EmbedCreatorModal(self.ctx, webhooks))

class WebhookCreateModal(Modal, title="Create Webhook"):
    name = TextInput(label="Name", required=True)
    channel = TextInput(label="Channel (ID or #mention)", required=False)
    avatar = TextInput(label="Avatar URL", required=False)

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
                    target = self.ctx.guild.get_channel(int(self.channel.value.strip()))
                except:
                    return await interaction.response.send_message("Invalid channel.", ephemeral=True)
        try:
            wh = await target.create_webhook(name=self.name.value)
            if self.avatar.value:
                async with aiohttp.ClientSession() as s:
                    async with s.get(self.avatar.value) as r:
                        if r.status == 200:
                            await wh.edit(avatar=await r.read())
            await interaction.response.send_message(f"Webhook `{wh.name}` created.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"Error: {e}", ephemeral=True)

class WebhookSelectView(View):
    def __init__(self, ctx, webhooks):
        super().__init__(timeout=120)
        self.ctx = ctx
        self.add_item(WebhookSelect([discord.SelectOption(label=w.name, value=str(i)) for i, w in enumerate(webhooks)], webhooks, ctx))

class WebhookSelect(Select):
    def __init__(self, options, webhooks, ctx):
        super().__init__(placeholder="Pick a webhook...", options=options[:25])
        self.webhooks = webhooks
        self.ctx = ctx
    async def callback(self, interaction):
        wh = self.webhooks[int(self.values[0])]
        await interaction.response.send_modal(WebhookSendModal(self.ctx, wh))

class WebhookSendModal(Modal, title="Send"):
    content = TextInput(label="Message", style=discord.TextStyle.paragraph, required=True)
    def __init__(self, ctx, webhook):
        super().__init__()
        self.ctx = ctx
        self.wh = webhook
    async def on_submit(self, interaction):
        try:
            await self.wh.send(content=self.content.value, username=self.wh.name, avatar_url=self.wh.avatar.url if self.wh.avatar else None)
            await interaction.response.send_message("Sent.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"Error: {e}", ephemeral=True)

class WebhookManageView(View):
    def __init__(self, ctx, webhooks):
        super().__init__(timeout=120)
        self.ctx = ctx
        self.add_item(ManageSelect([discord.SelectOption(label=w.name, value=str(i)) for i, w in enumerate(webhooks)], webhooks, ctx))

class ManageSelect(Select):
    def __init__(self, options, webhooks, ctx):
        super().__init__(placeholder="Choose webhook...", options=options[:25])
        self.webhooks = webhooks
        self.ctx = ctx
    async def callback(self, interaction):
        wh = self.webhooks[int(self.values[0])]
        await interaction.response.edit_message(content=f"Managing `{wh.name}`", view=ManageActionView(self.ctx, wh))

class ManageActionView(View):
    def __init__(self, ctx, webhook):
        super().__init__(timeout=120)
        self.ctx = ctx
        self.wh = webhook
    @discord.ui.button(label="Delete", style=discord.ButtonStyle.red)
    async def delete(self, interaction, button):
        try:
            await self.wh.delete()
            await interaction.response.edit_message(content="Deleted.", view=None)
        except:
            await interaction.response.send_message("Failed.", ephemeral=True)
    @discord.ui.button(label="Rename", style=discord.ButtonStyle.blurple)
    async def rename(self, interaction, button):
        await interaction.response.send_modal(EditNameModal(self.wh))

class EditNameModal(Modal, title="Rename"):
    name = TextInput(label="New name", required=True)
    def __init__(self, wh): super().__init__(); self.wh = wh
    async def on_submit(self, interaction):
        try:
            await self.wh.edit(name=self.name.value)
            await interaction.response.send_message("Renamed.", ephemeral=True)
        except:
            await interaction.response.send_message("Failed.", ephemeral=True)

# ========== EMBED CREATOR (FIXED) ==========

class EmbedCreatorModal(Modal, title="Embed Creator"):
    title_input = TextInput(label="Title", required=False)
    description = TextInput(label="Description", style=discord.TextStyle.paragraph, required=False)
    color = TextInput(label="Color (hex)", required=False, default="#2d8a4e", placeholder="#2d8a4e")
    image = TextInput(label="Image URL", required=False)
    footer = TextInput(label="Footer text", required=False)

    def __init__(self, ctx, webhooks):
        super().__init__()
        self.ctx = ctx
        self.webhooks = webhooks

    async def on_submit(self, interaction):
        try:
            embed = discord.Embed(
                title=self.title_input.value or None,
                description=self.description.value or None,
                color=int(self.color.value.lstrip('#'), 16) if self.color.value else Colors.PRIMARY
            )
            if self.image.value:
                embed.set_image(url=self.image.value)
            if self.footer.value:
                embed.set_footer(text=self.footer.value)

            await interaction.response.send_message("Preview:", embed=embed, ephemeral=True)

            if len(self.webhooks) == 1:
                wh = self.webhooks[0]
                try:
                    await wh.send(embed=embed, username=wh.name, avatar_url=wh.avatar.url if wh.avatar else None)
                    await interaction.followup.send(f"Sent via `{wh.name}`.", ephemeral=True)
                except Exception as e:
                    await interaction.followup.send(f"Failed: {e}", ephemeral=True)
            else:
                view = View(timeout=60)
                view.add_item(EmbedSendSelect(self.ctx, embed, self.webhooks))
                await interaction.followup.send("Send via which webhook?", view=view, ephemeral=True)

        except Exception as e:
            await interaction.response.send_message(f"Error: {e}", ephemeral=True)

class EmbedSendSelect(Select):
    def __init__(self, ctx, embed, webhooks):
        options = [discord.SelectOption(label=w.name, value=str(i)) for i, w in enumerate(webhooks)]
        super().__init__(placeholder="Choose a webhook...", options=options[:25])
        self.ctx = ctx
        self.embed = embed
        self.webhooks = webhooks

    async def callback(self, interaction):
        wh = self.webhooks[int(self.values[0])]
        try:
            await wh.send(embed=self.embed, username=wh.name, avatar_url=wh.avatar.url if wh.avatar else None)
            await interaction.response.edit_message(content=f"Sent via `{wh.name}`.", view=None)
        except Exception as e:
            await interaction.response.edit_message(content=f"Failed: {e}", view=None)

async def setup(bot):
    await bot.add_cog(WebhookManager(bot))