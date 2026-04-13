#!/usr/bin/env python3
import argparse
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, Optional, Set
from urllib import error, parse, request


def load_dotenv(path: str = ".env") -> None:
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip().lstrip("\ufeff")
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


class TelegramAPI:
    def __init__(self, token: str, timeout: int = 30):
        self.base = f"https://api.telegram.org/bot{token}"
        self.timeout = timeout

    def _post(self, method: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(
            f"{self.base}/{method}",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=self.timeout + 10) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw)
        except error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Telegram HTTP {e.code}: {body}") from e
        except error.URLError as e:
            raise RuntimeError(f"Telegram network error: {e}") from e

    def get_updates(self, offset: Optional[int], timeout: int) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"timeout": timeout}
        if offset is not None:
            payload["offset"] = offset
        return self._post("getUpdates", payload)

    def send_message(self, chat_id: int, text: str) -> None:
        self._post("sendMessage", {"chat_id": chat_id, "text": text})

    def set_webhook(self, url: str, secret_token: Optional[str] = None) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"url": url}
        if secret_token:
            payload["secret_token"] = secret_token
        return self._post("setWebhook", payload)

    def delete_webhook(self) -> Dict[str, Any]:
        return self._post("deleteWebhook", {"drop_pending_updates": False})


def parse_allowed_ids(raw: str) -> Set[int]:
    allowed: Set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            allowed.add(int(part))
        except ValueError:
            print(f"Skipping invalid chat id: {part}")
    return allowed


def parse_text_response(body: str) -> str:
    body = body.strip()
    if not body:
        return ""
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return body

    if isinstance(payload, dict):
        for key in ("reply", "response", "text", "message"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value
    return body


def build_reply(text: str, chat_id: int, user_id: Optional[int]) -> str:
    mode = os.getenv("REPLY_MODE", "echo").strip().lower()
    if mode == "echo":
        return f"You said: {text}"

    if mode != "http_relay":
        return f"Unsupported REPLY_MODE: {mode}"

    relay_url = os.getenv("RELAY_URL", "").strip()
    if not relay_url:
        return "RELAY_URL is not configured."

    payload = {
        "message": text,
        "chat_id": chat_id,
        "user_id": user_id,
        "timestamp": int(time.time()),
    }
    data = json.dumps(payload).encode("utf-8")

    headers = {"Content-Type": "application/json"}
    bearer = os.getenv("RELAY_BEARER_TOKEN", "").strip()
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"

    method = os.getenv("RELAY_METHOD", "POST").strip().upper() or "POST"

    req = request.Request(relay_url, data=data, headers=headers, method=method)
    try:
        with request.urlopen(req, timeout=60) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            parsed = parse_text_response(body)
            return parsed or "Relay returned an empty response."
    except Exception as exc:
        return f"Relay error: {exc}"


def process_update(api: TelegramAPI, update: Dict[str, Any], allowed_chat_ids: Optional[Set[int]]) -> None:
    message = update.get("message") or update.get("edited_message")
    if not message:
        return

    text = message.get("text")
    if not text:
        return

    chat = message.get("chat", {})
    chat_id = chat.get("id")
    if not isinstance(chat_id, int):
        return

    if allowed_chat_ids and chat_id not in allowed_chat_ids:
        return

    from_user = message.get("from", {})
    user_id = from_user.get("id") if isinstance(from_user, dict) else None

    reply = build_reply(text=text, chat_id=chat_id, user_id=user_id)
    if reply:
        api.send_message(chat_id=chat_id, text=reply)


def run_polling(api: TelegramAPI, allowed_chat_ids: Optional[Set[int]], poll_timeout: int) -> None:
    offset: Optional[int] = None
    print("Polling started. Press Ctrl+C to stop.")
    while True:
        try:
            response = api.get_updates(offset=offset, timeout=poll_timeout)
        except Exception as exc:
            print(f"getUpdates error: {exc}")
            time.sleep(2)
            continue

        if not response.get("ok"):
            print(f"Telegram getUpdates failed: {response}")
            time.sleep(2)
            continue

        for update in response.get("result", []):
            try:
                process_update(api, update, allowed_chat_ids)
            except Exception as exc:
                print(f"Error processing update: {exc}")
            update_id = update.get("update_id")
            if isinstance(update_id, int):
                offset = update_id + 1


def run_webhook_server(
    api: TelegramAPI,
    allowed_chat_ids: Optional[Set[int]],
    host: str,
    port: int,
    path: str,
    secret_token: Optional[str],
) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            incoming_path = self.path.split("?", 1)[0]
            if incoming_path != path:
                self.send_response(404)
                self.end_headers()
                return

            if secret_token:
                incoming_secret = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
                if incoming_secret != secret_token:
                    self.send_response(403)
                    self.end_headers()
                    return

            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
                process_update(api, payload, allowed_chat_ids)
            except Exception as exc:
                print(f"Webhook update error: {exc}")

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

        def log_message(self, fmt: str, *args: Any) -> None:
            return

    server = HTTPServer((host, port), Handler)
    print(f"Webhook server listening on http://{host}:{port}{path}")
    server.serve_forever()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Telegram multi-connection bridge")
    parser.add_argument("--set-webhook", dest="set_webhook", default=None, help="Set Telegram webhook URL")
    parser.add_argument("--delete-webhook", action="store_true", help="Delete Telegram webhook")
    return parser.parse_args()


def main() -> int:
    load_dotenv()

    args = parse_args()

    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("Missing TELEGRAM_BOT_TOKEN in environment or .env")
        return 1

    poll_timeout = int(os.getenv("POLL_TIMEOUT", "25"))
    mode = os.getenv("BRIDGE_MODE", "polling").strip().lower()

    allowed_raw = os.getenv("TELEGRAM_ALLOWED_CHAT_IDS", "").strip()
    allowed_chat_ids = parse_allowed_ids(allowed_raw) if allowed_raw else None

    webhook_secret = os.getenv("WEBHOOK_SECRET_TOKEN", "").strip() or None

    api = TelegramAPI(token=token, timeout=max(10, poll_timeout))

    if args.delete_webhook:
        print(api.delete_webhook())
        return 0

    if args.set_webhook:
        print(api.set_webhook(url=args.set_webhook, secret_token=webhook_secret))
        return 0

    if mode == "polling":
        run_polling(api, allowed_chat_ids=allowed_chat_ids, poll_timeout=poll_timeout)
        return 0

    if mode == "webhook":
        host = os.getenv("WEBHOOK_HOST", "0.0.0.0")
        port = int(os.getenv("WEBHOOK_PORT", "8080"))
        path = os.getenv("WEBHOOK_PATH", "/telegram")
        if not path.startswith("/"):
            path = "/" + path

        run_webhook_server(
            api,
            allowed_chat_ids=allowed_chat_ids,
            host=host,
            port=port,
            path=path,
            secret_token=webhook_secret,
        )
        return 0

    print(f"Invalid BRIDGE_MODE: {mode} (use polling or webhook)")
    return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("Stopped.")
        raise SystemExit(0)
