# Telegram AI Support Bot

A lightweight customer-support bot for small businesses that sell through Telegram.
It answers common questions instantly, uses an LLM for everything else, remembers
each conversation, and hands the chat to a human when the customer asks.

## Features
- **Instant FAQ answers** from `faq.json` (fuzzy matching, multilingual aliases — works with English and Persian)
- **LLM fallback** through any OpenAI-compatible `/chat/completions` endpoint (OpenAI, OpenRouter, a self-hosted model, …), grounded on your FAQ
- **Conversation memory** per customer in SQLite
- **Human handoff**: `/human` routes the chat to an admin, `/bot` switches the assistant back on
- **No server needed**: long polling, a single dependency (`requests`)
- **Tested**: `python -m unittest test_bot`

## Quick start
```bash
pip install -r requirements.txt
cp .env.example .env          # fill in BOT_TOKEN (from @BotFather) and optional LLM settings
export $(grep -v '^#' .env | xargs)
python bot.py
```

| Variable | Required | Description |
|---|---|---|
| `BOT_TOKEN` | yes | Token from @BotFather |
| `ADMIN_CHAT_ID` | no | Chat that receives handoffs and unanswered questions |
| `BUSINESS_NAME` | no | Used in greetings and the LLM prompt |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | no | Any OpenAI-compatible endpoint; without them the bot uses FAQ + handoff only |
| `FAQ_THRESHOLD` | no | Match sensitivity, default `0.62` |

## How it works
```
customer message ──► FAQ match? ──yes──► reply
                         │no
                         ▼
                   LLM configured? ──yes──► grounded LLM reply
                         │no / error
                         ▼
               polite holding reply + forward to admin
```

## Roadmap
- Webhook mode for serverless hosting
- n8n version of the same flow (Telegram Trigger → FAQ lookup → AI Agent → reply)
- Admin commands to edit the FAQ from Telegram

## Need something similar?
I build Telegram bots, n8n / Make automations, Python tools and AI integrations for businesses.
Contact: Telegram [@DarkByte000023](https://t.me/DarkByte000023)

License: MIT
