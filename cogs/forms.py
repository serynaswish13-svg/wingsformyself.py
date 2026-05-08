import discord
from discord.ext import commands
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
        color_map = {"green": discord.ButtonStyle.green, "blue": discord.ButtonStyle.blurple, "red": discord.ButtonStyle.red, "gray": discord.ButtonStyle.gray}
        self.apply_button = discord.ui.Button(label=button_label[:80], style=color_map.get(button_color, discord.ButtonStyle.green), custom_id=f"form_{form_id}")
        self.apply_button.callback = self.apply_callback
        self.add_item(self.apply_button)

    async def apply_callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id=? AND is_open=1", (self.form_id,))
        if not form: await db.close(); return await interaction.followup.send("Form closed.", ephemeral=True)
        questions = await db.fetchall("SELECT * FROM form_questions WHERE form_id=? ORDER BY position", (self.form_id,))
        await db.close()
        if not questions: return await interaction.followup.send("No questions.", ephemeral=True)
        try:
            dm = await interaction.user.create_dm()
            await dm.send(f"🍃 **{self.form_name}**\nAnswer each question. Type `cancel` to stop.")
        except:
            return await interaction.followup.send("Enable DMs.", ephemeral=True)
        await interaction.followup.send("Check your DMs.", ephemeral=True)

        responses = {}
        for q in questions:
            embed = discord.Embed(title=f"Q{q[5]}", description=q[2], color=Colors.FORMS)
            qt = q[3]
            if qt == "short": embed.set_footer(text="Max 256 chars")
            elif qt == "long": embed.set_footer(text="Max 1024 chars")
            elif qt == "yes_no": embed.set_footer(text="yes or no")
            elif qt == "multiple_choice":
                opts = q[4].split(",") if q[4] else []
                embed.add_field(name="Options", value="\n".join(f"{i+1}. {o.strip()}" for i,o in enumerate(opts)))
                embed.set_footer(text="Type the number")
            await dm.send(embed=embed)
            try:
                msg = await self.bot.wait_for('message', timeout=300.0, check=lambda m: m.author==interaction.user and m.channel==dm)
                if msg.content.lower()=="cancel": await dm.send("Cancelled."); return
                if qt=="yes_no": responses[q[2]] = msg.content.lower() if msg.content.lower() in ("yes","no","y","n") else "N/A"
                elif qt=="multiple_choice":
                    try:
                        idx = int(msg.content)-1
                        responses[q[2]] = opts[idx].strip() if 0<=idx<len(opts) else "Invalid"
                    except: responses[q[2]] = "Invalid"
                elif qt=="long": responses[q[2]] = msg.content[:1024]
                else: responses[q[2]] = msg.content[:256]
            except asyncio.TimeoutError:
                await dm.send("Timed out."); responses[q[2]] = "Timed out"

        confirm = discord.Embed(title="🍃 Confirm", color=Colors.FORMS)
        for k,v in responses.items(): confirm.add_field(name=k[:256], value=v[:1024] or "N/A", inline=False)
        confirm.set_footer(text="Reply 'submit' or 'cancel'")
        await dm.send(embed=confirm)
        try:
            final = await self.bot.wait_for('message', timeout=120.0, check=lambda m: m.author==interaction.user and m.channel==dm)
            if final.content.lower()!="submit": await dm.send("Discarded."); return
        except asyncio.TimeoutError: await dm.send("Timed out."); return

        db = Database()
        await db.execute("INSERT INTO form_responses (form_id,user_id,responses_json) VALUES (?,?,?)", (self.form_id, interaction.user.id, json.dumps(responses)))
        await db.close()
        await dm.send("🍃 Submitted!")

class Forms(commands.Cog):
    def __init__(self, bot): self.bot = bot

    @commands.hybrid_group(name="form")
    @commands.has_permissions(manage_messages=True)
    async def form(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("🍃 `,,form create|question|button|channel|logchannel|open|close|delete|list|responses|approve|deny|stats`", ephemeral=True)

    @form.command(name="create")
    async def f_create(self, ctx, name: str, *, desc: str=""):
        db = Database()
        cur = await db.execute("INSERT INTO forms (guild_id,name,description,created_by) VALUES (?,?,?,?)", (ctx.guild.id, name, desc, ctx.author.id))
        fid = cur.lastrowid; await db.close()
        await ctx.send(f"🍃 Form #{fid} created. Add questions: `,,form question add {fid} <type> <text>`", ephemeral=True)

    @form.group(name="question")
    async def f_question(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("`,,form question add <fid> <type> <text>` | `,,form question remove <qid>`", ephemeral=True)

    @f_question.command(name="add")
    async def fq_add(self, ctx, fid: int, qtype: str, *, text: str):
        if qtype.lower() not in ("short","long","yes_no","multiple_choice"):
            return await ctx.send("Types: short, long, yes_no, multiple_choice", ephemeral=True)
        db = Database()
        if not await db.fetch("SELECT 1 FROM forms WHERE id=? AND guild_id=?", (fid, ctx.guild.id)):
            await db.close(); return await ctx.send("Form not found.", ephemeral=True)
        pos = (await db.fetch("SELECT MAX(position) FROM form_questions WHERE form_id=?", (fid,)))[0] or 0
        pos += 1
        opts = None
        if qtype.lower()=="multiple_choice":
            await ctx.send("Options (comma separated):", ephemeral=True)
            try: opts = (await self.bot.wait_for('message', timeout=60, check=lambda m: m.author==ctx.author and m.channel==ctx.channel)).content
            except: opts = "Option 1, Option 2"
        await db.execute("INSERT INTO form_questions (form_id,question_text,question_type,options,position) VALUES (?,?,?,?,?)", (fid, text, qtype.lower(), opts, pos))
        await db.close()
        await ctx.send(f"Q{pos} added.", ephemeral=True)

    @f_question.command(name="remove")
    async def fq_remove(self, ctx, qid: int):
        db = Database(); await db.execute("DELETE FROM form_questions WHERE id=?", (qid,)); await db.close()
        await ctx.send("Question removed.", ephemeral=True)

    @form.command(name="button")
    async def f_button(self, ctx, fid: int, label: str, color: str="green"):
        if color.lower() not in ("green","blue","red","gray"): return await ctx.send("Colors: green, blue, red, gray", ephemeral=True)
        db = Database(); await db.execute("UPDATE forms SET button_label=?, button_color=? WHERE id=? AND guild_id=?", (label, color.lower(), fid, ctx.guild.id)); await db.close()
        await ctx.send(f"Button: {label} ({color})", ephemeral=True)

    @form.command(name="channel")
    async def f_channel(self, ctx, fid: int, channel: discord.TextChannel, *, text: str="Click below to apply"):
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id=? AND guild_id=?", (fid, ctx.guild.id))
        if not form: await db.close(); return await ctx.send("Form not found.", ephemeral=True)
        cur = await db.execute("INSERT INTO sticky_messages (guild_id,channel_id,content) VALUES (?,?,?)", (ctx.guild.id, channel.id, text))
        sid = cur.lastrowid
        await db.execute("UPDATE forms SET channel_id=?, sticky_id=? WHERE id=?", (channel.id, sid, fid))
        await db.close()
        await channel.send(content=text, view=FormStartView(self.bot, fid, form[2], form[9] or "Apply", form[11] or "green"))
        await ctx.send(f"Posted in {channel.mention}.", ephemeral=True)

    @form.command(name="logchannel")
    async def f_logchannel(self, ctx, fid: int, channel: discord.TextChannel):
        db = Database(); await db.execute("UPDATE forms SET log_channel_id=? WHERE id=? AND guild_id=?", (channel.id, fid, ctx.guild.id)); await db.close()
        await ctx.send(f"Log channel → {channel.mention}", ephemeral=True)

    @form.command(name="open")
    async def f_open(self, ctx, fid: int):
        db = Database(); await db.execute("UPDATE forms SET is_open=1 WHERE id=? AND guild_id=?", (fid, ctx.guild.id)); await db.close()
        await ctx.send("🍃 Form opened.", ephemeral=True)

    @form.command(name="close")
    async def f_close(self, ctx, fid: int):
        db = Database(); await db.execute("UPDATE forms SET is_open=0 WHERE id=? AND guild_id=?", (fid, ctx.guild.id)); await db.close()
        await ctx.send("Form closed.", ephemeral=True)

    @form.command(name="delete")
    async def f_delete(self, ctx, fid: int):
        db = Database()
        await db.execute("DELETE FROM forms WHERE id=? AND guild_id=?", (fid, ctx.guild.id))
        await db.execute("DELETE FROM form_questions WHERE form_id=?", (fid,))
        await db.execute("DELETE FROM form_responses WHERE form_id=?", (fid,))
        await db.close()
        await ctx.send("Form deleted.", ephemeral=True)

    @form.command(name="list")
    async def f_list(self, ctx):
        db = Database(); forms = await db.fetchall("SELECT * FROM forms WHERE guild_id=?", (ctx.guild.id,)); await db.close()
        if not forms: return await ctx.send("No forms.", ephemeral=True)
        embed = discord.Embed(title="🍃 Forms", color=Colors.FORMS)
        for f in forms: embed.add_field(name=f"#{f[0]} {f[2]} [{'Open' if f[6] else 'Closed'}]", value=f[3] or "No desc", inline=False)
        await ctx.send(embed=embed, ephemeral=True)

    @form.command(name="responses")
    @commands.has_permissions(manage_messages=True)
    async def f_responses(self, ctx, fid: int, user: discord.Member=None):
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id=?", (fid,))
        if not form: await db.close(); return await ctx.send("Not found.", ephemeral=True)
        rows = await db.fetchall("SELECT * FROM form_responses WHERE form_id=? ORDER BY submitted_at DESC LIMIT 10", (fid,)) if not user else await db.fetchall("SELECT * FROM form_responses WHERE form_id=? AND user_id=?", (fid, user.id))
        await db.close()
        if not rows: return await ctx.send("No responses.", ephemeral=True)
        for r in rows:
            data = json.loads(r[3]) if isinstance(r[3], str) else r[3]
            embed = discord.Embed(title=f"#{r[0]} - {form[2]}", color={"pending":Colors.WARNING,"approved":Colors.SUCCESS,"denied":Colors.ERROR}.get(r[4], Colors.PRIMARY))
            respondent = ctx.guild.get_member(r[2])
            embed.add_field(name="By", value=respondent.mention if respondent else f"<@{r[2]}>")
            embed.add_field(name="Status", value=r[4].upper())
            for q,a in data.items(): embed.add_field(name=q[:256], value=a[:1024] or "N/A", inline=False)
            await ctx.send(embed=embed, ephemeral=True)

    @form.command(name="approve")
    @commands.has_permissions(manage_messages=True)
    async def f_approve(self, ctx, rid: int, *, note: str="Approved"):
        db = Database(); await db.execute("UPDATE form_responses SET status='approved', reviewed_by=?, review_note=? WHERE id=?", (ctx.author.id, note, rid))
        row = await db.fetch("SELECT user_id FROM form_responses WHERE id=?", (rid,)); await db.close()
        if row:
            user = self.bot.get_user(row[0])
            if user:
                try: await user.send(f"🍃 Approved! {note}")
                except: pass
        await ctx.send(f"#{rid} approved.", ephemeral=True)

    @form.command(name="deny")
    @commands.has_permissions(manage_messages=True)
    async def f_deny(self, ctx, rid: int, *, reason: str="Denied"):
        db = Database(); await db.execute("UPDATE form_responses SET status='denied', reviewed_by=?, review_note=? WHERE id=?", (ctx.author.id, reason, rid))
        row = await db.fetch("SELECT user_id FROM form_responses WHERE id=?", (rid,)); await db.close()
        if row:
            user = self.bot.get_user(row[0])
            if user:
                try: await user.send(f"Denied: {reason}")
                except: pass
        await ctx.send(f"#{rid} denied.", ephemeral=True)

    @form.command(name="stats")
    async def f_stats(self, ctx, fid: int):
        db = Database()
        form = await db.fetch("SELECT * FROM forms WHERE id=?", (fid,))
        if not form: await db.close(); return await ctx.send("Not found.", ephemeral=True)
        t = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id=?", (fid,))
        a = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id=? AND status='approved'", (fid,))
        d = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id=? AND status='denied'", (fid,))
        p = await db.fetch("SELECT COUNT(*) FROM form_responses WHERE form_id=? AND status='pending'", (fid,))
        await db.close()
        embed = discord.Embed(title=f"🍃 {form[2]}", color=Colors.FORMS)
        embed.add_field(name="Total", value=str(t[0] or 0)); embed.add_field(name="Approved", value=str(a[0] or 0))
        embed.add_field(name="Denied", value=str(d[0] or 0)); embed.add_field(name="Pending", value=str(p[0] or 0))
        embed.add_field(name="Status", value="Open" if form[6] else "Closed")
        await ctx.send(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(Forms(bot))
    db = Database()
    for f in await db.fetchall("SELECT id,name,button_label,button_color FROM forms WHERE is_open=1"):
        bot.add_view(FormStartView(bot, f[0], f[1], f[2] or "Apply", f[3] or "green"))
    await db.close()