"""Job sources. Each fetcher returns list[Job] with a real `posted_at` timestamp.

Jobs without a trustworthy post date are dropped later (strict 24h rule).
"""
from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import threading
import time
import xml.etree.ElementTree as ET

import requests

from ..common import DATA, UA, Job, html_to_text, log, now_utc, parse_time

S = requests.Session()
S.headers["User-Agent"] = UA


def _get(url, **kw):
    r = S.get(url, timeout=kw.pop("timeout", 25), **kw)
    r.raise_for_status()
    return r


def _cutoff(hours: int) -> dt.datetime:
    return now_utc() - dt.timedelta(hours=hours)


# ───────────── aggregators ─────────────

def arbeitnow(cfg, hours):
    out, cut = [], _cutoff(hours)
    for page in range(1, 8):  # newest first; stop once we pass the cutoff
        data = _get("https://www.arbeitnow.com/api/job-board-api", params={"page": page}).json()["data"]
        if not data:
            break
        for d in data:
            out.append(Job("arbeitnow", d["slug"], d["title"], d["company_name"], d["url"], parse_time(d["created_at"]),
                           location=d.get("location", ""), remote=d.get("remote"),
                           description=html_to_text(d.get("description")), extra={"tags": d.get("tags")}))
        if min((parse_time(d["created_at"]) for d in data), default=cut) < cut:
            break
    return out


def remotive(cfg, hours):
    out = []
    for cat in ("software-dev", "ai-ml"):
        for d in _get("https://remotive.com/api/remote-jobs", params={"category": cat}).json()["jobs"]:
            out.append(Job("remotive", str(d["id"]), d["title"], d["company_name"], d["url"],
                           parse_time(d["publication_date"]), location=d.get("candidate_required_location", ""),
                           remote=True, description=html_to_text(d.get("description")),
                           extra={"salary": d.get("salary")}))
    return out


def remoteok(cfg, hours):
    out = []
    for d in _get("https://remoteok.com/api").json()[1:]:  # [0] is a legal notice
        if not d.get("position"):
            continue
        out.append(Job("remoteok", str(d["id"]), d["position"], d.get("company", ""), d.get("url") or d.get("apply_url"),
                       parse_time(d.get("date")), location=d.get("location") or "Remote", remote=True,
                       description=html_to_text(d.get("description")), extra={"tags": d.get("tags")}))
    return out


def weworkremotely(cfg, hours):
    out = []
    for cat in ("remote-full-stack-programming-jobs", "remote-front-end-programming-jobs",
                "remote-back-end-programming-jobs"):
        root = ET.fromstring(_get(f"https://weworkremotely.com/categories/{cat}.rss").content)
        for it in root.iter("item"):
            t = it.findtext("title") or ""
            company, _, title = t.partition(": ")
            link = it.findtext("link") or ""
            out.append(Job("wwr", link.rsplit("/", 1)[-1], title or t, company, link, parse_time(it.findtext("pubDate")),
                           location=it.findtext("region") or "Remote", remote=True,
                           description=html_to_text(it.findtext("description"))))
    return out


def hackernews(cfg, hours):
    """Top-level comments in this month's 'Who is hiring?' thread, posted within the window."""
    hits = _get("https://hn.algolia.com/api/v1/search_by_date",
                params={"tags": "story,author_whoishiring", "hitsPerPage": 6}).json()["hits"]
    story = next((h for h in hits if "who is hiring" in h["title"].lower()), None)
    if not story:
        return []
    since = int(_cutoff(hours).timestamp())
    res = _get("https://hn.algolia.com/api/v1/search_by_date",
               params={"tags": f"comment,story_{story['objectID']}", "numericFilters": f"created_at_i>{since}",
                       "hitsPerPage": 500}).json()["hits"]
    out = []
    for c in res:
        if str(c.get("parent_id")) != story["objectID"]:
            continue
        text = html_to_text(c.get("comment_text"))
        first = text.split("\n", 1)[0]
        parts = [p.strip() for p in first.split("|")]
        if not re.search(r"(?i)berlin|germany|europe|\beu\b|emea|remote", first):
            continue
        out.append(Job("hn", c["objectID"], parts[1] if len(parts) > 1 else first[:120], parts[0][:80],
                       f"https://news.ycombinator.com/item?id={c['objectID']}", parse_time(c["created_at_i"]),
                       location=first[:200], description=text))
    return out


def adzuna(cfg, hours):
    app_id, key = os.environ.get("ADZUNA_APP_ID"), os.environ.get("ADZUNA_APP_KEY")
    if not (app_id and key):
        return []
    sc = cfg["sources"]["adzuna"]
    out = []
    for q in sc["queries"]:
        r = _get(f"https://api.adzuna.com/v1/api/jobs/{sc.get('country', 'de')}/search/1",
                 params={"app_id": app_id, "app_key": key, "what": q, "where": sc.get("where", "Berlin"),
                         "max_days_old": 1, "results_per_page": 50, "sort_by": "date"}).json()
        for d in r.get("results", []):
            out.append(Job("adzuna", str(d["id"]), html_to_text(d["title"]), (d.get("company") or {}).get("display_name", ""),
                           d["redirect_url"], parse_time(d.get("created")),
                           location=(d.get("location") or {}).get("display_name", ""),
                           description=html_to_text(d.get("description")),
                           extra={"salary_min": d.get("salary_min"), "salary_max": d.get("salary_max")}))
    return out


# ───────────── company ATS boards (the HiringCafe approach: straight from career pages) ─────────────

ETAGS_PATH = DATA / "etags.json"
_etags: dict = {}        # committed: board → ETag
_pending: dict = {}      # thread → {board: ETag}, committed only if that board was processed OK
_fresh: dict = {}        # ETags from successful boards this run; written to disk after jobs are saved


board_results: list[tuple] = []  # (kind, slug, ok, fresh_jobs, error) from the last ats() run


def save_board_stats(con):
    """Per-board health for the weekly evaluation (dead / failing boards)."""
    day = now_utc().date().isoformat()
    for kind, slug, ok, n, err in board_results:
        con.execute("""INSERT INTO board_stats(day,kind,slug,ok,fresh_jobs,error) VALUES(?,?,?,?,?,?)
                       ON CONFLICT(day,kind,slug) DO UPDATE SET ok=MIN(ok,excluded.ok),
                       fresh_jobs=MAX(fresh_jobs,excluded.fresh_jobs), error=COALESCE(excluded.error,error)""",
                    (day, kind, slug, int(ok), n, err))
    con.commit()
    board_results.clear()


def save_etags():
    """Call AFTER the fetched jobs are stored, so a crash never makes us skip unseen jobs."""
    if _fresh:
        _etags.update(_fresh)
        ETAGS_PATH.write_text(json.dumps(_etags))
        _fresh.clear()


def _get_cached(url, **kw):
    """GET with If-None-Match. Returns None when the board hasn't changed (HTTP 304)."""
    key = url + "?" + "&".join(f"{k}={v}" for k, v in sorted((kw.get("params") or {}).items()))
    headers = {"If-None-Match": _etags[key]} if key in _etags else {}
    r = S.get(url, timeout=30, headers=headers, **kw)
    if r.status_code == 304:
        return None
    r.raise_for_status()
    if r.headers.get("ETag"):
        _pending.setdefault(threading.get_ident(), {})[key] = r.headers["ETag"]
    return r


def pretty(slug: str) -> str:
    return " ".join(w if any(c.isdigit() for c in w) else w.capitalize() for w in re.split(r"[-_]", slug))


def _greenhouse(slug, cut):
    r = _get_cached(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
    if r is None:
        return []
    out = []
    for d in r.json()["jobs"]:
        t = parse_time(d.get("first_published"))  # not updated_at: that changes on every edit
        if not t or t < cut:
            continue
        full = _get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{d['id']}").json()
        out.append(Job("greenhouse", f"{slug}:{d['id']}", d["title"], d.get("company_name") or pretty(slug),
                       d["absolute_url"], t, location=(d.get("location") or {}).get("name", ""),
                       description=html_to_text(full.get("content")), ats="greenhouse", ats_slug=slug,
                       apply_url=f"https://job-boards.greenhouse.io/{slug}/jobs/{d['id']}"))
    return out


def _lever(slug, cut):
    r = _get_cached(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"})
    if r is None:
        return []
    out = []
    for d in r.json():
        t = parse_time(d.get("createdAt"))
        if not t or t < cut:
            continue
        desc = "\n\n".join([d.get("descriptionPlain", "")] +
                           [f"{l['text']}\n{html_to_text(l['content'])}" for l in d.get("lists", [])] +
                           [d.get("additionalPlain", "")])
        cats = d.get("categories") or {}
        out.append(Job("lever", f"{slug}:{d['id']}", d["text"], pretty(slug), d["hostedUrl"], t,
                       location=", ".join(filter(None, [cats.get("location"), d.get("workplaceType")])),
                       remote=d.get("workplaceType") == "remote", description=desc, ats="lever", ats_slug=slug,
                       apply_url=d.get("applyUrl")))
    return out


def _ashby(slug, cut):
    r = _get_cached(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    if r is None:
        return []
    out = []
    for d in r.json().get("jobs", []):
        t = parse_time(d.get("publishedAt"))
        if not t or t < cut or not d.get("isListed", True):
            continue
        locs = [d.get("location", "")] + [x.get("location", "") for x in d.get("secondaryLocations") or []]
        out.append(Job("ashby", f"{slug}:{d['id']}", d["title"], pretty(slug), d["jobUrl"], t,
                       location=", ".join(filter(None, locs + [d.get("workplaceType")])), remote=d.get("isRemote"),
                       description=d.get("descriptionPlain") or html_to_text(d.get("descriptionHtml")),
                       ats="ashby", ats_slug=slug, apply_url=d.get("applyUrl")))
    return out


def _smartrecruiters(slug, cut):
    """Germany-located postings only (some of these companies have thousands worldwide)."""
    out, offset = [], 0
    while offset < 1000:
        data = _get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings",
                    params={"country": "de", "limit": 100, "offset": offset}).json()
        items = data.get("content", [])
        for d in items:
            t = parse_time(d.get("releasedDate"))
            if not t or t < cut:
                continue
            det = _get(d["ref"]).json()
            secs = (det.get("jobAd") or {}).get("sections") or {}
            desc = "\n\n".join(html_to_text((secs.get(k) or {}).get("text")) for k in
                               ("companyDescription", "jobDescription", "qualifications", "additionalInformation"))
            loc = d.get("location") or {}
            out.append(Job("smartrecruiters", f"{slug}:{d['id']}", d["name"], (d.get("company") or {}).get("name") or pretty(slug),
                           det.get("postingUrl") or f"https://jobs.smartrecruiters.com/{slug}/{d['id']}", t,
                           location=loc.get("fullLocation") or loc.get("city", ""),
                           remote=loc.get("remote"), description=desc, ats="smartrecruiters", ats_slug=slug,
                           apply_url=det.get("applyUrl")))
        offset += 100
        if offset >= data.get("totalFound", 0) or not items:
            break
    return out


def _recruitee(slug, cut):
    r = _get_cached(f"https://{slug}.recruitee.com/api/offers/")
    if r is None:
        return []
    out = []
    for d in r.json().get("offers", []):
        t = parse_time((d.get("published_at") or d.get("created_at") or "").replace(" UTC", "+00:00"))
        if not t or t < cut:
            continue
        out.append(Job("recruitee", f"{slug}:{d['id']}", d["title"], d.get("company_name") or pretty(slug),
                       d["careers_url"], t, location=", ".join(filter(None, [d.get("location"), "remote" if d.get("remote") else ""])),
                       remote=d.get("remote"), description=html_to_text((d.get("description") or "") + (d.get("requirements") or "")),
                       ats="recruitee", ats_slug=slug, apply_url=d.get("careers_apply_url")))
    return out


def _personio(slug, cut):
    tld = "com" if slug.endswith(".com") else "de"
    slug = slug.removesuffix(".com")
    for attempt in range(4):  # Personio rate-limits hard: back off on 429
        r = S.get(f"https://{slug}.jobs.personio.{tld}/xml", params={"language": "en"}, timeout=30)
        if r.status_code != 429:
            break
        time.sleep(15 * (attempt + 1))
    r.raise_for_status()
    out = []
    for p in ET.fromstring(r.content).iter("position"):
        t = parse_time(p.findtext("createdAt"))
        if not t or t < cut:
            continue
        pid = p.findtext("id")
        offices = [o.text or "" for o in p.iter("office")]  # main office + additionalOffices
        desc = "\n\n".join(f"{d.findtext('name') or ''}\n{html_to_text(d.findtext('value'))}" for d in p.iter("jobDescription"))
        url = p.findtext("applyUrl") or f"https://{slug}.jobs.personio.{tld}/job/{pid}"
        out.append(Job("personio", f"{slug}:{pid}", p.findtext("name") or "", pretty(slug), url, t,
                       location=", ".join(dict.fromkeys(filter(None, offices))), description=desc,
                       ats="personio", ats_slug=slug, apply_url=url,
                       extra={"seniority": p.findtext("seniority"), "years": p.findtext("yearsOfExperience")}))
    return out


def _workday(entry, cut):
    """entry = 'tenant|N|site' for https://tenant.wdN.myworkdayjobs.com/site . Dates are only 'Posted Today' etc."""
    tenant, n, site = entry.split("|")
    base = f"https://{tenant}.wd{n}.myworkdayjobs.com/wday/cxs/{tenant}/{site}"
    out = []
    for q in ("Berlin", "Germany"):
        r = S.post(f"{base}/jobs", json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": q}, timeout=30)
        r.raise_for_status()
        for d in r.json().get("jobPostings", []):
            posted = (d.get("postedOn") or "").lower()
            if "today" in posted:
                t = now_utc()
            elif "yesterday" in posted:
                t = now_utc() - dt.timedelta(hours=23)
            else:
                continue
            if t < cut:
                continue
            det = S.get(base + d["externalPath"], timeout=30).json().get("jobPostingInfo", {})
            url = det.get("externalUrl") or f"https://{tenant}.wd{n}.myworkdayjobs.com/{site}{d['externalPath']}"
            out.append(Job("workday", f"{tenant}:{d['externalPath'].rsplit('_', 1)[-1]}", d["title"], pretty(tenant), url, t,
                           location=det.get("location") or d.get("locationsText", ""),
                           description=html_to_text(det.get("jobDescription")), ats="workday", ats_slug=tenant,
                           apply_url=url, extra={"posted_on": d.get("postedOn")}))
        time.sleep(2)
    return out


ATS_FETCHERS = {"greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby, "smartrecruiters": _smartrecruiters,
                "recruitee": _recruitee, "personio": _personio, "workday": _workday}
SERIAL = {"personio", "workday"}  # these rate-limit aggressively → one request at a time


def ats(cfg, hours):
    global _etags
    cut = _cutoff(hours)
    try:
        _etags = json.loads(ETAGS_PATH.read_text())
    except Exception:
        _etags = {}
    comp = cfg.get("companies", {})
    par = [(k, s) for k in ATS_FETCHERS if k not in SERIAL for s in comp.get(k) or []]
    ser = [(k, s) for k in ATS_FETCHERS if k in SERIAL for s in comp.get(k) or []]
    out, failed = [], []

    def run(k, s):
        _pending.pop(threading.get_ident(), None)
        try:
            jobs = ATS_FETCHERS[k](s, cut)
            _fresh.update(_pending.pop(threading.get_ident(), {}))
            board_results.append((k, s, True, len(jobs), None))
            return jobs
        except Exception as e:
            _pending.pop(threading.get_ident(), None)
            failed.append(f"{k}/{s}")
            board_results.append((k, s, False, 0, str(e)[:200]))
            log.warning("ats %s/%s failed: %s", k, s, str(e)[:160])
            return []

    with cf.ThreadPoolExecutor(8) as ex:
        serial_f = ex.submit(lambda: [j for k, s in ser for j in (run(k, s), time.sleep(1.5))[0]])
        for jobs in ex.map(lambda t: run(*t), par):
            out += jobs
        out += serial_f.result()
    log.info("ats: %d boards checked, %d failed%s", len(par) + len(ser), len(failed),
             f" ({', '.join(failed[:8])})" if failed else "")
    return out


FETCHERS = {
    "arbeitnow": arbeitnow, "remotive": remotive, "remoteok": remoteok, "weworkremotely": weworkremotely,
    "hackernews": hackernews, "adzuna": adzuna, "ats": ats,
}
