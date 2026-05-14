import discord
from discord.ext import commands
from discord.ui import Modal, TextInput, View, Button
from systems.database import Database
from config import Colors
from datetime import datetime, timedelta
import asyncio
import re
import json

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
                
                # Get all active schedules
                schedules = await db.fetchall("SELECT * FROM scheduled_messages WHERE active=1")
                
                for schedule in schedules:
                    # Parse schedule data
                    if hasattr(schedule, 'keys'):
                        sched = schedule
                    else:
                        sched = {
                            'id': schedule[0], 'guild_id': schedule[1], 'channel_id': schedule[2],
                            'time': schedule[3], 'content': schedule[4], 'days': schedule[5],
                            'is_embed': schedule[6], 'active': schedule[7], 'last_run': schedule[8],
                            'interval_type': schedule[9] if len(schedule) > 9 else 'daily',
                            'interval_value': schedule[10] if len(schedule) > 10 else 1
                        }
                    
                    # Check if schedule should run
                    should_run = False
                    
                    # Check by interval type
                    if sched.get('interval_type') == 'hourly':
                        # Run every X hours
                        hours = sched.get('interval_value', 1)
                        if sched.get('last_run'):
                            last_run = datetime.fromisoformat(sched['last_run']) if isinstance(sched['last_run'], str) else sched['last_run']
                            hours_since = (now - last_run).total_seconds() / 3600
                            if hours_since >= hours:
                                should_run = True
                        else:
                            should_run = True
                    
                    elif sched.get('interval_type') == 'daily':
                        # Run at specific time each day
                        current_time = now.strftime("%H:%M")
                        if current_time == sched['time']:
                            # Check if already ran today
                            if sched.get('last_run'):
                                last_run = datetime.fromisoformat(sched['last_run']) if isinstance(sched['last_run'], str) else sched['last_run']
                                if last_run.date() != now.date():
                                    should_run = True
                            else:
                                should_run = True
                    
                    elif sched.get('interval_type') == 'weekly':
                        # Run on specific days at specific time
                        current_time = now.strftime("%H:%M")
                        current_day = now.strftime("%A").lower()
                        if current_time == sched['time']:
                            days = sched['days'].split(',') if sched['days'] else []
                            if current_day in days:
                                if sched.get('last_run'):
                                    last_run = datetime.fromisoformat(sched['last_run']) if isinstance(sched['last_run'], str) else sched['last_run']
                                    if last_run.date() != now.date():
                                        should_run = True
                                else:
                                    should_run = True
                    
                    elif sched.get('interval_type') == 'minutes':
                        # Run every X minutes
                        minutes = sched.get('interval_value', 5)
                        if sched.get('last_run'):
                            last_run = datetime.fromisoformat(sched['last_run']) if isinstance(sched['last_run'], str) else sched['last_run']
                            minutes_since = (now - last_run).total_seconds() / 60
                            if minutes_since >= minutes:
                                should_run = True
                        else:
                            should_run = True
                    
                    # Send message if should run
                    if should_run:
                        guild = self.bot.get_guild(sched['guild_id'])
                        if guild:
                            channel = guild.get_channel(sched['channel_id'])
                            if channel:
                                # Replace placeholders
                                content = sched['content']
                                content = content.replace("{server}", guild.name)
                                content = content.replace("{membercount}", str(guild.member_count))
                                content = content.replace("{time}", now.strftime("%I:%M %p"))
                                content = content.replace("{date}", now.strftime("%B %d, %Y"))
                                
                                # Send as embed or normal message
                                if sched['is_embed']:
                                    try:
                                        data = json.loads(content)
                                        embed = discord.Embed.from_dict(data)
                                        await channel.send(embed=embed)
                                    except:
                                        await channel.send(content)
                                else:
                                    await channel.send(content)
                                
                                # Update last run time
                                await db.execute("UPDATE scheduled_messages SET last_run=? WHERE id=?", (now.isoformat(), sched['id']))
                
                await db.close()
            except Exception as e:
                print(f"Scheduler error: {e}")
            
            await asyncio.sleep(30)  # Check every 30 seconds


# ========== MAIN AUTO COG ==========
class Auto(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.scheduled_cog = ScheduledMessages(bot)
        self.bot.loop.create_task(self.scheduled_cog.run_scheduler())

    # ========== SCHEDULED MESSAGES COMMANDS ==========
    @commands.group(name="schedule", aliases=["sched"], invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def schedule(self, ctx):
        """Schedule recurring messages"""
        embed = discord.Embed(
            title="📅 Schedule Commands",
            description="```\n,,schedule daily #channel HH:MM <message> - Daily at specific time\n"
            ",,schedule hourly #channel <hours> <message> - Every X hours\n"
            ",,schedule minutes #channel <minutes> <message> - Every X minutes\n"
            ",,schedule weekly #channel HH:MM <days> <message> - Weekly on specific days\n"
            ",,schedule embed #channel <type> <time> <json> - Add scheduled embed\n"
            ",,schedule list - List all schedules\n"
            ",,schedule remove <id> - Remove a schedule\n"
            ",,schedule toggle <id> - Enable/disable a schedule\n\n"
            "Examples:\n"
            "  ,,schedule daily #general 09:00 Good morning!\n"
            "  ,,schedule hourly #announcements 2 @everyone Reminder!\n"
            "  ,,schedule minutes #bot-commands 30 Check this out!\n"
            "  ,,schedule weekly #general 18:00 monday,wednesday,friday Weekly meeting!\n```",
            color=Colors.PRIMARY
        )
        await ctx.send(embed=embed, ephemeral=True)

    @schedule.command(name="daily")
    async def sched_daily(self, ctx, channel: discord.TextChannel, time: str, *, message: str):
        """Schedule a daily message at specific time (HH:MM)"""
        if not re.match(r"^([01]\d|2[0-3]):([0-5]\d)$", time):
            return await ctx.send("Invalid time format. Use HH:MM (24-hour)", ephemeral=True)
        
        db = Database()
        cursor = await db.execute("""
            INSERT INTO scheduled_messages (guild_id, channel_id, content, time, is_embed, active, days, created_by, interval_type, interval_value)
            VALUES (?, ?, ?, ?, 0, 1, '', ?, 'daily', 1)
        """, (ctx.guild.id, channel.id, message, time, ctx.author.id))
        
        schedule_id = cursor.lastrowid
        await db.close()
        
        await ctx.send(f"✅ Daily message scheduled!\nID: `{schedule_id}`\nChannel: {channel.mention}\nTime: {time}\nMessage: {message[:50]}...", ephemeral=True)

    @schedule.command(name="hourly")
    async def sched_hourly(self, ctx, channel: discord.TextChannel, hours: int, *, message: str):
        """Schedule a message every X hours"""
        if hours < 1 or hours > 24:
            return await ctx.send("Hours must be between 1 and 24.", ephemeral=True)
        
        db = Database()
        cursor = await db.execute("""
            INSERT INTO scheduled_messages (guild_id, channel_id, content, time, is_embed, active, days, created_by, interval_type, interval_value)
            VALUES (?, ?, ?, '00:00', 0, 1, '', ?, 'hourly', ?)
        """, (ctx.guild.id, channel.id, message, ctx.author.id, hours))
        
        schedule_id = cursor.lastrowid
        await db.close()
        
        await ctx.send(f"✅ Hourly message scheduled!\nID: `{schedule_id}`\nChannel: {channel.mention}\nEvery: {hours} hour(s)\nMessage: {message[:50]}...", ephemeral=True)

    @schedule.command(name="minutes")
    async def sched_minutes(self, ctx, channel: discord.TextChannel, minutes: int, *, message: str):
        """Schedule a message every X minutes"""
        if minutes < 1 or minutes > 60:
            return await ctx.send("Minutes must be between 1 and 60.", ephemeral=True)
        
        db = Database()
        cursor = await db.execute("""
            INSERT INTO scheduled_messages (guild_id, channel_id, content, time, is_embed, active, days, created_by, interval_type, interval_value)
            VALUES (?, ?, ?, '00:00', 0, 1, '', ?, 'minutes', ?)
        """, (ctx.guild.id, channel.id, message, ctx.author.id, minutes))
        
        schedule_id = cursor.lastrowid
        await db.close()
        
        await ctx.send(f"✅ Minute-based message scheduled!\nID: `{schedule_id}`\nChannel: {channel.mention}\nEvery: {minutes} minute(s)\nMessage: {message[:50]}...", ephemeral=True)

    @schedule.command(name="weekly")
    async def sched_weekly(self, ctx, channel: discord.TextChannel, time: str, days: str, *, message: str):
        """Schedule a weekly message on specific days"""
        if not re.match(r"^([01]\d|2[0-3]):([0-5]\d)$", time):
            return await ctx.send("Invalid time format. Use HH:MM (24-hour)", ephemeral=True)
        
        valid_days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        day_list = [d.strip().lower() for d in days.split(",")]
        
        for d in day_list:
            if d not in valid_days:
                return await ctx.send(f"Invalid day: {d}. Use: monday, tuesday, etc.", ephemeral=True)
        
        days_str = ",".join(day_list)
        
        db = Database()
        cursor = await db.execute("""
            INSERT INTO scheduled_messages (guild_id, channel_id, content, time, is_embed, active, days, created_by, interval_type, interval_value)
            VALUES (?, ?, ?, ?, 0, 1, ?, ?, 'weekly', 1)
        """, (ctx.guild.id, channel.id, message, time, days_str, ctx.author.id))
        
        schedule_id = cursor.lastrowid
        await db.close()
        
        await ctx.send(f"✅ Weekly message scheduled!\nID: `{schedule_id}`\nChannel: {channel.mention}\nTime: {time}\nDays: {days_str}\nMessage: {message[:50]}...", ephemeral=True)

    @schedule.command(name="embed")
    async def sched_embed(self, ctx, channel: discord.TextChannel, schedule_type: str, time_or_interval: str, *, embed_json: str):
        """Add a scheduled embed message"""
        
        # Validate JSON
        try:
            data = json.loads(embed_json)
            discord.Embed.from_dict(data)
        except Exception as e:
            return await ctx.send(f"Invalid embed JSON: {e}", ephemeral=True)
        
        db = Database()
        
        if schedule_type == "daily":
            if not re.match(r"^([01]\d|2[0-3]):([0-5]\d)$", time_or_interval):
                return await ctx.send("Invalid time format. Use HH:MM (24-hour)", ephemeral=True)
            
            cursor = await db.execute("""
                INSERT INTO scheduled_messages (guild_id, channel_id, content, time, is_embed, active, days, created_by, interval_type, interval_value)
                VALUES (?, ?, ?, ?, 1, 1, '', ?, 'daily', 1)
            """, (ctx.guild.id, channel.id, embed_json, time_or_interval, ctx.author.id))
        
        elif schedule_type == "hourly":
            hours = int(time_or_interval)
            if hours < 1 or hours > 24:
                return await ctx.send("Hours must be between 1 and 24.", ephemeral=True)
            
            cursor = await db.execute("""
                INSERT INTO scheduled_messages (guild_id, channel_id, content, time, is_embed, active, days, created_by, interval_type, interval_value)
                VALUES (?, ?, ?, '00:00', 1, 1, '', ?, 'hourly', ?)
            """, (ctx.guild.id, channel.id, embed_json, ctx.author.id, hours))
        
        elif schedule_type == "minutes":
            minutes = int(time_or_interval)
            if minutes < 1 or minutes > 60:
                return await ctx.send("Minutes must be between 1 and 60.", ephemeral=True)
            
            cursor = await db.execute("""
                INSERT INTO scheduled_messages (guild_id, channel_id, content, time, is_embed, active, days, created_by, interval_type, interval_value)
                VALUES (?, ?, ?, '00:00', 1, 1, '', ?, 'minutes', ?)
            """, (ctx.guild.id, channel.id, embed_json, ctx.author.id, minutes))
        
        elif schedule_type == "weekly":
            days = time_or_interval
            valid_days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
            day_list = [d.strip().lower() for d in days.split(",")]
            
            for d in day_list:
                if d not in valid_days:
                    return await ctx.send(f"Invalid day: {d}", ephemeral=True)
            
            days_str = ",".join(day_list)
            
            cursor = await db.execute("""
                INSERT INTO scheduled_messages (guild_id, channel_id, content, time, is_embed, active, days, created_by, interval_type, interval_value)
                VALUES (?, ?, ?, '00:00', 1, 1, ?, ?, 'weekly', 1)
            """, (ctx.guild.id, channel.id, embed_json, days_str, ctx.author.id))
        else:
            return await ctx.send("Invalid schedule type. Use: daily, hourly, minutes, weekly", ephemeral=True)
        
        schedule_id = cursor.lastrowid
        await db.close()
        
        await ctx.send(f"✅ Scheduled embed added!\nID: `{schedule_id}`\nChannel: {channel.mention}\nType: {schedule_type}", ephemeral=True)

    @schedule.command(name="list")
    async def sched_list(self, ctx):
        """List all scheduled messages"""
        db = Database()
        schedules = await db.fetchall("SELECT * FROM scheduled_messages WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not schedules:
            return await ctx.send("No scheduled messages.", ephemeral=True)
        
        embed = discord.Embed(title="📅 Scheduled Messages", color=Colors.PRIMARY)
        for s in schedules:
            if hasattr(s, 'keys'):
                s_dict = s
            else:
                s_dict = {
                    'id': s[0], 'channel_id': s[2], 'content': s[4],
                    'interval_type': s[9] if len(s) > 9 else 'daily',
                    'interval_value': s[10] if len(s) > 10 else 1,
                    'time': s[3], 'days': s[5], 'active': s[7]
                }
            
            channel = ctx.guild.get_channel(s_dict['channel_id'])
            status = "✅ Active" if s_dict['active'] else "⏸️ Disabled"
            
            # Format schedule info
            if s_dict['interval_type'] == 'daily':
                schedule_info = f"Daily at {s_dict['time']}"
            elif s_dict['interval_type'] == 'hourly':
                schedule_info = f"Every {s_dict['interval_value']} hour(s)"
            elif s_dict['interval_type'] == 'minutes':
                schedule_info = f"Every {s_dict['interval_value']} minute(s)"
            elif s_dict['interval_type'] == 'weekly':
                schedule_info = f"Weekly on {s_dict['days']} at {s_dict['time']}"
            else:
                schedule_info = "Unknown"
            
            embed.add_field(
                name=f"ID: {s_dict['id']} - {status}",
                value=f"Channel: {channel.mention if channel else 'Unknown'}\nSchedule: {schedule_info}\nContent: {s_dict['content'][:50]}...",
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


async def setup(bot):
    await bot.add_cog(Auto(bot))