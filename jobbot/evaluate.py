"""Weekly self-evaluation: metrics → rule + Claude proposals → dashboard + Telegram summary.

    .venv/bin/python -m jobbot.evaluate          # run now (also: Sundays 19:00 via launchd)
    .venv/bin/python -m jobbot.evaluate --dry    # print, save nothing, no Telegram
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import statistics
import sys
from collections import Counter, defaultdict

from . import configedit, llm, stages, telegram as tg
from .common import CONFIG_PATH, db, load_config, load_env, log, now_utc, parse_time, setup_logging

DASHBOARD = "http://localhost:8787"
ACTIVE = ("ready", "notified", "applying", "applied", "manual", "skipped")  # jobs that were matches


def week_id(d: dt.datetime | None = None) -> str:
    y, w, _ = (d or now_utc()).isocalendar()
    return f"{y}-W{w:02d}"


def _ago(days: int) -> str:
    return (now_utc() - dt.timedelta(days=days)).isoformat()


# ───────────────────────── metrics ─────────────────────────

def outcome_stats(apps: list[dict]) -> dict:
    n = len(apps)
    def has(a, *kinds):
        return any(s["kind"] in kinds for s in a["stages"])
    responded = [a for a in apps if has(a, "interview", "assessment", "offer", "rejected", "withdrawn")]
    first_resp = []
    for a in responded:
        t0 = parse_time(a["at"])
        t1 = min(parse_time(s["at"]) for s in a["stages"] if s["kind"] not in ("applied", "ghosted"))
        first_resp.append((t1 - t0).days)
    return {
        "applications": n,
        "responses": len(responded),
        "interviews": sum(has(a, "interview") for a in apps),
        "assessments": sum(has(a, "assessment") for a in apps),
        "offers": sum(has(a, "offer") for a in apps),
        "rejected": sum(has(a, "rejected") for a in apps),
        "ghosted": sum(has(a, "ghosted") for a in apps),
        "waiting": sum(a.get("outcome") in ("waiting", "in_progress", None) for a in apps),
        "response_rate": round(100 * len(responded) / n) if n else None,
        "interview_rate": round(100 * sum(has(a, "interview") for a in apps) / n) if n else None,
        "median_days_to_response": statistics.median(first_resp) if first_resp else None,
        "max_round": max([s["round"] or 0 for a in apps for s in a["stages"] if s["kind"] == "interview"], default=0),
    }


def band(score) -> str:
    if score is None:
        return "unscored"
    return "90+" if score >= 90 else "80–89" if score >= 80 else "70–79" if score >= 70 else "<70"


def metrics(con, cfg, days: int = 7) -> dict:
    since = _ago(days)
    thr = cfg["scoring"]["threshold"]
    q = lambda sql, *a: con.execute(sql, a).fetchall()
    one = lambda sql, *a: con.execute(sql, a).fetchone()[0]

    seen = one("SELECT count(*) FROM jobs WHERE first_seen >= ?", since)
    passed = one("SELECT count(*) FROM jobs WHERE first_seen >= ? AND status != 'filtered'", since)
    scored = one("SELECT count(*) FROM jobs WHERE first_seen >= ? AND score IS NOT NULL", since)
    matched = one(f"SELECT count(*) FROM jobs WHERE first_seen >= ? AND status IN {ACTIVE}", since)
    sent = one("SELECT count(*) FROM jobs WHERE first_seen >= ? AND tg_message_id IS NOT NULL", since)
    acts = Counter(r["action"] for r in q("SELECT action FROM actions WHERE at >= ?", since))
    acted = one("SELECT count(DISTINCT job_uid) FROM actions WHERE at >= ?", since)
    apps_week = [dict(r) for r in q("SELECT * FROM applications WHERE at >= ?", since)]
    submitted = sum(a["result"] == "submitted" for a in apps_week)

    pipeline = [
        {"stage": "Seen", "n": seen}, {"stage": "Passed free filters", "n": passed},
        {"stage": "Scored by Claude", "n": scored}, {"stage": f"Match ≥{thr}", "n": matched},
        {"stage": "Sent to Telegram", "n": sent}, {"stage": "You acted", "n": acted},
        {"stage": "Applied", "n": submitted},
    ]
    filters = [{"reason": re.sub(r"ethics: .*", "ethics (Claude)", r["status_reason"] or "?"), "n": r["n"]}
               for r in q("SELECT status_reason, count(*) n FROM jobs WHERE first_seen >= ? AND status IN "
                          "('filtered','scored') GROUP BY 1 ORDER BY 2 DESC LIMIT 12", since)]
    hist = Counter((r["score"] // 10) * 10 for r in q("SELECT score FROM jobs WHERE first_seen >= ? AND score IS NOT NULL", since))
    score_hist = [{"bin": f"{b}–{b + 9}", "n": hist.get(b, 0)} for b in range(0, 100, 10)]

    # boards (last 28 days)
    boards = []
    for r in q("""SELECT kind, slug, count(*) days, sum(ok) ok_days, sum(fresh_jobs) fresh,
                  max(CASE WHEN ok=0 THEN error END) err FROM board_stats WHERE day >= ? GROUP BY kind, slug""",
               _ago(28)[:10]):
        m = one(f"SELECT count(*) FROM jobs WHERE ats=? AND ats_slug=? AND status IN {ACTIVE}", r["kind"], r["slug"])
        boards.append(dict(r) | {"matches": m})
    boards.sort(key=lambda b: (-b["matches"], -(b["fresh"] or 0)))

    # apply bot health (window)
    manual_reasons = Counter()
    for r in q("SELECT status_reason FROM jobs WHERE status='manual' AND first_seen >= ?", _ago(28)):
        why = r["status_reason"] or ""
        key = ("CAPTCHA" if "CAPTCHA" in why else "needs your input" if "needs your input" in why else
               "not an auto-apply site" if "Not a Greenhouse" in why or "won't auto-submit" in why else
               "required fields empty" if "required" in why else "bot error" if "bot error" in why else "other")
        manual_reasons[key] += 1
    apply_health = {"submitted": submitted,
                    "failed": sum(a["result"] in ("failed", "captcha") for a in apps_week),
                    "manual_fallbacks_28d": dict(manual_reasons)}

    # outcomes from application paths
    all_apps = stages.app_paths(con)
    for a in all_apps:
        a["outcome"] = a.get("outcome")
    by = {}
    for dim, keyf in (("track", lambda a: a.get("track") or "unknown"), ("score band", lambda a: band(a.get("score"))),
                      ("apply mode", lambda a: "auto" if a.get("source") == "bot" else "manual"),
                      ("language", lambda a: (a.get("language") or "?").upper()), ("ATS", lambda a: a.get("ats") or "other")):
        groups = defaultdict(list)
        for a in all_apps:
            groups[keyf(a)].append(a)
        by[dim] = {k: outcome_stats(v) for k, v in groups.items()}

    usage = Counter()
    for r in q("SELECT k, v FROM kv WHERE k LIKE 'llm_calls:%' AND substr(k, 11, 10) >= ?", since[:10]):
        usage[r["k"].rsplit(":", 1)[-1]] += int(r["v"])

    skip_by_band = defaultdict(lambda: [0, 0])  # band -> [sent, skipped]
    for r in q("""SELECT j.score, EXISTS(SELECT 1 FROM actions x WHERE x.job_uid=j.uid AND x.action='skip') sk
                  FROM jobs j WHERE j.tg_message_id IS NOT NULL AND j.first_seen >= ?""", _ago(28)):
        b = band(r["score"])
        skip_by_band[b][0] += 1
        skip_by_band[b][1] += r["sk"]

    return {
        "week": week_id(), "generated_at": now_utc().isoformat(), "threshold": thr, "days": days,
        "pipeline": pipeline, "actions": dict(acts), "filters": filters, "score_hist": score_hist,
        "boards": boards, "boards_total": len(boards), "apply_health": apply_health,
        "outcomes_all": outcome_stats(all_apps), "outcomes_week": outcome_stats([a for a in all_apps if a["at"] >= since]),
        "breakdowns": by, "llm_calls": dict(usage), "skip_by_band_28d": {k: v for k, v in skip_by_band.items()},
        "emails_week": one("SELECT count(*) FROM email_events WHERE received_at >= ? AND event != 'other'", since),
    }


# ───────────────────────── proposals ─────────────────────────

def rule_proposals(con, cfg, m: dict) -> list[dict]:
    w = cfg.get("weekly", {})
    thr = cfg["scoring"]["threshold"]
    lo, hi = configedit.THRESHOLD_RANGE
    out = []

    # 1) threshold: you skip most borderline matches → raise
    sent, skipped = m["skip_by_band_28d"].get("70–79", [0, 0])
    if thr < 75 and sent >= w.get("min_matches_for_threshold", 10) and skipped / sent > 0.5:
        out.append({"type": "set_threshold", "params": {"value": min(hi, 75)},
                    "title": "Raise the match threshold to 75",
                    "rationale": f"In the last 4 weeks you skipped {skipped} of {sent} matches scored 70–79."})
    # 2) threshold: too few matches and none skipped → lower
    matches_14 = con.execute(f"SELECT count(*) FROM jobs WHERE first_seen >= ? AND status IN {ACTIVE}", (_ago(14),)).fetchone()[0]
    skips_14 = con.execute("SELECT count(*) FROM actions WHERE action='skip' AND at >= ?", (_ago(14),)).fetchone()[0]
    near = con.execute("SELECT count(*) FROM jobs WHERE first_seen >= ? AND score BETWEEN ? AND ?",
                       (_ago(14), thr - 5, thr - 1)).fetchone()[0]
    days_running = con.execute("SELECT count(DISTINCT day) FROM board_stats").fetchone()[0]
    if thr > lo and days_running >= 14 and matches_14 < 4 and skips_14 == 0 and near >= 3:
        out.append({"type": "set_threshold", "params": {"value": max(lo, thr - 5)},
                    "title": f"Lower the match threshold to {max(lo, thr - 5)}",
                    "rationale": f"Only {matches_14} matches in 2 weeks, none skipped, and {near} jobs scored just below "
                                 f"{thr}."})
    # 3) outcome-based: 70–79 applications never get interviews while 80+ do
    sb = m["breakdowns"].get("score band", {})
    low, high = sb.get("70–79"), sb.get("80–89")
    if thr < 80 and low and high and low["applications"] >= w.get("min_apps_for_outcomes", 10) \
            and high["applications"] >= 5 and low["interviews"] == 0 and high["interviews"] > 0:
        out.append({"type": "set_threshold", "params": {"value": 80}, "title": "Raise the match threshold to 80",
                    "rationale": f"0 interviews from {low['applications']} applications scored 70–79, vs "
                                 f"{high['interviews']} from {high['applications']} scored 80–89."})
    # 4) dead / failing boards
    for b in m["boards"]:
        if b["days"] >= w.get("min_days_for_dead_board", 21) and (b["fresh"] or 0) == 0 and b["ok_days"] == b["days"]:
            out.append({"type": "remove_company", "params": {"kind": b["kind"], "slug": b["slug"]},
                        "title": f"Remove {b['kind']} board “{b['slug']}”",
                        "rationale": f"No new jobs posted in {b['days']} days of checks."})
        elif b["days"] >= 7 and b["ok_days"] == 0:
            out.append({"type": "remove_company", "params": {"kind": b["kind"], "slug": b["slug"]},
                        "title": f"Remove broken board “{b['slug']}”",
                        "rationale": f"Failed every check for {b['days']} days: {str(b['err'])[:100]}"})
    # 5) recurring unanswerable form questions → ask you once, reuse forever
    qs = Counter()
    for r in con.execute("SELECT status_reason FROM jobs WHERE status='manual' AND first_seen >= ?", (_ago(60),)):
        mm = re.search(r"needs your input: (.*?)(;|$)", r["status_reason"] or "")
        for part in re.split(r", (?=[A-ZÄÖÜ])", mm.group(1)) if mm else []:
            label = re.sub(r"\s*\(.*$", "", part).strip()[:120]
            if label:
                qs[label] += 1
    for label, n in qs.most_common(5):
        if n >= 2:
            out.append({"type": "add_extra_fact", "params": {"question": label, "text": ""}, "needs_input": True,
                        "title": f"Answer once: “{label}”",
                        "rationale": f"{n} applications went to manual because the bot couldn't answer this."})
    return out


# Facts and skill ratings go into your application forms, so they only ever come from YOUR answers,
# never from Claude's guesses.
CLAUDE_ALLOWED = {"set_threshold", "add_company", "remove_company", "add_blocked_keyword"}

NARRATIVE_SCHEMA = {
    "type": "object",
    "properties": {
        "narrative": {"type": "string", "description": "≤180 words: what worked, what didn't, what to change. Plain text, short paragraphs."},
        "proposals": {"type": "array", "maxItems": 5, "items": {"type": "object", "properties": {
            "type": {"type": "string", "enum": sorted(CLAUDE_ALLOWED)},
            "params": {"type": "object"},
            "title": {"type": "string"}, "rationale": {"type": "string"}}, "required": ["type", "params", "title", "rationale"]}},
        "code_ideas": {"type": "array", "maxItems": 5, "items": {"type": "string"}},
    },
    "required": ["narrative", "proposals", "code_ideas"],
}

NARRATIVE_SYSTEM = """You are the job-search bot evaluating your own week for the candidate. Be concrete, honest, brief.
You get aggregated metrics only. Note small samples explicitly ("only 3 applications, too early to tell") instead of
over-reading noise. Proposals must use the allowed types with these params:
  set_threshold {value: 60-85} · add_company {kind, slug} · remove_company {kind, slug} · add_blocked_keyword {word}
(kind is one of greenhouse, lever, ashby, smartrecruiters, recruitee, personio). Facts about the candidate and
skill ratings are off-limits: mention them in the narrative instead if relevant.
Never propose loosening the ethics filter. Only propose add_company for real companies whose job board slug you are
confident about (matching the candidate's location rules and compatible with the ethics rules). Don't repeat the rule-based proposals.
code_ideas: improvements to the bot's own code a developer could make (e.g. a form type that keeps failing)."""


def claude_review(cfg, m: dict, rule_props: list[dict], con) -> dict:
    titles = lambda sql: [f"{r['score']} · {r['title']} @ {r['company']}" for r in con.execute(sql, (_ago(7),))][:25]
    ctx = {
        "metrics": {k: m[k] for k in ("pipeline", "actions", "filters", "score_hist", "apply_health", "outcomes_all",
                                       "outcomes_week", "breakdowns", "skip_by_band_28d", "llm_calls", "emails_week")},
        "top_boards": m["boards"][:15], "threshold": m["threshold"],
        "matched_jobs": titles(f"SELECT score,title,company FROM jobs WHERE first_seen>=? AND status IN {ACTIVE} ORDER BY score DESC"),
        "skipped_jobs": titles("SELECT j.score,j.title,j.company FROM jobs j JOIN actions a ON a.job_uid=j.uid "
                               "WHERE a.action='skip' AND a.at>=?"),
        "near_misses": titles(f"SELECT score,title,company FROM jobs WHERE first_seen>=? AND score BETWEEN "
                              f"{m['threshold'] - 10} AND {m['threshold'] - 1} ORDER BY score DESC"),
        "already_proposed_by_rules": [p["title"] for p in rule_props],
        "targets": cfg["targets"], "ethics_rules": cfg["ethics"]["rules"],
        "boards_configured": {k: len(v or []) for k, v in cfg["companies"].items()},
    }
    return llm.ask(json.dumps(ctx, ensure_ascii=False, default=str), NARRATIVE_SYSTEM,
                   model=cfg["scoring"].get("writer_model", "sonnet"), schema=NARRATIVE_SCHEMA)


def _valid(p: dict, cfg_text: str) -> bool:
    if p.get("needs_input"):
        return True  # validated when you submit your answer
    try:
        configedit.build(cfg_text, p["type"], p["params"])
        return True
    except (configedit.EditError, KeyError, TypeError, ValueError) as e:
        log.info("dropping invalid proposal %s: %s", p.get("title"), e)
        return False


def _dupe(con, p: dict) -> bool:
    key = json.dumps(p["params"], sort_keys=True)
    for r in con.execute("SELECT params_json, status, decided_at FROM proposals WHERE type=?", (p["type"],)):
        same = json.dumps(json.loads(r["params_json"]), sort_keys=True) == key or \
            (p["type"] == "add_extra_fact" and json.loads(r["params_json"]).get("question") == p["params"].get("question"))
        if same and (r["status"] == "open" or (r["decided_at"] and r["decided_at"] >= _ago(28))):
            return True
    return False


# ───────────────────────── run ─────────────────────────

def run(dry: bool = False) -> dict:
    cfg = load_config()
    con = db()
    stages.rebuild_all(con, cfg.get("mail", {}).get("ghosted_after_days", 90))
    m = metrics(con, cfg)
    props = rule_proposals(con, cfg, m)
    enough = m["outcomes_all"]["applications"] > 0 or any(s["n"] for s in m["pipeline"][3:])
    if enough:
        try:
            rv = claude_review(cfg, m, props, con)
        except Exception as e:
            log.warning("claude review failed: %s", e)
            rv = {"narrative": f"(Claude review unavailable this week: {str(e)[:120]})", "proposals": [], "code_ideas": []}
    else:
        rv = {"narrative": "Too little activity this week to evaluate: no matches and no applications yet. "
                           "I'll start drawing conclusions once there are a few applications with outcomes.",
              "proposals": [], "code_ideas": []}
    cfg_text = CONFIG_PATH.read_text()
    props += [p | {"source": "claude"} for p in rv["proposals"] if p.get("type") in CLAUDE_ALLOWED]
    props = [p for p in props if _valid(p, cfg_text) and not _dupe(con, p)]
    if dry:
        print(json.dumps({"metrics": {k: m[k] for k in ("pipeline", "outcomes_all", "apply_health")},
                          "narrative": rv["narrative"], "proposals": props, "code_ideas": rv["code_ideas"]},
                         indent=1, ensure_ascii=False, default=str))
        return m
    con.execute("INSERT OR REPLACE INTO reports(week,created_at,metrics_json,narrative,code_ideas) VALUES(?,?,?,?,?)",
                (m["week"], now_utc().isoformat(), json.dumps(m, default=str), rv["narrative"], json.dumps(rv["code_ideas"])))
    for p in props:
        con.execute("INSERT INTO proposals(week,type,params_json,title,rationale) VALUES(?,?,?,?,?)",
                    (m["week"], p["type"], json.dumps(p["params"]), p["title"], p["rationale"]))
    con.commit()
    o, pl = m["outcomes_week"], {s["stage"]: s["n"] for s in m["pipeline"]}
    lines = [f"📊 <b>Weekly jobbot report</b> ({m['week']})",
             f"🔎 {pl['Seen']} jobs seen · {pl[f'Match ≥{m['threshold']}']} matches · {pl['Applied']} applied",
             f"✉️ {o['responses']} responses · {o['interviews']} interviews · {o['offers']} offers this week",
             f"💡 {len(props)} improvement proposal{'s' if len(props) != 1 else ''} waiting for you" if props else "💡 No changes proposed",
             f"👉 Open on your Mac: {DASHBOARD}"]
    try:
        tg.send("\n".join(lines))
    except Exception as e:
        log.warning("weekly telegram failed: %s", e)
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    setup_logging("evaluate")
    load_env()
    run(a.dry)


if __name__ == "__main__":
    sys.exit(main())
