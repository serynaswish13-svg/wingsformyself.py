import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
from datetime import datetime, timedelta
import asyncio

class Leveling(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.xp_cooldowns = {}

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        
        # Check cooldown
        if message.author.id in self.xp_cooldowns:
            if (datetime.utcnow() - self.xp_cooldowns[message.author.id]).total_seconds() < 5:
                return
        
        db = Database()
        config = await db.fetch("SELECT * FROM level_config WHERE guild_id=?", (message.guild.id,))
        
        if not config or not config['enabled']:
            await db.close()
            return

        xp_per = config['xp_per_message']
        cooldown = config['xp_cooldown']
        lvl_ch = message.guild.get_channel(config['level_up_channel']) or message.channel
        lvl_msg = config['level_up_message']
        dm = config['dm_on_level'] if 'dm_on_level' in config else 0

        user = await db.fetch(
            "SELECT * FROM levels WHERE user_id=? AND guild_id=?",
            (message.author.id, message.guild.id)
        )
        now = datetime.utcnow()

        if user:
            last = user['last_xp']
            if last:
                last = datetime.fromisoformat(last) if isinstance(last, str) else last
                if (now - last).total_seconds() < cooldown:
                    await db.close()
                    return
            
            new_xp = user['xp'] + xp_per
            needed = 5 * (user['level'] ** 2) + 50 * user['level'] + 100
            
            if new_xp >= needed:
                new_lvl = user['level'] + 1
                await db.execute(
                    "UPDATE levels SET xp=0, level=?, last_xp=? WHERE user_id=? AND guild_id=?",
                    (new_lvl, now.isoformat(), message.author.id, message.guild.id)
                )
                await db.close()
                
                self.xp_cooldowns[message.author.id] = now
                
                msg = lvl_msg.replace("{user.mention}", message.author.mention)
                msg = msg.replace("{user.name}", message.author.name)
                msg = msg.replace("{level}", str(new_lvl))
                await lvl_ch.send(f"🍃 {msg}")
                
                if dm:
                    try:
                        await message.author.send(f"🍃 {msg}")
                    except:
                        pass
                
                act = self.bot.get_cog("Activity")
                if act:
                    await act.check_member(message.author, "level", new_lvl)
                
                await self.grant_rewards(message.author, new_lvl)
            else:
                await db.execute(
                    "UPDATE levels SET xp=?, last_xp=? WHERE user_id=? AND guild_id=?",
                    (new_xp, now.isoformat(), message.author.id, message.guild.id)
                )
                await db.close()
                self.xp_cooldowns[message.author.id] = now
        else:
            await db.execute(
                "INSERT INTO levels (user_id, guild_id, xp, level, last_xp) VALUES (?,?,?,?,?)",
                (message.author.id, message.guild.id, xp_per, 1, now.isoformat())
            )
            await db.close()
            self.xp_cooldowns[message.author.id] = now

    async def grant_rewards(self, member, level):
        db = Database()
        rows = await db.fetchall(
            "SELECT setting, value FROM guild_settings WHERE guild_id=? AND setting LIKE 'level_reward_%'",
            (member.guild.id,)
        )
        
        for row in rows:
            req = int(row['setting'].replace("level_reward_", ""))
            if level >= req:
                role = member.guild.get_role(int(row['value']))
                if role and role not in member.roles:
                    try:
                        await member.add_roles(role, reason=f"Level {level} reward")
                        print(f"Granted {role.name} to {member.name} for level {level}")
                    except:
                        pass
        await db.close()

    # ========== LEVELING COMMANDS ==========
    
    @commands.group(name="level", aliases=["lvl", "rank"], invoke_without_command=True)
    async def level(self, ctx, user: discord.Member = None):
        """Check your or someone's rank - ,,level @user"""
        target = user or ctx.author
        db = Database()
        data = await db.fetch(
            "SELECT * FROM levels WHERE user_id=? AND guild_id=?",
            (target.id, ctx.guild.id)
        )
        
        if not data:
            await db.close()
            return await ctx.send(f"```\n{target.name} has no XP yet. Send messages to earn XP!\n```", ephemeral=True)
        
        needed = 5 * (data['level'] ** 2) + 50 * data['level'] + 100
        progress = int((data['xp'] / needed) * 100)
        bar_length = 15
        filled = int(bar_length * progress / 100)
        bar = "█" * filled + "░" * (bar_length - filled)
        
        position = await db.fetch(
            "SELECT COUNT(*) FROM levels WHERE guild_id=? AND (level > ? OR (level = ? AND xp > ?))",
            (ctx.guild.id, data['level'], data['level'], data['xp'])
        )
        pos = (position[0] if position else 0) + 1
        
        await db.close()
        
        embed = discord.Embed(
            title=f"🍃 {target.display_name}",
            color=target.color if target.color.value != 0 else 0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        embed.set_thumbnail(url=target.display_avatar.url)
        embed.add_field(name="Level", value=f"```\n{data['level']}\n```", inline=True)
        embed.add_field(name="Rank", value=f"```\n#{pos}\n```", inline=True)
        embed.add_field(name="XP", value=f"```\n{data['xp']:,} / {needed:,}\n```", inline=True)
        embed.add_field(name="Progress", value=f"```\n{bar} {progress}%\n```", inline=False)
        embed.set_footer(text=f"Next level: {needed - data['xp']:,} XP needed")
        
        await ctx.send(embed=embed)

    @level.command(name="leaderboard", aliases=["lb", "top"])
    async def level_leaderboard(self, ctx):
        """Show server level leaderboard"""
        db = Database()
        rows = await db.fetchall(
            "SELECT user_id, level, xp FROM levels WHERE guild_id=? ORDER BY level DESC, xp DESC LIMIT 10",
            (ctx.guild.id,)
        )
        await db.close()
        
        if not rows:
            return await ctx.send("```\nNo one has earned XP yet.\n```", ephemeral=True)
        
        embed = discord.Embed(
            title="🍃 Leaderboard",
            description=f"```\n{ctx.guild.name}\n```",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        
        for i, r in enumerate(rows, 1):
            user = ctx.guild.get_member(r['user_id'])
            name = user.display_name if user else f"Unknown"
            medal = ["🥇", "🥈", "🥉"][i-1] if i <= 3 else f"{i}."
            embed.add_field(
                name=f"{medal} {name}",
                value=f"```\nLevel {r['level']} • {r['xp']:,} XP\n```",
                inline=False
            )
        
        await ctx.send(embed=embed)

    @level.group(name="config", aliases=["cfg", "settings"], invoke_without_command=True)
    @commands.has_permissions(manage_guild=True)
    async def level_config(self, ctx):
        """Leveling system configuration"""
        embed = discord.Embed(
            title="🍃 Level Config",
            description="```\n,,level config xp <amount>         - XP per message\n,,level config cooldown <seconds>  - XP cooldown\n,,level config channel #channel    - Level up channel\n,,level config message <text>      - Level up message\n,,level config dm on/off           - DM on level up\n,,level config toggle              - Enable/disable\n,,level config show                - Show config\n\n,,level set @user <lvl> [xp]      - Set user level\n,,level reset @user               - Reset user\n\n,,level reward add <lvl> @role    - Add level reward\n,,level reward remove <lvl>       - Remove level reward\n,,level reward list               - List rewards\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @level_config.command(name="xp")
    async def cfg_xp(self, ctx, amount: int):
        """Set XP per message"""
        if amount < 1 or amount > 100:
            return await ctx.send("XP per message must be between 1 and 100.", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO level_config (guild_id, xp_per_message) VALUES (?,?)",
            (ctx.guild.id, amount)
        )
        await db.close()
        await ctx.send(f"XP per message set to `{amount}`", ephemeral=True)

    @level_config.command(name="cooldown")
    async def cfg_cooldown(self, ctx, sec: int):
        """Set XP cooldown between messages (seconds)"""
        if sec < 5 or sec > 300:
            return await ctx.send("Cooldown must be between 5 and 300 seconds.", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO level_config (guild_id, xp_cooldown) VALUES (?,?)",
            (ctx.guild.id, sec)
        )
        await db.close()
        await ctx.send(f"XP cooldown set to `{sec}` seconds", ephemeral=True)

    @level_config.command(name="channel")
    async def cfg_channel(self, ctx, channel: discord.TextChannel):
        """Set channel for level up announcements"""
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO level_config (guild_id, level_up_channel) VALUES (?,?)",
            (ctx.guild.id, channel.id)
        )
        await db.close()
        await ctx.send(f"Level up channel → {channel.mention}", ephemeral=True)

    @level_config.command(name="message")
    async def cfg_message(self, ctx, *, msg: str):
        """Set custom level up message"""
        if len(msg) > 200:
            return await ctx.send("Message too long. Max 200 characters.", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO level_config (guild_id, level_up_message) VALUES (?,?)",
            (ctx.guild.id, msg)
        )
        await db.close()
        await ctx.send("Level up message set.\nPlaceholders: `{user.mention}`, `{user.name}`, `{level}`", ephemeral=True)

    @level_config.command(name="dm")
    async def cfg_dm(self, ctx, setting: str):
        """Toggle DM on level up"""
        if setting.lower() not in ("on", "off"):
            return await ctx.send("Use `on` or `off`", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO level_config (guild_id, dm_on_level) VALUES (?,?)",
            (ctx.guild.id, 1 if setting == "on" else 0)
        )
        await db.close()
        await ctx.send(f"DM on level up: `{setting}`", ephemeral=True)

    @level_config.command(name="toggle")
    async def cfg_toggle(self, ctx):
        """Enable or disable the leveling system"""
        db = Database()
        cfg = await db.fetch("SELECT enabled FROM level_config WHERE guild_id=?", (ctx.guild.id,))
        new = 0 if (cfg and cfg['enabled']) else 1
        await db.execute(
            "INSERT OR REPLACE INTO level_config (guild_id, enabled) VALUES (?,?)",
            (ctx.guild.id, new)
        )
        await db.close()
        await ctx.send(f"Leveling system: `{'ON' if new else 'OFF'}`", ephemeral=True)

    @level_config.command(name="show")
    async def cfg_show(self, ctx):
        """Show current leveling configuration"""
        db = Database()
        cfg = await db.fetch("SELECT * FROM level_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not cfg:
            return await ctx.send("```\nNo leveling configuration found.\n```", ephemeral=True)
        
        embed = discord.Embed(
            title="🍃 Level Configuration",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Status", value=f"```\n{'ON' if cfg['enabled'] else 'OFF'}\n```", inline=True)
        embed.add_field(name="XP per Message", value=f"```\n{cfg['xp_per_message']}\n```", inline=True)
        embed.add_field(name="Cooldown", value=f"```\n{cfg['xp_cooldown']}s\n```", inline=True)
        
        ch = ctx.guild.get_channel(cfg['level_up_channel']) if cfg.get('level_up_channel') else None
        embed.add_field(name="Channel", value=f"```\n{ch.mention if ch else 'Same channel'}\n```", inline=True)
        embed.add_field(name="DM on Level Up", value=f"```\n{'ON' if cfg.get('dm_on_level') else 'OFF'}\n```", inline=True)
        embed.add_field(name="Message", value=f"```\n{cfg['level_up_message'][:100]}\n```", inline=False)
        
        await ctx.send(embed=embed, ephemeral=True)

    @level.group(name="set", invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def level_set(self, ctx, user: discord.Member, level: int, xp: int = 0):
        """Set a user's level and XP - ,,level set @user 10 500"""
        if level < 1 or level > 1000:
            return await ctx.send("Level must be between 1 and 1000.", ephemeral=True)
        if xp < 0:
            return await ctx.send("XP cannot be negative.", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO levels (user_id, guild_id, xp, level, last_xp) VALUES (?,?,?,?,?)",
            (user.id, ctx.guild.id, xp, level, datetime.utcnow().isoformat())
        )
        await db.close()
        await ctx.send(f"Set {user.mention} to Level `{level}` with `{xp}` XP", ephemeral=True)

    @level.group(name="reset", invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def level_reset(self, ctx, user: discord.Member):
        """Reset a user's level and XP"""
        db = Database()
        await db.execute(
            "DELETE FROM levels WHERE user_id=? AND guild_id=?",
            (user.id, ctx.guild.id)
        )
        await db.close()
        await ctx.send(f"Reset {user.mention}'s level and XP", ephemeral=True)

    @level.group(name="reward", invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def level_reward(self, ctx):
        """Manage level rewards"""
        embed = discord.Embed(
            title="🍃 Level Rewards",
            description="```\n,,level reward add <level> @role  - Add reward\n,,level reward remove <level>       - Remove reward\n,,level reward list                  - List rewards\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @level_reward.command(name="add")
    async def reward_add(self, ctx, level: int, role: discord.Role):
        """Add a role reward for reaching a level"""
        if level < 1 or level > 1000:
            return await ctx.send("Level must be between 1 and 1000.", ephemeral=True)
        
        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?,?,?)",
            (ctx.guild.id, f"level_reward_{level}", str(role.id))
        )
        await db.close()
        await ctx.send(f"Reward added: Level `{level}` → {role.mention}", ephemeral=True)

    @level_reward.command(name="remove")
    async def reward_remove(self, ctx, level: int):
        """Remove a level reward"""
        db = Database()
        await db.execute(
            "DELETE FROM guild_settings WHERE guild_id=? AND setting=?",
            (ctx.guild.id, f"level_reward_{level}")
        )
        await db.close()
        await ctx.send(f"Reward for Level `{level}` removed", ephemeral=True)

    @level_reward.command(name="list")
    async def reward_list(self, ctx):
        """List all level rewards"""
        db = Database()
        rows = await db.fetchall(
            "SELECT setting, value FROM guild_settings WHERE guild_id=? AND setting LIKE 'level_reward_%' ORDER BY setting",
            (ctx.guild.id,)
        )
        await db.close()
        
        if not rows:
            return await ctx.send("```\nNo level rewards configured.\n```", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Level Rewards", color=0x2d8a4e)
        for r in rows:
            lvl = int(r['setting'].replace("level_reward_", ""))
            role = ctx.guild.get_role(int(r['value']))
            if role:
                embed.add_field(name=f"Level {lvl}", value=role.mention, inline=True)
        
        await ctx.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Leveling(bot))