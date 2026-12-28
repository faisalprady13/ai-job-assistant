# ai-job-assistant

Finds fresh (≤24h) jobs that fit your CV every 30 minutes. Claude (your subscription, via `claude -p`) scores
them and writes a tailored cover letter for every match. The matches arrive on Telegram with one-tap **Apply**.

```
every 30 min (launchd)                                   always on (launchd)
┌─────────────────────────────────────────────┐          ┌──────────────────────────────┐
│ fetch  ~186 company career boards only:      │          │ Telegram listener            │
│        Greenhouse · Lever · Ashby · Personio │  card →  │ ✅ Apply   → Playwright fills │
│        Recruitee · SmartRecruiters · Workday │  ─────▶  │             + submits form   │
│ free filters: ≤24h, dedupe, tech title,      │          │ 🧪 Preview → fills, screenshot│
│   seniority, ethics keywords, location       │          │ 📄 Letter  ❌ Skip            │
│ Claude haiku: score 0-100, ethics, location  │          │ /status /run /pause /resume  │
│ Claude sonnet: cover letter (EN/DE) + PDF    │          └──────────────────────────────┘
└─────────────────────────────────────────────┘
```

## Dashboard

![Weekly review dashboard: application outcome flow (synthetic demo data)](docs/dashboard-light.png)

<sub>Synthetic demo data (`scripts/make_fixture_db.py`). Dark mode: [docs/dashboard-dark.png](docs/dashboard-dark.png)</sub>

The weekly review runs at `http://localhost:8787`. Its core is an interactive **application-outcome Sankey**
(applied → interview rounds → offer / rejected / ghosted), backed by a typed API:
- KPI tiles and filters by period, track, bot vs manual, and posting language;
- a drawer to correct an application's path;
- improvement proposals with Apply / Undo;
- pipeline and apply-bot health stats.

| Layer | Stack |
|---|---|
| UI | React 19 · TypeScript · Vite · Tailwind CSS v4 · shadcn/ui (Radix) · TanStack Query · custom SVG Sankey |
| API | Python 3.12 stdlib HTTP server (localhost-only, CSRF token, Host/Origin checks, strict CSP) |
| AI | Claude via the Claude Code CLI (`claude -p`, all tools disabled for untrusted input) |
| Automation | Playwright (form filling), launchd schedules, Telegram Bot API, Gmail IMAP (read-only) |
| Quality | oxlint (incl. `react/no-danger`) · Vitest + Testing Library · Playwright e2e · GitHub Actions CI |

```
frontend/src/
  api/          typed client (CSRF), API types, TanStack Query hooks
  features/     sankey/ (pure layout + SVG chart) · applications/ · proposals/ · filters/ · kpis/ · stats/ · review/
  components/ui shadcn/ui primitives
jobbot/         Python: sources, scoring, apply bot, mail tracking, stages, weekly evaluation, web API
scripts/        make_fixture_db.py (synthetic data for demos and e2e tests)
```

### Frontend development
```sh
cd frontend && npm ci
JOBBOT_DEV=1 ../.venv/bin/python -m jobbot.web &   # API on :8787 (also accepts the Vite origin)
npm run dev                                          # UI on :5173 with hot reload, /api proxied
npm run lint && npm run typecheck && npm test        # oxlint · tsc · Vitest
npm run build && npm run e2e                         # Playwright against a synthetic database
```

## Requirements
- macOS (scheduling uses launchd), Python 3.12, [uv](https://docs.astral.sh/uv/) or pip, Node.js ≥ 20 (dashboard build)
- [Claude Code](https://claude.com/claude-code) CLI logged in with your Claude subscription (`claude -p` does all the AI work,
  no API key needed)
- `pdftotext` (`brew install poppler`) to turn your CV into text
- A Telegram bot (create one with @BotFather). Optional: a Gmail app password for outcome tracking.

## Setup (one-time)
```sh
git clone https://github.com/faisalprady13/ai-job-assistant && cd ai-job-assistant
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m playwright install chromium

cp config.example.yaml config.yaml          # fill in YOUR profile, facts, targets, ethics rules, companies
mkdir -p data && cp ~/path/to/your-cv.pdf data/cv.pdf && pdftotext -layout data/cv.pdf data/cv.txt

.venv/bin/python -m jobbot.setup            # Telegram bot token + chat id, optional Adzuna / Gmail
.venv/bin/python -m jobbot.check --dry      # try one run without Telegram
./install.sh                                # builds the dashboard, installs + starts the launchd agents
```
Uninstall: `./install.sh uninstall`

**Private files stay local:** `config.yaml`, `.env` (tokens/passwords), `data/` (CV, database, letters, screenshots)
and `logs/` are git-ignored.

## Everyday
- **Config:** `config.yaml` holds targets, threshold, ethics rules, salary, skill ratings, `extra_facts` and companies.
  Changes apply on the next run.
- **Run now:** send `/run` in Telegram, or `.venv/bin/python -m jobbot.check --force` (`--dry` = no Telegram).
- **Preview one form:** `.venv/bin/python -m jobbot.apply <id> --preview`
- **Logs:** `logs/check.log`, `logs/listener.log`, `logs/apply.log`. Screenshots: `data/screens/`. Letters: `data/letters/`.
- **Database:** `data/jobbot.db` (SQLite). Every job seen and why it was filtered or scored:
  `sqlite3 data/jobbot.db "select score,title,company,status_reason from jobs order by first_seen desc limit 30"`

## Email tracking + weekly self-review
- **Gmail (read-only IMAP):** after every 30-minute check, jobbot reads *likely job emails only* (Gmail-side filter:
  ATS senders, companies you applied to, application keywords). Claude classifies each one with no tools:
  confirmation / rejection / interview invite / assessment / offer. jobbot links it to the application and stores
  metadata plus a 1-line summary, **never the email body**. Interviews, assessments and offers are pinged on Telegram
  right away. Confirmations of applications you sent yourself are picked up automatically.
- **Application paths:** applied → round 1 → round 2 → … → offer / rejected / ghosted (no news for 90 days).
  Reschedule emails don't count as new rounds. Fix anything in the dashboard drawer; your edits always win.
- **Weekly review (Sundays 19:00):** metrics, rule-based proposals (with minimum sample sizes) and Claude's review
  of aggregated stats. Telegram gets a summary and a link to **http://localhost:8787** (Mac only).
- **Dashboard:** interactive outcome flow (Sankey) with filters by period, track, bot vs manual and language,
  plus pipeline stats, apply-bot health and board leaderboard. Proposals have **Apply / Dismiss**, and every applied
  change has **Undo** (the config is restored byte for byte, and a backup is written first).
- **Limits on what can change:** threshold (60–85), adding/removing boards (verified live and ethics-checked),
  adding blocked keywords (tightening only), and facts/skill ratings **only from your own answers**. The ethics rules,
  apply safeguards and salary/permit facts cannot be changed from the dashboard.
- Commands: `.venv/bin/python -m jobbot.mail --dry` · `.venv/bin/python -m jobbot.evaluate --dry` ·
  Telegram `/report`, `/mail`.

## Apply safety rules
- Nothing is submitted unless you tap **Apply** on that specific job.
- Auto-submit only on Greenhouse / Lever / Ashby / Personio / Recruitee hosted forms (SmartRecruiters has a CAPTCHA and Workday needs an account, so those are always manual). Unknown sites, CAPTCHAs, required questions
  the bot can't answer from your CV/config, and unconfirmed submissions all go to **manual**: you get the link,
  the cover letter PDF and the pre-written answers.
- The bot never invents facts. Add recurring answers to `form_facts.extra_facts`.
- Diversity/EEO questions are answered "prefer not to say". Max 15 submissions a day. You get a warning
  if you already applied to the same company in the last 30 days.
- Job postings are untrusted text, so every Claude call runs with all tools disabled.

## Limits
- Runs only while your Mac is awake. Missed runs catch up once on wake.
- Scoring/writing uses your Claude subscription limits (≈ a few haiku calls per run and one sonnet call per match).
- Jobs come only from the company boards in `config.yaml` (aggregators are off). A company that isn't listed won't show up, so add slugs as you find companies you like.
- Only jobs with a real post date count (strict 24h rule). Workday only says "Posted Today/Yesterday", so its ages are approximate.
- Boards are polled with ETags, so an unchanged board costs a few hundred bytes.

## License
[MIT](LICENSE)
