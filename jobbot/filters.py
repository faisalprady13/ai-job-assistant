"""Free, offline pre-filters run before anything is sent to Claude."""
from __future__ import annotations

import datetime as dt
import re

from .common import Job, norm, now_utc

TECH = re.compile(r"(?i)engineer|developer|entwickler|programmer|programmierer|architect|front.?end|back.?end|"
                  r"full.?stack|software|\bai\b|\bml\b|\bllm|machine learning|\bjava\b|spring|react|typescript|"
                  r"node|\bweb\b|developer experience|\bdx\b|platform|tooling|informatiker")
NOT_TECH = re.compile(r"(?i)\b(sales|account (executive|manager)|recruit|talent|marketing|hardware|electrical|"
                      r"mechanical|elektro|mechatron|maschinenbau|nurse|pflege|driver|fahrer|lager|warehouse|"
                      r"customer success|support specialist|technician|techniker|sap\b|abap|salesforce admin|"
                      r"embedded|firmware|fpga|ios\b|android\b|unity\b|unreal|game designer|qa tester)")
NON_EU_ONLY = re.compile(r"(?i)\b(us|usa|u\.s\.|united states|canada|latam|latin america|americas|apac|india|"
                         r"philippines|brazil|mexico|australia|est|pst|cst)\b|only us|us only|north america")
EU_OK = re.compile(r"(?i)berlin|germany|deutschland|dach|europe|\beu\b|emea|cet|cest|worldwide|anywhere|global|"
                   r"world|international")
BERLIN_OR_REMOTE = re.compile(r"(?i)berlin|remote|home.?office|deutschlandweit|bundesweit|germany\s*\(remote|"
                              r"anywhere|europe|emea|\beu\b")


def _kw_hit(words, text):
    t = text.lower()
    return next((w for w in words if re.search(r"(?<![a-zäöü])" + re.escape(w.lower()), t)), None)


def prefilter(j: Job, cfg: dict) -> str | None:
    """Return a rejection reason, or None if the job should go to Claude."""
    if not j.posted_at:
        return "no post date"
    max_h = cfg["scoring"]["max_age_hours"]
    if j.posted_at < now_utc() - dt.timedelta(hours=max_h):
        return f"older than {max_h}h"
    if j.posted_at > now_utc() + dt.timedelta(hours=2):
        return "bogus future date"
    if not TECH.search(j.title):
        return "not a tech title"
    if NOT_TECH.search(j.title):
        return "non-target role"
    hit = _kw_hit(cfg["targets"]["seniority"]["exclude"], j.title)
    if hit:
        return f"seniority: {hit}"
    eth = cfg["ethics"]
    company = norm(j.company)
    if any(norm(c) and norm(c) in company for c in eth["blocked_companies"]):
        return "blocked company"
    hit = _kw_hit(eth["blocked_keywords"], f"{j.company} {j.title}")
    if hit:
        return f"ethics keyword: {hit}"
    loc = j.location or ""
    if loc and NON_EU_ONLY.search(loc) and not EU_OK.search(loc):
        return "location outside Germany/EU"
    # Company boards list explicit cities: anything that isn't Berlin, remote, or a Germany/EU-wide
    # location is on-site elsewhere (Tokyo, San Francisco, Munich…).
    if loc and j.remote is not True and not BERLIN_OR_REMOTE.search(loc) \
            and not re.fullmatch(r"(?i)\s*(germany|deutschland|dach)\s*", loc) \
            and not re.search(r"(?i)\b(remote|home.?office|deutschlandweit|bundesweit)\b", j.description[:2000]):
        return "on-site outside Berlin"
    return None
