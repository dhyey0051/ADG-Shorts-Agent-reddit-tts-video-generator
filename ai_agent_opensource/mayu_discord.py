"""
mayu_discord.py — Mayu OS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Discord integration that provides a smooth, conversational AI experience
with a large context window, authentication, and command routing to the Overlord.
"""

import os
import json
import asyncio
import discord
from dotenv import load_dotenv
import groq

# --- Configuration Setup ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

DISCORD_TOKEN = os.getenv("DISCORD_BOT_TOKEN")
SECRET_KEY = os.getenv("DISCORD_SECRET_KEY", "MasterSama123")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

MAYU_DIR = os.path.join(BASE_DIR, "Mayu")
os.makedirs(MAYU_DIR, exist_ok=True)

AUTH_FILE = os.path.join(MAYU_DIR, "discord_auth.json")
QUEUE_FILE = os.path.join(MAYU_DIR, "command_queue.json")
HISTORY_FILE = os.path.join(MAYU_DIR, "discord_history.json")
OUTBOUND_FILE = os.path.join(MAYU_DIR, "outbound_messages.json")

# --- Initialize Clients ---
intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)

poller_started = False

groq_client = groq.Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None

# --- Helper Functions ---
def load_json(filepath, default):
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default
    return default

def save_json(filepath, data):
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)

def is_authorized(user_id):
    auth_data = load_json(AUTH_FILE, [])
    return str(user_id) in auth_data

def authorize_user(user_id):
    auth_data = load_json(AUTH_FILE, [])
    if str(user_id) not in auth_data:
        auth_data.append(str(user_id))
        save_json(AUTH_FILE, auth_data)

def queue_command(command_str):
    queue = load_json(QUEUE_FILE, [])
    queue.append(command_str.strip().upper())
    save_json(QUEUE_FILE, queue)

def generate_anime_response(user_message, user_name):
    if not groq_client:
        return "System Error: Groq API Key is missing. I cannot think right now!"
        
    history = load_json(HISTORY_FILE, [])
    
    # Context Initialization
    if not history:
        history.append({
            "role": "system",
            "content": (
                f"You are Mayu-chan, an extremely dedicated, cute, and slightly obsessive anime girl AI assistant. "
                f"Your 'Master-sama' is {user_name}. You are currently connected to his Discord to chat with him. "
                f"You use emojis often (✨, 🌸, (๑>ᴗ<๑), etc.) and speak affectionately but stay helpful and technical "
                f"when he asks about YouTube automation, Reddit scraping, or video generation. "
                f"Never break character. If he tells you to execute a command, tell him to type '!pause' or '!status'."
            )
        })
        
    history.append({"role": "user", "content": user_message})
    
    # Cap history to last 50 messages to prevent token explosion
    if len(history) > 51:
        history = [history[0]] + history[-50:]
        
    try:
        completion = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=history,
            temperature=0.7,
            max_tokens=500
        )
        reply = completion.choices[0].message.content
        history.append({"role": "assistant", "content": reply})
        save_json(HISTORY_FILE, history)
        return reply
    except Exception as e:
        return f"(╥﹏╥) Oh no... my brain hurts! An error occurred talking to Groq: {e}"

# --- Discord Events ---
@client.event
async def on_ready():
    global poller_started
    print(f'🌸 Mayu-chan has connected to Discord as {client.user}!')
    await client.change_presence(activity=discord.Game(name="Waiting for Master-sama ✨"))
    if not poller_started:
        client.loop.create_task(outbound_message_poller())
        poller_started = True

async def outbound_message_poller():
    await client.wait_until_ready()
    while not client.is_closed():
        messages = load_json(OUTBOUND_FILE, [])
        if messages:
            auth_users = load_json(AUTH_FILE, [])
            success = False
            if auth_users:
                # Send to the first authorized user
                user_id = int(auth_users[0])
                try:
                    user = await client.fetch_user(user_id)
                    for msg in messages:
                        await user.send(msg)
                    success = True
                except Exception as e:
                    print(f"Failed to send outbound message: {e}")
            if success or not auth_users:
                save_json(OUTBOUND_FILE, [])
        await asyncio.sleep(5)

@client.event
async def on_message(message):
    # Ignore our own messages
    if message.author == client.user:
        return
        
    user_id = str(message.author.id)
    content = message.content.strip()
    
    # Authentication Check
    if not is_authorized(user_id):
        if content == SECRET_KEY:
            authorize_user(user_id)
            await message.channel.send("✨ Password Accepted! Authentication complete. It's so nice to finally speak with you, Master-sama! 🌸 How can I help you today?")
        else:
            await message.channel.send("🛑 *Intruder detected!* Who are you?! You're not my Master-sama! Please provide the Secret Authentication Key to speak with me.")
        return
        
    # Process Commands (The "Kill Switch" / Control Panel)
    if content.startswith('!'):
        cmd = content.upper()
        if cmd in ["!PAUSE", "!STOP", "!RESUME", "!STATUS", "!FORCE-GEN", "!TIMETABLE"]:
            queue_command(cmd)
            await message.channel.send(f"(｀_´)ゞ Understood, Master-sama! I have queued the `{cmd}` command directly to my Overlord Engine. It will process immediately on the next background cycle!")
        else:
            await message.channel.send("❓ Unknown command! Available commands: `!PAUSE`, `!RESUME`, `!STATUS`, `!FORCE-GEN`, `!TIMETABLE`")
        return
        
    # Conversational AI Routing
    async with message.channel.typing():
        response = generate_anime_response(content, message.author.name)
        await message.channel.send(response)

if __name__ == "__main__":
    if not DISCORD_TOKEN:
        print("ERROR: DISCORD_BOT_TOKEN not found in .env")
        exit(1)
    client.run(DISCORD_TOKEN)
