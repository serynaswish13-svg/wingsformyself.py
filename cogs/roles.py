import discord
from discord.ext import commands
from systems.database import Database
from config import Colors

class Roles(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ========== HELPERS ==========
    async def _send(self, member, key, default, guild):
        db = Database()
        cfg = await db.fetch(f"SELECT {key}_channel, {key}_message FROM guild_config WHERE guild_id=?", (guild.id,))
        if not cfg or not cfg[f'{key}_channel']: await db.close(); return
        ch = guild.get_channel(cfg[f'{key}_channel'])
        if not ch: await db.close(); return
        msg = (cfg[f'{key}_message'] or default).replace("{user.mention}", member.mention).replace("{user.name}", member.name).replace("{server}", guild.name).replace("{membercount}", str(guild.member_count))
        sd = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (guild.id, f'{key}_selfdestruct'))
        delete = int(sd['value']) if sd and sd['value'].isdigit() else 0
        wh_name = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (guild.id, f'{key}_webhook_name'))
        wh_av = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (guild.id, f'{key}_webhook_avatar'))
        await db.close()
        if wh_name:
            wh = discord.utils.get(await ch.webhooks(), name=wh_name['value'])
            if not wh:
                try: wh = await ch.create_webhook(name=wh_name['value'])
                except: wh = None
            if wh:
                try: await wh.send(content=msg, avatar_url=wh_av['value'] if wh_av else None)
                except: pass
            return
        try:
            m = await ch.send(msg)
            if delete: await m.delete(delay=delete)
        except: pass

    # ========== WELCOME / LEAVE (shortcut wl) ==========
    @commands.hybrid_group(name="wl", aliases=["welcome"])
    @commands.has_permissions(manage_guild=True)
    async def wl(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("🍃 `,,wl channel|message|webhook|selfdestruct|test|disable` (welcome)", ephemeral=True)

    @wl.command(name="channel")
    async def wl_channel(self, ctx, ch: discord.TextChannel, type: str = "welcome"):
        db = Database(); await db.execute(f"INSERT OR REPLACE INTO guild_config (guild_id,{type}_channel) VALUES (?,?)", (ctx.guild.id, ch.id)); await db.close()
        await ctx.send(f"{type.title()} → {ch.mention}", ephemeral=True)

    @wl.command(name="message")
    async def wl_message(self, ctx, type: str = "welcome", *, text: str = ""):
        db = Database(); await db.execute(f"INSERT OR REPLACE INTO guild_config (guild_id,{type}_message) VALUES (?,?)", (ctx.guild.id, text)); await db.close()
        await ctx.send(f"{type.title()} message set.", ephemeral=True)

    @wl.command(name="webhook")
    async def wl_webhook(self, ctx, name: str, type: str = "welcome", avatar: str = None):
        db = Database()
        await db.execute(f"INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, f'{type}_webhook_name', name))
        if avatar: await db.execute(f"INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, f'{type}_webhook_avatar', avatar))
        await db.close()
        await ctx.send(f"{type.title()} webhook set.", ephemeral=True)

    @wl.command(name="selfdestruct")
    async def wl_selfdestruct(self, ctx, sec: int, type: str = "welcome"):
        db = Database(); await db.execute(f"INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id, f'{type}_selfdestruct', str(sec))); await db.close()
        await ctx.send(f"{type.title()} selfdestruct: {sec}s", ephemeral=True)

    @wl.command(name="test")
    async def wl_test(self, ctx, type: str = "welcome"):
        await self._send(ctx.author, type, f"Welcome {ctx.author.mention}!" if type=="welcome" else f"{ctx.author.name} left.", ctx.guild)

    @wl.command(name="disable")
    async def wl_disable(self, ctx, type: str = "welcome"):
        db = Database(); await db.execute(f"UPDATE guild_config SET {type}_channel=NULL, {type}_message=NULL WHERE guild_id=?", (ctx.guild.id,)); await db.close()
        await ctx.send(f"{type.title()} disabled.", ephemeral=True)

    # ========== LEAVE (alias) ==========
    @commands.hybrid_group(name="leave")
    @commands.has_permissions(manage_guild=True)
    async def leave(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("🍃 `,,leave channel|message|webhook|selfdestruct|test|disable`", ephemeral=True)

    @leave.command(name="channel")
    async def lv_channel(self, ctx, ch: discord.TextChannel): await self.wl_channel(ctx, ch, "goodbye")
    @leave.command(name="message")
    async def lv_message(self, ctx, *, text: str): await self.wl_message(ctx, "goodbye", text=text)
    @leave.command(name="webhook")
    async def lv_webhook(self, ctx, name: str, avatar: str=None): await self.wl_webhook(ctx, name, "goodbye", avatar)
    @leave.command(name="selfdestruct")
    async def lv_selfdestruct(self, ctx, sec: int): await self.wl_selfdestruct(ctx, sec, "goodbye")
    @leave.command(name="test")
    async def lv_test(self, ctx): await self.wl_test(ctx, "goodbye")
    @leave.command(name="disable")
    async def lv_disable(self, ctx): await self.wl_disable(ctx, "goodbye")

    # ========== LISTENERS ==========
    @commands.Cog.listener()
    async def on_member_join(self, member):
        if not member.bot: await self._send(member, "welcome", "🍃 Welcome {user.mention}!", member.guild)
        db = Database()
        for r in await db.fetchall("SELECT value FROM guild_settings WHERE guild_id=? AND setting='autorole'", (member.guild.id,)):
            role = member.guild.get_role(int(r['value']))
            if role:
                try: await member.add_roles(role)
                except: pass
        restore = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (member.guild.id,))
        if restore and restore['value']=='1':
            for p in await db.fetchall("SELECT role_id FROM role_persistence WHERE user_id=? AND guild_id=?", (member.id, member.guild.id)):
                role = member.guild.get_role(p['role_id'])
                if role and not role.managed:
                    try: await member.add_roles(role)
                    except: pass
        await db.close()

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        if not member.bot: await self._send(member, "goodbye", "{user.name} left.", member.guild)
        db = Database()
        restore = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (member.guild.id,))
        if restore and restore['value']=='1':
            await db.execute("DELETE FROM role_persistence WHERE user_id=? AND guild_id=?", (member.id, member.guild.id))
            for role in member.roles:
                if role.name!="@everyone" and not role.managed:
                    await db.execute("INSERT INTO role_persistence (user_id,guild_id,role_id) VALUES (?,?,?)", (member.id, member.guild.id, role.id))
        await db.close()

    # ========== AUTOROLE ==========
    @commands.hybrid_command(name="autorole")
    @commands.has_permissions(manage_roles=True)
    async def autorole(self, ctx, action: str, role: discord.Role=None):
        db = Database()
        if action=="add" and role:
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,'autorole',?)", (ctx.guild.id, str(role.id)))
            await db.close(); return await ctx.send(f"🍃 {role.mention} auto‑role added.", ephemeral=True)
        if action=="remove" and role:
            await db.execute("DELETE FROM guild_settings WHERE guild_id=? AND setting='autorole' AND value=?", (ctx.guild.id, str(role.id)))
            await db.close(); return await ctx.send("Auto‑role removed.", ephemeral=True)
        if action=="list":
            rows = await db.fetchall("SELECT value FROM guild_settings WHERE guild_id=? AND setting='autorole'", (ctx.guild.id,))
            await db.close()
            if not rows: return await ctx.send("No auto‑roles.", ephemeral=True)
            roles = [ctx.guild.get_role(int(r['value'])).mention for r in rows if ctx.guild.get_role(int(r['value']))]
            return await ctx.send("🍃 " + "\n".join(roles), ephemeral=True)
        await db.close()
        await ctx.send("`,,autorole add|remove|list`", ephemeral=True)

    # ========== ROLE MANAGEMENT (shortcut r) ==========
    @commands.hybrid_command(name="r", aliases=["role"])
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def r(self, ctx, action: str = None, target: str = None, *, value: str = None):
        """`,,r give @member @role` | `,,r take @member @role` | `,,r create/delete/rename/color/info`"""
        if not action:
            return await ctx.send("🍃 `,,r give|take|create|delete|rename|color|info|restore`", ephemeral=True)
        a = action.lower()

        if a in ("give","take"):
            if not target or not value: return await ctx.send(f"`,,r {a} @member @role`", ephemeral=True)
            try: member = await commands.MemberConverter().convert(ctx, target)
            except: return await ctx.send("Member not found.", ephemeral=True)
            try: role = await commands.RoleConverter().convert(ctx, value)
            except: return await ctx.send("Role not found.", ephemeral=True)
            if a=="give":
                if role in member.roles: return await ctx.send("Already has role.", ephemeral=True)
                await member.add_roles(role); return await ctx.send(f"🍃 Gave {role.mention} to {member.mention}.", ephemeral=True)
            else:
                if role not in member.roles: return await ctx.send("Doesn't have role.", ephemeral=True)
                await member.remove_roles(role); return await ctx.send(f"Removed {role.mention} from {member.mention}.", ephemeral=True)

        if a=="create":
            if not target: return await ctx.send("`,,r create <name> [color]`", ephemeral=True)
            role = await ctx.guild.create_role(name=target)
            if value:
                try: await role.edit(color=discord.Color(int(value.lstrip('#'),16)))
                except: pass
            return await ctx.send(f"🍃 Created {role.mention}.", ephemeral=True)

        if a=="delete":
            if not target: return await ctx.send("`,,r delete @role`", ephemeral=True)
            try: role = await commands.RoleConverter().convert(ctx, target)
            except: return await ctx.send("Role not found.", ephemeral=True)
            if role.is_default() or role.managed: return await ctx.send("Can't delete that role.", ephemeral=True)
            await role.delete(); return await ctx.send("Role deleted.", ephemeral=True)

        if a=="rename":
            if not target or not value: return await ctx.send("`,,r rename @role <new name>`", ephemeral=True)
            try: role = await commands.RoleConverter().convert(ctx, target)
            except: return await ctx.send("Role not found.", ephemeral=True)
            await role.edit(name=value); return await ctx.send("Renamed.", ephemeral=True)

        if a=="color":
            if not target or not value: return await ctx.send("`,,r color @role <hex>`", ephemeral=True)
            try: role = await commands.RoleConverter().convert(ctx, target)
            except: return await ctx.send("Role not found.", ephemeral=True)
            try: await role.edit(color=discord.Color(int(value.lstrip('#'),16))); return await ctx.send("Color updated.", ephemeral=True)
            except: return await ctx.send("Invalid hex.", ephemeral=True)

        if a=="info":
            if not target: return await ctx.send("`,,r info @role`", ephemeral=True)
            try: role = await commands.RoleConverter().convert(ctx, target)
            except: return await ctx.send("Role not found.", ephemeral=True)
            embed = discord.Embed(title=f"🍃 {role.name}", color=role.color)
            embed.add_field(name="ID", value=role.id); embed.add_field(name="Color", value=str(role.color))
            embed.add_field(name="Position", value=role.position); embed.add_field(name="Members", value=len(role.members))
            return await ctx.send(embed=embed, ephemeral=True)

        if a=="restore":
            if not target: return await ctx.send("`,,r restore toggle|save @member`", ephemeral=True)
            if target=="toggle":
                db = Database()
                cur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (ctx.guild.id,))
                if cur and cur['value']=='1':
                    await db.execute("DELETE FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (ctx.guild.id,))
                    await ctx.send("Restore off.", ephemeral=True)
                else:
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,'role_restore','1')", (ctx.guild.id,))
                    await ctx.send("🍃 Restore on.", ephemeral=True)
                await db.close(); return
            if target=="save":
                if not value: return await ctx.send("`,,r restore save @member`", ephemeral=True)
                try: member = await commands.MemberConverter().convert(ctx, value)
                except: return await ctx.send("Member not found.", ephemeral=True)
                db = Database()
                await db.execute("DELETE FROM role_persistence WHERE user_id=? AND guild_id=?", (member.id, ctx.guild.id))
                for r in member.roles:
                    if r.name!="@everyone" and not r.managed:
                        await db.execute("INSERT INTO role_persistence (user_id,guild_id,role_id) VALUES (?,?,?)", (member.id, ctx.guild.id, r.id))
                await db.close()
                return await ctx.send(f"🍃 Saved roles for {member.mention}.", ephemeral=True)

        return await ctx.send("`,,r give|take|create|delete|rename|color|info|restore`", ephemeral=True)

async def setup(bot):
    await bot.add_cog(Roles(bot))
    await bot.add_cog(Roles(bot))