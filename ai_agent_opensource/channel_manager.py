import json
import os
from pathlib import Path
from typing import Dict, Any, List

CHANNELS_FILE = os.path.join(Path(__file__).resolve().parent, "channels.json")

def load_channels() -> Dict[str, Any]:
    if not os.path.exists(CHANNELS_FILE):
        return {}
    try:
        with open(CHANNELS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading channels: {e}")
        return {}

def save_channels(channels_data: Dict[str, Any]) -> bool:
    try:
        with open(CHANNELS_FILE, "w", encoding="utf-8") as f:
            json.dump(channels_data, f, indent=4)
        return True
    except Exception as e:
        print(f"Error saving channels: {e}")
        return False

def add_or_update_channel(channel_id: str, genre: str, locked_threads: List[str], visual_style: str = "standard", subreddits: List[str] = None) -> bool:
    channels = load_channels()
    channels[channel_id] = {
        "genre": genre,
        "locked_threads": locked_threads,
        "visual_style": visual_style,
        "subreddits": subreddits if subreddits else []
    }
    return save_channels(channels)

def get_channel_config(channel_id: str) -> Dict[str, Any]:
    channels = load_channels()
    return channels.get(channel_id, {})

def delete_channel(channel_id: str) -> bool:
    channels = load_channels()
    if channel_id in channels:
        del channels[channel_id]
        return save_channels(channels)
    return False
