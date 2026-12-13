"""
Telegram AI Support Bot
-----------------------
A small, dependency-light Telegram bot for small businesses:
  * answers common questions instantly from a local FAQ (faq.json)
  * falls back to any OpenAI-compatible LLM endpoint for free-form questions
  * remembers the last few messages per customer (SQLite)
  * hands the conversation to a human admin with /human

Runs with long polling, so it needs no public server or webhook.
Only dependency: `requests`.
"""
import json
import os
import sqlite3
import time
import logging
from difflib import SequenceMatcher

import requests

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_CHAT_ID = os.environ.get("ADMIN_CHAT_ID", "")          # optional
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "")            # e.g. https://api.openai.com/v1
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-4o-mini")
BUSINESS_NAME = os.environ.get("BUSINESS_NAME", "Our shop")
DB_PATH = os.environ.get("DB_PATH", "bot.db")
FAQ_PATH = os.environ.get("FAQ_PATH", "faq.json")
FAQ_THRESHOLD = float(os.environ.get("FAQ_THRESHOLD", "0.62"))
HISTORY_TURNS = 6

API = f"https://api.telegram.org/bot{BOT_TOKEN}"
log = logging.getLogger("support-bot")


# ---------- storage ----------
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS messages ("
        "id INTEGER PRIMARY KEY, chat_id INTEGER, role TEXT, text TEXT, ts REAL)"
    )
    conn.execute("CREATE TABLE IF NOT EXISTS handoff (chat_id INTEGER PRIMARY KEY, ts REAL)")
    return conn


def save(conn, chat_id, role, text):
    conn.execute("INSERT INTO messages(chat_id, role, text, ts) VALUES (?,?,?,?)",
                 (chat_id, role, text, time.time()))
    conn.commit()


def history(conn, chat_id, n=HISTORY_TURNS):
    rows = conn.execute(
        "SELECT role, text FROM messages WHERE chat_id=? ORDER BY id DESC LIMIT ?",
        (chat_id, n)).fetchall()
    return [{"role": r, "content": t} for r, t in reversed(rows)]


def in_handoff(conn, chat_id):
    return conn.execute("SELECT 1 FROM handoff WHERE chat_id=?", (chat_id,)).fetchone() is not None


def set_handoff(conn, chat_id, on=True):
    if on:
        conn.execute("INSERT OR REPLACE INTO handoff VALUES (?,?)", (chat_id, time.time()))
    else:
        conn.execute("DELETE FROM handoff WHERE chat_id=?", (chat_id,))
    conn.commit()


# ---------- answering ----------
def load_faq(path=FAQ_PATH):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def normalize(s):
    return " ".join(s.lower().replace("?", "").replace("؟", "").split())


def faq_answer(question, faq, threshold=FAQ_THRESHOLD):
    """Return (answer, score) for the closest FAQ entry, or (None, best_score)."""
    q = normalize(question)
    best, best_score = None, 0.0
    for item in faq:
        for variant in [item["q"], *item.get("aliases", [])]:
            score = SequenceMatcher(None, q, normalize(variant)).ratio()
            if score > best_score:
                best, best_score = item["a"], score
    return (best, best_score) if best_score >= threshold else (None, best_score)


def llm_answer(question, past, faq):
    if not (LLM_BASE_URL and LLM_API_KEY):
        return None
    context = "\n".join(f"Q: {i['q']}\nA: {i['a']}" for i in faq)
    system = (f"You are the customer support assistant of {BUSINESS_NAME}. "
              "Answer briefly and politely in the customer's language. "
              "Use only the facts below; if you do not know, say a human will reply soon.\n\n"
              + context)
    messages = [{"role": "system", "content": system}, *past, {"role": "user", "content": question}]
    try:
        r = requests.post(f"{LLM_BASE_URL.rstrip('/')}/chat/completions",
                          headers={"Authorization": f"Bearer {LLM_API_KEY}"},
                          json={"model": LLM_MODEL, "messages": messages, "temperature": 0.3},
                          timeout=40)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:  # network errors, quota, bad key
        log.warning("LLM call failed: %s", e)
        return None


# ---------- telegram ----------
def tg(method, **params):
    r = requests.post(f"{API}/{method}", json=params, timeout=60)
    data = r.json()
    if not data.get("ok"):
        log.warning("Telegram %s failed: %s", method, data)
    return data


def handle(conn, faq, msg):
    chat_id = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()
    if not text:
        return
    if text == "/start":
        tg("sendMessage", chat_id=chat_id,
           text=f"Hi! I'm the assistant of {BUSINESS_NAME}. Ask me anything, or send /human to talk to a person.")
        return
    if text == "/human":
        set_handoff(conn, chat_id, True)
        tg("sendMessage", chat_id=chat_id, text="Got it. A team member will reply here shortly.")
        if ADMIN_CHAT_ID:
            name = msg["from"].get("username") or msg["from"].get("first_name", "")
            tg("sendMessage", chat_id=ADMIN_CHAT_ID, text=f"Customer {name} ({chat_id}) asked for a human.")
        return
    if text == "/bot":
        set_handoff(conn, chat_id, False)
        tg("sendMessage", chat_id=chat_id, text="The assistant is back on.")
        return

    save(conn, chat_id, "user", text)
    if in_handoff(conn, chat_id):
        if ADMIN_CHAT_ID:
            tg("forwardMessage", chat_id=ADMIN_CHAT_ID, from_chat_id=chat_id, message_id=msg["message_id"])
        return

    answer, _ = faq_answer(text, faq)
    if answer is None:
        answer = llm_answer(text, history(conn, chat_id)[:-1], faq)
    if answer is None:
        answer = "Thanks for your message! A team member will get back to you soon."
        if ADMIN_CHAT_ID:
            tg("forwardMessage", chat_id=ADMIN_CHAT_ID, from_chat_id=chat_id, message_id=msg["message_id"])
    save(conn, chat_id, "assistant", answer)
    tg("sendMessage", chat_id=chat_id, text=answer)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not BOT_TOKEN:
        raise SystemExit("Set BOT_TOKEN first (see README).")
    conn, faq, offset = db(), load_faq(), 0
    log.info("Bot started with %d FAQ entries", len(faq))
    while True:
        try:
            data = requests.get(f"{API}/getUpdates",
                                params={"offset": offset, "timeout": 50}, timeout=60).json()
            for upd in data.get("result", []):
                offset = upd["update_id"] + 1
                if "message" in upd:
                    handle(conn, faq, upd["message"])
        except requests.RequestException as e:
            log.warning("Network problem, retrying in 5s: %s", e)
            time.sleep(5)


if __name__ == "__main__":
    main()
