import schedule
import time
import os
import subprocess
import sys
import json
from datetime import datetime

BASE_DIR = r"/path/to/ai_agent"
CONFIG_FILE = os.path.join(BASE_DIR, "autopilot_memory.json")
RUNNER_FILE = os.path.join(BASE_DIR, "_adg_runner.py")

def job(slot_name):
    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] ⏰ ALARM TRIGGERED: {slot_name}")
    print("[ADG] Waking up. Launching full generation and upload pipeline...")
    
    if not os.path.exists(RUNNER_FILE):
        print("❌ ERROR: _adg_runner.py not found. Please 'Arm' the server from Mission Control first.")
        return

    # This launches the heavy _adg_runner.py script in a new detached window
    subprocess.Popen(
        [sys.executable, RUNNER_FILE],
        cwd=BASE_DIR,
        creationflags=subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0
    )

def main():
    print("\n" + "="*50)
    print("🤖 ADG TRUE AUTOPILOT SERVER ARMED")
    print("="*50)
    
    if not os.path.exists(CONFIG_FILE):
        print("❌ ERROR: No memory file found. Set up your times in Mission Control.")
        time.sleep(10)
        return

    with open(CONFIG_FILE, "r") as f:
        config = json.load(f)

    # Grab the times you saved in the dashboard
    time1 = config.get("time_1", "11:00")
    time2 = config.get("time_2", "18:00")

    schedule.every().day.at(time1).do(job, slot_name=f"Slot 1 ({time1})")
    schedule.every().day.at(time2).do(job, slot_name=f"Slot 2 ({time2})")

    print(f"✅ Background Server running.")
    print(f"🎬 Video 1 scheduled for: {time1}")
    print(f"🎬 Video 2 scheduled for: {time2}")
    print("You can minimize this window. Do not close it!\n")

    # The infinite loop that checks the clock
    while True:
        schedule.run_pending()
        time.sleep(30)

if __name__ == "__main__":
    main()