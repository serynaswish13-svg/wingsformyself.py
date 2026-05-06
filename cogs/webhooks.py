import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from utils.checks import has_fake_permission
from config import Colors
from datetime import datetime
import json
import re

class Webhooks(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def parse_variables(self, text, ctx):
        """Replace variables in text with actual values."""
        variables = {
            "{user}": ctx.author.mention,
            "{user.name}": ctx.author.name,
            "{user.display_name}": ctx.author.display_name,
            "{user.id}": str(ctx.author.id),
            "{user.avatar}": str(ctx.author.display_avatar.url),
            "{server}": ctx.guild.name,
            "{server.id}": str(ctx.guild.id),
            "{server.members}": str(ctx.guild.member_count),
            "{channel}": ctx.channel.mention,
            "{channel.name}": ctx.channel.name,
            "{channel.id}": str(ctx.channel.id),
            "{time}": f"<t:{int(datetime.utcnow().timestamp())}:F>",
            "{time.short}": f"<t:{int(datetime.utcnow().timestamp())}:t>",
            "{time.relative}": f"<t:{int(datetime.utcnow().timestamp())}:R>",
            "{everyone}": "@everyone",
            "{here}": "@here",
        }
        
        for var, value in variables.items():
            text = text.replace(var, value)
        
        return text

    @commands.hybrid_group(name="webhook", description="Manage webhooks")
    @commands.has_permissions(manage_webhooks=True)
    async def webhook(self, ctx: commands.Context):
        if ctx.invoked_subcommand is None:
            embed = EmbedBuilder.info("Webhook Commands",
                "`,,webhook create <name> [channel] [avatar_url]`\n"
                "`,,webhook delete <name>`\n"
                "`,,webhook list [channel]`\n"
                "`,,webhook send <name> [message] [--embed] [--json]`\n"
                "`,,webhook edit <name> [new_name] [avatar_url]`\n"
                "`,,webhook history <name>`\n"
                "`,,webhook variables` — Show available variables")
            await ctx.send(embed=embed, ephemeral=True)

    @webhook.command(name="variables", description="Show available variables for webhook messages")
    async def webhook_variables(self, ctx: commands.Context):
        embed = discord.Embed(title="🔗 Webhook Variables", color=Colors.WEBHOOK,
            description="Use these in your webhook messages:")
        
        embed.add_field(name="User", value="`{user}` — Mentions you\n`{user.name}` — Your username\n`{user.display_name}` — Your display name\n`{user.id}` — Your ID\n`{user.avatar}` — Your avatar URL", inline=False)
        embed.add_field(name="Server", value="`{server}` — Server name\n`{server.id}` — Server ID\n`{server.members}` — Member count", inline=False)
        embed.add_field(name="Channel", value="`{channel}` — Mentions channel\n`{channel.name}` — Channel name\n`{channel.id}` — Channel ID", inline=False)
        embed.add_field(name="Time", value="`{time}` — Full date/time\n`{time.short}` — Short time\n`{time.relative}` — Relative time", inline=False)
        embed.add_field(name="Pings", value="`{everyone}` — @everyone\n`{here}` — @here", inline=False)
        
        await ctx.send(embed=embed, ephemeral=True)

    @webhook.command(name="create", description="Create a webhook")
    @commands.bot_has_permissions(manage_webhooks=True)
    async def webhook_create(self, ctx: commands.Context, name: str, channel: discord.TextChannel = None, *, avatar_url: str = None):
        target = channel or ctx.channel
        
        try:
            webhook = await target.create_webhook(name=name, reason=f"Created by {ctx.author}")
            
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
                f"**URL:** ||{webhook.url}||")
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
            await ctx.send(embed=EmbedBuilder.error("Failed", "Couldn't delete webhook."), ephemeral=True)

    @webhook.command(name="list", description="List all webhooks")
    @commands.bot_has_permissions(manage_webhooks=True)
    async def webhook_list(self, ctx: commands.Context, channel: discord.TextChannel = None):
        webhooks = await ctx.guild.webhooks()
        
        if channel:
            webhooks = [wh for wh in webhooks if wh.channel_id == channel.id]
        
        if not webhooks:
            await ctx.send(embed=EmbedBuilder.info("No Webhooks", "No webhooks found."), ephemeral=True)
            return
        
        embed = discord.Embed(title="🔗 Webhooks", color=Colors.WEBHOOK, timestamp=datetime.utcnow())
        
        for wh in webhooks[:25]:
            channel_mention = f"<#{wh.channel_id}>"
            creator = self.bot.get_user(wh.user.id) if wh.user else None
            creator_text = str(creator) if creator else "Unknown"
            
            embed.add_field(
                name=f"{wh.name} (`{wh.id}`)",
                value=f"**Channel:** {channel_mention}\n**Creator:** {creator_text}",
                inline=False
            )
        
        await ctx.send(embed=embed, ephemeral=True)

    @webhook.command(name="send", description="Send a message through a webhook (supports embeds & variables)")
    async def webhook_send(self, ctx: commands.Context, name: str, *, content: str = None):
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
        
        if not content:
            await ctx.send(embed=EmbedBuilder.error("No Content", "Provide a message, `--embed` for embed mode, or `--json` for raw JSON embed."), ephemeral=True)
            return
        
        try:
            avatar_url = target.avatar.url if target.avatar else None
            
            # Check for --json flag (raw embed JSON)
            if "--json" in content:
                content = content.replace("--json", "").strip()
                if content.startswith("{") and content.endswith("}"):
                    try:
                        embed_dict = json.loads(content)
                        embed = discord.Embed.from_dict(embed_dict)
                        await target.send(embed=embed, username=target.name, avatar_url=avatar_url)
                        await ctx.send(embed=EmbedBuilder.success("Sent", "Embed message sent!"), ephemeral=True)
                        await self.bot.logging.log_webhook(ctx.guild, target, ctx.author, ctx.channel, "[Embed JSON]")
                        return
                    except:
                        pass
            
            # Check for --embed flag
            if "--embed" in content:
                content = content.replace("--embed", "").strip()
                # Parse embed from natural format
                # Format: --embed title=Title|description=Description|color=FF0000|field=Name:Value|footer=Text
                embed_data = {"title": None, "description": None, "color": Colors.WEBHOOK, "fields": [], "footer": None, "image": None, "thumbnail": None}
                
                parts = content.split("|")
                for part in parts:
                    part = part.strip()
                    if part.startswith("title="):
                        embed_data["title"] = self.parse_variables(part[6:], ctx)
                    elif part.startswith("description="):
                        embed_data["description"] = self.parse_variables(part[12:], ctx)
                    elif part.startswith("color="):
                        try:
                            embed_data["color"] = int(part[6:], 16)
                        except:
                            pass
                    elif part.startswith("field="):
                        field_parts = part[6:].split(":", 1)
                        if len(field_parts) == 2:
                            embed_data["fields"].append({
                                "name": self.parse_variables(field_parts[0], ctx),
                                "value": self.parse_variables(field_parts[1], ctx)
                            })
                    elif part.startswith("footer="):
                        embed_data["footer"] = self.parse_variables(part[7:], ctx)
                    elif part.startswith("image="):
                        embed_data["image"] = part[6:].strip()
                    elif part.startswith("thumbnail="):
                        embed_data["thumbnail"] = part[10:].strip()
                
                embed = discord.Embed(
                    title=embed_data["title"],
                    description=embed_data["description"],
                    color=embed_data["color"]
                )
                
                for field in embed_data["fields"]:
                    embed.add_field(name=field["name"], value=field["value"], inline=False)
                
                if embed_data["footer"]:
                    embed.set_footer(text=embed_data["footer"])
                if embed_data["image"]:
                    embed.set_image(url=embed_data["image"])
                if embed_data["thumbnail"]:
                    embed.set_thumbnail(url=embed_data["thumbnail"])
                
                await target.send(embed=embed, username=target.name, avatar_url=avatar_url)
                await ctx.send(embed=EmbedBuilder.success("Sent", "Embed sent via webhook!"), ephemeral=True)
                await self.bot.logging.log_webhook(ctx.guild, target, ctx.author, ctx.channel, "[Embed]")
                return
            
            # Regular message with variables
            parsed_content = self.parse_variables(content, ctx)
            await target.send(content=parsed_content, username=target.name, avatar_url=avatar_url)
            
            await self.bot.logging.log_webhook(ctx.guild, target, ctx.author, ctx.channel, content)
            await ctx.send(embed=EmbedBuilder.success("Sent", f"Message sent via `{target.name}`"), ephemeral=True)
            
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error("Failed", str(e)[:1000]), ephemeral=True)

    @webhook.command(name="edit", description="Edit a webhook name or avatar")
    async def webhook_edit(self, ctx: commands.Context, name: str, new_name: str = None, *, avatar_url: str = None):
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
        
        embed = discord.Embed(title=f"📋 Webhook History: {target.name}", color=Colors.WEBHOOK, timestamp=datetime.utcnow())
        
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