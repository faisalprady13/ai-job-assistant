"""Interactive setup: Telegram bot token + chat id, optional Adzuna keys → .env

    .venv/bin/python -m jobbot.setup
"""
from __future__ import annotations

import time

import requests

from .common import ROOT


def main():
    env_path = ROOT / ".env"
    env = {}
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()

    print("\n1) Telegram bot\n   • Open Telegram, message @BotFather, send /newbot, pick a name.\n   • Paste the token it gives you.")
    tok = input(f"   Token [{'keep existing' if env.get('TELEGRAM_BOT_TOKEN') else 'required'}]: ").strip() or env.get("TELEGRAM_BOT_TOKEN", "")
    me = requests.get(f"https://api.telegram.org/bot{tok}/getMe", timeout=20).json()
    if not me.get("ok"):
        raise SystemExit(f"   ✗ Token rejected: {me.get('description')}")
    user = me["result"]["username"]
    env["TELEGRAM_BOT_TOKEN"] = tok
    print(f"   ✓ Bot @{user}\n\n2) Open https://t.me/{user} and press START (or send /start). Waiting…")
    chat = None
    for _ in range(90):
        ups = requests.get(f"https://api.telegram.org/bot{tok}/getUpdates", params={"timeout": 2}, timeout=20).json()
        for u in ups.get("result", []):
            m = u.get("message")
            if m and m["chat"]["type"] == "private":
                chat = m["chat"]["id"]
        if chat:
            break
        time.sleep(2)
    if not chat:
        raise SystemExit("   ✗ Didn't see your /start. Run setup again.")
    env["TELEGRAM_CHAT_ID"] = str(chat)
    requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                  json={"chat_id": chat, "text": "✅ jobbot connected. Job matches will appear here."}, timeout=20)
    print(f"   ✓ Chat id {chat}; check Telegram for a hello message.")

    print("\n3) Adzuna (optional, adds many Berlin jobs). Free keys at https://developer.adzuna.com/signup\n   Press Enter to skip.")
    aid = input("   App ID: ").strip()
    if aid:
        env["ADZUNA_APP_ID"] = aid
        env["ADZUNA_APP_KEY"] = input("   App Key: ").strip()

    print("\n4) Gmail (optional, tracks replies to your applications; read-only)\n"
          "   Needs 2-Step Verification. Create an app password at https://myaccount.google.com/apppasswords\n"
          "   Press Enter to skip.")
    gpw = input("   App password (16 chars): ").strip().replace(" ", "")
    if gpw:
        import imaplib
        addr = input(f"   Gmail address [{env.get('GMAIL_ADDRESS', '')}]: ").strip() or env.get("GMAIL_ADDRESS", "")
        M = imaplib.IMAP4_SSL("imap.gmail.com", 993)
        M.login(addr, gpw)
        M.select("INBOX", readonly=True)
        M.logout()
        env["GMAIL_ADDRESS"], env["GMAIL_APP_PASSWORD"] = addr, gpw
        print("   ✓ Gmail login works (opened read-only)")

    env_path.write_text("".join(f"{k}={v}\n" for k, v in env.items()))
    env_path.chmod(0o600)
    print(f"\n✓ Saved {env_path} (chmod 600). Next: ./install.sh")


if __name__ == "__main__":
    main()
