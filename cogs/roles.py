import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from config import Colors

class Roles(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="role")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def role(self, ctx):
        if ctx.invoked_subcommand is None:
            embed = EmbedBuilder.info("Role Commands",
                "`,,role create <name> [hexcolor]`\n"
                "`,,role delete <role>`\n"
                "`,,role color <role> <hex>`\n"
                "`,,role rename <role> <new_name>`\n"
                "`,,role info <role>`\n"
                "`,,role restore toggle` – auto-restore roles on rejoin\n"
                "`,,role restore save @user` – manually save user's roles")
            await ctx.send(embed=embed)

    @role.command(name="create")
    async def role_create(self, ctx, name: str, color: str = None):
        role = await ctx.guild.create_role(name=name, reason=f"Created by {ctx.author}")
        if color:
            try:
                if color.startswith('#'): color = color[1:]
                rgb = int(color, 16)
                await role.edit(color=discord.Color(rgb))
            except:
                pass
        await ctx.send(embed=EmbedBuilder.success("Role Created", f"{role.mention}"))

    @role.command(name="delete")
    async def role_delete(self, ctx, role: discord.Role):
        if role.is_default() or role.managed:
            return await ctx.send(embed=EmbedBuilder.error("Cannot delete", "Default or managed role."), ephemeral=True)
        await role.delete(reason=f"Deleted by {ctx.author}")
        await ctx.send(embed=EmbedBuilder.success("Role Deleted"))

    @role.command(name="color")
    async def role_color(self, ctx, role: discord.Role, hex_color: str):
        hex_color = hex_color.lstrip('#')
        try:
            rgb = int(hex_color, 16)
            await role.edit(color=discord.Color(rgb))
            await ctx.send(embed=EmbedBuilder.success("Color updated", f"{role.mention}"))
        except:
            await ctx.send(embed=EmbedBuilder.error("Invalid hex color"), ephemeral=True)

    @role.command(name="rename")
    async def role_rename(self, ctx, role: discord.Role, *, new_name: str):
        await role.edit(name=new_name)
        await ctx.send(embed=EmbedBuilder.success("Renamed", f"Now `{new_name}`"))

    @role.command(name="info")
    async def role_info(self, ctx, role: discord.Role):
        embed = discord.Embed(title=f"Role: {role.name}", color=role.color)
        embed.add_field(name="ID", value=role.id)
        embed.add_field(name="Color", value=str(role.color))
        embed.add_field(name="Position", value=str(role.position))
        embed.add_field(name="Mentionable", value="Yes" if role.mentionable else "No")
        embed.add_field(name="Members", value=str(len(role.members)))
        await ctx.send(embed=embed, ephemeral=True)

    @role.group(name="restore")
    async def role_restore(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send(embed=EmbedBuilder.info("Role Restore", "`,,role restore toggle` or `save @user`"))

    @role_restore.command(name="toggle")
    @commands.has_permissions(administrator=True)
    async def restore_toggle(self, ctx):
        db = Database()
        config = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (ctx.guild.id,))
        if config and config['value'] == '1':
            await db.execute("DELETE FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (ctx.guild.id,))
            await ctx.send(embed=EmbedBuilder.success("Role restore disabled"))
        else:
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?,?,?)",
                             (ctx.guild.id, "role_restore", "1"))
            await ctx.send(embed=EmbedBuilder.success("Role restore enabled – roles will be saved and restored on rejoin"))
        await db.close()

    @role_restore.command(name="save")
    @commands.has_permissions(manage_roles=True)
    async def restore_save(self, ctx, user: discord.Member):
        db = Database()
        await db.execute("DELETE FROM role_persistence WHERE user_id=? AND guild_id=?", (user.id, ctx.guild.id))
        for role in user.roles:
            if role.name != "@everyone" and not role.managed:
                await db.execute("INSERT INTO role_persistence (user_id, guild_id, role_id) VALUES (?,?,?)",
                                 (user.id, ctx.guild.id, role.id))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Roles saved", f"Roles for {user.mention} stored."))

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        # Auto‑save roles if restore is enabled
        db = Database()
        config = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (member.guild.id,))
        if config and config['value'] == '1':
            await db.execute("DELETE FROM role_persistence WHERE user_id=? AND guild_id=?", (member.id, member.guild.id))
            for role in member.roles:
                if role.name != "@everyone" and not role.managed:
                    await db.execute("INSERT INTO role_persistence (user_id, guild_id, role_id) VALUES (?,?,?)",
                                     (member.id, member.guild.id, role.id))
        await db.close()

    @commands.Cog.listener()
    async def on_member_join(self, member):
        # Restore roles
        db = Database()
        config = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='role_restore'", (member.guild.id,))
        if config and config['value'] == '1':
            rows = await db.fetchall("SELECT role_id FROM role_persistence WHERE user_id=? AND guild_id=?", (member.id, member.guild.id))
            for row in rows:
                role = member.guild.get_role(row['role_id'])
                if role and not role.managed:
                    try:
                        await member.add_roles(role)
                    except:
                        pass
        await db.close()

async def setup(bot):
    await bot.add_cog(Roles(bot))