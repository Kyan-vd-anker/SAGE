#!/bin/sh
# Give the planner its own Telegram bot. It reads button presses, so it cannot share a bot with Sage or the printer.
# Run on the Kali PC; it asks for the bot's token and your chat number, and shows neither back.
set -e
cd "$(dirname "$0")"
printf 'Bot token (from @BotFather): '
read -r token
printf 'Your chat number (from @userinfobot): '
read -r chat
[ -n "$token" ] && [ -n "$chat" ] || { echo "Both are needed."; exit 1; }
mkdir -p data
(umask 077; printf 'TELEGRAM_BOT_TOKEN=%s\nTELEGRAM_CHAT_ID=%s\n' "$token" "$chat" > data/telegram.env)
docker compose up -d --force-recreate planner
docker compose exec -T planner python -c "
import os, sys
sys.path.insert(0, '/app')
import planner
bot = planner.Bot(os.environ['TELEGRAM_BOT_TOKEN'], os.environ['TELEGRAM_CHAT_ID'], None)
try:
    bot.say('Hello from your study planner.')
    print('Test message sent. Look at Telegram.')
except Exception as exc:
    print('Failed: ' + type(exc).__name__ + '. Did you press Start in the chat with your new bot?')
"
