"""
progressive_card_maker.py — ADG PRODUCTION  v1.0  (PROGRESSIVE THREAD)

Generates a viral Twitter/X-style "Progressive Thread" overlay where the
title appears first, then each line of the script unlocks line-by-line in
sync with the narrator's voice.

Public entry point:
    build_progressive_cards(title, script, word_timestamps, tmp_dir,
                            card_px_w=..., channel_name=..., pfp_b64=...)
      → list[tuple[str, float, float]]
        Each tuple = (png_path, start_time, end_time) on the ORIGINAL
        (un-sped) audio timeline.  video_manager applies the 1.25x speed
        AFTER compositing, so timestamps here are raw.

Image 0 = author + title only.
Image 1 = title + line 1.
Image 2 = title + line 1 + line 2 ...  (cumulative unlock)
"""

from __future__ import annotations

import base64
import math
import os
import re
from typing import Optional

from loguru import logger


# ── Tunables ─────────────────────────────────────────────────────────────────

# Roughly how many words make up one "line" of the unlocking thread.
# Lines are first split on sentence boundaries, then long sentences are
# wrapped to at most _MAX_WORDS_PER_LINE so no single unlock dumps a wall
# of text on screen.
_MAX_WORDS_PER_LINE = 7
_MIN_WORDS_PER_LINE = 3


# ═════════════════════════════════════════════════════════════════════════
#  WORD-TIMESTAMP → LINE GROUPING
# ═════════════════════════════════════════════════════════════════════════

def _normalize_word(seg: dict) -> str:
    return str(seg.get("word", seg.get("text", ""))).strip()


def _group_words_into_lines(word_timestamps: list) -> list[dict]:
    """
    Group word-level timestamps into sentence/line dicts:
        {"text": str, "start": float, "end": float}

    Strategy:
      1. Walk words in order, accumulating into the current line.
      2. Break the line when we hit sentence-ending punctuation
         (. ! ?) OR when the line reaches _MAX_WORDS_PER_LINE.
      3. Avoid orphan lines shorter than _MIN_WORDS_PER_LINE by merging
         them forward unless they end on hard punctuation.
    """
    valid = [
        s for s in (word_timestamps or [])
        if _normalize_word(s)
        and float(s.get("end", 0)) >= float(s.get("start", 0))
    ]
    if not valid:
        return []

    lines: list[dict] = []
    cur_words: list[str] = []
    cur_start: Optional[float] = None
    cur_end: float = 0.0

    def _flush():
        nonlocal cur_words, cur_start, cur_end
        if cur_words and cur_start is not None:
            lines.append({
                "text":  " ".join(cur_words).strip(),
                "start": float(cur_start),
                "end":   float(cur_end),
            })
        cur_words = []
        cur_start = None
        cur_end = 0.0

    for seg in valid:
        w = _normalize_word(seg)
        if cur_start is None:
            cur_start = float(seg.get("start", 0))
        cur_words.append(w)
        cur_end = float(seg.get("end", cur_start))

        ends_sentence = bool(re.search(r"[.!?]['\"]?$", w))
        too_long = len(cur_words) >= _MAX_WORDS_PER_LINE

        if (ends_sentence and len(cur_words) >= _MIN_WORDS_PER_LINE) or too_long:
            _flush()

    _flush()

    # Merge any trailing orphan that is too short into the previous line.
    if len(lines) >= 2 and len(lines[-1]["text"].split()) < _MIN_WORDS_PER_LINE:
        tail = lines.pop()
        lines[-1]["text"] = (lines[-1]["text"] + " " + tail["text"]).strip()
        lines[-1]["end"] = tail["end"]

    return lines


# ═════════════════════════════════════════════════════════════════════════
#  HTML / CSS — modern dark-mode thread card
# ═════════════════════════════════════════════════════════════════════════

def _esc(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _build_thread_html(
    title:        str,
    author:       str,
    visible_lines: list[str],
    pfp_b64:      str,
    card_px_w:    int,
) -> str:
    """
    Render one frame of the progressive thread: the header + title are always
    shown; `visible_lines` are the body lines unlocked so far.
    """
    verified_svg = (
        '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" '
        'xmlns="http://www.w3.org/2000/svg" style="vertical-align:middle;margin-left:6px">'
        '<path d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" '
        'stroke="#1d9bf0" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
        '<circle cx="12" cy="12" r="11" fill="#1d9bf0" opacity="0.15"/>'
        '</svg>'
    )

    if pfp_b64:
        avatar_style = (
            f'background-image:url("data:image/png;base64,{pfp_b64}");'
            'background-size:cover;background-position:center;'
        )
    else:
        avatar_style = "background:radial-gradient(circle at 35% 35%,#1d9bf0,#0a5ca8);"

    handle = "@" + (re.sub(r"[^A-Za-z0-9_]", "", author).lower()[:15] or "redditor")

    body_html = "".join(
        f'<div class="line">{_esc(line)}</div>'
        for line in visible_lines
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
    font-family: -apple-system, 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
  }}

  .card {{
    width: {card_px_w}px;
    max-width: {card_px_w}px;
    max-height: 700px;           /* Match slideshow max-height */
    overflow: hidden;
    background: #15202b;              /* modern dark-mode (Twitter dim) */
    border-radius: 24px;             /* rounded corners */
    box-shadow: 0 18px 70px rgba(0,0,0,0.85), 0 4px 14px rgba(0,0,0,0.6);
    padding: 22px 25px 20px 25px;
    border: 1px solid #22303c;
    box-sizing: border-box;
  }}

  /* Header */
  .header {{
    display: flex;
    align-items: center;
    gap: 9px;
    margin-bottom: 14px;
  }}
  .avatar {{
    width: 39px; height: 39px;
    border-radius: 50%;
    {avatar_style}
    flex-shrink: 0;
    border: 1px solid #38444d;
  }}
  .id-block {{ display:flex; flex-direction:column; justify-content:center; }}
  .author {{
    font-size: 17px;
    font-weight: 800;
    color: #e7e9ea;
    display: flex;
    align-items: center;
    line-height: 1.1;
  }}
  .handle {{
    font-size: 12px;
    color: #71767b;
    margin-top: 3px;
  }}

  /* Title / question */
  .title {{
    font-size: 21px;
    font-weight: 800;
    color: #ffffff;
    line-height: 1.32;
    letter-spacing: 0.2px;
    margin-bottom: 14px;
    word-break: break-word;
    overflow-wrap: break-word;
  }}

  /* Unlocking body lines */
  .body {{ display:flex; flex-direction:column; gap:10px; }}
  .line {{
    font-size: 19px;
    font-weight: 500;
    color: #d9d9d9;
    line-height: 1.4;
    word-break: break-word;
    overflow-wrap: break-word;
  }}
  /* Newest line gets a subtle accent so the eye tracks the unlock */
  .line:last-child {{ color: #ffffff; }}

  /* Footer engagement row */
  .footer {{
    display: flex;
    align-items: center;
    gap: 22px;
    border-top: 1px solid #22303c;
    margin-top: 17px;
    padding-top: 12px;
    color: #71767b;
    font-size: 12px;
    font-weight: 600;
  }}
  .footer-item {{ display:flex; align-items:center; gap:8px; }}
</style>
</head>
<body>
<div class="card" id="card">
  <div class="header">
    <div class="avatar"></div>
    <div class="id-block">
      <div class="author">{_esc(author)}{verified_svg}</div>
      <div class="handle">{_esc(handle)}</div>
    </div>
  </div>

  <div class="title">{_esc(title)}</div>

  <div class="body">
    {body_html}
  </div>

  <div class="footer">
    <div class="footer-item">💬 99+</div>
    <div class="footer-item">🔁 4.2K</div>
    <div class="footer-item">❤️ 38K</div>
  </div>
</div>
</body>
</html>"""
    return html


# ═════════════════════════════════════════════════════════════════════════
#  PLAYWRIGHT — render cumulative PNG frames
# ═════════════════════════════════════════════════════════════════════════

def build_progressive_cards(
    title:           str,
    script:          str,
    word_timestamps: list,
    tmp_dir:         str,
    *,
    card_px_w:       int = 550,          # Match slideshow comment width (550px)
    channel_name:    str = "",
    pfp_b64:         str = "",
) -> list[tuple[str, float, float]]:
    """
    Render the progressive thread as a sequence of transparent PNGs.

    Returns: [(png_path, start_time, end_time), ...] on the ORIGINAL
             (un-sped) audio timeline.  video_manager applies the 1.25x
             speed AFTER compositing, so timestamps here are raw.

    Image 0 spans from t=0 until the first body line begins (title reveal).
    Image i spans from line i's start until line (i+1)'s start (or audio end).
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is not installed. Run: pip install playwright && "
            "playwright install chromium"
        ) from exc

    author = channel_name or os.environ.get("ADG_CHANNEL", "RedditLab")

    # Pull PFP from env if not supplied (mirrors video_manager behaviour).
    if not pfp_b64:
        pfp_path = os.environ.get("ADG_PFP", "")
        if pfp_path and os.path.isfile(pfp_path):
            try:
                with open(pfp_path, "rb") as fh:
                    pfp_b64 = base64.b64encode(fh.read()).decode()
            except OSError as exc:
                logger.warning(f"ADG_PFP read failed ({pfp_path}): {exc}")

    lines = _group_words_into_lines(word_timestamps)
    if not lines:
        logger.warning(
            "Progressive: no usable word timestamps — caller should fall back "
            "to the classic card."
        )
        return []

    # Build the (start, end) window + cumulative visible-line list per frame.
    # Frame 0: title only, from t=0 → first line start.
    # Frame k (1..N): lines[0..k-1] visible, from lines[k-1].start →
    #                 lines[k].start (or last line end for the final frame).
    audio_end = max(float(l["end"]) for l in lines)

    frames_spec: list[tuple[list[str], float, float]] = []

    first_start = float(lines[0]["start"])
    if first_start > 0.05:
        frames_spec.append(([], 0.0, first_start))   # title-only intro card

    for i, line in enumerate(lines):
        visible = [l["text"] for l in lines[max(0, i - 2):i + 1]]
        start = float(line["start"])
        end = float(lines[i + 1]["start"]) if i + 1 < len(lines) else audio_end
        if end <= start:
            end = start + 0.20
        frames_spec.append((visible, start, end))

    os.makedirs(tmp_dir, exist_ok=True)
    results: list[tuple[str, float, float]] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            args=["--no-sandbox", "--disable-gpu", "--disable-setuid-sandbox"],
        )
        ctx = browser.new_context(
            viewport={"width": card_px_w, "height": 1400},
            device_scale_factor=2,
        )
        page = ctx.new_page()

        for idx, (visible_lines, start, end) in enumerate(frames_spec):
            html_src = _build_thread_html(
                title, author, visible_lines, pfp_b64, card_px_w,
            )
            tmp_html = os.path.join(tmp_dir, f"prog_card_{idx:04d}.html")
            with open(tmp_html, "w", encoding="utf-8") as fh:
                fh.write(html_src)

            page.goto(f"file://{os.path.abspath(tmp_html)}")
            page.wait_for_load_state("networkidle")

            raw_h = page.evaluate(
                "document.getElementById('card').getBoundingClientRect().height"
            )
            card_h = int(math.ceil(raw_h)) + 4
            page.set_viewport_size({"width": card_px_w, "height": card_h})

            png_path = os.path.join(tmp_dir, f"prog_card_{idx:04d}.png")
            page.screenshot(
                path=png_path,
                clip={"x": 0, "y": 0, "width": card_px_w, "height": card_h},
                type="png",
                omit_background=True,     # transparent background
            )

            results.append((png_path, float(start), float(end)))

            try:
                os.remove(tmp_html)
            except OSError:
                pass

        browser.close()

    logger.info(f"Progressive: rendered {len(results)} unlock frames.")
    return results


# ═════════════════════════════════════════════════════════════════════════
#  SLIDESHOW CARD DIMENSIONS  (OBJECTIVE 3)
# ═════════════════════════════════════════════════════════════════════════

# Strict width/height bounds applied both in CSS and Playwright viewport.
# Strict width/height bounds applied both in CSS and Playwright viewport.
_SLIDESHOW_W_MIN: int = 400
_SLIDESHOW_W_MAX: int = 600
_SLIDESHOW_H_MIN: int = 100
_SLIDESHOW_H_MAX: int = 700


# ═════════════════════════════════════════════════════════════════════════
#  SLIDESHOW HTML BUILDER  (one card = one narration sentence)
# ═════════════════════════════════════════════════════════════════════════

def _build_slideshow_html(
    sentence:  str,
    author:    str,
    pfp_b64:   str,
    card_px_w: int,
) -> str:
    """
    Render a single Reddit-style dark-mode comment card for one narration
    sentence.  Width is fixed to card_px_w; height is clamped in CSS to
    [_SLIDESHOW_H_MIN, _SLIDESHOW_H_MAX] via min-height / max-height with
    overflow:hidden so Playwright never captures an oversized screenshot.
    """
    verified_svg = (
        '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" '
        'xmlns="http://www.w3.org/2000/svg" style="vertical-align:middle;margin-left:6px">'
        '<path d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" '
        'stroke="#ff4500" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
        '<circle cx="12" cy="12" r="11" fill="#ff4500" opacity="0.15"/>'
        '</svg>'
    )

    if pfp_b64:
        avatar_style = (
            f'background-image:url("data:image/png;base64,{pfp_b64}");'
            'background-size:cover;background-position:center;'
        )
    else:
        avatar_style = "background:radial-gradient(circle at 35% 35%,#ff6314,#c0390b);"

    upvote_svg = (
        '<svg width="18" height="18" viewBox="0 0 24 24" fill="#ff4500">'
        '<path d="M12 2L2 14h7v8h6v-8h7L12 2z"/></svg>'
    )
    comment_svg = (
        '<svg width="18" height="18" viewBox="0 0 24 24" fill="#818384">'
        '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>'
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
    font-family: -apple-system, 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
  }}

  /* ── Card shell — strict dimension bounds (OBJECTIVE 3) ── */
  .card {{
    width: {card_px_w}px;
    max-width: {card_px_w}px;
    /* Height: clamped between SLIDESHOW_H_MIN and SLIDESHOW_H_MAX in CSS */
    min-height: {_SLIDESHOW_H_MIN}px;
    max-height: {_SLIDESHOW_H_MAX}px;
    overflow: hidden;                  /* clamp content that exceeds max-height */
    background: #1A1A1B;
    border-radius: 4px;
    box-shadow: 0 4px 16px rgba(0,0,0,0.4);
    padding: 12px 16px;
    border: 1px solid #343536;
    box-sizing: border-box;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}

  /* ── Header ── */
  .header {{
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 10px;
    flex-shrink: 0;
  }}
  .avatar {{
    width: 28px; height: 28px;
    border-radius: 50%;
    {avatar_style}
    border: 2px solid transparent;
    flex-shrink: 0;
  }}
  .id-block {{ display:flex; align-items:center; gap:6px; flex-direction:row; }}
  .author {{
    font-size: 14px;
    font-weight: 700;
    color: #D7DADC;
    display: flex;
    align-items: center;
    line-height: 1.2;
  }}
  .time {{
    color: #818384;
    font-size: 12px;
    font-weight: 400;
    margin-left: 4px;
  }}
  .handle {{
    font-size: 12px;
    color: #818384;
    margin-top: 0px;
  }}

  /* ── Sentence body ── */
  .body {{
    font-size: 16px;
    font-weight: 400;
    color: #D7DADC;
    line-height: 1.4;
    letter-spacing: 0px;
    word-break: break-word;
    overflow-wrap: break-word;
    /* Clamp to 15 lines max before overflow:hidden takes over */
    display: -webkit-box;
    -webkit-line-clamp: 15;
    -webkit-box-orient: vertical;
    overflow: hidden;
    flex-grow: 1;
    margin-bottom: 12px;
  }}

  /* ── Footer ── */
  .footer {{
    display: flex;
    align-items: center;
    gap: 16px;
    border-top: none;
    padding-top: 4px;
    flex-shrink: 0;
  }}
  .footer-item {{
    display: flex;
    align-items: center;
    gap: 4px;
    font-size: 12px;
    color: #818384;
    font-weight: 700;
  }}
</style>
</head>
<body>
<div class="card" id="card">
  <div class="header">
    <div class="avatar"></div>
    <div class="id-block">
      <div class="author">{_esc(author)}{verified_svg} <span class="time">· 4 hr. ago</span></div>
    </div>
  </div>

  <div class="body">{_esc(sentence)}</div>

  <div class="footer">
    <div class="footer-item">{upvote_svg} 99+</div>
    <div class="footer-item">{comment_svg} 99+</div>
  </div>
</div>
</body>
</html>"""
    return html


# ═════════════════════════════════════════════════════════════════════════
#  PUBLIC ENTRY POINT — SLIDESHOW  (OBJECTIVES 2, 3, 4)
# ═════════════════════════════════════════════════════════════════════════

def build_slideshow_cards(
    title:           str,
    script:          str,
    word_timestamps: list,
    tmp_dir:         str,
    *,
    card_px_w:       int = 970,
    channel_name:    str = "",
    pfp_b64:         str = "",
) -> list[tuple[str, float, float]]:
    """
    Render one Reddit comment card per narration sentence (slideshow style).

    Each card displays exactly one sentence and is visible for the duration
    that sentence is being narrated.

    Returns: [(png_path, start_time, end_time), ...] on the ORIGINAL
             (un-sped) audio timeline — identical contract to
             build_progressive_cards().

    Card dimensions are strictly bounded:
        Width:  clamped to [_SLIDESHOW_W_MIN, _SLIDESHOW_W_MAX]
        Height: clamped to [_SLIDESHOW_H_MIN, _SLIDESHOW_H_MAX]
    Both CSS and Playwright viewport enforce these bounds.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is not installed. Run: pip install playwright && "
            "playwright install chromium"
        ) from exc

    # ── Clamp requested width to valid range (OBJECTIVE 3) ────────────────
    card_px_w = 550

    author = channel_name or os.environ.get("ADG_CHANNEL", "RedditLab")

    # Pull PFP from env if not supplied (mirrors build_progressive_cards).
    if not pfp_b64:
        pfp_path = os.environ.get("ADG_PFP", "")
        if pfp_path and os.path.isfile(pfp_path):
            try:
                with open(pfp_path, "rb") as fh:
                    pfp_b64 = base64.b64encode(fh.read()).decode()
            except OSError as exc:
                logger.warning(f"ADG_PFP read failed ({pfp_path}): {exc}")

    # Reuse existing grouping logic — each "line" becomes one slide card.
    lines = _group_words_into_lines(word_timestamps)
    if not lines:
        logger.warning(
            "Slideshow: no usable word timestamps — caller should fall back "
            "to the classic card."
        )
        return []

    os.makedirs(tmp_dir, exist_ok=True)
    results: list[tuple[str, float, float]] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            args=["--no-sandbox", "--disable-gpu", "--disable-setuid-sandbox"],
        )
        # Viewport width = card_px_w; height starts at max allowed — Playwright
        # will be re-sized per card after measuring actual content height.
        ctx = browser.new_context(
            viewport={"width": card_px_w, "height": _SLIDESHOW_H_MAX},
            device_scale_factor=2,
        )
        page = ctx.new_page()

        for idx, line in enumerate(lines):
            sentence  = line["text"]
            start     = float(line["start"])
            
            if idx + 1 < len(lines):
                next_start = float(lines[idx + 1]["start"])
                end = next_start - 0.1
            else:
                end = float(line["end"])
                if end <= start:
                    end = start + 0.20

            html_src = _build_slideshow_html(sentence, author, pfp_b64, card_px_w)

            tmp_html = os.path.join(tmp_dir, f"slide_card_{idx:04d}.html")
            try:
                with open(tmp_html, "w", encoding="utf-8") as fh:
                    fh.write(html_src)

                page.goto(f"file://{os.path.abspath(tmp_html)}")
                page.wait_for_load_state("networkidle")

                # Measure actual rendered card height and clamp it.
                raw_h = page.evaluate(
                    "document.getElementById('card').getBoundingClientRect().height"
                )
                card_h = int(math.ceil(raw_h)) + 4
                # Enforce OBJECTIVE 3 height bounds in the Playwright viewport.
                card_h = max(_SLIDESHOW_H_MIN, min(_SLIDESHOW_H_MAX, card_h))
                page.set_viewport_size({"width": card_px_w, "height": card_h})

                png_path = os.path.join(tmp_dir, f"slide_card_{idx:04d}.png")
                page.screenshot(
                    path=png_path,
                    clip={"x": 0, "y": 0, "width": card_px_w, "height": card_h},
                    type="png",
                    omit_background=True,
                )

                results.append((png_path, start, end))

            except Exception as exc:
                logger.warning(
                    f"Slideshow: frame {idx} render failed ({exc!r}) — skipping."
                )
            finally:
                try:
                    os.remove(tmp_html)
                except OSError:
                    pass

        browser.close()

    logger.info(f"Slideshow: rendered {len(results)} slide frames.")
    logger.info(f"Slideshow: rendered {len(results)} slide frames.")
    return results


# ═════════════════════════════════════════════════════════════════════════
#  SCROLLING THREAD GENERATOR (FOR SLIDESHOW)
# ═════════════════════════════════════════════════════════════════════════

def _build_scrolling_thread_html(
    title:        str,
    author:       str,
    visible_lines: list[str],
    pfp_b64:      str,
    card_px_w:    int,
) -> str:
    verified_svg = (
        '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" '
        'xmlns="http://www.w3.org/2000/svg" style="vertical-align:middle;margin-left:6px">'
        '<path d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" '
        'stroke="#1d9bf0" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
        '<circle cx="12" cy="12" r="11" fill="#1d9bf0" opacity="0.15"/>'
        '</svg>'
    )

    if pfp_b64:
        avatar_style = (
            f'background-image:url("data:image/png;base64,{pfp_b64}");'
            'background-size:cover;background-position:center;'
        )
    else:
        avatar_style = "background:radial-gradient(circle at 35% 35%,#1d9bf0,#0a5ca8);"

    handle = "@" + (re.sub(r"[^A-Za-z0-9_]", "", author).lower()[:15] or "redditor")

    body_html = "".join(
        f'<div class="line">{_esc(line)}</div>'
        for line in visible_lines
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
    font-family: -apple-system, 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
  }}

  .container {{
    display: flex;
    flex-direction: column;
    gap: 15px;
    width: {card_px_w}px;
  }}

  .card {{
    width: {card_px_w}px;
    background: #15202b;              /* modern dark-mode (Twitter dim) */
    border-radius: 24px;             /* rounded corners */
    box-shadow: 0 18px 70px rgba(0,0,0,0.85), 0 4px 14px rgba(0,0,0,0.6);
    padding: 22px 25px 20px 25px;
    border: 1px solid #22303c;
  }}

  /* Header */
  .header {{
    display: flex;
    align-items: center;
    gap: 9px;
    margin-bottom: 14px;
  }}
  .avatar {{
    width: 39px; height: 39px;
    border-radius: 50%;
    {avatar_style}
    flex-shrink: 0;
    border: 1px solid #38444d;
  }}
  .id-block {{ display:flex; flex-direction:column; justify-content:center; }}
  .author {{
    font-size: 17px;
    font-weight: 800;
    color: #e7e9ea;
    display: flex;
    align-items: center;
    line-height: 1.1;
  }}
  .handle {{
    font-size: 12px;
    color: #71767b;
    margin-top: 3px;
  }}

  /* Title / question */
  .title {{
    font-size: 21px;
    font-weight: 800;
    color: #ffffff;
    line-height: 1.32;
    letter-spacing: 0.2px;
    word-break: break-word;
    overflow-wrap: break-word;
  }}

  /* Unlocking body lines */
  .comment-body-wrapper {{
    max-height: 780px;  /* Fixed max height to force scroll */
    overflow: hidden;   /* Hide overflow, JS will scroll to bottom */
    display: flex;
    flex-direction: column;
  }}

  .body {{ display:flex; flex-direction:column; gap:10px; padding-right: 5px; }}
  
  .line {{
    font-size: 19px;
    font-weight: 500;
    color: #d9d9d9;
    line-height: 1.4;
    word-break: break-word;
    overflow-wrap: break-word;
  }}
  /* Newest line gets a subtle accent so the eye tracks the unlock */
  .line:last-child {{ color: #ffffff; }}

</style>
</head>
<body>
<div class="container" id="container">
  
  <!-- Title Card (Always Visible) -->
  <div class="card title-card">
    <div class="header">
      <div class="avatar"></div>
      <div class="id-block">
        <div class="author">{_esc(author)}{verified_svg}</div>
        <div class="handle">{_esc(handle)}</div>
      </div>
    </div>
    <div class="title">{_esc(title)}</div>
  </div>

  <!-- Comment Card (Dynamic Reveal & Scroll) -->
  <div class="card comment-card" style="display: {'block' if visible_lines else 'none'}">
    <div class="header" style="margin-bottom: 10px;">
      <div class="avatar" style="background:radial-gradient(circle at 35% 35%,#ff6314,#c0390b); width: 32px; height: 32px;"></div>
      <div class="id-block">
        <div class="author" style="font-size: 15px;">Response{verified_svg}</div>
        <div class="handle" style="font-size: 11px;">@response</div>
      </div>
    </div>
    
    <div class="comment-body-wrapper" id="scroll-wrapper">
      <div class="body">
        {body_html}
      </div>
    </div>
  </div>

</div>
</body>
</html>"""


def build_scrolling_cards(
    title:           str,
    script:          str,
    word_timestamps: list,
    tmp_dir:         str,
    *,
    card_px_w:       int = 550,
    channel_name:    str = "",
    pfp_b64:         str = "",
) -> list[tuple[str, float, float]]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright not installed.") from exc

    author = channel_name or os.environ.get("ADG_CHANNEL", "RedditLab")

    if not pfp_b64:
        pfp_path = os.environ.get("ADG_PFP", "")
        if pfp_path and os.path.isfile(pfp_path):
            try:
                with open(pfp_path, "rb") as fh:
                    pfp_b64 = base64.b64encode(fh.read()).decode()
            except OSError:
                pass

    lines = _group_words_into_lines(word_timestamps)
    if not lines:
        return []

    audio_end = max(float(l["end"]) for l in lines)
    frames_spec: list[tuple[list[str], float, float]] = []

    first_start = max(0.0, float(lines[0]["start"]) - 0.150)
    if first_start > 0.05:
        frames_spec.append(([], 0.0, first_start))

    for i, line in enumerate(lines):
        # We append all lines so they can overflow and scroll natively
        visible = [l["text"] for l in lines[:i + 1]]
        
        # Apply -150ms offset to sync perfectly with viewer reading time
        start = max(0.0, float(line["start"]) - 0.150)
        end_raw = float(lines[i + 1]["start"]) if i + 1 < len(lines) else audio_end
        end = max(0.0, end_raw - 0.150)
        
        if end <= start:
            end = start + 0.20
        frames_spec.append((visible, start, end))

    os.makedirs(tmp_dir, exist_ok=True)
    results: list[tuple[str, float, float]] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox", "--disable-gpu", "--disable-setuid-sandbox"])
        ctx = browser.new_context(viewport={"width": card_px_w, "height": 1400}, device_scale_factor=2)
        page = ctx.new_page()

        for idx, (visible_lines, start, end) in enumerate(frames_spec):
            html_src = _build_scrolling_thread_html(title, author, visible_lines, pfp_b64, card_px_w)
            tmp_html = os.path.join(tmp_dir, f"scroll_card_{idx:04d}.html")
            with open(tmp_html, "w", encoding="utf-8") as fh:
                fh.write(html_src)

            page.goto(f"file://{os.path.abspath(tmp_html)}")
            page.wait_for_load_state("networkidle")

            # Execute JS to snap the comment wrapper scroll to the absolute bottom 
            page.evaluate("() => { const w = document.getElementById('scroll-wrapper'); if(w) w.scrollTop = w.scrollHeight; }")

            raw_h = page.evaluate("document.getElementById('container').getBoundingClientRect().height")
            card_h = int(math.ceil(raw_h)) + 4
            page.set_viewport_size({"width": card_px_w, "height": card_h})

            png_path = os.path.join(tmp_dir, f"scroll_card_{idx:04d}.png")
            page.screenshot(
                path=png_path,
                clip={"x": 0, "y": 0, "width": card_px_w, "height": card_h},
                type="png",
                omit_background=True,
            )

            results.append((png_path, float(start), float(end)))

            try:
                os.remove(tmp_html)
            except OSError:
                pass

        browser.close()

    logger.info(f"Scrolling: rendered {len(results)} scroll frames.")
    return results