"""
voice_engine.py — ADG PRODUCTION  v10.0 (NATIVE EDGE-TTS TIMING PIPELINE)

v10.0 changes:
  • VoiceEngine.generate_audio() now captures native Edge-TTS WordBoundary
    events and returns a list of word-timing dicts alongside the audio file.
  • Word timings are saved as a companion .words.json file next to the audio.
  • text_to_speech() wrapper returns the word-timing list (or [] on failure).
  • Full backward compatibility — callers that ignore the return value are
    unaffected.
  • No Whisper dependency for timing when Edge-TTS data is available.
"""

import asyncio
import json
import os
from typing import Optional

import edge_tts
from loguru import logger


# ── Typing alias ──────────────────────────────────────────────────────────────
WordTimingList = list[dict]   # [{"word": str, "start": float, "end": float}]


class VoiceEngine:
    """Microsoft Edge TTS — free, high-quality AI voices with native word timing."""

    DEFAULT_VOICE = "en-US-JennyNeural"

    # Edge-TTS reports offsets in 100-nanosecond units (Windows FILETIME ticks).
    # Divide by 10_000_000 to convert to seconds.
    _TICK_TO_SEC: float = 1.0 / 10_000_000.0

    async def generate_audio(
        self,
        text: str,
        output_path: str,
        voice: Optional[str] = None,
    ) -> WordTimingList:
        """
        Generate speech audio and capture native word-boundary timing.

        Returns
        -------
        list[dict]
            Word-level timing entries, each:
                {
                    "word":  str,
                    "start": float,   # seconds from audio start
                    "end":   float,   # seconds from audio start
                }
            Returns [] if timing metadata cannot be captured (audio is still
            saved, so the pipeline degrades gracefully to Whisper fallback).
        """
        selected_voice = voice or self.DEFAULT_VOICE

        if not text or len(text.strip()) < 5:
            logger.error("Script is too short or empty — TTS skipped.")
            return []

        output_dir = os.path.dirname(output_path)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir, exist_ok=True)

        logger.info(f"TTS voice: {selected_voice}")

        # ── Collect raw boundary events from Edge-TTS ──────────────────────
        raw_boundaries: list[dict] = []   # {"word", "offset", "duration"}

        try:
            communicate = edge_tts.Communicate(text, selected_voice)

            # Stream the response so we can intercept WordBoundary metadata
            # *and* simultaneously write audio bytes to disk.
            audio_chunks: list[bytes] = []

            async for event in communicate.stream():
                event_type = event.get("type", "")

                if event_type == "audio":
                    audio_chunks.append(event["data"])

                elif event_type == "WordBoundary":
                    raw_boundaries.append(
                        {
                            "word":     event.get("text", "").strip(),
                            "offset":   event.get("offset", 0),    # 100-ns ticks
                            "duration": event.get("duration", 0),  # 100-ns ticks
                        }
                    )

            # Write audio file from collected chunks
            audio_bytes = b"".join(audio_chunks)
            if not audio_bytes:
                logger.error("Edge-TTS returned empty audio bytes.")
                return []

            with open(output_path, "wb") as fh:
                fh.write(audio_bytes)

            if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
                logger.error("Voice file is empty after write.")
                return []

            logger.success(f"Voice saved: {output_path}")

        except Exception as exc:
            logger.error(f"Failed to generate voice: {exc}")
            return []

        # ── Convert raw 100-ns ticks → seconds ─────────────────────────────
        word_timings: WordTimingList = []

        for entry in raw_boundaries:
            word = entry["word"]
            if not word:
                continue

            start_sec = round(entry["offset"]   * self._TICK_TO_SEC, 4)
            dur_sec   = round(entry["duration"] * self._TICK_TO_SEC, 4)
            end_sec   = round(start_sec + max(dur_sec, 0.0), 4)

            # Skip degenerate entries
            if end_sec <= start_sec:
                end_sec = round(start_sec + 0.05, 4)

            word_timings.append(
                {
                    "word":  word,
                    "start": start_sec,
                    "end":   end_sec,
                }
            )

        if not word_timings:
            logger.warning(
                "Edge-TTS returned zero WordBoundary events — "
                "subtitle_manager will fall back to Whisper."
            )
            return []

        # ── Persist timings as companion JSON ───────────────────────────────
        json_path = _timing_json_path(output_path)
        try:
            with open(json_path, "w", encoding="utf-8") as jf:
                json.dump(word_timings, jf, ensure_ascii=False, indent=2)
            logger.info(
                f"📝 Native word timings saved ({len(word_timings)} words): "
                f"{os.path.basename(json_path)}"
            )
        except OSError as exc:
            logger.warning(
                f"Could not write timing JSON ({json_path}): {exc} — "
                "timings still returned in memory."
            )

        return word_timings


# ── Public helpers ─────────────────────────────────────────────────────────────

def _timing_json_path(audio_path: str) -> str:
    """Return the canonical companion .words.json path for an audio file."""
    base, _ = os.path.splitext(audio_path)
    return base + ".words.json"


def load_native_timings(audio_path: str) -> WordTimingList:
    """
    Load previously-saved native word timings from the companion JSON file.

    Returns [] if the file does not exist or cannot be parsed.
    """
    json_path = _timing_json_path(audio_path)
    if not os.path.exists(json_path):
        return []
    try:
        with open(json_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, list) and data:
            logger.info(
                f"✅ Loaded {len(data)} native word timings from "
                f"{os.path.basename(json_path)}"
            )
            return data
    except Exception as exc:
        logger.warning(f"Failed to load native timing JSON: {exc}")
    return []


def text_to_speech(
    text: str,
    output_filename: str = "voice.mp3",
    voice: Optional[str] = None,
) -> WordTimingList:
    """
    Synchronous wrapper around VoiceEngine.generate_audio().

    Returns the native word-timing list so callers can pass it directly to
    subtitle_manager.transcribe() or _write_ass().  Returns [] on failure —
    the caller should fall back to Whisper in that case.
    """
    output_dir = os.path.dirname(output_filename)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)

    engine = VoiceEngine()
    return asyncio.run(engine.generate_audio(text, output_filename, voice=voice))
