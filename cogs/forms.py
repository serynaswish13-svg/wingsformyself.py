import discord
from discord.ext import commands
from discord.ui import View, Button, Modal, TextInput
from systems.database import Database
from config import Colors
from datetime import datetime
import json, asyncio

class FormStartView(discord.ui.View):
    def __init__(self, bot, form_id, form_name, button_label="Apply", button_color="green"):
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
        await interaction.response.defer(ephemeral=True)
        db = Database()
        
        form = await db.fetch("SELECT * FROM forms WHERE id=? AND is_open=1", (self.form_id,))
        if not form:
            await db.close()
            return await interaction.followup.send("```\nThis form is closed.\n```", ephemeral=True)
        
        questions = await db.fetchall("SELECT * FROM form_questions WHERE form_id=? ORDER BY position", (self.form_id,))
        await db.close()
        
        if not questions:
            return await interaction.followup.send("```\nThis form has no questions.\n```", ephemeral=True)
        
        try:
            dm = await interaction.user.create_dm()
            await dm.send(f"🍃 **{self.form_name}**\n```\nAnswer each question. Type 'cancel' to stop.\n```")
        except:
            return await interaction.followup.send("```\nPlease enable DMs to fill out this form.\n```", ephemeral=True)
        
        await interaction.followup.send("```\nCheck your DMs to complete the form.\n```", ephemeral=True)

        responses = {}
        for q in questions:
            embed = discord.Embed(
                title=f"Question {q[5]}",
                description=q[2],
                color=0x2d8a4e
            )
            qt = q[3]
            
            if qt == "short":
                embed.set_footer(text="Max 256 characters")
            elif qt == "long":
                embed.set_footer(text="Max 1024 characters")
            elif qt == "yes_no":
                embed.set_footer(text="Reply with 'yes' or 'no'")
            elif qt == "multiple_choice":
                opts = q[4].split(",") if q[4] else []
                embed.add_field(
                    name="Options",
                    value="\n".join(f"{i+1}. {o.strip()}" for i, o in enumerate(opts)),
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
                    await dm.send("```\nForm cancelled.\n```")
                    return
                
                if qt == "yes_no":
                    responses[q[2]] = msg.content.lower() if msg.content.lower() in ("yes", "no", "y", "n") else "N/A"
                elif qt == "multiple_choice":
                    try:
                        idx = int(msg.content) - 1
                        responses[q[2]] = opts[idx].strip() if 0 <= idx < len(opts) else "Invalid"
                    except:
                        responses[q[2]] = "Invalid"
                elif qt == "long":
                    responses[q[2]] = msg.content[:1024]
                else:
                    responses[q[2]] = msg.content[:256]
                    
            except asyncio.TimeoutError:
                await dm.send("```\nTimed out. Skipping question.\n```")
                responses[q[2]] = "Timed out"

        confirm = discord.Embed(title="🍃 Confirm Submission", color=0x2d8a4e)
        for k, v in responses.items():
            confirm.add_field(name=k[:256], value=v[:1024] or "N/A", inline=False)
        confirm.set_footer(text="Reply with 'submit' or 'cancel'")
        await dm.send(embed=confirm)
        
        try:
            final = await self.bot.wait_for(
                'message',
                timeout=120.0,
                check=lambda m: m.author == interaction.user and m.channel == dm
            )
            if final.content.lower() != "submit":
                await dm.send("```\nForm discarded.\n```")
                return
        except asyncio.TimeoutError:
            await dm.send("```\nTimed out. Form not submitted.\n```")
            return

        db = Database()
        await db.execute(
            "INSERT INTO form_responses (form_id, user_id, responses_json) VALUES (?,?,?)",
            (self.form_id, interaction.user.id, json.dumps(responses))
        )
        await db.close()
        await dm.send("```\nForm submitted successfully!\n```")


class Forms(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="form")
    @commands.has_permissions(manage_messages=True)
    async def form(self, ctx):
        """Form management commands"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="🍃 Form Commands",
                description="```\n,,form create <name> [description]\n,,form question add <fid> <type> <text>\n,,form question remove <qid>\n,,form button <fid> <label> [color]\n,,form channel <fid> #channel [sticky_text]\n,,form logchannel <fid> #channel\n,,form open/close <fid>\n,,form delete <fid>\n,,form list\n,,form responses <fid> [@user]\n,,form approve/deny <rid> [reason]\n,,form stats <fid>\n```\n\nQuestion types: short, long, yes_no, multiple_choice",
                color=0x2d8a4e
            )
            await ctx.send(embed=embed, ephemeral=True)

    @form.command(name="create")
    async def f_create(self, ctx, name: str, *, desc: str = ""):
        """Create a new form"""
        db = Database()
        cur = await db.execute(
            "INSERT INTO forms (guild_id, name, description, created_by) VALUES (?,?,?,?)",
            (ctx.guild.id, name, desc, ctx.author.id)
        )
        fid = cur.lastrowid
        await db.close()
        await ctx.send(f"Form #{fid} created.\nUse `,,form question add {fid} <type> <text>` to add questions.", ephemeral=True)

    @form.group(name="question")
    async def f_question(self, ctx):
        """Manage form questions"""
        if ctx.invoked_subcommand is None:
            await ctx.send("```\n,,form question add <fid> <type> <text>\n,,form question remove <qid>\n```", ephemeral=True)

    @f_question.command(name="add")
    async def fq_add(self, ctx, fid: int, qtype: str, *, text: str):
        """Add a question to a form"""
        valid_types = ["short", "long", "yes_no", "multiple_choice"]
        if qtype.lower() not in valid_types:
            return await ctx.send(f"Type must be: {', '.join(valid_types)}", ephemeral=True)
        
        db = Database()
        
        # Check if form exists
        form = await db.fetch("SELECT 1 FROM forms WHERE id=? AND guild_id=?", (fid, ctx.guild.id))
        if not form:
            await db.close()
            return await ctx.send(f"Form #{fid} not found.", ephemeral=True)
        
        # Get next position
        pos_result = await db.fetch("SELECT MAX(position) FROM form_questions WHERE form_id=?", (fid,))
        pos = (pos_result[0] or 0) + 1
        
        # Handle multiple choice options
        opts = None
        if qtype.lower() == "multiple_choice":
            await ctx.send("```\nEnter options separated by commas:\n```", ephemeral=True)
            try:
                opts_msg = await self.bot.wait_for(
                    'message',
                    timeout=60,
                    check=lambda m: m.author == ctx.author and m.channel == ctx.channel
                )
                opts = opts_msg.content
            except asyncio.TimeoutError:
                opts = "Option 1, Option 2"
        
        await db.execute(
            "INSERT INTO form_questions (form_id, question_text, question_type, options, position) VALUES (?,?,?,?,?)",
            (fid, text, qtype.lower(), opts, pos)
        )
        await db.close()
        await ctx.send(f"Question {pos} added to form #{fid}.", ephemeral=True)

    @f_question.command(name="remove")
    async def fq_remove(self, ctx, qid: int):
        """Remove a question from a form"""
        db = Database()
        await db.execute("DELETE FROM form_questions WHERE id=?", (qid,))
        await db.close()
        await ctx.send(f"Question #{qid} removed.", ephemeral=True)

    @form.command(name="button")
    async def f_button(self, ctx, fid: int, label: str, color: str = "green"):
        """Customize the apply button"""
        valid_colors = ["green", "blue", "red", "gray"]
        if color.lower() not in valid_colors:
            return await ctx.send(f"Color must be: {', '.join(valid_colors)}", ephemeral=True)
        
        db = Database()
        await db.execute(
            "UPDATE forms SET button_label=?, button_color=? WHERE id=? AND guild_id=?",
            (label, color.lower(), fid, ctx.guild.id)
        )
        await db.close()
        await ctx.send(f"Button set: '{label}' ({color})", ephemeral=True)

    @form.command(name="channel")
    async def f_channel(self, ctx, fid: int, channel: discord.TextChannel, *, text: str = "Click below to apply"):
        """Set the channel where the form will be posted"""
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id=? AND guild_id=?", (fid, ctx.guild.id))
        
        if not form:
            await db.close()
            return await ctx.send(f"Form #{fid} not found.", ephemeral=True)
        
        # Create sticky message
        cur = await db.execute(
            "INSERT INTO sticky_messages (guild_id, channel_id, content) VALUES (?,?,?)",
            (ctx.guild.id, channel.id, text)
        )
        sid = cur.lastrowid
        
        await db.execute(
            "UPDATE forms SET channel_id=?, sticky_id=? WHERE id=?",
            (channel.id, sid, fid)
        )
        await db.close()
        
        # Send the form
        view = FormStartView(self.bot, fid, form[2], form[9] or "Apply", form[11] or "green")
        await channel.send(content=text, view=view)
        await ctx.send(f"Form posted in {channel.mention}", ephemeral=True)

    @form.command(name="logchannel")
    async def f_logchannel(self, ctx, fid: int, channel: discord.TextChannel):
        """Set the log channel for form responses"""
        db = Database()
        await db.execute(
            "UPDATE forms SET log_channel_id=? WHERE id=? AND guild_id=?",
            (channel.id, fid, ctx.guild.id)
        )
        await db.close()
        await ctx.send(f"Log channel set to {channel.mention}", ephemeral=True)

    @form.command(name="open")
    async def f_open(self, ctx, fid: int):
        """Open a form for submissions"""
        db = Database()
        await db.execute("UPDATE forms SET is_open=1 WHERE id=? AND guild_id=?", (fid, ctx.guild.id))
        await db.close()
        await ctx.send(f"Form #{fid} is now open.", ephemeral=True)

    @form.command(name="close")
    async def f_close(self, ctx, fid: int):
        """Close a form"""
        db = Database()
        await db.execute("UPDATE forms SET is_open=0 WHERE id=? AND guild_id=?", (fid, ctx.guild.id))
        await db.close()
        await ctx.send(f"Form #{fid} is now closed.", ephemeral=True)

    @form.command(name="delete")
    async def f_delete(self, ctx, fid: int):
        """Delete a form and all its data"""
        db = Database()
        await db.execute("DELETE FROM forms WHERE id=? AND guild_id=?", (fid, ctx.guild.id))
        await db.execute("DELETE FROM form_questions WHERE form_id=?", (fid,))
        await db.execute("DELETE FROM form_responses WHERE form_id=?", (fid,))
        await db.close()
        await ctx.send(f"Form #{fid} deleted.", ephemeral=True)

    @form.command(name="list")
    async def f_list(self, ctx):
        """List all forms in the server"""
        db = Database()
        forms = await db.fetchall("SELECT * FROM forms WHERE guild_id=? ORDER BY id DESC", (ctx.guild.id,))
        await db.close()
        
        if not forms:
            return await ctx.send("```\nNo forms found.\n```", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Forms", color=0x2d8a4e)
        for f in forms:
            status = "Open" if f[6] else "Closed"
            embed.add_field(
                name=f"#{f[0]} - {f[2]} [{status}]",
                value=f"```\n{f[3] or 'No description'}\n```",
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)

    @form.command(name="responses")
    @commands.has_permissions(manage_messages=True)
    async def f_responses(self, ctx, fid: int, user: discord.Member = None):
        """View form responses"""
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id=?", (fid,))
        
        if not form:
            await db.close()
            return await ctx.send(f"Form #{fid} not found.", ephemeral=True)
        
        if user:
            rows = await db.fetchall(
                "SELECT * FROM form_responses WHERE form_id=? AND user_id=? ORDER BY submitted_at DESC",
                (fid, user.id)
            )
        else:
            rows = await db.fetchall(
                "SELECT * FROM form_responses WHERE form_id=? ORDER BY submitted_at DESC LIMIT 10",
                (fid,)
            )
        
        await db.close()
        
        if not rows:
            return await ctx.send("```\nNo responses found.\n```", ephemeral=True)
        
        for r in rows:
            data = json.loads(r[3]) if isinstance(r[3], str) else r[3]
            status_color = {
                "pending": Colors.WARNING,
                "approved": Colors.SUCCESS,
                "denied": Colors.ERROR
            }.get(r[4], Colors.PRIMARY)
            
            embed = discord.Embed(
                title=f"Response #{r[0]} - {form[2]}",
                color=status_color,
                timestamp=datetime.utcnow()
            )
            respondent = ctx.guild.get_member(r[2])
            embed.add_field(name="Submitted By", value=respondent.mention if respondent else f"<@{r[2]}>", inline=True)
            embed.add_field(name="Status", value=r[4].upper(), inline=True)
            
            for q, a in data.items():
                embed.add_field(name=q[:256], value=a[:1024] or "N/A", inline=False)
            
            await ctx.send(embed=embed, ephemeral=True)

    @form.command(name="approve")
    @commands.has_permissions(manage_messages=True)
    async def f_approve(self, ctx, rid: int, *, note: str = "Approved"):
        """Approve a form response"""
        db = Database()
        await db.execute(
            "UPDATE form_responses SET status='approved', reviewed_by=?, review_note=? WHERE id=?",
            (ctx.author.id, note, rid)
        )
        row = await db.fetch("SELECT user_id FROM form_responses WHERE id=?", (rid,))
        await db.close()
        
        if row:
            user = self.bot.get_user(row[0])
            if user:
                try:
                    await user.send(f"🍃 Your form response has been approved.\nNote: {note}")
                except:
                    pass
        
        await ctx.send(f"Response #{rid} approved.", ephemeral=True)

    @form.command(name="deny")
    @commands.has_permissions(manage_messages=True)
    async def f_deny(self, ctx, rid: int, *, reason: str = "Denied"):
        """Deny a form response"""
        db = Database()
        await db.execute(
            "UPDATE form_responses SET status='denied', reviewed_by=?, review_note=? WHERE id=?",
            (ctx.author.id, reason, rid)
        )
        row = await db.fetch("SELECT user_id FROM form_responses WHERE id=?", (rid,))
        await db.close()
        
        if row:
            user = self.bot.get_user(row[0])
            if user:
                try:
                    await user.send(f"Your form response has been denied.\nReason: {reason}")
                except:
                    pass
        
        await ctx.send(f"Response #{rid} denied.", ephemeral=True)

    @form.command(name="stats")
    async def f_stats(self, ctx, fid: int):
        """Show statistics for a form"""
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id=?", (fid,))
        
        if not form:
            await db.close()
            return await ctx.send(f"Form #{fid} not found.", ephemeral=True)
        
        total = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id=?", (fid,))
        approved = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id=? AND status='approved'", (fid,))
        denied = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id=? AND status='denied'", (fid,))
        pending = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id=? AND status='pending'", (fid,))
        
        questions = await db.fetch("SELECT COUNT(*) FROM form_questions WHERE form_id=?", (fid,))
        
        await db.close()
        
        embed = discord.Embed(title=f"🍃 Form #{fid} Stats", color=0x2d8a4e)
        embed.add_field(name="Name", value=form[2], inline=False)
        embed.add_field(name="Status", value="Open" if form[6] else "Closed", inline=True)
        embed.add_field(name="Questions", value=str(questions[0] or 0), inline=True)
        embed.add_field(name="Total Responses", value=str(total[0] or 0), inline=True)
        embed.add_field(name="Approved", value=str(approved[0] or 0), inline=True)
        embed.add_field(name="Denied", value=str(denied[0] or 0), inline=True)
        embed.add_field(name="Pending", value=str(pending[0] or 0), inline=True)
        
        await ctx.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Forms(bot))
    
    # Load persistent views for open forms
    db = Database()
    open_forms = await db.fetchall("SELECT id, name, button_label, button_color FROM forms WHERE is_open=1")
    for f in open_forms:
        bot.add_view(FormStartView(bot, f[0], f[1], f[2] or "Apply", f[3] or "green"))
    await db.close()