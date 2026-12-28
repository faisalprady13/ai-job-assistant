"""Build a SYNTHETIC jobbot database for demos, screenshots and end-to-end tests (no real data).

    python scripts/make_fixture_db.py /tmp/fixture.db
    JOBBOT_DB=/tmp/fixture.db JOBBOT_CONFIG=config.example.yaml python -m jobbot.web
"""
from __future__ import annotations

import datetime as dt
import json
import os
import random
import sys
from pathlib import Path

out = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/jobbot-fixture.db").resolve()
for suffix in ("", "-wal", "-shm"):
    Path(f"{out}{suffix}").unlink(missing_ok=True)
os.environ["JOBBOT_DB"] = str(out)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobbot import stages  # noqa: E402  (needs JOBBOT_DB set first)
from jobbot.common import db, now_utc  # noqa: E402

random.seed(7)
con = db()
D = lambda days: (now_utc() - dt.timedelta(days=days)).isoformat()  # noqa: E731
COMPANIES = ["Acme Cloud", "Brightwave", "Coral Labs", "Datanest", "Everloop", "Fernweh Travel", "Gridline", "Helio AI",
             "Inkwell", "Junoflow", "Kestrel Health", "Lumen Systems", "Moss & Pine", "Northstar", "Orbit Commerce",
             "Pixelfarm", "Quanta Docs", "Riverbank Games"]
TITLES = ["Senior Frontend Engineer", "Full-Stack Engineer", "AI Engineer", "Java Backend Engineer", "Frontend Developer"]
# the documented example first: 5 → 3 interview / 1 rejected / 1 ghosted → 2 round 2 / 1 rejected → … → offer
PATHS = [
    ["interview_invite", "interview_invite", "interview_invite", "offer"],
    ["interview_invite", "interview_invite", "rejection"],
    ["interview_invite", "rejection"],
    ["rejection"],
    "ghost",
    ["interview_invite", "assessment", "interview_invite", "rejection"],
    ["rejection"], ["interview_invite"], [], ["interview_invite", "interview_invite"], ["rejection"], [],
    ["assessment", "rejection"], ["interview_invite", "rejection"], "ghost", ["rejection"],
    ["interview_invite", "interview_invite", "interview_invite", "rejection"], [],
]
n = 0
for i, path in enumerate(PATHS):
    ghost = path == "ghost"
    days = 110 if ghost else random.randint(15, 80)
    track = ["primary", "primary", "ai", "java", "dx"][i % 5]
    con.execute("INSERT INTO applications(company,title,url,at,result,source,track,language,score,ats) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (COMPANIES[i], TITLES[i % len(TITLES)], "https://example.com/jobs/" + str(i), D(days), "submitted",
                 ["bot", "bot", "manual", "email"][i % 4], track, ["en", "en", "de"][i % 3], [72, 76, 81, 85, 90][i % 5],
                 ["ashby", "greenhouse", "personio", "lever"][i % 4]))
    aid = con.execute("SELECT last_insert_rowid()").fetchone()[0]
    con.execute("INSERT INTO stages(app_id,kind,round,label,at,source) VALUES(?,?,?,?,?,?)",
                (aid, "applied", 0, "Applied", D(days), "app"))
    d = days
    for ev in ([] if ghost else path):
        d -= random.randint(4, 10)
        n += 1
        con.execute("INSERT INTO email_events(msg_id,received_at,company,title,event,summary,app_id,notified) "
                    "VALUES(?,?,?,?,?,?,?,1)",
                    (f"<fixture-{n}>", D(max(d, 1)), COMPANIES[i], TITLES[i % len(TITLES)], ev,
                     f"{COMPANIES[i]} sent a {ev.replace('_', ' ')}.", aid))
con.commit()
stages.rebuild_all(con, 90)

metrics = {
    "week": "2026-W01", "pipeline": [{"stage": s, "n": v} for s, v in [("Seen", 812), ("Passed free filters", 64),
               ("Scored by Claude", 64), ("Match ≥70", 9), ("Sent to Telegram", 9), ("You acted", 7), ("Applied", 4)]],
    "filters": [{"reason": r, "n": v} for r, v in [("older than 24h", 420), ("not a tech title", 230),
                ("on-site outside Berlin", 61), ("score 42", 12), ("location", 9)]],
    "score_hist": [{"bin": f"{b}–{b + 9}", "n": v} for b, v in zip(range(0, 100, 10), [9, 7, 8, 6, 9, 8, 8, 5, 3, 1])],
    "boards": [{"kind": "ashby", "slug": "helio-ai", "days": 28, "ok_days": 28, "fresh": 14, "err": None, "matches": 3},
               {"kind": "greenhouse", "slug": "gridline", "days": 28, "ok_days": 28, "fresh": 22, "err": None, "matches": 2}],
    "apply_health": {"submitted": 3, "failed": 0, "manual_fallbacks_28d": {"CAPTCHA": 2, "needs your input": 1}},
    "llm_calls": {"haiku": 41, "sonnet": 9},
}
con.execute("INSERT INTO reports(week,created_at,metrics_json,narrative,code_ideas) VALUES(?,?,?,?,?)",
            ("2026-W01", D(1), json.dumps(metrics),
             "Synthetic demo week. 18 applications tracked; the AI track converts best so far, but samples are small.\n\n"
             "Two Lever applications hit a CAPTCHA and went to manual.",
             json.dumps(["Detect disabled submit buttons on Personio forms before clicking."])))
con.execute("INSERT INTO proposals(week,type,params_json,title,rationale) VALUES(?,?,?,?,?)",
            ("2026-W01", "set_threshold", json.dumps({"value": 75}), "Raise the match threshold to 75",
             "In the last 4 weeks you skipped 8 of 12 matches scored 70–79."))
con.execute("INSERT INTO proposals(week,type,params_json,title,rationale) VALUES(?,?,?,?,?)",
            ("2026-W01", "add_extra_fact", json.dumps({"question": "Do you have work references?", "text": ""}),
             "Answer once: “Do you have work references?”", "2 applications went to manual because the bot couldn't answer this."))
con.commit()
print(f"fixture DB written to {out}")
