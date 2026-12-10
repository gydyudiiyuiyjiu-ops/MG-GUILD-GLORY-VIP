
import os
import re
import sqlite3
import secrets
import string
import hmac
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, HTTPException
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler
)

# =========================
# CONFIG
# =========================

BOT_TOKEN = os.environ["9055620523:AAHQmL7sgcU9qayGu1Driz28RP3UnfGQzJ8"]
ADMIN_IDS = {8686670529}

CHANNELS = [
    {
        "name": "MG GUILD GLORY",
        "chat_id": "@mg_guild_glory",
        "link": "https://t.me/mg_guild_glory"
    }
]

WEBHOOK_URL = os.environ["WEBHOOK_URL"].rstrip("/")
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]

DB_PATH = os.getenv("DATABASE_PATH", "/data/keys.db")


# =========================
# DATABASE
# =========================

def db_connect():
    folder = os.path.dirname(DB_PATH)
    if folder:
        os.makedirs(folder, exist_ok=True)

    db = sqlite3.connect(DB_PATH, timeout=20)
    db.row_factory = sqlite3.Row
    return db


def init_db():
    with db_connect() as db:
        db.execute("""
        CREATE TABLE IF NOT EXISTS keys (
            license_key TEXT PRIMARY KEY,
            used_by INTEGER,
            created_at TEXT,
            expires_at TEXT
        )
        """)


def current_time():
    return datetime.now(timezone.utc)


# =========================
# BOT
# =========================

bot = ApplicationBuilder().token(BOT_TOKEN).build()


# =========================
# JOIN KEYBOARD
# =========================

def join_keyboard():
    buttons = []

    for ch in CHANNELS:
        buttons.append([
            InlineKeyboardButton(
                "🌐 " + ch["name"],
                url=ch["link"]
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            "✅ I've Joined — Verify",
            callback_data="verify"
        )
    ])

    return InlineKeyboardMarkup(buttons)


async def check_channels(user_id):
    missing = []
    errors = []

    for ch in CHANNELS:
        try:
            member = await bot.bot.get_chat_member(
                ch["chat_id"], user_id
            )

            if member.status not in (
                "creator", "administrator", "member"
            ):
                if not (
                    member.status == "restricted"
                    and member.is_member
                ):
                    missing.append(ch["name"])

        except Exception as e:
            print("Channel Error:", ch["name"], str(e))
            errors.append(ch["name"])

    return missing, errors


async def show_join(update):
    await update.message.reply_text(
        "🛡 JOIN REQUIRED CHANNELS\n\n"
        "বট ব্যবহার করতে নিচের Channel-এ Join করুন।\n"
        "তারপর Verify চাপুন।",
        reply_markup=join_keyboard()
    )


# =========================
# START
# =========================

async def start(update, context):
    missing, errors = await check_channels(
        update.effective_user.id
    )

    if missing or errors:
        await show_join(update)
        return

    await update.message.reply_text(
        "👑 ᴹᴳメGUILD GLORY VIP KEY\n\n"
        "✅ Channel Verified!\n\n"
        "🔑 Redeem: /redeem YOUR_KEY\n"
        "📋 Status: /myaccess"
    )


# =========================
# VERIFY
# =========================

async def verify(update, context):
    query = update.callback_query
    await query.answer()

    missing, errors = await check_channels(
        query.from_user.id
    )

    if errors:
        await query.message.reply_text(
            "⚠️ Channel যাচাই করা যাচ্ছে না।\n"
            "Bot-কে Channel Admin করুন এবং Chat ID পরীক্ষা করুন।"
        )
        return

    if missing:
        await query.message.reply_text(
            "❌ এখনো Join করা হয়নি:\n"
            + "\n".join(missing),
            reply_markup=join_keyboard()
        )
        return

    await query.message.reply_text(
        "✅ ALL CHANNELS VERIFIED!\n\n"
        "Welcome to MG GUILD GLORY VIP KEY!\n\n"
        "Redeem: /redeem YOUR_KEY"
    )


# =========================
# ADMIN GENERATE
# =========================

def create_key():
    alphabet = string.ascii_uppercase + string.digits

    while True:
        key = "MG-" + "".join(
            secrets.choice(alphabet) for _ in range(4)
        ) + "-" + "".join(
            secrets.choice(alphabet) for _ in range(4)
        )

        with db_connect() as db:
            exists = db.execute(
                "SELECT 1 FROM keys WHERE license_key=?",
                (key,)
            ).fetchone()

            if not exists:
                db.execute(
                    "INSERT INTO keys (license_key, created_at) VALUES (?, ?)",
                    (key, current_time().isoformat())
                )
                return key


async def genkey(update, context):
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ Admin Only!")
        return

    try:
        count = int(context.args[0]) if context.args else 1
    except ValueError:
        await update.message.reply_text("ব্যবহার: /genkey 5")
        return

    if not 1 <= count <= 20:
        await update.message.reply_text("১ থেকে ২০টি Key তৈরি করা যাবে।")
        return

    keys = [create_key() for _ in range(count)]

    await update.message.reply_text(
        "✅ VIP KEYS CREATED\n\n"
        + "\n".join(keys)
        + "\n\n⏳ Duration: 24 Hours\n♻️ Single Use"
    )


# =========================
# REDEEM
# =========================

async def redeem(update, context):
    user_id = update.effective_user.id

    if not context.args:
        await update.message.reply_text(
            "ব্যবহার: /redeem MG-XXXX-XXXX"
        )
        return

    missing, errors = await check_channels(user_id)

    if errors or missing:
        await show_join(update)
        return

    key = context.args[0].upper()

    if not re.fullmatch(r"MG-[A-Z0-9]{4}-[A-Z0-9]{4}", key):
        await update.message.reply_text("❌ Invalid Key Format!")
        return

    db = db_connect()

    try:
        db.execute("BEGIN IMMEDIATE")

        row = db.execute(
            "SELECT * FROM keys WHERE license_key=?",
            (key,)
        ).fetchone()

        if not row:
            await update.message.reply_text("❌ Key Not Found!")
            return

        if row["used_by"] is not None:
            await update.message.reply_text("❌ Key Already Used!")
            return

        expiry = current_time() + timedelta(hours=24)

        db.execute(
            "UPDATE keys SET used_by=?, expires_at=? WHERE license_key=?",
            (user_id, expiry.isoformat(), key)
        )

        db.commit()

        await update.message.reply_text(
            "✅ LICENSE ACTIVATED!\n\n"
            "👑 MG GUILD GLORY VIP\n"
            "⏳ Duration: 24 Hours\n"
            "♻️ Single Use\n"
            "📅 Expires: "
            + expiry.strftime("%Y-%m-%d %H:%M UTC")
        )

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


# =========================
# MY ACCESS
# =========================

async def myaccess(update, context):
    user_id = update.effective_user.id

    with db_connect() as db:
        row = db.execute(
            "SELECT expires_at FROM keys WHERE used_by=? ORDER BY expires_at DESC LIMIT 1",
            (user_id,)
        ).fetchone()

    if not row:
        await update.message.reply_text("❌ No VIP Access Found!")
        return

    expiry = datetime.fromisoformat(row["expires_at"])
    remaining = expiry - current_time()

    if remaining.total_seconds() <= 0:
        await update.message.reply_text("⌛ VIP Access Expired!")
        return

    hours = int(remaining.total_seconds() // 3600)
    minutes = int((remaining.total_seconds() % 3600) // 60)

    await update.message.reply_text(
        f"✅ VIP ACTIVE\n⏳ Remaining: {hours}h {minutes}m"
    )


# =========================
# HANDLERS
# =========================

bot.add_handler(CommandHandler("start", start))
bot.add_handler(CommandHandler("genkey", genkey))
bot.add_handler(CommandHandler("redeem", redeem))
bot.add_handler(CommandHandler("myaccess", myaccess))
bot.add_handler(
    CallbackQueryHandler(verify, pattern="^verify$")
)


# =========================
# WEBHOOK
# =========================

@asynccontextmanager
async def lifespan(api):
    init_db()

    await bot.initialize()
    await bot.start()

    await bot.bot.set_webhook(
        WEBHOOK_URL + "/telegram/webhook",
        secret_token=WEBHOOK_SECRET
    )

    yield

    await bot.bot.delete_webhook()
    await bot.stop()
    await bot.shutdown()


api = FastAPI(lifespan=lifespan)


@api.get("/")
async def home():
    return {
        "status": "online",
        "project": "MG GUILD GLORY VIP KEY"
    }


@api.get("/health")
async def health():
    return {"status": "healthy"}


@api.post("/telegram/webhook")
async def webhook(request: Request):

    secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token", ""
    )

    if not hmac.compare_digest(secret, WEBHOOK_SECRET):
        raise HTTPException(status_code=403)

    data = await request.json()
    update = Update.de_json(data, bot.bot)

    await bot.process_update(update)

    return {"ok": True}
