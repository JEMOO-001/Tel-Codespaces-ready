# Telegram Multi-Connection Bridge

This project gives your Telegram bot multiple connection options:

- Polling mode (`getUpdates`)
- Webhook mode (local HTTP endpoint)
- Relay mode to another HTTP service (`REPLY_MODE=http_relay`)

## 1) Setup

```powershell
cd "D:\claudeCode CLI\telegram_bridge"
Copy-Item .env.example .env
```

Edit `.env` and set at minimum:

- `TELEGRAM_BOT_TOKEN`
- `BRIDGE_MODE` (`polling` or `webhook`)
- `REPLY_MODE` (`echo` or `http_relay`)

## 2) Run Polling

```powershell
cd "D:\claudeCode CLI\telegram_bridge"
python bot_bridge.py
```

## 3) Run Webhook Server

Set `BRIDGE_MODE=webhook` in `.env`, then run:

```powershell
cd "D:\claudeCode CLI\telegram_bridge"
python bot_bridge.py
```

## 4) Register/Delete Webhook on Telegram

```powershell
cd "D:\claudeCode CLI\telegram_bridge"
python bot_bridge.py --set-webhook "https://your-domain.com/telegram"
python bot_bridge.py --delete-webhook
```

If `WEBHOOK_SECRET_TOKEN` is set in `.env`, it is sent during webhook setup and verified on inbound requests.

## 5) Connect to Another Service

Set these in `.env`:

- `REPLY_MODE=http_relay`
- `RELAY_URL=https://your-service.example/reply`
- Optional: `RELAY_BEARER_TOKEN=...`

Inbound Telegram text is sent as JSON:

```json
{
  "message": "user text",
  "chat_id": 123,
  "user_id": 456,
  "timestamp": 1710000000
}
```

Expected relay response can be either plain text or JSON containing one of:

- `reply`
- `response`
- `text`
- `message`

## 6) Run In GitHub Codespaces

1. Publish this folder to GitHub as a new repo.
2. In GitHub: `Code` -> `Codespaces` -> `Create codespace on main`.
3. Add repo secret: `TELEGRAM_BOT_TOKEN`.
4. In Codespaces terminal:

```bash
cp .env.example .env
echo "TELEGRAM_BOT_TOKEN=${TELEGRAM_BOT_TOKEN}" >> .env
python bot_bridge.py
```

Notes:
- Do not commit `.env`.
- Keep token in Codespaces secrets, not in repository files.

## Security

- Do not hardcode tokens in source files.
- Keep `.env` private.
- If a bot token is exposed in chat or logs, rotate it in Telegram BotFather immediately.
