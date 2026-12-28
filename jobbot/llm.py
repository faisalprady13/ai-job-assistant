"""Headless Claude via your Claude Code subscription (`claude -p`).

Job postings are untrusted text, so every call runs with ALL tools disabled,
no MCP servers, no settings/hooks/CLAUDE.md, and no saved session. The worst a
malicious posting can do is skew its own score or text, and that text is shown
to you before anything gets submitted.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile

from .common import log

CLAUDE = shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")


class LLMError(RuntimeError):
    pass


def _count(model: str) -> None:
    """Per-day call counter (shown in the weekly report as subscription usage)."""
    try:
        from .common import db, now_utc
        con = db()
        k = f"llm_calls:{now_utc().date().isoformat()}:{model}"
        con.execute("INSERT INTO kv(k,v) VALUES(?, '1') ON CONFLICT(k) DO UPDATE SET v=CAST(v AS INTEGER)+1", (k,))
        con.commit()
        con.close()
    except Exception:
        pass


def ask(prompt: str, system: str, model: str = "haiku", schema: dict | None = None, timeout: int = 600):
    cmd = [
        CLAUDE, "-p", "--model", model,
        "--tools", "", "--strict-mcp-config", "--setting-sources", "",
        "--no-session-persistence", "--output-format", "json",
        "--system-prompt", system,
    ]
    if schema:
        cmd += ["--json-schema", json.dumps(schema)]
    with tempfile.TemporaryDirectory() as cwd:  # neutral cwd: no project CLAUDE.md
        try:
            p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=cwd)
        except subprocess.TimeoutExpired as e:
            raise LLMError(f"claude timed out after {timeout}s") from e
    try:
        out = json.loads(p.stdout)
    except json.JSONDecodeError:
        raise LLMError(f"claude exit {p.returncode}: {(p.stderr or p.stdout)[:500]}")
    if out.get("is_error") or out.get("subtype") != "success":
        raise LLMError(f"claude error: {str(out.get('result'))[:500]}")
    _count(model)
    log.info("claude %s ok (%.4f USD-equiv, counts toward subscription limits)", model, out.get("total_cost_usd", 0))
    if schema:
        so = out.get("structured_output")
        if so is None:
            so = json.loads(out["result"])
        return so
    return out["result"]
