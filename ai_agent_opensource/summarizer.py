"""
summarizer.py — Groq LLaMA 3.1 8B Instant summarizer.
Fixed for decommissioned model error.
"""

import os
from groq import Groq
from loguru import logger

# Prioritize the key from the session/env, fallback to the hardcoded one if needed
_GROQ_API_KEY = os.getenv("GROQ_API_KEY", "YOUR_GROQ_API_KEY")
_client = Groq(api_key=_GROQ_API_KEY)

_SYSTEM_PROMPT = "You are a professional short-form video scriptwriter specialising in viral Reddit content."

_USER_PROMPT_TEMPLATE = """\
You are a viral Reddit Storyteller for TikTok and Reels.
Rewrite the following Reddit story into a high-drama script.

STRICT RULES:
1. LENGTH: 250–400 words (ensures a 1.5–2 minute video).
2. STRUCTURE:
   - Hook: Start with a shocking statement.
   - Body: Include dialogue and emotional descriptions. Use short, punchy sentences.
   - Ending: Describe the emotional disaster THEN end with a controversial question.
3. TONE: First-person ("I"), emotional, slightly aggressive.
4. OUTPUT: Plain prose only — no headers, no bullet points, no markdown.

STORY TO REWRITE:
{raw_text}
"""

def summarize(raw_text: str) -> str | None:
    if not raw_text or len(raw_text.strip()) < 50:
        logger.warning("summarize() received text that is too short — skipping.")
        return None

    prompt = _USER_PROMPT_TEMPLATE.format(raw_text=raw_text)

    try:
        # FIXED: Using the currently supported Llama 3.1 8B Instant model
        logger.info("📡 Sending story to Groq (llama-3.1-8b-instant)...")
        completion = _client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user",   "content": prompt},
            ],
            temperature=0.72,
            max_tokens=800, # Increased slightly to ensure Part 2 doesn't cut off
        )
        script = completion.choices[0].message.content.strip()

        if not script:
            logger.error("Groq returned an empty response.")
            return None

        logger.success(f"✅ Script generated ({len(script.split())} words).")
        return script

    except Exception as exc:
        logger.error(f"❌ Groq summarizer error: {exc}")
        return None