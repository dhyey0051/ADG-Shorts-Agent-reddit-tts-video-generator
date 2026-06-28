"""
config.py — Centralised configuration loader.

Reads all settings from environment variables (populated via a .env file).
No Reddit API credentials needed — we use Reddit's public JSON endpoints.
"""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Config:
    """Immutable configuration container."""

    gemini_api_key: str
    subreddit: str
    output_file: str


def load_config() -> Config:
    """
    Build and return a Config object from environment variables.

    Raises:
        EnvironmentError: If any required variable is missing.
    """
    gemini_api_key = os.getenv("GEMINI_API_KEY")

    if not gemini_api_key:
        raise EnvironmentError(
            "Missing required environment variable: GEMINI_API_KEY\n"
            "Copy .env.example to .env and fill in your Gemini API key.\n"
            "Get one free at: https://aistudio.google.com"
        )

    return Config(
        gemini_api_key=gemini_api_key,
        subreddit=os.getenv("SUBREDDIT", "AmItheAsshole"),
        output_file=os.getenv("OUTPUT_FILE", "script.txt"),
    )
