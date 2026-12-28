import os
import urllib.parse
import psycopg2
from psycopg2.extras import RealDictCursor
import threading
from flask import Flask, request, jsonify
from flask_cors import CORS
import telebot
from telebot import types

BOT_TOKEN = os.environ.get("BOT_TOKEN", "9292350263:AAEgoesvyInSyWtPsLsSih1MI0Yye9sFUtc")
ADMIN_IDS_RAW = os.environ.get("ADMIN_IDS", "7135904959")
ADMIN_IDS = [int(x.strip()) for x in ADMIN_IDS_RAW.split(",") if x.strip().isdigit()]

SUPPORT_USERNAME = os.environ.get("SUPPORT_USERNAME", "Superwallat24").lstrip("@")
SUPPORT_LINK = os.environ.get("SUPPORT_LINK", f"https://t.me/{SUPPORT_USERNAME}")

WEB_APP_URL = os.environ.get(
    "WEB_APP_URL",
    "https://mdkawsar61234-a11y.github.io/Super-wallat-24-7/",
).strip()

AGENTS = {
    "bKash": os.environ.get("BKASH_NUMBER", "01838174153").strip(),
    "Nagad": os.environ.get("NAGAD_NUMBER", "01626675078").strip(),
}

DB_PATH = os.environ.get("DB_PATH", "superwallet.db")

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
app = Flask(__name__)
CORS(app)


def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            balance REAL DEFAULT 0.0,
            total_deposit REAL DEFAULT 0.0,
            total_withdraw REAL DEFAULT 0.0
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            tx_type TEXT,
            method TEXT,
            account_no TEXT,
            trx_id TEXT,
            amount REAL,
            status TEXT DEFAULT 'Pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.commit()
    conn.close()


def ensure_user(user_id, username=""):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    if not row:
        cur.execute(
            "INSERT INTO users (user_id, username) VALUES (?, ?)",
            (user_id, username or ""),
        )
        conn.commit()
    elif username and row["username"] != username:
        cur.execute(
            "UPDATE users SET username = ? WHERE user_id = ?",
            (username, user_id),
        )
        conn.commit()
    conn.close()


def notify_admins(text, reply_markup=None):
    for admin_id in ADMIN_IDS:
        try:
            bot.send_message(admin_id, text, reply_markup=reply_markup)
        except Exception as e:
            print(f"Admin notify error ({admin_id}):", e)


init_db()


@app.route("/", methods=["GET"])
def home():
    return jsonify({"status": "ok", "service": "Super wallat 24/7 API"})


@app.route("/api/state", methods=["GET"])
def api_state():
    user_id = request.args.get("user_id", type=int)
    username = request.args.get("username", default="", type=str)
    if not user_id:
        return jsonify({"error": "user_id required"}), 400

    ensure_user(user_id, username)
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    user = dict(cur.fetchone())

    cur.execute(
        "SELECT id, tx_type, method, account_no, trx_id, amount, status, created_at "
        "FROM transactions WHERE user_id = ? ORDER BY id DESC LIMIT 30",
        (user_id,),
    )
    history = [dict(r) for r in cur.fetchall()]
    conn.close()

    return jsonify(
        {
            "user": user,
            "agents": AGENTS,
            "support_link": SUPPORT_LINK,
            "history": history,
        }
    )


@app.route("/api/deposit", methods=["POST"])
def api_deposit():
    data = request.get_json(force=True) or {}
    user_id = int(data.get("user_id", 0))
    username = str(data.get("username", ""))
    method = str(data.get("method", "bKash"))
    amount = float(data.get("amount", 0))
    trx_id = str(data.get("trx_id", "")).strip()

    if not user_id or amount <= 0 or not trx_id:
        return jsonify({"error": "সব তথ্য সঠিকভাবে দিন"}), 400
    if method not in AGENTS:
        return jsonify({"error": "ভুল পেমেন্ট মেথড"}), 400

    ensure_user(user_id, username)
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO transactions (user_id, tx_type, method, account_no, trx_id, amount, status) "
        "VALUES (?, 'Deposit', ?, ?, ?, ?, 'Pending')",
        (user_id, method, AGENTS[method], trx_id, amount),
    )
    tx_id = cur.lastrowid
    conn.commit()
    conn.close()

    kb = types.InlineKeyboardMarkup()
    kb.add(
        types.InlineKeyboardButton("✅ Approve", callback_data=f"dep_ok:{tx_id}"),
        types.InlineKeyboardButton("❌ Reject", callback_data=f"dep_no:{tx_id}"),
    )
    notify_admins(
        f"📥 <b>নতুন ডিপোজিট রিকোয়েস্ট (#{tx_id})</b>\n"
        f"ইউজার: <code>{user_id}</code> (@{username or 'N/A'})\n"
        f"মেথড: <b>{method}</b> ({AGENTS[method]})\n"
        f"TrxID: <code>{trx_id}</code>\n"
        f"পরিমাণ: <b>৳{amount:.2f}</b>",
        reply_markup=kb,
    )
    return jsonify({"ok": True, "tx_id": tx_id})


@app.route("/api/withdraw", methods=["POST"])
def api_withdraw():
    data = request.get_json(force=True) or {}
    user_id = int(data.get("user_id", 0))
    username = str(data.get("username", ""))
    method = str(data.get("method", "bKash"))
    account_no = str(data.get("account_no", "")).strip()
    amount = float(data.get("amount", 0))

    if not user_id or amount <= 0 or not account_no:
        return jsonify({"error": "সব তথ্য সঠিকভাবে দিন"}), 400
    if method not in AGENTS:
        return jsonify({"error": "ভুল পেমেন্ট মেথড"}), 400

    ensure_user(user_id, username)
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    if not row or float(row["balance"]) < amount:
        conn.close()
        return jsonify({"error": "পর্যাপ্ত ব্যালেন্স নেই"}), 400

    cur.execute(
        "UPDATE users SET balance = balance - ? WHERE user_id = ?",
        (amount, user_id),
    )
    cur.execute(
        "INSERT INTO transactions (user_id, tx_type, method, account_no, trx_id, amount, status) "
        "VALUES (?, 'Withdraw', ?, ?, '-', ?, 'Pending')",
        (user_id, method, account_no, amount),
    )
    tx_id = cur.lastrowid
    conn.commit()
    conn.close()

    kb = types.InlineKeyboardMarkup()
    kb.add(
        types.InlineKeyboardButton("✅ Paid", callback_data=f"wd_ok:{tx_id}"),
        types.InlineKeyboardButton("❌ Reject & Refund", callback_data=f"wd_no:{tx_id}"),
    )
    notify_admins(
        f"📤 <b>নতুন উইথড্র রিকোয়েস্ট (#{tx_id})</b>\n"
        f"ইউজার: <code>{user_id}</code> (@{username or 'N/A'})\n"
        f"মেথড: <b>{method}</b>\n"
        f"নম্বর: <code>{account_no}</code>\n"
        f"পরিমাণ: <b>৳{amount:.2f}</b>",
        reply_markup=kb,
    )
    return jsonify({"ok": True, "tx_id": tx_id})


@bot.message_handler(commands=["start"])
def cmd_start(message):
    ensure_user(message.from_user.id, message.from_user.username or "")
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    if WEB_APP_URL.startswith("https://"):
        kb.add(
            types.KeyboardButton(
                "📱 Open Super wallat 24/7",
                web_app=types.WebAppInfo(url=WEB_APP_URL),
            )
        )
    kb.add(types.KeyboardButton("💬 Support"))
    bot.send_message(
        message.chat.id,
        "স্বাগতম <b>Super wallat 24/7</b>-এ!\nনিচের বাটন থেকে ড্যাশবোর্ড খুলুন।",
        reply_markup=kb,
    )


@bot.message_handler(func=lambda m: m.text == "💬 Support")
def cmd_support(message):
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("সাপোর্টে কথা বলুন", url=SUPPORT_LINK))
    bot.send_message(message.chat.id, "২৪/৭ সাপোর্ট টিমের সাথে যোগাযোগ করুন:", reply_markup=kb)



@bot.callback_query_handler(func=lambda call: True)
def on_callback(call):
    try:
        print("CALLBACK RECEIVED:", call.from_user.id, call.data, flush=True)
        if call.from_user.id not in ADMIN_IDS:
            bot.answer_callback_query(call.id, "অনুমতি নেই", show_alert=True)
            return

        parts = (call.data or "").split(":")
        if len(parts) != 2:
            bot.answer_callback_query(call.id, "ভুল ডাটা", show_alert=True)
            return

        action, tx_id = parts[0], int(parts[1])

        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,))
        tx = cur.fetchone()
        if not tx or tx["status"] != "Pending":
            conn.close()
            bot.answer_callback_query(call.id, "ইতিমধ্যে প্রসেস হয়েছে", show_alert=True)
            return

        user_id = tx["user_id"]
        amount = float(tx["amount"])

        if action == "dep_ok":
            cur.execute("UPDATE transactions SET status = 'Approved' WHERE id = ?", (tx_id,))
            cur.execute(
                "UPDATE users SET balance = balance + ?, total_deposit = total_deposit + ? WHERE user_id = ?",
                (amount, amount, user_id),
            )
            conn.commit()
            bot.send_message(user_id, f"✅ আপনার <b>৳{amount:.2f}</b> ডিপোজিট অনুমোদিত হয়েছে।")
            bot.edit_message_text(call.message.text + "\n\n✅ <b>Approved</b>", call.message.chat.id, call.message.message_id)
        elif action == "dep_no":
            cur.execute("UPDATE transactions SET status = 'Rejected' WHERE id = ?", (tx_id,))
            conn.commit()
            bot.send_message(user_id, f"❌ আপনার <b>৳{amount:.2f}</b> ডিপোজিট বাতিল করা হয়েছে।")
            bot.edit_message_text(call.message.text + "\n\n❌ <b>Rejected</b>", call.message.chat.id, call.message.message_id)
        elif action == "wd_ok":
            cur.execute("UPDATE transactions SET status = 'Paid' WHERE id = ?", (tx_id,))
            cur.execute(
                "UPDATE users SET total_withdraw = total_withdraw + ? WHERE user_id = ?",
                (amount, user_id),
            )
            conn.commit()
            bot.send_message(user_id, f"✅ আপনার <b>৳{amount:.2f}</b> উইথড্র পেইড করা হয়েছে।")
            bot.edit_message_text(call.message.text + "\n\n✅ <b>Paid</b>", call.message.chat.id, call.message.message_id)
        elif action == "wd_no":
            cur.execute("UPDATE transactions SET status = 'Rejected' WHERE id = ?", (tx_id,))
            cur.execute(
                "UPDATE users SET balance = balance + ? WHERE user_id = ?",
                (amount, user_id),
            )
            conn.commit()
            bot.send_message(user_id, f"❌ আপনার <b>৳{amount:.2f}</b> উইথড্র বাতিল হয়ে ব্যালেন্স ফেরত এসেছে।")
            bot.edit_message_text(call.message.text + "\n\n❌ <b>Rejected & Refunded</b>", call.message.chat.id, call.message.message_id)

        conn.close()
        bot.answer_callback_query(call.id, "আপডেট হয়েছে")
    except Exception as e:
        print("CALLBACK ERR:", repr(e), flush=True)
        try:
            bot.answer_callback_query(call.id, "এরর হয়েছে, লগ দেখুন", show_alert=True)
        except Exception:
            pass

def run_bot():
    bot.remove_webhook()
    bot.infinity_polling(skip_pending=True, timeout=20, long_polling_timeout=20)

@app.route(f"/{BOT_TOKEN}", methods=["POST"])
def telegram_webhook():
    raw = request.get_data(as_text=True)
    print("WEBHOOK RAW:", raw[:300], flush=True)
    try:
        data = request.get_json(force=True, silent=True) or {}
        if "callback_query" in data:
            cb = telebot.types.CallbackQuery.de_json(data["callback_query"])
            print("DIRECT CB:", cb.id, cb.data, flush=True)
            on_callback(cb)
            return "OK", 200
        update = telebot.types.Update.de_json(data)
        bot.process_new_updates([update])
    except Exception as e:
        print("WEBHOOK ERR:", repr(e), flush=True)
    return "OK", 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
    threading.Thread(target=run_bot, daemon=True).start()
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
