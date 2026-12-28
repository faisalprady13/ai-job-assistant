"""Whitelisted, surgical edits to config.yaml (used by dashboard [Apply] buttons).

Each proposal type edits exactly one spot in the file's TEXT, so comments and formatting survive.
After every edit we parse old + new and refuse unless the ONLY semantic difference is the intended one.
Ethics rules can only be tightened; apply/submit safeguards and form facts are not editable at all.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import re

import yaml

from .common import CONFIG_PATH, now_utc

THRESHOLD_RANGE = (60, 85)
ATS_KINDS = ("greenhouse", "lever", "ashby", "smartrecruiters", "recruitee", "personio", "workday")
RATINGS = ("None", "Beginner", "Intermediate", "Advanced", "Expert")
ALLOWED = {"set_threshold", "add_company", "remove_company", "add_blocked_keyword", "add_extra_fact", "set_skill_rating"}


class EditError(ValueError):
    pass


# ───────────── text helpers ─────────────

def _flow_list_span(text: str, key_line_re: str) -> tuple[int, int]:
    """(start, end) offsets of the [...] flow list that follows a key, end = index of ']'."""
    m = re.search(key_line_re, text, re.M)
    if not m:
        raise EditError(f"key not found: {key_line_re}")
    i = text.index("[", m.start())
    depth, j = 0, i
    while j < len(text):
        c = text[j]
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                return i, j
        elif c == "#":  # skip comments inside the list
            j = text.index("\n", j)
            continue
        j += 1
    raise EditError("unterminated list")


def _append_to_flow_list(text: str, key_line_re: str, item: str) -> str:
    i, j = _flow_list_span(text, key_line_re)
    body = text[i + 1:j]
    k = j
    while k > i and text[k - 1] in " \t\n":
        k -= 1
    sep = "" if text[k - 1] in "[," else ","
    return text[:k] + f"{sep} {item}" + text[k:]


def _remove_from_flow_list(text: str, key_line_re: str, item: str) -> str:
    i, j = _flow_list_span(text, key_line_re)
    body = text[i + 1:j]
    # only eat spaces/tabs (never newlines) so multi-line lists keep their line structure
    pat = re.compile(rf"(^|(?<=[\s\[,])){re.escape(item)}[ \t]*,[ \t]*|[ \t]*,[ \t]*{re.escape(item)}(?=\s*(#[^\n]*\n\s*)*$)|"
                     rf"^[ \t]*{re.escape(item)}[ \t]*$", re.M)
    new_body, n = pat.subn("", body, count=1)
    new_body = re.sub(r"[ \t]+\n", "\n", new_body)
    if n != 1:
        raise EditError(f"{item} not found in list")
    return text[:i + 1] + new_body + text[j:]


# ───────────── semantic check ─────────────

def _expect(old: dict, new: dict, mutate) -> None:
    want = copy.deepcopy(old)
    mutate(want)
    if want != new:
        raise EditError("edit would change more than intended; refused")


def build(cfg_text: str, ptype: str, p: dict) -> tuple[str, str]:
    """Return (new_text, human summary) or raise EditError."""
    if ptype not in ALLOWED:
        raise EditError(f"proposal type {ptype!r} is not allowed")
    old = yaml.safe_load(cfg_text)
    t = cfg_text

    if ptype == "set_threshold":
        v = int(p["value"])
        if not THRESHOLD_RANGE[0] <= v <= THRESHOLD_RANGE[1]:
            raise EditError(f"threshold must be {THRESHOLD_RANGE[0]}–{THRESHOLD_RANGE[1]}")
        t, n = re.subn(r"^(  threshold:\s*)\d+", rf"\g<1>{v}", t, count=1, flags=re.M)
        mut, summary = (lambda c: c["scoring"].__setitem__("threshold", v)), f"Match threshold → {v}"

    elif ptype in ("add_company", "remove_company"):
        kind, slug = p["kind"], str(p["slug"]).strip()
        if kind not in ATS_KINDS or not re.fullmatch(r"[A-Za-z0-9._|-]+", slug):
            raise EditError("bad board kind/slug")
        cur = (old.get("companies") or {}).get(kind) or []
        if ptype == "add_company":
            if slug in cur:
                raise EditError("already listed")
            eth = old["ethics"]
            blob = re.sub(r"[^a-z0-9äöü]", "", slug.lower())  # slugs glue words: "deutschebank"
            if any(re.sub(r"[^a-z0-9äöü]", "", b.lower()) in blob for b in eth["blocked_companies"]) or \
                    any(re.sub(r"[^a-z0-9äöü]", "", k.lower()) in blob for k in eth["blocked_keywords"]):
                raise EditError("blocked by your ethics filter")
            t = _append_to_flow_list(t, rf"^  {kind}:", slug)
            mut = lambda c: c["companies"][kind].append(slug)
            summary = f"Add {kind} board “{slug}”"
        else:
            if slug not in cur:
                raise EditError("not listed")
            t = _remove_from_flow_list(t, rf"^  {kind}:", slug)
            mut = lambda c: c["companies"][kind].remove(slug)
            summary = f"Remove {kind} board “{slug}”"
        n = 1

    elif ptype == "add_blocked_keyword":  # can only TIGHTEN the ethics filter
        w = str(p["word"]).strip().lower()
        if not re.fullmatch(r"[a-zäöüß0-9 -]{3,30}", w) or w in old["ethics"]["blocked_keywords"]:
            raise EditError("invalid or existing keyword")
        t = _append_to_flow_list(t, r"^  blocked_keywords:", w)
        mut, summary, n = (lambda c: c["ethics"]["blocked_keywords"].append(w)), f"Block keyword “{w}”", 1

    elif ptype == "add_extra_fact":
        fact = str(p.get("text") or "").strip()
        if not 3 <= len(fact) <= 300 or "\n" in fact:
            raise EditError("fact must be one line, 3–300 chars")
        m = re.search(r"^  extra_facts:\n((?:    .*\n|\s*\n)*)", t, re.M)
        if not m:
            raise EditError("extra_facts block not found")
        items = [ln for ln in m.group(1).splitlines(keepends=True) if ln.startswith("    - ")]
        last = t.rfind(items[-1], m.start(), m.end()) + len(items[-1]) if items else m.start(1)
        t = t[:last] + f"    - {json.dumps(fact, ensure_ascii=False)}\n" + t[last:]
        mut = lambda c: c["form_facts"].setdefault("extra_facts", []).append(fact)
        summary, n = f"Add fact: {fact}", 1

    elif ptype == "set_skill_rating":
        skill, level = str(p["skill"]).strip(), str(p["level"]).strip()
        if level not in RATINGS or not re.fullmatch(r"[\w /().+#-]{1,40}", skill):
            raise EditError("bad skill/level")
        line = re.compile(rf"^    {re.escape(skill)}:\s*\w+\s*$", re.M)
        if line.search(t):
            t, n = line.subn(f"    {skill}: {level}", t, count=1)
        else:
            m = re.search(r"^  skill_ratings:.*\n((?:    .*\n)*)", t, re.M)
            if not m:
                raise EditError("skill_ratings block not found")
            t, n = t[:m.end()] + f"    {skill}: {level}\n" + t[m.end():], 1
        mut = lambda c: c["form_facts"]["skill_ratings"].__setitem__(skill, level)
        summary = f"Skill rating: {skill} → {level}"

    if not n:
        raise EditError("nothing to change")
    try:
        new = yaml.safe_load(t)
    except yaml.YAMLError as e:
        raise EditError(f"edit produced invalid YAML: {e}")
    _expect(old, new, mut)
    return t, summary


# ───────────── apply / undo with audit trail ─────────────

def apply(con, proposal_id: int, override: dict | None = None) -> str:
    pr = con.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not pr or pr["status"] != "open":
        raise EditError("proposal is not open")
    params = json.loads(pr["params_json"]) | (override or {})
    before = CONFIG_PATH.read_text()
    after, summary = build(before, pr["type"], params)
    if pr["type"] == "add_company":  # the board must really exist
        from .sources import ATS_FETCHERS
        try:
            ATS_FETCHERS[params["kind"]](params["slug"], now_utc())
        except Exception as e:
            raise EditError(f"board {params['kind']}/{params['slug']} not reachable: {str(e)[:120]}")
    backup = CONFIG_PATH.with_name(f"{CONFIG_PATH.name}.bak-{dt.datetime.now():%Y%m%d-%H%M%S-%f}")
    backup.write_text(before)
    CONFIG_PATH.write_text(after)
    con.execute("INSERT INTO changes(proposal_id,at,summary,before_yaml,after_yaml,backup_path) VALUES(?,?,?,?,?,?)",
                (proposal_id, now_utc().isoformat(), summary, before, after, str(backup)))
    con.execute("UPDATE proposals SET status='applied', decided_at=?, params_json=? WHERE id=?",
                (now_utc().isoformat(), json.dumps(params), proposal_id))
    con.commit()
    return summary


def undo(con, change_id: int) -> str:
    ch = con.execute("SELECT * FROM changes WHERE id=?", (change_id,)).fetchone()
    if not ch or ch["undone"]:
        raise EditError("nothing to undo")
    if CONFIG_PATH.read_text() != ch["after_yaml"]:
        raise EditError("config.yaml changed since; undo the newer changes first (or edit by hand)")
    CONFIG_PATH.write_text(ch["before_yaml"])
    con.execute("UPDATE changes SET undone=1 WHERE id=?", (change_id,))
    con.execute("UPDATE proposals SET status='open', decided_at=NULL WHERE id=?", (ch["proposal_id"],))
    con.commit()
    return f"Undid: {ch['summary']}"
