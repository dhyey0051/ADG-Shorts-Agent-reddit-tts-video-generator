import os
import sys
BASE_DIR = r"/path/to/ai_agent"
sys.path.insert(0, BASE_DIR)

from youtube_uploader import upload_video_playwright

vid_path = r"/path/to/ai_agent\final_videos\dark_confessions\2026-06-26_11-07_I_found_out_that_my_girlfriend_is_having.mp4"
title_path = r"/path/to/ai_agent\final_videos\dark_confessions\2026-06-26_11-07_I_found_out_that_my_girlfriend_is_having.title.txt"

with open(title_path, "r", encoding="utf-8") as f:
    title = f.read().strip()

desc = f"{title}\n\n#redditstories #storytime #reddit #aita #viral #fyp #shorts"
channel_id = "dark_confessions"

print(f"Uploading {vid_path} to channel {channel_id}...")
success = upload_video_playwright(vid_path, title, desc, channel_id)
if success:
    print("Upload successful!")
else:
    print("Upload failed!")
