#!/bin/bash
cd "/home/ubuntu/ai_agent/ai agent"

echo "Installing OS dependencies for Playwright..."
sudo apt-get update
sudo apt-get install -y libatk1.0-0 libatk-bridge2.0-0 libcups2 libxcomposite1 libxdamage1 libxrandr2 libgbm1 libxkbcommon0 libasound2 libnss3 libxss1 libpangocairo-1.0-0 libpango-1.0-0 libatk1.0-0 libgtk-3-0

echo "Killing old processes..."
pkill -f 'python mayu_discord.py' || true
pkill -f 'python mayu_overlord.py' || true
pkill -f '_adg_runner.py' || true

echo "Downloading updated scripts..."
curl -s https://termbin.com/24i1 > mayu_discord.py
curl -s https://termbin.com/1gmp > mayu_overlord.py

echo "Starting screens..."
screen -dmS overlord bash -c 'source venv/bin/activate && python mayu_overlord.py > overlord.log 2>&1' < /dev/null > /dev/null 2>&1
screen -dmS discord bash -c 'source venv/bin/activate && python mayu_discord.py > discord.log 2>&1' < /dev/null > /dev/null 2>&1
echo "Done!"
