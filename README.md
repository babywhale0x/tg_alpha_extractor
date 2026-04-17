# Telegram AI Monitor

A small Python workflow for:

- ingesting Telegram messages into a local SQLite database
- processing unread messages with a local LLM
- forwarding high-signal alerts to Telegram

This project is split into two scripts:

- `ingest.py`: connects to Telegram with Telethon and stores incoming messages in `messages.db`
- `process.py`: reads unprocessed messages, summarizes or scores them, and sends alerts through a bot

## Requirements

- Python 3.10+
- A Telegram API ID and API hash from `https://my.telegram.org`
- A Telegram bot token from `@BotFather`
- A target Telegram user/chat ID for alerts
- Ollama running locally on `http://localhost:11434`
- A local Ollama model available as `gemma4:latest`

## Install

```bash
pip install -r requirements.txt
```

## Configuration

Copy `.env.example` to `.env` and fill in your real values:

```env
TELEGRAM_API_ID=your_api_id_here
TELEGRAM_API_HASH=your_api_hash_here
ALLOWED_CHAT_IDS=
BOT_TOKEN=your_bot_token_here
TARGET_USER_ID=your_target_user_id_here
MIN_SCORE=5
POLL_INTERVAL=600
```

### Environment variables

- `TELEGRAM_API_ID`: Telegram API ID
- `TELEGRAM_API_HASH`: Telegram API hash
- `ALLOWED_CHAT_IDS`: optional comma-separated chat IDs to monitor
- `BOT_TOKEN`: Telegram bot token used for alert delivery
- `TARGET_USER_ID`: user or chat ID that receives alerts
- `MIN_SCORE`: minimum LLM score required before sending an alert
- `POLL_INTERVAL`: how often `process.py` checks for new messages, in seconds

## Run

Start the ingestor:

```bash
python ingest.py
```

Start the processor in another terminal:

```bash
python process.py
```

## How it works

1. `ingest.py` logs in to Telegram and stores messages in `messages.db`.
2. New messages are filtered to skip commands and bot messages.
3. If `ALLOWED_CHAT_IDS` is set, only those chats are ingested.
4. `process.py` groups unread messages by chat.
5. Hot chats and candidate alpha messages are summarized or scored through Ollama.
6. Alerts that meet the score threshold are sent through your Telegram bot.

## Files

- `ingest.py`: Telegram listener and database writer
- `process.py`: batch processor and alert sender
- `.env.example`: configuration template
- `requirements.txt`: Python dependencies

## Notes

- `messages.db`, `session.session`, and `.env` are ignored by Git and should stay local.
- The default Ollama model name in code is `gemma4:latest`. Update `process.py` if your local model name differs.
- The first Telethon login may prompt for authentication in the terminal.

## First Commit Checklist

See [FIRST_COMMIT_CHECKLIST.md]
