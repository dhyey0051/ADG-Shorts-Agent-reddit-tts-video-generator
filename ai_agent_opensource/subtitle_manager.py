"""
subtitle_manager.py — ADG PRODUCTION  v10.0 (NATIVE EDGE-TTS TIMING PRIORITY)

v10.0 changes:
  • transcribe() now accepts an optional `native_timings` parameter.
  • When native_timings are present they are validated and returned directly —
    Whisper is NOT invoked.  Zero transcription latency.  Frame-accurate sync.
  • Whisper path retained as fallback when native timings are absent/invalid.
  • Validation layer: removes empty entries, negative durations, and ensures
    chronological ordering with no overlapping events.
  • Return format is unchanged: list[{"start", "end", "word"}] — fully
    compatible with _write_ass() in video_manager.py.
"""

import os
from typing import Optional

from loguru import logger

# ── Typing ────────────────────────────────────────────────────────────────────
WordTimingList = list[dict]   # [{"word": str, "start": float, "end": float}]


# ══════════════════════════════════════════════════════════════════════════════
#  VALIDATION HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def _validate_timings(timings: WordTimingList) -> WordTimingList:
    """
    Sanitise a raw word-timing list:
      1. Remove entries with empty words.
      2. Clamp negative durations (set end = start + 0.05 s minimum).
      3. Sort chronologically by start time.
      4. Remove exact duplicate start/end pairs.
      5. Resolve overlaps: clip previous end to current start.

    Returns a clean, chronologically-ordered list.
    """
    if not timings:
        return []

    # 1. Filter empty/null words
    clean: WordTimingList = []
    for entry in timings:
        word = str(entry.get("word", entry.get("text", ""))).strip()
        if not word:
            continue
        start = float(entry.get("start", 0.0))
        end   = float(entry.get("end",   start))

        # 2. Clamp negative / zero durations
        if end <= start:
            end = round(start + 0.05, 4)

        clean.append({"word": word, "start": round(start, 4), "end": round(end, 4)})

    if not clean:
        return []

    # 3. Chronological sort
    clean.sort(key=lambda e: e["start"])

    # 4. Remove identical duplicates
    deduped: WordTimingList = [clean[0]]
    for entry in clean[1:]:
        prev = deduped[-1]
        if entry["start"] == prev["start"] and entry["end"] == prev["end"]:
            continue
        deduped.append(entry)

    # 5. Resolve overlaps — trim previous end to current start
    for i in range(1, len(deduped)):
        prev = deduped[i - 1]
        curr = deduped[i]
        if prev["end"] > curr["start"]:
            prev["end"] = round(curr["start"], 4)
            # Ensure minimum 10 ms duration after clamp
            if prev["end"] <= prev["start"]:
                prev["end"] = round(prev["start"] + 0.01, 4)

    return deduped


# ══════════════════════════════════════════════════════════════════════════════
#  PUBLIC ENTRY POINT
# ══════════════════════════════════════════════════════════════════════════════

def transcribe(
    audio_path: str,
    native_timings: Optional[WordTimingList] = None,
) -> WordTimingList | None:
    """
    Return word-level timing segments for subtitle rendering.

    Priority
    --------
    1. ``native_timings`` — if supplied and valid, use directly.
       No Whisper invocation.  No transcription latency.  Zero drift.
    2. Companion .words.json on disk — loaded automatically from the path
       adjacent to ``audio_path`` when native_timings is None.
    3. Whisper transcription — fallback when no native data exists.

    Parameters
    ----------
    audio_path : str
        Path to the audio file (used for Whisper fallback and JSON companion
        auto-discovery).
    native_timings : list[dict] | None
        Word-timing list produced by voice_engine.text_to_speech() or
        voice_engine.VoiceEngine.generate_audio().  Keys: "word", "start", "end".

    Returns
    -------
    list[{"start": float, "end": float, "word": str}] | None
        Flat word-level list, or None on unrecoverable failure.
    """

    # ── Path 1: caller-supplied native timings ──────────────────────────────
    if native_timings:
        logger.info(
            f"🎯 Using native Edge-TTS timings "
            f"({len(native_timings)} entries) — Whisper skipped."
        )
        validated = _validate_timings(native_timings)
        if validated:
            logger.info(f"✅ Validated {len(validated)} word events (native path).")
            return validated
        else:
            logger.warning(
                "Native timings failed validation (all entries invalid). "
                "Falling back to disk/Whisper."
            )

    # ── Path 2: auto-load companion JSON written by voice_engine ───────────
    if audio_path:
        try:
            from voice_engine import load_native_timings  # local sibling import
            disk_timings = load_native_timings(audio_path)
            if disk_timings:
                validated = _validate_timings(disk_timings)
                if validated:
                    logger.info(
                        f"✅ Loaded & validated {len(validated)} word events "
                        f"from companion JSON (Whisper skipped)."
                    )
                    return validated
                else:
                    logger.warning(
                        "Companion JSON timings failed validation. "
                        "Falling back to Whisper."
                    )
        except ImportError:
            logger.debug(
                "voice_engine not importable from subtitle_manager — "
                "companion JSON auto-load skipped."
            )
        except Exception as exc:
            logger.warning(f"Companion JSON load error: {exc} — falling back to Whisper.")

    # ── Path 3: Whisper fallback ────────────────────────────────────────────
    return _whisper_transcribe(audio_path)


# ══════════════════════════════════════════════════════════════════════════════
#  WHISPER FALLBACK  (original implementation, preserved verbatim)
# ══════════════════════════════════════════════════════════════════════════════

def _whisper_transcribe(audio_path: str) -> WordTimingList | None:
    """
    Transcribe audio using Whisper with word_timestamps=True.

    Returns a flat list of word-level dicts: {'start', 'end', 'word'}
    so that video_manager can flash one word at a time.

    This is the original subtitle_manager.transcribe() logic, preserved as a
    fallback for when native Edge-TTS timing is unavailable.
    """
    try:
        import whisper

        model = whisper.load_model("base")
        logger.info(f"✍️  Transcribing (word-level Whisper): {os.path.basename(audio_path)}")

        result = model.transcribe(audio_path, verbose=False, word_timestamps=True)

        word_segments: WordTimingList = []
        for seg in result["segments"]:
            words = seg.get("words", [])
            if words:
                for w in words:
                    word_segments.append(
                        {
                            "word":  w["word"].strip(),
                            "start": w["start"],
                            "end":   w["end"],
                        }
                    )
            else:
                # Fallback: no word data — treat whole segment as one entry
                word_segments.append(
                    {
                        "word":  seg["text"].strip(),
                        "start": seg["start"],
                        "end":   seg["end"],
                    }
                )

        validated = _validate_timings(word_segments)
        logger.info(f"📝 Whisper extracted {len(validated)} word-level segments.")
        return validated if validated else None

    except Exception as exc:
        logger.error(f"❌ Transcription Failed: {exc}")
        return None
