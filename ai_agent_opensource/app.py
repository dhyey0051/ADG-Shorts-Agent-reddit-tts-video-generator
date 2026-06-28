"""
app.py — ADG PRODUCTION  v8.4 (THE MASTER BUILD)
Run with: streamlit run app.py

FEATURES:
  • Golden Ticket Google OAuth Login (with Auto-Bypass)
  • Restored Voice Selection dropdown
  • RESTORED Background Genre Selector pointed to assets/bg/...
  • Branding & Identity Saver
  • Crash Catcher (Terminal waits for ENTER on fatal errors)
  • Hawk-Eye Playwright Auto-Uploader integration
"""

import streamlit as st

# Auto-load preferences for local user
if 'groq_key_valid' not in st.session_state:
    try:
        from auth.auth_backend import AuthHandler
        _temp_auth = AuthHandler()
        prefs = _temp_auth.load_user_preferences('local_user@oracle.com')
        if prefs and prefs.get('groq_api_key'):
            st.session_state['groq_api_key'] = prefs['groq_api_key']
            st.session_state['groq_key_valid'] = True
    except Exception:
        pass

st.set_page_config(
    page_title="ADG PRODUCTION — MISSION CONTROL",
    page_icon="👑",
    layout="wide",
    initial_sidebar_state="expanded",
)

import os, sys, re, time, subprocess, traceback
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

_env_groq_key = os.getenv("GROQ_API_KEY", "").strip()

import auth_handler

# ══════════════════════════════════════════════════════════════════════════════
#  GLOBAL CSS
# ══════════════════════════════════════════════════════════════════════════════

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@400;700;900&family=Rajdhani:wght@300;400;600;700&family=Share+Tech+Mono&display=swap');

:root {
    --bg-primary:   #0A0D12;
    --bg-secondary: #111827;
    --bg-tertiary:  #1C2333;
    --gold:         #FFD700;
    --gold-dim:     #B8860B;
    --gold-glow:    rgba(255,215,0,0.35);
    --emerald:      #50C878;
    --diamond:      #00EEFF;
    --accent-cyan:  #00D4FF;
    --text-primary: #E8E8E8;
    --text-dim:     #8B949E;
    --glass-bg:     rgba(22,27,34,0.75);
    --glass-border: rgba(255,215,0,0.18);
    --red-accent:   #FF4444;
    --matrix-green: #00FF41;
    --border-radius:20px;
}
* { box-sizing: border-box; }

.stApp {
    background: var(--bg-primary) !important;
    background-image:
        radial-gradient(ellipse at 15% 15%, rgba(80,200,120,0.05) 0%, transparent 50%),
        radial-gradient(ellipse at 85% 80%, rgba(0,238,255,0.04) 0%, transparent 50%),
        repeating-linear-gradient(0deg,  transparent, transparent 80px, rgba(255,215,0,0.012) 80px, rgba(255,215,0,0.012) 81px),
        repeating-linear-gradient(90deg, transparent, transparent 80px, rgba(255,215,0,0.012) 80px, rgba(255,215,0,0.012) 81px) !important;
    font-family: 'Rajdhani', sans-serif !important;
    color: var(--text-primary) !important;
}

[data-testid="stSidebar"] {
    background: linear-gradient(180deg,#060810 0%,#0E1622 100%) !important;
    border-right: 1px solid var(--glass-border) !important;
}
[data-testid="stSidebar"]::before {
    content:''; position:absolute; top:0; left:0; right:0; height:3px;
    background: linear-gradient(90deg, var(--emerald), var(--diamond), var(--gold));
}

#MainMenu, footer, header { visibility: hidden !important; }
.stDeployButton { display: none !important; }

h1,h2,h3 {
    font-family:'Orbitron',sans-serif !important;
    color:var(--gold) !important;
    text-shadow:0 0 20px var(--gold-glow) !important;
    letter-spacing:2px !important;
}

/* ── Nav items ──────────────────────────────────────── */
.nav-item {
    display:flex; align-items:center; gap:10px;
    padding:10px 16px; border-radius:12px;
    font-family:'Orbitron',sans-serif; font-size:0.68rem;
    font-weight:700; letter-spacing:3px; text-transform:uppercase;
    cursor:pointer; transition:all 0.2s; margin-bottom:6px;
    border:1px solid transparent;
    color: var(--text-dim);
}
.nav-item:hover   { border-color:rgba(255,215,0,0.25); color:var(--gold); background:rgba(255,215,0,0.05); }
.nav-item.active  { border-color:var(--gold); color:var(--gold); background:rgba(255,215,0,0.1);
                    box-shadow:0 0 16px rgba(255,215,0,0.1); }

/* ── Glass cards ────────────────────────────────────── */
.glass-card {
    background: var(--glass-bg);
    border: 1px solid var(--glass-border);
    border-radius: var(--border-radius);
    padding: 28px 32px;
    margin-bottom: 20px;
    backdrop-filter: blur(12px);
}
.glass-card-title {
    font-family:'Orbitron',sans-serif; font-size:0.7rem;
    color:var(--gold-dim); letter-spacing:4px; text-transform:uppercase;
    margin-bottom:18px;
}

/* ── Status badges ──────────────────────────────────── */
.status-badge {
    display:inline-flex; align-items:center; gap:8px;
    padding:6px 16px; border-radius:50px;
    font-family:'Rajdhani',sans-serif; font-weight:600;
    font-size:0.85rem; letter-spacing:2px;
}
.badge-ready   { background:rgba(0,255,65,0.12);  border:1px solid rgba(0,255,65,0.35);  color:#00FF41; }
.badge-running { background:rgba(255,215,0,0.12); border:1px solid rgba(255,215,0,0.35); color:#FFD700; }
.badge-error   { background:rgba(255,68,68,0.12); border:1px solid rgba(255,68,68,0.35); color:#FF4444; }
.pulse-dot { width:8px;height:8px;border-radius:50%;display:inline-block;animation:pulseDot 1.5s ease-in-out infinite; }
.pulse-dot.green { background:#00FF41; box-shadow:0 0 6px #00FF41; }
.pulse-dot.gold  { background:#FFD700; box-shadow:0 0 6px #FFD700; }
.pulse-dot.red   { background:#FF4444; box-shadow:0 0 6px #FF4444; }
@keyframes pulseDot { 0%,100%{transform:scale(1);opacity:1} 50%{transform:scale(1.4);opacity:0.6} }

/* ── Terminal window ────────────────────────────────── */
.terminal-window {
    background: #050810;
    border: 1px solid rgba(0,255,65,0.2);
    border-radius: 16px; overflow: hidden;
    font-family:'Share Tech Mono',monospace;
    box-shadow: 0 0 30px rgba(0,255,65,0.05), inset 0 0 40px rgba(0,0,0,0.5);
}
.terminal-topbar {
    background: rgba(255,255,255,0.03);
    border-bottom: 1px solid rgba(0,255,65,0.15);
    padding: 10px 14px;
    display: flex; align-items: center; gap: 8px;
}
.terminal-dot { width:12px;height:12px;border-radius:50%;display:inline-block; }
.dot-red    { background:#FF5F56; }
.dot-yellow { background:#FFBD2E; }
.dot-green  { background:#27C93F; }
.terminal-title {
    font-family:'Share Tech Mono',monospace; font-size:0.65rem;
    color:rgba(255,255,255,0.3); letter-spacing:2px; margin-left:4px;
}
.terminal-body {
    padding: 16px 20px; min-height: 280px; max-height: 380px;
    overflow-y: auto; font-size: 0.75rem; line-height:1.8;
}
.terminal-body::-webkit-scrollbar { width: 4px; }
.terminal-body::-webkit-scrollbar-thumb { background: rgba(0,255,65,0.25); border-radius:2px; }
.log-line { margin:2px 0; animation:logFadeIn 0.3s ease; }
.log-line.success { color:#00FF41; }
.log-line.error   { color:#FF4444; text-shadow:0 0 8px rgba(255,68,68,0.6); }
.log-line.warning { color:#FFD700; }
.log-line.info    { color:#00AAFF; }
@keyframes logFadeIn { from{opacity:0;transform:translateX(-8px)} to{opacity:1;transform:translateX(0)} }
.cursor-blink {
    display:inline-block; width:8px; height:14px;
    background:var(--matrix-green);
    animation:blink 1s step-end infinite; vertical-align:middle; margin-left:4px;
}
@keyframes blink { 0%,100%{opacity:1} 50%{opacity:0} }

/* ── Checklist items ────────────────────────────────── */
.checklist-item {
    display:flex; align-items:center; gap:14px;
    padding:14px 20px; border-radius:12px;
    background:rgba(255,255,255,0.02);
    border:1px solid rgba(255,255,255,0.06);
    margin-bottom:8px; transition:all 0.3s;
}
.checklist-item.active { border-color:rgba(255,215,0,0.35); background:rgba(255,215,0,0.05); }
.checklist-item.done   { border-color:rgba(0,255,65,0.35);  background:rgba(0,255,65,0.05); }
.checklist-item.error  { border-color:rgba(255,68,68,0.35); background:rgba(255,68,68,0.05); }
.checklist-icon { font-size:1.2rem; width:24px; text-align:center; }
.checklist-label { font-family:'Rajdhani',sans-serif; font-size:1rem; font-weight:600; letter-spacing:1px; color:var(--text-primary); flex:1; }
.checklist-time  { font-family:'Share Tech Mono',monospace; font-size:0.65rem; color:var(--text-dim); }

/* ── Diagnostic report ──────────────────────────────── */
.diag-card {
    background: rgba(255,68,68,0.06);
    border: 1px solid rgba(255,68,68,0.3);
    border-radius: 16px; padding: 22px 26px; margin-top:16px;
}
.diag-title {
    font-family:'Orbitron',sans-serif; font-size:0.75rem;
    color:#FF6B6B; letter-spacing:3px; margin-bottom:12px;
}

/* ── Mode selector ──────────────────────────────────── */
.mode-badge {
    display:inline-flex; align-items:center; gap:8px;
    padding:8px 20px; border-radius:50px; margin-bottom:14px;
    font-family:'Share Tech Mono',monospace; font-size:0.72rem; letter-spacing:2px;
}
.mode-manual    { background:rgba(0,212,255,0.1);  border:1px solid rgba(0,212,255,0.35);  color:var(--accent-cyan); }
.mode-autopilot { background:rgba(80,200,120,0.1); border:1px solid rgba(80,200,120,0.35); color:var(--emerald); }

/* ── Stat row ───────────────────────────────────────── */
.stat-row { display:flex; gap:16px; margin-bottom:24px; }
.stat-card {
    flex:1; background:rgba(22,27,34,0.8);
    border:1px solid rgba(255,215,0,0.12); border-radius:16px;
    padding:18px 22px; text-align:center; transition:all 0.3s;
}
.stat-card:hover { border-color:rgba(255,215,0,0.35); transform:translateY(-2px); }
.stat-number { font-family:'Orbitron',sans-serif; font-size:2rem; font-weight:900; color:var(--gold); text-shadow:0 0 12px var(--gold-glow); line-height:1; }
.stat-label  { font-family:'Rajdhani',sans-serif; font-size:0.72rem; color:var(--text-dim); letter-spacing:2px; text-transform:uppercase; margin-top:6px; }

/* ── Gallery ────────────────────────────────────────── */
.gallery-thumb {
    background:var(--bg-tertiary); border:1px solid var(--glass-border);
    border-radius:16px; overflow:hidden; transition:all 0.3s;
}
.gallery-thumb:hover { border-color:rgba(255,215,0,0.45); box-shadow:0 0 24px rgba(255,215,0,0.12); }
.thumb-inner {
    aspect-ratio:9/16; background:linear-gradient(180deg,#1a1f2e 0%,#0d1117 100%);
    display:flex; flex-direction:column; align-items:center; justify-content:center; gap:10px; padding:20px;
}
.thumb-icon { font-size:2.5rem; }
.thumb-name { font-family:'Share Tech Mono',monospace; font-size:0.62rem; color:var(--text-dim); text-align:center; word-break:break-all; }
.thumb-date { font-family:'Rajdhani',sans-serif; font-size:0.7rem; color:var(--gold-dim); }

/* ── YouTube panel ──────────────────────────────────── */
.yt-panel {
    background:rgba(255,0,0,0.05);
    border:1px solid rgba(255,68,68,0.28);
    border-radius:16px; padding:20px 24px; margin-top:16px;
}
.yt-panel-title {
    font-family:'Orbitron',sans-serif; font-size:0.72rem;
    color:#FF6B6B; letter-spacing:3px; margin-bottom:14px;
}
.yt-success-card {
    background:rgba(80,200,120,0.07); border:1px solid rgba(80,200,120,0.35);
    border-radius:14px; padding:18px 22px; margin-top:12px;
}
.yt-link {
    display:inline-block; font-family:'Rajdhani',sans-serif;
    font-size:1rem; font-weight:700; color:var(--gold);
    text-decoration:none; border-bottom:1px solid rgba(255,215,0,0.3);
    transition:color 0.2s;
}
.yt-link:hover { color:#FFA500; }

/* ── Golden Ticket ──────────────────────────────────── */
.ticket-wrapper { display:flex; justify-content:center; align-items:center; min-height:80vh; padding:40px 20px; }
.ticket {
    background:linear-gradient(135deg,#1a1500 0%,#2a2000 40%,#1a1500 100%);
    border:2px solid var(--gold); border-radius:24px; padding:48px 52px;
    max-width:560px; width:100%;
    box-shadow:0 0 60px rgba(255,215,0,0.25),0 0 120px rgba(255,215,0,0.08),inset 0 1px 0 rgba(255,215,0,0.15);
    position:relative; overflow:hidden;
}
.ticket-shine {
    position:absolute; top:-50%; left:-50%; width:200%; height:200%;
    background:conic-gradient(from 0deg at 50% 50%,transparent 0deg,rgba(255,215,0,0.04) 60deg,transparent 120deg);
    animation:ticketRotate 8s linear infinite;
}
@keyframes ticketRotate { from{transform:rotate(0deg)} to{transform:rotate(360deg)} }
.ticket-icon  { font-size:3rem; text-align:center; margin-bottom:12px; }
.ticket-title { font-family:'Orbitron',sans-serif; font-size:1.4rem; font-weight:900; text-align:center; color:var(--gold); letter-spacing:4px; text-shadow:0 0 20px var(--gold-glow); }
.ticket-subtitle { font-family:'Share Tech Mono',monospace; font-size:0.7rem; text-align:center; color:var(--gold-dim); letter-spacing:3px; margin-top:4px; }
.ticket-divider { height:1px; background:linear-gradient(90deg,transparent,rgba(255,215,0,0.4),transparent); margin:20px 0; }
.ticket-body { font-family:'Rajdhani',sans-serif; font-size:0.95rem; color:var(--text-dim); line-height:1.7; text-align:center; }
.ticket-dots { display:flex; justify-content:center; gap:8px; margin-top:6px; }
.ticket-dot { width:8px;height:8px;border-radius:50%;background:rgba(255,215,0,0.2); }
.ticket-dot.active { background:var(--gold); box-shadow:0 0 8px var(--gold); }

/* ── Crown divider ──────────────────────────────────── */
.crown-divider {
    height:1px;
    background:linear-gradient(90deg,transparent,rgba(255,215,0,0.25),transparent);
    margin:24px 0;
}

/* ── Footer ─────────────────────────────────────────── */
.adg-footer {
    text-align:center; padding:28px 0 18px;
    font-family:'Share Tech Mono',monospace;
    font-size:0.7rem; color:rgba(255,255,255,0.15);
    letter-spacing:3px; border-top:1px solid rgba(255,215,0,0.06); margin-top:30px;
}
.adg-footer .creator { color:rgba(255,215,0,0.4); letter-spacing:2px; }

/* ── Streamlit widget overrides ─────────────────────── */
.stSelectbox [data-baseweb="select"] > div {
    background:rgba(22,27,34,0.9) !important; border-color:var(--glass-border) !important;
    border-radius:12px !important; color:var(--text-primary) !important;
}
.stRadio [data-testid="stRadioLabel"] { font-family:'Rajdhani',sans-serif !important; font-size:1rem !important; color:var(--text-primary) !important; }
.stRadio [aria-checked="true"] div { background:var(--gold) !important; border-color:var(--gold) !important; }
.stButton > button {
    background:linear-gradient(135deg,rgba(255,215,0,0.15) 0%,rgba(255,215,0,0.08) 100%) !important;
    border:1px solid rgba(255,215,0,0.35) !important; border-radius:12px !important;
    color:var(--gold) !important; font-family:'Orbitron',sans-serif !important;
    font-size:0.72rem !important; font-weight:700 !important; letter-spacing:3px !important;
    transition:all 0.2s !important;
}
.stButton > button:hover { border-color:var(--gold) !important; box-shadow:0 0 18px rgba(255,215,0,0.2) !important; }
div[data-testid="stToggle"] > div > div { background:var(--gold) !important; }
hr { border:none !important; height:1px !important;
     background:linear-gradient(90deg,transparent,rgba(255,215,0,0.2),transparent) !important; margin:24px 0 !important; }

/* Part badges */
.part1-badge { background:#50C878; color:#000; border-radius:6px; padding:2px 8px; font-size:0.62rem; font-weight:700; margin-left:6px; }
.part2-badge { background:#00EEFF; color:#000; border-radius:6px; padding:2px 8px; font-size:0.62rem; font-weight:700; margin-left:6px; }

/* Sidebar logo */
.sidebar-logo { text-align:center; padding:24px 0 10px; font-family:'Orbitron',sans-serif; font-size:1.1rem; font-weight:700; letter-spacing:4px; }
.sidebar-logo .sl-a { color:#50C878; text-shadow:0 0 10px rgba(80,200,120,0.5); }
.sidebar-logo .sl-d { color:#00EEFF; text-shadow:0 0 10px rgba(0,238,255,0.5); }
.sidebar-logo .sl-g { color:#FFD700; text-shadow:0 0 10px rgba(255,215,0,0.5); }
.sidebar-section {
    font-family:'Orbitron',sans-serif; font-size:0.62rem;
    color:var(--gold-dim); letter-spacing:4px; text-transform:uppercase;
    padding:14px 0 8px; border-bottom:1px solid rgba(255,215,0,0.1); margin-bottom:12px;
}

/* Genre badges */
.genre-badge { display:inline-block; padding:3px 10px; border-radius:20px; font-family:'Rajdhani',sans-serif; font-size:0.72rem; font-weight:700; letter-spacing:2px; margin-top:4px; }
.genre-drama   { background:rgba(255,105,180,0.15); border:1px solid rgba(255,105,180,0.4); color:#FF69B4; }
.genre-horror  { background:rgba(139,0,0,0.25);    border:1px solid rgba(139,0,0,0.5);    color:#FF6B6B; }
.genre-general { background:rgba(255,215,0,0.12);  border:1px solid rgba(255,215,0,0.35); color:#FFD700; }
</style>
""", unsafe_allow_html=True)


# ══════════════════════════════════════════════════════════════════════════════
#  CONSTANTS & DATA
# ══════════════════════════════════════════════════════════════════════════════

BASE_DIR = r"/path/to/ai_agent"

VIRAL_REDDIT_SYSTEM_PROMPT = (
    "ACT AS A VIRAL REDDIT STORYTELLER. "
    "Write a gripping, first-person, 3-minute story (approx. 400 words) designed for a YouTube Short. "
    "STRICT RULES: "
    "1. The story MUST be high-stakes personal drama (e.g., pro-revenge, inheritance drama, entitled family). "
    "2. Start with a massive 'Hook Sentence' that summarizes the crazy situation. "
    "3. Build tension — the antagonist thinks they've won. "
    "4. Climax: the protagonist reveals a secret weapon (hidden cameras, secret will, recorded calls). "
    "5. Ending: a highly satisfying, decisive victory. "
    "6. Tone: Conversational, dramatic, first-person. "
    "Output a JSON object with exactly two keys: "
    "\"hook_sentence\" (just the first sentence) and \"full_script\" (complete story). "
    "Return ONLY the raw JSON object — no markdown fences, no preamble, no explanation."
)

CATEGORY_MAP = {
    "Karma & Revenge": {
        "subreddits": ["ProRevenge", "MaliciousCompliance", "EntitledParents"],
        "allowed_visuals": ["classic"],
        "allowed_backgrounds": ["minecraft_parkour", "action"],
        "require_summary": True,
        "prompt": "moral_dilemma",
        "genre": "drama",
        "voice": "en-US-ChristopherNeural"
    },
    "Rapid-Fire AskReddit": {
        "subreddits": ["AskReddit", "AskMen", "confessions"],
        "allowed_visuals": ["slideshow"],
        "allowed_backgrounds": ["satisfying", "minecraft_parkour"],
        "require_summary": False,
        "prompt": "askreddit_fast",
        "genre": "general",
        "voice": "en-US-GuyNeural"
    },
    "Dark & Creepy": {
        "subreddits": ["nosleep", "Glitch_in_the_Matrix", "creepyencounters"],
        "allowed_visuals": ["progressive"],
        "allowed_backgrounds": ["horror", "action"],
        "require_summary": True,
        "prompt": "horror",
        "genre": "horror",
        "voice": "en-GB-RyanNeural"
    },
    "Relationship Drama": {
        "subreddits": ["AmItheAsshole", "relationship_advice"],
        "allowed_visuals": ["classic"],
        "allowed_backgrounds": ["minecraft_parkour", "satisfying"],
        "require_summary": True,
        "prompt": "relationship_drama",
        "genre": "drama",
        "voice": "en-US-JennyNeural"
    },
    "System Meltdown": {
        "subreddits": ["talesfromtechsupport", "csMajors", "mildlyinfuriating"],
        "allowed_visuals": ["classic"],
        "allowed_backgrounds": ["satisfying", "action"],
        "require_summary": True,
        "prompt": "system_meltdown",
        "genre": "general",
        "voice": "en-US-ChristopherNeural"
    }
}

SUBTITLE_STYLES = {
    "👑 Gold Bold":     "Alignment=5,BorderStyle=1,Outline=5,Shadow=3,PrimaryColour=&H0000D7FF&,OutlineColour=&H00000000&,FontName=Arial Black,FontSize=110,Bold=1",
    "💎 Cyan Glow":     "Alignment=5,BorderStyle=1,Outline=5,Shadow=3,PrimaryColour=&H00FFE500&,OutlineColour=&H00000000&,FontName=Arial Black,FontSize=110,Bold=1",
    "🤍 White Classic": "Alignment=5,BorderStyle=1,Outline=5,Shadow=3,PrimaryColour=&H00FFFFFF&,OutlineColour=&H00000000&,FontName=Arial Black,FontSize=110,Bold=1",
    "🩸 Red Fire":      "Alignment=5,BorderStyle=1,Outline=5,Shadow=3,PrimaryColour=&H000000FF&,OutlineColour=&H00000000&,FontName=Arial Black,FontSize=110,Bold=1",
}

VOICE_OPTIONS = {
    "🗣️ Christopher (Deep & Dramatic)": "en-US-ChristopherNeural",
    "🗣️ Ryan (British Thriller)": "en-GB-RyanNeural",
    "🗣️ Jenny (Clear Storyteller)": "en-US-JennyNeural",
    "🗣️ Guy (Energetic Male)": "en-US-GuyNeural",
    "🗣️ Aria (Engaging Female)": "en-US-AriaNeural"
}

BG_OPTIONS = ["action", "drama", "general", "horror"]


# ══════════════════════════════════════════════════════════════════════════════
#  SESSION STATE BOOTSTRAP
# ══════════════════════════════════════════════════════════════════════════════

auth_handler.init_auth_state()

# ── Restore per-user preferences once, right after login ──────────────────────
_email_now = st.session_state.get("user_email")
if _email_now and not st.session_state.get("_prefs_restored", False):
    auth_handler.restore_user_preferences(_email_now)
    st.session_state["_prefs_restored"] = True
# ──────────────────────────────────────────────────────────────────────────────

# Auto-inject .env GROQ key
if _env_groq_key and not st.session_state.get("groq_key_valid", False):
    st.session_state.groq_api_key   = _env_groq_key
    st.session_state.groq_key_valid = True

_state_defaults = {
    "current_page":        "🏠 Home",
    "operation_mode":      "Manual Control",
    "agent_running":       False,
    "agent_status":        "ready",
    "log_lines":           [],
    "videos_made":         0,
    "stories_scraped":     0,
    "last_video_path":     None,
    "last_video_title":    None,
    "yt_upload_result":    None,
    "yt_oauth_token":      None,
    "yt_linked":           False,
    "last_error":          None,
    "last_error_traceback":"",
    "pipeline_stages":     {},   # stage_name → {"status": pending/active/done/error, "time": str}
    "upload_percent":      0,
}
for k, v in _state_defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v


# ══════════════════════════════════════════════════════════════════════════════
#  HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def add_log(msg: str, level: str = "info"):
    ts_   = datetime.now().strftime("%H:%M:%S")
    icon  = {"success":"✅","error":"❌","warning":"⚠️","info":"◈"}.get(level,"◈")
    st.session_state["log_lines"].append({"text":f"[{ts_}]  {icon}  {msg}","level":level})
    if len(st.session_state["log_lines"]) > 100:
        st.session_state["log_lines"] = st.session_state["log_lines"][-100:]


def get_recent_videos(n: int = 6) -> list[str]:
    d = os.path.join(BASE_DIR, "final_videos")
    if not os.path.isdir(d):
        return []
    vids = []
    for root, _, files in os.walk(d):
        for f in files:
            if f.endswith(".mp4"):
                full_path = os.path.join(root, f)
                vids.append((os.path.relpath(full_path, d), os.path.getmtime(full_path)))
    
    vids.sort(key=lambda x: x[1], reverse=True)
    return [v[0] for v in vids[:n]]


def count_seen_posts() -> int:
    mem = os.path.join(BASE_DIR, "seen_posts.txt")
    try:
        with open(mem) as f:
            return len({ln.strip() for ln in f if ln.strip()})
    except Exception:
        return 0


def set_stage(name: str, status: str):
    st.session_state["pipeline_stages"][name] = {
        "status": status,
        "time": datetime.now().strftime("%H:%M:%S"),
    }


def show_diagnostic_report(err: Exception, tb_str: str):
    st.markdown("""
    <div class="diag-card">
        <div class="diag-title">🔬 SYSTEM DIAGNOSTIC REPORT</div>
    </div>
    """, unsafe_allow_html=True)

    col1, col2 = st.columns([3, 1])
    with col1:
        st.markdown(f"**Error type:** `{type(err).__name__}`")
        st.markdown(f"**Message:** {str(err)[:300]}")
    with col2:
        import uuid
        if st.button("📋 Copy Error", key=f"copy_err_btn_{uuid.uuid4().hex}"):
            import streamlit.components.v1 as components
            safe = tb_str.replace("`", "'").replace('"', "'")
            components.html(
                f"""<script>navigator.clipboard.writeText(`{safe}`)
                    .then(()=>alert('Error copied to clipboard!'))
                    .catch(()=>alert('Copy failed — check browser permissions.'));
                </script>""",
                height=0,
            )

    with st.expander("📂 Full Traceback"):
        st.code(tb_str, language="python")

    st.markdown("""
    **Common Fixes:**
    - `redirect_uri_mismatch` → Update `REDIRECT_URI` in `.env` to match your Streamlit port
    - `out of memory` → Reduce background video resolution or free RAM
    - `API limit` → Your Groq key has hit its rate limit; wait 60 seconds
    - `No space left on device` → Clear `processed_audio/` or `all_audio/` directories
    """)


# ══════════════════════════════════════════════════════════════════════════════
#  DETACHED RENDER LAUNCHER (v8.4 WITH CRASH CATCHER, BRANDING, RESTORED BG)
# ══════════════════════════════════════════════════════════════════════════════

def launch_detached_render(
    subreddit: str,
    tts_voice: str,
    prompt_style: str,
    subtitle_style_str: str,
    censor_on: bool,
    genre: str,
    groq_key: str,
    channel_name: str,
    pfp_path: str,
    bg_category: str,
    visual_style: str,
    target_channel: str = ""
) -> subprocess.Popen:
    runner_path = os.path.join(BASE_DIR, "_adg_runner.py")
    runner_code = f"""
import os, sys, traceback, asyncio
sys.path.insert(0, r"{BASE_DIR}")
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
os.environ["GROQ_API_KEY"]   = r"{groq_key}"
os.environ["ADG_SUBREDDIT"]  = r\"{subreddit}\"
os.environ["ADG_VOICE"]      = r\"{tts_voice}\"
os.environ["ADG_PROMPT"]     = r\"{prompt_style}\"
os.environ["ADG_GENRE"]      = r\"{genre}\"
os.environ["ADG_CENSOR"]     = r\"{'1' if censor_on else '0'}\"
os.environ["ADG_CHANNEL"]    = r\"{channel_name}\"
os.environ["ADG_PFP"]        = r\"{pfp_path}\"
os.environ["ADG_BG_CAT"]     = r\"{bg_category}\"
os.environ["ADG_VISUAL_STYLE"] = r\"{visual_style}\"

try:
    from loguru import logger
    from main import SUBREDDIT_RULES
    
    _sub = os.environ.get("ADG_SUBREDDIT", "").strip().lower()
    _vis = os.environ.get("ADG_VISUAL_STYLE", "").strip().lower()
    _bg  = os.environ.get("ADG_BG_CAT", "").strip().lower()
    
    if not _sub:
        logger.critical(f"STRICT PROTOCOL VIOLATION: Missing subreddit")
        raise SystemExit(1)
        
    rules = SUBREDDIT_RULES.get(_sub, {{
        "category": "Custom",
        "allowed_visuals": {{"classic", "slideshow"}},
        "allowed_backgrounds": {{"minecraft_parkour", "subway_surfer", "slime", "action", "drama", "general", "satisfying", "horror"}},
        "require_summary": True
    }})
    
    if _vis not in rules["allowed_visuals"]:
        logger.critical(
            f"STRICT PROTOCOL VIOLATION\\n"
            f"Category: {{rules['category']}}\\n"
            f"Subreddit: {{_sub}}\\n"
            f"Allowed values: {{list(rules['allowed_visuals'])}}\\n"
            f"Expected value (Visual Style): one of {{list(rules['allowed_visuals'])}}\\n"
            f"Actual value: '{{_vis}}'"
        )
        raise SystemExit(1)
        
    if _bg not in rules["allowed_backgrounds"]:
        logger.critical(
            f"STRICT PROTOCOL VIOLATION\\n"
            f"Category: {{rules['category']}}\\n"
            f"Subreddit: {{_sub}}\\n"
            f"Allowed values: {{list(rules['allowed_backgrounds'])}}\\n"
            f"Expected value (Background): one of {{list(rules['allowed_backgrounds'])}}\\n"
            f"Actual value: '{{_bg}}'"
        )
        raise SystemExit(1)
        
    if not rules["require_summary"] or _vis == "slideshow":
        os.environ["ADG_BYPASS_GROQ"] = "1"
    else:
        os.environ.pop("ADG_BYPASS_GROQ", None)

    import scraper, summarizer_groq, voice_engine, subtitle_manager, video_manager
    from censor_engine import censor_text, get_beep_timestamps
    from datetime import datetime
    import re, shutil, json as _json

    BASE_DIR     = r\"{BASE_DIR}\"
    tc = r\"{target_channel}\"
    memory_file  = os.path.join(BASE_DIR, f"seen_posts_{{tc}}.txt" if tc else "seen_posts.txt")
    AUDIO_DIR    = os.path.join(BASE_DIR, "all_audio", tc) if tc else os.path.join(BASE_DIR, "all_audio")
    os.makedirs(AUDIO_DIR,   exist_ok=True)
    FINAL_DIR    = os.path.join(BASE_DIR, "final_videos", tc) if tc else os.path.join(BASE_DIR, "final_videos")
    os.makedirs(FINAL_DIR,   exist_ok=True)
    SCRIPTS_DIR  = os.path.join(BASE_DIR, "all_scripts", tc) if tc else os.path.join(BASE_DIR, "all_scripts")
    os.makedirs(SCRIPTS_DIR, exist_ok=True)
    PROC_AUDIO   = os.path.join(BASE_DIR, "processed_audio", tc) if tc else os.path.join(BASE_DIR, "processed_audio")
    os.makedirs(PROC_AUDIO, exist_ok=True)

    SYSTEM_PROMPT = r\"\"\"{VIRAL_REDDIT_SYSTEM_PROMPT}\"\"\"

    print("\\n[ADG] Detached Render — Agent starting...")
    story = scraper.get_new_story(subreddit=r\"{subreddit}\", memory_file=memory_file)
    if not story or not story.get("selftext") or len(story["selftext"]) <= 100:
        print("[ADG] No new stories found. Exiting.")
        raise SystemExit(0)

    print(f"[ADG] Story: {{story['title'][:60]}}")
    if os.environ.get("ADG_BYPASS_GROQ") == "1":
        print("[ADG] Bypass Groq requested by Kill-Switch. Using raw selftext.")
        hook_sentence = story["title"]
        script = story["selftext"]
    else:
        raw_json = summarizer_groq.summarize_with_groq(
            story["selftext"], prompt_style=r\"{prompt_style}\",
            api_key=r\"{groq_key}\", system_prompt=SYSTEM_PROMPT
        )
        try:
            parsed = _json.loads(raw_json)
            hook_sentence = parsed.get("hook_sentence", "").strip()
            script = parsed.get("full_script", "").strip()
        except Exception:
            hook_sentence = ""
            script = raw_json or ""

    if not script:
        print("[ADG] Summarizer failed."); raise SystemExit(1)

    censor = r\"{'1' if censor_on else '0'}\" == "1"
    if censor:
        script, found = censor_text(script)
        if found: print(f"[ADG] Censored: {{found}}")

    date_str   = datetime.now().strftime("%Y-%m-%d_%H-%M")
    safe_title = re.sub(r"[^\\w\\s]", "", story["title"])
    safe_title = re.sub(r"\\s+", "_", safe_title).strip("_")[:40]
    base_name  = f"{{date_str}}_{{safe_title}}"
    audio_path  = os.path.join(AUDIO_DIR,   f"{{base_name}}.mp3")
    video_path  = os.path.join(FINAL_DIR,   f"{{base_name}}.mp4")
    script_path = os.path.join(SCRIPTS_DIR, f"{{base_name}}.txt")
    title_file  = os.path.join(FINAL_DIR,   f"{{base_name}}.title.txt")

    with open(script_path, "w", encoding="utf-8") as f: f.write(script)
    with open(title_file,  "w", encoding="utf-8") as f: f.write(hook_sentence or story["title"])

    print("[ADG] Generating TTS...")
    voice_engine.text_to_speech(script, audio_path, voice=r\"{tts_voice}\")
    print("[ADG] Transcribing...")
    segments = subtitle_manager.transcribe(audio_path)
    from censor_engine import get_beep_timestamps as _gbt
    beep_ts = _gbt(segments or []) if censor else []

    # --- BG VIDEO PICKER INTEGRATION (Fixed to assets/bg) ---
    bg_folder = os.path.join(BASE_DIR, "assets", "bg", r\"{bg_category}\")
    import random
    if not os.path.exists(bg_folder):
        print(f"[ADG] ❌ ERROR: Background folder does not exist: {{bg_folder}}")
        raise SystemExit(1)
        
    valid_bgs = [f for f in os.listdir(bg_folder) if f.endswith((".mp4", ".webm", ".mov"))]
    if not valid_bgs:
        print(f"[ADG] ❌ ERROR: No videos found in {{bg_folder}}")
        raise SystemExit(1)
    
    chosen_bg = os.path.join(bg_folder, random.choice(valid_bgs))
    # --------------------------------------------------------

    print(f"[ADG] Rendering video using background: {{os.path.basename(chosen_bg)}}...")
    adg_visual_style = os.environ.get("ADG_VISUAL_STYLE", "classic")
    video_manager.create_video(
        audio_path, chosen_bg, video_path, segments,
        subtitle_style=r\"\"\"{subtitle_style_str}\"\"\",
        beep_timestamps=beep_ts, genre=r\"{genre}\",
        base_dir=BASE_DIR, base_name=base_name, final_dir=FINAL_DIR,
        hook_sentence=hook_sentence,
        visual_style=adg_visual_style,
        screenshot_path=story.get("screenshot_path", ""),
        slideshow_assets=story.get("assets", []),
    )
    shutil.move(audio_path, os.path.join(PROC_AUDIO, os.path.basename(audio_path)))
    with open(memory_file, "a", encoding="utf-8") as mf: mf.write(f"{{story['id']}}\\n")

    # ──────────────────────────────────────────────────────────────────────────────
    #  METADATA HANDOFF → uploader_pipe  (HARDWIRED)
    # ──────────────────────────────────────────────────────────────────────────────
    if not os.path.exists(video_path):
        print(f"[ADG][UPLOAD] ❌ ABORT: video file missing after render: {{video_path}}")
        raise SystemExit(2)

    _reddit_title = story["title"].strip()
    _YT_MAX       = 95
    if len(_reddit_title) > _YT_MAX:
        _truncated = _reddit_title[:_YT_MAX].rsplit(" ", 1)[0]
        yt_title   = _truncated.rstrip(".,;:!?-") + "..."
    else:
        yt_title = _reddit_title

    try:
        import seo_manager
        meta = seo_manager.generate_metadata(script, bg_category=_bg)
        _hashtags = " ".join(meta["hashtags"])
    except Exception as e:
        print(f"[ADG][SEO] Fallback due to error: {e}")
        _hashtags   = "#redditstories #storytime #reddit #aita #viral #fyp #shorts #tiktok #youtube #foryou #foryoupage #story #drama #trueoffmychest #redditdrama"
    _hook_line  = hook_sentence if hook_sentence else ""
    yt_desc_parts = [_reddit_title]
    if _hook_line:
        yt_desc_parts.append(_hook_line)
    yt_desc_parts.append(_hashtags)
    yt_description = "\\n\\n".join(yt_desc_parts)

    print(f"[ADG][UPLOAD] 🎯 Handing off to uploader_pipe...")
    print(f"[ADG][UPLOAD]    title : {{yt_title!r}}")
    print(f"[ADG][UPLOAD]    file  : {{os.path.basename(video_path)}}")

    try:
        sys.path.insert(0, r\"{BASE_DIR}\")
        from uploader_pipe import upload_video

        results = upload_video(
            video_path = video_path,
            caption    = yt_description,
            title      = yt_title,
            platforms  = ["youtube"],
            channel_id = os.environ.get("ADG_CHANNEL", "")
        )

        if results.get("youtube"):
            print(f"[ADG][UPLOAD] ✅ YouTube upload SUCCESS → {{os.path.basename(video_path)}}")
        else:
            print(f"[ADG][UPLOAD] ❌ YouTube upload FAILED — check uploader_pipe logs.")

    except Exception as _upload_exc:
        import traceback as _tb
        print(f"[ADG][UPLOAD] ❌ EXCEPTION during upload handoff: {{_upload_exc}}")
        print(_tb.format_exc())

    print(f"[ADG] DONE — {{os.path.basename(video_path)}}")

except Exception as _crash_exc:
    print("\\n" + "!"*50)
    print("🚨 FATAL CRASH DETECTED IN RENDER PROCESS 🚨")
    print("!"*50)
    traceback.print_exc()
    print("\\n[ADG] The terminal is staying open so you can read the error above.")
    input("Press ENTER to close this window...")
    raise SystemExit(1)
"""
    os.makedirs(os.path.dirname(runner_path), exist_ok=True)
    with open(runner_path, "w", encoding="utf-8") as f:
        f.write(runner_code)

    return subprocess.Popen(
        [sys.executable, runner_path],
        cwd=BASE_DIR,
        creationflags=subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0,
    )

# ══════════════════════════════════════════════════════════════════════════════
#  GOOGLE OAUTH — handle callback code exchange
# ══════════════════════════════════════════════════════════════════════════════

def _handle_google_callback():
    """
    Exchange Google OAuth code for user identity.
    Does NOT trigger a full session wipe — only sets auth keys and advances
    to the API-key slide.  Preference restore happens automatically below.
    """
    if auth_handler.handle_google_callback():
        # Stay on Home; the auth gate will now show slide 1 (API key).
        st.session_state.setdefault("current_page", "🏠 Home")
        st.rerun()

_handle_google_callback()


# ══════════════════════════════════════════════════════════════════════════════
#  AUTHENTICATION GATE (Golden Ticket)
# ══════════════════════════════════════════════════════════════════════════════




# ══════════════════════════════════════════════════════════════════════════════
#  MAIN NAVIGATION SIDEBAR
# ══════════════════════════════════════════════════════════════════════════════

with st.sidebar:
    st.markdown("""
    <div class="sidebar-logo">
        <span class="sl-a">A</span><span class="sl-d">D</span><span class="sl-g">G</span>
        &nbsp;PRODUCTION
    </div>
    <div style="text-align:center;font-family:'Share Tech Mono',monospace;font-size:0.62rem;
                color:var(--text-dim);letter-spacing:3px;margin-bottom:20px;">
        ADG PRODUCTION v8.4
    </div>
    """, unsafe_allow_html=True)

    uname  = st.session_state.get("user_name") or "Commander"
    uemail = st.session_state.get("user_email") or "local_user@oracle.com"
    uavatar = st.session_state.get("user_avatar") or "https://api.dicebear.com/7.x/bottts/svg?seed=ADG"
    upic    = st.session_state.get("user_picture", "")
    avatar  = f'<img src="{upic}" style="width:32px;height:32px;border-radius:50%;border:1px solid rgba(255,215,0,0.3);">' if upic else '<div style="font-size:1.5rem;">👑</div>'

    st.markdown(f"""
    <div style="display:flex;align-items:center;gap:10px;
                background:rgba(22,27,34,0.85);border:1px solid rgba(255,215,0,0.2);
                border-radius:12px;padding:10px 14px;margin-bottom:16px;">
        {avatar}
        <div>
            <div style="font-family:'Orbitron',sans-serif;font-size:0.65rem;color:var(--gold);letter-spacing:1px;">{uname[:20]}</div>
            <div style="font-family:'Rajdhani',sans-serif;font-size:0.72rem;color:var(--text-dim);">{uemail[:28]}</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    def check_subreddit_exists(sub_name: str) -> bool:
        import requests
        try:
            res = requests.get(
                f"https://www.reddit.com/r/{sub_name}/about.json", 
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
                timeout=5
            )
            if res.status_code == 404:
                return False
            return True
        except Exception:
            return True

    try:
        import channel_manager
        channels_data = channel_manager.load_channels()
    except Exception:
        channels_data = {}

    st.markdown('<div class="sidebar-section">◈ NAVIGATION</div>', unsafe_allow_html=True)

    PAGES = [
        ("🏠 Global Dashboard",    "Manual mode launch"),
        ("📡 Mission Control",    "Live pipeline & upload terminal"),
        ("📺 Channel Manager",    "Manage channel genres and threads"),
        ("🎬 Ready Videos",       "Browse & upload final videos"),
    ]

    for page_name, page_desc in PAGES:
        is_active = st.session_state["current_page"] == page_name
        if is_active:
            st.markdown(f'<div class="nav-item active">', unsafe_allow_html=True)
        else:
            st.markdown(f'<div class="nav-item">', unsafe_allow_html=True)
        if st.button(f"  {page_name}", key=f"nav_{page_name}", use_container_width=True):
            st.session_state["current_page"] = page_name
            st.rerun()
        st.markdown('</div>', unsafe_allow_html=True)

    if channels_data:
        st.markdown('<div class="sidebar-section" style="margin-top:16px;">📺 MY CHANNELS</div>', unsafe_allow_html=True)
        for c_name in channels_data.keys():
            page_label = f"🎥 {c_name}"
            is_active = st.session_state["current_page"] == page_label
            if is_active:
                st.markdown(f'<div class="nav-item active">', unsafe_allow_html=True)
            else:
                st.markdown(f'<div class="nav-item">', unsafe_allow_html=True)
            if st.button(f"  {page_label}", key=f"nav_{page_label}", use_container_width=True):
                st.session_state["current_page"] = page_label
                st.rerun()
            st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('<div class="crown-divider" style="margin:16px 0;"></div>', unsafe_allow_html=True)

    status   = st.session_state["agent_status"]
    badge_cls = {"ready":"badge-ready","running":"badge-running","error":"badge-error"}.get(status,"badge-ready")
    dot_cls   = {"ready":"green","running":"gold","error":"red"}.get(status,"green")
    st.markdown(f"""
    <div style="text-align:center;margin:8px 0;">
        <span class="status-badge {badge_cls}">
            <span class="pulse-dot {dot_cls}"></span>
            {status.upper()}
        </span>
    </div>
    """, unsafe_allow_html=True)

    vids_made = st.session_state["videos_made"]
    seen_ct   = count_seen_posts()
    st.markdown(f"""
    <div class="stat-row" style="margin-top:12px;">
        <div class="stat-card">
            <div class="stat-number">{vids_made}</div>
            <div class="stat-label">Videos</div>
        </div>
        <div class="stat-card">
            <div class="stat-number">{seen_ct}</div>
            <div class="stat-label">Stories</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown('<div class="crown-divider" style="margin:8px 0;"></div>', unsafe_allow_html=True)

    groq_status = "✅ KEY VALID" if st.session_state.get("groq_key_valid") else "❌ NO KEY"
    groq_color  = "#00FF41" if st.session_state.get("groq_key_valid") else "#FF4444"
    st.markdown(f"""
    <div style="font-family:'Share Tech Mono',monospace;font-size:0.65rem;
                color:{groq_color};letter-spacing:2px;text-align:center;margin:8px 0;">
        {groq_status}
    </div>
    """, unsafe_allow_html=True)

    if st.button("🚪 Sign Out", use_container_width=True):
        auth_handler.sign_out()   # saves prefs to disk, then clears auth keys
        st.rerun()


# ══════════════════════════════════════════════════════════════════════════════
#  PAGE ROUTER — global error wrapper
# ══════════════════════════════════════════════════════════════════════════════

try:
    current_page = st.session_state["current_page"]

    # ──────────────────────────────────────────────────────────────────────────
    #  PAGE 1: ⚙️ STUDIO SETTINGS
    # ──────────────────────────────────────────────────────────────────────────
    if current_page == "🏠 Global Dashboard" or current_page.startswith("🎥 "):
        is_channel_mode = current_page.startswith("🎥 ")
        channel_name = current_page.replace("🎥 ", "") if is_channel_mode else None
        page_title = f"🎥 {channel_name.upper()}" if is_channel_mode else "🏠 GLOBAL DASHBOARD"

        st.markdown(f"""
        <div style="font-family:'Orbitron',sans-serif;font-size:1.6rem;font-weight:900;
                    color:var(--gold);text-shadow:0 0 20px var(--gold-glow);letter-spacing:4px;
                    margin-bottom:4px;">
            {page_title}
        </div>
        <div style="font-family:'Rajdhani',sans-serif;font-size:0.9rem;color:var(--text-dim);
                    letter-spacing:2px;margin-bottom:28px;">
            Configure your content engine before launch.
        </div>
        """, unsafe_allow_html=True)

        if st.session_state.get("last_error"):
            show_diagnostic_report(
                st.session_state["last_error"],
                st.session_state["last_error_traceback"],
            )
            if st.button("🗑️  Dismiss Error"):
                st.session_state["last_error"] = None
                st.session_state["last_error_traceback"] = ""
                st.rerun()

        col_left, col_right = st.columns([1.2, 1], gap="large")

        with col_left:
            # ── Content Configuration ────────────────────────────────────────
            st.markdown('<div class="glass-card">', unsafe_allow_html=True)
            st.markdown('<div class="glass-card-title">◈ CONTENT CONFIGURATION</div>', unsafe_allow_html=True)

            try:
                import channel_manager
                channels = channel_manager.load_channels()
            except Exception:
                channels = {}

            selected_channel = None
            if is_channel_mode and channels and channel_name in channels:
                selected_channel = channel_name
                st.markdown(f'<div style="font-size:0.8rem;color:var(--text-dim);margin-bottom:8px;">Running specific to: {channel_name}</div>', unsafe_allow_html=True)
                c_data = channels[selected_channel]
                
                c_genre = c_data.get("genre")
                # Find matching category key (c_genre stores the exact key string)
                selected_cat_key = c_genre if c_genre in CATEGORY_MAP else list(CATEGORY_MAP.keys())[0]
                cat_data = CATEGORY_MAP[selected_cat_key]
                
                subs = c_data.get("locked_threads", [])
                if not subs: subs = cat_data["subreddits"].copy()
                
                selected_sub = st.selectbox("📰 Source Thread", [f"r/{s}" for s in subs], key="sel_sub")
                selected_sub_clean = selected_sub.replace("r/", "")
                
                # --- Quick Add Custom Subreddit ---
                with st.expander("➕ Add Custom Subreddit to Channel"):
                    col_cs1, col_cs2 = st.columns([3, 1])
                    with col_cs1:
                        new_quick_sub = st.text_input("Subreddit name", label_visibility="collapsed", placeholder="e.g. pettyrevenge", key=f"quick_sub_{selected_channel}")
                    with col_cs2:
                        if st.button("Add", key=f"quick_sub_btn_{selected_channel}", use_container_width=True):
                            if new_quick_sub and new_quick_sub not in subs:
                                with st.spinner("Validating..."):
                                    if check_subreddit_exists(new_quick_sub):
                                        subs.append(new_quick_sub)
                                        # Update channel's locked_threads
                                        channel_manager.add_or_update_channel(
                                            selected_channel,
                                            c_data.get("genre"),
                                            subs,
                                            c_data.get("visual_style", "classic"),
                                            c_data.get("subreddits", [])
                                        )
                                        st.success(f"Added r/{new_quick_sub}")
                                        time.sleep(0.5)
                                        st.rerun()
                                    else:
                                        st.error(f"r/{new_quick_sub} not found!")
                # -----------------------------------
                
                # --- VISUAL STYLE ---
                visual_style_options = {
                    "classic": "🎬 Classic (Animated Title Card)",
                    "progressive": "🧵 Progressive (Unlocking Thread)",
                    "slideshow": "🖼️ Slideshow (Pop-up Comments)"
                }
                allowed_vis = cat_data["allowed_visuals"]
                valid_vis_options = {k: v for k, v in visual_style_options.items() if k in allowed_vis}
                display_to_val = {v: k for k, v in valid_vis_options.items()}
                
                # Pre-select based on channel configuration if possible
                channel_pref = c_data.get("visual_style", "classic")
                if channel_pref not in display_to_val.values():
                    channel_pref = list(display_to_val.values())[0] if display_to_val else "classic"
                
                idx = 0
                for i, val in enumerate(display_to_val.values()):
                    if val == channel_pref:
                        idx = i
                        break
                        
                selected_visual_style_label = st.selectbox("📺 Video Layout", list(display_to_val.keys()), index=idx, key="sel_visual_style")
                selected_visual_style = display_to_val[selected_visual_style_label]
                selected_style_key = st.selectbox("🎨 Subtitle Style", list(SUBTITLE_STYLES.keys()), key="sel_style")
                sub_style_str      = SUBTITLE_STYLES[selected_style_key]

            else:
                cat_keys = list(CATEGORY_MAP.keys())
                selected_cat_key = st.selectbox("📂 Category", cat_keys, key="sel_cat")
                cat_data = CATEGORY_MAP[selected_cat_key]

                subs = cat_data["subreddits"]
                selected_sub = st.selectbox("📰 Subreddit", [f"r/{s}" for s in subs], key="sel_sub")
                selected_sub_clean = selected_sub.replace("r/", "")

                selected_style_key = st.selectbox("🎨 Subtitle Style", list(SUBTITLE_STYLES.keys()), key="sel_style")
                sub_style_str      = SUBTITLE_STYLES[selected_style_key]

                # --- VISUAL STYLE ---
                visual_style_options = {
                    "classic": "🎬 Classic (Animated Title Card)",
                    "progressive": "🧵 Progressive (Unlocking Thread)",
                    "slideshow": "🖼️ Slideshow (Pop-up Comments)"
                }
                allowed_vis = cat_data["allowed_visuals"]
                valid_vis_options = {k: v for k, v in visual_style_options.items() if k in allowed_vis}
                display_to_val = {v: k for k, v in valid_vis_options.items()}
                
                selected_visual_style_label = st.selectbox("📺 Video Layout", list(display_to_val.keys()), key="sel_visual_style")
                selected_visual_style = display_to_val[selected_visual_style_label]

            # --- COMMON SETTINGS ---
            default_voice_val = cat_data.get("voice", "en-US-ChristopherNeural")
            default_voice_idx = 0
            for i, (label, val) in enumerate(VOICE_OPTIONS.items()):
                if val == default_voice_val:
                    default_voice_idx = i
                    break
            
            selected_voice_label = st.selectbox("🎙️ Narrator Voice", list(VOICE_OPTIONS.keys()), index=default_voice_idx, key="sel_voice")
            selected_voice       = VOICE_OPTIONS[selected_voice_label]

            genre_label = cat_data.get("genre", "general")
            allowed_bgs = cat_data["allowed_backgrounds"]
            selected_bg = st.selectbox(f"🎥 Background Video Folder", allowed_bgs, key="sel_bg")
            # --------------------------------------------------------

            col_censor, col_safety = st.columns(2)
            with col_censor:
                censor_on = st.toggle("🔇 Censor Engine", value=True, key="censor_toggle")
            with col_safety:
                st.markdown(
                    f'<div style="margin-top:8px;font-family:\'Share Tech Mono\',monospace;font-size:0.7rem;'
                    f'color:{"#00FF41" if censor_on else "var(--text-dim)"};letter-spacing:2px;">'
                    f'{"SAFETY ON" if censor_on else "SAFETY OFF"}</div>',
                    unsafe_allow_html=True,
                )

            st.markdown(
                f'<span class="genre-badge genre-{genre_label}">{genre_label.upper()}</span>',
                unsafe_allow_html=True,
            )
            st.markdown('</div>', unsafe_allow_html=True)

            # ── Auto-save preferences to disk on every render ──────────────────
            auth_handler.save_user_preferences("local_user@oracle.com")
            # ────────────────────────────────────────────────────────────────────

            # ── Operation Mode ───────────────────────────────────────────────
            st.markdown('<div class="glass-card">', unsafe_allow_html=True)
            st.markdown('<div class="glass-card-title">◈ OPERATION MODE</div>', unsafe_allow_html=True)

            op_mode = st.radio(
                "Mode",
                ["Manual Control", "Autopilot"],
                index=0 if st.session_state["operation_mode"] == "Manual Control" else 1,
                horizontal=True,
                key="op_mode_radio",
                label_visibility="collapsed",
            )
            st.session_state["operation_mode"] = op_mode

            mode_cls  = "mode-manual" if op_mode == "Manual Control" else "mode-autopilot"
            mode_icon = "🕹️" if op_mode == "Manual Control" else "🤖"
            st.markdown(
                f'<div class="mode-badge {mode_cls}">{mode_icon} {op_mode.upper()}</div>',
                unsafe_allow_html=True,
            )

            if op_mode == "Autopilot":
                st.info("🤖 **Autopilot** — The agent will generate AND upload to YouTube automatically after rendering.")
            else:
                st.info("🕹️ **Manual Control** — Render the video, preview it, then manually push to YouTube.")

            st.markdown('</div>', unsafe_allow_html=True)

            # ── Launch Button ────────────────────────────────────────────────
            agent_running = st.session_state["agent_running"]
            btn_label = "⏳ AGENT RUNNING..." if agent_running else "🚀 LAUNCH AGENT"

            if st.button(btn_label, use_container_width=True, disabled=agent_running):
                groq_key = st.session_state.get("groq_api_key", "")
                _required = ["sel_cat", "sel_sg", "sel_sub", "sel_style", "sel_voice", "sel_bg"]
                _setup_ok, _missing = auth_handler.validate_user_setup(_required)

                if not groq_key:
                    st.error("❌ No Groq API key. Please re-authenticate.")
                elif not _setup_ok:
                    st.error(
                        "❌ Please complete your setup before launching. "
                        f"Missing: {', '.join(_missing)}"
                    )
                else:
                    st.session_state["agent_running"]    = True
                    st.session_state["agent_status"]     = "running"
                    st.session_state["log_lines"]        = []
                    st.session_state["pipeline_stages"]  = {}
                    st.session_state["last_video_path"]  = None
                    st.session_state["yt_upload_result"] = None
                    st.session_state["last_error"]       = None
                    
                    BRANDING_FILE = os.path.join(BASE_DIR, "branding_config.json")
                    PFP_PATH = os.path.join(BASE_DIR, "channel_pfp.png")
                    c_name = "RedditLab™"
                    if os.path.exists(BRANDING_FILE):
                        import json
                        try:
                            with open(BRANDING_FILE, "r") as f:
                                c_name = json.load(f).get("channel_name", "RedditLab™")
                        except: pass

                    add_log(f"Agent launched → r/{selected_sub_clean} | {cat_data['prompt']} | {genre_label}", "info")

                    try:
                        proc = launch_detached_render(
                            subreddit=selected_sub_clean,
                            tts_voice=selected_voice,
                            prompt_style=cat_data["prompt"],
                            subtitle_style_str=sub_style_str,
                            censor_on=censor_on,
                            genre=genre_label,
                            groq_key=groq_key,
                            channel_name=c_name,
                            pfp_path=PFP_PATH,
                            bg_category=selected_bg,
                            visual_style=selected_visual_style,
                            target_channel=selected_channel
                        )
                        st.session_state["_render_proc"] = proc
                        add_log("Detached render process launched.", "success")
                        st.session_state["current_page"] = "📡 Mission Control"
                        st.rerun()
                    except Exception as e:
                        tb = traceback.format_exc()
                        st.session_state["last_error"]           = e
                        st.session_state["last_error_traceback"] = tb
                        st.session_state["agent_running"]        = False
                        st.session_state["agent_status"]         = "error"
                        add_log(f"Launch failed: {e}", "error")
                        st.rerun()

        with col_right:
            # ── Branding & Identity ──────────────────────────────────────────
            st.markdown('<div class="glass-card">', unsafe_allow_html=True)
            st.markdown('<div class="glass-card-title">◈ BRANDING & IDENTITY</div>', unsafe_allow_html=True)

            BRANDING_FILE = os.path.join(BASE_DIR, "branding_config.json")
            PFP_PATH = os.path.join(BASE_DIR, "channel_pfp.png")

            b_name = "RedditLab™"
            if os.path.exists(BRANDING_FILE):
                try:
                    import json
                    with open(BRANDING_FILE, "r") as f:
                        b_data = json.load(f)
                        b_name = b_data.get("channel_name", "RedditLab™")
                except: pass

            channel_name = st.text_input("Channel Name", value=b_name, help="Will appear on your Reddit card")
            
            if os.path.exists(PFP_PATH):
                st.markdown(f"**Current Logo:**")
                st.image(PFP_PATH, width=60)
            
            uploaded_logo = st.file_uploader("Upload Channel Logo (PNG/JPG)", type=["png", "jpg", "jpeg"])

            if st.button("💾 Save Branding", use_container_width=True):
                import json
                with open(BRANDING_FILE, "w") as f:
                    json.dump({"channel_name": channel_name}, f)
                
                if uploaded_logo is not None:
                    with open(PFP_PATH, "wb") as f:
                        f.write(uploaded_logo.getbuffer())
                st.success("✅ Branding saved! The app will remember this forever.")
            
            st.markdown('</div>', unsafe_allow_html=True)

            # ── Recent Videos preview ────────────────────────────────────────
            st.markdown('<div class="glass-card">', unsafe_allow_html=True)
            st.markdown('<div class="glass-card-title">◈ QUICK VAULT PREVIEW</div>', unsafe_allow_html=True)

            recent = get_recent_videos(2)
            if recent:
                for vid in recent:
                    vp      = os.path.join(BASE_DIR, "final_videos", vid)
                    mtime   = os.path.getmtime(vp)
                    ds      = datetime.fromtimestamp(mtime).strftime("%b %d · %H:%M")
                    trunc   = vid[:36] + "…" if len(vid) > 36 else vid
                    badge   = '<span class="part1-badge">P1</span>' if "_P1" in vid else ('<span class="part2-badge">P2</span>' if "_P2" in vid else "")
                    st.markdown(f"""
                    <div style="font-family:'Share Tech Mono',monospace;font-size:0.65rem;
                                color:var(--text-dim);margin-bottom:4px;">
                        🎬 {trunc}{badge} <span style="color:var(--gold-dim);">{ds}</span>
                    </div>
                    """, unsafe_allow_html=True)
            else:
                st.markdown('<div style="color:var(--text-dim);font-size:0.85rem;">No videos yet.</div>', unsafe_allow_html=True)

            st.markdown('</div>', unsafe_allow_html=True)

    # ──────────────────────────────────────────────────────────────────────────
    #  PAGE 2: 📡 MISSION CONTROL
    # ──────────────────────────────────────────────────────────────────────────
    elif current_page == "📡 Mission Control":
        st.markdown("""
        <div style="font-family:'Orbitron',sans-serif;font-size:1.6rem;font-weight:900;
                    color:var(--gold);text-shadow:0 0 20px var(--gold-glow);letter-spacing:4px;
                    margin-bottom:4px;">
            📡 MISSION CONTROL
        </div>
        <div style="font-family:'Rajdhani',sans-serif;font-size:0.9rem;color:var(--text-dim);
                    letter-spacing:2px;margin-bottom:28px;">
            Live pipeline status and upload terminal.
        </div>
        """, unsafe_allow_html=True)

        if st.session_state.get("last_error"):
            show_diagnostic_report(
                st.session_state["last_error"],
                st.session_state["last_error_traceback"],
            )
            if st.button("🗑️  Dismiss Error", key="dismiss_err_mc"):
                st.session_state["last_error"] = None
                st.session_state["last_error_traceback"] = ""
                st.rerun()
            st.divider()

        col_status, col_terminal = st.columns([1, 1.2], gap="large")

        with col_status:
            st.markdown('<div class="glass-card">', unsafe_allow_html=True)
            st.markdown('<div class="glass-card-title">◈ PIPELINE CHECKLIST</div>', unsafe_allow_html=True)

            PIPELINE_STAGES = [
                ("scrape",   "📰", "Story Scraping"),
                ("script",   "📝", "Script Generation (Groq)"),
                ("tts",      "🎙️", "Audio Synthesis (Edge TTS)"),
                ("subs",     "💬", "Subtitle Transcription (Whisper)"),
                ("compose",  "🎬", "Video Compositing (FFmpeg)"),
                ("upload",   "☁️", "YouTube Streaming"),
            ]

            pipeline = st.session_state["pipeline_stages"]
            agent_running = st.session_state["agent_running"]

            for stage_key, stage_icon, stage_label in PIPELINE_STAGES:
                stage_data = pipeline.get(stage_key, {})
                status_val = stage_data.get("status", "pending")
                stage_time = stage_data.get("time", "")

                if status_val == "active":
                    css, check = "checklist-item active", "⟳"
                elif status_val == "done":
                    css, check = "checklist-item done", "✅"
                elif status_val == "error":
                    css, check = "checklist-item error", "❌"
                else:
                    css, check = "checklist-item", "○"

                st.markdown(f"""
                <div class="{css}">
                    <span class="checklist-icon">{check}</span>
                    <span class="checklist-label">{stage_icon} {stage_label}</span>
                    <span class="checklist-time">{stage_time}</span>
                </div>
                """, unsafe_allow_html=True)

            proc = st.session_state.get("_render_proc")
            if proc and agent_running:
                poll = proc.poll()
                if poll is not None:
                    st.session_state["agent_running"] = False
                    st.session_state["agent_status"]  = "ready"
                    recents = get_recent_videos(1)
                    if recents:
                        vp = os.path.join(BASE_DIR, "final_videos", recents[0])
                        title_file = vp.replace(".mp4", ".title.txt")
                        if os.path.exists(title_file):
                            with open(title_file) as tf:
                                st.session_state["last_video_title"] = tf.read().strip()
                        else:
                            st.session_state["last_video_title"] = Path(recents[0]).stem.replace("_", " ")
                        st.session_state["last_video_path"]   = vp
                        st.session_state["videos_made"]      += 1
                        add_log(f"✅ Video rendered: {recents[0]}", "success")

                    if poll != 0:
                        add_log(f"Process exited with code {poll}", "error")
                        st.session_state["agent_status"] = "error"
                    st.rerun()

                st.markdown("""
                <div style="font-family:'Share Tech Mono',monospace;font-size:0.68rem;
                            color:var(--matrix-green);letter-spacing:2px;text-align:center;
                            margin-top:12px;animation:blink 1.5s ease infinite;">
                    ● RENDER PROCESS ACTIVE
                </div>
                """, unsafe_allow_html=True)
                time.sleep(2)
                st.rerun()

            st.markdown('</div>', unsafe_allow_html=True)

            last_vid   = st.session_state.get("last_video_path")
            last_title = st.session_state.get("last_video_title", "")
            yt_result  = st.session_state.get("yt_upload_result")
            op_mode    = st.session_state.get("operation_mode", "Manual Control")

            if last_vid and os.path.exists(last_vid) and not agent_running:
                st.divider()
                if op_mode == "Manual Control":
                    st.markdown('<div class="yt-panel"><div class="yt-panel-title">▶️ PUSH TO YOUTUBE</div>', unsafe_allow_html=True)
                    st.markdown(f"<div style='font-family:monospace;font-size:0.68rem;color:var(--text-dim);margin-bottom:12px;'>{os.path.basename(last_vid)}</div>", unsafe_allow_html=True)
                    
                    if st.button("🚀 PUSH VIA HAWK-EYE", use_container_width=True):
                        try:
                            sys.path.insert(0, BASE_DIR)
                            from youtube_uploader import upload_video_playwright
                            
                            # Extract channel_id from path if present
                            c_id = ""
                            if not c_id:
                                c_id = os.path.dirname(last_vid.replace(os.path.join(BASE_DIR, "final_videos") + os.sep, ""))

                            if c_id == "None" or not c_id:
                                c_id = "main_channel"

                            profile_dir = os.path.join(BASE_DIR, "browser_profiles", c_id)
                            
                            add_log(f"🗂️  Hawk-Eye using profile: {profile_dir}", "info")
                            
                            desc = f"{last_title}\n\n#redditstories #viral #fyp"
                            success = upload_video_playwright(
                                last_vid,
                                title=last_title,
                                description=desc,
                                channel_id=c_id,
                            )
                            if success:
                                add_log(f"Upload task sent to Hawk-Eye bot and completed successfully!", "success")
                            else:
                                add_log(f"Upload failed! Hawk-Eye bot could not complete the upload. Please check your browser session.", "error")
                        except Exception as ue:
                            add_log(f"Upload failed: {ue}", "error")
                    st.markdown('</div>', unsafe_allow_html=True)

                elif op_mode == "Autopilot" and not yt_result:
                    st.markdown("""
                    <div class="yt-success-card">
                        <div style="font-family:'Orbitron',sans-serif;font-size:0.7rem;color:var(--emerald);letter-spacing:3px;margin-bottom:8px;">
                            🤖 AUTOPILOT UPLOAD ACTIVE
                        </div>
                        <div style="font-family:'Rajdhani',sans-serif;font-size:0.85rem;color:var(--text-primary);">
                            The Playwright Hawk-Eye bot is currently handling the upload in a separate Chrome window. Watch the browser!
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

        with col_terminal:
            st.markdown('<div class="glass-card-title">◈ LIVE STATUS TERMINAL</div>', unsafe_allow_html=True)
            log_lines_html = "".join(f'<div class="log-line {ln["level"]}">{ln["text"]}</div>' for ln in st.session_state["log_lines"]) or '<div class="log-line info">Awaiting orders, Commander…</div>'
            st.markdown(f"""
            <div class="terminal-window">
                <div class="terminal-topbar">
                    <span class="terminal-dot dot-red"></span><span class="terminal-dot dot-yellow"></span><span class="terminal-dot dot-green"></span>
                    <span class="terminal-title">ADG PRODUCTION v8.4 — MISSION CONTROL</span>
                </div>
                <div class="terminal-body" id="mc_terminal">{log_lines_html}<span class="cursor-blink"></span></div>
            </div>
            <script>const mct = document.getElementById('mc_terminal'); if (mct) mct.scrollTop = mct.scrollHeight;</script>
            """, unsafe_allow_html=True)

            if last_vid and os.path.exists(last_vid):
                st.markdown('<div style="margin-top:16px;"><div class="glass-card-title">◈ LATEST RENDER PREVIEW</div>', unsafe_allow_html=True)
                st.video(last_vid)
                st.markdown('</div>', unsafe_allow_html=True)

            col_refresh, col_clear = st.columns(2)
            with col_refresh:
                if st.button("🔄 Refresh", use_container_width=True): st.rerun()
            with col_clear:
                if st.button("🗑️  Clear Log", use_container_width=True):
                    st.session_state["log_lines"] = []
                    st.rerun()

    # ──────────────────────────────────────────────────────────────────────────
    #  PAGE 3: 📺 CHANNEL MANAGER
    # ──────────────────────────────────────────────────────────────────────────
    elif current_page == "📺 Channel Manager":
        st.markdown("""
        <div style="font-family:'Orbitron',sans-serif;font-size:1.6rem;font-weight:900;color:var(--gold);text-shadow:0 0 20px var(--gold-glow);letter-spacing:4px;margin-bottom:4px;">
            📺 CHANNEL MANAGER
        </div>
        <div style="font-family:'Rajdhani',sans-serif;font-size:0.9rem;color:var(--text-dim);letter-spacing:2px;margin-bottom:28px;">
            Configure channels, their specific genres, and locked threads.
        </div>
        """, unsafe_allow_html=True)

        try:
            import channel_manager
        except ImportError:
            st.error("channel_manager.py missing")
            st.stop()

        channels = channel_manager.load_channels()

        col_add, col_list = st.columns([1, 1.5], gap="large")

        with col_add:
            st.markdown('<div class="glass-card">', unsafe_allow_html=True)
            st.markdown('<div class="glass-card-title">◈ ADD/EDIT CHANNEL</div>', unsafe_allow_html=True)
            
            c_name_input = st.text_input("Channel Name", help="e.g. My Horror Channel")
            
            # Genres mapping
            genres_list = list(CATEGORY_MAP.keys())
            c_genre = st.selectbox("Channel Genre", genres_list)
            
            # Communities
            if "custom_subs" not in st.session_state:
                st.session_state["custom_subs"] = []
                
            default_genre_subs = CATEGORY_MAP[c_genre]["subreddits"]
            all_options = list(set(default_genre_subs + st.session_state["custom_subs"]))
            
            c_id_preview = re.sub(r"[^a-z0-9_]", "", c_name_input.lower().replace(" ", "_")) if c_name_input else ""
            existing_data = channels.get(c_id_preview, {})
            current_subs = existing_data.get("locked_threads")
            if not current_subs: current_subs = default_genre_subs.copy()
            
            # Ensure current_subs are in all_options
            for s in current_subs:
                if s not in all_options:
                    all_options.append(s)
                    
            # Auto-select newly added custom subs
            for s in st.session_state["custom_subs"]:
                if s not in current_subs:
                    current_subs.append(s)
            
            c_threads = st.multiselect("Communities (Subreddits)", options=all_options, default=current_subs)
            
            st.markdown("<div style='font-size:0.75rem; color:var(--text-dim); margin-bottom:4px;'>Add Custom Subreddit:</div>", unsafe_allow_html=True)
            col_cust1, col_cust2 = st.columns([3, 1])
            with col_cust1:
                new_sub = st.text_input("Add Custom Subreddit", label_visibility="collapsed", placeholder="e.g. pettyrevenge", key="new_custom_sub")
            with col_cust2:
                if st.button("➕ Add", use_container_width=True):
                    if new_sub and new_sub not in st.session_state["custom_subs"]:
                        with st.spinner("Validating..."):
                            if check_subreddit_exists(new_sub):
                                st.session_state["custom_subs"].append(new_sub)
                                st.rerun()
                            else:
                                st.error(f"r/{new_sub} not found!")
            
            # Visual Style
            selected_cat_key = c_genre if c_genre in CATEGORY_MAP else list(CATEGORY_MAP.keys())[0]
            allowed_vis = CATEGORY_MAP[selected_cat_key]["allowed_visuals"]
            # Fallback if allowed_vis is empty
            if not allowed_vis: allowed_vis = ["classic"]
            
            c_style = st.selectbox("Visual Style", allowed_vis)
            
            if st.button("💾 Save Channel", use_container_width=True):
                if c_name_input and c_genre:
                    safe_id = re.sub(r"[^a-z0-9_]", "", c_name_input.lower().replace(" ", "_"))
                    if not safe_id:
                        st.error("Channel Name must contain letters or numbers.")
                    else:
                        channel_manager.add_or_update_channel(safe_id, c_genre, c_threads, c_style)
                        st.success(f"Channel '{safe_id}' saved!")
                        st.session_state["custom_subs"] = [] # Reset
                        st.rerun()
                else:
                    st.error("Channel Name and Genre are required.")
            st.markdown('</div>', unsafe_allow_html=True)

        with col_list:
            st.markdown('<div class="glass-card">', unsafe_allow_html=True)
            st.markdown('<div class="glass-card-title">◈ EXISTING CHANNELS</div>', unsafe_allow_html=True)
            
            if not channels:
                st.info("No channels configured yet.")
            else:
                for c_name, c_data in channels.items():
                    with st.expander(f"📺 {c_name} — {c_data.get('genre', 'Unknown')}"):
                        st.markdown(f"**Genre**: {c_data.get('genre')}")
                        st.markdown(f"**Visual Style**: {c_data.get('visual_style')}")
                        st.markdown(f"**Communities (Subreddits)**: {', '.join(c_data.get('locked_threads', []))}")
                        
                        col_auth, col_del = st.columns(2)
                        with col_auth:
                            if st.button(f"🔐 Authenticate", key=f"auth_{c_name}", use_container_width=True):
                                try:
                                    import subprocess
                                    if os.name == "nt":
                                        cmd = f'start cmd /k "python channel_auth_setup.py {c_name}"'
                                        subprocess.Popen(cmd, shell=True, cwd=BASE_DIR)
                                    else:
                                        # On Linux, they'd need a terminal emulator or just run it via xvfb-run
                                        cmd = ["python3", "channel_auth_setup.py", c_name]
                                        subprocess.Popen(cmd, cwd=BASE_DIR)
                                    st.success(f"Launched login window for {c_name}!")
                                except Exception as e:
                                    st.error(f"Failed to launch auth script: {e}")
                        with col_del:
                            if st.button(f"🗑️ Delete", key=f"del_{c_name}", use_container_width=True):
                                channel_manager.delete_channel(c_name)
                                st.rerun()
                        
                        with st.expander("Import Cookies (For Linux/Oracle Servers)"):
                            st.markdown("Use [EditThisCookie](https://chrome.google.com/webstore/detail/editthiscookie/fngmhnnpemaigahf) to export your YouTube cookies as JSON and paste them here to instantly authenticate the bot.")
                            cookie_json = st.text_area("Paste Cookie JSON:", key=f"cookie_input_{c_name}")
                            if st.button(f"Import Cookies for {c_name}", key=f"import_btn_{c_name}", type="primary"):
                                if cookie_json.strip():
                                    try:
                                        import cookie_importer
                                        success = cookie_importer.import_cookies_from_json(c_name, cookie_json)
                                        if success:
                                            st.success(f"Successfully injected cookies for {c_name}!")
                                        else:
                                            st.error("Failed to import cookies. Make sure it is valid JSON.")
                                    except Exception as e:
                                        st.error(f"Error importing cookies: {e}")
                                else:
                                    st.warning("Please paste the cookie JSON first.")
            st.markdown('</div>', unsafe_allow_html=True)


    # ──────────────────────────────────────────────────────────────────────────
    #  PAGE 4: 🏆 VIDEO VAULT
    # ──────────────────────────────────────────────────────────────────────────
    elif current_page == "🎬 Ready Videos":
        st.markdown("""
        <div style="font-family:'Orbitron',sans-serif;font-size:1.6rem;font-weight:900;color:var(--gold);text-shadow:0 0 20px var(--gold-glow);letter-spacing:4px;margin-bottom:4px;">
            🏆 VIDEO VAULT
        </div>
        <div style="font-family:'Rajdhani',sans-serif;font-size:0.9rem;color:var(--text-dim);letter-spacing:2px;margin-bottom:28px;">
            Browse and upload your ready videos directly to YouTube.
        </div>
        """, unsafe_allow_html=True)

        # Show upload status message if set
        vault_msg = st.session_state.pop("vault_upload_msg", None)
        vault_msg_type = st.session_state.pop("vault_upload_msg_type", "info")
        if vault_msg:
            if vault_msg_type == "success":
                st.success(vault_msg)
            elif vault_msg_type == "error":
                st.error(vault_msg)
            else:
                st.info(vault_msg)

        all_vids = get_recent_videos(50)
        if not all_vids:
            st.info("The Vault is empty. Launch the agent to generate videos.")
        else:
            cols_per_row = 3
            rows = [all_vids[i:i+cols_per_row] for i in range(0, len(all_vids), cols_per_row)]
            for row in rows:
                gcols = st.columns(cols_per_row, gap="medium")
                for i, vid in enumerate(row):
                    with gcols[i]:
                        vp = os.path.join(BASE_DIR, "final_videos", vid)
                        st.video(vp)
                        # Read title from companion .title.txt if it exists
                        title_file = vp.replace(".mp4", ".title.txt")
                        vid_title = Path(vid).stem.replace("_", " ")
                        if os.path.exists(title_file):
                            try:
                                with open(title_file) as tf:
                                    vid_title = tf.read().strip() or vid_title
                            except Exception:
                                pass
                        
                        if st.button(f"🚀 Upload to YouTube", key=f"vault_upload_{vid}", use_container_width=True):
                            try:
                                sys.path.insert(0, BASE_DIR)
                                from youtube_uploader import upload_video_playwright
                                
                                c_id = os.path.dirname(vid)
                                
                                # If the bot saved the video before a channel was set, it might be in a folder named literally 'None'
                                if c_id == "None" or not c_id:
                                    c_id = "main_channel"

                                profile_dir = os.path.join(BASE_DIR, "browser_profiles", c_id)
                                
                                add_log(f"🗂️  Hawk-Eye using profile: {profile_dir}", "info")
                                
                                yt_desc = f"{vid_title}\n\n#redditstories #storytime #reddit #aita #viral #fyp #shorts"
                                add_log(f"🦅 Hawk-Eye V2 launching for: {vid}", "info")
                                
                                success = upload_video_playwright(
                                    video_path=vp,
                                    title=vid_title,
                                    description=yt_desc,
                                    channel_id=c_id,
                                )
                                if success:
                                    st.session_state["vault_upload_msg"]      = f"✅ Hawk-Eye Upload SUCCESS — {vid}"
                                    st.session_state["vault_upload_msg_type"] = "success"
                                    add_log(f"Vault upload SUCCESS: {vid}", "success")
                                else:
                                    st.session_state["vault_upload_msg"]      = f"❌ Hawk-Eye returned False — check the Chrome window for: {vid}"
                                    st.session_state["vault_upload_msg_type"] = "error"
                                    add_log(f"Vault upload FAILED: {vid}", "error")
                            except Exception as _ve:
                                st.session_state["vault_upload_msg"]      = f"❌ Upload error: {_ve}"
                                st.session_state["vault_upload_msg_type"] = "error"
                                add_log(f"Vault upload error: {_ve}", "error")
                            st.rerun()

# ══════════════════════════════════════════════════════════════════════════════
#  GLOBAL ERROR HANDLER
# ══════════════════════════════════════════════════════════════════════════════
except Exception as _global_err:
    _global_tb = traceback.format_exc()
    st.session_state["last_error"] = _global_err
    st.session_state["last_error_traceback"] = _global_tb
    st.session_state["agent_running"] = False
    st.session_state["agent_status"] = "error"
    st.error("⚠️ An unexpected error occurred.")
    show_diagnostic_report(_global_err, _global_tb)

# ══════════════════════════════════════════════════════════════════════════════
#  FOOTER
# ══════════════════════════════════════════════════════════════════════════════
st.markdown("""
<div class="adg-footer">
    <span style="color:#50C878;font-weight:900;">A</span><span style="color:#00EEFF;font-weight:900;">D</span><span style="color:#FFD700;font-weight:900;">G</span>
    &nbsp;PRODUCTION &nbsp;·&nbsp; v8.4 THE MASTER BUILD &nbsp;·&nbsp; ZERO FAILURE
</div>
""", unsafe_allow_html=True)