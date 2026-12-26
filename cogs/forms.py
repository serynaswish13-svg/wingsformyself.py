"""Application forms: answered in DMs, reviewed with buttons, with roles and cooldowns."""
import asyncio
import json
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord.ext import commands

from cogs.moderation import DANGEROUS, Duration, bot_can_give
from config import Colors

MAX_QUESTIONS = 20
ANSWER_TIMEOUT = 600
TYPES = ("short", "long", "yes_no", "multiple_choice")
STYLES = {"green": discord.ButtonStyle.green, "blue": discord.ButtonStyle.blurple,
          "red": discord.ButtonStyle.red, "gray": discord.ButtonStyle.secondary}


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def safe_role(role: Optional[discord.Role]) -> bool:
    """A role a form may hand out: assignable and without staff powers."""
    return bot_can_give(role) and not any(getattr(role.permissions, p) for p in DANGEROUS)


class ApplyButton(discord.ui.DynamicItem[discord.ui.Button], template=r"form_(?P<id>\d+)"):
    """Same custom_id as before, so buttons already posted keep working."""

    def __init__(self, form_id: int, label: str = "Apply", color: str = "green"):
        super().__init__(discord.ui.Button(label=label[:80], style=STYLES.get(color, discord.ButtonStyle.green),
                                           custom_id=f"form_{form_id}"))
        self.form_id = form_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["id"]), item.label or "Apply")

    async def callback(self, interaction: discord.Interaction):
        cog = interaction.client.get_cog("Forms")
        if cog:
            await cog.apply(interaction, self.form_id)


class ReviewButton(discord.ui.DynamicItem[discord.ui.Button],
                   template=r"formreview:(?P<action>approved|denied):(?P<id>\d+)"):
    def __init__(self, action: str, response_id: int):
        super().__init__(discord.ui.Button(
            label="Approve" if action == "approved" else "Deny", custom_id=f"formreview:{action}:{response_id}",
            style=discord.ButtonStyle.success if action == "approved" else discord.ButtonStyle.danger))
        self.action, self.response_id = action, response_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"], int(match["id"]))

    async def callback(self, interaction: discord.Interaction):
        cog = interaction.client.get_cog("Forms")
        if not cog:
            return
        if not interaction.permissions.manage_messages:
            return await interaction.response.send_message("❌ You need Manage Messages.", ephemeral=True)
        if self.action == "denied":
            return await interaction.response.send_modal(DenyModal(cog, self.response_id))
        await interaction.response.defer()
        result = await cog.review(interaction.guild, self.response_id, self.action, interaction.user, "")
        await cog.close_card(interaction, result)


class DenyModal(discord.ui.Modal, title="Deny application"):
    reason = discord.ui.TextInput(label="Reason", style=discord.TextStyle.paragraph, max_length=500)

    def __init__(self, cog, response_id: int):
        super().__init__()
        self.cog, self.response_id = cog, response_id

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer()
        result = await self.cog.review(interaction.guild, self.response_id, "denied", interaction.user,
                                       self.reason.value)
        await self.cog.close_card(interaction, result)


class Forms(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.filling: set = set()  # user ids with a form open in their DMs

    async def cog_load(self):
        self.bot.add_dynamic_items(ApplyButton, ReviewButton)
        # Older versions made a sticky for each form, which repeated the text without the button
        await self.bot.db.execute(
            "DELETE FROM sticky_messages WHERE id IN (SELECT sticky_id FROM forms WHERE sticky_id IS NOT NULL)")
        await self.bot.db.execute("UPDATE forms SET sticky_id = NULL")

    async def cog_unload(self):
        self.bot.remove_dynamic_items(ApplyButton, ReviewButton)

    # ========== STORAGE ==========
    async def questions(self, form_id: int) -> list:
        return await self.bot.db.fetchall(
            "SELECT * FROM form_questions WHERE form_id = ? ORDER BY position, id", (form_id,))

    async def get(self, ctx, form_id: int) -> Optional[dict]:
        """A form from this server only."""
        form = await self.bot.db.fetchone(
            "SELECT * FROM forms WHERE id = ? AND guild_id = ?", (form_id, ctx.guild.id))
        if not form:
            await ctx.send(f"❌ There's no form #{form_id} here.", ephemeral=True)
        return form

    async def update(self, form_id: int, column: str, value):
        await self.bot.db.execute(f"UPDATE forms SET {column} = ? WHERE id = ?", (value, form_id))

    async def blocked(self, form: dict, user_id: int) -> Optional[str]:
        """Why this person can't apply right now."""
        last = await self.bot.db.fetchone(
            "SELECT status, submitted_at FROM form_responses WHERE form_id = ? AND user_id = ? "
            "ORDER BY id DESC LIMIT 1", (form["id"], user_id))
        if not last:
            return None
        if last["status"] == "pending":
            return "You already have an application waiting for review."
        if form["cooldown"]:
            sent = datetime.fromisoformat(str(last["submitted_at"]))
            again = sent + timedelta(seconds=form["cooldown"])
            if again > utc_now():
                return f"You can apply again <t:{int(again.replace(tzinfo=timezone.utc).timestamp())}:R>."
        return None

    # ========== APPLYING ==========
    async def apply(self, interaction: discord.Interaction, form_id: int):
        await interaction.response.defer(ephemeral=True)

        async def say(text):
            await interaction.followup.send(text, ephemeral=True)

        form = await self.bot.db.fetchone(
            "SELECT * FROM forms WHERE id = ? AND guild_id = ? AND is_open = 1", (form_id, interaction.guild.id))
        questions = await self.questions(form_id) if form else []
        if not questions:
            return await say("❌ This form is closed.")
        user = interaction.user
        problem = "Finish the form in your DMs first." if user.id in self.filling else await self.blocked(form, user.id)
        if problem:
            return await say(f"❌ {problem}")

        self.filling.add(user.id)
        try:
            try:
                dm = await user.create_dm()
                await dm.send(f"📝 **{form['name']}** · {len(questions)} questions. Type `cancel` to stop.")
            except discord.HTTPException:
                return await say("❌ Turn on DMs from server members, then press the button again.")
            await say("✅ Check your DMs.")
            await self.interview(interaction.guild, user, dm, form, questions)
        except discord.HTTPException as e:
            print(f"Form {form_id} failed: {e}")
        finally:
            self.filling.discard(user.id)

    async def reply(self, user, dm) -> Optional[str]:
        """Their next DM, or None if they cancelled or went quiet."""
        try:
            message = await self.bot.wait_for(
                "message", timeout=ANSWER_TIMEOUT,
                check=lambda m: m.author.id == user.id and m.channel.id == dm.id)
        except asyncio.TimeoutError:
            await dm.send("⏰ Timed out, so nothing was sent. Press the button to start again.")
            return None
        if message.content.strip().lower() == "cancel":
            await dm.send("❌ Cancelled.")
            return None
        return message.content.strip()

    async def interview(self, guild, user, dm, form: dict, questions: list):
        answers, started = {}, time.monotonic()
        for number, question in enumerate(questions, 1):
            kind = question["question_type"]
            options = [o.strip() for o in (question["options"] or "").split(",") if o.strip()]
            text = f"**{number}/{len(questions)}** {question['question_text']}"
            if kind == "yes_no":
                options = ["Yes", "No"]
            if options:
                text += "\n" + "\n".join(f"`{i}` {o}" for i, o in enumerate(options, 1))
            await dm.send(text[:2000])
            while True:
                answer = await self.reply(user, dm)
                if answer is None:
                    return
                if not options:
                    answer = answer[:256 if kind == "short" else 1024] or "(attachment only)"
                    break
                match = next((o for i, o in enumerate(options, 1)
                              if answer.lower() in (str(i), o.lower(), o.lower()[:1] if kind == "yes_no" else "")),
                             None)
                if match:
                    answer = match
                    break
                await dm.send("Reply with one of the numbers above.")
            answers[f"{number}. {question['question_text']}"] = answer

        seconds = int(time.monotonic() - started)
        await dm.send("Type `submit` to send your answers, or anything else to throw them away.")
        final = await self.reply(user, dm)
        if final is None:
            return
        if final.lower() != "submit":
            return await dm.send("❌ Thrown away.")
        await self.submit(guild, user, form, answers, seconds)
        await dm.send("✅ Sent. You'll get a DM when it's reviewed.")

    async def submit(self, guild, user, form: dict, answers: dict, seconds: int):
        cursor = await self.bot.db.execute(
            "INSERT INTO form_responses (form_id, user_id, responses_json, submitted_at) VALUES (?, ?, ?, ?)",
            (form["id"], user.id, json.dumps(answers), utc_now().isoformat()))
        channel = guild.get_channel(form["log_channel_id"] or 0)
        if not channel:
            return
        view = discord.ui.View(timeout=None)
        view.add_item(ReviewButton("approved", cursor.lastrowid))
        view.add_item(ReviewButton("denied", cursor.lastrowid))
        try:
            await channel.send(embed=await self.card(cursor.lastrowid, form, user.id, answers, seconds), view=view)
        except discord.HTTPException as e:
            print(f"Couldn't post application for form {form['id']}: {e}")

    async def card(self, response_id: int, form: dict, user_id: int, answers: dict,
                   seconds: int = None) -> discord.Embed:
        history = await self.bot.db.fetchall(
            "SELECT status FROM form_responses WHERE form_id = ? AND user_id = ? AND id < ?",
            (form["id"], user_id, response_id))
        lines = [f"From <@{user_id}> (account made {discord.utils.format_dt(discord.utils.snowflake_time(user_id), 'R')})"]
        if history:
            statuses = [r["status"] for r in history]
            lines.append(f"Applied {len(statuses)} time(s) before: {statuses.count('approved')} approved, "
                         f"{statuses.count('denied')} denied")
        if seconds is not None:
            rushed = " ⚠️ very fast" if seconds < 5 * len(answers) else ""
            lines.append(f"Filled in {seconds // 60}m {seconds % 60}s{rushed}")
        embed = discord.Embed(title=f"📝 {form['name'][:200]} · #{response_id}", description="\n".join(lines),
                              color=Colors.WARNING)
        # 20 answers of 200 characters stays under Discord's embed limit
        for question, answer in list(answers.items())[:MAX_QUESTIONS]:
            embed.add_field(name=question[:60], value=str(answer)[:200] or "-", inline=False)
        return embed

    # ========== REVIEWING ==========
    async def review(self, guild, response_id: int, status: str, reviewer, note: str) -> str:
        row = await self.bot.db.fetchone(
            "SELECT r.user_id, f.name, f.reward_role_id FROM form_responses r JOIN forms f ON f.id = r.form_id "
            "WHERE r.id = ? AND f.guild_id = ?", (response_id, guild.id))
        if not row:
            return "❌ Application not found."
        done = await self.bot.db.execute(
            "UPDATE form_responses SET status = ?, reviewed_by = ?, review_note = ?, reviewed_at = ? "
            "WHERE id = ? AND status = 'pending'",
            (status, reviewer.id, note, utc_now().isoformat(), response_id))
        if not done.rowcount:
            return "❌ Someone already reviewed this one."

        result = f"{'✅ Approved' if status == 'approved' else '❌ Denied'} by {reviewer.mention}"
        member = guild.get_member(row["user_id"])
        if not member:
            return result + " (they've left the server)"
        role = guild.get_role(row["reward_role_id"] or 0)
        if status == "approved" and role:
            try:
                if not safe_role(role):
                    raise ValueError
                await member.add_roles(role, reason=f"Application approved by {reviewer}")
                result += f" · gave {role.mention}"
            except (discord.HTTPException, ValueError):
                result += " · ⚠️ I couldn't give the role"
        try:
            extra = f"\n**Note:** {note}" if note else ""
            await member.send(f"Your application **{row['name']}** in {guild.name} was **{status}**.{extra}")
        except discord.HTTPException:
            result += " · DM failed"
        return result

    async def close_card(self, interaction: discord.Interaction, result: str):
        if result.startswith("❌ Application") or result.startswith("❌ Someone"):
            return await interaction.followup.send(result, ephemeral=True)
        await interaction.message.edit(content=result, view=None,
                                       allowed_mentions=discord.AllowedMentions.none())

    # ========== COMMANDS ==========
    @commands.hybrid_group(name="form", fallback="list", invoke_without_command=True)
    @commands.guild_only()
    @commands.has_permissions(manage_messages=True)
    async def form(self, ctx):
        """List this server's forms."""
        forms = await self.bot.db.fetchall(
            "SELECT id, name, is_open FROM forms WHERE guild_id = ? ORDER BY id DESC", (ctx.guild.id,))
        text = "\n".join(f"**#{f['id']}** {'🟢' if f['is_open'] else '🔴'} {f['name']}" for f in forms)
        embed = discord.Embed(title="📝 Forms", color=Colors.PRIMARY,
                              description=text[:4000] or f"None yet. Start with `{ctx.clean_prefix}form create <name>`.")
        await ctx.send(embed=embed, ephemeral=True)

    @form.command(name="create")
    async def create(self, ctx, *, name: commands.Range[str, 1, 100]):
        """Make a new form."""
        cursor = await self.bot.db.execute(
            "INSERT INTO forms (guild_id, name, description, created_by) VALUES (?, ?, '', ?)",
            (ctx.guild.id, name, ctx.author.id))
        p, i = ctx.clean_prefix, cursor.lastrowid
        await ctx.send(f"✅ Form **#{i}** created.\n1. `{p}form question add {i} short Why do you want to join?`\n"
                       f"2. `{p}form logchannel {i} #staff`\n3. `{p}form post {i} #apply`", ephemeral=True)

    @form.group(name="question", fallback="list", invoke_without_command=True)
    async def question(self, ctx, form_id: int):
        """See a form's questions."""
        if await self.get(ctx, form_id):
            lines = [f"**{n}.** {q['question_text']} *({q['question_type']})*"
                     for n, q in enumerate(await self.questions(form_id), 1)]
            await ctx.send("\n".join(lines)[:2000] or "No questions yet.", ephemeral=True,
                           allowed_mentions=discord.AllowedMentions.none())

    @question.command(name="add")
    async def question_add(self, ctx, form_id: int, kind: str, *, text: commands.Range[str, 1, 500]):
        """Types: short, long, yes_no, multiple_choice (Question | A, B, C)."""
        kind = kind.lower()
        if kind not in TYPES:
            return await ctx.send(f"❌ Type must be one of: {', '.join(TYPES)}", ephemeral=True)
        if not await self.get(ctx, form_id):
            return
        options = None
        if kind == "multiple_choice":
            text, _, options = (part.strip() for part in text.partition("|"))
            if len([o for o in options.split(",") if o.strip()]) < 2:
                return await ctx.send("❌ Write it as `Favourite color? | Red, Blue`.", ephemeral=True)
        existing = await self.questions(form_id)
        if len(existing) >= MAX_QUESTIONS:
            return await ctx.send(f"❌ A form can have {MAX_QUESTIONS} questions.", ephemeral=True)
        position = max((q["position"] for q in existing), default=0) + 1
        await self.bot.db.execute(
            "INSERT INTO form_questions (form_id, question_text, question_type, options, position) "
            "VALUES (?, ?, ?, ?, ?)", (form_id, text, kind, options, position))
        await ctx.send(f"✅ Added question {len(existing) + 1}.", ephemeral=True)

    @question.command(name="remove")
    async def question_remove(self, ctx, form_id: int, number: int):
        """Remove a question by its number in the list."""
        if not await self.get(ctx, form_id):
            return
        questions = await self.questions(form_id)
        if not 1 <= number <= len(questions):
            return await ctx.send("❌ No question with that number.", ephemeral=True)
        await self.bot.db.execute("DELETE FROM form_questions WHERE id = ?", (questions[number - 1]["id"],))
        await ctx.send("✅ Removed.", ephemeral=True)

    @form.command(name="post", aliases=["channel"])
    async def post(self, ctx, form_id: int, channel: discord.TextChannel, *,
                   text: str = "Press the button to apply."):
        """Open a form and post its button."""
        form = await self.get(ctx, form_id)
        if not form:
            return
        if not await self.questions(form_id):
            return await ctx.send("❌ Add a question first.", ephemeral=True)
        perms = channel.permissions_for(ctx.author)
        if not (perms.view_channel and perms.send_messages):
            return await ctx.send("❌ You can't post in that channel.", ephemeral=True)
        view = discord.ui.View(timeout=None)
        view.add_item(ApplyButton(form_id, form["button_label"] or "Apply", form["button_color"] or "green"))
        try:
            await channel.send(f"**{form['name']}**\n{text}"[:2000], view=view,
                               allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            return await ctx.send("❌ I can't post there.", ephemeral=True)
        await self.update(form_id, "channel_id", channel.id)
        await self.update(form_id, "is_open", 1)
        await ctx.send(f"✅ Posted in {channel.mention} and open.", ephemeral=True)

    @form.command(name="button")
    async def button(self, ctx, form_id: int, label: str, color: str = "green"):
        """Button text and color (green, blue, red, gray). Post again to apply."""
        if color.lower() not in STYLES:
            return await ctx.send(f"❌ Colors: {', '.join(STYLES)}", ephemeral=True)
        if await self.get(ctx, form_id):
            await self.update(form_id, "button_label", label[:80])
            await self.update(form_id, "button_color", color.lower())
            await ctx.send("✅ Saved. Post the form again to see it.", ephemeral=True)

    @form.command(name="logchannel")
    async def logchannel(self, ctx, form_id: int, channel: discord.TextChannel):
        """Where applications arrive for review."""
        if not channel.permissions_for(ctx.author).view_channel:
            return await ctx.send("❌ You can't see that channel.", ephemeral=True)
        if await self.get(ctx, form_id):
            await self.update(form_id, "log_channel_id", channel.id)
            await ctx.send(f"✅ Applications go to {channel.mention}.", ephemeral=True)

    @form.command(name="role")
    @commands.has_permissions(manage_roles=True)
    async def role(self, ctx, form_id: int, role: discord.Role = None):
        """Role given on approval. Leave empty to remove."""
        if role and (not safe_role(role) or (ctx.author != ctx.guild.owner and role >= ctx.author.top_role)):
            return await ctx.send("❌ The role must be below yours and mine, with no staff permissions.",
                                  ephemeral=True)
        if await self.get(ctx, form_id):
            await self.update(form_id, "reward_role_id", role.id if role else None)
            await ctx.send("✅ Approval role updated.", ephemeral=True)

    @form.command(name="cooldown")
    async def cooldown(self, ctx, form_id: int, wait: Duration = None):
        """How long before someone can apply again, e.g. 7d."""
        if await self.get(ctx, form_id):
            await self.update(form_id, "cooldown", wait or 0)
            await ctx.send("✅ Cooldown saved." if wait else "✅ Cooldown removed.", ephemeral=True)

    @form.command(name="open")
    async def open_form(self, ctx, form_id: int):
        """Start accepting applications."""
        if not await self.get(ctx, form_id):
            return
        if not await self.questions(form_id):
            return await ctx.send("❌ Add a question first.", ephemeral=True)
        await self.update(form_id, "is_open", 1)
        await ctx.send("✅ Open.", ephemeral=True)

    @form.command(name="close")
    async def close_form(self, ctx, form_id: int):
        """Stop accepting applications."""
        if await self.get(ctx, form_id):
            await self.update(form_id, "is_open", 0)
            await ctx.send("✅ Closed.", ephemeral=True)

    @form.command(name="info")
    async def info(self, ctx, form_id: int):
        """Settings and numbers for a form."""
        form = await self.get(ctx, form_id)
        if not form:
            return
        rows = await self.bot.db.fetchall("SELECT status FROM form_responses WHERE form_id = ?", (form_id,))
        statuses = [r["status"] for r in rows]
        await ctx.send(
            f"📝 **#{form_id} {form['name']}** · {'open' if form['is_open'] else 'closed'}\n"
            f"Questions: {len(await self.questions(form_id))}\n"
            f"Review channel: {('<#%d>' % form['log_channel_id']) if form['log_channel_id'] else 'not set'}\n"
            f"Approval role: {('<@&%d>' % form['reward_role_id']) if form['reward_role_id'] else 'none'}\n"
            f"Applications: {len(statuses)} ({statuses.count('pending')} waiting, "
            f"{statuses.count('approved')} approved, {statuses.count('denied')} denied)",
            ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @form.command(name="responses")
    async def responses(self, ctx, form_id: int, user: discord.Member = None):
        """The latest applications (sent to your DMs from a prefix command)."""
        form = await self.get(ctx, form_id)
        if not form:
            return
        query, args = "SELECT * FROM form_responses WHERE form_id = ?", [form_id]
        if user:
            query, args = query + " AND user_id = ?", args + [user.id]
        rows = await self.bot.db.fetchall(query + " ORDER BY id DESC LIMIT 3", tuple(args))
        if not rows:
            return await ctx.send("📋 No applications found.", ephemeral=True)
        # Answers are private: a prefix command would otherwise show them to the whole channel
        target = ctx if ctx.interaction else ctx.author
        try:
            for row in rows:
                embed = await self.card(row["id"], form, row["user_id"], json.loads(row["responses_json"]))
                embed.add_field(name="Status", value=row["status"])
                await target.send(embed=embed, **({"ephemeral": True} if ctx.interaction else {}))
        except discord.Forbidden:
            return await ctx.send("❌ Turn on DMs so I can send them.")
        if not ctx.interaction:
            await ctx.send("✅ Sent to your DMs.")

    @form.command(name="approve")
    async def approve(self, ctx, response_id: int, *, note: str = ""):
        """Approve an application."""
        await ctx.send(await self.review(ctx.guild, response_id, "approved", ctx.author, note), ephemeral=True,
                       allowed_mentions=discord.AllowedMentions.none())

    @form.command(name="deny")
    async def deny(self, ctx, response_id: int, *, reason: str = ""):
        """Deny an application."""
        await ctx.send(await self.review(ctx.guild, response_id, "denied", ctx.author, reason), ephemeral=True,
                       allowed_mentions=discord.AllowedMentions.none())

    @form.command(name="delete")
    async def delete(self, ctx, form_id: int, confirm: str = ""):
        """Delete a form and its applications. Add the word confirm."""
        if not await self.get(ctx, form_id):
            return
        if confirm.lower() != "confirm":
            return await ctx.send("⚠️ This deletes every application too. Run it again ending with `confirm`.",
                                  ephemeral=True)
        for table, column in (("form_questions", "form_id"), ("form_responses", "form_id"), ("forms", "id")):
            await self.bot.db.execute(f"DELETE FROM {table} WHERE {column} = ?", (form_id,))
        await ctx.send("✅ Deleted.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Forms(bot))
