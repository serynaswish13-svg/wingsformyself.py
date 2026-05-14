import discord
from discord.ext import commands, tasks
from discord.ui import View, Button, Modal, TextInput
from systems.database import Database
from config import Colors
from datetime import datetime, timedelta
import asyncio
import random
import re
import json

# ========== GIVEAWAY VIEWS ==========
class GiveawayEnterView(View):
    def __init__(self, giveaway_id, message_id, entry_role_id=None):
        super().__init__(timeout=None)
        self.giveaway_id = giveaway_id
        self.message_id = message_id
        self.entry_role_id = entry_role_id
    
    @discord.ui.button(label="🎉 Enter Giveaway", style=discord.ButtonStyle.green, custom_id="giveaway_enter")
    async def enter_button(self, interaction, button):
        db = Database()
        
        # Check if giveaway exists and is active
        giveaway = await db.fetch("SELECT * FROM giveaways WHERE id=? AND active=1", (self.giveaway_id,))
        if not giveaway:
            await db.close()
            return await interaction.response.send_message("This giveaway has ended.", ephemeral=True)
        
        # Convert Row to dict if needed
        if hasattr(giveaway, 'keys'):
            giveaway_dict = giveaway
        else:
            giveaway_dict = {'id': giveaway[0], 'guild_id': giveaway[1], 'channel_id': giveaway[2], 
                            'message_id': giveaway[3], 'prize': giveaway[4], 'winners_count': giveaway[5],
                            'required_role_id': giveaway[6], 'ends_at': giveaway[7], 'active': giveaway[8]}
        
        # Check if user has required role
        if self.entry_role_id:
            role = interaction.guild.get_role(self.entry_role_id)
            if role and role not in interaction.user.roles:
                await db.close()
                return await interaction.response.send_message(f"You need the {role.mention} role to enter!", ephemeral=True)
        
        # Check if already entered
        existing = await db.fetch("SELECT 1 FROM giveaway_entries WHERE giveaway_id=? AND user_id=?", (self.giveaway_id, interaction.user.id))
        if existing:
            await db.close()
            return await interaction.response.send_message("You already entered this giveaway!", ephemeral=True)
        
        # Add entry
        await db.execute("INSERT INTO giveaway_entries (giveaway_id, user_id) VALUES (?,?)", (self.giveaway_id, interaction.user.id))
        await db.close()
        
        # Update embed
        await self.update_entry_count(interaction)
        await interaction.response.send_message("🎉 You entered the giveaway! Good luck!", ephemeral=True)
    
    async def update_entry_count(self, interaction):
        db = Database()
        count = await db.fetch("SELECT COUNT(*) FROM giveaway_entries WHERE giveaway_id=?", (self.giveaway_id,))
        giveaway = await db.fetch("SELECT * FROM giveaways WHERE id=?", (self.giveaway_id,))
        await db.close()
        
        if not giveaway:
            return
        
        # Convert to dict for easier access
        if hasattr(giveaway, 'keys'):
            channel_id = giveaway['channel_id']
        else:
            channel_id = giveaway[2]
        
        channel = interaction.guild.get_channel(channel_id)
        if channel:
            try:
                msg = await channel.fetch_message(self.message_id)
                if msg.embeds:
                    embed = msg.embeds[0]
                    
                    # Create new embed
                    new_embed = discord.Embed(
                        title=embed.title,
                        description=embed.description,
                        color=embed.color,
                        timestamp=embed.timestamp
                    )
                    
                    # Copy fields and update entry count
                    for field in embed.fields:
                        if field.name == "📊 Entries":
                            new_embed.add_field(name="📊 Entries", value=str(count[0] if count else 0), inline=True)
                        else:
                            new_embed.add_field(name=field.name, value=field.value, inline=field.inline)
                    
                    # Copy footer if exists
                    if embed.footer.text:
                        new_embed.set_footer(text=embed.footer.text)
                    
                    await msg.edit(embed=new_embed)
            except Exception as e:
                print(f"Error updating embed: {e}")


class GiveawayCreateModal(Modal, title="Create Giveaway"):
    prize = TextInput(label="Prize", placeholder="What are you giving away?", required=True, max_length=100)
    duration = TextInput(label="Duration", placeholder="1h, 2d, 30m", required=True)
    winners = TextInput(label="Number of Winners", placeholder="1", required=True, default="1")
    required_role = TextInput(label="Required Role ID (optional)", placeholder="Role ID or leave empty", required=False)
    
    def __init__(self, bot):
        super().__init__()
        self.bot = bot
    
    async def on_submit(self, interaction):
        # Parse duration
        duration_seconds = self.parse_duration(self.duration.value)
        if not duration_seconds:
            return await interaction.response.send_message("Invalid duration. Use: 30m, 1h, 2d", ephemeral=True)
        
        # Parse winners count
        try:
            winners_count = int(self.winners.value)
            if winners_count < 1 or winners_count > 25:
                return await interaction.response.send_message("Winners must be 1-25.", ephemeral=True)
        except:
            return await interaction.response.send_message("Invalid winners count.", ephemeral=True)
        
        # Parse role ID
        role_id = None
        if self.required_role.value:
            try:
                role_id = int(self.required_role.value)
                role = interaction.guild.get_role(role_id)
                if not role:
                    return await interaction.response.send_message("Invalid role ID.", ephemeral=True)
            except:
                return await interaction.response.send_message("Invalid role ID.", ephemeral=True)
        
        end_time = datetime.utcnow() + timedelta(seconds=duration_seconds)
        
        db = Database()
        cursor = await db.execute("""
            INSERT INTO giveaways (guild_id, channel_id, prize, winners_count, required_role_id, ends_at, active, created_by)
            VALUES (?, ?, ?, ?, ?, ?, 1, ?)
        """, (interaction.guild.id, interaction.channel.id, self.prize.value, winners_count, role_id, end_time.isoformat(), interaction.user.id))
        
        # Get the ID of the inserted row
        giveaway_id = cursor.lastrowid
        await db.close()
        
        # Create embed
        embed = discord.Embed(
            title=f"🎉 Giveaway: {self.prize.value} 🎉",
            description=f"Click the button below to enter!\n\n**Ends:** <t:{int(end_time.timestamp())}:R>\n**Winners:** {winners_count}",
            color=Colors.SUCCESS,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="📊 Entries", value="0", inline=True)
        embed.add_field(name="👑 Hosted by", value=interaction.user.mention, inline=True)
        if role_id:
            embed.add_field(name="🔒 Required Role", value=f"<@&{role_id}>", inline=True)
        
        view = GiveawayEnterView(giveaway_id, None, role_id)
        msg = await interaction.channel.send(embed=embed, view=view)
        
        # Update message ID in database
        db = Database()
        await db.execute("UPDATE giveaways SET message_id=? WHERE id=?", (msg.id, giveaway_id))
        await db.close()
        
        # Update view with message ID
        view.message_id = msg.id
        
        await interaction.response.send_message(f"🎉 Giveaway created! Ends {self.duration.value} from now.", ephemeral=True)
    
    def parse_duration(self, duration_str):
        match = re.match(r"(\d+)([smhd])", duration_str.lower())
        if not match:
            return None
        amount, unit = int(match[1]), match[2]
        if unit == 's': return amount
        if unit == 'm': return amount * 60
        if unit == 'h': return amount * 3600
        if unit == 'd': return amount * 86400
        return None


# ========== SCHEDULED MESSAGES COG ==========
class ScheduledMessages(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.scheduler_task = bot.loop.create_task(self.run_scheduler())

    def cog_unload(self):
        self.scheduler_task.cancel()

    async def run_scheduler(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                now = datetime.utcnow()
                current_time = now.strftime("%H:%M")
                current_day = now.strftime("%A").lower()
                
                # Get all scheduled messages that should run now
                schedules = await db.fetchall("""
                    SELECT * FROM scheduled_messages 
                    WHERE active=1 AND time=?
                """, (current_time,))
                
                for schedule in schedules:
                    # Convert to dict for easier access
                    if hasattr(schedule, 'keys'):
                        sched_dict = schedule
                    else:
                        sched_dict = {
                            'id': schedule[0], 'guild_id': schedule[1], 'channel_id': schedule[2],
                            'time': schedule[3], 'content': schedule[4], 'days': schedule[5],
                            'is_embed': schedule[6], 'active': schedule[7], 'last_run': schedule[8]
                        }
                    
                    # Check if it should run today
                    days = sched_dict['days'].split(',') if sched_dict['days'] else []
                    if days and current_day not in days:
                        continue
                    
                    # Check last run time
                    last_run = sched_dict['last_run']
                    if last_run:
                        last_run_date = datetime.fromisoformat(last_run) if isinstance(last_run, str) else last_run
                        if last_run_date.date() == now.date():
                            continue
                    
                    # Send message
                    guild = self.bot.get_guild(sched_dict['guild_id'])
                    if guild:
                        channel = guild.get_channel(sched_dict['channel_id'])
                        if channel:
                            # Replace placeholders
                            content = sched_dict['content']
                            content = content.replace("{server}", guild.name)
                            content = content.replace("{membercount}", str(guild.member_count))
                            content = content.replace("{time}", now.strftime("%I:%M %p"))
                            content = content.replace("{date}", now.strftime("%B %d, %Y"))
                            
                            # Send as embed or normal message
                            if sched_dict['is_embed']:
                                try:
                                    data = json.loads(content)
                                    embed = discord.Embed.from_dict(data)
                                    await channel.send(embed=embed)
                                except:
                                    await channel.send(content)
                            else:
                                await channel.send(content)
                            
                            # Update last run time
                            await db.execute("UPDATE scheduled_messages SET last_run=? WHERE id=?", (now.isoformat(), sched_dict['id']))
                
                await db.close()
            except Exception as e:
                print(f"Scheduler error: {e}")
            
            await asyncio.sleep(60)  # Check every minute


# ========== MAIN AUTO COG ==========
class Auto(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.scheduled_cog = ScheduledMessages(bot)
        self.bot.loop.create_task(self.end_expired_giveaways())

    async def end_expired_giveaways(self):
        """Background task to end expired giveaways"""
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                now = datetime.utcnow().isoformat()
                
                # Get expired giveaways
                expired = await db.fetchall("SELECT * FROM giveaways WHERE active=1 AND ends_at <= ?", (now,))
                
                for giveaway in expired:
                    # Convert to dict
                    if hasattr(giveaway, 'keys'):
                        gw_dict = giveaway
                    else:
                        gw_dict = {
                            'id': giveaway[0], 'guild_id': giveaway[1], 'channel_id': giveaway[2],
                            'message_id': giveaway[3], 'prize': giveaway[4], 'winners_count': giveaway[5],
                            'required_role_id': giveaway[6], 'ends_at': giveaway[7], 'active': giveaway[8]
                        }
                    
                    # Get entries
                    entries = await db.fetchall("SELECT user_id FROM giveaway_entries WHERE giveaway_id=?", (gw_dict['id'],))
                    
                    if entries:
                        winners = random.sample([e[0] for e in entries], min(gw_dict['winners_count'], len(entries)))
                        winner_mentions = [f"<@{w}>" for w in winners]
                        
                        # Get guild and channel
                        guild = self.bot.get_guild(gw_dict['guild_id'])
                        if guild:
                            channel = guild.get_channel(gw_dict['channel_id'])
                            if channel:
                                try:
                                    msg = await channel.fetch_message(gw_dict['message_id'])
                                    embed = discord.Embed(
                                        title=f"🏆 Giveaway Ended! 🏆",
                                        description=f"**Prize:** {gw_dict['prize']}\n**Winners:** {', '.join(winner_mentions)}",
                                        color=Colors.SUCCESS,
                                        timestamp=datetime.utcnow()
                                    )
                                    await msg.edit(embed=embed, view=None)
                                    await channel.send(content=" ".join(winner_mentions), embed=embed)
                                except:
                                    pass
                    
                    # Mark as ended
                    await db.execute("UPDATE giveaways SET active=0, ended_at=? WHERE id=?", (datetime.utcnow().isoformat(), gw_dict['id']))
                
                await db.close()
            except Exception as e:
                print(f"Giveaway end task error: {e}")
            
            await asyncio.sleep(60)  # Check every minute

    # ========== GIVEAWAY COMMANDS ==========
    @commands.group(name="giveaway", aliases=["gw"], invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def giveaway(self, ctx):
        """Giveaway commands"""
        embed = discord.Embed(title="🍃 Giveaway Commands", color=Colors.SUCCESS)
        embed.description = (
            "```\n,,giveaway create - Create a new giveaway (opens modal)\n,,giveaway end <message_id> - End a giveaway early\n,,giveaway reroll <message_id> - Reroll winners\n,,giveaway list - List active giveaways\n```"
        )
        await ctx.send(embed=embed, ephemeral=True)

    @giveaway.command(name="create")
    async def gw_create(self, ctx):
        """Create a giveaway"""
        modal = GiveawayCreateModal(self.bot)
        await ctx.send_modal(modal)

    @giveaway.command(name="end")
    async def gw_end(self, ctx, message_id: int):
        """End a giveaway early"""
        db = Database()
        giveaway = await db.fetch("SELECT * FROM giveaways WHERE message_id=? AND guild_id=? AND active=1", (message_id, ctx.guild.id))
        
        if not giveaway:
            await db.close()
            return await ctx.send("Giveaway not found or already ended.", ephemeral=True)
        
        # Convert to dict
        if hasattr(giveaway, 'keys'):
            gw_dict = giveaway
        else:
            gw_dict = {
                'id': giveaway[0], 'guild_id': giveaway[1], 'channel_id': giveaway[2],
                'message_id': giveaway[3], 'prize': giveaway[4], 'winners_count': giveaway[5]
            }
        
        # Get entries
        entries = await db.fetchall("SELECT user_id FROM giveaway_entries WHERE giveaway_id=?", (gw_dict['id'],))
        
        if not entries:
            await db.execute("UPDATE giveaways SET active=0 WHERE id=?", (gw_dict['id'],))
            await db.close()
            return await ctx.send("No one entered the giveaway.", ephemeral=True)
        
        # Pick winners
        winners = random.sample([e[0] for e in entries], min(gw_dict['winners_count'], len(entries)))
        winner_mentions = [f"<@{w}>" for w in winners]
        
        # Update message
        channel = ctx.guild.get_channel(gw_dict['channel_id'])
        if channel:
            try:
                msg = await channel.fetch_message(message_id)
                embed = discord.Embed(
                    title=f"🏆 Giveaway Ended! 🏆",
                    description=f"**Prize:** {gw_dict['prize']}\n**Winners:** {', '.join(winner_mentions)}",
                    color=Colors.SUCCESS,
                    timestamp=datetime.utcnow()
                )
                await msg.edit(embed=embed, view=None)
                await channel.send(content=" ".join(winner_mentions), embed=embed)
            except:
                pass
        
        await db.execute("UPDATE giveaways SET active=0, ended_at=? WHERE id=?", (datetime.utcnow().isoformat(), gw_dict['id']))
        await db.close()
        
        await ctx.send(f"Giveaway ended! Winners: {', '.join(winner_mentions)}", ephemeral=True)

    @giveaway.command(name="reroll")
    async def gw_reroll(self, ctx, message_id: int):
        """Reroll giveaway winners"""
        db = Database()
        giveaway = await db.fetch("SELECT * FROM giveaways WHERE message_id=? AND guild_id=?", (message_id, ctx.guild.id))
        
        if not giveaway:
            await db.close()
            return await ctx.send("Giveaway not found.", ephemeral=True)
        
        # Convert to dict
        if hasattr(giveaway, 'keys'):
            gw_dict = giveaway
        else:
            gw_dict = {
                'id': giveaway[0], 'prize': giveaway[4], 'winners_count': giveaway[5],
                'channel_id': giveaway[2]
            }
        
        entries = await db.fetchall("SELECT user_id FROM giveaway_entries WHERE giveaway_id=?", (gw_dict['id'],))
        
        if not entries:
            await db.close()
            return await ctx.send("No entries to reroll from.", ephemeral=True)
        
        winners = random.sample([e[0] for e in entries], min(gw_dict['winners_count'], len(entries)))
        winner_mentions = [f"<@{w}>" for w in winners]
        
        channel = ctx.guild.get_channel(gw_dict['channel_id'])
        if channel:
            embed = discord.Embed(
                title=f"🔄 Giveaway Rerolled! 🔄",
                description=f"**Prize:** {gw_dict['prize']}\n**New Winners:** {', '.join(winner_mentions)}",
                color=Colors.WARNING,
                timestamp=datetime.utcnow()
            )
            await channel.send(content=" ".join(winner_mentions), embed=embed)
        
        await db.close()
        await ctx.send(f"Rerolled! New winners: {', '.join(winner_mentions)}", ephemeral=True)

    @giveaway.command(name="list")
    async def gw_list(self, ctx):
        """List active giveaways"""
        db = Database()
        giveaways = await db.fetchall("SELECT * FROM giveaways WHERE guild_id=? AND active=1", (ctx.guild.id,))
        await db.close()
        
        if not giveaways:
            return await ctx.send("No active giveaways.", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Active Giveaways", color=Colors.SUCCESS)
        for gw in giveaways:
            # Convert to dict
            if hasattr(gw, 'keys'):
                gw_dict = gw
            else:
                gw_dict = {
                    'prize': gw[4], 'channel_id': gw[2], 'ends_at': gw[7]
                }
            
            channel = ctx.guild.get_channel(gw_dict['channel_id'])
            ends = datetime.fromisoformat(gw_dict['ends_at']) if isinstance(gw_dict['ends_at'], str) else gw_dict['ends_at']
            embed.add_field(
                name=gw_dict['prize'],
                value=f"Channel: {channel.mention if channel else 'Unknown'}\nEnds: <t:{int(ends.timestamp())}:R>",
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)

    # ========== SCHEDULED MESSAGES COMMANDS ==========
    @commands.group(name="schedule", aliases=["sched"], invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def schedule(self, ctx):
        """Schedule recurring messages"""
        embed = discord.Embed(title="🍃 Schedule Commands", color=Colors.PRIMARY)
        embed.description = (
            "```\n,,schedule add #channel <time> <message> - Add scheduled text message\n"
            ",,schedule embed #channel <time> <json> - Add scheduled embed\n"
            ",,schedule list - List all scheduled messages\n"
            ",,schedule remove <id> - Remove a scheduled message\n"
            ",,schedule days <id> <days> - Set which days to run\n"
            ",,schedule toggle <id> - Enable/disable a schedule\n\n"
            "Time format: HH:MM (24-hour)\n"
            "Example: 09:00, 15:30, 20:00\n\n"
            "Placeholders: {server}, {membercount}, {time}, {date}\n"
            "Days: monday,tuesday,wednesday,thursday,friday,saturday,sunday\n```"
        )
        await ctx.send(embed=embed, ephemeral=True)

    @schedule.command(name="add")
    async def sched_add(self, ctx, channel: discord.TextChannel, time: str, *, message: str):
        """Add a scheduled text message"""
        if not re.match(r"^([01]\d|2[0-3]):([0-5]\d)$", time):
            return await ctx.send("Invalid time format. Use HH:MM (24-hour)", ephemeral=True)
        
        db = Database()
        cursor = await db.execute("""
            INSERT INTO scheduled_messages (guild_id, channel_id, content, time, is_embed, active, days, created_by)
            VALUES (?, ?, ?, ?, 0, 1, '', ?)
        """, (ctx.guild.id, channel.id, message, time, ctx.author.id))
        
        schedule_id = cursor.lastrowid
        await db.close()
        
        await ctx.send(f"✅ Scheduled message added!\nID: `{schedule_id}`\nChannel: {channel.mention}\nTime: {time}", ephemeral=True)

    @schedule.command(name="embed")
    async def sched_embed(self, ctx, channel: discord.TextChannel, time: str, *, embed_json: str):
        """Add a scheduled embed message (JSON format)"""
        if not re.match(r"^([01]\d|2[0-3]):([0-5]\d)$", time):
            return await ctx.send("Invalid time format. Use HH:MM (24-hour)", ephemeral=True)
        
        # Validate JSON
        try:
            data = json.loads(embed_json)
            discord.Embed.from_dict(data)
        except Exception as e:
            return await ctx.send(f"Invalid embed JSON: {e}", ephemeral=True)
        
        db = Database()
        cursor = await db.execute("""
            INSERT INTO scheduled_messages (guild_id, channel_id, content, time, is_embed, active, days, created_by)
            VALUES (?, ?, ?, ?, 1, 1, '', ?)
        """, (ctx.guild.id, channel.id, embed_json, time, ctx.author.id))
        
        schedule_id = cursor.lastrowid
        await db.close()
        
        await ctx.send(f"✅ Scheduled embed added!\nID: `{schedule_id}`\nChannel: {channel.mention}\nTime: {time}", ephemeral=True)

    @schedule.command(name="list")
    async def sched_list(self, ctx):
        """List all scheduled messages"""
        db = Database()
        schedules = await db.fetchall("SELECT * FROM scheduled_messages WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not schedules:
            return await ctx.send("No scheduled messages.", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Scheduled Messages", color=Colors.PRIMARY)
        for s in schedules:
            # Convert to dict
            if hasattr(s, 'keys'):
                s_dict = s
            else:
                s_dict = {
                    'id': s[0], 'channel_id': s[2], 'time': s[3], 'content': s[4],
                    'days': s[5], 'active': s[7]
                }
            
            channel = ctx.guild.get_channel(s_dict['channel_id'])
            status = "✅ Active" if s_dict['active'] else "⏸️ Disabled"
            days = s_dict['days'] if s_dict['days'] else "Every day"
            embed.add_field(
                name=f"ID: {s_dict['id']} - {status}",
                value=f"Channel: {channel.mention if channel else 'Unknown'}\nTime: {s_dict['time']}\nDays: {days}\nContent: {s_dict['content'][:50]}...",
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)

    @schedule.command(name="remove")
    async def sched_remove(self, ctx, schedule_id: int):
        """Remove a scheduled message"""
        db = Database()
        await db.execute("DELETE FROM scheduled_messages WHERE id=? AND guild_id=?", (schedule_id, ctx.guild.id))
        await db.close()
        
        await ctx.send(f"✅ Removed scheduled message ID: {schedule_id}", ephemeral=True)

    @schedule.command(name="days")
    async def sched_days(self, ctx, schedule_id: int, *, days: str):
        """Set which days the message runs"""
        valid_days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        day_list = [d.strip().lower() for d in days.split(",")]
        
        for d in day_list:
            if d not in valid_days:
                return await ctx.send(f"Invalid day: {d}. Use: monday, tuesday, etc.", ephemeral=True)
        
        days_str = ",".join(day_list)
        
        db = Database()
        await db.execute("UPDATE scheduled_messages SET days=? WHERE id=? AND guild_id=?", (days_str, schedule_id, ctx.guild.id))
        await db.close()
        
        await ctx.send(f"✅ Schedule ID {schedule_id} will run on: {days_str}", ephemeral=True)

    @schedule.command(name="toggle")
    async def sched_toggle(self, ctx, schedule_id: int):
        """Enable/disable a scheduled message"""
        db = Database()
        schedule = await db.fetch("SELECT active FROM scheduled_messages WHERE id=? AND guild_id=?", (schedule_id, ctx.guild.id))
        
        if not schedule:
            await db.close()
            return await ctx.send("Schedule not found.", ephemeral=True)
        
        current = schedule[0] if not hasattr(schedule, 'keys') else schedule['active']
        new_state = not current
        await db.execute("UPDATE scheduled_messages SET active=? WHERE id=?", (1 if new_state else 0, schedule_id))
        await db.close()
        
        await ctx.send(f"✅ Schedule ID {schedule_id} {'activated' if new_state else 'deactivated'}", ephemeral=True)


# ========== SETUP ==========
async def setup(bot):
    await bot.add_cog(Auto(bot))