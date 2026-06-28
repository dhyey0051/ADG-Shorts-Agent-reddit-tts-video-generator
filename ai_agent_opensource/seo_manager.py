"""
seo_manager.py — ADG PRODUCTION
The Heart Algorithm: AI-powered SEO metadata generator.

Generates:
  • Hook title  (<60 chars, engagement-optimised)
  • 6 trending hashtags + mandatory #redditstories #storytime appended

Model: llama-3.1-8b-instant (Groq)
"""

from __future__ import annotations

import os
import re
import json
import requests
from loguru import logger

# ── Constants ─────────────────────────────────────────────────────────────────
GROQ_MODEL   = "llama-3.1-8b-instant"
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
MANDATORY_TAGS = ["#redditstories", "#storytime"]
MAX_TITLE_LEN  = 60


# ── Internal Groq caller ──────────────────────────────────────────────────────

def _groq_json_call(system_prompt: str, user_prompt: str, api_key: str) -> dict | None:
    """
    Calls Groq and expects a strict JSON response.
    Returns parsed dict or None on failure.
    """
    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": GROQ_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_prompt},
        ],
        "max_tokens":  256,
        "temperature": 0.8,
    }

    try:
        resp = requests.post(GROQ_API_URL, headers=headers, json=payload, timeout=20)
        resp.raise_for_status()
        raw = resp.json()["choices"][0]["message"]["content"].strip()
        # Strip markdown code fences if model wraps response
        raw = re.sub(r"```(?:json)?", "", raw).strip().rstrip("```").strip()
        return json.loads(raw)

    except json.JSONDecodeError as je:
        logger.warning(f"SEO: JSON parse failed — {je} | raw={raw[:120]}")
        return None
    except requests.exceptions.HTTPError as he:
        logger.error(f"SEO Groq HTTP error: {he}")
        return None
    except Exception as exc:
        logger.error(f"SEO Groq unexpected error: {exc}")
        return None


# ── Title Generator ───────────────────────────────────────────────────────────

def _generate_title(script_text: str, api_key: str) -> str:
    system = (
        "You are a viral short-form video title specialist. "
        "Your titles are shocking, emotionally charged, and optimised for TikTok/YouTube Shorts. "
        "Always respond with ONLY a raw JSON object — no markdown, no preamble. "
        'Example: {"title": "He faked his death to avoid child support"}'
    )
    user = (
        f"Generate ONE hook title under {MAX_TITLE_LEN} characters for this script. "
        "Make it impossible to scroll past.\n\n"
        f"SCRIPT:\n{script_text[:1500]}"
    )

    result = _groq_json_call(system, user, api_key)
    if result and isinstance(result.get("title"), str):
        title = result["title"].strip().strip('"')
        if len(title) <= MAX_TITLE_LEN and len(title) > 5:
            logger.success(f"SEO title generated: {title}")
            return title

    # Deterministic fallback: extract first sentence, hard-truncate
    fallback = re.split(r"[.!?]", script_text.strip())[0].strip()
    fallback = fallback[:MAX_TITLE_LEN].rstrip()
    logger.warning(f"SEO title fallback used: {fallback}")
    return fallback


# ── Hashtag Generator ─────────────────────────────────────────────────────────

def _generate_hashtags(script_text: str, api_key: str, bg_category: str = "") -> list[str]:
    system = (
        "You are a social media SEO expert specialising in TikTok and YouTube Shorts. "
        "You only output raw JSON — no markdown, no explanation. "
        'Example: {"hashtags": ["#AITAH", "#relationship", "#drama", "#viral", "#reddit", "#storytime"]}'
    )
    user = (
        "Analyse this script and return exactly 15 trending, relevant hashtags as a JSON array. "
        "Hashtags must start with #. Prioritise discoverability and trending topics. "
    )
    if bg_category:
        user += f"Crucially, make sure at least 3-4 hashtags relate to the background visual style: '{bg_category}' (e.g. if it's minecraft, use #minecraft #gaming etc).\n\n"
    user += f"SCRIPT:\n{script_text[:1500]}"

    result = _groq_json_call(system, user, api_key)
    tags: list[str] = []

    if result and isinstance(result.get("hashtags"), list):
        raw_tags = result["hashtags"]
        for tag in raw_tags:
            tag = str(tag).strip()
            if not tag.startswith("#"):
                tag = f"#{tag}"
            # Sanitise: alphanumeric + underscore only inside tag
            tag = "#" + re.sub(r"[^\w]", "", tag[1:])
            if tag and tag != "#" and tag not in MANDATORY_TAGS:
                tags.append(tag)
            if len(tags) == 15:
                break

    if len(tags) < 15:
        logger.warning(f"SEO: only {len(tags)} hashtags returned, padding with defaults.")
        defaults = ["#AITAH", "#AmITheAsshole", "#redditdrama", "#viral", "#storytime", "#fyp", "#reddit", "#drama", "#trueoffmychest", "#story", "#tiktok", "#youtube", "#shorts", "#foryou", "#foryoupage"]
        for d in defaults:
            if d not in tags and len(tags) < 15:
                tags.append(d)

    # Append mandatory tags (deduped)
    for mt in MANDATORY_TAGS:
        if mt not in tags:
            tags.append(mt)

    logger.success(f"SEO hashtags: {' '.join(tags)}")
    return tags


# ── Public API ────────────────────────────────────────────────────────────────

def generate_metadata(
    script_text: str,
    manual_title: str | None = None,
    api_key: str | None = None,
    bg_category: str = "",
) -> dict:
    """
    Generate SEO metadata for a video.

    Args:
        script_text:  The finalised TTS script.
        manual_title: If provided, skip AI title generation and use this directly.
        api_key:      Groq API key. Falls back to GROQ_API_KEY env var.

    Returns:
        {
            "title":     str,          # <60 chars hook title
            "hashtags":  list[str],    # 8 hashtags (6 AI + 2 mandatory)
            "caption":   str,          # title + hashtags joined for upload
        }
    """
    resolved_key = api_key or os.getenv("GROQ_API_KEY", "")

    if not script_text or len(script_text.strip()) < 20:
        logger.error("SEO: script_text is empty or too short.")
        return {"title": "Story Time", "hashtags": MANDATORY_TAGS, "caption": "Story Time " + " ".join(MANDATORY_TAGS)}

    # ── Title ──────────────────────────────────────────────────────────────
    if manual_title and len(manual_title.strip()) >= 3:
        title = manual_title.strip()[:MAX_TITLE_LEN]
        logger.info(f"SEO: using manual title: {title}")
    elif resolved_key:
        title = _generate_title(script_text, resolved_key)
    else:
        logger.warning("SEO: no API key — using fallback title.")
        title = re.split(r"[.!?]", script_text.strip())[0].strip()[:MAX_TITLE_LEN]

    # ── Hashtags ───────────────────────────────────────────────────────────
    if resolved_key:
        hashtags = _generate_hashtags(script_text, resolved_key, bg_category)
    else:
        logger.warning("SEO: no API key — using default hashtags.")
        hashtags = ["#AITAH", "#reddit", "#viral", "#drama", "#fyp", "#storytime", "#tiktok", "#youtube", "#shorts", "#foryou", "#foryoupage", "#AmITheAsshole", "#redditdrama", "#trueoffmychest", "#story"] + MANDATORY_TAGS

    caption = f"{title}\n\n{' '.join(hashtags)}"

    return {
        "title":    title,
        "hashtags": hashtags,
        "caption":  caption,
    }
