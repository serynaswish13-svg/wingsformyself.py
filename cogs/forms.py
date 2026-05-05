import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from utils.checks import has_fake_permission
from utils.formatters import paginate_list
from config import Colors, Emojis
from datetime import datetime
import json

class FormStartView(discord.ui.View):
    def __init__(self, bot, form_id, form_name):
        super().__init__(timeout=None)
        self.bot = bot
        self.form_id = form_id
        self.form_name = form_name

    @discord.ui.button(label="📝 Apply", style=discord.ButtonStyle.green, custom_id="form_apply")
    async def apply_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)
        
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id = ? AND is_open = 1", (self.form_id,))
        
        if not form:
            await db.close()
            await interaction.followup.send("This form is no longer open.", ephemeral=True)
            return
        
        questions = await db.fetchall(
            "SELECT * FROM form_questions WHERE form_id = ? ORDER BY position ASC",
            (self.form_id,)
        )
        await db.close()
        
        if not questions:
            await interaction.followup.send("This form has no questions.", ephemeral=True)
            return
        
        # Start form wizard in DMs
        try:
            dm_channel = await interaction.user.create_dm()
            await dm_channel.send(embed=EmbedBuilder.info(
                f"📝 Form: {self.form_name}",
                "Answer the following questions. Type `cancel` to cancel.\n\n"
                "You have 5 minutes to answer each question."
            ))
            await interaction.followup.send("📬 Check your DMs to continue!", ephemeral=True)
        except:
            await interaction.followup.send("❌ I can't DM you! Enable DMs and try again.", ephemeral=True)
            return
        
        responses = {}
        
        for question in questions:
            q_embed = discord.Embed(
                title=f"Question {question[5]}",
                description=f"**{question[2]}**",
                color=Colors.FORMS
            )
            
            q_type = question[3]
            if q_type == "short":
                q_embed.set_footer(text="Type your answer (max 256 chars)")
            elif q_type == "long":
                q_embed.set_footer(text="Type your answer (max 1024 chars). Say 'done' on a new line to submit.")
            elif q_type == "yes_no":
                q_embed.set_footer(text="Reply with 'yes' or 'no'")
            elif q_type == "multiple_choice":
                options = question[4].split(",") if question[4] else []
                option_text = "\n".join([f"{i+1}. {opt.strip()}" for i, opt in enumerate(options)])
                q_embed.add_field(name="Options", value=option_text)
                q_embed.set_footer(text="Type the number of your choice")
            
            await dm_channel.send(embed=q_embed)
            
            try:
                msg = await self.bot.wait_for(
                    'message',
                    timeout=300.0,
                    check=lambda m: m.author == interaction.user and m.channel == dm_channel
                )
                
                if msg.content.lower() == "cancel":
                    await dm_channel.send(embed=EmbedBuilder.warning("Cancelled", "Form submission cancelled."))
                    return
                
                if q_type == "yes_no":
                    if msg.content.lower() not in ["yes", "no", "y", "n"]:
                        await dm_channel.send("Please reply with 'yes' or 'no'. Skipping...")
                        responses[question[2]] = "Not answered"
                        continue
                    responses[question[2]] = msg.content.lower()
                
                elif q_type == "multiple_choice":
                    options = question[4].split(",") if question[4] else []
                    try:
                        choice = int(msg.content)
                        if 1 <= choice <= len(options):
                            responses[question[2]] = options[choice - 1].strip()
                        else:
                            responses[question[2]] = "Invalid choice"
                    except:
                        responses[question[2]] = "Invalid choice"
                
                elif q_type == "long":
                    responses[question[2]] = msg.content[:1024]
                
                else:  # short
                    responses[question[2]] = msg.content[:256]
                
            except asyncio.TimeoutError:
                await dm_channel.send("⏰ Time's up for that question. Skipping...")
                responses[question[2]] = "Timed out"
        
        # Confirmation
        confirmation = EmbedBuilder.info("Confirm Submission", "Your responses:\n\n")
        for q, a in responses.items():
            confirmation.add_field(name=q, value=a[:1024], inline=False)
        
        confirmation.set_footer(text="Reply 'submit' to confirm or 'cancel' to discard")
        await dm_channel.send(embed=confirmation)
        
        try:
            confirm_msg = await self.bot.wait_for(
                'message',
                timeout=120.0,
                check=lambda m: m.author == interaction.user and m.channel == dm_channel
            )
            
            if confirm_msg.content.lower() != "submit":
                await dm_channel.send(embed=EmbedBuilder.warning("Discarded", "Form submission discarded."))
                return
        except asyncio.TimeoutError:
            await dm_channel.send("⏰ Timed out. Submission cancelled.")
            return
        
        # Save responses
        db = Database()
        await db.execute(
            "INSERT INTO form_responses (form_id, user_id, responses_json) VALUES (?, ?, ?)",
            (self.form_id, interaction.user.id, json.dumps(responses))
        )
        await db.close()
        
        # Log to form channel
        form = await Database().fetch("SELECT * FROM forms WHERE id = ?", (self.form_id,))
        await Database().close()
        
        if form and form[4]:  # log_channel_id
            response_id = await self.bot.logging.log_form_submission(
                interaction.guild, self.form_name, interaction.user, responses, form[4]
            )
        
        await dm_channel.send(embed=EmbedBuilder.success("Submitted!", "Your form has been submitted successfully!"))


class Forms(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="form", description="Manage forms")
    @commands.has_permissions(manage_messages=True)
    async def form(self, ctx: commands.Context):
        if ctx.invoked_subcommand is None:
            await ctx.send(embed=EmbedBuilder.error("Usage", "`,,form create/question/channel/open/close/delete/responses/approve/deny/stats`"), ephemeral=True)

    @form.command(name="create", description="Create a new form")
    async def form_create(self, ctx: commands.Context, name: str, *, description: str = ""):
        db = Database()
        cursor = await db.execute(
            "INSERT INTO forms (guild_id, name, description, created_by) VALUES (?, ?, ?, ?)",
            (ctx.guild.id, name, description, ctx.author.id)
        )
        form_id = cursor.lastrowid
        await db.close()
        
        embed = EmbedBuilder.success("Form Created",
            f"**Form #{form_id}: {name}**\n\n"
            f"Next steps:\n"
            f"1. `,,form question add {form_id} <question> <type>`\n"
            f"2. `,,form channel {form_id} <channel> <sticky_message>`\n"
            f"3. `,,form open {form_id}`")
        await ctx.send(embed=embed, ephemeral=True)

    @form.group(name="question", description="Manage form questions")
    async def form_question(self, ctx: commands.Context):
        if ctx.invoked_subcommand is None:
            await ctx.send(embed=EmbedBuilder.error("Usage", "`,,form question add/remove`"), ephemeral=True)

    @form_question.command(name="add", description="Add a question to a form")
    async def form_question_add(self, ctx: commands.Context, form_id: int, question_type: str, *, question_text: str):
        valid_types = ["short", "long", "yes_no", "multiple_choice"]
        if question_type.lower() not in valid_types:
            await ctx.send(embed=EmbedBuilder.error("Invalid Type", f"Types: {', '.join(valid_types)}"), ephemeral=True)
            return
        
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id = ? AND guild_id = ?", (form_id, ctx.guild.id))
        
        if not form:
            await db.close()
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No form #{form_id}."), ephemeral=True)
            return
        
        # Get next position
        max_pos = await db.fetch("SELECT MAX(position) FROM form_questions WHERE form_id = ?", (form_id,))
        position = (max_pos[0] or 0) + 1
        
        options = None
        if question_type.lower() == "multiple_choice":
            await ctx.send("Enter options separated by commas:", ephemeral=True)
            try:
                msg = await self.bot.wait_for('message', timeout=60.0, check=lambda m: m.author == ctx.author and m.channel == ctx.channel)
                options = msg.content
            except:
                options = "Option 1, Option 2"
        
        await db.execute(
            "INSERT INTO form_questions (form_id, question_text, question_type, options, position) VALUES (?, ?, ?, ?, ?)",
            (form_id, question_text, question_type.lower(), options, position)
        )
        await db.close()
        
        await ctx.send(embed=EmbedBuilder.success("Question Added", f"Q{position}: {question_text} ({question_type})"), ephemeral=True)

    @form_question.command(name="remove", description="Remove a question from a form")
    async def form_question_remove(self, ctx: commands.Context, question_id: int):
        db = Database()
        await db.execute("DELETE FROM form_questions WHERE id = ?", (question_id,))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Removed", f"Question #{question_id} deleted."), ephemeral=True)

    @form.command(name="channel", description="Set where the form is posted (as sticky)")
    async def form_channel(self, ctx: commands.Context, form_id: int, channel: discord.TextChannel, *, sticky_message: str = None):
        if not sticky_message:
            sticky_message = "📝 **Click Apply to submit a form!**"
        
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id = ? AND guild_id = ?", (form_id, ctx.guild.id))
        
        if not form:
            await db.close()
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No form #{form_id}."), ephemeral=True)
            return
        
        # Create a sticky message for the form
        sticky_cursor = await db.execute(
            "INSERT INTO sticky_messages (guild_id, channel_id, content) VALUES (?, ?, ?)",
            (ctx.guild.id, channel.id, sticky_message)
        )
        sticky_id = sticky_cursor.lastrowid
        
        await db.execute(
            "UPDATE forms SET channel_id = ?, sticky_id = ? WHERE id = ?",
            (channel.id, sticky_id, form_id)
        )
        await db.close()
        
        # Post the form button
        view = FormStartView(self.bot, form_id, form[2])
        try:
            msg = await channel.send(content=sticky_message, view=view)
            # Register persistent view
            self.bot.add_view(view)
        except:
            pass
        
        await ctx.send(embed=EmbedBuilder.success("Channel Set", f"Form #{form_id} posted in {channel.mention}"), ephemeral=True)

    @form.command(name="logchannel", description="Set where form responses are logged")
    async def form_logchannel(self, ctx: commands.Context, form_id: int, channel: discord.TextChannel):
        db = Database()
        await db.execute("UPDATE forms SET log_channel_id = ? WHERE id = ? AND guild_id = ?", (channel.id, form_id, ctx.guild.id))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Log Channel Set", f"Responses → {channel.mention}"), ephemeral=True)

    @form.command(name="open", description="Open a form for submissions")
    async def form_open(self, ctx: commands.Context, form_id: int):
        db = Database()
        await db.execute("UPDATE forms SET is_open = 1 WHERE id = ? AND guild_id = ?", (form_id, ctx.guild.id))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Opened", f"Form #{form_id} is now open!"), ephemeral=True)

    @form.command(name="close", description="Close a form")
    async def form_close(self, ctx: commands.Context, form_id: int):
        db = Database()
        await db.execute("UPDATE forms SET is_open = 0 WHERE id = ? AND guild_id = ?", (form_id, ctx.guild.id))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Closed", f"Form #{form_id} is now closed."), ephemeral=True)

    @form.command(name="delete", description="Delete a form")
    async def form_delete(self, ctx: commands.Context, form_id: int):
        db = Database()
        await db.execute("DELETE FROM forms WHERE id = ? AND guild_id = ?", (form_id, ctx.guild.id))
        await db.execute("DELETE FROM form_questions WHERE form_id = ?", (form_id,))
        await db.execute("DELETE FROM form_responses WHERE form_id = ?", (form_id,))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Deleted", f"Form #{form_id} deleted."), ephemeral=True)

    @form.command(name="responses", description="View form responses")
    @commands.has_permissions(manage_messages=True)
    async def form_responses(self, ctx: commands.Context, form_id: int, user: discord.Member = None):
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id = ? AND guild_id = ?", (form_id, ctx.guild.id))
        
        if not form:
            await db.close()
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No form #{form_id}."), ephemeral=True)
            return
        
        if user:
            responses = await db.fetchall(
                "SELECT * FROM form_responses WHERE form_id = ? AND user_id = ? ORDER BY submitted_at DESC",
                (form_id, user.id)
            )
        else:
            responses = await db.fetchall(
                "SELECT * FROM form_responses WHERE form_id = ? ORDER BY submitted_at DESC LIMIT 10",
                (form_id,)
            )
        await db.close()
        
        if not responses:
            await ctx.send(embed=EmbedBuilder.info("No Responses", "No submissions yet."), ephemeral=True)
            return
        
        for response in responses:
            respondent = ctx.guild.get_member(response[2])
            resp_data = json.loads(response[3]) if isinstance(response[3], str) else response[3]
            status = response[4]
            
            embed = discord.Embed(
                title=f"📝 Response #{response[0]} — {form[2]}",
                color={"pending": Colors.WARNING, "approved": Colors.SUCCESS, "denied": Colors.ERROR}.get(status, Colors.PRIMARY),
                timestamp=datetime.fromisoformat(response[5]) if isinstance(response[5], str) else response[5]
            )
            embed.add_field(name="Submitted By", value=respondent.mention if respondent else f"<@{response[2]}>", inline=True)
            embed.add_field(name="Status", value=status.upper(), inline=True)
            
            for q, a in resp_data.items():
                embed.add_field(name=q, value=a[:1024] if a else "No answer", inline=False)
            
            embed.set_footer(text=f"Response ID: {response[0]}")
            await ctx.send(embed=embed, ephemeral=True)

    @form.command(name="approve", description="Approve a form response")
    @commands.has_permissions(manage_messages=True)
    async def form_approve(self, ctx: commands.Context, response_id: int, *, note: str = "Approved"):
        db = Database()
        await db.execute(
            "UPDATE form_responses SET status = 'approved', reviewed_by = ?, review_note = ? WHERE id = ?",
            (ctx.author.id, note, response_id)
        )
        response = await db.fetch("SELECT * FROM form_responses WHERE id = ?", (response_id,))
        await db.close()
        
        if response:
            user = self.bot.get_user(response[2])
            if user:
                try:
                    await user.send(embed=EmbedBuilder.success("Form Approved!", f"Your submission was approved!\nNote: {note}"))
                except:
                    pass
        
        await ctx.send(embed=EmbedBuilder.success("Approved", f"Response #{response_id} approved."), ephemeral=True)

    @form.command(name="deny", description="Deny a form response")
    @commands.has_permissions(manage_messages=True)
    async def form_deny(self, ctx: commands.Context, response_id: int, *, reason: str = "Denied"):
        db = Database()
        await db.execute(
            "UPDATE form_responses SET status = 'denied', reviewed_by = ?, review_note = ? WHERE id = ?",
            (ctx.author.id, reason, response_id)
        )
        response = await db.fetch("SELECT * FROM form_responses WHERE id = ?", (response_id,))
        await db.close()
        
        if response:
            user = self.bot.get_user(response[2])
            if user:
                try:
                    await user.send(embed=EmbedBuilder.error("Form Denied", f"Your submission was denied.\nReason: {reason}"))
                except:
                    pass
        
        await ctx.send(embed=EmbedBuilder.success("Denied", f"Response #{response_id} denied."), ephemeral=True)

    @form.command(name="stats", description="View form statistics")
    async def form_stats(self, ctx: commands.Context, form_id: int):
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id = ? AND guild_id = ?", (form_id, ctx.guild.id))
        
        if not form:
            await db.close()
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No form #{form_id}."), ephemeral=True)
            return
        
        total = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id = ?", (form_id,))
        approved = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id = ? AND status = 'approved'", (form_id,))
        denied = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id = ? AND status = 'denied'", (form_id,))
        pending = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id = ? AND status = 'pending'", (form_id,))
        await db.close()
        
        embed = discord.Embed(title=f"📊 Form Stats: {form[2]}", color=Colors.FORMS)
        embed.add_field(name="Total Responses", value=str(total[0] if total else 0), inline=True)
        embed.add_field(name="Approved", value=str(approved[0] if approved else 0), inline=True)
        embed.add_field(name="Denied", value=str(denied[0] if denied else 0), inline=True)
        embed.add_field(name="Pending", value=str(pending[0] if pending else 0), inline=True)
        embed.add_field(name="Status", value="✅ Open" if form[6] else "❌ Closed", inline=True)
        
        await ctx.send(embed=embed, ephemeral=True)

async def setup(bot):
    cog = Forms(bot)
    await bot.add_cog(cog)
    # Register persistent views for forms
    # Load active forms and re-register their views
    db = Database()
    active_forms = await db.fetchall("SELECT id, name FROM forms WHERE is_open = 1")
    await db.close()
    for form in active_forms:
        bot.add_view(FormStartView(bot, form[0], form[1]))