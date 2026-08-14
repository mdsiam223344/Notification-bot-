# OTT Notification Bot

A ready-to-run Telegram OTT notification bot using Python, SQLite and JobQueue.

Features:
- SQLite episode database
- Scheduled automatic notifications
- Admin-only commands
- Poster/image support
- Official/legal episode links
- Asia/Dhaka timezone by default

## Commands
`/start` - show help
`/add` - add an episode
`/list` - list upcoming episodes
`/delete ID` - delete an episode
`/publish ID` - publish an episode immediately
`/cancel ID` - cancel a scheduled episode

## Setup
1. Copy `.env.example` to `.env`.
2. Put your BotFather token in `BOT_TOKEN`.
3. Set `CHANNEL_ID` to your channel username (example: `@mychannel`) or numeric chat ID.
4. Add the bot to the channel and give it permission to post.
5. Add your Telegram numeric user ID to `ADMIN_IDS`.
6. Install dependencies and run `python bot.py`.

## /add format
Send `/add` and the bot will ask for:
Series, season, episode, title, language, release date/time, official URL, poster URL.

Date/time format:
`2026-08-20 20:30`

The configured timezone is used for scheduling.
