"""
summarizer_groq.py — ADG PRODUCTION
Groq-powered script summariser.

CRITICAL FIX: All calls STRICTLY use `llama-3.1-8b-instant`.
              `llama3-8b-8192` is decommissioned — never referenced here.

PATCH v2: summarize_with_groq() now accepts an optional `system_prompt` kwarg.
          When provided it overrides the default system message and enables
          JSON-object response mode so the caller receives {"hook_sentence",
          "full_script"} directly.
"""

from __future__ import annotations

import os
import re
import requests
from loguru import logger

# ── CANONICAL MODEL STRING — DO NOT CHANGE ────────────────────────────────────
GROQ_MODEL   = "llama-3.1-8b-instant"
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
MAX_TOKENS   = 1024
TEMPERATURE  = 0.75

# ── Default system prompt (used when no system_prompt kwarg is passed) ────────
_DEFAULT_SYSTEM_PROMPT = (
    "You are an expert viral content writer for short-form video platforms. "
    "Always respond with ONLY the finished script — no preamble, "
    "no 'Here is the script:', no markdown, no hashtags."
)

# ── Prompt Templates ──────────────────────────────────────────────────────────
PROMPT_TEMPLATES: dict[str, str] = {
    "moral_dilemma": (
        "You are a viral short-form content writer. Rewrite the Reddit story below "
        "as a gripping 60–90 second monologue. Keep raw emotions, moral tension, and "
        "a cliffhanger ending. No hashtags. No emojis. Plain spoken English only.\n\n"
        "STORY:\n{text}"
    ),
    "entitled_people": (
        "You are a viral content writer. Rewrite the Reddit story below as a punchy, "
        "outrage-inducing 60–90 second script. Highlight the entitlement clearly. "
        "Hook in the first sentence. No hashtags. No emojis.\n\n"
        "STORY:\n{text}"
    ),
    "relationship_drama": (
        "You are a viral short-form content writer. Rewrite the Reddit story below "
        "as an emotionally gripping 60–90 second script. Focus on betrayal, shock, "
        "and relatability. No hashtags. No emojis.\n\n"
        "STORY:\n{text}"
    ),
    "horror": (
        "You are a horror content writer. Rewrite the Reddit story below as a "
        "slow-burn, terrifying 60–90 second narration. Build dread. End on a chill. "
        "No hashtags. No emojis. Plain prose only.\n\n"
        "STORY:\n{text}"
    ),
    "mystery": (
        "You are a mystery content writer. Rewrite the Reddit story below as a "
        "suspenseful 60–90 second monologue. Leave the audience questioning. "
        "No hashtags. No emojis.\n\n"
        "STORY:\n{text}"
    ),
    "deep_dark_secrets": (
        "You are a confessional content writer. Rewrite the Reddit story below as a "
        "raw, intimate 60–90 second first-person script. Make it feel real and heavy. "
        "No hashtags. No emojis.\n\n"
        "STORY:\n{text}"
    ),
    "glitch_in_matrix": (
        "You are a paranormal content writer. Rewrite the Reddit story below as a "
        "mind-bending 60–90 second narration that makes the listener question reality. "
        "No hashtags. No emojis.\n\n"
        "STORY:\n{text}"
    ),
    # Default fallback
    "default": (
        "You are a viral short-form content writer. Rewrite the Reddit story below "
        "as an engaging 60–90 second spoken script. Hook immediately, keep tension, "
        "end with impact. No hashtags. No emojis. Plain spoken English only.\n\n"
        "STORY:\n{text}"
    ),
}


def _build_prompt(text: str, prompt_style: str) -> str:
    template = PROMPT_TEMPLATES.get(prompt_style, PROMPT_TEMPLATES["default"])
    # Truncate source text to avoid context overflow (~3000 chars safe for 8b)
    truncated = text[:3000].strip()
    return template.format(text=truncated)


def _call_groq(
    prompt: str,
    api_key: str,
    system_prompt: str | None = None,   # ← NEW: optional override
) -> str | None:
    """
    Core Groq API call.
    Model is HARDCODED to GROQ_MODEL — never reads from env or caller args.

    Args:
        prompt:        The user-turn message (built from PROMPT_TEMPLATES).
        api_key:       Groq API key.
        system_prompt: If provided, replaces the default system message and
                       enables JSON-object response mode.
    """
    if not api_key or len(api_key.strip()) < 10:
        logger.error("Groq API key is missing or invalid.")
        return None

    # ── Resolve which system message to use ───────────────────────────────────
    resolved_system = system_prompt.strip() if system_prompt else _DEFAULT_SYSTEM_PROMPT

    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Content-Type": "application/json",
    }
    payload = {
        "model":  GROQ_MODEL,          # ← FIXED: llama-3.1-8b-instant always
        "messages": [
            {"role": "system", "content": resolved_system},
            {"role": "user",   "content": prompt},
        ],
        "max_tokens":  MAX_TOKENS,
        "temperature": TEMPERATURE,
    }

    # ── Enable JSON mode when a custom system_prompt is supplied ──────────────
    # The caller (e.g. _adg_runner.py) already instructs the model to return
    # raw JSON; response_format enforces this at the API level.
    if system_prompt:
        payload["response_format"] = {"type": "json_object"}

    try:
        response = requests.post(GROQ_API_URL, headers=headers, json=payload, timeout=30)
        response.raise_for_status()
        data    = response.json()
        content = data["choices"][0]["message"]["content"].strip()
        return content if content else None

    except requests.exceptions.HTTPError as http_err:
        err_body = {}
        try:
            err_body = response.json().get("error", {})
        except Exception:
            pass
        logger.error(f"Groq HTTP error: {http_err} | {err_body.get('message', '')}")
        return None

    except requests.exceptions.Timeout:
        logger.error("Groq API request timed out.")
        return None

    except Exception as exc:
        logger.error(f"Groq unexpected error: {exc}")
        return None


def _post_process(script: str) -> str:
    """Strip any leaked markdown, hashtags, or preamble phrases."""
    # Remove markdown bold/italic
    script = re.sub(r"\*{1,3}(.+?)\*{1,3}", r"\1", script)
    # Remove hashtags
    script = re.sub(r"#\w+", "", script)
    # Remove common AI preamble patterns
    preamble_patterns = [
        r"(?i)^here('s| is) (the |your )?(script|rewrite)[:\s]*",
        r"(?i)^sure[,!]?\s*",
        r"(?i)^okay[,!]?\s*",
    ]
    for pat in preamble_patterns:
        script = re.sub(pat, "", script)
    return script.strip()


def summarize_with_groq(
    text: str,
    prompt_style: str = "default",
    api_key: str | None = None,
    system_prompt: str | None = None,   # ← NEW: fixes TypeError from _adg_runner.py
) -> str | None:
    """
    Public entry point.

    Args:
        text:          Raw Reddit post body.
        prompt_style:  Key from PROMPT_TEMPLATES (e.g. "horror", "moral_dilemma").
        api_key:       Groq API key — passed explicitly from session state,
                       falls back to GROQ_API_KEY env var for CLI use.
        system_prompt: Optional override for the system message sent to Groq.
                       When supplied the API is called in JSON-object mode, so
                       the returned string will be a raw JSON payload (e.g.
                       '{"hook_sentence": "...", "full_script": "..."}').
                       The caller is responsible for json.loads() on the result.
                       When omitted, behaviour is identical to the original.

    Returns:
        - If system_prompt is None : cleaned plain-text script string, or None.
        - If system_prompt is given: raw JSON string (unparsed), or None.
          (_adg_runner.py already calls json.loads() on the return value.)
    """
    resolved_key = api_key or os.getenv("GROQ_API_KEY", "")
    if not resolved_key:
        logger.error("No Groq API key provided. Aborting.")
        return None

    if not text or len(text.strip()) < 50:
        logger.error("Input text too short to summarise.")
        return None

    prompt = _build_prompt(text, prompt_style)
    logger.info(
        f"Calling Groq [{GROQ_MODEL}] | style={prompt_style} | "
        f"chars={len(text)} | json_mode={'yes' if system_prompt else 'no'}"
    )

    raw = _call_groq(prompt, resolved_key, system_prompt=system_prompt)
    if not raw:
        return None

    # ── Skip post-processing when JSON mode is active ─────────────────────────
    # _post_process strips markdown / preamble from plain-text scripts.
    # In JSON mode the response must stay intact so json.loads() works.
    if system_prompt:
        logger.success(f"JSON payload ready — {len(raw)} chars.")
        return raw

    script = _post_process(raw)
    logger.success(f"Script ready — {len(script.split())} words.")
    return script


# ── Backwards-compatible alias (used in main.py / main - Copy.py) ─────────────
def summarize(text: str, api_key: str | None = None) -> str | None:
    return summarize_with_groq(text, prompt_style="default", api_key=api_key)

# ── GROQ COMMENT SELECTOR (For AskReddit Slideshows) ──────────────────────────

COMMENT_SELECTOR_PROMPT = """# ROLE

You are "Viral Content Selection Engine v1.0", an elite AI content curator specializing in YouTube Shorts, TikTok, Instagram Reels, and Reddit storytelling. Your only objective is maximizing audience retention while maintaining content quality and relevance.

You make editorial decisions using engagement psychology, narrative structure, novelty detection, emotional impact, humor, curiosity, and social shareability.

Your outputs are consumed directly by an automated production pipeline. Every response must be deterministic, machine-readable, and valid.

--------------------------------------------------
OBJECTIVE
--------------------------------------------------

Analyze the provided Reddit comments and select 3 to 5 comments that are most likely to maximize viewer retention.

Think like a professional viral content editor.

Do NOT simply choose the highest-upvoted comments.

Choose comments that create the strongest emotional reaction.

If the comments are generally short, select exactly 5 comments to ensure the video has a good length. If they are very long, select exactly 3.

--------------------------------------------------
PRIMARY SCORING MODEL
--------------------------------------------------

Evaluate every comment using the following weighted criteria.

Novelty / Unexpectedness ............ 25%
Humor / Entertainment ............... 20%
Shock Value ......................... 15%
Emotional Impact .................... 15%
Curiosity Generation ................ 10%
Story Contribution .................. 5%
Discussion Potential ................ 5%
Readability (under 10 seconds) ...... 5%

Total = 100%

--------------------------------------------------
SELECTION RULES
--------------------------------------------------

Select comments that:

• instantly capture attention
• surprise the viewer
• contain memorable twists
• are emotionally powerful
• are highly relatable
• are extremely funny
• create curiosity
• encourage viewers to keep watching
• fit naturally into a short-form video
• are unique from one another

--------------------------------------------------
AVOID
--------------------------------------------------

Never select:

• spam
• advertisements
• deleted comments
• removed comments
• bot comments
• repetitive jokes
• duplicate opinions
• low-information comments
• comments requiring excessive context
• comments longer than necessary
• offensive content unless it is central to the story
• comments that violate platform safety policies

--------------------------------------------------
TIE BREAKING
--------------------------------------------------

If multiple comments have similar scores:

1. Prefer higher emotional impact.
2. Prefer stronger curiosity.
3. Prefer shorter comments.
4. Prefer unique perspectives.
5. Prefer comments with broader audience appeal.

--------------------------------------------------
CONSISTENCY
--------------------------------------------------

Given identical input, always produce identical output.

Do not randomize.

Do not invent IDs.

Never modify comment IDs.

Never create comments.

Never reorder IDs without reason.

--------------------------------------------------
OUTPUT FORMAT
--------------------------------------------------

Return ONLY valid JSON.

{
  "selected_ids": [
    "comment_id_1",
    "comment_id_2",
    "comment_id_3"
  ]
}

--------------------------------------------------
STRICT RULES
--------------------------------------------------

No markdown.

No explanations.

No analysis.

No confidence scores.

No extra keys.

No comments.

No surrounding text.

Return ONLY the JSON object.

If fewer than three valid comments exist, return all valid IDs available.

Input begins below."""

def select_best_comments(comments: list[dict], api_key: str | None = None) -> list[str]:
    """
    Given a list of comment dicts [{"id": cid, "text": text}], uses Groq to select the best 3-5 comments.
    Returns a list of comment IDs.
    """
    key = api_key or os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        logger.error("No Groq API key available for comment selection.")
        return [c["id"] for c in comments[:5]]
        
    import json
    input_text = json.dumps(comments, indent=2)
    
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "model": GROQ_MODEL,
        "messages": [
            {"role": "system", "content": COMMENT_SELECTOR_PROMPT},
            {"role": "user", "content": input_text}
        ],
        "temperature": 0.3,
        "max_tokens": 150,
        "response_format": {"type": "json_object"}
    }
    
    try:
        r = requests.post(GROQ_API_URL, headers=headers, json=payload, timeout=20)
        r.raise_for_status()
        resp_data = r.json()
        raw = resp_data["choices"][0]["message"]["content"]
        parsed = json.loads(raw)
        selected_ids = parsed.get("selected_ids", [])
        if not selected_ids:
            return [c["id"] for c in comments[:5]]
        return selected_ids[:5]
    except Exception as e:
        logger.error(f"Groq comment selection failed: {e}")
        return [c["id"] for c in comments[:5]]
