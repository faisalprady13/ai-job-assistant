"""Tiny Telegram Bot API client (no extra deps)."""
from __future__ import annotations

import html
import os
from pathlib import Path

import requests

from .common import log

API = "https://api.telegram.org/bot{token}/{method}"


def _token() -> str:
    t = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not t:
        raise RuntimeError("TELEGRAM_BOT_TOKEN missing; run: .venv/bin/python -m jobbot.setup")
    return t


def chat_id() -> str:
    c = os.environ.get("TELEGRAM_CHAT_ID")
    if not c:
        raise RuntimeError("TELEGRAM_CHAT_ID missing; run: .venv/bin/python -m jobbot.setup")
    return c


def call(method: str, http_timeout: int = 30, files=None, **params):
    url = API.format(token=_token(), method=method)
    if files:
        r = requests.post(url, data=params, files=files, timeout=http_timeout)
    else:
        r = requests.post(url, json=params, timeout=http_timeout)
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"telegram {method} failed: {data.get('description')}")
    return data["result"]


def esc(s) -> str:
    return html.escape(str(s or ""), quote=True)


def send(text: str, buttons: list[list[tuple[str, str]]] | None = None, reply_to: int | None = None) -> int:
    params = dict(chat_id=chat_id(), text=text[:4096], parse_mode="HTML", disable_web_page_preview=True)
    if buttons:
        params["reply_markup"] = {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in buttons]}
    if reply_to:
        params["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
    mid = call("sendMessage", **params)["message_id"]
    log.info("sent message %s: %r", mid, text[:60])
    return mid


def edit_buttons(message_id: int, buttons: list[list[tuple[str, str]]] | None):
    markup = {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in (buttons or [])]}
    try:
        call("editMessageReplyMarkup", chat_id=chat_id(), message_id=message_id, reply_markup=markup)
    except RuntimeError as e:
        log.warning("edit buttons: %s", e)


def send_photo(path: Path, caption: str = "", reply_to: int | None = None):
    params = dict(chat_id=chat_id(), caption=caption[:1024], parse_mode="HTML")
    if reply_to:
        params["reply_to_message_id"] = reply_to
    with open(path, "rb") as f:
        # Full-page screenshots are tall; send as document so Telegram doesn't crush them.
        return call("sendDocument", http_timeout=60, files={"document": (path.name, f)}, **params)


def send_document(path: Path, caption: str = "", reply_to: int | None = None):
    return send_photo(path, caption, reply_to)


def answer_callback(cb_id: str, text: str = ""):
    try:
        call("answerCallbackQuery", callback_query_id=cb_id, text=text[:200])
    except RuntimeError as e:
        log.warning("answerCallback: %s", e)
