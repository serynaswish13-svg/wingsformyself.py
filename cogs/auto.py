import discord
from discord.ext import commands, tasks
from discord.ui import View, Button, Modal, TextInput
from systems.database import Database
from config import Colors
from datetime import datetime, timedelta
import asyncio, random, re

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
        
        channel = interaction.guild.get_channel(giveaway[2])
        if channel:
            try:
                msg = await channel.fetch_message(self.message_id)
                embed = msg.embeds[0]
                
                # Update entry count field
                new_fields = []
                for field in embed.fields:
                    if field.name == "📊 Entries":
                        new_fields.append({"name": "📊 Entries", "value": str(count[0]), "inline": True})
                    else:
                        new_fields.append({"name": field.name, "value": field.value, "inline": field.inline})
                
                new_embed = discord.Embed(
                    title=embed.title,
                    description=embed.description,
                    color=embed.color,
                    timestamp=embed.timestamp
                )
                for field in new_fields:
                    new_embed.add_field(name=field["name"], value=field["value"], inline=field["inline"])
                
                await msg.edit(embed=new_embed)
            except:
                pass


class GiveawayEndView(View):
    def __init__(self, giveaway_id, winners_count):
        super().__init__(timeout=None)
        self.giveaway_id = giveaway_id
        self.winners_count = winners_count
    
    @discord.ui.button(label="🏆 End Giveaway", style=discord.ButtonStyle.red)
    async def end_button(self, interaction, button):
        if not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message("Only admins can end giveaways.", ephemeral=True)
        
        db = Database()
        giveaway = await db.fetch("SELECT * FROM giveaways WHERE id=? AND active=1", (self.giveaway_id,))
        if not giveaway:
            await db.close()
            return await interaction.response.send_message("Giveaway already ended.", ephemeral=True)
        
        # Get all entries
        entries = await db.fetchall("SELECT user_id FROM giveaway_entries WHERE giveaway_id=?", (self.giveaway_id,))
        
        if not entries:
            await db.execute("UPDATE giveaways SET active=0, ended_at=? WHERE id=?", (datetime.utcnow().isoformat(), self.giveaway_id))
            await db.close()
            await interaction.response.send_message("No one entered the giveaway!")
            return
        
        # Pick winners
        winners = random.sample([e[0] for e in entries], min(self.winners_count, len(entries)))
        winner_mentions = [f"<@{w}>" for w in winners]
        
        # Announce winners
        channel = interaction.guild.get_channel(giveaway[2])
        if channel:
            embed = discord.Embed(
                title=f"🏆 Giveaway Ended! 🏆",
                description=f"**Prize:** {giveaway[4]}\n**Winners:** {', '.join(winner_mentions)}",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            await channel.send(content=" ".join(winner_mentions), embed=embed)
            
            # Try to DM winners
            for winner_id in winners:
                user = interaction.guild.get_member(winner_id)
                if user:
                    try:
                        await user.send(f"🎉 You won the giveaway for **{giveaway[4]}** in {interaction.guild.name}!")
                    except:
                        pass
        
        # Mark giveaway as ended
        await db.execute("UPDATE giveaways SET active=0, ended_at=? WHERE id=?", (datetime.utcnow().isoformat(), self.giveaway_id))
        await db.close()
        
        await interaction.response.send_message(f"Giveaway ended! Winners: {', '.join(winner_mentions)}", ephemeral=True)


class GiveawayCreateModal(Modal, title="Create Giveaway"):
    prize = TextInput(label="Prize", placeholder="What are you giving away?", required=True, max_length=100)
    duration = TextInput(label="Duration", placeholder="1h, 2d, 30m", required=True)
    winners = TextInput(label="Number of Winners", placeholder="1", required=True, default="1")
    required_role = TextInput(label="Required Role ID (optional)", placeholder="Role ID or leave empty", required=False)
    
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
        await db.execute("""
            INSERT INTO giveaways (guild_id, channel_id, prize, winners_count, required_role_id, ends_at, active, created_by)
            VALUES (?, ?, ?, ?, ?, ?, 1, ?)
        """, (interaction.guild.id, interaction.channel.id, self.prize.value, winners_count, role_id, end_time.isoformat(), interaction.user.id))
        
        giveaway_id = await db.fetch("SELECT last_insert_rowid()")
        giveaway_id = giveaway_id[0] if giveaway_id else None
        await db.close()
        
        # Create embed
        embed = discord.Embed(
            title=f"🎉 Giveaway: {self.prize.value} 🎉",
            description=f"React with the button below to enter!\n\n**Ends:** <t:{int(end_time.timestamp())}:R>\n**Winners:** {winners_count}",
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
        
        # Schedule end task
        self.schedule_giveaway_end(giveaway_id, winners_count, end_time, interaction.guild.id, interaction.channel.id, msg.id)
        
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
    
    def schedule_giveaway_end(self, giveaway_id, winners_count, end_time, guild_id, channel_id, message_id):
        async def end_giveaway():
            await asyncio.sleep((end_time - datetime.utcnow()).total_seconds())
            
            db = Database()
            giveaway = await db.fetch("SELECT * FROM giveaways WHERE id=? AND active=1", (giveaway_id,))
            if not giveaway:
                await db.close()
                return
            
            entries = await db.fetchall("SELECT user_id FROM giveaway_entries WHERE giveaway_id=?", (giveaway_id,))
            
            if not entries:
                await db.execute("UPDATE giveaways SET active=0 WHERE id=?", (giveaway_id,))
                await db.close()
                return
            
            winners = random.sample([e[0] for e in entries], min(winners_count, len(entries)))
            winner_mentions = [f"<@{w}>" for w in winners]
            
            # Get guild and channel
            guild = self.bot.get_guild(guild_id)
            if guild:
                channel = guild.get_channel(channel_id)
                if channel:
                    try:
                        msg = await channel.fetch_message(message_id)
                        embed = discord.Embed(
                            title=f"🏆 Giveaway Ended! 🏆",
                            description=f"**Prize:** {giveaway[4]}\n**Winners:** {', '.join(winner_mentions)}",
                            color=Colors.SUCCESS,
                            timestamp=datetime.utcnow()
                        )
                        view = GiveawayEndView(giveaway_id, winners_count)
                        await msg.edit(embed=embed, view=view)
                        await channel.send(content=" ".join(winner_mentions), embed=embed)
                    except:
                        pass
            
            await db.execute("UPDATE giveaways SET active=0, ended_at=? WHERE id=?", (datetime.utcnow().isoformat(), giveaway_id))
            await db.close()
        
        asyncio.create_task(end_giveaway())


# ========== SCHEDULED MESSAGES ==========
class ScheduledMessages(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.scheduler_task = bot.loop.create_task(self.run_scheduler())

    async def cog_unload(self):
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
                    # Check if it should run today
                    days = schedule[5].split(',') if schedule[5] else []
                    if days and current_day not in days:
                        continue
                    
                    # Check last run time
                    last_run = schedule[8]
                    if last_run:
                        last_run_date = datetime.fromisoformat(last_run) if isinstance(last_run, str) else last_run
                        if last_run_date.date() == now.date():
                            continue
                    
                    # Send message
                    guild = self.bot.get_guild(schedule[1])
                    if guild:
                        channel = guild.get_channel(schedule[2])
                        if channel:
                            # Replace placeholders
                            content = schedule[3]
                            content = content.replace("{server}", guild.name)
                            content = content.replace("{membercount}", str(guild.member_count))
                            content = content.replace("{time}", now.strftime("%I:%M %p"))
                            content = content.replace("{date}", now.strftime("%B %d, %Y"))
                            
                            # Send as embed or normal message
                            if schedule[6]:  # is_embed
                                try:
                                    data = eval(schedule[3])  # Parse dict for embed
                                    embed = discord.Embed.from_dict(data)
                                    await channel.send(embed=embed)
                                except:
                                    await channel.send(content)
                            else:
                                await channel.send(content)
                            
                            # Update last run time
                            await db.execute("UPDATE scheduled_messages SET last_run=? WHERE id=?", (now.isoformat(), schedule[0]))
                
                await db.close()
            except Exception as e:
                print(f"Scheduler error: {e}")
            
            await asyncio.sleep(60)  # Check every minute


# ========== MAIN AUTO COG ==========
class Auto(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.scheduled = ScheduledMessages(bot)
        self.giveaway_ends = []

    # ========== GIVEAWAY COMMANDS ==========
    @commands.hybrid_group(name="giveaway", aliases=["gw"])
    @commands.has_permissions(administrator=True)
    async def giveaway(self, ctx):
        """Giveaway commands"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(title="🍃 Giveaway Commands", color=Colors.SUCCESS)
            embed.description = (
                "`,,giveaway create` - Create a new giveaway (opens modal)\n"
                "`,,giveaway end <message_id>` - End a giveaway early\n"
                "`,,giveaway reroll <message_id>` - Reroll winners\n"
                "`,,giveaway list` - List active giveaways"
            )
            await ctx.send(embed=embed, ephemeral=True)

    @giveaway.command(name="create")
    async def gw_create(self, ctx):
        """Create a giveaway"""
        modal = GiveawayCreateModal()
        modal.bot = self.bot
        await ctx.send_modal(modal)

    @giveaway.command(name="end")
    async def gw_end(self, ctx, message_id: int):
        """End a giveaway early"""
        db = Database()
        giveaway = await db.fetch("SELECT * FROM giveaways WHERE message_id=? AND guild_id=? AND active=1", (message_id, ctx.guild.id))
        
        if not giveaway:
            await db.close()
            return await ctx.send("Giveaway not found or already ended.", ephemeral=True)
        
        # Get entries
        entries = await db.fetchall("SELECT user_id FROM giveaway_entries WHERE giveaway_id=?", (giveaway[0],))
        
        if not entries:
            await db.execute("UPDATE giveaways SET active=0 WHERE id=?", (giveaway[0],))
            await db.close()
            return await ctx.send("No one entered the giveaway.", ephemeral=True)
        
        # Pick winners
        winners = random.sample([e[0] for e in entries], min(giveaway[5], len(entries)))
        winner_mentions = [f"<@{w}>" for w in winners]
        
        # Update message
        channel = ctx.guild.get_channel(giveaway[2])
        if channel:
            try:
                msg = await channel.fetch_message(message_id)
                embed = discord.Embed(
                    title=f"🏆 Giveaway Ended! 🏆",
                    description=f"**Prize:** {giveaway[4]}\n**Winners:** {', '.join(winner_mentions)}",
                    color=Colors.SUCCESS,
                    timestamp=datetime.utcnow()
                )
                await msg.edit(embed=embed, view=None)
                await channel.send(content=" ".join(winner_mentions), embed=embed)
            except:
                pass
        
        await db.execute("UPDATE giveaways SET active=0, ended_at=? WHERE id=?", (datetime.utcnow().isoformat(), giveaway[0]))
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
        
        entries = await db.fetchall("SELECT user_id FROM giveaway_entries WHERE giveaway_id=?", (giveaway[0],))
        
        if not entries:
            await db.close()
            return await ctx.send("No entries to reroll from.", ephemeral=True)
        
        winners = random.sample([e[0] for e in entries], min(giveaway[5], len(entries)))
        winner_mentions = [f"<@{w}>" for w in winners]
        
        channel = ctx.guild.get_channel(giveaway[2])
        if channel:
            embed = discord.Embed(
                title=f"🔄 Giveaway Rerolled! 🔄",
                description=f"**Prize:** {giveaway[4]}\n**New Winners:** {', '.join(winner_mentions)}",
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
            channel = ctx.guild.get_channel(gw[2])
            ends = datetime.fromisoformat(gw[6]) if isinstance(gw[6], str) else gw[6]
            embed.add_field(
                name=gw[4],
                value=f"Channel: {channel.mention if channel else 'Unknown'}\nEnds: <t:{int(ends.timestamp())}:R>\nEntries: {gw[8] or 0}",
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)

    # ========== SCHEDULED MESSAGES COMMANDS ==========
    @commands.hybrid_group(name="schedule", aliases=["sched"])
    @commands.has_permissions(administrator=True)
    async def schedule(self, ctx):
        """Schedule recurring messages"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(title="🍃 Schedule Commands", color=Colors.PRIMARY)
            embed.description = (
                "`,,schedule add #channel <time> <message>` - Add scheduled message\n"
                "`,,schedule embed #channel <time> <json_embed>` - Add scheduled embed\n"
                "`,,schedule list` - List all scheduled messages\n"
                "`,,schedule remove <id>` - Remove a scheduled message\n"
                "`,,schedule days <id> <days>` - Set which days to run (monday,tuesday,etc)\n"
                "`,,schedule toggle <id>` - Enable/disable a schedule\n\n"
                "**Time format:** HH:MM (24-hour)\n"
                "**Example:** 09:00, 15:30, 20:00\n\n"
                "**Placeholders:** {server}, {membercount}, {time}, {date}"
            )
            await ctx.send(embed=embed, ephemeral=True)

    @schedule.command(name="add")
    async def sched_add(self, ctx, channel: discord.TextChannel, time: str, *, message: str):
        """Add a scheduled text message"""
        if not re.match(r"^([01]\d|2[0-3]):([0-5]\d)$", time):
            return await ctx.send("Invalid time format. Use HH:MM (24-hour)", ephemeral=True)
        
        db = Database()
        await db.execute("""
            INSERT INTO scheduled_messages (guild_id, channel_id, content, time, is_embed, active, days, created_by)
            VALUES (?, ?, ?, ?, 0, 1, '', ?)
        """, (ctx.guild.id, channel.id, message, time, ctx.author.id))
        
        schedule_id = await db.fetch("SELECT last_insert_rowid()")
        await db.close()
        
        await ctx.send(f"✅ Scheduled message added!\nID: `{schedule_id[0]}`\nChannel: {channel.mention}\nTime: {time}\nMessage: {message[:100]}...", ephemeral=True)

    @schedule.command(name="embed")
    async def sched_embed(self, ctx, channel: discord.TextChannel, time: str, *, embed_json: str):
        """Add a scheduled embed message (JSON format)"""
        if not re.match(r"^([01]\d|2[0-3]):([0-5]\d)$", time):
            return await ctx.send("Invalid time format. Use HH:MM (24-hour)", ephemeral=True)
        
        # Validate JSON
        try:
            import json
            data = json.loads(embed_json)
            discord.Embed.from_dict(data)
        except Exception as e:
            return await ctx.send(f"Invalid embed JSON: {e}", ephemeral=True)
        
        db = Database()
        await db.execute("""
            INSERT INTO scheduled_messages (guild_id, channel_id, content, time, is_embed, active, days, created_by)
            VALUES (?, ?, ?, ?, 1, 1, '', ?)
        """, (ctx.guild.id, channel.id, embed_json, time, ctx.author.id))
        
        schedule_id = await db.fetch("SELECT last_insert_rowid()")
        await db.close()
        
        await ctx.send(f"✅ Scheduled embed added!\nID: `{schedule_id[0]}`\nChannel: {channel.mention}\nTime: {time}", ephemeral=True)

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
            channel = ctx.guild.get_channel(s[2])
            status = "✅ Active" if s[7] else "⏸️ Disabled"
            days = s[5] if s[5] else "Every day"
            embed.add_field(
                name=f"ID: {s[0]} - {status}",
                value=f"Channel: {channel.mention if channel else 'Unknown'}\nTime: {s[3]}\nDays: {days}\nContent: {s[4][:50]}...",
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)

    @schedule.command(name="remove")
    async def sched_remove(self, ctx, schedule_id: int):
        """Remove a scheduled message"""
        db = Database()
        result = await db.execute("DELETE FROM scheduled_messages WHERE id=? AND guild_id=?", (schedule_id, ctx.guild.id))
        await db.close()
        
        if result:
            await ctx.send(f"✅ Removed scheduled message ID: {schedule_id}", ephemeral=True)
        else:
            await ctx.send("Schedule not found.", ephemeral=True)

    @schedule.command(name="days")
    async def sched_days(self, ctx, schedule_id: int, *, days: str):
        """Set which days the message runs (comma separated: monday,tuesday,wednesday)"""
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
        
        new_state = not schedule[0]
        await db.execute("UPDATE scheduled_messages SET active=? WHERE id=?", (1 if new_state else 0, schedule_id))
        await db.close()
        
        await ctx.send(f"✅ Schedule ID {schedule_id} {'activated' if new_state else 'deactivated'}", ephemeral=True)


# ========== SETUP ==========
async def setup(bot):
    await bot.add_cog(Auto(bot))