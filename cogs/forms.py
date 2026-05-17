import discord
from discord.ext import commands
from discord.ui import View, Button, Modal, TextInput
from systems.database import Database
from datetime import datetime
import json
import asyncio
from typing import Optional, Dict, Any, List

# Try to import Colors, fallback if not available
try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2d8a4e
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c


class FormStartView(discord.ui.View):
    """Persistent view for form application buttons"""
    
    def __init__(self, bot: commands.Bot, form_id: int, form_name: str, button_label: str = "Apply", button_color: str = "green"):
        super().__init__(timeout=None)
        self.bot = bot
        self.form_id = form_id
        self.form_name = form_name
        
        color_map = {
            "green": discord.ButtonStyle.green,
            "blue": discord.ButtonStyle.blurple,
            "red": discord.ButtonStyle.red,
            "gray": discord.ButtonStyle.secondary
        }
        
        self.apply_button = discord.ui.Button(
            label=button_label[:80],
            style=color_map.get(button_color, discord.ButtonStyle.green),
            custom_id=f"form_{form_id}"
        )
        self.apply_button.callback = self.apply_callback
        self.add_item(self.apply_button)

    async def apply_callback(self, interaction: discord.Interaction):
        """Handle form application button click"""
        await interaction.response.defer(ephemeral=True)
        
        db = Database()
        try:
            # Check if form is open
            form = await db.fetchone(
                "SELECT * FROM forms WHERE id = ? AND is_open = 1",
                (self.form_id,)
            )
            if not form:
                return await interaction.followup.send("❌ This form is currently closed.", ephemeral=True)
            
            # Get questions
            questions = await db.fetchall(
                "SELECT * FROM form_questions WHERE form_id = ? ORDER BY position",
                (self.form_id,)
            )
            
            if not questions:
                return await interaction.followup.send("❌ This form has no questions configured.", ephemeral=True)
            
        finally:
            await db.close()
        
        # Check if user has DMs enabled
        try:
            dm = await interaction.user.create_dm()
            await dm.send(f"📝 **{self.form_name}**\n```\nAnswer each question. Type 'cancel' to stop at any time.\n```")
        except discord.Forbidden:
            return await interaction.followup.send("❌ Please enable DMs to fill out this form.", ephemeral=True)
        
        await interaction.followup.send("✅ Check your DMs to complete the form.", ephemeral=True)
        
        # Collect responses
        responses: Dict[str, str] = {}
        skipped = 0
        
        for q in questions:
            question_id = q['id']
            question_text = q['question_text']
            question_type = q['question_type']
            options = q.get('options')
            
            # Build question embed
            embed = discord.Embed(
                title=f"📋 Question {q['position']}",
                description=question_text,
                color=Colors.PRIMARY
            )
            
            if question_type == "short":
                embed.set_footer(text="Max 256 characters")
            elif question_type == "long":
                embed.set_footer(text="Max 1024 characters")
            elif question_type == "yes_no":
                embed.set_footer(text="Reply with 'yes' or 'no'")
            elif question_type == "multiple_choice" and options:
                opts = [o.strip() for o in options.split(',')]
                embed.add_field(
                    name="Options",
                    value="\n".join(f"{i+1}. {o}" for i, o in enumerate(opts)),
                    inline=False
                )
                embed.set_footer(text="Type the number of your choice")
            
            await dm.send(embed=embed)
            
            try:
                msg = await self.bot.wait_for(
                    'message',
                    timeout=300.0,
                    check=lambda m: m.author == interaction.user and m.channel == dm
                )
                
                if msg.content.lower() == "cancel":
                    await dm.send("❌ Form cancelled.")
                    return
                
                # Process based on question type
                if question_type == "yes_no":
                    content_lower = msg.content.lower()
                    if content_lower in ("yes", "y"):
                        responses[question_text] = "Yes"
                    elif content_lower in ("no", "n"):
                        responses[question_text] = "No"
                    else:
                        responses[question_text] = "N/A"
                        
                elif question_type == "multiple_choice" and options:
                    opts = [o.strip() for o in options.split(',')]
                    try:
                        idx = int(msg.content) - 1
                        if 0 <= idx < len(opts):
                            responses[question_text] = opts[idx]
                        else:
                            responses[question_text] = "Invalid selection"
                    except ValueError:
                        responses[question_text] = "Invalid input"
                        
                elif question_type == "long":
                    responses[question_text] = msg.content[:1024]
                else:  # short
                    responses[question_text] = msg.content[:256]
                    
            except asyncio.TimeoutError:
                await dm.send("⏰ Timed out. Skipping this question.")
                responses[question_text] = "[No response - timed out]"
                skipped += 1
        
        # Show confirmation embed
        confirm_embed = discord.Embed(
            title="📝 Confirm Submission",
            description="Review your answers below:",
            color=Colors.PRIMARY
        )
        for q_text, answer in list(responses.items())[:10]:
            confirm_embed.add_field(
                name=q_text[:50],
                value=answer[:100] or "No answer",
                inline=False
            )
        if len(responses) > 10:
            confirm_embed.set_footer(text=f"+ {len(responses) - 10} more questions")
        
        confirm_embed.add_field(name="\u200b", value="Type **submit** to send or **cancel** to discard", inline=False)
        await dm.send(embed=confirm_embed)
        
        try:
            final = await self.bot.wait_for(
                'message',
                timeout=120.0,
                check=lambda m: m.author == interaction.user and m.channel == dm
            )
            if final.content.lower() != "submit":
                await dm.send("❌ Form discarded.")
                return
        except asyncio.TimeoutError:
            await dm.send("⏰ Timed out. Form not submitted.")
            return
        
        # Save to database
        db = Database()
        try:
            await db.execute(
                "INSERT INTO form_responses (form_id, user_id, responses_json) VALUES (?, ?, ?)",
                (self.form_id, interaction.user.id, json.dumps(responses))
            )
            
            # Get form details for logging
            form = await db.fetchone(
                "SELECT name, log_channel_id FROM forms WHERE id = ?",
                (self.form_id,)
            )
            
            # Send to log channel if configured
            if form and form.get('log_channel_id'):
                log_channel = interaction.guild.get_channel(form['log_channel_id'])
                if log_channel:
                    log_embed = discord.Embed(
                        title=f"📝 New Form Submission: {form['name']}",
                        description=f"Submitted by {interaction.user.mention}",
                        color=Colors.PRIMARY,
                        timestamp=datetime.utcnow()
                    )
                    for q_text, answer in list(responses.items())[:5]:
                        log_embed.add_field(
                            name=q_text[:50],
                            value=answer[:200] or "No answer",
                            inline=False
                        )
                    if len(responses) > 5:
                        log_embed.set_footer(text=f"+ {len(responses) - 5} more questions")
                    
                    # Add approve/deny buttons to log message
                    view = FormResponseView(self.bot, await db.fetchone("SELECT id FROM form_responses ORDER BY id DESC LIMIT 1"))
                    await log_channel.send(embed=log_embed, view=view)
            
            await dm.send("✅ Form submitted successfully! Thank you.")
            
        except Exception as e:
            await dm.send(f"❌ Error submitting form: {e}")
            print(f"Form submission error: {e}")
        finally:
            await db.close()


class FormResponseView(View):
    """View for approving/denying form responses from log channel"""
    
    def __init__(self, bot: commands.Bot, response_row):
        super().__init__(timeout=604800)  # 7 days timeout
        self.bot = bot
        self.response_id = response_row['id'] if response_row else None
    
    @discord.ui.button(label="✅ Approve", style=discord.ButtonStyle.success, custom_id="form_approve")
    async def approve_button(self, interaction: discord.Interaction, button: Button):
        if not interaction.permissions.manage_messages:
            return await interaction.response.send_message("❌ You need `Manage Messages` permission to approve responses.", ephemeral=True)
        
        db = Database()
        try:
            # Get response details
            response = await db.fetchone(
                "SELECT user_id, form_id FROM form_responses WHERE id = ?",
                (self.response_id,)
            )
            
            if not response:
                return await interaction.response.send_message("❌ Response not found.", ephemeral=True)
            
            # Update status
            await db.execute(
                "UPDATE form_responses SET status = 'approved', reviewed_by = ?, reviewed_at = ? WHERE id = ?",
                (interaction.user.id, datetime.utcnow().isoformat(), self.response_id)
            )
            
            # DM the user
            user = self.bot.get_user(response['user_id'])
            if user:
                try:
                    form = await db.fetchone("SELECT name FROM forms WHERE id = ?", (response['form_id'],))
                    form_name = form['name'] if form else "Your form"
                    await user.send(f"✅ Your application for **{form_name}** has been **approved**!")
                except:
                    pass
            
            await interaction.response.edit_message(content="✅ Response approved!", view=None)
            
        finally:
            await db.close()
    
    @discord.ui.button(label="❌ Deny", style=discord.ButtonStyle.danger, custom_id="form_deny")
    async def deny_button(self, interaction: discord.Interaction, button: Button):
        if not interaction.permissions.manage_messages:
            return await interaction.response.send_message("❌ You need `Manage Messages` permission to deny responses.", ephemeral=True)
        
        # Show modal for reason
        modal = FormDenyModal(self.bot, self.response_id)
        await interaction.response.send_modal(modal)


class FormDenyModal(Modal, title="Deny Form Response"):
    reason = TextInput(label="Reason", style=discord.TextStyle.paragraph, placeholder="Explain why this response was denied...", required=True, max_length=500)
    
    def __init__(self, bot: commands.Bot, response_id: int):
        super().__init__()
        self.bot = bot
        self.response_id = response_id
    
    async def on_submit(self, interaction: discord.Interaction):
        db = Database()
        try:
            # Get response details
            response = await db.fetchone(
                "SELECT user_id, form_id FROM form_responses WHERE id = ?",
                (self.response_id,)
            )
            
            if not response:
                return await interaction.response.send_message("❌ Response not found.", ephemeral=True)
            
            # Update status
            await db.execute(
                "UPDATE form_responses SET status = 'denied', reviewed_by = ?, review_note = ?, reviewed_at = ? WHERE id = ?",
                (interaction.user.id, self.reason.value, datetime.utcnow().isoformat(), self.response_id)
            )
            
            # DM the user
            user = self.bot.get_user(response['user_id'])
            if user:
                try:
                    form = await db.fetchone("SELECT name FROM forms WHERE id = ?", (response['form_id'],))
                    form_name = form['name'] if form else "Your form"
                    await user.send(f"❌ Your application for **{form_name}** has been **denied**.\n\n**Reason:** {self.reason.value}")
                except:
                    pass
            
            await interaction.response.edit_message(content=f"❌ Response denied.\n**Reason:** {self.reason.value}", view=None)
            
        finally:
            await db.close()


class Forms(commands.Cog):
    """Complete form/application system with persistent views"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        """Load persistent views for open forms when cog loads"""
        await self._load_persistent_views()
        print("✅ Forms cog loaded")

    async def _load_persistent_views(self):
        """Load persistent views for all open forms"""
        db = Database()
        try:
            open_forms = await db.fetchall(
                "SELECT id, name, button_label, button_color FROM forms WHERE is_open = 1"
            )
            for form in open_forms:
                view = FormStartView(
                    self.bot,
                    form['id'],
                    form['name'],
                    form.get('button_label') or "Apply",
                    form.get('button_color') or "green"
                )
                self.bot.add_view(view)
        finally:
            await db.close()

    # ========== FORM COMMANDS ==========
    
    @commands.hybrid_group(name="form")
    @commands.has_permissions(manage_messages=True)
    async def form(self, ctx: commands.Context):
        """Form management commands"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="📝 Form Commands",
                description="```\n,,form create <name> [description]      - Create new form\n,,form question add <fid> <type> <text> - Add question\n,,form question remove <qid>            - Remove question\n,,form button <fid> <label> [color]     - Customize button\n,,form channel <fid> #channel [text]    - Set form channel\n,,form logchannel <fid> #channel        - Set log channel\n,,form open/close <fid>                 - Open/close form\n,,form delete <fid>                     - Delete form\n,,form list                             - List all forms\n,,form responses <fid> [@user]          - View responses\n,,form approve/deny <rid> [reason]      - Review response\n,,form stats <fid>                      - Form statistics\n```\n\n**Question types:** short, long, yes_no, multiple_choice",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed, ephemeral=True)

    @form.command(name="create")
    async def f_create(self, ctx: commands.Context, name: str, *, description: str = ""):
        """Create a new form"""
        if len(name) > 100:
            return await ctx.send("❌ Form name must be less than 100 characters.", ephemeral=True)
        
        db = Database()
        try:
            cursor = await db.execute(
                "INSERT INTO forms (guild_id, name, description, created_by) VALUES (?, ?, ?, ?)",
                (ctx.guild.id, name, description, ctx.author.id)
            )
            form_id = cursor.lastrowid
            
            embed = discord.Embed(
                title="✅ Form Created",
                description=f"**ID:** `{form_id}`\n**Name:** {name}\n**Description:** {description or 'None'}",
                color=Colors.SUCCESS,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Next Steps", value=f"1. Add questions: `,,form question add {form_id} <type> <text>`\n2. Set channel: `,,form channel {form_id} #channel`\n3. Open form: `,,form open {form_id}`", inline=False)
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @form.group(name="question")
    async def f_question(self, ctx: commands.Context):
        """Manage form questions"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="📋 Question Commands",
                description="```\n,,form question add <fid> <type> <text>\n,,form question remove <qid>\n```",
                color=Colors.PRIMARY
            )
            await ctx.send(embed=embed, ephemeral=True)

    @f_question.command(name="add")
    async def fq_add(self, ctx: commands.Context, form_id: int, question_type: str, *, question_text: str):
        """Add a question to a form"""
        valid_types = ["short", "long", "yes_no", "multiple_choice"]
        if question_type.lower() not in valid_types:
            return await ctx.send(f"❌ Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        if len(question_text) > 500:
            return await ctx.send("❌ Question text must be less than 500 characters.", ephemeral=True)
        
        db = Database()
        try:
            # Check if form exists
            form = await db.fetchone(
                "SELECT id FROM forms WHERE id = ? AND guild_id = ?",
                (form_id, ctx.guild.id)
            )
            if not form:
                return await ctx.send(f"❌ Form #{form_id} not found.", ephemeral=True)
            
            # Get next position
            pos_result = await db.fetchone(
                "SELECT MAX(position) as max_pos FROM form_questions WHERE form_id = ?",
                (form_id,)
            )
            position = (pos_result['max_pos'] or 0) + 1
            
            # Handle multiple choice options
            options = None
            if question_type.lower() == "multiple_choice":
                await ctx.send("📝 Enter options separated by commas (e.g., `Option 1, Option 2, Option 3`):\nType `cancel` to cancel.", ephemeral=True)
                
                def check(m):
                    return m.author == ctx.author and m.channel == ctx.channel
                
                try:
                    opts_msg = await self.bot.wait_for('message', timeout=60.0, check=check)
                    if opts_msg.content.lower() == "cancel":
                        return await ctx.send("❌ Multiple choice setup cancelled.", ephemeral=True)
                    options = opts_msg.content[:500]
                except asyncio.TimeoutError:
                    return await ctx.send("❌ Timed out. Please run the command again.", ephemeral=True)
            
            await db.execute(
                "INSERT INTO form_questions (form_id, question_text, question_type, options, position) VALUES (?, ?, ?, ?, ?)",
                (form_id, question_text, question_type.lower(), options, position)
            )
            
            await ctx.send(f"✅ Question {position} added to form #{form_id}.", ephemeral=True)
            
        finally:
            await db.close()

    @f_question.command(name="remove")
    async def fq_remove(self, ctx: commands.Context, question_id: int):
        """Remove a question from a form"""
        db = Database()
        try:
            # Check if question exists
            question = await db.fetchone(
                "SELECT form_id FROM form_questions WHERE id = ?",
                (question_id,)
            )
            if not question:
                return await ctx.send(f"❌ Question #{question_id} not found.", ephemeral=True)
            
            await db.execute("DELETE FROM form_questions WHERE id = ?", (question_id,))
            await ctx.send(f"✅ Question #{question_id} removed.", ephemeral=True)
            
        finally:
            await db.close()

    @form.command(name="button")
    async def f_button(self, ctx: commands.Context, form_id: int, label: str, color: str = "green"):
        """Customize the apply button"""
        valid_colors = ["green", "blue", "red", "gray"]
        if color.lower() not in valid_colors:
            return await ctx.send(f"❌ Color must be: {', '.join(valid_colors)}", ephemeral=True)
        
        if len(label) > 80:
            return await ctx.send("❌ Button label must be less than 80 characters.", ephemeral=True)
        
        db = Database()
        try:
            await db.execute(
                "UPDATE forms SET button_label = ?, button_color = ? WHERE id = ? AND guild_id = ?",
                (label, color.lower(), form_id, ctx.guild.id)
            )
            await ctx.send(f"✅ Button set: `{label}` ({color})", ephemeral=True)
        finally:
            await db.close()

    @form.command(name="channel")
    async def f_channel(self, ctx: commands.Context, form_id: int, channel: discord.TextChannel, *, text: str = "Click the button below to apply"):
        """Set the channel where the form will be posted"""
        db = Database()
        try:
            form = await db.fetchone(
                "SELECT name, button_label, button_color FROM forms WHERE id = ? AND guild_id = ?",
                (form_id, ctx.guild.id)
            )
            if not form:
                return await ctx.send(f"❌ Form #{form_id} not found.", ephemeral=True)
            
            # Create sticky message
            cursor = await db.execute(
                "INSERT INTO sticky_messages (guild_id, channel_id, content) VALUES (?, ?, ?)",
                (ctx.guild.id, channel.id, text)
            )
            sticky_id = cursor.lastrowid
            
            await db.execute(
                "UPDATE forms SET channel_id = ?, sticky_id = ? WHERE id = ?",
                (channel.id, sticky_id, form_id)
            )
            
            # Send the form
            view = FormStartView(
                self.bot,
                form_id,
                form['name'],
                form.get('button_label') or "Apply",
                form.get('button_color') or "green"
            )
            await channel.send(content=text, view=view)
            
            await ctx.send(f"✅ Form posted in {channel.mention}", ephemeral=True)
            
        finally:
            await db.close()

    @form.command(name="logchannel")
    async def f_logchannel(self, ctx: commands.Context, form_id: int, channel: discord.TextChannel):
        """Set the log channel for form responses"""
        db = Database()
        try:
            await db.execute(
                "UPDATE forms SET log_channel_id = ? WHERE id = ? AND guild_id = ?",
                (channel.id, form_id, ctx.guild.id)
            )
            await ctx.send(f"✅ Log channel set to {channel.mention}", ephemeral=True)
        finally:
            await db.close()

    @form.command(name="open")
    async def f_open(self, ctx: commands.Context, form_id: int):
        """Open a form for submissions"""
        db = Database()
        try:
            # Check if form has questions
            question_count = await db.fetchone(
                "SELECT COUNT(*) as count FROM form_questions WHERE form_id = ?",
                (form_id,)
            )
            if not question_count or question_count['count'] == 0:
                return await ctx.send(f"❌ Form #{form_id} has no questions. Add questions first with `,,form question add`.", ephemeral=True)
            
            await db.execute(
                "UPDATE forms SET is_open = 1 WHERE id = ? AND guild_id = ?",
                (form_id, ctx.guild.id)
            )
            
            # Add persistent view
            form = await db.fetchone(
                "SELECT name, button_label, button_color FROM forms WHERE id = ?",
                (form_id,)
            )
            if form:
                view = FormStartView(
                    self.bot,
                    form_id,
                    form['name'],
                    form.get('button_label') or "Apply",
                    form.get('button_color') or "green"
                )
                self.bot.add_view(view)
            
            await ctx.send(f"✅ Form #{form_id} is now **open** for submissions.", ephemeral=True)
            
        finally:
            await db.close()

    @form.command(name="close")
    async def f_close(self, ctx: commands.Context, form_id: int):
        """Close a form"""
        db = Database()
        try:
            await db.execute(
                "UPDATE forms SET is_open = 0 WHERE id = ? AND guild_id = ?",
                (form_id, ctx.guild.id)
            )
            await ctx.send(f"✅ Form #{form_id} is now **closed**.", ephemeral=True)
        finally:
            await db.close()

    @form.command(name="delete")
    async def f_delete(self, ctx: commands.Context, form_id: int):
        """Delete a form and all its data"""
        # Confirm deletion
        confirm_msg = await ctx.send(
            f"⚠️ Are you sure you want to delete form #{form_id} and all its responses?\n"
            f"Reply with `yes` within 15 seconds to confirm.",
            ephemeral=True
        )
        
        def check(m):
            return m.author == ctx.author and m.content.lower() == 'yes' and m.channel == ctx.channel
        
        try:
            await self.bot.wait_for('message', timeout=15.0, check=check)
        except asyncio.TimeoutError:
            await ctx.send("❌ Deletion cancelled.", ephemeral=True)
            return
        
        db = Database()
        try:
            # Get sticky message ID to delete
            sticky = await db.fetchone(
                "SELECT sticky_id FROM forms WHERE id = ? AND guild_id = ?",
                (form_id, ctx.guild.id)
            )
            
            # Delete sticky message if exists
            if sticky and sticky.get('sticky_id'):
                sticky_msg = await db.fetchone(
                    "SELECT channel_id, last_message_id FROM sticky_messages WHERE id = ?",
                    (sticky['sticky_id'],)
                )
                if sticky_msg and sticky_msg.get('last_message_id'):
                    channel = ctx.guild.get_channel(sticky_msg['channel_id'])
                    if channel:
                        try:
                            msg = await channel.fetch_message(sticky_msg['last_message_id'])
                            await msg.delete()
                        except:
                            pass
                
                await db.execute("DELETE FROM sticky_messages WHERE id = ?", (sticky['sticky_id'],))
            
            # Delete form and related data
            await db.execute("DELETE FROM forms WHERE id = ? AND guild_id = ?", (form_id, ctx.guild.id))
            await db.execute("DELETE FROM form_questions WHERE form_id = ?", (form_id,))
            await db.execute("DELETE FROM form_responses WHERE form_id = ?", (form_id,))
            
            await ctx.send(f"✅ Form #{form_id} and all associated data deleted.", ephemeral=True)
            
        finally:
            await db.close()

    @form.command(name="list")
    async def f_list(self, ctx: commands.Context):
        """List all forms in the server"""
        db = Database()
        try:
            forms = await db.fetchall(
                "SELECT * FROM forms WHERE guild_id = ? ORDER BY id DESC",
                (ctx.guild.id,)
            )
            
            if not forms:
                embed = discord.Embed(
                    title="📝 Forms",
                    description="No forms found. Create one with `,,form create <name>`",
                    color=Colors.PRIMARY
                )
                return await ctx.send(embed=embed, ephemeral=True)
            
            embed = discord.Embed(
                title="📝 Forms",
                description=f"Total: **{len(forms)}**",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            
            for f in forms:
                status = "🟢 Open" if f['is_open'] else "🔴 Closed"
                # Get question count
                q_count = await db.fetchone(
                    "SELECT COUNT(*) as count FROM form_questions WHERE form_id = ?",
                    (f['id'],)
                )
                questions = q_count['count'] if q_count else 0
                
                embed.add_field(
                    name=f"#{f['id']} - {f['name']} [{status}]",
                    value=f"```\n{f['description'][:100] or 'No description'}\nQuestions: {questions}\n```",
                    inline=False
                )
            
            embed.set_footer(text="Use ,,form info <id> for details")
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @form.command(name="info")
    async def f_info(self, ctx: commands.Context, form_id: int):
        """Show detailed information about a form"""
        db = Database()
        try:
            form = await db.fetchone(
                "SELECT * FROM forms WHERE id = ? AND guild_id = ?",
                (form_id, ctx.guild.id)
            )
            
            if not form:
                return await ctx.send(f"❌ Form #{form_id} not found.", ephemeral=True)
            
            # Get questions
            questions = await db.fetchall(
                "SELECT * FROM form_questions WHERE form_id = ? ORDER BY position",
                (form_id,)
            )
            
            # Get response counts
            total = await db.fetchone("SELECT COUNT(*) as count FROM form_responses WHERE form_id = ?", (form_id,))
            approved = await db.fetchone("SELECT COUNT(*) as count FROM form_responses WHERE form_id = ? AND status = 'approved'", (form_id,))
            denied = await db.fetchone("SELECT COUNT(*) as count FROM form_responses WHERE form_id = ? AND status = 'denied'", (form_id,))
            pending = await db.fetchone("SELECT COUNT(*) as count FROM form_responses WHERE form_id = ? AND status = 'pending'", (form_id,))
            
            channel = ctx.guild.get_channel(form['channel_id']) if form['channel_id'] else None
            log_channel = ctx.guild.get_channel(form['log_channel_id']) if form['log_channel_id'] else None
            
            embed = discord.Embed(
                title=f"📝 Form #{form_id}: {form['name']}",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Status", value="🟢 Open" if form['is_open'] else "🔴 Closed", inline=True)
            embed.add_field(name="Questions", value=str(len(questions)), inline=True)
            embed.add_field(name="Channel", value=channel.mention if channel else "Not set", inline=True)
            embed.add_field(name="Log Channel", value=log_channel.mention if log_channel else "Not set", inline=True)
            embed.add_field(name="Button", value=f"`{form['button_label'] or 'Apply'}` ({form['button_color'] or 'green'})", inline=True)
            
            embed.add_field(name="📊 Stats", value=f"Total: {total['count'] or 0}\nApproved: {approved['count'] or 0}\nDenied: {denied['count'] or 0}\nPending: {pending['count'] or 0}", inline=True)
            
            if form['description']:
                embed.add_field(name="Description", value=form['description'][:500], inline=False)
            
            if questions:
                q_text = "\n".join([f"{q['position']}. {q['question_text'][:50]} ({q['question_type']})" for q in questions[:10]])
                if len(questions) > 10:
                    q_text += f"\n... and {len(questions) - 10} more"
                embed.add_field(name="Questions", value=f"```\n{q_text}\n```", inline=False)
            
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()

    @form.command(name="responses")
    @commands.has_permissions(manage_messages=True)
    async def f_responses(self, ctx: commands.Context, form_id: int, user: discord.Member = None):
        """View form responses"""
        db = Database()
        try:
            form = await db.fetchone("SELECT name FROM forms WHERE id = ?", (form_id,))
            if not form:
                return await ctx.send(f"❌ Form #{form_id} not found.", ephemeral=True)
            
            if user:
                rows = await db.fetchall(
                    "SELECT * FROM form_responses WHERE form_id = ? AND user_id = ? ORDER BY submitted_at DESC",
                    (form_id, user.id)
                )
            else:
                rows = await db.fetchall(
                    "SELECT * FROM form_responses WHERE form_id = ? ORDER BY submitted_at DESC LIMIT 10",
                    (form_id,)
                )
            
            if not rows:
                return await ctx.send("📋 No responses found for this form.", ephemeral=True)
            
            for row in rows[:5]:  # Limit to 5 responses per command
                responses = json.loads(row['responses_json']) if isinstance(row['responses_json'], str) else row['responses_json']
                
                status_color = {
                    "pending": Colors.WARNING,
                    "approved": Colors.SUCCESS,
                    "denied": Colors.ERROR
                }.get(row['status'], Colors.PRIMARY)
                
                embed = discord.Embed(
                    title=f"📝 Response #{row['id']} - {form['name']}",
                    color=status_color,
                    timestamp=datetime.fromisoformat(row['submitted_at']) if isinstance(row['submitted_at'], str) else row['submitted_at']
                )
                
                respondent = ctx.guild.get_member(row['user_id'])
                embed.add_field(name="Submitted By", value=respondent.mention if respondent else f"<@{row['user_id']}>", inline=True)
                embed.add_field(name="Status", value=row['status'].upper(), inline=True)
                
                if row['reviewed_by']:
                    reviewer = ctx.guild.get_member(row['reviewed_by'])
                    embed.add_field(name="Reviewed By", value=reviewer.mention if reviewer else f"<@{row['reviewed_by']}>", inline=True)
                
                if row['review_note']:
                    embed.add_field(name="Review Note", value=row['review_note'][:200], inline=False)
                
                for q, a in list(responses.items())[:5]:
                    embed.add_field(name=q[:50], value=a[:100] or "No answer", inline=False)
                
                if len(responses) > 5:
                    embed.set_footer(text=f"+ {len(responses) - 5} more questions")
                
                await ctx.send(embed=embed, ephemeral=True)
            
            if len(rows) > 5:
                await ctx.send(f"📋 Showing 5 of {len(rows)} responses. Use `,,form responses {form_id} @user` to filter.", ephemeral=True)
            
        finally:
            await db.close()

    @form.command(name="approve")
    @commands.has_permissions(manage_messages=True)
    async def f_approve(self, ctx: commands.Context, response_id: int, *, note: str = "Approved"):
        """Approve a form response"""
        db = Database()
        try:
            response = await db.fetchone(
                "SELECT user_id, form_id FROM form_responses WHERE id = ?",
                (response_id,)
            )
            
            if not response:
                return await ctx.send(f"❌ Response #{response_id} not found.", ephemeral=True)
            
            await db.execute(
                "UPDATE form_responses SET status = 'approved', reviewed_by = ?, review_note = ?, reviewed_at = ? WHERE id = ?",
                (ctx.author.id, note, datetime.utcnow().isoformat(), response_id)
            )
            
            # DM the user
            user = self.bot.get_user(response['user_id'])
            if user:
                try:
                    form = await db.fetchone("SELECT name FROM forms WHERE id = ?", (response['form_id'],))
                    form_name = form['name'] if form else "Your form"
                    await user.send(f"✅ Your application for **{form_name}** has been **approved**!\n\n**Note:** {note}")
                except:
                    pass
            
            await ctx.send(f"✅ Response #{response_id} approved.", ephemeral=True)
            
        finally:
            await db.close()

    @form.command(name="deny")
    @commands.has_permissions(manage_messages=True)
    async def f_deny(self, ctx: commands.Context, response_id: int, *, reason: str = "Denied"):
        """Deny a form response"""
        db = Database()
        try:
            response = await db.fetchone(
                "SELECT user_id, form_id FROM form_responses WHERE id = ?",
                (response_id,)
            )
            
            if not response:
                return await ctx.send(f"❌ Response #{response_id} not found.", ephemeral=True)
            
            await db.execute(
                "UPDATE form_responses SET status = 'denied', reviewed_by = ?, review_note = ?, reviewed_at = ? WHERE id = ?",
                (ctx.author.id, reason, datetime.utcnow().isoformat(), response_id)
            )
            
            # DM the user
            user = self.bot.get_user(response['user_id'])
            if user:
                try:
                    form = await db.fetchone("SELECT name FROM forms WHERE id = ?", (response['form_id'],))
                    form_name = form['name'] if form else "Your form"
                    await user.send(f"❌ Your application for **{form_name}** has been **denied**.\n\n**Reason:** {reason}")
                except:
                    pass
            
            await ctx.send(f"❌ Response #{response_id} denied.", ephemeral=True)
            
        finally:
            await db.close()

    @form.command(name="stats")
    async def f_stats(self, ctx: commands.Context, form_id: int):
        """Show statistics for a form"""
        db = Database()
        try:
            form = await db.fetchone(
                "SELECT name, is_open FROM forms WHERE id = ? AND guild_id = ?",
                (form_id, ctx.guild.id)
            )
            
            if not form:
                return await ctx.send(f"❌ Form #{form_id} not found.", ephemeral=True)
            
            total = await db.fetchone("SELECT COUNT(*) as count FROM form_responses WHERE form_id = ?", (form_id,))
            approved = await db.fetchone("SELECT COUNT(*) as count FROM form_responses WHERE form_id = ? AND status = 'approved'", (form_id,))
            denied = await db.fetchone("SELECT COUNT(*) as count FROM form_responses WHERE form_id = ? AND status = 'denied'", (form_id,))
            pending = await db.fetchone("SELECT COUNT(*) as count FROM form_responses WHERE form_id = ? AND status = 'pending'", (form_id,))
            
            questions = await db.fetchone("SELECT COUNT(*) as count FROM form_questions WHERE form_id = ?", (form_id,))
            
            embed = discord.Embed(
                title=f"📊 Form #{form_id} Statistics",
                description=f"**{form['name']}**",
                color=Colors.PRIMARY,
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Status", value="🟢 Open" if form['is_open'] else "🔴 Closed", inline=True)
            embed.add_field(name="Questions", value=str(questions['count'] or 0), inline=True)
            embed.add_field(name="Total Responses", value=str(total['count'] or 0), inline=True)
            embed.add_field(name="✅ Approved", value=str(approved['count'] or 0), inline=True)
            embed.add_field(name="❌ Denied", value=str(denied['count'] or 0), inline=True)
            embed.add_field(name="⏳ Pending", value=str(pending['count'] or 0), inline=True)
            
            if total['count'] and total['count'] > 0:
                approval_rate = (approved['count'] or 0) / total['count'] * 100
                embed.add_field(name="Approval Rate", value=f"{approval_rate:.1f}%", inline=True)
            
            await ctx.send(embed=embed, ephemeral=True)
            
        finally:
            await db.close()


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    cog = Forms(bot)
    await bot.add_cog(cog)
    await cog._load_persistent_views()
    print("✅ Forms cog loaded")