"""Webhooks: manage them, post as saved personas and edit what was posted."""
import json
import re
from typing import Optional

import discord
from discord.ext import commands

from config import Colors

PERSONA_HOOK = "Personas"
MAX_PERSONAS = 25


def can_use(member: discord.Member, channel) -> bool:
    return bool(channel) and channel.permissions_for(member).manage_webhooks


def pings_for(member: discord.Member, channel) -> discord.AllowedMentions:
    """Webhooks can ping anything, so only allow what the sender could ping themselves."""
    if channel.permissions_for(member).mention_everyone:
        return discord.AllowedMentions(everyone=True, roles=True, users=True)
    return discord.AllowedMentions(everyone=False, roles=False, users=True)


class WebhookManager(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def find(self, ctx, name: str) -> Optional[discord.Webhook]:
        """By ID or name, only in channels where you can manage webhooks."""
        try:
            hooks = await ctx.guild.webhooks()
        except discord.HTTPException:
            await ctx.send("❌ I can't read this server's webhooks.", ephemeral=True)
            return None
        hooks = [h for h in hooks if can_use(ctx.author, h.channel)]
        matches = [h for h in hooks if str(h.id) == name or (h.name or "").lower() == name.lower()]
        if len(matches) == 1:
            return matches[0]
        problem = "Several have that name, so use the ID from the list." if matches else "No webhook found."
        await ctx.send(f"❌ {problem}", ephemeral=True)
        return None

    async def run(self, ctx, action, done: str):
        try:
            await action
        except (discord.HTTPException, ValueError) as e:
            return await ctx.send(f"❌ Discord refused that: {getattr(e, 'text', 'no token for this webhook')}",
                                  ephemeral=True)
        await ctx.send(f"✅ {done}", ephemeral=True)

    # ========== WEBHOOKS ==========
    @commands.hybrid_group(name="webhook", aliases=["wh"], fallback="list", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_webhooks=True)
    @commands.bot_has_permissions(manage_webhooks=True)
    async def webhook(self, ctx):
        """List the webhooks."""
        hooks = [h for h in await ctx.guild.webhooks() if can_use(ctx.author, h.channel)]
        lines = [f"**{h.name}** in {h.channel.mention} · `{h.id}`" + (f" · by {h.user.mention}" if h.user else "")
                 for h in hooks]
        await ctx.send(embed=discord.Embed(title=f"🔗 Webhooks ({len(hooks)})", color=Colors.PRIMARY,
                                           description="\n".join(lines)[:4000] or "None."), ephemeral=True)

    @webhook.command(name="create")
    async def create(self, ctx, name: commands.Range[str, 1, 80], channel: discord.TextChannel = None):
        """Make a webhook."""
        channel = channel or ctx.channel
        if not can_use(ctx.author, channel):
            return await ctx.send("❌ You can't manage webhooks there.", ephemeral=True)
        await self.run(ctx, channel.create_webhook(name=name, reason=f"By {ctx.author}"),
                       f"Created in {channel.mention}.")

    @webhook.command(name="send")
    async def send(self, ctx, webhook: str, *, text: commands.Range[str, 1, 2000]):
        """Post through a webhook."""
        hook = await self.find(ctx, webhook)
        if hook:
            await self.run(ctx, hook.send(text, allowed_mentions=pings_for(ctx.author, hook.channel)), "Sent.")

    @webhook.command(name="embed")
    async def embed(self, ctx, webhook: str, *, text: str):
        """Post a boxed message: Title | text"""
        hook = await self.find(ctx, webhook)
        if not hook:
            return
        title, bar, body = text.partition("|")
        embed = discord.Embed(title=title.strip()[:256] if bar else None,
                              description=(body if bar else text).strip()[:4000], color=Colors.PRIMARY)
        image = ctx.message.attachments if not ctx.interaction else []
        if image:
            embed.set_image(url=image[0].url)
        await self.run(ctx, hook.send(embed=embed), "Sent.")

    @webhook.command(name="rename")
    async def rename(self, ctx, webhook: str, *, new_name: commands.Range[str, 1, 80]):
        """Rename a webhook."""
        hook = await self.find(ctx, webhook)
        if hook:
            await self.run(ctx, hook.edit(name=new_name), "Renamed.")

    @webhook.command(name="avatar")
    async def avatar(self, ctx, webhook: str, image: discord.Attachment):
        """Change a webhook's picture. Attach the image."""
        if not (image.content_type or "").startswith("image/") or image.size > 8_000_000:
            return await ctx.send("❌ Attach an image under 8 MB.", ephemeral=True)
        hook = await self.find(ctx, webhook)
        if hook:
            await self.run(ctx, hook.edit(avatar=await image.read()), "Picture changed.")

    @webhook.command(name="move")
    async def move(self, ctx, webhook: str, channel: discord.TextChannel):
        """Move a webhook to another channel."""
        if not can_use(ctx.author, channel):
            return await ctx.send("❌ You can't manage webhooks there.", ephemeral=True)
        hook = await self.find(ctx, webhook)
        if hook:
            await self.run(ctx, hook.edit(channel=channel), f"Moved to {channel.mention}.")

    @webhook.command(name="delete")
    async def delete(self, ctx, webhook: str, confirm: str = ""):
        """Delete a webhook. Add the word confirm."""
        hook = await self.find(ctx, webhook)
        if not hook:
            return
        if confirm.lower() != "confirm":
            return await ctx.send(f"⚠️ Run it again ending with `confirm` to delete **{hook.name}**.",
                                  ephemeral=True)
        await self.run(ctx, hook.delete(reason=f"By {ctx.author}"), "Deleted.")

    @webhook.command(name="edit")
    async def edit(self, ctx, message_link: str, *, text: commands.Range[str, 1, 2000]):
        """Fix a message a webhook already posted."""
        match = re.search(r"channels/(\d+)/(\d+)/(\d+)", message_link)
        channel = ctx.guild.get_channel(int(match[2])) if match and int(match[1]) == ctx.guild.id else None
        if not can_use(ctx.author, channel):
            return await ctx.send("❌ Paste the link of a message in a channel you manage.", ephemeral=True)
        try:
            message = await channel.fetch_message(int(match[3]))
            hook = next(h for h in await channel.webhooks() if h.id == message.webhook_id)
        except (discord.HTTPException, StopIteration):
            return await ctx.send("❌ That wasn't posted by a webhook here.", ephemeral=True)
        await self.run(ctx, hook.edit_message(message.id, content=text,
                                              allowed_mentions=pings_for(ctx.author, channel)), "Edited.")

    # ========== PERSONAS ==========
    async def personas(self, guild_id: int) -> dict:
        rows = await self.bot.db.fetchall(
            "SELECT name, json_data FROM webhook_presets WHERE guild_id = ? ORDER BY name", (guild_id,))
        return {r["name"].lower(): (r["name"], json.loads(r["json_data"]).get("avatar")) for r in rows}

    @webhook.group(name="persona", fallback="list", invoke_without_command=True)
    async def persona(self, ctx):
        """Saved names and pictures you can post as."""
        names = [name for name, _ in (await self.personas(ctx.guild.id)).values()]
        await ctx.send("🎭 " + (", ".join(names) or f"None yet. `{ctx.clean_prefix}wh persona add \"Name\"`"),
                       ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @persona.command(name="add")
    async def persona_add(self, ctx, name: commands.Range[str, 1, 80], avatar_url: str = None):
        """Save a persona (picture link optional)."""
        if avatar_url and not avatar_url.startswith("https://"):
            return await ctx.send("❌ The picture must be an https link.", ephemeral=True)
        saved = await self.personas(ctx.guild.id)
        if name.lower() not in saved and len(saved) >= MAX_PERSONAS:
            return await ctx.send(f"❌ {MAX_PERSONAS} personas is the limit.", ephemeral=True)
        await self.delete_persona(ctx.guild.id, name)
        await self.bot.db.execute(
            "INSERT INTO webhook_presets (guild_id, name, json_data) VALUES (?, ?, ?)",
            (ctx.guild.id, name, json.dumps({"avatar": avatar_url})))
        await ctx.send("✅ Saved.", ephemeral=True)

    async def delete_persona(self, guild_id: int, name: str) -> int:
        done = await self.bot.db.execute(
            "DELETE FROM webhook_presets WHERE guild_id = ? AND lower(name) = lower(?)", (guild_id, name))
        return done.rowcount

    @persona.command(name="remove")
    async def persona_remove(self, ctx, *, name: str):
        """Delete a persona."""
        found = await self.delete_persona(ctx.guild.id, name)
        await ctx.send("✅ Removed." if found else "❌ No persona with that name.", ephemeral=True)

    @webhook.command(name="say")
    async def say(self, ctx, persona: str, *, text: commands.Range[str, 1, 2000]):
        """Post here as a persona. Your own message is removed."""
        channel = ctx.channel
        if not can_use(ctx.author, channel) or not isinstance(channel, discord.TextChannel):
            return await ctx.send("❌ Use this in a text channel where you manage webhooks.", ephemeral=True)
        saved = (await self.personas(ctx.guild.id)).get(persona.lower())
        if not saved:
            return await ctx.send("❌ No persona with that name.", ephemeral=True)
        try:
            hooks = await channel.webhooks()
            hook = next((h for h in hooks if h.name == PERSONA_HOOK and h.user == ctx.guild.me), None)
            hook = hook or await channel.create_webhook(name=PERSONA_HOOK)
            await hook.send(text, username=saved[0], avatar_url=saved[1] or discord.utils.MISSING,
                            allowed_mentions=pings_for(ctx.author, channel))
        except discord.HTTPException as e:
            return await ctx.send(f"❌ Discord refused that: {e.text}", ephemeral=True)
        if ctx.interaction:
            return await ctx.send("✅ Sent.", ephemeral=True)
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass


async def setup(bot: commands.Bot):
    await bot.add_cog(WebhookManager(bot))
