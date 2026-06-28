import os
import re
import shutil
from datetime import datetime
from loguru import logger

import scraper
import summarizer          
import voice_engine
import subtitle_manager
import video_manager

# ── Subreddit & Voice Mapping ──────────────────────────────────────────────
CATEGORY_MAP = {
    "Karma & Revenge": {
        "subreddits": ["ProRevenge", "MaliciousCompliance", "EntitledParents"],
        "allowed_visuals": ["classic"],
        "allowed_backgrounds": ["minecraft_parkour", "subway_surfer", "slime"],
        "require_summary": True
    },
    "Rapid-Fire AskReddit": {
        "subreddits": ["AskReddit", "AskMen", "confessions"],
        "allowed_visuals": ["classic"],
        "allowed_backgrounds": ["minecraft_parkour", "subway_surfer", "slime"],
        "require_summary": True
    },
    "Dark & Creepy": {
        "subreddits": ["nosleep", "Glitch_in_the_Matrix", "creepyencounters"],
        "allowed_visuals": ["classic"],
        "allowed_backgrounds": ["minecraft_parkour", "subway_surfer", "slime"],
        "require_summary": True
    },
    "Relationship Drama": {
        "subreddits": ["AmItheAsshole", "relationship_advice"],
        "allowed_visuals": ["classic"],
        "allowed_backgrounds": ["minecraft_parkour", "subway_surfer", "slime"],
        "require_summary": True
    },
    "System Meltdown": {
        "subreddits": ["talesfromtechsupport", "csMajors", "mildlyinfuriating"],
        "allowed_visuals": ["classic"],
        "allowed_backgrounds": ["minecraft_parkour", "subway_surfer", "slime"],
        "require_summary": True
    }
}

SUBREDDIT_RULES = {}
for category_name, data in CATEGORY_MAP.items():
    for sub in data["subreddits"]:
        SUBREDDIT_RULES[sub.lower()] = {
            "category": category_name,
            "allowed_visuals": set(v.lower() for v in data["allowed_visuals"]),
            "allowed_backgrounds": set(b.lower() for b in data["allowed_backgrounds"]),
            "require_summary": data["require_summary"]
        }

def clean_title(title: str, max_len: int = 40) -> str:
    title = title.strip()
    title = re.sub(r"[^\w\s]", "", title)
    title = re.sub(r"\s+", " ", title).strip()
    title = title.replace(" ", "_")
    title = title[:max_len].rstrip("_")
    return title or "untitled"

def prompt_user() -> dict:
    print("\n=== ADG PRODUCTION — Strict Protocol Update ===")
    print("\nLevel 1 — Choose a Category:")
    categories = list(CATEGORY_MAP.keys())
    for i, cat in enumerate(categories, 1):
        print(f"  [{i}] {cat}")

    while True:
        cat_choice = input("\nEnter number: ").strip()
        if cat_choice.isdigit() and 1 <= int(cat_choice) <= len(categories):
            selected_category_name = categories[int(cat_choice) - 1]
            break
        print("  Invalid choice.")

    category_data = CATEGORY_MAP[selected_category_name]
    subs = category_data["subreddits"]
    print(f"\nLevel 2 — Choose Subreddit:")
    for i, sub in enumerate(subs, 1):
        print(f"  [{i}] r/{sub}")

    while True:
        sub_choice = input("\nEnter number: ").strip()
        if sub_choice.isdigit() and 1 <= int(sub_choice) <= len(subs):
            selected_sub = subs[int(sub_choice) - 1]
            break
        print("  Invalid choice.")

    return {
        "selected_subreddit": selected_sub,
        "voice": "en-US-ChristopherNeural",
        "label": selected_category_name
    }

def run_agent():
    base_dir = r"/path/to/ai_agent"
    
    # ALIGNED WITH ASSET STRUCTURE (Agenda 6)
    SCRIPTS_DIR         = os.path.join(base_dir, "all_scripts")
    AUDIO_DIR           = os.path.join(base_dir, "all_audio")
    FINAL_DIR           = os.path.join(base_dir, "final_videos")
    PROCESSED_AUDIO_DIR = os.path.join(base_dir, "processed_audio")
    BG_VIDEO_DIR        = os.path.join(base_dir, "assets", "bg") # Fixed path
    MEMORY_FILE         = os.path.join(base_dir, "seen_posts.txt")

    for folder in [SCRIPTS_DIR, AUDIO_DIR, FINAL_DIR, PROCESSED_AUDIO_DIR]:
        os.makedirs(folder, exist_ok=True)

    # STEP 1: Process Backlog
    all_audios = [f for f in os.listdir(AUDIO_DIR) if f.endswith(".mp3")]
    if all_audios:
        logger.info(f"📦 Backlog: {len(all_audios)} files...")
        # ... backlog processing logic remains same ...

    # STEP 2: User Input
    selection = prompt_user()
    subreddit = selection["selected_subreddit"]
    tts_voice = selection["voice"]

    # STEP 3: Scrape
    story_data = scraper.get_new_story(subreddit=subreddit, memory_file=MEMORY_FILE)
    if not story_data or not story_data.get("selftext"):
        logger.info("📭 No new stories.")
        return

    # STEP 4: Summarize
    viral_script = summarizer.summarize(story_data["selftext"])
    if not viral_script: return

    # STEP 5: Paths
    date_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
    safe_title = clean_title(story_data["title"])
    base_name = f"{date_str}_{safe_title}"
    audio_path = os.path.join(AUDIO_DIR, f"{base_name}.mp3")
    video_path = os.path.join(FINAL_DIR, f"{base_name}.mp4")

    # STEP 6: Execute
    try:
        voice_engine.text_to_speech(viral_script, audio_path, voice=tts_voice)
        segments = subtitle_manager.transcribe(audio_path)
        
        # AGENDA 6: Logic to pick background based on sub-genre folder
        video_manager.create_video(audio_path, BG_VIDEO_DIR, video_path, segments)

        logger.success(f"🏆 Video Ready: {video_path}")
        shutil.move(audio_path, os.path.join(PROCESSED_AUDIO_DIR, os.path.basename(audio_path)))
        with open(MEMORY_FILE, "a") as f: f.write(f"{story_data['id']}\n")

    except Exception as exc:
        logger.error(f"❌ Failed: {exc}")

if __name__ == "__main__":
    run_agent()