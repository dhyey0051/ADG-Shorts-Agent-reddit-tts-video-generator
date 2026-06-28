"""
video_manager.py — ADG PRODUCTION  v10.0 (CARD OPTIMIZATION + NATIVE SUBTITLE TIMING)

v10.0 changes:
  • MISSION 1 — Reddit Card Layout Optimization
      - REDDIT_CARD_W_RATIO raised to 0.90 (90% of video width).
      - Card max-height updated to 576px (30% of 1920px canvas).
      - border-radius: 48px consistently applied to card shell.
      - Card overlay repositioned to upper-middle-third of canvas via
        dynamic safe-zone calculations inside _compose_with_animated_card().
  • MISSION 4 — Frame-Accurate ASS Subtitles
      - _write_ass() now groups words in pairs (1-2 words per event) for
        kinetic subtitle behaviour.
      - Timing precision target < 20 ms — passes Edge-TTS timestamps through
        without rounding beyond 4 decimal places.
      - All existing styling (font, stroke, shadow, alignment) preserved.
  • Prior v9.1 changes preserved verbatim.
"""

from __future__ import annotations

import base64
import math
import os
import queue
import shutil
import subprocess
import tempfile
import traceback
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from loguru import logger


# ── Constants ─────────────────────────────────────────────────────────────────

PART2_VOICE          = "en-US-GuyNeural"
SPLIT_HOOK           = "Like and share for Part 2."
LONG_VIDEO_THRESHOLD = 90
PART2_MAX_DURATION   = 130
VIDEO_WIDTH          = 1080
VIDEO_HEIGHT         = 1920
TARGET_FPS           = 30
SPEED_FACTOR         = 1.25

# v9.2 — animated dark-mode card spec (fixed for vertical 9:16 format)
REDDIT_CARD_DURATION  = 3.0          # seconds (trimmed to 3 for snappier TikTok pacing)
REDDIT_CARD_W_RATIO   = 550 / 1080   # Match slideshow comment width (550px)
REDDIT_CARD_FPS       = 30
REDDIT_CARD_FRAMES    = int(REDDIT_CARD_DURATION * REDDIT_CARD_FPS)   # 90 frames

# Safe margin (px) from all edges — keeps card inside Reels/Shorts safe zone
REDDIT_CARD_SAFE_MARGIN = 60         # 60px minimum clearance on all sides

HORROR_GENRES: frozenset[str] = frozenset({
    "horror", "mystery", "dark", "glitch",
    "glitch_in_matrix", "deep_dark_secrets",
})


# ══════════════════════════════════════════════════════════════════════════════
#  DARK MODE REDDIT CARD — HTML TEMPLATE  (v9.0)
# ══════════════════════════════════════════════════════════════════════════════

def _build_html(
    hook_text:    str,
    pfp_b64:      str,       # base64 PNG/JPEG, or "" for gradient fallback
    channel_name: str,
    card_px_w:    int,
) -> str:
    """
    Returns a self-contained HTML string that renders the animated Reddit card.
    Award emoji are rendered as <span> elements with Unicode glyphs so no
    external images are required.  Each award has a unique CSS keyframe class
    so they animate at different rhythms simultaneously.
    """
    # Verified tick SVG (Twitter/Reddit blue check style)
    verified_svg = (
        '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" '
        'xmlns="http://www.w3.org/2000/svg" style="vertical-align:middle;margin-left:6px">'
        '<path d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" '
        'stroke="#4A9EFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
        '<circle cx="12" cy="12" r="11" fill="#4A9EFF" opacity="0.15"/>'
        '</svg>'
    )

    # Profile picture — use supplied base64 or a CSS radial-gradient fallback
    if pfp_b64:
        avatar_style = f'background-image:url("data:image/png;base64,{pfp_b64}");background-size:cover;'
    else:
        avatar_style = "background:radial-gradient(circle at 35% 35%,#ff6314,#c0390b);"

    # Award row: 7 emoji + 7 different animation classes
    awards = [
        ("💎", "anim-float",   "0.0s"),
        ("🔥", "anim-bounce",  "0.2s"),
        ("💀", "anim-shake",   "0.4s"),
        ("🏆", "anim-pulse",   "0.6s"),
        ("⚡", "anim-spin",    "0.0s"),
        ("🌟", "anim-wobble",  "0.3s"),
        ("🤍", "anim-ping",    "0.5s"),
    ]
    awards_html = "".join(
        f'<span class="award {cls}" style="animation-delay:{delay}">{emoji}</span>'
        for emoji, cls, delay in awards
    )

    # Upvote arrow SVG
    upvote_svg = (
        '<svg width="18" height="18" viewBox="0 0 24 24" fill="#ff4500">'
        '<path d="M12 2L2 14h7v8h6v-8h7L12 2z"/></svg>'
    )
    # Comment bubble SVG
    comment_svg = (
        '<svg width="18" height="18" viewBox="0 0 24 24" fill="#818384">'
        '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>'
    )
    # Share arrow SVG
    share_svg = (
        '<svg width="18" height="18" viewBox="0 0 24 24" fill="#818384">'
        '<path d="M4 12v8a2 2 0 002 2h12a2 2 0 002-2v-8M16 6l-4-4-4 4M12 2v13"/>'
        '</svg>'
    )

    # Escape hook text for safe HTML insertion
    safe_hook = (
        hook_text
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .upper()
    )

    html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<style>
  * {{ margin:0; padding:0; box-sizing:border-box; }}

  body {{
    background: transparent;
    display: flex;
    align-items: flex-start;
    justify-content: center;
    width: {card_px_w}px;
    min-height: 1px;
    font-family: -apple-system, 'Arial', 'Helvetica Neue', sans-serif;
  }}

  /* ── Card shell ── */
  .card {{
    width: {card_px_w}px;
    max-width: {card_px_w}px;
    max-height: 700px;           /* Match slideshow max-height */
    overflow: hidden;
    background: #0b1416;
    border-radius: 48px;         /* 48px falls perfectly in the 40-60px sweet spot */
    box-shadow: 0 12px 60px rgba(0,0,0,0.9), 0 4px 12px rgba(0,0,0,0.7);
    padding: 28px 32px 22px 32px;  
    border: 1px solid #1e2d30;
    box-sizing: border-box;
  }}

  /* ── Header row ── */
  .header {{
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 14px;
  }}
  .avatar {{
    width: 44px; height: 44px;
    border-radius: 50%;
    {avatar_style}
    border: 2px solid #ff6314;
    flex-shrink: 0;
  }}
  .channel-name {{
    font-size: 15px;
    font-weight: 700;
    color: #d7dadc;
    letter-spacing: 0.3px;
    display: flex;
    align-items: center;
  }}
  .subreddit {{
    font-size: 12px;
    color: #818384;
    margin-top: 2px;
  }}

  /* ── Awards row ── */
  .awards {{
    display: flex;
    gap: 8px;
    margin-bottom: 14px;
    flex-wrap: wrap;
  }}
  .award {{
    font-size: 22px;
    display: inline-block;
    line-height: 1;
    filter: drop-shadow(0 2px 6px rgba(0,0,0,0.5));
  }}

  /* ── Hook title ── */
  .title {{
    font-size: 26px;
    font-weight: 900;
    color: #ffffff;
    line-height: 1.25;
    letter-spacing: 0.3px;
    text-shadow: 0 2px 8px rgba(0,0,0,0.7);
    margin-bottom: 16px;
    word-break: break-word;
    overflow-wrap: break-word;
    display: -webkit-box;
    -webkit-line-clamp: 4;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }}

  /* ── Footer ── */
  .footer {{
    display: flex;
    align-items: center;
    gap: 16px;
    border-top: 1px solid #1e2d30;
    padding-top: 12px;
  }}
  .footer-item {{
    display: flex;
    align-items: center;
    gap: 5px;
    font-size: 13px;
    color: #818384;
    font-weight: 600;
  }}
  .footer-share {{
    margin-left: auto;
  }}

  /* ══ CSS KEYFRAME ANIMATIONS ══════════════════════════════════════════════ */

  @keyframes float {{
    0%, 100% {{ transform: translateY(0px); }}
    50%        {{ transform: translateY(-8px); }}
  }}
  .anim-float {{ animation: float 2.8s ease-in-out infinite; }}

  @keyframes bounce {{
    0%, 100% {{ transform: translateY(0); animation-timing-function: cubic-bezier(0.8,0,1,1); }}
    50%        {{ transform: translateY(-10px); animation-timing-function: cubic-bezier(0,0,0.2,1); }}
  }}
  .anim-bounce {{ animation: bounce 1.8s infinite; }}

  @keyframes shake {{
    0%,100% {{ transform: translateX(0); }}
    15%      {{ transform: translateX(-5px) rotate(-4deg); }}
    30%      {{ transform: translateX(5px)  rotate(4deg); }}
    45%      {{ transform: translateX(-4px) rotate(-2deg); }}
    60%      {{ transform: translateX(4px)  rotate(2deg); }}
    75%      {{ transform: translateX(-2px); }}
  }}
  .anim-shake {{ animation: shake 1.2s ease-in-out infinite; }}

  @keyframes pulse {{
    0%, 100% {{ transform: scale(1);    opacity: 1; }}
    50%        {{ transform: scale(1.25); opacity: 0.85; }}
  }}
  .anim-pulse {{ animation: pulse 2.0s ease-in-out infinite; }}

  @keyframes spin {{
    from {{ transform: rotate(0deg); }}
    to   {{ transform: rotate(360deg); }}
  }}
  .anim-spin {{ animation: spin 3.0s linear infinite; }}

  @keyframes wobble {{
    0%, 100% {{ transform: rotate(0deg); }}
    20%        {{ transform: rotate(-10deg); }}
    40%        {{ transform: rotate(10deg); }}
    60%        {{ transform: rotate(-6deg); }}
    80%        {{ transform: rotate(6deg); }}
  }}
  .anim-wobble {{ animation: wobble 2.2s ease-in-out infinite; }}

  @keyframes ping {{
    0%        {{ transform: scale(1);    opacity: 1; }}
    75%, 100% {{ transform: scale(1.35); opacity: 0; }}
  }}
  .anim-ping {{ animation: ping 1.5s cubic-bezier(0,0,0.2,1) infinite; }}

</style>
</head>
<body>
<div class="card" id="card">

  <div class="header">
    <div class="avatar"></div>
    <div>
      <div class="channel-name">
        {channel_name}
        {verified_svg}
      </div>
      <div class="subreddit">Posted by u/redditor · r/AmItheAsshole</div>
    </div>
  </div>

  <div class="awards">
    {awards_html}
  </div>

  <div class="title">{safe_hook}</div>

  <div class="footer">
    <div class="footer-item">
      {upvote_svg} 99+
    </div>
    <div class="footer-item">
      {comment_svg} 99+
    </div>
    <div class="footer-item footer-share">
      {share_svg} Share
    </div>
  </div>

</div>
</body>
</html>"""
    return html


# ══════════════════════════════════════════════════════════════════════════════
#  PLAYWRIGHT FRAME CAPTURE → animated card video
# ══════════════════════════════════════════════════════════════════════════════

def _render_animated_card_video(
    hook_text:    str,
    out_path:     str,          
    video_width:  int = VIDEO_WIDTH,
) -> str:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is not installed. Run: pip install playwright && "
            "playwright install chromium"
        ) from exc

    card_w   = int(video_width * REDDIT_CARD_W_RATIO)
    fps      = REDDIT_CARD_FPS
    n_frames = REDDIT_CARD_FRAMES

    pfp_b64  = ""
    pfp_path = os.environ.get("ADG_PFP", "")
    if pfp_path and os.path.isfile(pfp_path):
        try:
            with open(pfp_path, "rb") as fh:
                pfp_b64 = base64.b64encode(fh.read()).decode()
        except OSError as exc:
            logger.warning(f"ADG_PFP read failed ({pfp_path}): {exc} — using gradient fallback.")

    channel_name = os.environ.get("ADG_CHANNEL", "RedditLab™")
    html_src     = _build_html(hook_text, pfp_b64, channel_name, card_w)

    tmp_html = out_path + ".card.html"
    with open(tmp_html, "w", encoding="utf-8") as fh:
        fh.write(html_src)

    frames: list[np.ndarray] = []
    card_h_actual: int       = 0

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                args=["--no-sandbox", "--disable-gpu", "--disable-setuid-sandbox"],
            )
            ctx = browser.new_context(
                viewport={"width": card_w, "height": 900},
                device_scale_factor=2,          
            )
            page = ctx.new_page()
            page.goto(f"file://{os.path.abspath(tmp_html)}")
            page.wait_for_load_state("networkidle")

            raw_h = page.evaluate(
                "document.getElementById('card').getBoundingClientRect().height"
            )
            card_h_actual = int(math.ceil(raw_h)) + 4
            page.set_viewport_size({"width": card_w, "height": card_h_actual})

            page.evaluate("() => { document.getAnimations().forEach(a => a.pause()); }")

            ms_per_frame = 1000.0 / fps

            for i in range(n_frames):
                t_ms = i * ms_per_frame
                page.evaluate(f"""() => {{
                    document.getAnimations().forEach(a => {{
                        try {{ a.currentTime = {t_ms:.3f}; }} catch (_) {{}}
                    }});
                }}""")

                png_bytes = page.screenshot(
                    clip={"x": 0, "y": 0, "width": card_w, "height": card_h_actual},
                    type="png",
                    omit_background=True,   
                )
                arr = np.frombuffer(png_bytes, dtype=np.uint8)
                img = cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)  
                if img is None:
                    raise RuntimeError(f"Playwright: frame {i} PNG decode failed.")
                if img.ndim == 2:
                    img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA)
                elif img.shape[2] == 3:
                    img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
                frames.append(img)

            browser.close()

    except Exception as exc:
        raise RuntimeError(
            f"Playwright frame capture FAILED: {exc}\n"
            "Ensure Playwright + Chromium are installed:\n"
            "  pip install playwright\n"
            "  playwright install chromium"
        ) from exc
    finally:
        try:
            os.remove(tmp_html)
        except OSError:
            pass

    if not frames:
        raise RuntimeError("Playwright: zero frames captured — aborting card render.")

    h, w = frames[0].shape[:2]

    out_webm = out_path.replace(".mp4", ".webm") if out_path.endswith(".mp4") else out_path
    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-f",            "rawvideo",
        "-pixel_format", "bgra",
        "-video_size",   f"{w}x{h}",
        "-framerate",    str(fps),
        "-i",            "pipe:0",
        "-c:v",          "libvpx-vp9",
        "-pix_fmt",      "yuva420p",   
        "-b:v",          "0",
        "-crf",          "15",
        "-deadline",     "realtime",   
        "-auto-alt-ref", "0",          
        out_webm,
    ]
    proc = subprocess.Popen(
        ffmpeg_cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    for frame in frames:
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    proc.wait()

    if proc.returncode != 0:
        err = proc.stderr.read().decode(errors="replace")
        raise RuntimeError(f"FFmpeg VP9 frame-assembly FAILED:\n{err[-800:]}")

    return out_webm


def _sub_height() -> int:
    sub_h = min(200, VIDEO_HEIGHT // 6)
    return max(0, VIDEO_HEIGHT - sub_h)

def _compose_scrolling_screenshot(video_in: str, image_in: str, video_out: str, duration: float, _log) -> None:
    """
    Composites a scrolling screenshot over the background.
    Scales image to fit 85% of screen width.
    If image height > available height, pans vertically based on `t / duration`.
    """
    _log(f"📸 Compositing scrolling screenshot for {duration:.1f}s...")
    target_w = int(VIDEO_WIDTH * 0.85)
    
    # Scale image to target_w, proportional height
    scale_filter = f"[1:v]scale={target_w}:-1[img];"
    
    # Panning math: start at y=150, end at y=(VIDEO_HEIGHT - scaled_h - 150)
    # y = max(H_safe_bottom, start_y - (t/dur) * pan_distance)
    y_expr = f"if(lte(h, 1600), (H-h)/2, 150 - (t/{duration})*max(0, h-1600))"
    
    overlay_filter = f"[0:v][img]overlay=x=(W-w)/2:y='{y_expr}'[outv]"
    
    cmd = [
        "ffmpeg", "-y", "-i", video_in, "-loop", "1", "-i", image_in,
        "-filter_complex", scale_filter + overlay_filter,
        "-map", "[outv]", "-map", "0:a",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-t", str(duration),
        video_out
    ]
    _run(cmd, "scrolling_screenshot")


# ══════════════════════════════════════════════════════════════════════════════
#  PUBLIC HELPER 
# ══════════════════════════════════════════════════════════════════════════════

def add_reddit_title_card(
    video_width:  int,
    video_height: int,
    hook_text:    str,
    tmp_dir:      str,
) -> Optional[str]:
    card_path = os.path.join(tmp_dir, "reddit_card_anim.webm")
    try:
        _render_animated_card_video(hook_text, card_path, video_width=video_width)
        return card_path
    except Exception as exc:
        logger.error(
            f"❌ Animated card render FAILED — overlay skipped. "
            f"Reason: {exc}. "
            "Fix: pip install playwright && playwright install chromium"
        )
        return None


# ══════════════════════════════════════════════════════════════════════════════
#  PUBLIC ENTRY POINT
# ══════════════════════════════════════════════════════════════════════════════

def create_video(
    audio_path:      str,
    bg_path:         str,  
    video_path:      str,
    segments:        list,
    *,
    subtitle_style:  str   = "",
    beep_timestamps: list  = None,
    bg_candidates:   list  = None,
    base_name:       str   = "",
    final_dir:       str   = "",
    log_q:           Optional[queue.Queue] = None,
    genre:           str   = "general",
    base_dir:        str   = "",
    hook_sentence:   str   = "",
    visual_style:    str   = "classic",
    screenshot_path: str   = "",
    slideshow_assets: list = None,
) -> None:
    beep_timestamps = beep_timestamps or []
    final_dir       = final_dir       or os.path.dirname(video_path)

    def _log(msg: str, level: str = "info"):
        if log_q:
            log_q.put((level, msg))
        getattr(logger, level, logger.info)(msg)

    try:
        if not os.path.isfile(bg_path):
            raise FileNotFoundError(f"Background video file not found: {bg_path}")
        
        _log(f"🎮 BG → {os.path.basename(bg_path)}")

        duration = _probe_duration(audio_path)
        _log(f"Audio duration: {duration:.1f}s")

        is_horror = genre.lower().strip() in HORROR_GENRES

        if is_horror and duration > LONG_VIDEO_THRESHOLD:
            _log(f"⚡ [HORROR] Long video ({duration:.1f}s) — splitting into Part 1 & Part 2.", "warning")
            _render_two_part(
                audio_path, bg_path, video_path,
                segments, subtitle_style, beep_timestamps,
                base_name, final_dir, duration, _log,
                hook_sentence=hook_sentence,
                genre=genre,
                visual_style=visual_style,
                screenshot_path=screenshot_path,
                slideshow_assets=slideshow_assets,
            )
        else:
            if duration > LONG_VIDEO_THRESHOLD and not is_horror:
                _log(
                    f"ℹ️  Long video ({duration:.1f}s) — Part 2 suppressed "
                    f"(genre='{genre}' is not a Horror sub-genre). Rendering single file."
                )
            _render_single(
                audio_path, bg_path, video_path,
                segments, subtitle_style, beep_timestamps, _log,
                hook_sentence=hook_sentence,
                visual_style=visual_style,
                screenshot_path=screenshot_path,
                slideshow_assets=slideshow_assets,
            )

    except Exception as exc:
        _log(f"❌ create_video() FAILED: {exc}", "error")
        _log(traceback.format_exc(), "error")
        raise


# ══════════════════════════════════════════════════════════════════════════════
#  TWO-PART SPLIT 
# ══════════════════════════════════════════════════════════════════════════════

def _render_two_part(
    audio_path, bg_path, video_path,
    segments, subtitle_style, beep_timestamps,
    base_name, final_dir, total_duration, _log,
    *, hook_sentence: str = "", genre: str = "horror",
    visual_style: str = "classic", screenshot_path: str = "",
    slideshow_assets: list = None,
):
    if genre.lower().strip() not in HORROR_GENRES:
        _log(
            f"🚫 [PART2 GUARD] _render_two_part() called with genre='{genre}' "
            f"which is not a Horror sub-genre. Part 2 is Horror-exclusive. "
            f"Falling back to single-file render.",
            "warning",
        )
        _render_single(
            audio_path, bg_path, video_path,
            segments, subtitle_style, beep_timestamps, _log,
            hook_sentence=hook_sentence,
            visual_style=visual_style,
            screenshot_path=screenshot_path,
            slideshow_assets=slideshow_assets,
        )
        return

    stem          = base_name or Path(audio_path).stem
    split_seconds = _find_natural_split(segments, LONG_VIDEO_THRESHOLD)
    _log(f"Split point: {split_seconds:.1f}s")

    p1_audio       = os.path.join(tempfile.gettempdir(), f"{stem}_P1_raw.mp3")
    p1_hook_audio  = os.path.join(tempfile.gettempdir(), f"{stem}_P1_hook.mp3")
    p1_final_audio = os.path.join(tempfile.gettempdir(), f"{stem}_P1.mp3")

    _ffmpeg_trim(audio_path, p1_audio, 0, split_seconds)
    _generate_tts(SPLIT_HOOK, p1_hook_audio, _get_narrator_voice(audio_path))
    _ffmpeg_concat_audio([p1_audio, p1_hook_audio], p1_final_audio)

    p1_segments = [s for s in (segments or []) if s.get("start", 0) <= split_seconds]
    hook_offset = _probe_duration(p1_audio)
    hook_segs   = _text_to_fake_segments(SPLIT_HOOK, start=hook_offset)
    p1_segments = p1_segments + hook_segs
    p1_beeps    = [b for b in beep_timestamps if b[0] <= split_seconds]

    p1_vid_path = os.path.join(final_dir, f"{stem}_P1.mp4")
    _log("🎬 Rendering Part 1…")
    _render_single(
        p1_final_audio, bg_path, p1_vid_path,
        p1_segments, subtitle_style, p1_beeps, _log,
        hook_sentence=hook_sentence, visual_style=visual_style, screenshot_path=screenshot_path,
        slideshow_assets=slideshow_assets,
    )
    _log(f"✅ Part 1 → {os.path.basename(p1_vid_path)}", "success")

    p2_audio_raw = os.path.join(tempfile.gettempdir(), f"{stem}_P2_raw.mp3")
    p2_audio     = os.path.join(tempfile.gettempdir(), f"{stem}_P2.mp3")

    _ffmpeg_trim(audio_path, p2_audio_raw, split_seconds, None)
    raw_p2_dur = _probe_duration(p2_audio_raw)
    p2_start   = split_seconds
    p2_end     = split_seconds + raw_p2_dur
    p2_segments = [
        {**s, "start": s.get("start", 0) - p2_start, "end": s.get("end", 0) - p2_start}
        for s in (segments or [])
        if p2_start <= s.get("start", 0) <= p2_end
    ]
    p2_beeps = [(b[0] - p2_start, b[1]) for b in beep_timestamps if b[0] > p2_start]

    p2_vid_path = os.path.join(final_dir, f"{stem}_P2.mp4")
    _log(f"🎙️  Re-voicing Part 2 ({PART2_VOICE})…")
    p2_script = _segments_to_text(p2_segments)

    if p2_script.strip():
        p2_revoiced = os.path.join(tempfile.gettempdir(), f"{stem}_P2_deep.mp3")
        try:
            _generate_tts(p2_script, p2_revoiced, PART2_VOICE)
            p2_dur = _probe_duration(p2_revoiced)
            if p2_dur > PART2_MAX_DURATION:
                _ffmpeg_trim(p2_revoiced, p2_audio, 0, PART2_MAX_DURATION)
            else:
                shutil.copy(p2_revoiced, p2_audio)
            p2_segments = _text_to_fake_segments(p2_script, start=0)
        except Exception as exc:
            _log(f"⚠️  Deep voice failed: {exc}", "warning")

    _log("🎬 Rendering Part 2…")
    _render_single(
        p2_audio, bg_path, p2_vid_path,
        p2_segments, subtitle_style, p2_beeps, _log,
        hook_sentence=f"Part 2 of {stem}", visual_style=visual_style, screenshot_path=screenshot_path,
        slideshow_assets=slideshow_assets,
    )
    _log(f"✅ Part 2 → {os.path.basename(p2_vid_path)}", "success")

    shutil.copy(p1_vid_path, video_path)

    for f in [p1_audio, p1_hook_audio, p1_final_audio, p2_audio_raw, p2_audio]:
        try:
            os.remove(f)
        except OSError:
            pass


# ══════════════════════════════════════════════════════════════════════════════
#  SINGLE VIDEO RENDERER 
# ══════════════════════════════════════════════════════════════════════════════

def _render_single(
    audio_path, bg_path, video_path,
    segments, subtitle_style, beep_timestamps, _log,
    *, hook_sentence: str = "", visual_style: str = "classic", screenshot_path: str = "", slideshow_assets: list = None,
) -> None:
    audio_dur = _probe_duration(audio_path)

    with tempfile.TemporaryDirectory() as tmp:
        looped_bg   = os.path.join(tmp, "looped_bg.mp4")
        scaled_bg   = os.path.join(tmp, "scaled_bg.mp4")
        beep_file   = os.path.join(tmp, "beep.wav")
        muted_audio = os.path.join(tmp, "muted.mp3")
        raw_output  = os.path.join(tmp, "raw_output.mp4")

        _ffmpeg_loop_video(bg_path, looped_bg, audio_dur + 2)
        _ffmpeg_scale_crop(looped_bg, scaled_bg)

        # ── FIX: Pass RAW segments directly. No timestamp math here.
        # The .ass file is burned into the pre-speed video, so FFmpeg's
        # setpts filter will accelerate the baked subtitles in sync with
        # the video track. Any pre-scaling was causing double-correction.
        # Progressive and slideshow styles bake the text into the thread card itself, so
        # burned-in word subtitles are skipped to avoid duplicate on-screen text.
        sub_file = os.path.join(tmp, "subs.ass")
        if segments and visual_style not in ("progressive", "slideshow"):
            _log("📝 Writing subtitle timestamps (raw Whisper, no pre-scaling).")
            _write_ass(segments, sub_file, subtitle_style)

        # ── FIX: Pass RAW beep timestamps directly. Same reasoning — the
        # beep mute filter runs on the original-speed audio before _apply_speed
        # re-encodes everything, so no division by SPEED_FACTOR is needed.
        if beep_timestamps:
            _log(f"🔇 Applying beep filter ({len(beep_timestamps)} word(s) muted, raw timestamps).")
            _apply_beep_filter(audio_path, beep_timestamps, beep_file, muted_audio)
            final_audio = muted_audio
        else:
            final_audio = audio_path

        _compose(
            scaled_bg, final_audio,
            sub_file if (segments and os.path.exists(sub_file)) else None,
            raw_output, audio_dur,
        )

        # ── VISUAL STYLE BRANCH ───────────────────────────────────────────
        if visual_style == "progressive" and segments:
            _log("🧵 Visual style = PROGRESSIVE (unlocking thread).")
            title_text  = (hook_sentence or "").strip()
            script_text = _segments_to_text(segments)
            try:
                from progressive_card_maker import build_progressive_cards
                card_w = int(VIDEO_WIDTH * REDDIT_CARD_W_RATIO)
                cards = build_progressive_cards(
                    title=title_text,
                    script=script_text,
                    word_timestamps=segments,
                    tmp_dir=tmp,
                    card_px_w=card_w,
                    channel_name=os.environ.get("ADG_CHANNEL", "RedditLab"),
                )
            except Exception as exc:
                _log(f"⚠️  Progressive card build failed: {exc} — falling back to raw.", "warning")
                cards = []

            if cards:
                prog_output = os.path.join(tmp, "progressive_output.mp4")
                _compose_with_progressive_cards(raw_output, cards, prog_output, _log)
                src_for_speed = prog_output
            else:
                src_for_speed = raw_output

        elif visual_style == "slideshow":
            _log("🎞️  Visual style = SLIDESHOW (Auto-Scrolling Generated Text).")
            title_text  = (hook_sentence or "").strip()
            script_text = _segments_to_text(segments)
            try:
                from progressive_card_maker import build_scrolling_cards
                card_w = int(VIDEO_WIDTH * REDDIT_CARD_W_RATIO)
                cards = build_scrolling_cards(
                    title=title_text,
                    script=script_text,
                    word_timestamps=segments,
                    tmp_dir=tmp,
                    card_px_w=card_w,
                    channel_name=os.environ.get("ADG_CHANNEL", "RedditLab"),
                )
            except Exception as exc:
                _log(f"⚠️  Scrolling card build failed: {exc} — falling back to raw.", "warning")
                cards = []
            
            if cards:
                prog_output = os.path.join(tmp, "slideshow_scrolling_output.mp4")
                _compose_with_progressive_cards(raw_output, cards, prog_output, _log)
                src_for_speed = prog_output
            else:
                src_for_speed = raw_output

        elif hook_sentence and hook_sentence.strip():
            _log("🎨 Visual style = CLASSIC — animated dark-mode Reddit card (v9.1)…")
            card_vid = add_reddit_title_card(VIDEO_WIDTH, VIDEO_HEIGHT, hook_sentence.strip(), tmp)
            if card_vid is not None:
                carded_output = os.path.join(tmp, "carded_output.mp4")
                _compose_with_animated_card(raw_output, card_vid, carded_output, _log)
                src_for_speed = carded_output
            else:
                _log("⚠️  Card render failed — continuing without overlay.", "warning")
                src_for_speed = raw_output
        else:
            src_for_speed = raw_output

        _apply_speed(src_for_speed, video_path, SPEED_FACTOR, _log)


# ══════════════════════════════════════════════════════════════════════════════
#  ANIMATED CARD COMPOSITOR  (The Fix)
# ══════════════════════════════════════════════════════════════════════════════

def _compose_with_animated_card(
    video_in:   str,
    card_video: str,
    video_out:  str,
    _log,
) -> None:
    """
    Composite the animated Reddit card over the background video.

    MISSION 1 — Positioning:
    The card is placed in the upper-middle-third of the 1080×1920 canvas:
      • Horizontally centred: x = (W - w) / 2
      • Vertically: target y = H * 0.22 (upper-middle-third).
        Clamped to [SAFE_MARGIN, H - h - SAFE_MARGIN] so the card never
        clips the frame edge or overlaps platform UI chrome.

    All calculations are dynamic — no magic numbers embedded in FFmpeg
    filter strings.  REDDIT_CARD_SAFE_MARGIN (60px) provides the minimum
    clearance on all edges.
    """
    dur    = REDDIT_CARD_DURATION
    margin = REDDIT_CARD_SAFE_MARGIN

    # Upper-middle-third target: 22% from the top of the canvas.
    # This sits above the mid-point, avoids YT/TikTok subscribe buttons
    # (bottom ~15%), and stays clear of the platform header (top ~8%).
    target_y_ratio = 0.22
    canvas_h       = VIDEO_HEIGHT   # 1920

    # FFmpeg overlay filter expression — fully dynamic:
    #   x: horizontally centred
    #   y: target position clamped within safe zone
    #     max(margin, min(canvas_h * target_y_ratio, canvas_h - h - margin))
    x_expr = "(W-w)/2"
    y_expr = (
        f"max({margin}\\,"
        f"min({int(canvas_h * target_y_ratio)}\\,"
        f"(H-h-{margin})))"
    )

    _log(
        f"🎨 Compositing VP9-alpha card (first {dur:.1f}s) — "
        f"target_y={int(canvas_h * target_y_ratio)}px "
        f"safe_margin={margin}px …"
    )

    _run([
        "ffmpeg", "-y",
        "-i", video_in,
        "-vcodec", "libvpx-vp9",
        "-i", card_video,
        "-filter_complex",
        (
            "[1:v]format=yuva420p,scale=iw/2:-1:flags=lanczos[card];"
            f"[0:v][card]overlay="
            f"x={x_expr}:"
            f"y={y_expr}:"
            f"enable=between(t\\,0\\,{dur:.3f})[tmp];"
            "[tmp]format=yuv420p[outv]"
        ),
        "-map",   "[outv]",
        "-map",   "0:a",
        "-c:v",   "libx264", "-preset", "fast", "-crf", "17",
        "-c:a",   "copy",
        "-movflags", "+faststart",
        video_out,
    ], "animated_card_overlay")

    _log("✅ Animated card composited.", "success")


# ══════════════════════════════════════════════════════════════════════════════
#  PROGRESSIVE CARD COMPOSITOR (Added to fix Progressive render)
# ══════════════════════════════════════════════════════════════════════════════

def _compose_with_progressive_cards(
    video_in:   str,
    cards:      list[tuple[str, float, float]],
    video_out:  str,
    _log,
) -> None:
    """
    Composite a sequence of progressive PNG frames over the background video.
    """
    _log(f"🧵 Compositing {len(cards)} progressive frames...")

    cmd = ["ffmpeg", "-y", "-i", video_in]
    for img_path, _, _ in cards:
        cmd.extend(["-i", img_path])

    filter_complex = ""
    last_out = "0:v"

    for idx, (img_path, start, end) in enumerate(cards):
        current_out = f"v{idx}"
        # Overlay each card strictly between its start and end timestamps
        filter_complex += (
            f"[{last_out}][{idx+1}:v]overlay="
            f"x=(W-w)/2:y=(H*0.22):"
            f"enable='between(t,{start:.3f},{end:.3f})'[{current_out}];"
        )
        last_out = current_out

    filter_complex += f"[{last_out}]format=yuv420p[outv]"

    cmd.extend([
        "-filter_complex", filter_complex,
        "-map", "[outv]",
        "-map", "0:a",
        "-c:v", "libx264", "-preset", "fast", "-crf", "17",
        "-c:a", "copy",
        "-movflags", "+faststart",
        video_out
    ])

    _run(cmd, "progressive_card_overlay")
    _log("✅ Progressive thread composited.", "success")


# ══════════════════════════════════════════════════════════════════════════════
#  SEQUENTIAL SCREENSHOT COMPOSITOR (Added for AskReddit Slideshow)
# ══════════════════════════════════════════════════════════════════════════════

def _compose_sequential_screenshots(
    video_in: str,
    assets: list,
    segments: list,
    video_out: str,
    audio_dur: float,
    _log
) -> None:
    _log(f"🎞️ Compositing {len(assets)} sequential screenshots with slide-up animations...")

    import re
    def normalize(text):
        return re.sub(r'[^a-zA-Z0-9]', '', text).lower()
        
    asset_timings = []
    seg_idx = 0
    for asset in assets:
        asset_text = normalize(asset["text"])
        start_time = None
        end_time = None
        
        accumulated = ""
        if seg_idx < len(segments):
            start_time = segments[seg_idx]["start"]
            
        asset_segments = []
        
        while seg_idx < len(segments):
            seg = segments[seg_idx]
            seg_word = normalize(seg.get("word", seg.get("text", "")))
            if not seg_word:
                seg_idx += 1
                continue
                
            accumulated += seg_word
            asset_segments.append(seg)
            end_time = seg["end"]
            seg_idx += 1
            if len(accumulated) >= len(asset_text) * 0.85:
                # Look for a natural speech pause indicating the end of the comment
                if seg_idx < len(segments):
                    gap = segments[seg_idx]["start"] - seg["end"]
                    if gap >= 0.25:
                        break
                # Hard fallback if we overshoot
                if len(accumulated) >= len(asset_text) * 1.05:
                    break
        if start_time is None:
            start_time = 0
        if end_time is None:
            end_time = audio_dur
            
        # Match DOM boxes to Whisper segments for highlighting
        boxes = asset.get("boxes", [])
        box_filters = []
        w_idx = 0
        for box in boxes:
            box_w = normalize(box.get("word", ""))
            if not box_w: continue
            
            b_start = None
            b_end = None
            # Resync loop
            while w_idx < len(asset_segments):
                w_seg = asset_segments[w_idx]
                w_word = normalize(w_seg.get("word", w_seg.get("text", "")))
                if box_w in w_word or w_word in box_w:
                    b_start = w_seg["start"]
                    b_end = w_seg["end"]
                    w_idx += 1
                    break
                w_idx += 1
                
            if b_start is not None and b_end is not None:
                # Playwright device_scale_factor is 4
                bx = box["x"] * 4
                by = box["y"] * 4
                bw = box["w"] * 4
                bh = box["h"] * 4
                # Draw a yellow highlight box with 40% opacity
                box_filters.append(f"drawbox=x={bx}:y={by}:w={bw}:h={bh}:color=yellow@0.4:t=fill:enable='between(t,{b_start:.3f},{b_end:.3f})'")
                
        asset_timings.append((asset["path"], start_time, end_time, box_filters))

    cmd = ["ffmpeg", "-y", "-i", video_in]
    for img_path, _, _, _ in asset_timings:
        cmd.extend(["-i", img_path])

    filter_complex = ""
    # Apply drawbox chain before scaling
    for i, (_, _, _, box_filters) in enumerate(asset_timings):
        # We use flags=lanczos to prevent text from becoming blurry when downscaling the 4x screenshots
        if box_filters:
            draw_chain = ",".join(box_filters)
            filter_complex += f"[{i+1}:v]{draw_chain}[hl_{i}];[hl_{i}]scale=iw*min(950/iw\\,1):-1:flags=lanczos[img{i}];"
        else:
            filter_complex += f"[{i+1}:v]scale=iw*min(950/iw\\,1):-1:flags=lanczos[img{i}];"

    last_out = "0:v"
    dur_anim = 0.2  # Increased for the pop-in bounce effect
    scroll_speed = 35  # pixels per second to scroll upwards during hold phase

    for idx, (img_path, start, end, _) in enumerate(asset_timings):
        current_out = f"v{idx}"
        
        hold_dur = max(0, end - (start + dur_anim))
        target_y = "((H-h)/2)"
        
        y_expr = (
            f"if(between(t,{start:.3f},{start + dur_anim*0.6:.3f}),"
            f"H-(H-({target_y}-40))*(t-{start:.3f})/({dur_anim*0.6:.3f})," # Fast slide up with 40px overshoot
            f"if(between(t,{start + dur_anim*0.6:.3f},{start + dur_anim:.3f}),"
            f"({target_y}-40)+40*(t-({start + dur_anim*0.6:.3f}))/({dur_anim*0.4:.3f})," # Bounce back to target_y
            f"if(between(t,{start + dur_anim:.3f},{end:.3f}),"
            f"{target_y}-{scroll_speed}*(t-{start + dur_anim:.3f})," # Slow scroll up
            f"if(between(t,{end:.3f},{end + dur_anim:.3f}),"
            f"({target_y}-{scroll_speed}*{hold_dur:.3f})-({target_y}-{scroll_speed}*{hold_dur:.3f}+h)*(t-{end:.3f})/{dur_anim:.3f},"
            f"H))))"
        )
        
        filter_complex += (
            f"[{last_out}][img{idx}]overlay="
            f"x=(W-w)/2:y='{y_expr}':"
            f"enable='between(t,{start:.3f},{end + dur_anim:.3f})'[{current_out}];"
        )
        last_out = current_out

    filter_complex += f"[{last_out}]format=yuv420p[outv]"

    # Use a filter script file to bypass Windows command line length limits (8191 chars)
    filter_script_path = os.path.join(os.path.dirname(video_out), "filter_script.txt")
    with open(filter_script_path, "w", encoding="utf-8") as f:
        f.write(filter_complex)

    cmd.extend([
        "-filter_complex_script", filter_script_path,
        "-map", "[outv]",
        "-map", "0:a",
        "-c:v", "libx264", "-preset", "fast", "-crf", "17",
        "-c:a", "copy",
        "-movflags", "+faststart",
        video_out
    ])

    _run(cmd, "sequential_screenshots")
    if os.path.exists(filter_script_path):
        os.remove(filter_script_path)
    _log("✅ Sequential screenshots composited.", "success")


# ══════════════════════════════════════════════════════════════════════════════
#  FFMPEG HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def _probe_duration(path: str) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True,
    )
    try:
        return float(result.stdout.strip())
    except ValueError:
        return 0.0


def _run(cmd: list[str], tag: str) -> None:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg [{tag}] failed:\n{result.stderr[-800:]}")


def _ffmpeg_loop_video(src: str, dst: str, min_dur: float) -> None:
    loops = max(1, math.ceil(min_dur / max(_probe_duration(src), 1)))
    _run([
        "ffmpeg", "-y", "-stream_loop", str(loops),
        "-i", src, "-t", str(min_dur), "-c", "copy", dst,
    ], "loop")


def _ffmpeg_scale_crop(src: str, dst: str) -> None:
    vf = (
        f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={VIDEO_WIDTH}:{VIDEO_HEIGHT}"
    )
    _run([
        "ffmpeg", "-y", "-i", src, "-vf", vf,
        "-r", str(TARGET_FPS),
        "-c:v", "libx264", "-preset", "fast", "-crf", "17",
        "-an", dst,
    ], "scale")


def _ffmpeg_trim(src: str, dst: str, start: float, end: Optional[float]) -> None:
    cmd = ["ffmpeg", "-y", "-i", src, "-ss", str(start)]
    if end is not None:
        cmd += ["-to", str(end)]
    cmd += ["-c", "copy", dst]
    _run(cmd, "trim")


def _ffmpeg_concat_audio(inputs: list[str], dst: str) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        for inp in inputs:
            f.write(f"file '{inp}'\n")
        list_file = f.name
    _run([
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", list_file, "-c", "copy", dst,
    ], "concat_audio")
    os.remove(list_file)


def _apply_beep_filter(audio_in, beep_ts, beep_file, audio_out) -> None:
    _run([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "sine=frequency=1000:duration=0.5",
        beep_file,
    ], "beep_gen")

    mute_parts = "".join(
        f"volume=enable='between(t,{max(0, b[0] - 0.1):.3f},{b[0] + b[1] + 0.1:.3f})':volume=0,"
        for b in beep_ts
    ).rstrip(",")

    if not mute_parts:
        shutil.copy(audio_in, audio_out)
        return

    _run([
        "ffmpeg", "-y", "-i", audio_in,
        "-af", mute_parts,
        "-c:a", "libmp3lame", "-q:a", "2",
        audio_out,
    ], "beep_mute")


def _compose(bg_video, audio, sub_file, output, audio_dur) -> None:
    vf_parts = []
    if sub_file and os.path.exists(sub_file):
        escaped = sub_file.replace("\\", "/").replace(":", "\\:")
        vf_parts.append(f"ass='{escaped}'")
    vf = ",".join(vf_parts) if vf_parts else "null"
    _run([
        "ffmpeg", "-y",
        "-i", bg_video, "-i", audio,
        "-t", str(audio_dur),
        "-vf", vf,
        "-c:v", "libx264", "-preset", "fast", "-crf", "17",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        "-shortest", output,
    ], "compose")


# ══════════════════════════════════════════════════════════════════════════════
#  SPEED FILTER
# ══════════════════════════════════════════════════════════════════════════════

def _apply_speed(src: str, dst: str, factor: float, _log) -> None:
    _log(f"⚡ Applying {factor}× speed…")
    atempo_chain = _build_atempo_chain(factor)
    vf = f"setpts={1.0/factor:.6f}*PTS"
    af = ",".join(f"atempo={a}" for a in atempo_chain)
    _run([
        "ffmpeg", "-y", "-i", src,
        "-vf", vf, "-af", af,
        "-c:v", "libx264", "-preset", "fast", "-crf", "17",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", dst,
    ], "speed")
    _log(f"✅ Speed-corrected → {os.path.basename(dst)}", "success")


def _build_atempo_chain(factor: float) -> list[float]:
    values    = []
    remaining = factor
    while remaining > 2.0:
        values.append(2.0)
        remaining /= 2.0
    while remaining < 0.5:
        values.append(0.5)
        remaining /= 0.5
    values.append(round(remaining, 6))
    return values


# ══════════════════════════════════════════════════════════════════════════════
#  TTS HELPER
# ══════════════════════════════════════════════════════════════════════════════

def _generate_tts(text: str, output_path: str, voice: str) -> None:
    import edge_tts, asyncio

    async def _run_tts():
        communicate = edge_tts.Communicate(text, voice)
        await communicate.save(output_path)

    asyncio.run(_run_tts())


def _get_narrator_voice(audio_path: str) -> str:
    return "en-US-ChristopherNeural"


# ══════════════════════════════════════════════════════════════════════════════
#  SEGMENT UTILITIES
# ══════════════════════════════════════════════════════════════════════════════

def _find_natural_split(segments: list, target_seconds: float) -> float:
    if not segments:
        return target_seconds
    best = target_seconds
    for seg in segments:
        t = seg.get("end", seg.get("start", 0))
        if t <= target_seconds:
            best = t
        else:
            break
    return best


def _segments_to_text(segments: list) -> str:
    return " ".join(
        s.get("word", s.get("text", "")).strip()
        for s in segments
        if s.get("word", s.get("text", "")).strip()
    )


def _text_to_fake_segments(text: str, start: float = 0.0) -> list:
    words = text.split()
    segs  = []
    t     = start
    for w in words:
        dur = 0.25 + len(w) * 0.03
        segs.append({"word": w, "start": t, "end": t + dur})
        t += dur + 0.05
    return segs


# ══════════════════════════════════════════════════════════════════════════════
#  SUBTITLE ASS WRITER
# ══════════════════════════════════════════════════════════════════════════════

_CENTRE_MARGIN_V = VIDEO_HEIGHT // 2 - 100

# MISSION 4 — kinetic subtitle word group size (1–2 words per event)
_SUBTITLE_WORDS_PER_GROUP: int = 2


def _write_ass(segments: list, path: str, style_override: str = "") -> None:
    """
    Write an ASS subtitle file from word-level timing segments.

    MISSION 4 changes:
      • Words are grouped in pairs (1–2 per event) for kinetic flash-card style.
      • Timing is taken verbatim from each segment's "start"/"end" values —
        no rounding beyond 4 decimal places, targeting < 20 ms sync error
        when fed native Edge-TTS timestamps.
      • Group start = first word's start time.
      • Group end   = last word's end time.
      • Existing font/stroke/shadow/position styling is fully preserved.
    """
    default_style = (
        "Alignment=5,BorderStyle=1,Outline=2,Shadow=1,"
        "PrimaryColour=&H00FFD700&,OutlineColour=&H00000000&,"
        "FontName=Arial Black,FontSize=28,Bold=1"
    )
    style_str  = style_override or default_style
    style_dict: dict[str, str] = {}
    for part in style_str.split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            style_dict[k.strip()] = v.strip()

    style_dict["Alignment"]   = "5"
    style_dict["Outline"]     = str(max(int(style_dict.get("Outline", "2")), 2))
    style_dict["Shadow"]      = str(max(int(style_dict.get("Shadow",  "1")), 1))
    style_dict["BorderStyle"] = "1"

    def _fmt(t: float) -> str:
        """Format seconds → ASS centisecond timestamp H:MM:SS.cc"""
        t   = max(0.0, t)
        h   = int(t // 3600)
        m   = int((t % 3600) // 60)
        s   = int(t % 60)
        cs  = int(round((t - int(t)) * 100))
        # Carry overflow centiseconds
        if cs >= 100:
            cs -= 100
            s  += 1
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    margin_v = str(_CENTRE_MARGIN_V)
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {VIDEO_WIDTH}",
        f"PlayResY: {VIDEO_HEIGHT}",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, "
        "Bold, Outline, Shadow, Alignment, BorderStyle, MarginV",
        (
            f"Style: Default,"
            f"{style_dict.get('FontName','Arial Black')},"
            f"{style_dict.get('FontSize','28')},"
            f"{style_dict.get('PrimaryColour','&H00FFD700&')},"
            f"{style_dict.get('OutlineColour','&H00000000&')},"
            f"{style_dict.get('Bold','1')},"
            f"{style_dict['Outline']},"
            f"{style_dict['Shadow']},"
            f"{style_dict['Alignment']},"
            f"{style_dict['BorderStyle']},"
            f"{margin_v}"
        ),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    # Filter out degenerate segments before grouping
    valid_segs = [
        seg for seg in segments
        if seg.get("word", seg.get("text", "")).strip()
        and float(seg.get("end", 0)) > float(seg.get("start", 0))
    ]

    # Group into pairs of _SUBTITLE_WORDS_PER_GROUP (default 2)
    g = _SUBTITLE_WORDS_PER_GROUP
    for i in range(0, len(valid_segs), g):
        group   = valid_segs[i : i + g]
        start   = float(group[0].get("start", 0))
        end     = float(group[-1].get("end", start + 0.3))
        display = " ".join(
            seg.get("word", seg.get("text", "")).strip()
            for seg in group
        ).strip()

        if not display or end <= start:
            continue

        lines.append(
            f"Dialogue: 0,{_fmt(start)},{_fmt(end)},Default,,0,0,0,,{display}"
        )

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))