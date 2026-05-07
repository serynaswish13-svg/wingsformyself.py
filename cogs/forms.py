import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
from datetime import datetime
import json
import asyncio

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
            "gray": discord.ButtonStyle.gray,
        }
        self.apply_button = discord.ui.Button(
            label=button_label[:80],
            style=color_map.get(button_color, discord.ButtonStyle.green),
            custom_id=f"form_apply_{form_id}"
        )
        self.apply_button.callback = self.apply_callback
        self.add_item(self.apply_button)

    async def apply_callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id=? AND is_open=1", (self.form_id,))
        if not form:
            await db.close()
            return await interaction.followup.send("This form is no longer open.", ephemeral=True)
        questions = await db.fetchall("SELECT * FROM form_questions WHERE form_id=? ORDER BY position ASC", (self.form_id,))
        await db.close()
        if not questions:
            return await interaction.followup.send("This form has no questions.", ephemeral=True)
        try:
            dm = await interaction.user.create_dm()
            await dm.send(f"**{self.form_name}**\nAnswer each question. Type `cancel` to stop.")
        except:
            return await interaction.followup.send("Enable DMs to fill out this form.", ephemeral=True)
        await interaction.followup.send("Check your DMs.", ephemeral=True)

        responses = {}
        for q in questions:
            q_embed = discord.Embed(title=f"Question {q[5]}", description=q[2], color=Colors.FORMS)
            q_type = q[3]
            if q_type == "short":
                q_embed.set_footer(text="Type your answer (max 256 chars)")
            elif q_type == "long":
                q_embed.set_footer(text="Type your answer (max 1024 chars)")
            elif q_type == "yes_no":
                q_embed.set_footer(text="Reply 'yes' or 'no'")
            elif q_type == "multiple_choice":
                options = q[4].split(",") if q[4] else []
                q_embed.add_field(name="Options", value="\n".join(f"{i+1}. {o.strip()}" for i, o in enumerate(options)))
                q_embed.set_footer(text="Type the number")
            await dm.send(embed=q_embed)
            try:
                msg = await self.bot.wait_for('message', timeout=300.0, check=lambda m: m.author == interaction.user and m.channel == dm)
                if msg.content.lower() == "cancel":
                    await dm.send("Cancelled.")
                    return
                if q_type == "yes_no":
                    responses[q[2]] = msg.content.lower() if msg.content.lower() in ("yes","no","y","n") else "Not answered"
                elif q_type == "multiple_choice":
                    try:
                        idx = int(msg.content) - 1
                        responses[q[2]] = options[idx].strip() if 0 <= idx < len(options) else "Invalid"
                    except:
                        responses[q[2]] = "Invalid"
                elif q_type == "long":
                    responses[q[2]] = msg.content[:1024]
                else:
                    responses[q[2]] = msg.content[:256]
            except asyncio.TimeoutError:
                await dm.send("Timed out. Skipping.")
                responses[q[2]] = "Timed out"

        confirm = discord.Embed(title="Confirm Submission", color=Colors.FORMS)
        for k, v in responses.items():
            confirm.add_field(name=k[:256], value=v[:1024] or "No answer", inline=False)
        confirm.set_footer(text="Reply 'submit' to confirm, 'cancel' to discard.")
        await dm.send(embed=confirm)
        try:
            final = await self.bot.wait_for('message', timeout=120.0, check=lambda m: m.author == interaction.user and m.channel == dm)
            if final.content.lower() != "submit":
                await dm.send("Discarded.")
                return
        except asyncio.TimeoutError:
            await dm.send("Timed out.")
            return

        db = Database()
        await db.execute("INSERT INTO form_responses (form_id, user_id, responses_json) VALUES (?,?,?)", (self.form_id, interaction.user.id, json.dumps(responses)))
        await db.close()
        await dm.send("Submitted.")

class Forms(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_group(name="form")
    @commands.has_permissions(manage_messages=True)
    async def form(self, ctx):
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(title="Form Commands", color=Colors.FORMS)
            embed.description = (
                "`,,form create <name>`\n"
                "`,,form question add <id> <type> <text>`\n"
                "`,,form question remove <question_id>`\n"
                "`,,form button <id> <label> [color]`\n"
                "`,,form channel <id> #channel <sticky_text>`\n"
                "`,,form logchannel <id> #channel`\n"
                "`,,form open <id>` / `,,form close <id>`\n"
                "`,,form delete <id>`\n"
                "`,,form responses <id> [@user]`\n"
                "`,,form approve <response_id> [note]`\n"
                "`,,form deny <response_id> <reason>`\n"
                "`,,form stats <id>`\n"
                "`,,form list`"
            )
            await ctx.send(embed=embed, ephemeral=True)

    @form.command(name="create")
    async def form_create(self, ctx, name: str, *, description: str = ""):
        db = Database()
        cur = await db.execute("INSERT INTO forms (guild_id,name,description,created_by) VALUES (?,?,?,?)", (ctx.guild.id, name, description, ctx.author.id))
        fid = cur.lastrowid
        await db.close()
        await ctx.send(f"Form #{fid} created. Add questions with `,,form question add {fid} <type> <text>`", ephemeral=True)

    @form.group(name="question")
    async def form_question(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("Usage: `,,form question add <form_id> <type> <text>` or `,,form question remove <id>`", ephemeral=True)

    @form_question.command(name="add")
    async def form_question_add(self, ctx, form_id: int, question_type: str, *, question_text: str):
        valid = ["short","long","yes_no","multiple_choice"]
        if question_type.lower() not in valid:
            return await ctx.send(f"Type must be: {', '.join(valid)}", ephemeral=True)
        db = Database()
        form = await db.fetch("SELECT 1 FROM forms WHERE id=? AND guild_id=?", (form_id, ctx.guild.id))
        if not form:
            await db.close()
            return await ctx.send("Form not found.", ephemeral=True)
        pos = await db.fetch("SELECT MAX(position) FROM form_questions WHERE form_id=?", (form_id,))
        pos = (pos[0] or 0) + 1
        options = None
        if question_type.lower() == "multiple_choice":
            await ctx.send("Enter options separated by commas:", ephemeral=True)
            try:
                msg = await self.bot.wait_for('message', timeout=60.0, check=lambda m: m.author==ctx.author and m.channel==ctx.channel)
                options = msg.content
            except:
                options = "Option 1, Option 2"
        await db.execute("INSERT INTO form_questions (form_id,question_text,question_type,options,position) VALUES (?,?,?,?,?)", (form_id, question_text, question_type.lower(), options, pos))
        await db.close()
        await ctx.send(f"Question {pos} added.", ephemeral=True)

    @form_question.command(name="remove")
    async def form_question_remove(self, ctx, question_id: int):
        db = Database()
        await db.execute("DELETE FROM form_questions WHERE id=?", (question_id,))
        await db.close()
        await ctx.send("Question removed.", ephemeral=True)

    @form.command(name="button")
    async def form_button(self, ctx, form_id: int, label: str, color: str = "green"):
        if color.lower() not in ("green","blue","red","gray"):
            return await ctx.send("Color: green, blue, red, gray", ephemeral=True)
        db = Database()
        await db.execute("UPDATE forms SET button_label=?, button_color=? WHERE id=? AND guild_id=?", (label, color.lower(), form_id, ctx.guild.id))
        await db.close()
        await ctx.send(f"Button set: {label} ({color})", ephemeral=True)

    @form.command(name="channel")
    async def form_channel(self, ctx, form_id: int, channel: discord.TextChannel, *, sticky_text: str = "Click below to apply"):
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id=? AND guild_id=?", (form_id, ctx.guild.id))
        if not form:
            await db.close()
            return await ctx.send("Form not found.", ephemeral=True)
        cur = await db.execute("INSERT INTO sticky_messages (guild_id,channel_id,content) VALUES (?,?,?)", (ctx.guild.id, channel.id, sticky_text))
        sid = cur.lastrowid
        await db.execute("UPDATE forms SET channel_id=?, sticky_id=? WHERE id=?", (channel.id, sid, form_id))
        await db.close()
        view = FormStartView(self.bot, form_id, form[2], form[9] or "Apply", form[11] or "green")
        await channel.send(content=sticky_text, view=view)
        await ctx.send(f"Form posted in {channel.mention}.", ephemeral=True)

    @form.command(name="logchannel")
    async def form_logchannel(self, ctx, form_id: int, channel: discord.TextChannel):
        db = Database()
        await db.execute("UPDATE forms SET log_channel_id=? WHERE id=? AND guild_id=?", (channel.id, form_id, ctx.guild.id))
        await db.close()
        await ctx.send(f"Log channel set to {channel.mention}.", ephemeral=True)

    @form.command(name="open")
    async def form_open(self, ctx, form_id: int):
        db = Database()
        await db.execute("UPDATE forms SET is_open=1 WHERE id=? AND guild_id=?", (form_id, ctx.guild.id))
        await db.close()
        await ctx.send("Form opened.", ephemeral=True)

    @form.command(name="close")
    async def form_close(self, ctx, form_id: int):
        db = Database()
        await db.execute("UPDATE forms SET is_open=0 WHERE id=? AND guild_id=?", (form_id, ctx.guild.id))
        await db.close()
        await ctx.send("Form closed.", ephemeral=True)

    @form.command(name="delete")
    async def form_delete(self, ctx, form_id: int):
        db = Database()
        await db.execute("DELETE FROM forms WHERE id=? AND guild_id=?", (form_id, ctx.guild.id))
        await db.execute("DELETE FROM form_questions WHERE form_id=?", (form_id,))
        await db.execute("DELETE FROM form_responses WHERE form_id=?", (form_id,))
        await db.close()
        await ctx.send("Form deleted.", ephemeral=True)

    @form.command(name="list")
    async def form_list(self, ctx):
        db = Database()
        forms = await db.fetchall("SELECT * FROM forms WHERE guild_id=? ORDER BY id DESC", (ctx.guild.id,))
        await db.close()
        if not forms:
            return await ctx.send("No forms.", ephemeral=True)
        embed = discord.Embed(title="Forms", color=Colors.FORMS)
        for f in forms:
            status = "Open" if f[6] else "Closed"
            embed.add_field(name=f"#{f[0]} {f[2]} [{status}]", value=f[3] or "No description", inline=False)
        await ctx.send(embed=embed, ephemeral=True)

    @form.command(name="responses")
    @commands.has_permissions(manage_messages=True)
    async def form_responses(self, ctx, form_id: int, user: discord.Member = None):
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id=?", (form_id,))
        if not form:
            await db.close()
            return await ctx.send("Form not found.", ephemeral=True)
        if user:
            rows = await db.fetchall("SELECT * FROM form_responses WHERE form_id=? AND user_id=? ORDER BY submitted_at DESC", (form_id, user.id))
        else:
            rows = await db.fetchall("SELECT * FROM form_responses WHERE form_id=? ORDER BY submitted_at DESC LIMIT 10", (form_id,))
        await db.close()
        if not rows:
            return await ctx.send("No responses yet.", ephemeral=True)
        for r in rows:
            respondent = ctx.guild.get_member(r[2])
            data = json.loads(r[3]) if isinstance(r[3], str) else r[3]
            embed = discord.Embed(title=f"Response #{r[0]} - {form[2]}", color={"pending":Colors.WARNING,"approved":Colors.SUCCESS,"denied":Colors.ERROR}.get(r[4], Colors.PRIMARY))
            embed.add_field(name="By", value=respondent.mention if respondent else f"<@{r[2]}>")
            embed.add_field(name="Status", value=r[4].upper())
            for q, a in data.items():
                embed.add_field(name=q[:256], value=a[:1024] or "No answer", inline=False)
            await ctx.send(embed=embed, ephemeral=True)

    @form.command(name="approve")
    @commands.has_permissions(manage_messages=True)
    async def form_approve(self, ctx, response_id: int, *, note: str = "Approved"):
        db = Database()
        await db.execute("UPDATE form_responses SET status='approved', reviewed_by=?, review_note=? WHERE id=?", (ctx.author.id, note, response_id))
        row = await db.fetch("SELECT user_id FROM form_responses WHERE id=?", (response_id,))
        await db.close()
        if row:
            user = self.bot.get_user(row[0])
            if user:
                try:
                    await user.send(f"Your submission was approved. Note: {note}")
                except:
                    pass
        await ctx.send(f"Response #{response_id} approved.", ephemeral=True)

    @form.command(name="deny")
    @commands.has_permissions(manage_messages=True)
    async def form_deny(self, ctx, response_id: int, *, reason: str = "Denied"):
        db = Database()
        await db.execute("UPDATE form_responses SET status='denied', reviewed_by=?, review_note=? WHERE id=?", (ctx.author.id, reason, response_id))
        row = await db.fetch("SELECT user_id FROM form_responses WHERE id=?", (response_id,))
        await db.close()
        if row:
            user = self.bot.get_user(row[0])
            if user:
                try:
                    await user.send(f"Your submission was denied. Reason: {reason}")
                except:
                    pass
        await ctx.send(f"Response #{response_id} denied.", ephemeral=True)

    @form.command(name="stats")
    async def form_stats(self, ctx, form_id: int):
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id=?", (form_id,))
        if not form:
            await db.close()
            return await ctx.send("Form not found.", ephemeral=True)
        total = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id=?", (form_id,))
        approved = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id=? AND status='approved'", (form_id,))
        denied = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id=? AND status='denied'", (form_id,))
        pending = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id=? AND status='pending'", (form_id,))
        await db.close()
        embed = discord.Embed(title=f"Stats: {form[2]}", color=Colors.FORMS)
        embed.add_field(name="Total", value=str(total[0] or 0))
        embed.add_field(name="Approved", value=str(approved[0] or 0))
        embed.add_field(name="Denied", value=str(denied[0] or 0))
        embed.add_field(name="Pending", value=str(pending[0] or 0))
        embed.add_field(name="Status", value="Open" if form[6] else "Closed")
        await ctx.send(embed=embed, ephemeral=True)

async def setup(bot):
    cog = Forms(bot)
    await bot.add_cog(cog)
    db = Database()
    active = await db.fetchall("SELECT id,name,button_label,button_color FROM forms WHERE is_open=1")
    await db.close()
    for f in active:
        bot.add_view(FormStartView(bot, f[0], f[1], f[2] or "Apply", f[3] or "green"))