import os
import sys
import time
import json
import random
import subprocess
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from typing import List, Dict
import imaplib
import smtplib
import email
from email.message import EmailMessage

from loguru import logger
from playwright.sync_api import sync_playwright

try:
    import groq
except ImportError:
    groq = None

BASE_DIR = r"/path/to/ai_agent"
MAYU_DIR = os.path.join(BASE_DIR, "Mayu")
RUNNER_FILE = os.path.join(BASE_DIR, "_adg_runner.py")
UPLOADER_FILE = os.path.join(BASE_DIR, "uploader_pipe.py")

# Ensure Mayu base dir exists
os.makedirs(MAYU_DIR, exist_ok=True)

# Configure loguru
log_file = os.path.join(MAYU_DIR, "logs", "mayu.log")
os.makedirs(os.path.dirname(log_file), exist_ok=True)
logger.add(log_file, rotation="10 MB", level="INFO")

# Load environment variables for email/groq
from dotenv import load_dotenv
load_dotenv(os.path.join(BASE_DIR, ".env"))

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
MAYU_EMAIL = os.getenv("MAYU_EMAIL", "").replace('\xa0', '').strip() if os.getenv("MAYU_EMAIL") else None
MAYU_EMAIL_PASSWORD = os.getenv("MAYU_EMAIL_PASSWORD", "").replace('\xa0', '').strip() if os.getenv("MAYU_EMAIL_PASSWORD") else None
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").replace('\xa0', '').strip() if os.getenv("ADMIN_EMAIL") else None
IMAP_SERVER = os.getenv("IMAP_SERVER", "imap.gmail.com").strip()
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com").strip()

if GROQ_API_KEY and groq:
    groq_client = groq.Groq(api_key=GROQ_API_KEY)
else:
    groq_client = None


@dataclass
class ChannelProfile:
    channel_name: str
    safe_way_strategy: dict
    rival_urls: list
    dopamine_score: float
    profile_dir: str
    paused: bool = False
    preferred_subreddit: str = ""
    visual_style: str = ""
    upload_schedule: dict = field(default_factory=dict)
    inventory_path: str = ""
    historical_strategies: list = field(default_factory=list)
    creation_date: str = ""
    viral_threshold: int = 1000
    viral_count: int = 0
    subreddit_list: list = field(default_factory=list)
    genre_mapping: dict = field(default_factory=dict)


def get_user_dir(channel_name: str) -> str:
    """Creates and returns a completely separated workspace for a channel."""
    channel_dir = os.path.join(MAYU_DIR, channel_name)
    subdirs = ["scripts", "final_videos", "logs", "analytics", "history"]
    for subdir in subdirs:
        os.makedirs(os.path.join(channel_dir, subdir), exist_ok=True)
    
    # Initialize memory if not exists
    memory_file = os.path.join(channel_dir, "memory.json")
    if not os.path.exists(memory_file):
        with open(memory_file, "w") as f:
            json.dump({
                "dopamine_score": 100.0,
                "paused": False,
                "active_safe_way": {},
                "creation_date": datetime.now().isoformat(),
                "viral_threshold": 1000,
                "viral_count": 0
            }, f, indent=4)
            
    # Initialize lists.json for testing phase randomly selecting subreddits and BG videos
    lists_file = os.path.join(channel_dir, "lists.json")
    if not os.path.exists(lists_file):
        with open(lists_file, "w") as f:
            json.dump({
                "subreddits": ["AmItheAsshole", "TrueOffMyChest", "pettyrevenge"],
                "genres": {
                    "AmItheAsshole": "Minecraft Parkour",
                    "TrueOffMyChest": "GTA V Racing",
                    "pettyrevenge": "Satisfying Sand"
                }
            }, f, indent=4)

    # Initialize empty upload ledger
    ledger_file = os.path.join(channel_dir, "analytics", "upload_ledger.json")
    if not os.path.exists(ledger_file):
        with open(ledger_file, "w") as f:
            json.dump([], f)
            
    return channel_dir


def load_channel_profile(channel_name: str) -> ChannelProfile:
    channel_dir = get_user_dir(channel_name)
    memory_file = os.path.join(channel_dir, "memory.json")
    try:
        with open(memory_file, "r") as f:
            memory = json.load(f)
    except Exception as e:
        logger.error(f"Failed to load memory for {channel_name}: {e}")
        memory = {"dopamine_score": 100.0, "paused": False, "active_safe_way": {}, "creation_date": datetime.now().isoformat()}

    import channel_manager
    global_channels = channel_manager.load_channels()
    c_data = global_channels.get(channel_name, {})
    sub_list = c_data.get("subreddits", c_data.get("locked_threads", ["AmItheAsshole"]))
    
    pref_sub = memory.get("preferred_subreddit")
    if not pref_sub or pref_sub not in sub_list:
        pref_sub = sub_list[0] if sub_list else "AmItheAsshole"

    return ChannelProfile(
        channel_name=channel_name,
        safe_way_strategy=memory.get("active_safe_way", {}),
        rival_urls=c_data.get("rival_urls", []),
        dopamine_score=memory.get("dopamine_score", 100.0),
        profile_dir=channel_dir,
        paused=memory.get("paused", False),
        preferred_subreddit=pref_sub,
        visual_style=memory.get("visual_style", "classic"),
        inventory_path=os.path.join(channel_dir, "final_videos"),
        creation_date=memory.get("creation_date", datetime.now().isoformat()),
        viral_threshold=memory.get("viral_threshold", 1000),
        viral_count=memory.get("viral_count", 0),
        subreddit_list=sub_list,
        genre_mapping={}
    )


def load_channel_profiles() -> List[ChannelProfile]:
    profiles = []
    
    import channel_manager
    global_channels = channel_manager.load_channels()
    
    if not os.path.exists(PROFILES_DIR):
        return profiles
        
    for channel_name in os.listdir(PROFILES_DIR):
        channel_dir = os.path.join(PROFILES_DIR, channel_name)
        if not os.path.isdir(channel_dir):
            continue
            
        profiles.append(load_channel_profile(channel_name))
    return profiles


def save_channel_profile(profile: ChannelProfile):
    memory_file = os.path.join(profile.profile_dir, "memory.json")
    with open(memory_file, "w") as f:
        json.dump({
            "dopamine_score": profile.dopamine_score,
            "paused": profile.paused,
            "active_safe_way": profile.safe_way_strategy,
            "preferred_subreddit": profile.preferred_subreddit,
            "visual_style": profile.visual_style,
            "creation_date": profile.creation_date,
            "viral_threshold": profile.viral_threshold,
            "viral_count": profile.viral_count
        }, f, indent=4)


def append_to_ledger(profile: ChannelProfile, video_data: dict):
    ledger_file = os.path.join(profile.profile_dir, "analytics", "upload_ledger.json")
    try:
        with open(ledger_file, "r") as f:
            ledger = json.load(f)
    except Exception:
        ledger = []
        
    ledger.append(video_data)
    
    with open(ledger_file, "w") as f:
        json.dump(ledger, f, indent=4)


# --- EMERGENCY ALERT SYSTEM ---
def send_email(subject: str, body: str, html_body: str = None):
    if not all([MAYU_EMAIL, MAYU_EMAIL_PASSWORD, ADMIN_EMAIL]):
        logger.warning(f"Email credentials not set. Would have sent: {subject}")
        return

    try:
        msg = EmailMessage()
        msg.set_content(body)
        if html_body:
            msg.add_alternative(html_body, subtype='html')
        msg['Subject'] = subject
        msg['From'] = MAYU_EMAIL
        msg['To'] = ADMIN_EMAIL

        with smtplib.SMTP_SSL(SMTP_SERVER, 465) as server:
            server.login(MAYU_EMAIL, MAYU_EMAIL_PASSWORD)
            server.send_message(msg)
        logger.info(f"Email sent: {subject}")
    except Exception as e:
        logger.error(f"Failed to send email: {e}")


def emergency_alert(channel_name: str, error_source: str, exception: Exception):
    logger.error(f"SYSTEM ALERT - {channel_name} - {error_source}: {exception}")
    subject = f"⚠️ Mayu-chan's Emergency Alert! - {channel_name} ⚠️"
    body = f"Master-sama! Something went wrong! 😭\n\nChannel: {channel_name}\nTimestamp: {datetime.now()}\nError Source: {error_source}\nException: {str(exception)}\n\nDon't worry, I'm attempting a recovery right now! *determined nod*"
    send_email(subject, body)
    
    # Send to Discord Outbound Queue
    outbound_file = os.path.join(MAYU_DIR, "outbound_messages.json")
    try:
        if os.path.exists(outbound_file):
            with open(outbound_file, "r") as f:
                msgs = json.load(f)
        else:
            msgs = []
        msgs.append(body)
        with open(outbound_file, "w") as f:
            json.dump(msgs, f, indent=4)
    except Exception:
        pass


def _global_exception_handler(exc_type, exc_value, exc_traceback):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    emergency_alert("GLOBAL", "Unhandled Exception (Global Hook)", exc_value)
    sys.__excepthook__(exc_type, exc_value, exc_traceback)

sys.excepthook = _global_exception_handler


# --- PLAYWRIGHT RIVAL SPY ENGINE ---
def spy_on_rivals(profile: ChannelProfile):
    # Global rivals list
    global_rivals = [
        "https://www.youtube.com/@TheRedditReader475",
        "https://www.youtube.com/@storiesclock",
        "https://www.youtube.com/@DengWenhua-zk2jf",
        "https://www.youtube.com/@RedditLab3"
    ]
        
    logger.info(f"[{profile.channel_name}] Spying on Popular tab of global rivals...")
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            results = []
            for url in global_rivals:
                popular_url = url.rstrip('/') + "/shorts?sort=p" # YouTube Shorts Popular sort
                try:
                    page.goto(popular_url, timeout=30000)
                    time.sleep(3) # Allow JS to load shorts
                    
                    # Scrape top 5 popular shorts titles
                    titles = page.evaluate('''() => {
                        let elements = document.querySelectorAll('span#video-title, yt-formatted-string#video-title');
                        let texts = [];
                        for (let i=0; i<Math.min(5, elements.length); i++) {
                            texts.push(elements[i].innerText);
                        }
                        return texts;
                    }''')
                    
                    results.append({
                        "rival": url,
                        "scraped_at": str(datetime.now()),
                        "popular_titles": titles
                    })
                except Exception as e:
                    logger.error(f"Failed to scrape rival {url}: {e}")
            browser.close()
            
        rivals_file = os.path.join(profile.profile_dir, "analytics", "rival_data_latest.json")
        os.makedirs(os.path.dirname(rivals_file), exist_ok=True)
        with open(rivals_file, "w") as f:
            json.dump(results, f, indent=4)
        logger.info(f"[{profile.channel_name}] Rival Popular data saved.")
    except Exception as e:
        emergency_alert(profile.channel_name, "Playwright Scraper", e)


# --- AI COMPETITIVE ANALYSIS & METADATA ---
def analyze_competitive_data(profile: ChannelProfile) -> dict:
    if not groq_client:
        logger.warning("Groq client not initialized. Skipping competitive analysis.")
        return {}

    logger.info(f"[{profile.channel_name}] Running AI Competitive Analysis...")
    rivals_file = os.path.join(profile.profile_dir, "analytics", "rival_data_latest.json")
    if not os.path.exists(rivals_file):
        return {}

    try:
        with open(rivals_file, "r") as f:
            data = json.dumps(json.load(f))

        prompt = f"Analyze this rival data and output an exploration strategy as JSON with keys: topic, time, hashtags. Data: {data}"
        
        chat_completion = groq_client.chat.completions.create(
            messages=[{"role": "user", "content": prompt}],
            model="llama-3.1-8b-instant",
            response_format={"type": "json_object"}
        )
        
        result = json.loads(chat_completion.choices[0].message.content)
        logger.info(f"[{profile.channel_name}] AI Strategy Generated: {result}")
        return result
    except Exception as e:
        emergency_alert(profile.channel_name, "AI Competitive Analysis", e)
        return {}

def analyze_script_context(profile: ChannelProfile, script_content: str) -> dict:
    if not groq_client:
        return {"title": "Generic Title", "description": "Generic Description", "hashtags": ["#shorts"]}

    try:
        prompt = f"Extract story drivers, themes, and output JSON with 'title', 'description', 'hashtags' for this script:\n{script_content}"
        chat_completion = groq_client.chat.completions.create(
            messages=[{"role": "user", "content": prompt}],
            model="llama-3.1-8b-instant",
            response_format={"type": "json_object"}
        )
        return json.loads(chat_completion.choices[0].message.content)
    except Exception as e:
        logger.error(f"Contextual Metadata Engine failed: {e}")
        return {"title": "Fallback Title", "description": "Fallback Description", "hashtags": ["#shorts"]}


# --- UPLOAD CONFLICT PROTECTION ---
def resolve_upload_conflicts(channel_profiles: List[ChannelProfile]):
    logger.info("Scheduling Uploads: Targeting 2 US Prime Slots (EST)...")
    
    for profile in channel_profiles:
        # Slot 1: Morning/Mid-day Commute (EST)
        slot1_hour = random.randint(7, 12)
        slot1_min = random.randint(0, 59)
        
        # Slot 2: Evening Prime Time (EST)
        slot2_hour = random.randint(15, 20)
        slot2_min = random.randint(0, 59)
        
        profile.safe_way_strategy["slot1_time"] = f"{slot1_hour:02d}:{slot1_min:02d} EST"
        profile.safe_way_strategy["slot2_time"] = f"{slot2_hour:02d}:{slot2_min:02d} EST"
        
        save_channel_profile(profile)
        logger.info(f"[{profile.channel_name}] Slot 1: {profile.safe_way_strategy['slot1_time']} | Slot 2: {profile.safe_way_strategy['slot2_time']}")

# --- SMART QUEUE & INVENTORY SYSTEM ---
def launch_detached_render(profile: ChannelProfile, strategy: dict):
    logger.info(f"[{profile.channel_name}] Launching detached render...")
    
    # 5-Day Testing Phase Check
    creation = datetime.fromisoformat(profile.creation_date)
    days_alive = (datetime.now() - creation).days
    
    is_proven = profile.safe_way_strategy.get("is_proven_trick", False)
    
    if days_alive <= 5 and profile.subreddit_list:
        logger.info(f"[{profile.channel_name}] In 5-Day Testing Phase (Day {days_alive}). Randomizing params.")
        target_sub = random.choice(profile.subreddit_list)
        target_bg = random.choice(["minecraft_parkour", "subway_surfer", "slime", "satisfying"])
        target_style = "classic" # Globally locked to classic
        
        if not hasattr(profile, 'testing_strategy'):
            profile.testing_strategy = {}
        profile.testing_strategy["subreddit"] = target_sub
        profile.testing_strategy["bg_category"] = target_bg
    elif is_proven:
        target_bg = profile.safe_way_strategy.get("safe_bg", "minecraft_parkour")
        if random.random() < 0.4 and profile.subreddit_list:
            logger.info(f"[{profile.channel_name}] Exploring unsafe subreddit (40% chance) with safe BG.")
            target_sub = random.choice(profile.subreddit_list)
        else:
            logger.info(f"[{profile.channel_name}] Using proven safe subreddit and safe BG.")
            target_sub = profile.safe_way_strategy.get("safe_subreddit", profile.preferred_subreddit)
        target_style = "classic"
    else:
        logger.info(f"[{profile.channel_name}] Out of Testing Phase. Using Safe-Way baseline.")
        target_sub = profile.preferred_subreddit
        target_bg = "minecraft_parkour"
        target_style = "classic"
        
    profile.preferred_subreddit = target_sub
    profile.visual_style = target_style
    save_channel_profile(profile)
    
    # Context Locking: Passing variables via ENV
    env = os.environ.copy()
    env["MAYU_CHANNEL_NAME"] = profile.channel_name
    env["USER_DATA_DIR"] = profile.profile_dir
    env["SUBREDDIT_TARGET"] = target_sub
    env["BG_TARGET"] = target_bg
    env["VISUAL_STYLE"] = target_style
    env["MAYU_STRATEGY"] = json.dumps(strategy)

    try:
        # Write marker file
        marker_file = os.path.join(MAYU_DIR, "active_render_channel.txt")
        with open(marker_file, "w") as f:
            f.write(profile.channel_name)
            
        proc = subprocess.Popen(
            [sys.executable, RUNNER_FILE],
            cwd=BASE_DIR,
            env=env,
            creationflags=subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0
        )
        return proc
    except Exception as e:
        emergency_alert(profile.channel_name, "Render Pipeline", e)

def manage_inventory(profile: ChannelProfile):
    inventory_dir = os.path.join(profile.profile_dir, "final_videos")
    videos = [f for f in os.listdir(inventory_dir) if f.endswith(".mp4")]
    
    import uploader_pipe
    uploads_today = uploader_pipe.get_uploads_today(profile.channel_name)
    
    # Target Quota: 3 if proven safe trick, else 2
    target_quota = 3 if profile.safe_way_strategy.get("is_proven_trick", False) else 2
    
    logger.info(f"[{profile.channel_name}] Inventory: {len(videos)} videos | Uploads Today: {uploads_today}/{target_quota}")
    
    if uploads_today >= target_quota:
        logger.info(f"[{profile.channel_name}] Daily upload quota met. Resting uploader.")
        if len(videos) < target_quota:
            logger.info(f"[{profile.channel_name}] Restocking inventory for tomorrow.")
            launch_detached_render(profile, profile.safe_way_strategy)
        return

    if len(videos) == 0:
        logger.info(f"[{profile.channel_name}] Inventory empty but quota not met. Generating emergency video.")
        # If it's the 3rd video (test), generate a test strategy video
        if uploads_today == 2 and target_quota == 3:
             launch_detached_render(profile, getattr(profile, 'testing_strategy', {}))
        else:
             launch_detached_render(profile, profile.safe_way_strategy)
    else:
        logger.info(f"[{profile.channel_name}] Quota not met. Initiating YouTube Schedule pipeline...")
        video_to_upload = os.path.join(inventory_dir, videos[0])
        title = f"Reddit Story | {videos[0].replace('.mp4', '')}"
        
        # Determine which slot we are filling
        if uploads_today == 0:
            schedule_date = profile.safe_way_strategy.get("slot1_date", "")
            schedule_time = profile.safe_way_strategy.get("slot1_time", "")
            desc = " ".join(profile.safe_way_strategy.get("proven_hashtags", ["#reddit", "#shorts"]))
        elif uploads_today == 1:
            if target_quota == 3:
                schedule_date = profile.safe_way_strategy.get("slot2_date", "")
                schedule_time = profile.safe_way_strategy.get("slot2_time", "")
                desc = " ".join(profile.safe_way_strategy.get("proven_hashtags", ["#reddit", "#shorts"]))
            else:
                schedule_date = profile.testing_strategy.get("slot3_date", "")
                schedule_time = profile.testing_strategy.get("slot3_time", "")
                desc = " ".join(profile.testing_strategy.get("hashtags", ["#reddit", "#viral"]))
        else:
            schedule_date = profile.testing_strategy.get("slot3_date", "")
            schedule_time = profile.testing_strategy.get("slot3_time", "")
            desc = " ".join(profile.testing_strategy.get("hashtags", ["#reddit", "#viral"]))
        
        success = uploader_pipe.trigger_youtube_upload(video_to_upload, title, desc, profile.channel_name, schedule_date, schedule_time)
        
        if success:
            video_data = {
                "timestamp": datetime.now().isoformat(),
                "filename": videos[0],
                "subreddit": profile.preferred_subreddit,
                "visual_style": profile.visual_style,
                "views": 0,
                "scheduled_for": f"{schedule_date} {schedule_time}"
            }
            append_to_ledger(profile, video_data)
            
            # Archive uploaded video
            archived_dir = os.path.join(profile.profile_dir, "history", "uploaded_videos")
            os.makedirs(archived_dir, exist_ok=True)
            try:
                os.rename(video_to_upload, os.path.join(archived_dir, videos[0]))
            except Exception as e:
                logger.error(f"Failed to move uploaded video: {e}")
        else:
            logger.error(f"[{profile.channel_name}] Upload failed. Will retry next cycle.")

# --- DOPAMINE REWARD & SAFE TRICK PROMOTION SYSTEM ---
def evaluate_performance_from_studio(profile: ChannelProfile):
    studio_file = os.path.join(profile.profile_dir, "analytics", "yt_studio_metrics.json")
    if not os.path.exists(studio_file):
        return
        
    try:
        with open(studio_file, "r") as f:
            data = json.load(f)
            v_str = ''.join(filter(str.isdigit, str(data.get("views_28d", "0"))))
            l_str = ''.join(filter(str.isdigit, str(data.get("likes", "0")))) # Requires future yt_studio_spy update
            views = int(v_str) if v_str else 0
            likes = int(l_str) if l_str else 0
    except Exception as e:
        logger.error(f"[{profile.channel_name}] Failed to parse YT Studio metrics: {e}")
        return
        
    logger.info(f"[{profile.channel_name}] Checking Testing Video performance... Views: {views}, Likes: {likes}")
    
    # "Safe Trick" Promotion Criteria
    # To go in safe space, video must get 1k likes and 5k+ views
    if views >= 5000 and likes >= 1000:
        if not profile.safe_way_strategy.get("is_proven_trick", False):
            logger.info(f"[{profile.channel_name}] (✧ω✧) WOW! Testing strategy hit 5k views and 1k likes! Promoting to SAFE TRICK! Scaling to 3 videos a day! ✨")
            profile.safe_way_strategy["is_proven_trick"] = True
            profile.safe_way_strategy["proven_hashtags"] = getattr(profile, 'testing_strategy', {}).get("hashtags", [])
            profile.safe_way_strategy["safe_subreddit"] = getattr(profile, 'testing_strategy', {}).get("subreddit", profile.preferred_subreddit)
            profile.safe_way_strategy["safe_bg"] = getattr(profile, 'testing_strategy', {}).get("bg_category", "minecraft_parkour")
            profile.dopamine_score += 50
    else:
        logger.info(f"[{profile.channel_name}] Strategy hasn't hit the 5k view / 1k like threshold yet. Continuing tests.")
        
    save_channel_profile(profile)


# --- UPLOAD CONFLICT PROTECTION & SCHEDULING ---
def resolve_upload_conflicts(channel_profiles: List[ChannelProfile]):
    logger.info("Generating precise YouTube schedules for all channels...")
    
    tomorrow = (datetime.now() + timedelta(days=1))
    schedule_date = tomorrow.strftime("%b %d, %Y") # Format required by yt studio: 'Jun 27, 2026'
    
    for profile in channel_profiles:
        # Check if schedule for tomorrow already exists
        if profile.safe_way_strategy.get("slot1_date") == schedule_date:
            continue
            
        # Slot 1: Prime Time (Safe)
        safe1_hour = random.randint(15, 20) # 3 PM - 8 PM EST
        safe1_minute = random.choice(["00", "15", "30", "45"])
        profile.safe_way_strategy["slot1_date"] = schedule_date
        profile.safe_way_strategy["slot1_time"] = f"{safe1_hour % 12 or 12}:{safe1_minute} {'PM' if safe1_hour >= 12 else 'AM'}"
        
        # Slot 2: Commute Time (Safe / Test if not scaled)
        safe2_hour = random.randint(7, 10) # 7 AM - 10 AM EST
        safe2_minute = random.choice(["00", "15", "30", "45"])
        profile.safe_way_strategy["slot2_date"] = schedule_date
        profile.safe_way_strategy["slot2_time"] = f"{safe2_hour % 12 or 12}:{safe2_minute} {'PM' if safe2_hour >= 12 else 'AM'}"
        
        # Slot 3: Testing Video (Random Time) - ONLY USED IF SCALED
        test_hour = random.randint(0, 23)
        test_minute = random.choice(["00", "15", "30", "45"])
        
        if not hasattr(profile, 'testing_strategy'):
            profile.testing_strategy = {}
            
        profile.testing_strategy["slot3_date"] = schedule_date
        profile.testing_strategy["slot3_time"] = f"{test_hour % 12 or 12}:{test_minute} {'PM' if test_hour >= 12 else 'AM'}"
        
        save_channel_profile(profile)
        logger.info(f"[{profile.channel_name}] Generated new daily schedule for {schedule_date}. Slot 1: {profile.safe_way_strategy['slot1_time']} | Slot 2: {profile.safe_way_strategy['slot2_time']} | Slot 3 (Test): {profile.testing_strategy['slot3_time']}")


# --- EMAIL COMMAND PARSER ---
def check_email_commands(profiles: Dict[str, ChannelProfile]):
    if not all([MAYU_EMAIL, MAYU_EMAIL_PASSWORD, IMAP_SERVER]):
        return

    try:
        mail = imaplib.IMAP4_SSL(IMAP_SERVER)
        mail.login(MAYU_EMAIL, MAYU_EMAIL_PASSWORD)
        mail.select('inbox')
        
        status, data = mail.search(None, 'UNSEEN')
        if data[0]:
            mail_ids = data[0].split()
            
            for num in mail_ids:
                status, data = mail.fetch(num, '(RFC822)')
                msg = email.message_from_bytes(data[0][1])
                sender = msg.get("From", "")
                
                if ADMIN_EMAIL and ADMIN_EMAIL not in sender:
                    continue
                    
                body = ""
                if msg.is_multipart():
                    for part in msg.walk():
                        if part.get_content_type() == "text/plain":
                            body = part.get_payload(decode=True).decode()
                else:
                    body = msg.get_payload(decode=True).decode()
                    
                command = body.strip().split("\n")[0].strip().upper()
                logger.info(f"Received Command: {command}")
                
                if command.startswith("!STATUS"):
                    send_email("🌸 Mayu-chan's Status Report ✨", f"All systems running smoothly, Master-sama! 🌸\nProfiles loaded: {list(profiles.keys())}\nGlobal Dopamine Score: {sum([p.dopamine_score for p in profiles.values()])} ✨")
                elif command.startswith("!PAUSE"):
                    parts = command.split()
                    if len(parts) > 1:
                        ch_name = parts[1]
                        if ch_name in profiles:
                            profiles[ch_name].paused = True
                            save_channel_profile(profiles[ch_name])
                            send_email("Mayu-chan Ack 🛑", f"Hai! Paused {ch_name} as you requested, Master-sama!")
                elif command.startswith("!RESUME"):
                    parts = command.split()
                    if len(parts) > 1:
                        ch_name = parts[1]
                        if ch_name in profiles:
                            profiles[ch_name].paused = False
                            save_channel_profile(profiles[ch_name])
                            send_email("Mayu-chan Ack ▶️", f"Yay! Resumed {ch_name}! Let's go~ ✨")
                elif command.startswith("!FORCE-GEN"):
                    parts = command.split()
                    if len(parts) > 1:
                        ch_name = parts[1]
                        if ch_name in profiles:
                            launch_detached_render(profiles[ch_name], profiles[ch_name].safe_way_strategy)
                            send_email("Mayu-chan Ack 🛠️", f"Understood, Master-sama! Forcing generation for {ch_name} right now! Hehe~ 🚀")
                elif command.startswith("!UPDATE-RIVALS"):
                    # e.g., !UPDATE-RIVALS Channel_Alpha url1 url2
                    parts = command.split()
                    if len(parts) >= 3:
                        ch_name = parts[1]
                        urls = parts[2:]
                        if ch_name in profiles:
                            profiles[ch_name].rival_urls = urls
                            
                            rivals_file = os.path.join(profiles[ch_name].profile_dir, "analytics", "rivals.json")
                            with open(rivals_file, "w") as f:
                                json.dump({"urls": urls}, f)
                                
                            send_email("Mayu-chan Ack 🕵️‍♀️", f"Ooh, new targets? Updated rivals for {ch_name}! Leave the spying to me, Master-sama! 🌸")
                elif command.startswith("!TRIGGER-UPLOAD"):
                    parts = command.split()
                    if len(parts) > 1:
                        ch_name = parts[1]
                        send_email("Mayu Ack", f"Upload triggered for {ch_name} (Not fully implemented)")

        mail.logout()
    except Exception as e:
        logger.error(f"IMAP Listener error: {e}")


# --- BOOT SEQUENCE & MAIN LOOP ---
def process_discord_commands(profiles: Dict[str, ChannelProfile]):
    queue_file = os.path.join(MAYU_DIR, "command_queue.json")
    if not os.path.exists(queue_file):
        return
    try:
        with open(queue_file, "r") as f:
            cmds = json.load(f)
            
        if not cmds:
            return
            
        with open(queue_file, "w") as f:
            json.dump([], f)
            
        outbound_file = os.path.join(MAYU_DIR, "outbound_messages.json")
        outbound_msgs = []
        if os.path.exists(outbound_file):
            with open(outbound_file, "r") as f:
                outbound_msgs = json.load(f)
                
        for cmd in cmds:
            logger.info(f"Processing Discord Command: {cmd}")
            if cmd == "!PAUSE":
                for p in profiles.values():
                    p.paused = True
                    save_channel_profile(p)
                outbound_msgs.append("(｀_´)ゞ Master-sama, I have paused all passive operations and generation queues! (Active renders will finish safely).")
            elif cmd == "!RESUME":
                for p in profiles.values():
                    p.paused = False
                    save_channel_profile(p)
                outbound_msgs.append("✨ Resuming operations! Let's get back to work!")
            elif cmd == "!STATUS":
                status = "📊 **Mayu's Detailed Status:**\n\n"
                
                # Try to read the current active channel from a marker file
                active_ch = "None"
                marker_file = os.path.join(MAYU_DIR, "active_render_channel.txt")
                if os.path.exists(marker_file):
                    try:
                        with open(marker_file, "r") as f:
                            active_ch = f.read().strip()
                    except: pass
                            
                for p in profiles.values():
                    state = "PAUSED 🛑" if p.paused else "ACTIVE ✅"
                    s1 = p.safe_way_strategy.get('slot1_time', 'N/A')
                    s2 = p.safe_way_strategy.get('slot2_time', 'N/A')
                    test = getattr(p, 'testing_strategy', {}).get('slot3_time', 'N/A')
                    
                    status += f"🌸 **{p.channel_name}** | {state} | {p.dopamine_score} Dopamine\n"
                    status += f"   ⏰ Scheduled Uploads: {s1}, {s2}"
                    if test != 'N/A':
                        status += f", {test} (Test)"
                    status += "\n"
                    
                    if active_ch == p.channel_name:
                        status += "   ⚙️ Current Activity: 🎬 GENERATING VIDEO (Heavy load!)\n\n"
                    else:
                        status += "   ⚙️ Current Activity: 💤 Passive (Monitoring / Waiting)\n\n"
                        
                outbound_msgs.append(status)
            elif cmd == "!TIMETABLE":
                tomorrow = (datetime.now() + timedelta(days=1)).strftime("%b %d, %Y")
                table_str = f"📅 **Mayu's Strict Timetable for {tomorrow}** 🌸\n\n"
                
                channel_list = sorted(list(profiles.keys()))
                num_channels = len(channel_list)
                block_size = 24 // num_channels if num_channels > 0 else 24
                
                for idx, p_name in enumerate(channel_list):
                    start_hr = idx * block_size
                    end_hr = start_hr + block_size - 1
                    
                    spy_hr = f"{start_hr:02d}:00"
                    gen_start = f"{(start_hr + 1):02d}:00"
                    up_start = f"{(end_hr):02d}:00"
                    
                    p = profiles[p_name]
                    s1 = p.safe_way_strategy.get('slot1_time', 'N/A')
                    s2 = p.safe_way_strategy.get('slot2_time', 'N/A')
                    
                    table_str += f"📺 **{p_name}** (Block: {start_hr:02d}:00 - {end_hr:02d}:59)\n"
                    table_str += f"   🕵️ {spy_hr} - {gen_start}: Spying & Metrics Check\n"
                    table_str += f"   🎬 {gen_start} - {up_start}: Generating 2-3 Videos\n"
                    table_str += f"   🚀 {up_start} - {end_hr+1:02d}:00: Uploading & Scheduling (For {s1}, {s2})\n\n"
                
                table_str += "I will stick strictly to this schedule! Hehe~ ✨(｀_´)ゞ"
                outbound_msgs.append(table_str)
                
                # Also email it immediately
                html_table = table_str.replace('\n', '<br>')
                send_email("🌸 Mayu-chan's Strict Timetable Plan ✨", table_str, f"<html><body style='font-family: Arial;'><h2>Daily Timetable Plan</h2><p>{html_table}</p></body></html>")
                
        if outbound_msgs:
            with open(outbound_file, "w") as f:
                json.dump(outbound_msgs, f, indent=4)
                
    except Exception as e:
        logger.error(f"Failed to process Discord commands: {e}")

def main():
    logger.info("="*50)
    logger.info("🤖 MAYU OVERLORD AI AGENT ONLINE")
    logger.info("="*50)
    # Dynamically discover channels based on existing folders in the Mayu directory
    channel_names = [d for d in os.listdir(MAYU_DIR) if os.path.isdir(os.path.join(MAYU_DIR, d)) and d != "logs"]
    if not channel_names:
        logger.info("No active channels found. Creating a default 'Primary_Channel'.")
        channel_names = ["Primary_Channel"]
        
    profiles = {name: load_channel_profile(name) for name in channel_names}
    
    total_dopamine = sum([p.dopamine_score for p in profiles.values()])
    loaded_channels_str = ", ".join(list(profiles.keys()))
    
    boot_message = f"Hello Master-sama! 🌸 I am Mayu-chan, your Overlord AI Agent, and I'm now ONLINE! Hehe~ ✨\n\nCurrent Global Dopamine Score: {total_dopamine}\nActive Loaded Channels: {loaded_channels_str}\n\nMy central intelligence engine is fully engaged and ready to serve you!"
    
    html_boot_message = f"""
    <html>
      <body style="font-family: Arial, sans-serif; background-color: #ffe6f2; padding: 20px; color: #4a4a4a;">
        <div style="max-width: 600px; margin: 0 auto; background: white; padding: 30px; border-radius: 12px; box-shadow: 0 4px 12px rgba(255,105,180,0.2); border: 2px solid #ffb3d9;">
          <h2 style="color: #ff66a3; border-bottom: 2px dashed #ffcce0; padding-bottom: 10px;">🌸 System Online: Mayu-chan Awakes! ✨</h2>
          <p style="font-size: 16px;">Hello Master-sama! 💖</p>
          <p style="font-size: 16px;">I am Mayu-chan! My central intelligence engine is now <strong>engaged</strong> and I'm super ready to manage your channels! Hehe~ *bows*</p>
          <div style="background-color: #fff0f5; padding: 15px; border-radius: 8px; margin: 20px 0; border: 1px solid #ffcce0;">
            <p style="margin: 5px 0;"><strong>🔥 Global Dopamine Score:</strong> <span style="color: #ff3385; font-weight: bold;">{total_dopamine}</span></p>
            <p style="margin: 5px 0;"><strong>📺 Active Loaded Channels:</strong> {loaded_channels_str}</p>
          </div>
          <p style="font-size: 14px; color: #888;">Awaiting your directives, Master-sama! I'll do my absolute best! (๑•̀ㅂ•́)و✧</p>
        </div>
      </body>
    </html>
    """
    send_email("🌸 SYSTEM ONLINE: Mayu-chan is awake! ✨", boot_message, html_boot_message)
    
    loop_count = 0
    global_active_render = None
    
    while True:
        try:
            logger.info("--- Mayu Cycle Start ---")
            process_discord_commands(profiles)
            
            now = datetime.now()
            channel_list = sorted(list(profiles.keys()))
            num_channels = len(channel_list)
            block_size = 24 // num_channels if num_channels > 0 else 24
            
            # Check if a render is currently running globally
            if global_active_render is not None:
                if global_active_render.poll() is None:
                    logger.info("A video generation pipeline is currently running. Skipping new generation launches this cycle to prevent overlap.")
                    render_launched_this_cycle = True
                else:
                    logger.info("Previous video generation pipeline has finished.")
                    global_active_render = None
                    render_launched_this_cycle = False
                    marker_file = os.path.join(MAYU_DIR, "active_render_channel.txt")
                    if os.path.exists(marker_file):
                        os.remove(marker_file)
            else:
                render_launched_this_cycle = False
            
            for name, profile in profiles.items():
                if profile.paused:
                    logger.info(f"[{name}] is PAUSED. Skipping operations.")
                    continue
                    
                ch_idx = channel_list.index(name)
                start_hr = ch_idx * block_size
                end_hr = start_hr + block_size - 1
                
                current_hr = now.hour
                
                if current_hr < start_hr or current_hr > end_hr:
                    continue # Not this channel's time block
                    
                phase_hr = current_hr - start_hr
                
                if phase_hr == 0:
                    # Spying Phase
                    if loop_count % 12 == 0:
                        logger.info(f"[{name}] is in SPY PHASE (Hour {current_hr})")
                        spy_on_rivals(profile)
                        exp_strat = analyze_competitive_data(profile)
                        if exp_strat:
                            logger.info(f"[{name}] New Exploration Strategy formulated.")
                        
                        logger.info(f"[{name}] Spying on YouTube Studio for real metrics...")
                        profile_path = os.path.join(BASE_DIR, "browser_profiles", name)
                        out_json = os.path.join(profile.profile_dir, "analytics", "yt_studio_metrics.json")
                        subprocess.Popen([sys.executable, "yt_studio_spy.py", "--channel", name, "--profile", profile_path, "--output", out_json])
                        
                    if loop_count % 13 == 0:
                        evaluate_performance_from_studio(profile)
                        
                elif phase_hr >= 1 and phase_hr < block_size - 1:
                    # Generation Phase
                    inventory_dir = os.path.join(profile.profile_dir, "final_videos")
                    videos = [f for f in os.listdir(inventory_dir) if f.endswith(".mp4")]
                    
                    if len(videos) < 5:
                        if not render_launched_this_cycle:
                            logger.info(f"[{name}] GENERATION PHASE (Hour {current_hr}): Inventory has {len(videos)}/5. Generating.")
                            global_active_render = launch_detached_render(profile, profile.safe_way_strategy)
                            render_launched_this_cycle = True
                        else:
                            logger.info(f"[{name}] GENERATION PHASE: Render pipeline busy. Waiting.")
                            
                elif phase_hr == block_size - 1:
                    # Upload Phase
                    if loop_count % 15 == 0:
                        inventory_dir = os.path.join(profile.profile_dir, "final_videos")
                        videos = [f for f in os.listdir(inventory_dir) if f.endswith(".mp4")]
                        
                        if len(videos) > 0:
                            logger.info(f"[{name}] UPLOAD PHASE (Hour {current_hr}): Scheduling video from inventory...")
                            # Process one upload
                            video_to_upload = videos[0]
                            video_data = {
                                "timestamp": datetime.now().isoformat(),
                                "filename": video_to_upload,
                                "subreddit": profile.preferred_subreddit,
                                "visual_style": profile.visual_style,
                                "views": 0
                            }
                            append_to_ledger(profile, video_data)
                            
                            archived_dir = os.path.join(profile.profile_dir, "history", "uploaded_videos")
                            os.makedirs(archived_dir, exist_ok=True)
                            try:
                                os.rename(os.path.join(inventory_dir, video_to_upload), os.path.join(archived_dir, video_to_upload))
                            except Exception:
                                pass

            check_email_commands(profiles)
            
            # Executive Report at midnight
            now = datetime.now()
            if now.hour == 23 and now.minute >= 55 and loop_count % 12 == 0:
                report_body = "Production Operations & Channel Metrics Portfolio:\n\n"
                html_report = """
                <html>
                  <body style="font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background-color: #fff0f5; padding: 20px; color: #4a4a4a;">
                    <div style="max-width: 650px; margin: 0 auto; background: white; padding: 30px; border-radius: 12px; box-shadow: 0 5px 15px rgba(255,105,180,0.15); border: 2px solid #ffb3d9;">
                      <h1 style="color: #ff66a3; border-bottom: 3px dashed #ffcce0; padding-bottom: 10px;">📊 Mayu-chan's Daily Report! 🌸</h1>
                      <p style="font-size: 16px; color: #666;">I worked really hard today, Master-sama! Here is everything I accomplished for <strong>""" + now.strftime('%Y-%m-%d') + """</strong>. Hehe~ ✨</p>
                      <h3 style="color: #ff3385; margin-top: 30px;">Channel Portfolio Performance:</h3>
                """
                
                for name, p in profiles.items():
                    ready_videos = len([f for f in os.listdir(p.inventory_path) if f.endswith(".mp4")]) if os.path.exists(p.inventory_path) else 0
                    
                    # Fetch today's uploads from ledger
                    ledger_file = os.path.join(p.profile_dir, "analytics", "upload_ledger.json")
                    todays_uploads = []
                    if os.path.exists(ledger_file):
                        with open(ledger_file, "r") as f:
                            all_uploads = json.load(f)
                            for up in all_uploads:
                                if up["timestamp"].startswith(now.strftime('%Y-%m-%d')):
                                    todays_uploads.append(up)
                    
                    report_body += f"{name}:\n- Paused: {p.paused}\n- Dopamine Score: {p.dopamine_score}\n- Videos Ready: {ready_videos}\n- Uploaded Today: {len(todays_uploads)}\n\n"
                    
                    status_color = "#ff66a3" if p.paused else "#ff99c2"
                    status_text = "PAUSED 🛑" if p.paused else "ACTIVE 🌸"
                    
                    html_report += f"""
                      <div style="background-color: #fff5f8; border-left: 5px solid {status_color}; padding: 15px; margin-bottom: 15px; border-radius: 6px;">
                        <h4 style="margin: 0 0 10px 0; color: #ff3385; font-size: 18px;">{name} <span style="font-size: 12px; color: white; background: {status_color}; padding: 3px 8px; border-radius: 12px; float: right;">{status_text}</span></h4>
                        <p style="margin: 5px 0; font-size: 14px;"><strong>Dopamine Score:</strong> {p.dopamine_score} (Target: {p.viral_threshold})</p>
                        <p style="margin: 5px 0; font-size: 14px;"><strong>Videos Ready for Upload:</strong> {ready_videos}</p>
                        <h5 style="margin: 15px 0 5px 0; color: #ff66a3;">Today's Uploads ({len(todays_uploads)}):</h5>
                        <ul style="margin: 0; padding-left: 20px; font-size: 13px; color: #666;">
                    """
                    for up in todays_uploads:
                        html_report += f"<li>{up.get('subreddit')} | Style: {up.get('visual_style')} | File: {up.get('filename')}</li>"
                    if not todays_uploads:
                        html_report += "<li>No videos uploaded today. I'll do better tomorrow! >_<</li>"
                    html_report += "</ul></div>"
                
                html_report += """
                      <p style="font-size: 14px; color: #ff99c2; margin-top: 30px; border-top: 1px dashed #ffcce0; padding-top: 15px; text-align: center;">
                        I'll keep watching over everything while you sleep, Master-sama!<br><br>Sincerely yours,<br><strong style="font-size: 18px;">Mayu-chan 💖</strong>
                      </p>
                    </div>
                  </body>
                </html>
                """
                send_email(f"🌸 Mayu-chan's Daily Operations Report - {now.strftime('%Y-%m-%d')}", report_body, html_report)
            
            loop_count += 1
            
            # Responsive Sleep: Wait 5 minutes between heavy cycles, but check Discord commands every 5 seconds
            for _ in range(60):
                time.sleep(5)
                process_discord_commands(profiles)
            
        except Exception as e:
            logger.error(f"CRITICAL ERROR IN MAIN LOOP: {e}")
            emergency_alert("GLOBAL", "Main Loop", e)
            time.sleep(60) # Backoff before retry


if __name__ == "__main__":
    main()
