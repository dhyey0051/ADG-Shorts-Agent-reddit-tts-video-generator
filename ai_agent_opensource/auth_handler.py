"""
auth_handler.py — ADG PRODUCTION (v9.0 — Persistent Multi-User Edition)

Changes from v8.4:
  • User preferences persisted to disk per-account (JSON, keyed by email)
  • Login no longer triggers a full session reset — state is preserved
  • Multi-user isolation: each email owns a separate profile file
  • Developer / debug mode REMOVED from production
  • Mandatory setup validation before allowing pipeline launch
"""

from __future__ import annotations

import os
import json
import hashlib
from pathlib import Path
from typing import Optional, Any

import streamlit as st
from groq import Groq


# ── Constants ─────────────────────────────────────────────────────────────────

GOOGLE_CLIENT_ID     = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
REDIRECT_URI         = os.getenv("REDIRECT_URI", "http://localhost:8502")

MAX_TABS_STANDARD = 4

# Directory where per-user preference files are stored.
# Override via USER_DATA_DIR env var if you want a different location.
_BASE_DIR      = os.getenv("ADG_BASE_DIR", r"/path/to/ai_agent")
USER_DATA_DIR  = Path(os.getenv("USER_DATA_DIR", os.path.join(_BASE_DIR, "user_profiles")))
USER_DATA_DIR.mkdir(parents=True, exist_ok=True)

# Keys that constitute "user preferences" and must be saved / restored.
PREFERENCE_KEYS = [
    "sel_cat",          # 📂 Category
    "sel_sg",           # 🎭 Sub-Genre
    "sel_sub",          # 📰 Subreddit
    "sel_style",        # 🎨 Subtitle Style
    "sel_voice",        # 🎙️ Narrator Voice
    "sel_bg",           # 🎥 Background Video Folder
    "operation_mode",   # Manual / Autopilot
    "groq_api_key",     # 🔑 Groq API Key (persisted per-user)
    "groq_key_valid",   # ✅ Key validation status
]

# Keys that are purely runtime/session and must NOT be wiped on login.
_RUNTIME_KEYS = {
    "current_page", "agent_running", "agent_status", "log_lines",
    "videos_made", "stories_scraped", "last_video_path", "last_video_title",
    "yt_upload_result", "yt_oauth_token", "yt_linked", "last_error",
    "last_error_traceback", "pipeline_stages", "upload_percent",
}


# ── Profile Path Helper ───────────────────────────────────────────────────────

def _profile_path(email: str) -> Path:
    """Return a filesystem-safe path for the user's profile JSON."""
    safe = hashlib.md5(email.lower().encode()).hexdigest()
    return USER_DATA_DIR / f"profile_{safe}.json"


# ── Disk Persistence ──────────────────────────────────────────────────────────

def save_user_preferences(email: str) -> None:
    """
    Persist PREFERENCE_KEYS from session_state to the user's profile file.
    Safe to call on every page interaction (fast, no network I/O).
    """
    if not email:
        return
    prefs: dict[str, Any] = {}
    for key in PREFERENCE_KEYS:
        val = st.session_state.get(key)
        if val is not None:
            prefs[key] = val

    path = _profile_path(email)
    try:
        existing: dict = {}
        if path.exists():
            existing = json.loads(path.read_text(encoding="utf-8"))
        existing.update(prefs)
        path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass  # Never crash the app over a preference save failure


def load_user_preferences(email: str) -> dict[str, Any]:
    """
    Load saved preferences for *email* from disk.
    Returns an empty dict if no profile exists yet.
    """
    if not email:
        return {}
    path = _profile_path(email)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def restore_user_preferences(email: str) -> None:
    """
    Inject saved preferences into session_state WITHOUT overwriting keys that
    are already set in this session (so user changes mid-session are preserved).
    Call this once right after a successful login.
    """
    prefs = load_user_preferences(email)
    for key, val in prefs.items():
        # Only restore if the key is not already present (fresh session) or if
        # the current value is still the initialisation default (None/"").
        current = st.session_state.get(key)
        if current is None or current == "":
            st.session_state[key] = val
        # For selectboxes the Streamlit widget reads from session_state on first
        # render — setting the key here is sufficient.


# ── Session Bootstrap ─────────────────────────────────────────────────────────

def init_auth_state() -> None:
    """Initialise all auth-related session_state keys once per session."""
    defaults = {
        "authenticated":          False,
        "user_email":             None,
        "user_name":              None,
        "user_picture":           None,
        "groq_api_key":           None,
        "groq_key_valid":         False,
        "golden_ticket_slide":    0,    # 0 = Google sign-in, 1 = API key
        "tab_count":              1,
        "tab_names":              ["Page 1"],
        "active_tab":             0,
        # Flag so we restore prefs exactly once after login
        "_prefs_restored":        False,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


# ── Groq Key Validator ────────────────────────────────────────────────────────

def validate_groq_key(api_key: str) -> tuple[bool, str]:
    """
    Validates the Groq key via a minimal live call (llama-3.1-8b-instant).
    Returns (is_valid, message).
    """
    if not api_key or len(api_key.strip()) < 20:
        return False, "Key is too short."
    try:
        import requests as _req
        resp = _req.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key.strip()}",
                "Content-Type":  "application/json",
            },
            json={
                "model":      "llama-3.1-8b-instant",
                "messages":   [{"role": "user", "content": "ping"}],
                "max_tokens": 1,
            },
            timeout=12,
        )
        if resp.status_code == 200:
            return True, "Key validated."
        if resp.status_code == 429:
            return True, "Key accepted (rate-limited)."
        err = resp.json().get("error", {})
        return False, err.get("message", f"HTTP {resp.status_code}")
    except Exception as exc:
        err = str(exc)
        if "401" in err or "invalid_api_key" in err.lower() or "authentication" in err.lower():
            return False, "Invalid API key — authentication failed."
        return False, f"Validation error: {err[:120]}"


# ── Google OAuth Helpers ──────────────────────────────────────────────────────

def _build_google_auth_url() -> str:
    params = (
        f"client_id={GOOGLE_CLIENT_ID}"
        "&response_type=code"
        "&scope=openid%20email%20profile"
        f"&redirect_uri={REDIRECT_URI}"
        "&access_type=offline"
        "&prompt=select_account"
    )
    return f"https://accounts.google.com/o/oauth2/v2/auth?{params}"


def handle_google_callback() -> bool:
    """
    Exchange the ?code= query param for tokens and populate session_state.
    Returns True if login was successful.

    IMPORTANT: This no longer wipes session_state on success — it only sets
    the authentication keys so that existing runtime state is preserved.
    """
    try:
        query_params = st.query_params
        code = query_params.get("code")
        if not code:
            return False

        import urllib.request
        import urllib.parse
        import base64

        token_data = urllib.parse.urlencode({
            "code":          code,
            "client_id":     GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_CLIENT_SECRET,
            "redirect_uri":  REDIRECT_URI,
            "grant_type":    "authorization_code",
        }).encode()

        req = urllib.request.Request(
            "https://oauth2.googleapis.com/token",
            data=token_data,
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            tokens = json.loads(resp.read())

        id_token = tokens.get("id_token", "")
        payload_b64 = id_token.split(".")[1]
        payload_b64 += "=" * (-len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(payload_b64))

        email = payload.get("email", "unknown@google.com")

        # ── Set identity WITHOUT resetting the whole session ──────────────────
        st.session_state.authenticated  = True
        st.session_state.user_email     = email
        st.session_state.user_name      = payload.get("name",    "Commander")
        st.session_state.user_picture   = payload.get("picture", "")
        st.session_state._prefs_restored = False   # will trigger restore below

        # Move to API-key slide (slide 1)
        st.session_state.golden_ticket_slide = 1

        st.query_params.clear()
        return True

    except Exception as e:
        st.error(f"Login failed: {str(e)}")
        st.query_params.clear()
        return False


# ── Tab Management ────────────────────────────────────────────────────────────

def add_tab() -> bool:
    if st.session_state.tab_count >= MAX_TABS_STANDARD:
        return False
    st.session_state.tab_count += 1
    n = st.session_state.tab_count
    st.session_state.tab_names.append(f"Page {n}")
    st.session_state.active_tab = n - 1
    return True


# ── Guard Functions ───────────────────────────────────────────────────────────

def is_fully_authenticated() -> bool:
    return (
        st.session_state.get("authenticated", False)
        and st.session_state.get("groq_key_valid", False)
    )


def get_active_groq_client() -> Optional[Groq]:
    key = st.session_state.get("groq_api_key")
    if not key or not st.session_state.get("groq_key_valid", False):
        return None
    return Groq(api_key=key)


# ── Mandatory Setup Validator ─────────────────────────────────────────────────

def validate_user_setup(required_keys: list[str]) -> tuple[bool, list[str]]:
    """
    Check that every required preference key has a non-empty value.
    Returns (all_valid: bool, list_of_missing_labels).
    """
    label_map = {
        "sel_cat":   "📂 Category",
        "sel_sg":    "🎭 Sub-Genre",
        "sel_sub":   "📰 Subreddit",
        "sel_style": "🎨 Subtitle Style",
        "sel_voice": "🎙️ Narrator Voice",
        "sel_bg":    "🎥 Background Video Folder",
    }
    missing = []
    for key in required_keys:
        val = st.session_state.get(key)
        if val is None or str(val).strip() == "":
            missing.append(label_map.get(key, key))
    return len(missing) == 0, missing


# ── Sign-Out Helper ───────────────────────────────────────────────────────────

def sign_out() -> None:
    """
    Save preferences before clearing session so they're ready on next login.
    Only authentication and preference keys are cleared; page state is kept
    so the UI doesn't flash weirdly.
    """
    email = st.session_state.get("user_email")
    if email:
        save_user_preferences(email)

    # Keys to clear on sign-out (auth + preferences).  Runtime keys survive.
    clear_keys = [
        "authenticated", "user_email", "user_name", "user_picture",
        "groq_api_key", "groq_key_valid", "golden_ticket_slide",
        "_prefs_restored", "groq_validation_error", "groq_last_error_msg",
    ] + PREFERENCE_KEYS

    for k in clear_keys:
        st.session_state.pop(k, None)