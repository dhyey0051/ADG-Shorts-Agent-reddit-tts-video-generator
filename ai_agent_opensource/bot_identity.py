"""
bot_identity.py — Persistent Reddit Browser Profile Setup
One-time utility to create and authenticate a persistent Chromium profile.
Run this ONCE manually, then use scraper.py unattended.
"""

import sys
from pathlib import Path
from loguru import logger
from playwright.sync_api import sync_playwright, Playwright

PROFILE_DIR: str = "reddit_profile"
REDDIT_LOGIN_URL: str = "https://www.reddit.com/login"


def setup_logger() -> None:
    logger.remove()
    logger.add(
        sys.stderr,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}",
        colorize=True,
    )


def launch_profile_browser(p: Playwright):
    """Launch a persistent Chromium context using the reddit_profile directory."""
    profile_path = Path(PROFILE_DIR).resolve()
    profile_path.mkdir(parents=True, exist_ok=True)

    logger.info(f"Launching persistent browser profile at: {profile_path}")

    context = p.chromium.launch_persistent_context(
        user_data_dir=str(profile_path),
        headless=True,
        # ADDED: Realistic User-Agent to bypass the white screen block
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        args=[
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
        ],
        viewport={"width": 1280, "height": 800},
    )

    return context


def get_or_create_page(context):
    """Reuse the first existing tab or open a new one."""
    if context.pages:
        page = context.pages[0]
        logger.debug("Reusing existing tab.")
    else:
        page = context.new_page()
        logger.debug("Opened new tab.")
    return page


def navigate_to_login(page) -> None:
    """Navigate the browser to Reddit's login page."""
    logger.info(f"Navigating to {REDDIT_LOGIN_URL}")
    try:
        page.goto(REDDIT_LOGIN_URL, wait_until="domcontentloaded", timeout=30000)
        logger.success("Reddit login page loaded.")
    except Exception as exc:
        logger.warning(f"Navigation warning (may be fine if already logged in): {exc}")


def prompt_user_login() -> None:
    """Print manual login instructions and wait for the user to confirm."""
    print()
    print("=" * 60)
    print("  MANUAL LOGIN REQUIRED")
    print("=" * 60)
    print()
    print("  A browser window has opened to the Reddit login page.")
    print()
    print("  Steps:")
    print("    1. Enter your Reddit username and password.")
    print("    2. Complete any CAPTCHA if prompted.")
    print("    3. Complete any 2FA / two-factor authentication.")
    print("    4. Wait until the Reddit homepage fully loads.")
    print("    5. Come back here and press ENTER to save your session.")
    print()
    print("  NOTE: Do NOT close the browser manually.")
    print("        Let this script close it after you press ENTER.")
    print()
    input("  >>> Press ENTER when you are logged in and on the Reddit homepage: ")
    print()


def save_and_close(context) -> None:
    """Persist the storage state and cleanly close the browser context."""
    logger.info("Saving authenticated browser state...")
    try:
        context.storage_state(path=str(Path(PROFILE_DIR) / "storage_state.json"))
        logger.success("Storage state saved to reddit_profile/storage_state.json")
    except Exception as exc:
        logger.warning(f"Could not export storage state (profile directory is sufficient): {exc}")

    logger.info("Closing browser context...")
    context.close()
    logger.success("Browser closed cleanly.")


def main() -> None:
    setup_logger()
    logger.info("bot_identity.py — Reddit Persistent Profile Setup")
    logger.info("Starting one-time authentication flow...")

    with sync_playwright() as p:
        context = launch_profile_browser(p)
        page = get_or_create_page(context)
        navigate_to_login(page)
        prompt_user_login()
        save_and_close(context)

    print()
    print("=" * 60)
    print("  SETUP COMPLETE")
    print("=" * 60)
    print()
    print("  Your Reddit session has been saved to:")
    print(f"    ./{PROFILE_DIR}/")
    print()
    print("  You can now run scraper.py unattended.")
    print("  Re-run bot_identity.py only if your session expires.")
    print()


if __name__ == "__main__":
    main()
