"""Local dashboard: http://localhost:8787 (bound to 127.0.0.1 only).

Security: Host must be localhost:8787 / 127.0.0.1:8787 (blocks DNS rebinding); every POST needs the per-start
CSRF token + JSON content type + a same-origin Origin header (blocks other websites poking localhost).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import secrets
import subprocess
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import configedit, stages
from .common import ROOT, db, load_config, log, now_utc, setup_logging

HOST, PORT = "127.0.0.1", int(os.environ.get("JOBBOT_PORT", "8787"))  # port override for tests
ALLOWED_HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}
ALLOWED_ORIGINS = {f"http://{h}" for h in ALLOWED_HOSTS}
if os.environ.get("JOBBOT_DEV") == "1":  # Vite dev server (npm run dev) proxies /api here
    ALLOWED_ORIGINS |= {"http://localhost:5173", "http://127.0.0.1:5173"}
DIST = Path(__file__).parent / "web" / "dist"  # built by: npm --prefix frontend run build
MIME = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".woff2": "font/woff2",
        ".png": "image/png", ".ico": "image/x-icon", ".map": "application/json"}
NOT_BUILT = (b"<!doctype html><meta charset=utf-8><title>jobbot</title><p style='font:14px system-ui;padding:40px'>"
             b"The dashboard isn't built yet. Run: <code>npm --prefix frontend ci && npm --prefix frontend run build</code>"
             b" (or <code>./install.sh</code>), then reload.")
TOKEN = secrets.token_urlsafe(32)
KINDS = {"interview", "assessment", "offer", "rejected", "withdrawn"}


def _since(rng: str) -> str | None:
    days = {"28": 28, "90": 90, "365": 365}.get(rng)
    return (now_utc() - dt.timedelta(days=days)).isoformat() if days else None


def api_sankey(q: dict) -> dict:
    from .evaluate import outcome_stats
    con = db()
    apps = stages.app_paths(con, since=_since(q.get("range", "all")), track=q.get("track") or None,
                            source=q.get("mode") or None, lang=q.get("lang") or None)
    for a in apps:
        j = con.execute("SELECT url, tg_message_id FROM jobs WHERE uid=?", (a["uid"],)).fetchone() if a["uid"] else None
        a["job_url"] = (j["url"] if j else None) or a.get("url")
    return {"sankey": stages.sankey(apps), "stats": outcome_stats(apps),
            "apps": [{k: a.get(k) for k in ("id", "company", "title", "at", "outcome", "source", "track", "language",
                                             "score", "ats", "job_url", "stages")} for a in apps]}


def api_report() -> dict:
    con = db()
    r = con.execute("SELECT * FROM reports ORDER BY week DESC LIMIT 1").fetchone()
    props = [dict(p) | {"params": json.loads(p["params_json"])}
             for p in con.execute("SELECT * FROM proposals WHERE status='open' ORDER BY id DESC")]
    changes = [{k: c[k] for k in ("id", "at", "summary", "undone", "proposal_id")}
               for c in con.execute("SELECT * FROM changes ORDER BY id DESC LIMIT 15")]
    emails = [dict(e) for e in con.execute(
        "SELECT received_at, company, title, event, round_hint, deadline, summary, app_id FROM email_events "
        "WHERE event != 'other' ORDER BY received_at DESC LIMIT 12")]
    cfg = load_config()
    return {"report": ({"week": r["week"], "created_at": r["created_at"], "metrics": json.loads(r["metrics_json"]),
                        "narrative": r["narrative"], "code_ideas": json.loads(r["code_ideas"] or "[]")} if r else None),
            "proposals": props, "changes": changes, "emails": emails, "threshold": cfg["scoring"]["threshold"],
            "mail_last_sync": (con.execute("SELECT v FROM kv WHERE k='mail_last_sync'").fetchone() or {"v": "null"})["v"]}


def api_app(app_id: int) -> dict:
    con = db()
    a = con.execute("SELECT * FROM applications WHERE id=?", (app_id,)).fetchone()
    if not a:
        raise KeyError("no such application")
    return {"app": dict(a),
            "stages": [dict(s) for s in con.execute("SELECT * FROM stages WHERE app_id=? ORDER BY at, id", (app_id,))],
            "emails": [dict(e) for e in con.execute(
                "SELECT received_at, event, subject, summary, round_hint FROM email_events WHERE app_id=? ORDER BY received_at",
                (app_id,))]}


def post_stages(app_id: int, body: dict) -> dict:
    sts = body.get("stages")
    if not isinstance(sts, list) or len(sts) > 20:
        raise ValueError("stages must be a list")
    clean, rnd = [], 0
    for s in sts:
        kind = s.get("kind")
        if kind not in KINDS:
            raise ValueError(f"bad stage kind {kind!r}")
        if kind == "interview":
            rnd = int(s.get("round") or rnd + 1)
        at = s.get("at") or None
        if at and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", at[:10]):
            raise ValueError("bad date")
        clean.append({"kind": kind, "round": rnd if kind == "interview" else None,
                      "label": (str(s.get("label") or "")[:60] or None), "at": (at[:10] + "T12:00:00+00:00") if at else None})
    con = db()
    stages.manual_edit(con, app_id, clean)
    stages.rebuild(con, app_id, load_config().get("mail", {}).get("ghosted_after_days", 90))
    return api_app(app_id)


def post_proposal(pid: int, action: str, body: dict) -> dict:
    con = db()
    if action == "dismiss":
        con.execute("UPDATE proposals SET status='dismissed', decided_at=? WHERE id=? AND status='open'",
                    (now_utc().isoformat(), pid))
        con.commit()
        return {"ok": True, "message": "Dismissed"}
    pr = con.execute("SELECT * FROM proposals WHERE id=?", (pid,)).fetchone()
    override = None
    if pr and pr["type"] == "add_extra_fact":
        params = json.loads(pr["params_json"])
        answer = str(body.get("answer") or "").strip()
        if params.get("question") and not answer:
            raise ValueError("type your answer first")
        if answer:
            override = {"text": f"{params['question']}: {answer}" if params.get("question") else answer}
    return {"ok": True, "message": configedit.apply(con, pid, override)}


class H(BaseHTTPRequestHandler):
    server_version = "jobbot"

    def log_message(self, fmt, *args):
        log.info("web %s", fmt % args)

    def _send(self, code: int, body: bytes, ctype: str, cache: str = "no-store"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                         "connect-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, default=str, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _host_ok(self) -> bool:
        if self.headers.get("Host") not in ALLOWED_HOSTS:
            self._send(403, b"forbidden host", "text/plain")
            return False
        return True

    def do_GET(self):
        if not self._host_ok():
            return
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/":
                index = DIST / "index.html"
                body = index.read_bytes() if index.exists() else NOT_BUILT
                return self._send(200, body, "text/html; charset=utf-8")
            if m := re.fullmatch(r"/assets/([\w.-]+)", u.path):  # content-hashed build output
                f = DIST / "assets" / m.group(1)
                if f.is_file() and f.suffix in MIME:
                    return self._send(200, f.read_bytes(), f"{MIME[f.suffix]}; charset=utf-8",
                                      cache="public, max-age=31536000, immutable")
                return self._send(404, b"not found", "text/plain")
            if u.path == "/api/session":  # same-origin only: no CORS headers, and Host is checked above
                return self._json({"csrf": TOKEN})
            if u.path == "/api/report":
                return self._json(api_report())
            if u.path == "/api/sankey":
                return self._json(api_sankey(q))
            m = re.fullmatch(r"/api/applications/(\d+)", u.path)
            if m:
                return self._json(api_app(int(m.group(1))))
            self._send(404, b"not found", "text/plain")
        except Exception as e:
            log.error("web GET %s: %s", u.path, traceback.format_exc())
            self._json({"error": str(e)}, 500)

    def do_POST(self):
        if not self._host_ok():
            return
        origin = self.headers.get("Origin")
        if (origin and origin not in ALLOWED_ORIGINS) or \
                self.headers.get("X-CSRF-Token") != TOKEN or \
                not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._json({"error": "forbidden"}, 403)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(n, 100_000)) or b"{}")
            p = urlparse(self.path).path
            if m := re.fullmatch(r"/api/applications/(\d+)/stages", p):
                return self._json(post_stages(int(m.group(1)), body))
            if m := re.fullmatch(r"/api/proposals/(\d+)/(apply|dismiss)", p):
                return self._json(post_proposal(int(m.group(1)), m.group(2), body))
            if m := re.fullmatch(r"/api/changes/(\d+)/undo", p):
                return self._json({"ok": True, "message": configedit.undo(db(), int(m.group(1)))})
            if p == "/api/evaluate":
                subprocess.Popen([sys.executable, "-m", "jobbot.evaluate"], cwd=ROOT, start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return self._json({"ok": True, "message": "Evaluation started; refresh in about a minute."})
            self._json({"error": "not found"}, 404)
        except (configedit.EditError, ValueError, KeyError) as e:
            self._json({"error": str(e)}, 400)
        except Exception as e:
            log.error("web POST: %s", traceback.format_exc())
            self._json({"error": str(e)}, 500)


def main():
    setup_logging("web")
    srv = ThreadingHTTPServer((HOST, PORT), H)
    log.info("dashboard on http://localhost:%d", PORT)
    srv.serve_forever()


if __name__ == "__main__":
    main()
