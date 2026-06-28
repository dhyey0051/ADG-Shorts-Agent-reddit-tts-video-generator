"""
auth/channel_auth_setup.py — Mayu OS · ADG PRODUCTION
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
One-time manual authentication bootstrapper for isolated YouTube channel profiles.

Usage:
    python auth/channel_auth_setup.py

Each run creates or reuses a Chromium persistent profile for a single channel_id.
The operator logs in manually, completes 2FA, then presses ENTER to persist.
Subsequent uploads reuse the stored session — no repeated 2FA.
"""

from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

# ── Project root = two levels up from this file ───────────────────────────────
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
PROFILES_DIR: Path = PROJECT_ROOT / "browser_profiles"
LOGS_DIR:     Path = PROJECT_ROOT / "logs"

STUDIO_URL = "https://studio.youtube.com"

# ── Realistic Chromium launch args (production-safe, no security disabled) ────
BROWSER_ARGS: list[str] = [
    "--start-maximized",
    "--disable-blink-features=AutomationControlled",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-extensions-except=",
    "--disable-popup-blocking",
]

# ── Logging setup ─────────────────────────────────────────────────────────────
LOGS_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOGS_DIR / "channel_auth.log", encoding="utf-8"),
    ],
)
log = logging.getLogger("channel_auth_setup")


# ══════════════════════════════════════════════════════════════════════════════
#  INPUT VALIDATION
# ══════════════════════════════════════════════════════════════════════════════

_CHANNEL_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{1,47}$")


def _prompt_channel_id() -> str:
    """
    Interactively prompt the operator for a valid channel_id.

    Rules
    -----
    - Lowercase letters, digits, and underscores only.
    - Must begin with a letter.
    - 2–48 characters total.
    - Retries on invalid input until the operator provides a valid value
      or presses Ctrl-C.

    Returns
    -------
    str
        The validated channel_id.

    Raises
    ------
    SystemExit
        If the operator sends KeyboardInterrupt (Ctrl-C).
    """
    print("\n" + "═" * 60)
    print("  Mayu OS · Channel Auth Setup")
    print("═" * 60)
    print("  Channel ID rules:")
    print("    • lowercase letters, digits, underscores only")
    print("    • must start with a letter")
    print("    • 2–48 characters")
    print("  Examples: horror_main  drama_alt  finance_channel_3")
    print("═" * 60 + "\n")

    while True:
        try:
            raw = input("Enter Channel ID: ").strip()
        except KeyboardInterrupt:
            print("\n[ABORT] Setup cancelled by operator.")
            sys.exit(0)

        if _CHANNEL_ID_RE.match(raw):
            return raw

        print(
            f"  ❌  Invalid channel_id '{raw}'. "
            "Use lowercase letters/digits/underscores, start with a letter, 2-48 chars.\n"
        )


# ══════════════════════════════════════════════════════════════════════════════
#  PROFILE DIRECTORY MANAGEMENT
# ══════════════════════════════════════════════════════════════════════════════

def _resolve_profile_dir(channel_id: str) -> Path:
    """
    Return (and create if absent) the persistent profile directory for *channel_id*.

    Parameters
    ----------
    channel_id : str
        Validated channel identifier, e.g. ``"horror_main"``.

    Returns
    -------
    Path
        Absolute path to ``browser_profiles/{channel_id}/``.

    Raises
    ------
    PermissionError
        If the directory cannot be created due to filesystem permissions.
    """
    profile_dir = PROFILES_DIR / channel_id
    try:
        profile_dir.mkdir(parents=True, exist_ok=True)
        log.debug("Profile directory ready: %s", profile_dir)
        return profile_dir
    except PermissionError as exc:
        log.critical("Cannot create profile directory '%s': %s", profile_dir, exc)
        raise


def _is_profile_corrupted(profile_dir: Path) -> bool:
    """
    Heuristic check: if the profile directory exists but is completely empty
    after a previous partial run, treat it as potentially corrupted and warn.

    Parameters
    ----------
    profile_dir : Path
        Path to the channel's profile directory.

    Returns
    -------
    bool
        True only when the directory exists AND is empty (no files at all).
    """
    if not profile_dir.exists():
        return False
    items = list(profile_dir.iterdir())
    if not items:
        log.warning(
            "Profile directory '%s' exists but is empty — "
            "it may be corrupted or was never fully initialized.",
            profile_dir,
        )
        return True
    return False


# ══════════════════════════════════════════════════════════════════════════════
#  SESSION VALIDATION
# ══════════════════════════════════════════════════════════════════════════════

def _validate_session(page) -> bool:  # type: ignore[override]
    """
    Confirm that the browser has an authenticated YouTube Studio session.

    Strategy
    --------
    After the operator presses ENTER we check the current URL and the
    presence of a Studio-specific DOM element.  If the page has been
    redirected to ``accounts.google.com`` or ``youtube.com/signin``,
    authentication failed.

    Parameters
    ----------
    page : playwright.sync_api.Page
        The Playwright page object currently displaying YouTube Studio.

    Returns
    -------
    bool
        True when the session is confirmed authenticated.
    """
    current_url: str = page.url
    log.debug("Validating session — current URL: %s", current_url)

    google_login_indicators = (
        "accounts.google.com",
        "signin",
        "ServiceLogin",
        "CheckCookie",
    )
    for indicator in google_login_indicators:
        if indicator in current_url:
            log.error("Session NOT authenticated — URL contains '%s'.", indicator)
            return False

    if "studio.youtube.com" not in current_url:
        log.error(
            "Session NOT authenticated — not on YouTube Studio (URL: %s).", current_url
        )
        return False

    # Lightweight DOM probe: look for the Studio navigation sidebar avatar/channel icon
    try:
        page.wait_for_selector(
            "ytcp-account-icon, #avatar-btn, yt-img-shadow#channel-icon-container",
            timeout=8_000,
        )
        log.info("Session authenticated ✔  (Studio element detected).")
        return True
    except Exception:
        log.warning(
            "Studio DOM element not found — session may be partially loaded "
            "or authentication incomplete."
        )
        return False


# ══════════════════════════════════════════════════════════════════════════════
#  CORE AUTH FLOW
# ══════════════════════════════════════════════════════════════════════════════

def run_auth_setup(channel_id: str) -> None:
    """
    Execute the full one-time authentication bootstrap for *channel_id*.

    Steps
    -----
    1. Resolve / create the persistent profile directory.
    2. Launch a headful Chromium persistent context.
    3. Open YouTube Studio.
    4. Wait for the operator to authenticate manually.
    5. Validate the session.
    6. Persist on success; offer retry on failure.
    7. Close browser gracefully.

    Parameters
    ----------
    channel_id : str
        Validated channel identifier.

    Raises
    ------
    SystemExit
        On unrecoverable errors (import failure, repeated auth failure after
        operator declines retry).
    """
    try:
        from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
    except ImportError:
        log.critical(
            "Playwright is not installed. "
            "Run:  pip install playwright && playwright install chromium"
        )
        sys.exit(1)

    profile_dir = _resolve_profile_dir(channel_id)

    if _is_profile_corrupted(profile_dir):
        print(
            f"\n  ⚠️   Profile directory '{profile_dir}' is empty.\n"
            "  Proceeding will create a fresh session.\n"
        )

    log.info("Starting auth setup for channel_id='%s' | profile='%s'", channel_id, profile_dir)

    authenticated = False
    attempt = 0

    while not authenticated:
        attempt += 1
        log.info("Auth attempt #%d for channel_id='%s'.", attempt, channel_id)

        try:
            with sync_playwright() as pw:
                log.debug("Launching persistent Chromium context…")
                try:
                    context = pw.chromium.launch_persistent_context(
                        user_data_dir=str(profile_dir),
                        headless=False,
                        args=BROWSER_ARGS,
                        viewport={"width": 1440, "height": 900},
                        locale="en-US",
                        timezone_id="America/New_York",
                        accept_downloads=True,
                    )
                except Exception as launch_exc:
                    log.critical("Browser launch failed: %s", launch_exc)
                    print(f"\n  [X] Browser failed to launch: {launch_exc}")
                    print("  Ensure no other Chrome instances are using this profile folder.")
                    sys.exit(1)

                page = context.new_page()

                print(
                    f"\n  🌐  Opening YouTube Studio for channel: {channel_id!r} …"
                )
                try:
                    page.goto(STUDIO_URL, timeout=45_000, wait_until="domcontentloaded")
                    log.debug("YouTube Studio page loaded.")
                except PWTimeout:
                    log.error("Timed out loading YouTube Studio.")
                    print(
                        "\n  ❌  Timed out loading YouTube Studio.\n"
                        "      Check your internet connection and try again."
                    )
                    context.close()
                    sys.exit(1)

                # ── Operator instructions ─────────────────────────────────────
                print("\n" + "─" * 60)
                print(f"  MANUAL AUTH REQUIRED — Channel: {channel_id!r}")
                print("─" * 60)
                print("  1. Log into the CORRECT Google / YouTube account.")
                print("  2. Complete any 2FA / phone verification prompts.")
                print("  3. Wait until YouTube Studio is fully loaded.")
                print("     (You should see your channel dashboard.)")
                print("  4. Then press ENTER here to save the session.")
                print("─" * 60)

                try:
                    input("\n  ▶  Press ENTER when YouTube Studio is fully loaded… ")
                except KeyboardInterrupt:
                    log.warning("Auth interrupted by operator (Ctrl-C).")
                    print("\n  [ABORT] Auth cancelled.")
                    context.close()
                    sys.exit(0)

                # ── Validate ──────────────────────────────────────────────────
                log.info("Validating session…")
                authenticated = _validate_session(page)

                if authenticated:
                    log.info(
                        "✔  Session persisted for channel_id='%s' at '%s'.",
                        channel_id,
                        profile_dir,
                    )
                    print(
                        f"\n  ✅  Authentication successful!\n"
                        f"     Session stored at: {profile_dir}\n"
                        f"     Future uploads for '{channel_id}' will reuse this session.\n"
                    )
                    context.close()
                else:
                    log.error(
                        "Session validation failed on attempt #%d for channel_id='%s'.",
                        attempt,
                        channel_id,
                    )
                    print(
                        "\n  ❌  Authentication could not be confirmed.\n"
                        "      Make sure you are fully logged in to YouTube Studio\n"
                        "      before pressing ENTER.\n"
                    )
                    try:
                        retry = (
                            input("  Retry? (y/n): ").strip().lower()
                        )
                    except KeyboardInterrupt:
                        retry = "n"

                    context.close()

                    if retry != "y":
                        log.info("Operator declined retry. Exiting.")
                        print("\n  Setup aborted. Run this script again when ready.\n")
                        sys.exit(1)
                    # Loop continues for retry

        except KeyboardInterrupt:
            log.warning("Setup interrupted by operator.")
            print("\n  [ABORT] Setup cancelled.")
            sys.exit(0)
        except Exception as exc:
            log.exception("Unexpected error during auth setup: %s", exc)
            print(f"\n  [X] Unexpected error: {exc}\n  Check logs for details.")
            sys.exit(1)


# ══════════════════════════════════════════════════════════════════════════════
#  ENTRYPOINT
# ══════════════════════════════════════════════════════════════════════════════

def main() -> None:
    """CLI entrypoint: prompt for channel ID and run auth bootstrap."""
    if len(sys.argv) > 1:
        channel_id = sys.argv[1]
    else:
        channel_id = _prompt_channel_id()
    run_auth_setup(channel_id)


if __name__ == "__main__":
    main()
