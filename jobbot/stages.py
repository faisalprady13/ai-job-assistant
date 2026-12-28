"""Application paths: applied → interview rounds / assessment → offer | rejected | ghosted | withdrawn.

Paths are rebuilt idempotently from email events + your manual edits:
  * manual stages (from the dashboard) always win for everything up to your last edit;
  * email-inferred stages are appended for emails received after that edit;
  * "ghosted" is a rule: no news for `mail.ghosted_after_days` and no final outcome.
"""
from __future__ import annotations

import datetime as dt
import json
from collections import defaultdict

from .common import now_utc, parse_time

TERMINAL = {"offer", "rejected", "withdrawn", "ghosted"}
SAME_ROUND_DAYS = 3  # interview invites this close together = reschedule/confirmation, not a new round


# ───────────────────────── recording ─────────────────────────

def record_application(con, job, source: str, result: str = "submitted", detail: str = "",
                       at: str | None = None, company: str | None = None, title: str | None = None) -> int:
    """job = sqlite Row/dict from `jobs`, or None for an application discovered only via email
    (then pass company/title). source: bot | manual | email."""
    j = dict(job) if job is not None else {}
    if company:
        j.setdefault("company", company)
    if title:
        j.setdefault("title", title)
    s = json.loads(j.get("score_json") or "{}") if j.get("score_json") else {}
    at = at or now_utc().isoformat()
    cur = con.execute(
        """INSERT INTO applications(uid,company,title,url,at,result,detail,source,language,track,score,ats)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (j.get("uid"), j.get("company"), j.get("title"), j.get("url"), at, result, detail, source,
         j.get("language"), s.get("track"), j.get("score"), j.get("ats")))
    app_id = cur.lastrowid
    if result == "submitted":
        con.execute("INSERT INTO stages(app_id,kind,round,label,at,source) VALUES(?,?,?,?,?,?)",
                    (app_id, "applied", 0, "Applied", at, "app"))
    con.commit()
    return app_id


def manual_edit(con, app_id: int, stages: list[dict]) -> None:
    """Replace the app's post-'applied' path with the user's version. stages: [{kind, round?, label?, at?}]"""
    times = {r["round"]: r["interview_at"] for r in con.execute(
        "SELECT round, interview_at FROM stages WHERE app_id=? AND kind='interview'", (app_id,))}
    con.execute("DELETE FROM stages WHERE app_id=? AND kind!='applied'", (app_id,))
    now = now_utc().isoformat()
    for st in stages:
        if st["kind"] == "applied":
            continue
        con.execute("INSERT INTO stages(app_id,kind,round,label,at,source,interview_at) VALUES(?,?,?,?,?,?,?)",
                    (app_id, st["kind"], st.get("round"), st.get("label") or default_label(st["kind"], st.get("round")),
                     st.get("at") or now, "manual", times.get(st.get("round")) if st["kind"] == "interview" else None))
    con.execute("UPDATE applications SET detail=COALESCE(detail,'') WHERE id=?", (app_id,))
    con.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                (f"edited:{app_id}", json.dumps(now)))
    con.commit()


def default_label(kind: str, rnd: int | None = None) -> str:
    return {"interview": f"Round {rnd or 1}", "assessment": "Assessment", "offer": "Offer", "rejected": "Rejected",
            "withdrawn": "Withdrawn", "ghosted": "Ghosted", "applied": "Applied"}.get(kind, kind.title())


# ───────────────────────── rebuilding ─────────────────────────

def _set_slot(con, path: list[dict], slot: str | None) -> None:
    """Store the interview time on the current (latest) round."""
    rounds = [r for r in path if r["kind"] == "interview"]
    if slot and rounds:
        rounds[-1]["interview_at"] = slot
        con.execute("UPDATE stages SET interview_at=? WHERE id=?", (slot, rounds[-1]["id"]))


def rebuild(con, app_id: int, ghosted_after_days: int = 90) -> None:
    edited = con.execute("SELECT v FROM kv WHERE k=?", (f"edited:{app_id}",)).fetchone()
    edited_at = parse_time(json.loads(edited["v"])) if edited else None
    con.execute("DELETE FROM stages WHERE app_id=? AND source IN ('email','rule')", (app_id,))
    kept = con.execute("SELECT * FROM stages WHERE app_id=? ORDER BY at, id", (app_id,)).fetchall()
    path = [dict(r) for r in kept]
    rounds = max([r["round"] or 0 for r in path if r["kind"] == "interview"], default=0)
    last_iv = max([parse_time(r["at"]) for r in path if r["kind"] == "interview"], default=None)
    done = any(r["kind"] in TERMINAL - {"ghosted"} for r in path)

    evs = con.execute("SELECT * FROM email_events WHERE app_id=? ORDER BY received_at", (app_id,)).fetchall()
    for e in evs:
        at = parse_time(e["received_at"])
        if done or (edited_at and at <= edited_at):
            continue
        kind, rnd, label = None, None, None
        if e["event"] in ("interview_invite", "interview_update") and e["interview_at"]:
            slot = e["interview_at"]  # a fixed or rescheduled time: the latest one wins
        else:
            slot = None
        if e["event"] == "interview_update":
            _set_slot(con, path, slot)
            continue
        if e["event"] == "interview_invite":
            explicit = e["round_number"]
            if explicit and explicit <= rounds:
                _set_slot(con, path, slot)
                continue  # already have that round
            if not explicit and last_iv and (at - last_iv).days < SAME_ROUND_DAYS:
                _set_slot(con, path, slot)
                continue  # reschedule / confirmation of the same round
            rounds = explicit or rounds + 1
            last_iv = at
            kind, rnd = "interview", rounds
            label = f"Round {rounds}" + (f" · {e['round_hint']}" if e["round_hint"] else "")
        elif e["event"] == "assessment":
            if any(p["kind"] == "assessment" and abs((parse_time(p["at"]) - at).days) < SAME_ROUND_DAYS for p in path):
                continue
            kind = "assessment"
        elif e["event"] in ("offer", "rejection", "withdrawn"):
            kind = {"offer": "offer", "rejection": "rejected", "withdrawn": "withdrawn"}[e["event"]]
            done = True
        if kind:
            row = dict(app_id=app_id, kind=kind, round=rnd, label=label or default_label(kind, rnd),
                       at=at.isoformat(), source="email", email_msg_id=e["msg_id"],
                       interview_at=slot if kind == "interview" else None)
            cur = con.execute("INSERT INTO stages(app_id,kind,round,label,at,source,email_msg_id,interview_at) "
                              "VALUES(?,?,?,?,?,?,?,?)", tuple(row.values()))
            path.append(row | {"id": cur.lastrowid})

    path.sort(key=lambda r: r["at"])
    if path and not any(r["kind"] in TERMINAL for r in path):
        # an interview that is still ahead (or was recent) counts as news
        last = max(t for r in path for t in (parse_time(r["at"]), parse_time(r.get("interview_at"))) if t)
        if (now_utc() - last).days >= ghosted_after_days:
            at = (last + dt.timedelta(days=ghosted_after_days)).isoformat()
            con.execute("INSERT INTO stages(app_id,kind,round,label,at,source) VALUES(?,?,?,?,?,?)",
                        (app_id, "ghosted", None, f"Ghosted ({ghosted_after_days}d no news)", at, "rule"))
            path.append({"kind": "ghosted", "at": at})
    final = path[-1] if path else None
    outcome = final["kind"] if final else None
    if outcome in ("interview", "assessment", "applied"):
        outcome = "in_progress" if outcome != "applied" else "waiting"
    con.execute("UPDATE applications SET outcome=?, outcome_at=? WHERE id=?",
                (outcome, final["at"] if final else None, app_id))
    con.commit()


def rebuild_all(con, ghosted_after_days: int = 90) -> None:
    for r in con.execute("SELECT id FROM applications WHERE result='submitted'").fetchall():
        rebuild(con, r["id"], ghosted_after_days)


# ───────────────────────── Sankey ─────────────────────────

def app_paths(con, since: str | None = None, track: str | None = None, source: str | None = None,
              lang: str | None = None) -> list[dict]:
    q, args = "SELECT * FROM applications WHERE result='submitted'", []
    if since:
        q += " AND at >= ?"; args.append(since)
    if track:
        q += " AND track = ?"; args.append(track)
    if source == "auto":
        q += " AND source = 'bot'"
    elif source == "manual":
        q += " AND source != 'bot'"
    if lang:
        q += " AND language = ?"; args.append(lang)
    apps = [dict(r) for r in con.execute(q + " ORDER BY at", args)]
    for a in apps:
        a["stages"] = [dict(r) for r in con.execute("SELECT * FROM stages WHERE app_id=? ORDER BY at, id", (a["id"],))]
    return apps


def node_key(st: dict, col: int) -> tuple[str, str, str]:
    k = st["kind"]
    if k == "interview":
        return f"c{col}:interview:{st.get('round') or 1}", f"Round {st.get('round') or 1}", "interview"
    return f"c{col}:{k}", default_label(k), k


def sankey(apps: list[dict]) -> dict:
    """Columns = steps along each application's path. Unfinished paths end in a 'Waiting' node."""
    nodes: dict[str, dict] = {}
    links: dict[tuple[str, str], dict] = defaultdict(lambda: {"apps": []})

    def node(key, label, kind, col):
        n = nodes.setdefault(key, {"id": key, "label": label, "kind": kind, "col": col, "apps": []})
        return n

    for a in apps:
        steps = [s for s in a["stages"] if s["kind"] != "applied"]
        prev = node("c0:applied", "Applied", "applied", 0)
        prev["apps"].append(a["id"])
        col = 0
        for st in steps:
            col += 1
            key, label, kind = node_key(st, col)
            cur = node(key, label, kind, col)
            cur["apps"].append(a["id"])
            links[(prev["id"], cur["id"])]["apps"].append(a["id"])
            prev = cur
        if prev["kind"] not in TERMINAL:
            col += 1
            waiting = prev["kind"] == "applied"
            cur = node(f"c{col}:{'waiting' if waiting else 'progress'}", "Still waiting" if waiting else "In progress",
                       "waiting" if waiting else "progress", col)
            cur["apps"].append(a["id"])
            links[(prev["id"], cur["id"])]["apps"].append(a["id"])

    out_links = []
    for (s, t), v in links.items():
        src_n = len(nodes[s]["apps"])
        out_links.append({"source": s, "target": t, "value": len(v["apps"]), "apps": v["apps"],
                          "pct": round(100 * len(v["apps"]) / src_n) if src_n else 0})
    out_nodes = [dict(n, value=len(n["apps"])) for n in nodes.values()]
    return {"nodes": out_nodes, "links": out_links}
