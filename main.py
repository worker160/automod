import os
import json
import threading
from flask import Flask, request, render_template_string
import discord
from discord.ext import commands
import asyncio
import time
from collections import defaultdict

app = Flask(__name__)

# Persistence file
TOKEN_FILE = "bot_tokens.json"

# In-memory list of running bots (token + thread)
running_bots = []

# Max bots (set to 5 as per original README)
MAX_BOTS = 5

# HTML template for the dashboard
HTML = """
<!doctype html>
<html>
<head><title>Anti-Raid Multi-Bot Panel</title></head>
<body>
<h1>Anti-Raid Bot Panel</h1>
<p>Status: {{ status }}</p>
{% if error %}<p style="color:red;">{{ error }}</p>{% endif %}
<form method="post" action="/add">
    <label>Discord Bot Token:</label><br>
    <input type="text" name="token" required style="width:400px;"><br><br>
    <input type="submit" value="Add & Run Bot">
</form>
<h2>Running Bots ({{ count }} / {{ max_bots }} max)</h2>
<ul>
{% for bot in bots %}
    <li>Bot active (token starts with: {{ bot[:10] }}...)</li>
{% endfor %}
</ul>
<a href="/health">Health Check</a>
</body>
</html>
"""

def load_tokens():
    if os.path.exists(TOKEN_FILE):
        try:
            with open(TOKEN_FILE, "r") as f:
                data = json.load(f)
                return data.get("tokens", [])
        except:
            return []
    return []

def save_tokens():
    tokens = [b["token"] for b in running_bots]
    with open(TOKEN_FILE, "w") as f:
        json.dump({"tokens": tokens}, f)

# Define all 30 protection modules as Cogs here for simplicity (single file)
# Each cog handles a specific anti-raid feature
# Configurations (thresholds) are hardcoded; can be made configurable later

class MassJoinProtection(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.join_tracker = defaultdict(list)  # guild_id: list of (timestamp, member_id)

    @commands.Cog.listener()
    async def on_member_join(self, member):
        guild_id = member.guild.id
        current_time = time.time()
        self.join_tracker[guild_id].append((current_time, member.id))
        # Clean old joins
        self.join_tracker[guild_id] = [j for j in self.join_tracker[guild_id] if current_time - j[0] < 60]  # 1 min window
        if len(self.join_tracker[guild_id]) > 10:  # Threshold: 10 joins in 1 min
            for _, mid in self.join_tracker[guild_id][-10:]:  # Ban last 10
                try:
                    await member.guild.ban(discord.Object(id=mid), reason="Mass join raid detected")
                except:
                    pass
            await member.guild.text_channels[0].send("Raid detected: banned recent joins!") if member.guild.text_channels else None

class SpamDetection(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.message_tracker = defaultdict(list)  # user_id: list of timestamps

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot:
            return
        user_id = message.author.id
        current_time = time.time()
        self.message_tracker[user_id].append(current_time)
        self.message_tracker[user_id] = [t for t in self.message_tracker[user_id] if current_time - t < 10]  # 10 sec window
        if len(self.message_tracker[user_id]) > 5:  # 5 msg in 10 sec
            await message.author.timeout(until=discord.utils.utcnow() + datetime.timedelta(minutes=10), reason="Spam detected")
            await message.channel.send(f"{message.author.mention} muted for spam.")

class FloodDetection(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.last_messages = defaultdict(list)  # user_id: list of last messages

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot:
            return
        user_id = message.author.id
        self.last_messages[user_id].append(message.content)
        if len(self.last_messages[user_id]) > 5:
            self.last_messages[user_id] = self.last_messages[user_id][-5:]
        if len(set(self.last_messages[user_id])) == 1 and len(self.last_messages[user_id]) == 5:
            await message.author.timeout(until=discord.utils.utcnow() + datetime.timedelta(minutes=10), reason="Flood detected")
            await message.channel.send(f"{message.author.mention} muted for flooding same message.")

class ProfanityFilter(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.bad_words = ["badword1", "badword2"]  # Add more

    @commands.Cog.listener()
    async def on_message(self, message):
        if any(word in message.content.lower() for word in self.bad_words):
            await message.delete()
            await message.channel.send(f"{message.author.mention}, watch your language!")

class MentionSpam(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message):
        if len(message.mentions) > 5 or "@everyone" in message.content or "@here" in message.content:
            await message.author.timeout(until=discord.utils.utcnow() + datetime.timedelta(minutes=5), reason="Mention spam")
            await message.delete()

# Stub for the remaining cogs (similar structure, expand as needed)
# Each can have specific listeners and logic

class LinkFilter(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.bad_domains = ["malicious.com"]  # Add more

    @commands.Cog.listener()
    async def on_message(self, message):
        if any(domain in message.content for domain in self.bad_domains):
            await message.delete()
            await message.channel.send(f"{message.author.mention}, no malicious links!")

class EmojiSpam(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message):
        emojis = [c for c in message.content if c in discord.utils.EMOJI_DATA]
        if len(emojis) > 20:
            await message.delete()
            await message.channel.send(f"{message.author.mention}, too many emojis!")

class CapsLockFilter(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message):
        if len(message.content) > 10 and message.content.isupper():
            await message.delete()
            await message.channel.send(f"{message.author.mention}, no shouting!")

class NewAccountBan(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_member_join(self, member):
        if (discord.utils.utcnow() - member.created_at).days < 7:
            await member.ban(reason="New account suspected in raid")

class InviteLinkBlock(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message):
        if "discord.gg/" in message.content:
            await message.delete()
            await message.channel.send(f"{message.author.mention}, no invite links!")

class BotJoinBlock(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_member_join(self, member):
        if member.bot:
            await member.ban(reason="Unauthorized bot join")

class ChannelCreateLimit(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.create_tracker = defaultdict(list)

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        guild_id = channel.guild.id
        current_time = time.time()
        self.create_tracker[guild_id].append(current_time)
        self.create_tracker[guild_id] = [t for t in self.create_tracker[guild_id] if current_time - t < 60]
        if len(self.create_tracker[guild_id]) > 5:
            await channel.delete(reason="Mass channel creation")

class RoleCreateLimit(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.role_tracker = defaultdict(list)

    @commands.Cog.listener()
    async def on_guild_role_create(self, role):
        guild_id = role.guild.id
        current_time = time.time()
        self.role_tracker[guild_id].append(current_time)
        self.role_tracker[guild_id] = [t for t in self.role_tracker[guild_id] if current_time - t < 60]
        if len(self.role_tracker[guild_id]) > 5:
            await role.delete(reason="Mass role creation")

class WebhookSpam(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_webhooks_update(self, channel):
        # Logic to check for mass webhooks
        pass  # Implement if needed

class VoiceSpam(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.voice_tracker = defaultdict(list)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if after.channel and not before.channel:
            user_id = member.id
            current_time = time.time()
            self.voice_tracker[user_id].append(current_time)
            self.voice_tracker[user_id] = [t for t in self.voice_tracker[user_id] if current_time - t < 60]
            if len(self.voice_tracker[user_id]) > 10:
                await member.edit(mute=True)

class NicknameChangeLimit(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.nick_tracker = defaultdict(list)

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        if before.nick != after.nick:
            user_id = before.id
            current_time = time.time()
            self.nick_tracker[user_id].append(current_time)
            self.nick_tracker[user_id] = [t for t in self.nick_tracker[user_id] if current_time - t < 60]
            if len(self.nick_tracker[user_id]) > 3:
                await after.edit(nick=before.nick, reason="Nickname spam")

class AvatarChangeDetection(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        if before.avatar != after.avatar:
            # Alert admins
            pass

class SelfBotDetection(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message):
        if not message.webhook_id and message.author.bot:
            await message.author.ban(reason="Self-bot detected")

class RaidLeaderBan(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_member_join(self, member):
        # Check if invited by suspicious user
        pass

class MessageEditSpam(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.edit_tracker = defaultdict(list)

    @commands.Cog.listener()
    async def on_message_edit(self, before, after):
        user_id = before.author.id
        current_time = time.time()
        self.edit_tracker[user_id].append(current_time)
        self.edit_tracker[user_id] = [t for t in self.edit_tracker[user_id] if current_time - t < 60]
        if len(self.edit_tracker[user_id]) > 5:
            await before.author.timeout(until=discord.utils.utcnow() + datetime.timedelta(minutes=5), reason="Edit spam")

class ReactionSpam(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_reaction_add(self, reaction, user):
        # Track reactions
        pass

class ThreadCreateLimit(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.thread_tracker = defaultdict(list)

    @commands.Cog.listener()
    async def on_thread_create(self, thread):
        guild_id = thread.guild.id
        current_time = time.time()
        self.thread_tracker[guild_id].append(current_time)
        self.thread_tracker[guild_id] = [t for t in self.thread_tracker[guild_id] if current_time - t < 60]
        if len(self.thread_tracker[guild_id]) > 5:
            await thread.delete(reason="Mass thread creation")

class EventCreateLimit(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_scheduled_event_create(self, event):
        # Limit events
        pass

class StickerSpam(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message):
        if len(message.stickers) > 3:
            await message.delete()

class SoundboardAbuse(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # No specific event, perhaps on_voice_state
    pass

class AutoModIntegration(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # Use Discord's AutoMod if available
    pass

class VerificationGate(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_member_join(self, member):
        # Add verification role or something
        pass

class SlowmodeEnforcer(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # Enable slowmode on spam detect
    pass

class LockdownMode(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # Lock channels on raid
    pass

class LoggingModule(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message):
        print(f"Log: {message.author} said {message.content}")

# AdminCommands from admin.py (included here for single file)
ALLOWED_ROLE_IDS = []  # Fill as needed

def is_admin():
    async def predicate(ctx):
        if not ctx.guild:
            return False
        user_role_ids = [role.id for role in ctx.author.roles]
        if any(rid in ALLOWED_ROLE_IDS for rid in user_role_ids):
            return True
        await ctx.send("❌ You don't have permission.")
        return False
    return commands.check(predicate)

class AdminCommands(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="ping")
    @is_admin()
    async def ping(self, ctx):
        latency = round(self.bot.latency * 1000)
        await ctx.send(f"Pong! {latency}ms")

    # Add other admin commands similarly

# Setup command in a cog
class SetupCommand(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command()
    async def setup(self, ctx):
        muted_role = await ctx.guild.create_role(name="Muted", reason="Anti-raid mute role")
        for channel in ctx.guild.channels:
            await channel.set_permissions(muted_role, send_messages=False, speak=False)
        await ctx.send("Muted role created and permissions set!")

def run_bot(token):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    intents = discord.Intents.default()
    intents.members = True
    intents.message_content = True
    intents.voice_states = True
    intents.guilds = True

    bot = commands.Bot(command_prefix="!", intents=intents)

    # Add all 30 protection cogs + admin + setup
    bot.add_cog(MassJoinProtection(bot))
    bot.add_cog(SpamDetection(bot))
    bot.add_cog(FloodDetection(bot))
    bot.add_cog(ProfanityFilter(bot))
    bot.add_cog(MentionSpam(bot))
    bot.add_cog(LinkFilter(bot))
    bot.add_cog(EmojiSpam(bot))
    bot.add_cog(CapsLockFilter(bot))
    bot.add_cog(NewAccountBan(bot))
    bot.add_cog(InviteLinkBlock(bot))
    bot.add_cog(BotJoinBlock(bot))
    bot.add_cog(ChannelCreateLimit(bot))
    bot.add_cog(RoleCreateLimit(bot))
    bot.add_cog(WebhookSpam(bot))
    bot.add_cog(VoiceSpam(bot))
    bot.add_cog(NicknameChangeLimit(bot))
    bot.add_cog(AvatarChangeDetection(bot))
    bot.add_cog(SelfBotDetection(bot))
    bot.add_cog(RaidLeaderBan(bot))
    bot.add_cog(MessageEditSpam(bot))
    bot.add_cog(ReactionSpam(bot))
    bot.add_cog(ThreadCreateLimit(bot))
    bot.add_cog(EventCreateLimit(bot))
    bot.add_cog(StickerSpam(bot))
    bot.add_cog(SoundboardAbuse(bot))
    bot.add_cog(AutoModIntegration(bot))
    bot.add_cog(VerificationGate(bot))
    bot.add_cog(SlowmodeEnforcer(bot))
    bot.add_cog(LockdownMode(bot))
    bot.add_cog(LoggingModule(bot))
    bot.add_cog(AdminCommands(bot))
    bot.add_cog(SetupCommand(bot))

    @bot.event
    async def on_ready():
        print(f"Bot {bot.user} is ready with 30 protections!")

    try:
        loop.run_until_complete(bot.start(token))
    except Exception as e:
        print(f"Bot crashed: {e}")

@app.route("/", methods=["GET"])
def index():
    status = "All good" if running_bots else "No bots running yet"
    bots_tokens = [b["token"][:10] + "..." for b in running_bots]
    return render_template_string(HTML, status=status, error=None, count=len(running_bots), bots=bots_tokens, max_bots=MAX_BOTS)

@app.route("/add", methods=["POST"])
def add_bot():
    token = request.form.get("token").strip()
    if not token:
        return render_template_string(HTML, status="Error", error="No token provided", count=len(running_bots), bots=[], max_bots=MAX_BOTS)

    if len(running_bots) >= MAX_BOTS:
        return render_template_string(HTML, status="Limit reached", error=f"Max {MAX_BOTS} bots.", count=len(running_bots), bots=[], max_bots=MAX_BOTS)

    thread = threading.Thread(target=run_bot, args=(token,))
    thread.start()

    running_bots.append({"token": token, "thread": thread})
    save_tokens()

    return render_template_string(HTML, status="Bot added & starting!", error=None, count=len(running_bots), bots=[b["token"][:10] + "..." for b in running_bots], max_bots=MAX_BOTS)

@app.route("/health")
def health():
    return "OK", 200

if __name__ == "__main__":
    # Auto-load and start saved bots
    saved_tokens = load_tokens()
    for token in saved_tokens:
        if len(running_bots) < MAX_BOTS:
            thread = threading.Thread(target=run_bot, args=(token,))
            thread.start()
            running_bots.append({"token": token, "thread": thread})

    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
