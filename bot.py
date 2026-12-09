#!/usr/bin/env python3
"""Safe Telegram Bot API starter for Render.

This bot uses a BotFather bot token only. It does NOT ask for Telegram
phone numbers, login codes, 2FA passwords, or personal-account sessions.
"""

import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Optional

import aiohttp
from aiohttp import web
from motor.motor_asyncio import AsyncIOMotorClient
from telegram import Update
from telegram.constants import ChatType
from telegram.error import Forbidden, RetryAfter, TelegramError
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
)

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("safe_telegram_bot")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "0"))
MONGO_URI = os.getenv("MONGO_URI", "").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
WEATHER_API_KEY = os.getenv("WEATHER_API_KEY", "").strip()
NEWS_API_KEY = os.getenv("NEWS_API_KEY", "").strip()
PORT = int(os.getenv("PORT", "10000"))

mongo_client: Optional[AsyncIOMotorClient] = None
users_collection = None
started_at = datetime.now(timezone.utc)


def is_owner(update: Update) -> bool:
    return bool(update.effective_user and OWNER_ID and update.effective_user.id == OWNER_ID)


async def save_user(user) -> None:
    """Record users who explicitly started the bot (opt-in)."""
    if users_collection is None or user is None:
        return
    doc = {
        "_id": str(user.id),
        "user_id": user.id,
        "first_name": user.first_name or "",
        "username": user.username or "",
        "opted_in": True,
        "updated_at": datetime.now(timezone.utc),
    }
    await users_collection.update_one({"_id": doc["_id"]}, {"$set": doc}, upsert=True)


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if user:
        await save_user(user)
    await update.effective_message.reply_text(
        "Welcome! This bot uses Telegram's official Bot API.\n\n"
        "Use /help to see commands. Use /stop any time to opt out of bot messages."
    )


async def stop_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if user and users_collection is not None:
        await users_collection.update_one(
            {"_id": str(user.id)},
            {"$set": {"opted_in": False, "updated_at": datetime.now(timezone.utc)}},
        )
    await update.effective_message.reply_text(
        "You have opted out of broadcast messages. You can use /start to opt in again."
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Available commands:\n"
        "/start - Start and opt in\n"
        "/stop - Opt out of broadcasts\n"
        "/help - Show this help\n"
        "/ping - Check bot response\n"
        "/id - Show your Telegram ID\n"
        "/ai <question> - Optional AI answer\n"
        "/weather <city> - Optional weather lookup\n"
        "/news [topic] - Optional India news\n\n"
        "Owner commands:\n"
        "/stats - Subscriber count\n"
        "/broadcast <message> - Message opted-in users only"
    )


async def ping_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text("Pong! Bot is responding. ✅")


async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    chat = update.effective_chat
    await update.effective_message.reply_text(
        f"Your user ID: {user.id if user else 'unknown'}\n"
        f"Chat ID: {chat.id if chat else 'unknown'}"
    )


async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_owner(update):
        await update.effective_message.reply_text("Owner only.")
        return
    if users_collection is None:
        await update.effective_message.reply_text("MongoDB is not configured; persistent stats are unavailable.")
        return
    total = await users_collection.count_documents({"opted_in": True})
    opted_out = await users_collection.count_documents({"opted_in": False})
    uptime = datetime.now(timezone.utc) - started_at
    await update.effective_message.reply_text(
        f"Bot stats\nOpted-in users: {total}\nOpted-out users: {opted_out}\nUptime: {str(uptime).split('.')[0]}"
    )


async def broadcast_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_owner(update):
        await update.effective_message.reply_text("Owner only.")
        return
    message = " ".join(context.args).strip()
    if not message:
        await update.effective_message.reply_text("Usage: /broadcast Your message")
        return
    if users_collection is None:
        await update.effective_message.reply_text("MongoDB is required for subscriber broadcasts.")
        return

    await update.effective_message.reply_text("Starting broadcast to opted-in users only…")
    sent = failed = 0
    cursor = users_collection.find({"opted_in": True}, {"user_id": 1})
    async for item in cursor:
        target = item.get("user_id")
        if not target:
            continue
        try:
            await context.bot.send_message(chat_id=int(target), text=message)
            sent += 1
            await asyncio.sleep(0.08)
        except RetryAfter as exc:
            await asyncio.sleep(float(exc.retry_after) + 1)
            try:
                await context.bot.send_message(chat_id=int(target), text=message)
                sent += 1
            except TelegramError:
                failed += 1
        except (Forbidden, TelegramError, ValueError):
            failed += 1
    await update.effective_message.reply_text(f"Broadcast finished. Sent: {sent}; failed: {failed}.")


async def ai_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    prompt = " ".join(context.args).strip()
    if not prompt:
        await update.effective_message.reply_text("Usage: /ai What is photosynthesis?")
        return
    if not GROQ_API_KEY:
        await update.effective_message.reply_text("AI feature is not configured yet.")
        return
    # Tell users their prompt is sent to the configured AI provider.
    await update.effective_message.reply_text("Sending your question to the configured AI service…")
    payload = {
        "model": "openai/gpt-oss-120b",
        "messages": [
            {"role": "system", "content": "Answer clearly and safely. Match the user's language."},
            {"role": "user", "content": prompt[:8000]},
        ],
        "temperature": 0.4,
        "max_tokens": 1200,
    }
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    timeout = aiohttp.ClientTimeout(total=45)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post("https://api.groq.com/openai/v1/chat/completions", json=payload, headers=headers) as response:
                data = await response.json(content_type=None)
                if response.status != 200:
                    log.warning("Groq returned HTTP %s", response.status)
                    await update.effective_message.reply_text("AI service returned an error. Please try later.")
                    return
        answer = data.get("choices", [{}])[0].get("message", {}).get("content", "No answer returned.")
        for offset in range(0, len(answer), 3900):
            await update.effective_message.reply_text(answer[offset:offset + 3900])
    except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, IndexError, TypeError):
        log.exception("AI request failed")
        await update.effective_message.reply_text("AI request failed. Please try again later.")


async def weather_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    city = " ".join(context.args).strip()
    if not city:
        await update.effective_message.reply_text("Usage: /weather Patna")
        return
    if not WEATHER_API_KEY:
        await update.effective_message.reply_text("Weather feature is not configured yet.")
        return
    url = "https://api.openweathermap.org/data/2.5/weather"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
            async with session.get(url, params={"q": city, "appid": WEATHER_API_KEY, "units": "metric"}) as response:
                data = await response.json(content_type=None)
                if response.status != 200:
                    await update.effective_message.reply_text("City not found or weather provider error.")
                    return
        main = data.get("main", {})
        desc = data.get("weather", [{}])[0].get("description", "Unknown")
        await update.effective_message.reply_text(
            f"Weather: {data.get('name', city)}\n"
            f"Temperature: {main.get('temp', 'N/A')}°C\n"
            f"Feels like: {main.get('feels_like', 'N/A')}°C\n"
            f"Condition: {desc}\nHumidity: {main.get('humidity', 'N/A')}%"
        )
    except (aiohttp.ClientError, asyncio.TimeoutError):
        log.exception("Weather request failed")
        await update.effective_message.reply_text("Weather lookup failed. Please try later.")


async def news_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not NEWS_API_KEY:
        await update.effective_message.reply_text("News feature is not configured yet.")
        return
    topic = " ".join(context.args).strip()
    url = "https://newsapi.org/v2/everything" if topic else "https://newsapi.org/v2/top-headlines"
    params = {"apiKey": NEWS_API_KEY, "pageSize": 5, "language": "en"}
    params.update({"q": topic, "sortBy": "publishedAt"} if topic else {"country": "in"})
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
            async with session.get(url, params=params) as response:
                data = await response.json(content_type=None)
                if response.status != 200:
                    await update.effective_message.reply_text("News provider error. Please try later.")
                    return
        articles = data.get("articles", [])[:5]
        if not articles:
            await update.effective_message.reply_text("No articles found.")
            return
        lines = []
        for index, article in enumerate(articles, 1):
            title = article.get("title") or "Untitled"
            link = article.get("url") or ""
            lines.append(f"{index}. {title}\n{link}")
        await update.effective_message.reply_text("\n\n".join(lines)[:3900], disable_web_page_preview=True)
    except (aiohttp.ClientError, asyncio.TimeoutError):
        log.exception("News request failed")
        await update.effective_message.reply_text("News lookup failed. Please try later.")


async def health_handler(request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "service": "safe-telegram-bot"})


async def start_health_server() -> web.AppRunner:
    app = web.Application()
    app.router.add_get("/", health_handler)
    app.router.add_get("/health", health_handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host="0.0.0.0", port=PORT)
    await site.start()
    log.info("Health server listening on port %s", PORT)
    return runner


async def post_init(application: Application) -> None:
    global mongo_client, users_collection
    if MONGO_URI:
        mongo_client = AsyncIOMotorClient(MONGO_URI, serverSelectionTimeoutMS=7000)
        await mongo_client.admin.command("ping")
        users_collection = mongo_client["safe_telegram_bot"]["users"]
        log.info("MongoDB connected")
    else:
        log.warning("MONGO_URI not set: subscribers will not persist across restarts")
    application.bot_data["health_runner"] = await start_health_server()


async def post_shutdown(application: Application) -> None:
    runner = application.bot_data.get("health_runner")
    if runner:
        await runner.cleanup()
    if mongo_client:
        mongo_client.close()


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is required")
    if not OWNER_ID:
        raise RuntimeError("OWNER_ID environment variable is required")

    application = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    application.add_handler(CommandHandler("start", start_cmd))
    application.add_handler(CommandHandler("stop", stop_cmd))
    application.add_handler(CommandHandler("help", help_cmd))
    application.add_handler(CommandHandler("ping", ping_cmd))
    application.add_handler(CommandHandler("id", id_cmd))
    application.add_handler(CommandHandler("stats", stats_cmd))
    application.add_handler(CommandHandler("broadcast", broadcast_cmd))
    application.add_handler(CommandHandler("ai", ai_cmd))
    application.add_handler(CommandHandler("weather", weather_cmd))
    application.add_handler(CommandHandler("news", news_cmd))

    log.info("Starting bot polling")
    application.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
