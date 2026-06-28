"""
yt_studio_spy.py — Mayu OS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Automated Playwright scraper that launches the channel's authenticated
YouTube profile, accesses YouTube Studio, and extracts real metrics
for the Dopamine Engine.
"""

import sys
import os
import json
import time
import shutil
import tempfile
import uuid
import argparse
from pathlib import Path
from loguru import logger
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

# ── Desktop User Agent ──
_DESKTOP_UA: str = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

def scrape_studio(channel_name: str, profile_path: str, output_file: str):
    logger.info(f"Spying on YouTube Studio for {channel_name}...")
    
    if not os.path.exists(profile_path):
        logger.error(f"Profile not found at {profile_path}. Cannot spy on Studio.")
        return False
        
    iso_profile_path = os.path.join(tempfile.gettempdir(), f"yt_iso_{uuid.uuid4().hex}")
    try:
        shutil.copytree(profile_path, iso_profile_path)
    except Exception as e:
        logger.error(f"Failed to copy profile for isolation: {e}")
        iso_profile_path = profile_path

    success = False
    data = {
        "timestamp": time.time(),
        "subscribers": "0",
        "views_28d": "0",
        "watch_time_28d": "0"
    }

    try:
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                user_data_dir=iso_profile_path,
                headless=True,
                user_agent=_DESKTOP_UA,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--disable-features=IsolateOrigins,site-per-process",
                ],
            )
            
            page = context.pages[0] if context.pages else context.new_page()
            
            # Navigate to Studio Dashboard
            page.goto("https://studio.youtube.com", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(5000) # Let dashboard populate
            
            # Check for redirect to login (session expired)
            if "accounts.google.com" in page.url or "signin" in page.url:
                logger.error(f"[{channel_name}] YouTube Session EXPIRED. Needs re-authentication.")
                context.close()
                return False
                
            # Parse Analytics Card via JS
            stats = page.evaluate("""() => {
                let res = { subs: '0', views: '0', hours: '0' };
                let fullText = document.body.innerText.split('\\n').map(l => l.trim()).filter(l => l.length > 0);
                
                for (let i = 0; i < fullText.length; i++) {
                    if (fullText[i].includes("Current subscribers") && i + 1 < fullText.length) {
                        res.subs = fullText[i+1];
                    }
                    if (fullText[i] === "Views" && i + 1 < fullText.length) {
                        res.views = fullText[i+1];
                    }
                    if (fullText[i].includes("Watch time") && i + 1 < fullText.length) {
                        res.hours = fullText[i+1];
                    }
                }
                return res;
            }""")
                        
            data["subscribers"] = stats["subs"].replace(',', '')
            data["views_28d"] = stats["views"].replace(',', '')
            data["watch_time_28d"] = stats["hours"].replace(',', '')
            
            logger.info(f"[{channel_name}] Studio Stats: Subs: {data['subscribers']}, Views: {data['views_28d']}, WatchTime: {data['watch_time_28d']}")
            success = True
            context.close()
            
    except Exception as e:
        logger.error(f"[{channel_name}] Failed to scrape Studio: {e}")
        
    finally:
        if iso_profile_path != profile_path:
            shutil.rmtree(iso_profile_path, ignore_errors=True)

    if success:
        os.makedirs(os.path.dirname(output_file), exist_ok=True)
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)
            
    return success

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", required=True, help="Channel folder name")
    parser.add_argument("--profile", required=True, help="Path to persistent browser profile")
    parser.add_argument("--output", required=True, help="Path to save the JSON metrics")
    args = parser.parse_args()
    
    scrape_studio(args.channel, args.profile, args.output)
