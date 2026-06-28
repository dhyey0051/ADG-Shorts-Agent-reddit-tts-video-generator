"""
uploader_pipe.py — ADG PRODUCTION
The Stealth Scheduler: Human-mimic upload pipeline.

Rewritten to ensure robust 2-a-day upload enforcement.
"""

import json
import os
import time
from datetime import datetime, date
from loguru import logger

BASE_DIR = r"/path/to/ai_agent"
LOG_FILE = os.path.join(BASE_DIR, "Mayu", "global_upload_log.json")

def _load_log() -> dict:
    if not os.path.exists(LOG_FILE):
        return {}
    try:
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning(f"Upload log corrupted — resetting. ({exc})")
        return {}

def _save_log(data: dict) -> None:
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    tmp = LOG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, LOG_FILE)

def get_uploads_today(channel_id: str) -> int:
    """Returns how many videos a specific channel has uploaded today."""
    log = _load_log()
    today = date.today().isoformat()
    return len(log.get(today, {}).get(channel_id, []))

def record_upload(channel_id: str, filename: str) -> None:
    """Records a successful upload in the global log."""
    log = _load_log()
    today = date.today().isoformat()
    
    if today not in log:
        log[today] = {}
    if channel_id not in log[today]:
        log[today][channel_id] = []
        
    log[today][channel_id].append({
        "file": filename,
        "timestamp": datetime.now().isoformat()
    })
    _save_log(log)
    logger.success(f"📋 Logged successful upload for {channel_id}: {filename}")

def trigger_youtube_upload(video_path: str, title: str, description: str, channel_id: str, schedule_date: str = "", schedule_time: str = "") -> bool:
    """
    Triggers the robust synchronous Playwright YouTube uploader.
    Returns True if successful.
    """
    logger.info(f"🚀 Triggering YouTube upload pipeline for {channel_id} | File: {os.path.basename(video_path)}")
    try:
        from youtube_uploader import upload_video_playwright
        success = upload_video_playwright(video_path, title, description, channel_id, schedule_date, schedule_time)
        if success:
            record_upload(channel_id, os.path.basename(video_path))
            return True
        return False
    except ImportError:
        logger.error("Could not import youtube_uploader.py. Ensure it exists in the same directory.")
        return False
    except Exception as e:
        logger.error(f"Failed to trigger YouTube upload pipeline: {e}")
        return False
