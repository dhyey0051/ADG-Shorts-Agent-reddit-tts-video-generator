"""
censor_engine.py — Detects 18+ words and replaces them with algospeak.
Also provides timestamp extraction for FFmpeg beep filter.
"""

import re

# ── Algospeak map ─────────────────────────────────────────────────────────────
ALGOSPEAK_MAP = {
    "sex":      "s@x",
    "sexual":   "s@xual",
    "sexy":     "s@xy",
    "kill":     "unalive",
    "killed":   "unalived",
    "killing":  "unaliving",
    "kills":    "unalives",
    "murder":   "m*rder",
    "murdered": "m*rdered",
    "murderer": "m*rderer",
    "dead":     "d3ad",
    "death":    "d3ath",
    "die":      "unalive",
    "died":     "unalived",
    "dies":     "unalives",
    "dying":    "unaliving",
    "blood":    "bl00d",
    "bloody":   "bl00dy",
    "rape":     "r@pe",
    "raped":    "r@ped",
    "assault":  "a**ault",
    "gun":      "g*n",
    "guns":     "g*ns",
    "shoot":    "sh**t",
    "shot":     "sh*t",
    "suicide":  "unalive",
    "suicidal": "unalive-minded",
    "abuse":    "ab*se",
    "abused":   "ab*sed",
    "porn":     "p*rn",
    "nude":     "n*de",
    "naked":    "n@ked",
    "drug":     "dr*g",
    "drugs":    "dr*gs",
    "racist":   "r@cist",
    "racism":   "r@cism",
}

# Set of original bad words (lowercase) for quick lookup
BAD_WORDS = set(ALGOSPEAK_MAP.keys())


def censor_text(text: str) -> tuple[str, list[str]]:
    """
    Replace 18+ words in text with algospeak equivalents.

    Returns:
        (censored_text, list_of_found_bad_words)
    """
    found = []

    def replace_word(match):
        word = match.group(0)
        lower = word.lower()
        if lower in ALGOSPEAK_MAP:
            found.append(lower)
            replacement = ALGOSPEAK_MAP[lower]
            # Preserve original capitalisation (Title Case or ALL CAPS)
            if word.isupper():
                return replacement.upper()
            if word.istitle():
                return replacement.capitalize()
            return replacement
        return word

    pattern = re.compile(
        r'\b(' + '|'.join(re.escape(w) for w in ALGOSPEAK_MAP) + r')\b',
        re.IGNORECASE,
    )
    censored = pattern.sub(replace_word, text)
    return censored, list(set(found))


def get_beep_timestamps(segments: list) -> list[dict]:
    """
    Scan Whisper word-level segments for bad words.

    Args:
        segments: List of dicts with keys 'start', 'end', 'text'.

    Returns:
        List of dicts: {'start': float, 'end': float, 'word': str}
        for every bad-word hit — ready for FFmpeg beep filter.
    """
    beep_times = []
    for seg in segments:
        word_clean = re.sub(r"[^a-zA-Z]", "", seg.get("text", "")).lower()
        if word_clean in BAD_WORDS:
            beep_times.append({
                "start": seg["start"],
                "end":   seg["end"],
                "word":  word_clean,
            })
    return beep_times
