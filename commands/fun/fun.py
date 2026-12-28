"""Fun commands that members can use on each other."""
import hashlib
import random
import sqlite3
from contextlib import closing
from functools import partial

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from core.blacklist import allow_interaction
from core.config import ROOT
from core.ui import build_embed, make_embed, reply

from ..catalog import meta

FUN_DATABASE = ROOT / "fun.db"

ACTION_VERBS = {
    "hug": "Hugged",
    "slap": "Slapped",
    "poke": "Poked",
    "pat": "Patted",
    "bonk": "Bonked",
    "highfive": "High-fived",
    "cuddle": "Cuddled",
    "roast": "Roasted",
    "compliment": "Complimented",
}


def record_task(client, user_id, action, channel):
    """Count a fun activity towards the person's tasks."""
    tasks = client.get_cog("Tasks")
    if tasks:
        tasks.record(user_id, action, channel=channel)


class FunStore:
    """Global counter for how many times two users used a fun command on each other."""

    def __init__(self, path=FUN_DATABASE):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            with db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS pair_counts "
                    "(user_a INTEGER, user_b INTEGER, command TEXT, count INTEGER NOT NULL, "
                    "PRIMARY KEY (user_a, user_b, command))"
                )

    def bump(self, user1: int, user2: int, command: str) -> int:
        a, b = sorted((user1, user2))
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute(
                    "INSERT INTO pair_counts (user_a, user_b, command, count) VALUES (?, ?, ?, 1) "
                    "ON CONFLICT(user_a, user_b, command) DO UPDATE SET count = count + 1",
                    (a, b, command),
                )
                row = db.execute(
                    "SELECT count FROM pair_counts WHERE user_a = ? AND user_b = ? AND command = ?",
                    (a, b, command),
                ).fetchone()
                return row[0]

ACTIONS = {
    "hug": (
        "Hug",
        "🤗",
        [
            "{author} wraps {target} in a giant, warm hug!",
            "{author} gives {target} a cozy squeeze.",
            "{author} tackles {target} with a surprise hug!",
        ],
        "{author} wraps their arms around themselves. Self-love matters!",
    ),
    "slap": (
        "Slap",
        "👋",
        [
            "{author} slaps {target} with a wet noodle!",
            "{author} delivers a dramatic slap to {target}!",
            "{author} playfully smacks {target} with a rubber chicken!",
        ],
        "{author} tried to slap themselves and missed.",
    ),
    "poke": (
        "Poke",
        "👉",
        [
            "{author} pokes {target} on the cheek!",
            "{author} pokes {target}. Hey! Pay attention!",
            "{author} stealthily pokes {target} and runs away.",
        ],
        "{author} pokes themselves. Yep, still awake.",
    ),
    "pat": (
        "Headpat",
        "🫶",
        [
            "{author} gives {target} gentle headpats.",
            "{author} pats {target} on the head. Good job!",
            "{author} showers {target} with soothing headpats.",
        ],
        "{author} pats their own head. Well deserved!",
    ),
    "bonk": (
        "Bonk",
        "🔨",
        [
            "{author} bonks {target} with a squeaky mallet!",
            "*BONK!* {author} sends {target} straight to timeout corner.",
            "{author} bonks {target} gently on the noggin.",
        ],
        "{author} bonks themselves. Ow!",
    ),
    "highfive": (
        "High-Five",
        "🙌",
        [
            "{author} and {target} land an epic high-five!",
            "*SMACK!* {author} gives {target} the crispest high-five ever.",
            "{author} leaps up for a legendary high-five with {target}!",
        ],
        "{author} high-fives themselves. Smooth.",
    ),
    "cuddle": (
        "Cuddle",
        "🫂",
        [
            "{author} cuddles up with {target}!",
            "{author} pulls {target} into a super comfy cuddle.",
            "{author} and {target} share a cozy cuddle session.",
        ],
        "{author} rolls up into a blanket burrito all by themselves.",
    ),
}

ROASTS = [
    "{target}, you're the human equivalent of a participation trophy.",
    "{target} brings everyone so much joy... when they leave the voice channel.",
    "{target}, I'd agree with you, but then we'd both be wrong.",
    "{target} has the energy of a buffering YouTube video at 144p.",
    "{target}, your secrets are always safe with me. I never even listen when you type.",
    "{target}, you're proof that evolution can occasionally take a coffee break.",
    "{target} is like a cloud: when they disappear, it's a beautiful day.",
    "{target}, you have something on your chin... no, the third one down.",
]

COMPLIMENTS = [
    "{target}, your presence genuinely makes this server brighter!",
    "{target} is the kind of person who remembers to pet every dog they see.",
    "{target}, you're cooler than the other side of the pillow.",
    "{target} has immaculate vibes and deserves extra noodles today.",
    "{target}, if you were a song, you'd be everyone's favorite on repeat.",
    "{target} is proof that awesome people actually exist on the internet.",
    "{target}, your humor always lands at the exact right moment!",
]

# key -> (lines, line for yourself, gif category)
QUIPS = {
    "roast": (ROASTS, "{target} tried to roast themselves, and honestly? Respect.", "smug"),
    "compliment": (COMPLIMENTS, "{target}, you're doing great today, keep it up!", "smile"),
}

RPS_CHOICES = {"rock": "Rock", "paper": "Paper", "scissors": "Scissors"}
RPS_BEATS = {"rock": "scissors", "paper": "rock", "scissors": "paper"}

DUEL_MOVES = [
    "{attacker} swings a giant ramen ladle at {defender} for **{dmg}** damage!",
    "{attacker} launches a spicy meatball at {defender} for **{dmg}** damage!",
    "{attacker} bonks {defender} with a frozen baguette for **{dmg}** damage!",
    "{attacker} unleashes a whirlwind of chopsticks on {defender} for **{dmg}** damage!",
    "{attacker} trips {defender} with a loose shoelace for **{dmg}** damage!",
]


def _bar(percent, width=10):
    filled = round(percent / 100 * width)
    return "█" * filled + "░" * (width - filled)


class RpsView(discord.ui.View):
    """Two-player Rock Paper Scissors with buttons."""

    def __init__(self, challenger, opponent):
        super().__init__(timeout=60)
        self.challenger = challenger
        self.opponent = opponent
        self.picks = {}

    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.user.id in (self.challenger.id, self.opponent.id):
            return True
        await interaction.response.send_message("This match isn't yours!", ephemeral=True)
        return False

    async def _choose(self, interaction: discord.Interaction, choice: str):
        if interaction.user.id in self.picks:
            await interaction.response.send_message(
                f"You already locked in {RPS_CHOICES[self.picks[interaction.user.id]]}.",
                ephemeral=True,
            )
            return
        self.picks[interaction.user.id] = choice
        if len(self.picks) < 2:
            await interaction.response.send_message(
                f"Locked in {RPS_CHOICES[choice]}! Waiting for the other player...",
                ephemeral=True,
            )
            return

        p1 = self.picks[self.challenger.id]
        p2 = self.picks[self.opponent.id]
        if p1 == p2:
            outcome = "It's a **tie**!"
        elif RPS_BEATS[p1] == p2:
            outcome = f"{self.challenger.mention} wins!"
        else:
            outcome = f"{self.opponent.mention} wins!"

        for item in self.children:
            item.disabled = True
        self.stop()

        embed = discord.Embed(
            title="Rock Paper Scissors: Result",
            description=(
                f"{self.challenger.mention}: **{RPS_CHOICES[p1]}**\n"
                f"{self.opponent.mention}: **{RPS_CHOICES[p2]}**\n\n"
                f"{outcome}"
            ),
            color=discord.Color.from_rgb(88, 101, 242),
        )
        await interaction.response.edit_message(embed=embed, view=self)
        for player in (self.challenger, self.opponent):
            record_task(interaction.client, player.id, "rps", interaction.channel)

    @discord.ui.button(label="Rock", style=discord.ButtonStyle.secondary)
    async def rock(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._choose(interaction, "rock")

    @discord.ui.button(label="Paper", style=discord.ButtonStyle.secondary)
    async def paper(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._choose(interaction, "paper")

    @discord.ui.button(label="Scissors", style=discord.ButtonStyle.secondary)
    async def scissors(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._choose(interaction, "scissors")


class DuelView(discord.ui.View):
    """Accept/decline buttons for a playful noodle duel."""

    def __init__(self, challenger, opponent):
        super().__init__(timeout=60)
        self.challenger = challenger
        self.opponent = opponent

    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.user.id == self.opponent.id:
            return True
        if interaction.user.id == self.challenger.id:
            await interaction.response.send_message("Wait for your opponent to respond!", ephemeral=True)
            return False
        await interaction.response.send_message("This duel challenge isn't for you!", ephemeral=True)
        return False

    def _disable_all(self):
        for item in self.children:
            item.disabled = True
        self.stop()

    @discord.ui.button(label="Accept Duel", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        self._disable_all()
        hp = {self.challenger.id: 100, self.opponent.id: 100}
        fighters = [self.challenger, self.opponent]
        random.shuffle(fighters)
        log = []
        turn = 0
        while hp[self.challenger.id] > 0 and hp[self.opponent.id] > 0 and turn < 8:
            attacker = fighters[turn % 2]
            defender = fighters[(turn + 1) % 2]
            dmg = random.randint(18, 38)
            hp[defender.id] = max(0, hp[defender.id] - dmg)
            move = random.choice(DUEL_MOVES).format(
                attacker=attacker.display_name, defender=defender.display_name, dmg=dmg)
            log.append(f"• {move} *(HP: {hp[defender.id]})*")
            turn += 1

        if hp[self.challenger.id] == hp[self.opponent.id]:
            winner_line = "Both fighters collapsed into a pile of noodles. It's a draw!"
        else:
            winner = self.challenger if hp[self.challenger.id] > hp[self.opponent.id] else self.opponent
            winner_line = f"**{winner.mention}** wins the noodle duel!"

        embed = discord.Embed(
            title=f"{self.challenger.display_name} vs {self.opponent.display_name}",
            description="\n".join(log) + f"\n\n{winner_line}",
            color=discord.Color.from_rgb(46, 204, 113),
        )
        await interaction.response.edit_message(embed=embed, view=self)
        for fighter in fighters:
            record_task(interaction.client, fighter.id, "duel", interaction.channel)

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        self._disable_all()
        embed = discord.Embed(
            title="Duel Declined",
            description=f"{self.opponent.mention} politely declined {self.challenger.mention}'s duel.",
            color=discord.Color.from_rgb(241, 196, 15),
        )
        await interaction.response.edit_message(embed=embed, view=self)


class ReturnView(discord.ui.View):
    """One button letting the tagged member do the action back."""

    def __init__(self, cog, author, target, key):
        super().__init__(timeout=600)  # under the 15 minutes a slash reply stays editable
        self.cog, self.author, self.target, self.key = cog, author, target, key
        self.message = None
        name = ACTIONS[key][0] if key in ACTIONS else key.title()
        emoji = ACTIONS[key][1] if key in ACTIONS else None
        button = discord.ui.Button(label=f"{name} back", emoji=emoji, style=discord.ButtonStyle.primary)
        button.callback = self.do_back
        self.add_item(button)

    async def interaction_check(self, interaction):
        if not await allow_interaction(interaction):
            return False
        if interaction.user.id != self.target.id:
            await interaction.response.send_message(
                f"Only {self.target.display_name} can use this button.", ephemeral=True)
            return False
        toggles = interaction.client.get_cog("Toggles")
        if toggles and not toggles.allows(interaction.channel, self.key, "fun"):
            await interaction.response.send_message("That command is turned off here.", ephemeral=True)
            return False
        return True

    async def do_back(self, interaction):
        self.stop()  # one use
        await interaction.response.edit_message(view=None)
        await self.cog.act(interaction.client, interaction.guild, interaction.channel,
                           partial(interaction.followup.send, wait=True), self.target, self.author, self.key)

    async def on_timeout(self):
        if self.message:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass


class Fun(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = FunStore()
        self._session = None

    async def cog_unload(self):
        if self._session and not self._session.closed:
            await self._session.close()

    async def _get_session(self):
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4))
        return self._session

    async def _fetch_gif(self, category: str):
        session = await self._get_session()
        endpoints = (
            (f"https://nekos.best/api/v2/{category}", lambda d: d["results"][0]["url"]),
            (f"https://api.waifu.pics/sfw/{category}", lambda d: d["url"]),
        )
        for url, extract in endpoints:
            try:
                async with session.get(url) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return extract(data)
            except Exception:
                continue
        return None

    def _apply_pair_header(self, author, embed, member, key):
        if member.id == author.id:
            return
        count = self.store.bump(author.id, member.id, key)
        verb = ACTION_VERBS[key]
        unit = "time" if count == 1 else "times"
        embed.set_footer(text=f"{verb[:1].upper()}{verb[1:]} each other {count:,} {unit}")

    async def act(self, client, guild, channel, send, author, member, key):
        """Post one social action from author to member, with a button to return it."""
        alone = member.id == author.id
        if key in ACTIONS:
            _, _, templates, self_line = ACTIONS[key]
            gif_category, thumbnail = key, True
        else:
            templates, self_line, gif_category = QUIPS[key]
            thumbnail = False
        line = self_line if alone else random.choice(templates)
        text = line.format(author=author.mention, target=member.mention)
        embed = build_embed(client, guild, None, text, "brand")
        self._apply_pair_header(author, embed, member, key)
        gif = await self._fetch_gif(gif_category)
        if gif:
            embed.set_image(url=gif)
        elif thumbnail:
            embed.set_thumbnail(url=member.display_avatar.url)
        options = {"embed": embed, "allowed_mentions": discord.AllowedMentions(users=[member])}
        real = not alone and not member.bot
        if real:
            options["view"] = ReturnView(self, author, member, key)
        message = await send(**options)
        if real:
            options["view"].message = message
            record_task(client, author.id, "social", channel)

    async def _act(self, ctx, member, key):
        await self.act(self.bot, ctx.guild, ctx.channel, ctx.send, ctx.author, member, key)

    @commands.hybrid_command(name="hug", **meta("hug"))
    @app_commands.describe(member="Who you want to hug")
    @commands.guild_only()
    async def hug(self, ctx, member: discord.Member):
        await self._act(ctx, member, "hug")

    @commands.hybrid_command(name="slap", **meta("slap"))
    @app_commands.describe(member="Who you want to slap")
    @commands.guild_only()
    async def slap(self, ctx, member: discord.Member):
        await self._act(ctx, member, "slap")

    @commands.hybrid_command(name="poke", **meta("poke"))
    @app_commands.describe(member="Who you want to poke")
    @commands.guild_only()
    async def poke(self, ctx, member: discord.Member):
        await self._act(ctx, member, "poke")

    @commands.hybrid_command(name="pat", **meta("pat"))
    @app_commands.describe(member="Who you want to headpat")
    @commands.guild_only()
    async def pat(self, ctx, member: discord.Member):
        await self._act(ctx, member, "pat")

    @commands.hybrid_command(name="bonk", **meta("bonk"))
    @app_commands.describe(member="Who you want to bonk")
    @commands.guild_only()
    async def bonk(self, ctx, member: discord.Member):
        await self._act(ctx, member, "bonk")

    @commands.hybrid_command(name="highfive", **meta("highfive"))
    @app_commands.describe(member="Who you want to high-five")
    @commands.guild_only()
    async def highfive(self, ctx, member: discord.Member):
        await self._act(ctx, member, "highfive")

    @commands.hybrid_command(name="cuddle", **meta("cuddle"))
    @app_commands.describe(member="Who you want to cuddle")
    @commands.guild_only()
    async def cuddle(self, ctx, member: discord.Member):
        await self._act(ctx, member, "cuddle")

    @commands.hybrid_command(name="roast", **meta("roast"))
    @app_commands.describe(member="Who you want to roast")
    @commands.guild_only()
    async def roast(self, ctx, member: discord.Member):
        await self._act(ctx, member, "roast")

    @commands.hybrid_command(name="compliment", **meta("compliment"))
    @app_commands.describe(member="Who you want to compliment")
    @commands.guild_only()
    async def compliment(self, ctx, member: discord.Member):
        await self._act(ctx, member, "compliment")

    @commands.hybrid_command(name="ship", **meta("ship"))
    @app_commands.describe(member="First member", member2="Second member (defaults to you)")
    @commands.guild_only()
    async def ship(self, ctx, member: discord.Member, member2: discord.Member = None):
        first, second = (member, member2) if member2 else (ctx.author, member)
        ids = sorted((first.id, second.id))
        digest = hashlib.sha256(f"{ids[0]}:{ids[1]}".encode()).digest()
        score = int.from_bytes(digest[:2], "big") % 101

        n1, n2 = first.display_name, second.display_name
        ship_name = n1[:max(2, len(n1) // 2)] + n2[len(n2) // 2:]

        if score >= 85:
            verdict = "Soulmates! Call the wedding planner."
        elif score >= 60:
            verdict = "Great match! Definitely sharing noodles."
        elif score >= 35:
            verdict = "Could work with a little effort!"
        else:
            verdict = "Better off as chaotic friends."

        embed = make_embed(
            ctx,
            f"Ship: {ship_name}",
            f"{first.mention} × {second.mention}\n\n"
            f"`{_bar(score)}` **{score}%**\n{verdict}",
            "brand",
        )
        gif = await self._fetch_gif("blush" if score >= 60 else "cry")
        if gif:
            embed.set_image(url=gif)
        await ctx.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
        record_task(self.bot, ctx.author.id, "match", ctx.channel)

    @commands.hybrid_command(name="vibecheck", **meta("vibecheck"))
    @app_commands.describe(member="Member to vibe-check (defaults to you)")
    @commands.guild_only()
    async def vibecheck(self, ctx, member: discord.Member = None):
        target = member or ctx.author
        score = random.randint(0, 100)
        if score >= 80:
            status = "Immaculate, radiating pure main-character energy."
        elif score >= 50:
            status = "Pretty chill, cruising smoothly."
        elif score >= 25:
            status = "A little crusty, needs snacks and a nap."
        else:
            status = "Vibe emergency! Deploy emergency noodles immediately!"

        embed = make_embed(
            ctx,
            None,
            f"{target.mention}'s current vibe:\n`{_bar(score)}` **{score}%**\n{status}",
            "brand",
        )
        gif = await self._fetch_gif("dance" if score >= 50 else "pout")
        if gif:
            embed.set_image(url=gif)
        else:
            embed.set_thumbnail(url=target.display_avatar.url)
        await ctx.send(embed=embed, allowed_mentions=discord.AllowedMentions(users=[target]))
        record_task(self.bot, ctx.author.id, "match", ctx.channel)

    @commands.hybrid_command(name="rps", **meta("rps"))
    @app_commands.describe(member="Who you want to challenge")
    @commands.guild_only()
    async def rps(self, ctx, member: discord.Member):
        if member.id == ctx.author.id:
            await reply(ctx, "Invalid opponent", "You can't play Rock Paper Scissors against yourself!", "warning")
            return
        if member.bot:
            await reply(ctx, "Invalid opponent", "Pick another human member to challenge!", "warning")
            return
        embed = make_embed(
            ctx,
            "Rock Paper Scissors",
            f"{ctx.author.mention} challenged {member.mention}!\nBoth players, pick your move below.",
            "brand",
        )
        await ctx.send(
            embed=embed,
            view=RpsView(ctx.author, member),
            allowed_mentions=discord.AllowedMentions(users=[member]),
        )

    @commands.hybrid_command(name="duel", **meta("duel"))
    @app_commands.describe(member="Who you want to duel")
    @commands.guild_only()
    async def duel(self, ctx, member: discord.Member):
        if member.id == ctx.author.id:
            await reply(ctx, "Invalid opponent", "You can't duel yourself!", "warning")
            return
        if member.bot:
            await reply(ctx, "Invalid opponent", "Pick another human member to duel!", "warning")
            return
        embed = make_embed(
            ctx,
            "Noodle Duel Challenge",
            f"{ctx.author.mention} challenged {member.mention} to a noodle duel!\n"
            f"{member.mention}, click **Accept Duel** or **Decline** below.",
            "brand",
        )
        await ctx.send(
            embed=embed,
            view=DuelView(ctx.author, member),
            allowed_mentions=discord.AllowedMentions(users=[member]),
        )


async def setup(bot):
    await bot.add_cog(Fun(bot))
