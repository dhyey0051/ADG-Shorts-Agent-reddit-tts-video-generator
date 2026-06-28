
import os, sys, traceback, asyncio
sys.path.insert(0, r"/path/to/ai_agent")
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
os.environ["GROQ_API_KEY"]   = os.environ.get("GROQ_API_KEY") or r"YOUR_GROQ_API_KEY"
os.environ["ADG_SUBREDDIT"]  = os.environ.get("SUBREDDIT_TARGET") or r"gametales"
os.environ["ADG_VOICE"]      = r"en-US-JennyNeural"
os.environ["ADG_PROMPT"]     = r"moral_dilemma"
os.environ["ADG_GENRE"]      = r"drama"
os.environ["ADG_CENSOR"]     = r"1"
os.environ["ADG_CHANNEL"]    = os.environ.get("MAYU_CHANNEL_NAME") or r"ADG Reddit storys"
os.environ["ADG_PFP"]        = r"/path/to/ai_agent\channel_pfp.png"
os.environ["ADG_BG_CAT"]     = os.environ.get("BG_TARGET") or r"minecraft_parkour"
os.environ["ADG_VISUAL_STYLE"] = os.environ.get("VISUAL_STYLE") or r"classic"

try:
    from loguru import logger
    from main import SUBREDDIT_RULES
    
    _sub = os.environ.get("ADG_SUBREDDIT", "").strip().lower()
    _vis = os.environ.get("ADG_VISUAL_STYLE", "").strip().lower()
    _bg  = os.environ.get("ADG_BG_CAT", "").strip().lower()
    
    if not _sub:
        logger.critical(f"STRICT PROTOCOL VIOLATION: Missing subreddit")
        raise SystemExit(1)
        
    rules = SUBREDDIT_RULES.get(_sub, {
        "category": "Custom",
        "allowed_visuals": {"classic", "slideshow"},
        "allowed_backgrounds": {"minecraft_parkour", "subway_surfer", "slime", "action", "drama", "general", "satisfying", "horror"},
        "require_summary": True
    })
    
    if _vis not in rules["allowed_visuals"]:
        logger.critical(
            f"STRICT PROTOCOL VIOLATION\n"
            f"Category: {rules['category']}\n"
            f"Subreddit: {_sub}\n"
            f"Allowed values: {list(rules['allowed_visuals'])}\n"
            f"Expected value (Visual Style): one of {list(rules['allowed_visuals'])}\n"
            f"Actual value: '{_vis}'"
        )
        raise SystemExit(1)
        
    if _bg not in rules["allowed_backgrounds"]:
        logger.critical(
            f"STRICT PROTOCOL VIOLATION\n"
            f"Category: {rules['category']}\n"
            f"Subreddit: {_sub}\n"
            f"Allowed values: {list(rules['allowed_backgrounds'])}\n"
            f"Expected value (Background): one of {list(rules['allowed_backgrounds'])}\n"
            f"Actual value: '{_bg}'"
        )
        raise SystemExit(1)
        
    if not rules["require_summary"] or _vis == "slideshow":
        os.environ["ADG_BYPASS_GROQ"] = "1"
    else:
        os.environ.pop("ADG_BYPASS_GROQ", None)

    import scraper, summarizer_groq, voice_engine, subtitle_manager, video_manager
    from censor_engine import censor_text, get_beep_timestamps
    from datetime import datetime
    import re, shutil, json as _json

    BASE_DIR     = r"/path/to/ai_agent"
    tc = r"game_tales"
    memory_file  = os.path.join(BASE_DIR, f"seen_posts_{tc}.txt" if tc else "seen_posts.txt")
    AUDIO_DIR    = os.path.join(BASE_DIR, "all_audio", tc) if tc else os.path.join(BASE_DIR, "all_audio")
    os.makedirs(AUDIO_DIR,   exist_ok=True)
    FINAL_DIR    = os.path.join(BASE_DIR, "final_videos", tc) if tc else os.path.join(BASE_DIR, "final_videos")
    os.makedirs(FINAL_DIR,   exist_ok=True)
    SCRIPTS_DIR  = os.path.join(BASE_DIR, "all_scripts", tc) if tc else os.path.join(BASE_DIR, "all_scripts")
    os.makedirs(SCRIPTS_DIR, exist_ok=True)
    PROC_AUDIO   = os.path.join(BASE_DIR, "processed_audio", tc) if tc else os.path.join(BASE_DIR, "processed_audio")
    os.makedirs(PROC_AUDIO, exist_ok=True)

    SYSTEM_PROMPT = r"""ACT AS A VIRAL REDDIT STORYTELLER. Write a gripping, first-person, 3-minute story (approx. 400 words) designed for a YouTube Short. STRICT RULES: 1. The story MUST be high-stakes personal drama (e.g., pro-revenge, inheritance drama, entitled family). 2. Start with a massive 'Hook Sentence' that summarizes the crazy situation. 3. Build tension — the antagonist thinks they've won. 4. Climax: the protagonist reveals a secret weapon (hidden cameras, secret will, recorded calls). 5. Ending: a highly satisfying, decisive victory. 6. Tone: Conversational, dramatic, first-person. Output a JSON object with exactly two keys: "hook_sentence" (just the first sentence) and "full_script" (complete story). Return ONLY the raw JSON object — no markdown fences, no preamble, no explanation."""

    print("\n[ADG] Detached Render — Agent starting...")
    story = scraper.get_new_story(subreddit=r"gametales", memory_file=memory_file)
    if not story or not story.get("selftext") or len(story["selftext"]) <= 100:
        print("[ADG] No new stories found. Exiting.")
        raise SystemExit(0)

    print(f"[ADG] Story: {story['title'][:60]}")
    if os.environ.get("ADG_BYPASS_GROQ") == "1":
        print("[ADG] Bypass Groq requested by Kill-Switch. Using raw selftext.")
        hook_sentence = story["title"]
        script = story["selftext"]
    else:
        raw_json = summarizer_groq.summarize_with_groq(
            story["selftext"], prompt_style=r"moral_dilemma",
            api_key=r"YOUR_GROQ_API_KEY", system_prompt=SYSTEM_PROMPT
        )
        try:
            parsed = _json.loads(raw_json)
            hook_sentence = parsed.get("hook_sentence", "").strip()
            script = parsed.get("full_script", "").strip()
        except Exception:
            hook_sentence = ""
            script = raw_json or ""

    if not script:
        print("[ADG] Summarizer failed."); raise SystemExit(1)

    censor = r"1" == "1"
    if censor:
        script, found = censor_text(script)
        if found: print(f"[ADG] Censored: {found}")

    date_str   = datetime.now().strftime("%Y-%m-%d_%H-%M")
    safe_title = re.sub(r"[^\w\s]", "", story["title"])
    safe_title = re.sub(r"\s+", "_", safe_title).strip("_")[:40]
    base_name  = f"{date_str}_{safe_title}"
    audio_path  = os.path.join(AUDIO_DIR,   f"{base_name}.mp3")
    video_path  = os.path.join(FINAL_DIR,   f"{base_name}.mp4")
    script_path = os.path.join(SCRIPTS_DIR, f"{base_name}.txt")
    title_file  = os.path.join(FINAL_DIR,   f"{base_name}.title.txt")

    with open(script_path, "w", encoding="utf-8") as f: f.write(script)
    with open(title_file,  "w", encoding="utf-8") as f: f.write(hook_sentence or story["title"])

    print("[ADG] Generating TTS...")
    voice_engine.text_to_speech(script, audio_path, voice=r"en-US-JennyNeural")
    print("[ADG] Transcribing...")
    segments = subtitle_manager.transcribe(audio_path)
    from censor_engine import get_beep_timestamps as _gbt
    beep_ts = _gbt(segments or []) if censor else []

    # --- BG VIDEO PICKER INTEGRATION (Fixed to assets/bg) ---
    bg_folder = os.path.join(BASE_DIR, "assets", "bg", r"minecraft_parkour")
    import random
    if not os.path.exists(bg_folder):
        print(f"[ADG] ❌ ERROR: Background folder does not exist: {bg_folder}")
        raise SystemExit(1)
        
    valid_bgs = [f for f in os.listdir(bg_folder) if f.endswith((".mp4", ".webm", ".mov"))]
    if not valid_bgs:
        print(f"[ADG] ❌ ERROR: No videos found in {bg_folder}")
        raise SystemExit(1)
    
    chosen_bg = os.path.join(bg_folder, random.choice(valid_bgs))
    # --------------------------------------------------------

    print(f"[ADG] Rendering video using background: {os.path.basename(chosen_bg)}...")
    adg_visual_style = os.environ.get("ADG_VISUAL_STYLE", "classic")
    video_manager.create_video(
        audio_path, chosen_bg, video_path, segments,
        subtitle_style=r"""Alignment=5,BorderStyle=1,Outline=5,Shadow=3,PrimaryColour=&H0000D7FF&,OutlineColour=&H00000000&,FontName=Arial Black,FontSize=110,Bold=1""",
        beep_timestamps=beep_ts, genre=r"drama",
        base_dir=BASE_DIR, base_name=base_name, final_dir=FINAL_DIR,
        hook_sentence=hook_sentence,
        visual_style=adg_visual_style,
        screenshot_path=story.get("screenshot_path", ""),
        slideshow_assets=story.get("assets", []),
    )
    shutil.move(audio_path, os.path.join(PROC_AUDIO, os.path.basename(audio_path)))
    with open(memory_file, "a", encoding="utf-8") as mf: mf.write(f"{story['id']}\n")

    # ──────────────────────────────────────────────────────────────────────────────
    #  METADATA HANDOFF → uploader_pipe  (HARDWIRED)
    # ──────────────────────────────────────────────────────────────────────────────
    if not os.path.exists(video_path):
        print(f"[ADG][UPLOAD] ❌ ABORT: video file missing after render: {video_path}")
        raise SystemExit(2)

    _reddit_title = story["title"].strip()
    _YT_MAX       = 95
    if len(_reddit_title) > _YT_MAX:
        _truncated = _reddit_title[:_YT_MAX].rsplit(" ", 1)[0]
        yt_title   = _truncated.rstrip(".,;:!?-") + "..."
    else:
        yt_title = _reddit_title

    try:
        import seo_manager
        meta = seo_manager.generate_metadata(script, bg_category=_bg)
        _hashtags = " ".join(meta["hashtags"])
    except Exception as e:
        print(f"[ADG][SEO] Fallback due to error: {e}")
        _hashtags   = "#redditstories #storytime #reddit #aita #viral #fyp #shorts #tiktok #youtube #foryou #foryoupage #story #drama #trueoffmychest #redditdrama"
    _hook_line  = hook_sentence if hook_sentence else ""
    yt_desc_parts = [_reddit_title]
    if _hook_line:
        yt_desc_parts.append(_hook_line)
    yt_desc_parts.append(_hashtags)
    yt_description = "\n\n".join(yt_desc_parts)

    print(f"[ADG][UPLOAD] 🎯 Handing off to uploader_pipe...")
    print(f"[ADG][UPLOAD]    title : {yt_title!r}")
    print(f"[ADG][UPLOAD]    file  : {os.path.basename(video_path)}")

    try:
        sys.path.insert(0, r"/path/to/ai_agent")
        from uploader_pipe import upload_video

        results = upload_video(
            video_path = video_path,
            caption    = yt_description,
            title      = yt_title,
            platforms  = ["youtube"],
            channel_id = os.environ.get("ADG_CHANNEL", "")
        )

        if results.get("youtube"):
            print(f"[ADG][UPLOAD] ✅ YouTube upload SUCCESS → {os.path.basename(video_path)}")
        else:
            print(f"[ADG][UPLOAD] ❌ YouTube upload FAILED — check uploader_pipe logs.")

    except Exception as _upload_exc:
        import traceback as _tb
        print(f"[ADG][UPLOAD] ❌ EXCEPTION during upload handoff: {_upload_exc}")
        print(_tb.format_exc())

    print(f"[ADG] DONE — {os.path.basename(video_path)}")

except Exception as _crash_exc:
    print("\n" + "!"*50)
    print("🚨 FATAL CRASH DETECTED IN RENDER PROCESS 🚨")
    print("!"*50)
    traceback.print_exc()
    
    # Notify Discord Brain
    try:
        import json
        outbound_file = os.path.join(r"/path/to/ai_agent\Mayu", "outbound_messages.json")
        msgs = []
        if os.path.exists(outbound_file):
            with open(outbound_file, "r") as f:
                msgs = json.load(f)
        ch_name = os.environ.get("ADG_CHANNEL", "Unknown_Channel")
        msgs.append(f"Master-sama! Terminal Render Crash in {ch_name}!\n\nException: {str(_crash_exc)}")
        with open(outbound_file, "w") as f:
            json.dump(msgs, f, indent=4)
    except Exception as e:
        print(f"Failed to notify Discord: {e}")
        
    print("\n[ADG] The terminal is staying open so you can read the error above.")
    input("Press ENTER to close this window...")
    raise SystemExit(1)
