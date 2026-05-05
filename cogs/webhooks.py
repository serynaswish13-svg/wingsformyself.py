import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from utils.checks import has_fake_permission
from config import Colors
from datetime import datetime
import json

class Webhooks(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="webhook", description="Manage webhooks")
    @commands.has_permissions(manage_webhooks=True)
    async def webhook(self, ctx: commands.Context):
        if ctx.invoked_subcommand is None:
            await ctx.send(embed=EmbedBuilder.error("Usage", "`,,webhook create/delete/list/send/edit/history`"), ephemeral=True)

    @webhook.command(name="create", description="Create a webhook")
    @commands.bot_has_permissions(manage_webhooks=True)
    async def webhook_create(self, ctx: commands.Context, name: str, channel: discord.TextChannel = None, avatar_url: str = None):
        target = channel or ctx.channel
        
        try:
            webhook = await target.create_webhook(name=name, avatar=None, reason=f"Created by {ctx.author}")
            
            if avatar_url:
                try:
                    import aiohttp
                    async with aiohttp.ClientSession() as session:
                        async with session.get(avatar_url) as resp:
                            if resp.status == 200:
                                avatar_bytes = await resp.read()
                                await webhook.edit(avatar=avatar_bytes)
                except:
                    pass
            
            embed = EmbedBuilder.success("Webhook Created",
                f"**Name:** {webhook.name}\n"
                f"**Channel:** {target.mention}\n"
                f"**URL:** ||{webhook.url}||\n\n"
                f"Use `,,webhook send {name} <message>` to send!"
            )
            await ctx.send(embed=embed, ephemeral=True)
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error("Failed", str(e)[:1000]), ephemeral=True)

    @webhook.command(name="delete", description="Delete a webhook")
    @commands.bot_has_permissions(manage_webhooks=True)
    async def webhook_delete(self, ctx: commands.Context, *, name_or_id: str):
        webhooks = await ctx.guild.webhooks()
        target = None
        
        for wh in webhooks:
            if wh.name.lower() == name_or_id.lower() or str(wh.id) == name_or_id:
                target = wh
                break
        
        if not target:
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No webhook named `{name_or_id}`."), ephemeral=True)
            return
        
        try:
            await target.delete(reason=f"Deleted by {ctx.author}")
            await ctx.send(embed=EmbedBuilder.success("Deleted", f"Webhook `{target.name}` deleted."), ephemeral=True)
        except:
            await ctx.send(embed=EmbedBuilder.error("Failed", "Couldn't delete webhook. Check permissions."), ephemeral=True)

    @webhook.command(name="list", description="List all webhooks")
    @commands.bot_has_permissions(manage_webhooks=True)
    async def webhook_list(self, ctx: commands.Context, channel: discord.TextChannel = None):
        webhooks = await ctx.guild.webhooks()
        
        if channel:
            webhooks = [wh for wh in webhooks if wh.channel_id == channel.id]
        
        if not webhooks:
            await ctx.send(embed=EmbedBuilder.info("No Webhooks", "No webhooks found."), ephemeral=True)
            return
        
        embed = discord.Embed(title="🔗 Webhooks", color=Colors.WEBHOOK)
        
        for wh in webhooks[:25]:
            channel_mention = f"<#{wh.channel_id}>"
            created_by = self.bot.get_user(wh.user.id) if wh.user else None
            creator_text = str(created_by) if created_by else f"<@{wh.user.id}>" if wh.user else "Unknown"
            
            embed.add_field(
                name=f"{wh.name} (`{wh.id}`)",
                value=f"**Channel:** {channel_mention}\n**Creator:** {creator_text}",
                inline=False
            )
        
        await ctx.send(embed=embed, ephemeral=True)

    @webhook.command(name="send", description="Send a message through a webhook")
    async def webhook_send(self, ctx: commands.Context, name: str, *, message: str):
        # Check fake perm
        has_perm = ctx.author.guild_permissions.manage_webhooks or await has_fake_permission(self.bot, ctx.author, ctx.guild, "admin_webhooks")
        if not has_perm:
            await ctx.send(embed=EmbedBuilder.error("No Permission", "You need Manage Webhooks or `admin_webhooks` fake perm."), ephemeral=True)
            return
        
        webhooks = await ctx.guild.webhooks()
        target = None
        
        for wh in webhooks:
            if wh.name.lower() == name.lower() or str(wh.id) == name:
                target = wh
                break
        
        if not target:
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No webhook named `{name}`."), ephemeral=True)
            return
        
        try:
            # Check if it's an embed JSON
            if message.strip().startswith("{") and message.strip().endswith("}"):
                try:
                    embed_dict = json.loads(message)
                    embed = discord.Embed.from_dict(embed_dict)
                    await target.send(embed=embed, username=target.name, avatar_url=target.avatar.url if target.avatar else None)
                except:
                    await target.send(content=message, username=target.name, avatar_url=target.avatar.url if target.avatar else None)
            else:
                await target.send(content=message, username=target.name, avatar_url=target.avatar.url if target.avatar else None)
            
            # Log it
            await self.bot.logging.log_webhook(ctx.guild, target, ctx.author, ctx.channel, message)
            
            await ctx.send(embed=EmbedBuilder.success("Sent", f"Message sent via `{target.name}`"), ephemeral=True)
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error("Failed", str(e)[:1000]), ephemeral=True)

    @webhook.command(name="edit", description="Edit a webhook name or avatar")
    async def webhook_edit(self, ctx: commands.Context, name: str, new_name: str = None, avatar_url: str = None):
        has_perm = ctx.author.guild_permissions.manage_webhooks or await has_fake_permission(self.bot, ctx.author, ctx.guild, "admin_webhooks")
        if not has_perm:
            await ctx.send(embed=EmbedBuilder.error("No Permission", "You need Manage Webhooks or `admin_webhooks` fake perm."), ephemeral=True)
            return
        
        webhooks = await ctx.guild.webhooks()
        target = None
        
        for wh in webhooks:
            if wh.name.lower() == name.lower() or str(wh.id) == name:
                target = wh
                break
        
        if not target:
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No webhook named `{name}`."), ephemeral=True)
            return
        
        try:
            kwargs = {}
            if new_name:
                kwargs["name"] = new_name
            if avatar_url:
                import aiohttp
                async with aiohttp.ClientSession() as session:
                    async with session.get(avatar_url) as resp:
                        if resp.status == 200:
                            kwargs["avatar"] = await resp.read()
            
            if kwargs:
                await target.edit(**kwargs, reason=f"Edited by {ctx.author}")
            
            await ctx.send(embed=EmbedBuilder.success("Edited", f"Webhook `{target.name}` updated."), ephemeral=True)
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error("Failed", str(e)[:1000]), ephemeral=True)

    @webhook.command(name="history", description="View webhook message history")
    @commands.has_permissions(manage_webhooks=True)
    async def webhook_history(self, ctx: commands.Context, name: str):
        webhooks = await ctx.guild.webhooks()
        target = None
        
        for wh in webhooks:
            if wh.name.lower() == name.lower() or str(wh.id) == name:
                target = wh
                break
        
        if not target:
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No webhook named `{name}`."), ephemeral=True)
            return
        
        db = Database()
        logs = await db.fetchall(
            "SELECT user_id, channel_id, message_content, timestamp FROM webhook_logs WHERE webhook_id = ? ORDER BY timestamp DESC LIMIT 10",
            (target.id,)
        )
        await db.close()
        
        if not logs:
            await ctx.send(embed=EmbedBuilder.info("No Logs", f"No logged messages for `{target.name}`."), ephemeral=True)
            return
        
        embed = discord.Embed(title=f"📋 Webhook History: {target.name}", color=Colors.WEBHOOK)
        
        for log in logs:
            user = ctx.guild.get_member(log[0])
            user_text = user.mention if user else f"<@{log[0]}>"
            channel_text = f"<#{log[1]}>"
            content = log[2][:200] + "..." if len(log[2]) > 200 else log[2]
            embed.add_field(
                name=f"By {user_text} in {channel_text}",
                value=f"```{content}```",
                inline=False
            )
        
        await ctx.send(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(Webhooks(bot))