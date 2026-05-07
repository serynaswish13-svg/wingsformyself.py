import discord
from discord.ext import commands
from discord.ui import Select, View, Button, Modal, TextInput
from systems.database import Database
from utils.embeds import EmbedBuilder
from utils.checks import has_fake_permission
from config import Colors
from datetime import datetime
import json, aiohttp

class WebhookMainView(View):
    def __init__(self, ctx):
        super().__init__(timeout=300)
        self.ctx = ctx

    @discord.ui.button(label="Create Webhook", style=discord.ButtonStyle.blurple)
    async def create_btn(self, interaction: discord.Interaction, button: Button):
        if interaction.user != self.ctx.author:
            return await interaction.response.send_message("Not your menu!", ephemeral=True)
        modal = WebhookCreateModal(self.ctx)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Send Message", style=discord.ButtonStyle.green)
    async def send_btn(self, interaction: discord.Interaction, button: Button):
        if interaction.user != self.ctx.author:
            return await interaction.response.send_message("Not your menu!", ephemeral=True)
        modal = WebhookSendModal(self.ctx)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Manage Webhooks", style=discord.ButtonStyle.gray)
    async def manage_btn(self, interaction: discord.Interaction, button: Button):
        if interaction.user != self.ctx.author:
            return await interaction.response.send_message("Not your menu!", ephemeral=True)
        view = WebhookManageView(self.ctx)
        await interaction.response.send_message("Select an action:", view=view, ephemeral=True)

class WebhookCreateModal(Modal, title="Create Webhook"):
    name = TextInput(label="Webhook Name", required=True)
    channel = TextInput(label="Channel ID or mention (optional)", required=False)
    avatar_url = TextInput(label="Avatar URL (optional)", required=False)

    async def on_submit(self, interaction: discord.Interaction):
        ctx = self.ctx
        target_channel = ctx.channel
        if self.channel.value:
            try:
                target_channel = await commands.TextChannelConverter().convert(ctx, self.channel.value)
            except:
                try:
                    target_channel = ctx.guild.get_channel(int(self.channel.value))
                except:
                    pass
        try:
            webhook = await target_channel.create_webhook(name=self.name.value, reason=f"Created by {ctx.author}")
            if self.avatar_url.value:
                async with aiohttp.ClientSession() as session:
                    async with session.get(self.avatar_url.value) as resp:
                        if resp.status == 200:
                            avatar_bytes = await resp.read()
                            await webhook.edit(avatar=avatar_bytes)
            await interaction.response.send_message(
                embed=EmbedBuilder.success("Webhook Created", f"Name: `{webhook.name}`\nURL: ||{webhook.url}||"),
                ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(embed=EmbedBuilder.error("Error", str(e)), ephemeral=True)

class WebhookSendModal(Modal, title="Send via Webhook"):
    webhook_name = TextInput(label="Webhook Name", required=True)
    content = TextInput(label="Message / Embed JSON / Components", style=discord.TextStyle.long, required=True)
    msg_type = TextInput(label="Type: 'text', 'embed', or 'json'", default="text", required=False)

    async def on_submit(self, interaction: discord.Interaction):
        ctx = self.ctx
        webhooks = await ctx.guild.webhooks()
        target = None
        for wh in webhooks:
            if wh.name.lower() == self.webhook_name.value.lower() or str(wh.id) == self.webhook_name.value:
                target = wh
                break
        if not target:
            return await interaction.response.send_message(
                embed=EmbedBuilder.error("Not found", f"No webhook named `{self.webhook_name.value}`"), ephemeral=True)
        try:
            if self.msg_type.value == "embed" or self.msg_type.value == "json":
                try:
                    data = json.loads(self.content.value)
                    embed = discord.Embed.from_dict(data)
                    await target.send(embed=embed)
                except:
                    await target.send(content=self.content.value)
            else:
                await target.send(content=self.content.value)
            await interaction.response.send_message(embed=EmbedBuilder.success("Sent!"), ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(embed=EmbedBuilder.error("Failed", str(e)), ephemeral=True)

class WebhookManageView(View):
    def __init__(self, ctx):
        super().__init__(timeout=180)
        self.ctx = ctx

    @discord.ui.button(label="List All", style=discord.ButtonStyle.blurple)
    async def list_btn(self, interaction: discord.Interaction, button: Button):
        webhooks = await self.ctx.guild.webhooks()
        if not webhooks:
            return await interaction.response.edit_message(content="No webhooks found.", view=None)
        embed = discord.Embed(title="🔗 Webhooks", color=Colors.WEBHOOK)
        for wh in webhooks:
            embed.add_field(name=wh.name, value=f"Channel: <#{wh.channel_id}>", inline=False)
        await interaction.response.edit_message(embed=embed, view=None)

    @discord.ui.button(label="Delete Webhook", style=discord.ButtonStyle.red)
    async def delete_btn(self, interaction: discord.Interaction, button: Button):
        modal = WebhookDeleteModal(self.ctx)
        await interaction.response.send_modal(modal)

class WebhookDeleteModal(Modal, title="Delete Webhook"):
    name = TextInput(label="Webhook Name or ID", required=True)

    async def on_submit(self, interaction: discord.Interaction):
        ctx = self.ctx
        webhooks = await ctx.guild.webhooks()
        target = None
        for wh in webhooks:
            if wh.name.lower() == self.name.value.lower() or str(wh.id) == self.name.value:
                target = wh
                break
        if not target:
            return await interaction.response.send_message(embed=EmbedBuilder.error("Not found"), ephemeral=True)
        try:
            await target.delete()
            await interaction.response.send_message(embed=EmbedBuilder.success("Deleted"), ephemeral=True)
        except:
            await interaction.response.send_message(embed=EmbedBuilder.error("Failed"), ephemeral=True)

class Webhooks(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="webhook", description="Open webhook management UI")
    @commands.has_permissions(manage_webhooks=True)
    async def webhook_ui(self, ctx):
        embed = discord.Embed(title="🔗 Webhook Manager", description="Choose an action:", color=Colors.WEBHOOK)
        view = WebhookMainView(ctx)
        await ctx.send(embed=embed, view=view, ephemeral=True)

    # Legacy commands also available:
    @commands.hybrid_command(name="whcreate", description="Create a webhook (quick)")
    @commands.has_permissions(manage_webhooks=True)
    @commands.bot_has_permissions(manage_webhooks=True)
    async def whcreate(self, ctx, name: str, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        try:
            webhook = await target.create_webhook(name=name, reason=f"Created by {ctx.author}")
            await ctx.send(embed=EmbedBuilder.success("Webhook Created", f"Name: {webhook.name}\nURL: ||{webhook.url}||"), ephemeral=True)
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error("Failed", str(e)), ephemeral=True)

    @commands.hybrid_command(name="whsend", description="Send a message via webhook")
    async def whsend(self, ctx, webhook_name: str, *, content: str):
        webhooks = await ctx.guild.webhooks()
        target = None
        for wh in webhooks:
            if wh.name.lower() == webhook_name.lower() or str(wh.id) == webhook_name:
                target = wh
                break
        if not target:
            return await ctx.send(embed=EmbedBuilder.error("Not found", f"No webhook named `{webhook_name}`"), ephemeral=True)
        try:
            # Support variables like {user}, {server}
            content = content.replace("{user}", ctx.author.mention).replace("{server}", ctx.guild.name)
            await target.send(content=content)
            await ctx.send(embed=EmbedBuilder.success("Sent!"), ephemeral=True)
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error("Failed", str(e)), ephemeral=True)

    @commands.hybrid_command(name="whdelete", description="Delete a webhook")
    @commands.has_permissions(manage_webhooks=True)
    async def whdelete(self, ctx, name_or_id: str):
        webhooks = await ctx.guild.webhooks()
        target = None
        for wh in webhooks:
            if wh.name.lower() == name_or_id.lower() or str(wh.id) == name_or_id:
                target = wh
                break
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
            return await ctx.send(embed=EmbedBuilder.info("No webhooks"), ephemeral=True)
        embed = discord.Embed(title="🔗 Webhooks", color=Colors.WEBHOOK)
        for wh in webhooks:
            embed.add_field(name=wh.name, value=f"Channel: <#{wh.channel_id}>", inline=False)
        await ctx.send(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(Webhooks(bot))