"""Shared plumbing: paths, config, env, SQLite, Job model, small helpers."""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import logging
import os
import re
import sqlite3
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
LOGS = ROOT / "logs"
DB_PATH = Path(os.environ.get("JOBBOT_DB") or DATA / "jobbot.db")          # override for tests
CONFIG_PATH = Path(os.environ.get("JOBBOT_CONFIG") or ROOT / "config.yaml")  # override for tests
UA = "jobbot/0.1 (personal job search assistant)"

log = logging.getLogger("jobbot")


def setup_logging(name: str) -> None:
    LOGS.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(LOGS / f"{name}.log"), logging.StreamHandler()],
    )


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        raise SystemExit(f"{CONFIG_PATH} not found: copy config.example.yaml to config.yaml and fill in your details")
    return yaml.safe_load(CONFIG_PATH.read_text())


def load_env() -> None:
    """Minimal .env loader (KEY=VALUE lines)."""
    p = ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def cv_text(cfg: dict) -> str:
    return (ROOT / cfg["profile"]["cv_text"]).read_text()


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def parse_time(v) -> dt.datetime | None:
    """Accept unix seconds/ms, ISO strings (with/without tz) or RFC-822."""
    if v is None or v == "":
        return None
    try:
        if isinstance(v, (int, float)):
            if v > 1e12:
                v = v / 1000
            return dt.datetime.fromtimestamp(v, dt.timezone.utc)
        s = str(v).strip()
        if s.isdigit():
            return parse_time(int(s))
        try:
            t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            from email.utils import parsedate_to_datetime
            t = parsedate_to_datetime(s)
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.timezone.utc)
        return t.astimezone(dt.timezone.utc)
    except Exception:
        return None


_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t\r\f\v]+")


def html_to_text(s: str | None) -> str:
    if not s:
        return ""
    s = html.unescape(s)  # Greenhouse double-escapes
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>|</div>", "\n", s)
    s = re.sub(r"(?i)<li[^>]*>", "• ", s)
    s = html.unescape(_TAG.sub("", s))
    s = _WS.sub(" ", s)
    return re.sub(r"\n\s*\n+", "\n\n", s).strip()


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


@dataclass
class Job:
    source: str
    ext_id: str
    title: str
    company: str
    url: str
    posted_at: dt.datetime | None
    location: str = ""
    remote: bool | None = None
    description: str = ""
    ats: str | None = None          # greenhouse | lever | ashby | None
    ats_slug: str | None = None
    apply_url: str | None = None
    extra: dict = field(default_factory=dict)

    @property
    def uid(self) -> str:
        return f"{self.source}:{self.ext_id}"

    @property
    def dedupe_key(self) -> str:
        # Same job is often cross-posted by several aggregators.
        c = re.sub(r"\b(gmbh|ag|se|inc|ltd|llc|co|kg|corp)\b", "", norm(self.company)).strip()
        t = re.sub(r"\(.*?\)|\b(m w d|w m d|f m d|m f d|all genders?|d f m)\b", "", norm(self.title))
        return hashlib.sha1(f"{c}|{' '.join(t.split())}".encode()).hexdigest()[:16]


# ─────────────────────────── database ───────────────────────────

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  uid TEXT PRIMARY KEY,
  dedupe_key TEXT,
  source TEXT, title TEXT, company TEXT, location TEXT, url TEXT, apply_url TEXT,
  ats TEXT, ats_slug TEXT, posted_at TEXT, description TEXT, extra TEXT,
  first_seen TEXT,
  status TEXT,          -- filtered | pending | scored | ready | notified | applying | applied | manual | skipped | failed
  status_reason TEXT,
  score INTEGER, score_json TEXT,
  language TEXT,
  cover_letter TEXT, pitch TEXT, cover_pdf TEXT,
  tg_message_id INTEGER
);
CREATE INDEX IF NOT EXISTS jobs_dedupe ON jobs(dedupe_key);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status);
CREATE TABLE IF NOT EXISTS applications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  uid TEXT, company TEXT, title TEXT, url TEXT, at TEXT, result TEXT, detail TEXT
);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);

-- what you did with each Telegram card (apply / preview / letter / skip / mark)
CREATE TABLE IF NOT EXISTS actions (at TEXT, job_uid TEXT, action TEXT);

-- job-related emails (metadata + 1-line summary only; bodies are never stored)
CREATE TABLE IF NOT EXISTS email_events (
  msg_id TEXT PRIMARY KEY, uid INTEGER, received_at TEXT, from_addr TEXT, subject TEXT,
  company TEXT, title TEXT, event TEXT, round_hint TEXT, round_number INTEGER,
  interview_at TEXT, deadline TEXT, summary TEXT, app_id INTEGER, notified INTEGER DEFAULT 0
);

-- each application's path through the hiring process (input to the Sankey)
CREATE TABLE IF NOT EXISTS stages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, app_id INTEGER, kind TEXT, round INTEGER, label TEXT,
  at TEXT, source TEXT, email_msg_id TEXT
);
CREATE INDEX IF NOT EXISTS stages_app ON stages(app_id);

CREATE TABLE IF NOT EXISTS board_stats (day TEXT, kind TEXT, slug TEXT, ok INTEGER, fresh_jobs INTEGER, error TEXT,
  PRIMARY KEY (day, kind, slug));

CREATE TABLE IF NOT EXISTS reports (week TEXT PRIMARY KEY, created_at TEXT, metrics_json TEXT, narrative TEXT,
  code_ideas TEXT);
CREATE TABLE IF NOT EXISTS proposals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, week TEXT, type TEXT, params_json TEXT, title TEXT, rationale TEXT,
  status TEXT DEFAULT 'open', decided_at TEXT
);
CREATE TABLE IF NOT EXISTS changes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, proposal_id INTEGER, at TEXT, summary TEXT, before_yaml TEXT,
  after_yaml TEXT, backup_path TEXT, undone INTEGER DEFAULT 0
);
"""

MIGRATIONS = [  # (table, column, type): added if missing
    ("applications", "outcome", "TEXT"),
    ("applications", "outcome_at", "TEXT"),
    ("applications", "source", "TEXT"),       # bot | manual | email
    ("applications", "language", "TEXT"),
    ("applications", "track", "TEXT"),
    ("applications", "score", "INTEGER"),
    ("applications", "ats", "TEXT"),
    ("stages", "interview_at", "TEXT"),       # when the interview takes place (`at` = when you were invited)
]


def db() -> sqlite3.Connection:
    if "unittest" in sys.modules and DB_PATH.resolve() == (DATA / "jobbot.db").resolve():
        raise RuntimeError("refusing to open the real database from a test; patch common.DB_PATH to a temp file")
    DATA.mkdir(exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    for table, col, typ in MIGRATIONS:
        cols = {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}
        if col not in cols:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    con.commit()
    return con


def kv_get(con, k, default=None):
    r = con.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return json.loads(r["v"]) if r else default


def kv_set(con, k, v):
    con.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))
    con.commit()


def save_job(con, j: Job, status: str, reason: str = "") -> None:
    con.execute(
        """INSERT OR IGNORE INTO jobs(uid,dedupe_key,source,title,company,location,url,apply_url,ats,ats_slug,
           posted_at,description,extra,first_seen,status,status_reason) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (j.uid, j.dedupe_key, j.source, j.title, j.company, j.location, j.url, j.apply_url, j.ats, j.ats_slug,
         j.posted_at.isoformat() if j.posted_at else None, j.description, json.dumps(j.extra),
         now_utc().isoformat(), status, reason),
    )


def set_status(con, uid: str, status: str, reason: str = "", **cols) -> None:
    sets = ", ".join(["status=?", "status_reason=?"] + [f"{k}=?" for k in cols])
    con.execute(f"UPDATE jobs SET {sets} WHERE uid=?", (status, reason, *cols.values(), uid))
    con.commit()


def job_row(con, uid: str):
    return con.execute("SELECT * FROM jobs WHERE uid=?", (uid,)).fetchone()


def to_dict(j: Job) -> dict:
    d = asdict(j)
    d["posted_at"] = j.posted_at.isoformat() if j.posted_at else None
    return d
