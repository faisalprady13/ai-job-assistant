"""Always-on Telegram listener: handles button taps + commands.

Only messages from YOUR chat id are obeyed; anyone else who finds the bot is ignored.
"""
from __future__ import annotations

import datetime as dt
import subprocess
import sys
import time
from pathlib import Path

from . import telegram as tg
from .stages import record_application
from .common import ROOT, db, kv_get, kv_set, load_env, log, now_utc, set_status, setup_logging

PY = sys.executable
HELP = ("<b>jobbot</b>\n/status: stats\n/run: check for jobs now\n/pause, /resume: stop/start the 30-min checks\n"
        "/applied: last 10 applications\n/report: this week's review + dashboard link\n/mail: latest job emails\n\nCards: ✅ Apply · 🧪 Preview (fills the form, no submit) · 📄 Letter · ❌ Skip")


def spawn(*args):
    subprocess.Popen([PY, "-m", *args], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def on_callback(con, cb):
    data = cb.get("data", "")
    if str(cb["message"]["chat"]["id"]) != tg.chat_id():
        return
    if data == "noop":
        return tg.answer_callback(cb["id"])
    action, _, rid = data.partition(":")
    row = con.execute("SELECT rowid AS id, * FROM jobs WHERE rowid=?", (rid,)).fetchone()
    if not row:
        return tg.answer_callback(cb["id"], "Unknown job")
    mid = cb["message"]["message_id"]
    con.execute("INSERT INTO actions(at, job_uid, action) VALUES(?,?,?)",
                (now_utc().isoformat(), row["uid"], {"a": "apply", "p": "preview", "l": "letter", "s": "skip",
                                                    "m": "mark_applied"}.get(action, action)))
    con.commit()
    if action == "a":
        if row["status"] in ("applying", "applied"):
            return tg.answer_callback(cb["id"], f"Already {row['status']}")
        tg.answer_callback(cb["id"], "Applying…")
        tg.edit_buttons(mid, [[("⏳ Applying…", "noop")]])
        spawn("jobbot.apply", str(row["id"]))
    elif action == "p":
        tg.answer_callback(cb["id"], "Filling form for preview (~1 min)…")
        spawn("jobbot.apply", str(row["id"]), "--preview")
    elif action == "l":
        tg.answer_callback(cb["id"])
        if row["cover_pdf"] and Path(row["cover_pdf"]).exists():
            tg.send_document(Path(row["cover_pdf"]), "Cover letter", reply_to=mid)
        tg.send(f"<b>Cover letter</b>\n\n{tg.esc(row['cover_letter'])}\n\n<b>Pitch</b>\n{tg.esc(row['pitch'])}", reply_to=mid)
    elif action == "s":
        set_status(con, row["uid"], "skipped", "you skipped")
        tg.answer_callback(cb["id"], "Skipped")
        tg.edit_buttons(mid, [[("❌ Skipped", "noop")]])
    elif action == "m":
        record_application(con, row, source="manual", detail="marked applied in Telegram")
        set_status(con, row["uid"], "applied", "manual")
        tg.answer_callback(cb["id"], "Marked as applied")
        tg.edit_buttons(mid, [[("✅ Applied (manual)", "noop")]])


def on_message(con, msg):
    if str(msg["chat"]["id"]) != tg.chat_id():
        log.warning("ignored message from unknown chat %s", msg["chat"]["id"])
        return
    cmd = (msg.get("text") or "").split()[0].split("@")[0].lower() if msg.get("text") else ""
    if cmd == "/status":
        c = dict(con.execute("SELECT status, count(*) FROM jobs GROUP BY status").fetchall())
        day = (now_utc() - dt.timedelta(days=1)).isoformat()
        seen = con.execute("SELECT count(*) FROM jobs WHERE first_seen>?", (day,)).fetchone()[0]
        last = kv_get(con, "last_check", "never")
        tg.send(f"<b>Status</b> {'⏸ paused' if kv_get(con, 'paused') else '▶️ running'}\nLast check: {last[:16].replace('T', ' ')} UTC\n"
                f"Seen (24h): {seen}\nMatches sent: {c.get('notified', 0)} · Applied: {c.get('applied', 0)} · "
                f"Manual: {c.get('manual', 0)} · Skipped: {c.get('skipped', 0)}\nTotal seen: {sum(c.values())}")
    elif cmd == "/run":
        tg.send("🔎 Checking now…")
        spawn("jobbot.check", "--force", "--report")
    elif cmd == "/pause":
        kv_set(con, "paused", True)
        tg.send("⏸ Paused. /resume to restart.")
    elif cmd == "/resume":
        kv_set(con, "paused", False)
        tg.send("▶️ Resumed.")
    elif cmd == "/report":
        r = con.execute("SELECT week FROM reports ORDER BY week DESC LIMIT 1").fetchone()
        o = con.execute("SELECT count(*) n, sum(outcome='rejected') rej, sum(outcome='offer') off, "
                        "sum(outcome='ghosted') gh, sum(outcome='in_progress') prog FROM applications "
                        "WHERE result='submitted'").fetchone()
        props = con.execute("SELECT count(*) FROM proposals WHERE status='open'").fetchone()[0]
        tg.send(f"📊 <b>jobbot</b>{f' · last report {r[0]}' if r else ''}\n"
                f"Applications: {o['n']} · in progress {o['prog'] or 0} · offers {o['off'] or 0} · "
                f"rejected {o['rej'] or 0} · ghosted {o['gh'] or 0}\n"
                f"💡 {props} open proposal(s)\n👉 On your Mac: http://localhost:8787")
    elif cmd == "/mail":
        rows = con.execute("SELECT received_at, event, company, summary FROM email_events WHERE event!='other' "
                           "ORDER BY received_at DESC LIMIT 5").fetchall()
        last = kv_get(con, "mail_last_sync")
        tg.send(("\n\n".join(f"<b>{r['event'].replace('_', ' ')}</b> · {tg.esc(r['company'])} · {r['received_at'][:10]}\n"
                              f"{tg.esc(r['summary'])}" for r in rows) or "No job emails yet.")
                + f"\n\n<i>Last Gmail sync: {(last or 'never')[:16].replace('T', ' ')} UTC</i>")
    elif cmd == "/applied":
        rows = con.execute("SELECT * FROM applications ORDER BY at DESC LIMIT 10").fetchall()
        tg.send("\n".join(f"{r['at'][:10]} · {r['result']} · {tg.esc(r['title'])} @ {tg.esc(r['company'])}" for r in rows)
                or "No applications yet.")
    else:
        tg.send(HELP)


def main():
    setup_logging("listener")
    load_env()
    con = db()
    log.info("listener up")
    offset = kv_get(con, "tg_offset", 0)
    errors = 0
    while True:
        try:
            ups = tg.call("getUpdates", http_timeout=70, offset=offset, timeout=50,
                          allowed_updates=["message", "callback_query"])
            for u in ups:
                offset = u["update_id"] + 1
                kv_set(con, "tg_offset", offset)
                try:
                    if "callback_query" in u:
                        cb = u["callback_query"]
                        log.info("button %s from chat %s", cb.get("data"), cb["message"]["chat"]["id"])
                        on_callback(con, u["callback_query"])
                    elif "message" in u:
                        m = u["message"]
                        log.info("message %r from chat %s", (m.get("text") or "")[:50], m["chat"]["id"])
                        on_message(con, m)
                except Exception as e:
                    log.exception("handler error: %s", e)
            errors = 0
        except Exception as e:
            errors += 1
            log.warning("poll error %d/3: %s", errors, e)
            if errors >= 3:  # stale network state (e.g. after sleep/Wi-Fi change): let launchd start a fresh process
                log.error("too many poll errors; exiting so launchd restarts the listener")
                sys.exit(1)
            time.sleep(10)


if __name__ == "__main__":
    main()
