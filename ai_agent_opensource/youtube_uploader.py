"""
uploader/youtube_uploader.py — Mayu OS · ADG PRODUCTION
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Synchronous YouTube Shorts uploader.
Completely rewritten for rock-solid stability and zero async race conditions.
"""

import os
import sys
import time
import asyncio
from pathlib import Path
from loguru import logger
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

# ── Project root ──────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROFILES_DIR = PROJECT_ROOT / "browser_profiles"

STUDIO_URL = "https://studio.youtube.com"

def _detect_login_redirect(url: str) -> bool:
    login_patterns = ("accounts.google.com", "ServiceLogin", "CheckCookie", "youtube.com/signin", "oauth")
    return any(p in url for p in login_patterns)

def upload_video_playwright(video_path: str, title: str, description: str, channel_id: str, schedule_date: str = "", schedule_time: str = "", retry_count: int = 2) -> bool:
    """
    Uploads a video to YouTube Studio synchronously using a persistent Playwright profile.
    If schedule_date and schedule_time are provided, it schedules the video.
    Dates must be in format 'MMM DD, YYYY' (e.g., 'Oct 14, 2026').
    Times must be in format 'HH:MM AM/PM' (e.g., '5:00 PM').
    """
    if not os.path.exists(video_path):
        logger.error(f"[YT] Video file not found: {video_path}")
        return False

    profile_dir = PROFILES_DIR / channel_id
    if not profile_dir.is_dir():
        logger.error(f"[YT] Profile directory not found: {profile_dir}. Please run auth setup.")
        return False

    for attempt in range(1, retry_count + 2):
        logger.info(f"[YT] Upload attempt {attempt} for {channel_id}")
        browser = None
        is_headless = True
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch_persistent_context(
                    user_data_dir=str(profile_dir),
                    headless=is_headless,
                    args=[
                        "--disable-blink-features=AutomationControlled",
                        "--no-first-run",
                        "--no-default-browser-check",
                        "--disable-popup-blocking",
                        "--mute-audio"
                    ]
                )
                
                page = browser.new_page()
                page.set_default_timeout(30000)
                
                logger.info("[YT] Navigating to YouTube Studio...")
                page.goto(STUDIO_URL, wait_until="domcontentloaded")
                
                if _detect_login_redirect(page.url):
                    logger.error(f"[YT] Session expired or invalid for {channel_id}. Manual re-auth required.")
                    logger.info("[YT] ⏳ Session expired! Please log in now. Waiting 60 seconds...")
                    time.sleep(60)
                    browser.close()
                    return False
                
                # 1. Click Create -> Upload Videos
                logger.info("[YT] Opening upload modal...")
                try:
                    # Try clicking the Create button with resilient locators
                    create_btn = page.locator("#create-icon, ytcp-button#create-icon, [aria-label='Create']").first
                    create_btn.wait_for(state="visible", timeout=10000)
                    create_btn.click()
                    
                    upload_item = page.locator("#text-item-0, tp-yt-paper-item:has-text('Upload videos')").first
                    upload_item.wait_for(state="visible", timeout=10000)
                    upload_item.click()
                except PlaywrightTimeoutError:
                    # Fallback: Navigate directly to the upload URL
                    logger.warning("[YT] Could not click Create. Attempting direct upload URL fallback.")
                    current_url = page.url.split('?')[0] # Remove any query params
                    if current_url.endswith('/'):
                        current_url = current_url[:-1]
                    if '/channel/' in current_url:
                        upload_url = f"{current_url}/videos/upload?d=sq"
                        page.goto(upload_url, wait_until="domcontentloaded")
                    else:
                        raise Exception("Not on a channel URL. Are you logged in?")
                
                # 2. Select file
                logger.info(f"[YT] Uploading file: {video_path}")
                with page.expect_file_chooser() as fc_info:
                    page.click("ytcp-button#select-files-button")
                file_chooser = fc_info.value
                file_chooser.set_files(str(video_path))
                
                # Wait for upload modal to transition to details phase
                page.wait_for_selector("ytcp-video-description", state="visible", timeout=60000)
                
                # 3. Details Step
                logger.info("[YT] Filling metadata...")
                # Title box is usually a contenteditable div inside ytcp-social-suggestions-textbox
                title_box = page.locator("#title-textarea #textbox")
                title_box.click()
                page.keyboard.press("Control+A")
                page.keyboard.press("Backspace")
                title_box.type(title[:100], delay=10) # YT limits title to 100 chars
                
                desc_box = page.locator("#description-textarea #textbox")
                desc_box.click()
                page.keyboard.press("Control+A")
                page.keyboard.press("Backspace")
                desc_box.type(description[:5000], delay=5)
                
                # Audience: Not made for kids
                kids_radio = page.locator("tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']")
                kids_radio.scroll_into_view_if_needed()
                kids_radio.click()
                
                # Next -> Next -> Next until Visibility
                logger.info("[YT] Navigating through wizard...")
                for _ in range(3):
                    next_btn = page.locator("ytcp-button#next-button")
                    next_btn.wait_for(state="visible", timeout=10000)
                    next_btn.click()
                    time.sleep(2)
                
                # 4. Visibility / Schedule Step
                if schedule_date and schedule_time:
                    logger.info(f"[YT] Scheduling for {schedule_date} at {schedule_time}...")
                    schedule_radio = page.locator("tp-yt-paper-radio-button[name='SCHEDULE']")
                    schedule_radio.wait_for(state="visible", timeout=10000)
                    schedule_radio.click()
                    time.sleep(1)
                    
                    # Date input
                    date_input = page.locator("ytcp-text-dropdown-trigger#datepicker-trigger input")
                    date_input.click()
                    page.keyboard.press("Control+A")
                    page.keyboard.press("Backspace")
                    date_input.type(schedule_date, delay=50)
                    page.keyboard.press("Enter")
                    time.sleep(1)
                    
                    # Time input
                    time_input = page.locator("ytcp-text-dropdown-trigger#time-of-day-trigger input")
                    time_input.click()
                    page.keyboard.press("Control+A")
                    page.keyboard.press("Backspace")
                    time_input.type(schedule_time, delay=50)
                    page.keyboard.press("Enter")
                    time.sleep(1)
                    
                    logger.info("[YT] Clicking Schedule...")
                    publish_btn = page.locator("ytcp-button#done-button")
                    publish_btn.click()
                else:
                    logger.info("[YT] Setting visibility to Public...")
                    public_radio = page.locator("tp-yt-paper-radio-button[name='PUBLIC']")
                    public_radio.wait_for(state="visible", timeout=10000)
                    public_radio.click()
                    
                    logger.info("[YT] Clicking Publish...")
                    publish_btn = page.locator("ytcp-button#done-button")
                    publish_btn.click()
                
                # 5. Wait for the success dialog (share dialog)
                logger.info("[YT] Waiting for upload success confirmation...")
                page.wait_for_selector("ytcp-video-share-dialog", state="visible", timeout=300000) # 5 minutes max wait
                
                logger.success(f"[YT] Upload fully completed and published for {channel_id}!")
                browser.close()
                return True
                
            except PlaywrightTimeoutError as e:
                logger.error(f"[YT] Playwright Timeout on attempt {attempt}: {e}")
                logger.info("[YT] ⏳ Waiting 60 seconds before closing so you can check the Chrome window...")
                time.sleep(60)
                if browser: browser.close()
                time.sleep(5)
                continue
            except Exception as e:
                import traceback
                logger.error(f"[YT] Unexpected error on attempt {attempt}:\n{traceback.format_exc()}")
                logger.info("[YT] ⏳ Waiting 60 seconds before closing so you can check the Chrome window...")
                time.sleep(60)
                if browser: browser.close()
                time.sleep(5)
                continue
            
    logger.error(f"[YT] Failed to upload {video_path} after {retry_count} retries.")
    return False
