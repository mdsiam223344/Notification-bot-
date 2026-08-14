import logging
import os
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from telegram import Update
from telegram.ext import (
    Application, CommandHandler, ConversationHandler, MessageHandler,
    ContextTypes, filters
)

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN", "").strip()
CHANNEL_ID = os.getenv("CHANNEL_ID", "").strip()
TZ_NAME = os.getenv("TIMEZONE", "Asia/Dhaka").strip()
DB_PATH = os.getenv("DATABASE_PATH", "ott_bot.db").strip()
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing in .env")
if not CHANNEL_ID:
    raise RuntimeError("CHANNEL_ID is missing in .env")

TZ = ZoneInfo(TZ_NAME)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

ADD_SERIES, ADD_SEASON, ADD_EPISODE, ADD_TITLE, ADD_LANGUAGE, ADD_RELEASE, ADD_URL, ADD_POSTER = range(8)


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    con = db()
    con.execute("""
    CREATE TABLE IF NOT EXISTS episodes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        series TEXT NOT NULL,
        season INTEGER NOT NULL,
        episode INTEGER NOT NULL,
        title TEXT NOT NULL,
        language TEXT,
        release_at TEXT NOT NULL,
        official_url TEXT NOT NULL,
        poster_url TEXT,
        sent INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )
    """)
    con.commit()
    con.close()


def is_admin(update: Update):
    return update.effective_user and update.effective_user.id in ADMIN_IDS


async def deny(update):
    await update.effective_message.reply_text("⛔ Admin access required.")


def get_episode(eid):
    con = db()
    row = con.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone()
    con.close()
    return row


def format_episode(row):
    return (
        f"🆕 #NewEpisode\n\n"
        f"📺 Series: {row['series']}\n"
        f"🎬 Season: {row['season']}\n"
        f"🔢 Episode: {row['episode']}\n"
        f"📝 Episode Name: {row['title']}\n"
        f"🌐 Language: {row['language'] or 'N/A'}\n"
        f"📅 Release: {row['release_at']} ({TZ_NAME})\n\n"
        f"🔗 Official Episode Link:\n{row['official_url']}"
    )


async def send_episode(app, eid):
    row = get_episode(eid)
    if not row or row["sent"]:
        return
    text = format_episode(row)
    try:
        if row["poster_url"]:
            await app.bot.send_photo(chat_id=CHANNEL_ID, photo=row["poster_url"], caption=text)
        else:
            await app.bot.send_message(chat_id=CHANNEL_ID, text=text)
        con = db()
        con.execute("UPDATE episodes SET sent=1 WHERE id=?", (eid,))
        con.commit()
        con.close()
        log.info("Published episode %s", eid)
    except Exception:
        log.exception("Failed to publish episode %s", eid)


async def scheduled_job(context: ContextTypes.DEFAULT_TYPE):
    await send_episode(context.application, context.job.data)


def schedule_episode(app, row):
    release = datetime.fromisoformat(row["release_at"]).replace(tzinfo=TZ)
    now = datetime.now(TZ)
    if release <= now or row["sent"]:
        return
    app.job_queue.run_once(
        scheduled_job,
        when=release,
        data=row["id"],
        name=f"episode_{row['id']}",
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return await deny(update)
    await update.message.reply_text(
        "🤖 OTT Notification Bot\n\n"
        "/add - Add episode\n"
        "/list - Upcoming episodes\n"
        "/publish ID - Publish now\n"
        "/cancel ID - Cancel scheduled job\n"
        "/delete ID - Delete episode"
    )


async def add_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return await deny(update)
    await update.message.reply_text("Series name?")
    return ADD_SERIES


async def ask(update, text, next_state):
    await update.message.reply_text(text)
    return next_state


async def add_series(update, context):
    context.user_data["series"] = update.message.text.strip()
    return await ask(update, "Season number?", ADD_SEASON)


async def add_season(update, context):
    try:
        context.user_data["season"] = int(update.message.text.strip())
    except ValueError:
        return await ask(update, "Please enter a number for season.", ADD_SEASON)
    return await ask(update, "Episode number?", ADD_EPISODE)


async def add_episode(update, context):
    try:
        context.user_data["episode"] = int(update.message.text.strip())
    except ValueError:
        return await ask(update, "Please enter a number for episode.", ADD_EPISODE)
    return await ask(update, "Episode name/title?", ADD_TITLE)


async def add_title(update, context):
    context.user_data["title"] = update.message.text.strip()
    return await ask(update, "Language?", ADD_LANGUAGE)


async def add_language(update, context):
    context.user_data["language"] = update.message.text.strip()
    return await ask(update, f"Release date/time in {TZ_NAME}?\nExample: 2026-08-20 20:30", ADD_RELEASE)


async def add_release(update, context):
    value = update.message.text.strip()
    try:
        dt = datetime.strptime(value, "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
        if dt <= datetime.now(TZ):
            return await ask(update, "That time is in the past. Enter a future date/time.", ADD_RELEASE)
        context.user_data["release_at"] = dt.isoformat()
    except ValueError:
        return await ask(update, "Invalid format. Use YYYY-MM-DD HH:MM", ADD_RELEASE)
    return await ask(update, "Official/legal episode URL?", ADD_URL)


async def add_url(update, context):
    url = update.message.text.strip()
    if not (url.startswith("https://") or url.startswith("http://")):
        return await ask(update, "Please enter a valid http(s) URL.", ADD_URL)
    context.user_data["official_url"] = url
    return await ask(update, "Poster URL? Send `-` if you don't want a poster.", ADD_POSTER)


async def add_poster(update, context):
    poster = update.message.text.strip()
    context.user_data["poster_url"] = "" if poster == "-" else poster
    d = context.user_data
    con = db()
    cur = con.execute("""
        INSERT INTO episodes
        (series,season,episode,title,language,release_at,official_url,poster_url,created_at)
        VALUES (?,?,?,?,?,?,?,?,?)
    """, (
        d["series"], d["season"], d["episode"], d["title"], d["language"],
        d["release_at"], d["official_url"], d["poster_url"],
        datetime.now(TZ).isoformat()
    ))
    eid = cur.lastrowid
    con.commit()
    row = con.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone()
    con.close()
    schedule_episode(context.application, row)
    context.user_data.clear()
    await update.message.reply_text(f"✅ Episode added. ID: {eid}\n\n{format_episode(row)}")
    return ConversationHandler.END


async def cancel_add(update, context):
    context.user_data.clear()
    await update.message.reply_text("Cancelled.")
    return ConversationHandler.END


async def list_eps(update, context):
    if not is_admin(update):
        return await deny(update)
    con = db()
    rows = con.execute("SELECT * FROM episodes WHERE sent=0 ORDER BY release_at").fetchall()
    con.close()
    if not rows:
        return await update.message.reply_text("No upcoming episodes.")
    lines = []
    for r in rows[:30]:
        lines.append(f"ID {r['id']} — {r['series']} S{r['season']}E{r['episode']} — {r['release_at']} {TZ_NAME}")
    await update.message.reply_text("\n".join(lines))


async def publish(update, context):
    if not is_admin(update):
        return await deny(update)
    if not context.args or not context.args[0].isdigit():
        return await update.message.reply_text("Usage: /publish ID")
    eid = int(context.args[0])
    await send_episode(context.application, eid)
    await update.message.reply_text(f"📢 Publish requested for ID {eid}.")


async def cancel_job(update, context):
    if not is_admin(update):
        return await deny(update)
    if not context.args or not context.args[0].isdigit():
        return await update.message.reply_text("Usage: /cancel ID")
    eid = int(context.args[0])
    jobs = context.application.job_queue.get_jobs_by_name(f"episode_{eid}")
    for job in jobs:
        job.schedule_removal()
    await update.message.reply_text(f"🛑 Scheduled job cancelled for ID {eid}.")


async def delete(update, context):
    if not is_admin(update):
        return await deny(update)
    if not context.args or not context.args[0].isdigit():
        return await update.message.reply_text("Usage: /delete ID")
    eid = int(context.args[0])
    jobs = context.application.job_queue.get_jobs_by_name(f"episode_{eid}")
    for job in jobs:
        job.schedule_removal()
    con = db()
    cur = con.execute("DELETE FROM episodes WHERE id=?", (eid,))
    con.commit()
    con.close()
    await update.message.reply_text("🗑️ Deleted." if cur.rowcount else "ID not found.")


async def post_init(app):
    init_db()
    con = db()
    rows = con.execute("SELECT * FROM episodes WHERE sent=0").fetchall()
    con.close()
    for row in rows:
        schedule_episode(app, row)
    log.info("Restored %d scheduled episodes.", len(rows))


def main():
    application = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .build()
    )

    conv = ConversationHandler(
        entry_points=[CommandHandler("add", add_start)],
        states={
            ADD_SERIES: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_series)],
            ADD_SEASON: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_season)],
            ADD_EPISODE: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_episode)],
            ADD_TITLE: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_title)],
            ADD_LANGUAGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_language)],
            ADD_RELEASE: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_release)],
            ADD_URL: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_url)],
            ADD_POSTER: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_poster)],
        },
        fallbacks=[CommandHandler("canceladd", cancel_add)],
    )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(conv)
    application.add_handler(CommandHandler("list", list_eps))
    application.add_handler(CommandHandler("publish", publish))
    application.add_handler(CommandHandler("cancel", cancel_job))
    application.add_handler(CommandHandler("delete", delete))

    log.info("OTT Notification Bot is running...")
    application.run_polling()


if __name__ == "__main__":
    main()
