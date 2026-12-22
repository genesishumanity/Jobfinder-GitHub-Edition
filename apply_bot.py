"""Poll Telegram for button taps and commands, update the application tracker.

Runs from a short GitHub Actions cron (no server). Only the configured chat is
obeyed. Nothing is ever sent to employers from here.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import apply_tracker as tracker

API = "https://api.telegram.org/bot{token}/{method}"
RECORDS_PATH = os.path.join("output", "telegram_notified.json")


def _api(method, payload):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    data = urllib.parse.urlencode(
        {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in payload.items()}
    ).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(API.format(token=token, method=method), data=data), timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            reason = str(json.load(exc).get("description", ""))[:160]
        except (ValueError, OSError, AttributeError):
            reason = ""
        print(f"Telegram {method} failed: HTTP {exc.code} {reason}")  # never print the token/URL
        return {"ok": False, "code": exc.code}
    except Exception as exc:
        print(f"Telegram {method} failed: {type(exc).__name__}")
    return {"ok": False}


def _records():
    try:
        with open(RECORDS_PATH, encoding="utf-8") as handle:
            return json.load(handle).get("records", {})
    except (OSError, ValueError):
        return {}


def handle_update(update, state, chat_id):
    """Process one Telegram update. Returns True if the tracker changed."""
    callback = update.get("callback_query")
    if callback:
        message = callback.get("message") or {}
        if str((message.get("chat") or {}).get("id")) != chat_id:
            return False
        parsed = tracker.parse_callback(callback.get("data"))
        if not parsed:
            _api("answerCallbackQuery", {"callback_query_id": callback["id"]})
            return False
        jid, action = parsed
        status = tracker.apply_action(state, jid, action)
        if not status:  # inert status button
            _api("answerCallbackQuery", {"callback_query_id": callback["id"]})
            return False
        _api("answerCallbackQuery", {"callback_query_id": callback["id"], "text": tracker.STATUS_LABEL[status]})
        _api("editMessageReplyMarkup", {
            "chat_id": chat_id, "message_id": message.get("message_id"),
            "reply_markup": tracker.keyboard(jid, status),
        })
        return True

    message = update.get("message") or {}
    if str((message.get("chat") or {}).get("id")) != chat_id:
        return False
    command = str(message.get("text", "")).strip().split()[:1]
    if command and command[0].split("@")[0] in ("/takip", "/ozet", "/start"):
        _api("sendMessage", {"chat_id": chat_id, "text": tracker.summary_text(state, _records())})
    return False


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("Apply bot disabled: TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required.")
        return 0

    state = tracker.load_state()
    result = _api("getUpdates", {
        "offset": state["offset"], "timeout": 0,
        "allowed_updates": ["callback_query", "message"],
    })
    updates = result.get("result") or [] if result.get("ok") else []
    if result.get("code") == 409:  # someone else receives this bot's messages
        hook = (_api("getWebhookInfo", {}).get("result") or {}).get("url", "")
        # Public log: only the hosting domain, never the address itself.
        owner = ".".join((urllib.parse.urlsplit(hook).hostname or "").split(".")[-2:])
        print("::error::Button taps are not reaching this bot: " + (f"a webhook on {owner} receives them" if hook else "another program is polling the same bot"))
    changed = 0
    for update in updates:
        if handle_update(update, state, chat_id):
            changed += 1
        state["offset"] = max(state["offset"], int(update["update_id"]) + 1)

    # Daily nudge for applications with no news for a week (once, 06:00-06:59 UTC).
    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    if now.hour == 6 and state["last_reminder"] != today:
        text = tracker.stale_reminder(state, _records(), now)
        state["last_reminder"] = today
        if text:
            _api("sendMessage", {"chat_id": chat_id, "text": text})

    tracker.save_state(state)
    print(f"Apply bot: {len(updates)} update(s), {changed} tracker change(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
