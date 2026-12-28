"""The 30-minute job check: fetch → filter → score → write → notify.

    .venv/bin/python -m jobbot.check            # normal run
    .venv/bin/python -m jobbot.check --dry      # no Telegram; print matches
    .venv/bin/python -m jobbot.check --force    # ignore per-source throttles
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import html as htmlmod
import json
import os
import re
import sys
import time

from . import ai, telegram as tg
from .common import (DATA, ROOT, Job, db, kv_get, kv_set, load_config, load_env, log, now_utc, save_job,
                     set_status, setup_logging)
from .filters import prefilter
from .sources import FETCHERS, save_board_stats, save_etags


def fetch_all(con, cfg, force: bool) -> list[Job]:
    jobs, last = [], kv_get(con, "source_last_run", {})
    hours = cfg["scoring"]["max_age_hours"]
    for name, sc in cfg["sources"].items():
        if not sc.get("enabled"):
            continue
        prev = last.get(name)
        if not force and prev and (now_utc() - dt.datetime.fromisoformat(prev)).total_seconds() < sc.get("every_minutes", 30) * 60 - 90:
            continue
        try:
            got = FETCHERS[name](cfg, hours)
            log.info("source %-14s %4d jobs", name, len(got))
            jobs += got
            last[name] = now_utc().isoformat()
        except Exception as e:
            log.warning("source %s failed: %s", name, e)
    kv_set(con, "source_last_run", last)
    return jobs


def ingest(con, cfg, jobs: list[Job]) -> int:
    new = 0
    for j in jobs:
        if not j.url or con.execute("SELECT 1 FROM jobs WHERE uid=?", (j.uid,)).fetchone():
            continue
        reason = prefilter(j, cfg)
        if not reason and con.execute("SELECT 1 FROM jobs WHERE dedupe_key=? AND status!='filtered'",
                                      (j.dedupe_key,)).fetchone():
            reason = "duplicate of a job already seen"
        save_job(con, j, "filtered" if reason else "pending", reason or "")
        new += not reason
    con.commit()
    return new


def score_pending(con, cfg) -> dict:
    stats = {"scored": [], "error": None}
    sc = cfg["scoring"]
    cutoff = (now_utc() - dt.timedelta(hours=sc["max_age_hours"])).isoformat()
    con.execute("UPDATE jobs SET status='filtered', status_reason='aged out while queued' "
                "WHERE status IN ('pending','ready') AND posted_at < ?", (cutoff,))
    con.commit()
    rows = con.execute("SELECT rowid AS id, * FROM jobs WHERE status='pending' ORDER BY posted_at DESC LIMIT ?",
                       (sc["max_jobs_scored_per_run"],)).fetchall()
    for i in range(0, len(rows), sc["batch_size"]):
        batch = [dict(r) | {"id": str(r["id"])} for r in rows[i:i + sc["batch_size"]]]
        try:
            results = {r["id"]: r for r in ai.score_batch(batch, cfg)}
        except Exception as e:
            log.error("scoring failed (will retry next run): %s", e)
            stats["error"] = str(e)[:200]
            return stats
        for j in batch:
            r = results.get(j["id"])
            if not r:
                continue
            ok = r["location_ok"] and r["ethics_ok"] and r["score"] >= sc["threshold"]
            reason = ("" if ok else "location" if not r["location_ok"] else
                      f"ethics: {r['ethics_note']}" if not r["ethics_ok"] else f"score {r['score']}")
            set_status(con, j["uid"], "ready" if ok else "scored", reason,
                       score=r["score"], score_json=json.dumps(r), language=r["language"])
            log.info("scored %3d %-5s %s @ %s %s", r["score"], "MATCH" if ok else "", j["title"], j["company"], reason)
            stats["scored"].append((r["score"], j["title"], j["company"], reason))
    return stats


def render_pdf(text: str, profile: dict, out_path) -> None:
    from playwright.sync_api import sync_playwright
    contact = " · ".join(htmlmod.escape(str(profile[k]).removeprefix("https://www."))
                         for k in ("city", "email", "phone", "linkedin") if profile.get(k))
    body = "".join(f"<p>{htmlmod.escape(p).replace(chr(10), '<br>')}</p>" for p in text.split("\n\n"))
    doc = f"""<html><head><style>
      body{{font-family:'Helvetica Neue',Arial,sans-serif;font-size:11pt;line-height:1.5;color:#111;margin:0}}
      h1{{font-size:15pt;margin:0 0 2pt}} .c{{color:#555;font-size:9.5pt;margin-bottom:26pt}} p{{margin:0 0 10pt}}
    </style></head><body><h1>{htmlmod.escape(profile["full_name"])}</h1>
    <div class=c>{contact}</div>{body}</body></html>"""
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.set_content(doc)
        pg.pdf(path=str(out_path), format="A4", margin={"top": "22mm", "bottom": "20mm", "left": "22mm", "right": "22mm"})
        b.close()


def card_text(row, s: dict, recent: str | None) -> str:
    e = tg.esc
    age_h = (now_utc() - dt.datetime.fromisoformat(row["posted_at"])).total_seconds() / 3600
    dot = "🟢" if row["score"] >= 85 else "🟡"
    track = {"primary": "Full-stack/Frontend", "ai": "AI/LLM (pivot)", "java": "Java/Spring (pivot)",
             "dx": "DevEx/Tooling (pivot)"}.get(s["track"], s["track"])
    lines = [
        f"{dot} <b>{row['score']}/100 · {e(row['title'])}</b>",
        f"🏢 {e(row['company'])} · 📍 {e(row['location'] or '—')} · 🕐 {age_h:.0f}h ago",
        f"🎯 {track} · {s['seniority']} · {'🇩🇪 DE' if row['language'] == 'de' else '🇬🇧 EN'} · via {row['source']}",
        f"✅ {e(s['why'])}",
        f"⚠️ Gaps: {e(s['gaps'])}",
        f"📍 {e(s['location_note'])}",
    ]
    if recent:
        lines.append(f"🔁 <i>{e(recent)}</i>")
    from .apply import AUTO_ATS
    can_auto = row["ats"] in AUTO_ATS
    lines.append(f"🤖 {'Auto-apply supported' if can_auto else f'Manual apply ({row["ats"] or "external site"}); Apply sends you the link + texts'}")
    lines.append(f'🔗 <a href="{e(row["url"])}">Open posting</a>')
    return "\n".join(lines)


def notify_ready(con, cfg, dry: bool) -> int:
    sent = 0
    rows = con.execute("SELECT rowid AS id, * FROM jobs WHERE status='ready' ORDER BY score DESC").fetchall()
    for row in rows:
        try:
            if not row["cover_letter"]:
                w = ai.write_application(dict(row), cfg, row["language"] or "en")
                safe = re.sub(r"[^A-Za-z0-9]+", "_", row["company"])[:30].strip("_")
                who = re.sub(r"[^A-Za-z0-9]+", "_", cfg["profile"].get("preferred_name", "") + " " +
                             cfg["profile"].get("last_name", "")).strip("_") or "Cover"
                pdf = DATA / "letters" / str(row["id"]) / f"{who}_Cover_Letter_{safe}.pdf"
                pdf.parent.mkdir(parents=True, exist_ok=True)
                render_pdf(w["cover_letter"], cfg["profile"], pdf)
                con.execute("UPDATE jobs SET cover_letter=?, pitch=?, cover_pdf=? WHERE uid=?",
                            (w["cover_letter"], w["pitch"], str(pdf), row["uid"]))
                con.commit()
                row = con.execute("SELECT rowid AS id, * FROM jobs WHERE uid=?", (row["uid"],)).fetchone()
        except Exception as e:
            log.error("writing letter for %s failed (retry next run): %s", row["uid"], e)
            continue
        s = json.loads(row["score_json"])
        days = cfg["apply"]["company_cooldown_days"]
        prev = con.execute("SELECT title, at FROM applications WHERE lower(company)=lower(?) AND result='submitted' "
                           "AND at > ? ORDER BY at DESC", (row["company"], (now_utc() - dt.timedelta(days=days)).isoformat())).fetchone()
        recent = f"You applied to {row['company']} ({prev['title']}) on {prev['at'][:10]}" if prev else None
        text = card_text(row, s, recent)
        if dry:
            print("\n" + text.replace("<b>", "").replace("</b>", "") + "\n---\n" + row["cover_letter"][:400] + "…\n")
            continue
        try:
            mid = tg.send(text, [[("✅ Apply", f"a:{row['id']}"), ("🧪 Preview", f"p:{row['id']}")],
                                 [("📄 Letter", f"l:{row['id']}"), ("❌ Skip", f"s:{row['id']}")]])
            set_status(con, row["uid"], "notified", "", tg_message_id=mid)
            sent += 1
        except Exception as e:
            log.error("telegram send failed (retry next run): %s", e)
            return sent
    return sent


def report(cfg, secs, jobs, new, stats, sent):
    e = tg.esc
    boards = sum(len(v or []) for v in cfg.get("companies", {}).values())
    lines = [f"✅ <b>Check done</b> ({secs:.0f}s)",
             f"🏢 {boards} company boards · {len(jobs)} jobs posted in the last {cfg['scoring']['max_age_hours']}h · "
             f"{new} new &amp; relevant after filters"]
    if stats["scored"]:
        lines.append(f"🤖 Claude scored {len(stats['scored'])}:")
        for sc, title, company, why in sorted(stats["scored"], reverse=True)[:5]:
            lines.append(f"  • {sc} · {e(title[:60])} @ {e(company)}" + (f" <i>({e(why[:60])})</i>" if why else ""))
    if stats["error"]:
        lines.append(f"⚠️ Scoring failed, will retry next run: {e(stats['error'][:150])}")
    lines.append(f"🎯 {sent} new match{'es' if sent != 1 else ''} sent above." if sent else
                 f"No new matches ≥{cfg['scoring']['threshold']} this time. Next automatic check within 30 min.")
    tg.send("\n".join(lines))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="don't send to Telegram")
    ap.add_argument("--force", action="store_true", help="ignore source throttles")
    ap.add_argument("--report", action="store_true", help="send a summary to Telegram when done (used by /run)")
    a = ap.parse_args()
    setup_logging("check")
    load_env()
    lock = open(DATA / ".check.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log.info("another check is running; exiting")
        if a.report:
            tg.send("⏳ A check is already running; any matches will arrive when it finishes.")
        return
    cfg = load_config()
    con = db()
    if kv_get(con, "paused") and not a.force:
        log.info("paused (/resume in Telegram)")
        return
    t0 = time.time()
    try:
        jobs = fetch_all(con, cfg, a.force)
        n = ingest(con, cfg, jobs)
        save_etags()  # only now that every fetched job is in the DB
        save_board_stats(con)
        log.info("fetched %d, %d new candidates after free filters", len(jobs), n)
        stats = score_pending(con, cfg)
        sent = notify_ready(con, cfg, a.dry)
        kv_set(con, "last_check", now_utc().isoformat())
    except Exception as ex:
        log.exception("check crashed")
        if a.report:
            tg.send(f"💥 Check failed: {tg.esc(str(ex)[:200])}\nSee logs/check.log")
        raise
    if a.report and not a.dry:
        report(cfg, time.time() - t0, jobs, n, stats, sent)
    if not a.dry and os.environ.get("GMAIL_APP_PASSWORD") and cfg.get("mail", {}).get("enabled", True):
        try:  # isolated: an email problem must never block job checks
            from . import mail
            mail.sync()
        except Exception as ex:
            log.warning("mail sync failed: %s", str(ex)[:300])


if __name__ == "__main__":
    sys.exit(main())
