import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from config import Colors, Emojis
from datetime import datetime, timedelta
import random

class Economy(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def get_account(self, user_id, guild_id):
        db = Database()
        acc = await db.fetch("SELECT * FROM economy WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        if not acc:
            await db.execute("INSERT INTO economy (user_id, guild_id) VALUES (?,?)", (user_id, guild_id))
            acc = await db.fetch("SELECT * FROM economy WHERE user_id=? AND guild_id=?", (user_id, guild_id))
        return acc

    async def update_balance(self, user_id, guild_id, wallet=None, bank=None):
        db = Database()
        if wallet is not None:
            await db.execute("UPDATE economy SET wallet=? WHERE user_id=? AND guild_id=?", (wallet, user_id, guild_id))
        if bank is not None:
            await db.execute("UPDATE economy SET bank=? WHERE user_id=? AND guild_id=?", (bank, user_id, guild_id))

    @commands.hybrid_command(name="bal", description="Check your balance")
    async def bal(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        acc = await self.get_account(target.id, ctx.guild.id)
        embed = discord.Embed(title=f"{target.display_name}'s Balance", color=Colors.ECONOMY)
        embed.add_field(name="Wallet", value=f"💰 {acc['wallet']}", inline=True)
        embed.add_field(name="Bank", value=f"🏦 {acc['bank']}", inline=True)
        embed.add_field(name="Net Worth", value=f"💎 {acc['wallet']+acc['bank']}", inline=False)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="daily", description="Claim your daily coins")
    @commands.cooldown(1, 86400, commands.BucketType.user)
    async def daily(self, ctx):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        now = datetime.utcnow()
        last = acc['last_daily']
        if last:
            last = datetime.fromisoformat(last) if isinstance(last, str) else last
            if (now - last).total_seconds() < 86400:
                remain = timedelta(seconds=86400 - (now-last).total_seconds())
                await ctx.send(embed=EmbedBuilder.error("Already claimed", f"Try again in {remain}"), ephemeral=True)
                return
        amount = random.randint(100, 300)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet']+amount)
        db = Database()
        await db.execute("UPDATE economy SET last_daily=? WHERE user_id=? AND guild_id=?", (now.isoformat(), ctx.author.id, ctx.guild.id))
        await ctx.send(embed=EmbedBuilder.success("Daily", f"You received {amount} coins!"))

    @commands.hybrid_command(name="work", description="Work to earn coins")
    @commands.cooldown(1, 3600, commands.BucketType.user)
    async def work(self, ctx):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        amount = random.randint(50, 200)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet']+amount)
        await ctx.send(embed=EmbedBuilder.success("Work", f"You earned {amount} coins!"))

    @commands.hybrid_command(name="deposit", description="Deposit coins to bank")
    async def deposit(self, ctx, amount: str):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        if amount.lower() == "all":
            amount = acc['wallet']
        else:
            amount = int(amount)
        if amount > acc['wallet']:
            await ctx.send(embed=EmbedBuilder.error("Not enough", "You don't have that much in your wallet."), ephemeral=True)
            return
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet']-amount, bank=acc['bank']+amount)
        await ctx.send(embed=EmbedBuilder.success("Deposited", f"{amount} coins moved to bank."))

    @commands.hybrid_command(name="withdraw", description="Withdraw coins from bank")
    async def withdraw(self, ctx, amount: str):
        acc = await self.get_account(ctx.author.id, ctx.guild.id)
        if amount.lower() == "all":
            amount = acc['bank']
        else:
            amount = int(amount)
        if amount > acc['bank']:
            await ctx.send(embed=EmbedBuilder.error("Not enough", "Bank balance insufficient."), ephemeral=True)
            return
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=acc['wallet']+amount, bank=acc['bank']-amount)
        await ctx.send(embed=EmbedBuilder.success("Withdrawn", f"{amount} coins withdrawn."))

    @commands.hybrid_command(name="give", description="Give coins to a user")
    async def give(self, ctx, user: discord.Member, amount: int):
        if amount <= 0:
            return await ctx.send(embed=EmbedBuilder.error("Invalid amount"), ephemeral=True)
        giver = await self.get_account(ctx.author.id, ctx.guild.id)
        if giver['wallet'] < amount:
            return await ctx.send(embed=EmbedBuilder.error("Not enough coins"), ephemeral=True)
        receiver = await self.get_account(user.id, ctx.guild.id)
        await self.update_balance(ctx.author.id, ctx.guild.id, wallet=giver['wallet']-amount)
        await self.update_balance(user.id, ctx.guild.id, wallet=receiver['wallet']+amount)
        await ctx.send(embed=EmbedBuilder.success("Sent", f"Gave {amount} coins to {user.mention}"))

    @commands.hybrid_command(name="rob", description="Attempt to rob a user")
    @commands.cooldown(1, 7200, commands.BucketType.user)
    async def rob(self, ctx, user: discord.Member):
        if user == ctx.author:
            return await ctx.send(embed=EmbedBuilder.error("Don't rob yourself"), ephemeral=True)
        target = await self.get_account(user.id, ctx.guild.id)
        if target['wallet'] < 50:
            return await ctx.send(embed=EmbedBuilder.error("Not worth it", "User has less than 50 coins."), ephemeral=True)
        success = random.random() < 0.4
        if success:
            stolen = random.randint(10, min(100, target['wallet']))
            await self.update_balance(user.id, ctx.guild.id, wallet=target['wallet']-stolen)
            robber = await self.get_account(ctx.author.id, ctx.guild.id)
            await self.update_balance(ctx.author.id, ctx.guild.id, wallet=robber['wallet']+stolen)
            await ctx.send(embed=EmbedBuilder.success("Robbery", f"You stole {stolen} coins from {user.mention}!"))
        else:
            fine = random.randint(20, 80)
            robber = await self.get_account(ctx.author.id, ctx.guild.id)
            new_wallet = max(0, robber['wallet']-fine)
            await self.update_balance(ctx.author.id, ctx.guild.id, wallet=new_wallet)
            await ctx.send(embed=EmbedBuilder.error("Caught", f"You were caught and fined {fine} coins."))

    # Shop commands would be similar: shop add, buy, remove, etc.
    # I'll add them in a separate extension but keep the economy clean.

async def setup(bot):
    await bot.add_cog(Economy(bot))