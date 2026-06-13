# Architecture

A tour of how mailscreen is put together — for anyone reading the code (including
future-you).

## What it does

Pulls your Hotmail Inbox + Junk, has Claude classify each message
(important / promotional / spam / phishing), and lets you fix your spam filter's
mistakes: move misfiled mail, bulk-unsubscribe, and save rules so it improves
over time. Two front ends share the same engine: a **CLI** (`screen.py`) and an
**interactive web app** (`app.py`).

## Stack

| Layer | Technology | Role |
|-------|-----------|------|
| Language | Python 3.10+ | everything |
| AI | Anthropic Claude Haiku (`anthropic` SDK) | classification — structured outputs (forced JSON) + prompt caching (rubric billed once) |
| Mailbox | Microsoft Graph REST API (`requests`) + MSAL (`msal`) | read/move mail, OAuth device-code login |
| Web app | Flask + vanilla HTML/CSS/JS, Chart.js (CDN) | interactive review & actions |
| Config | python-dotenv (`.env`) | keep secrets out of code |
| Storage | plain files (CSV reports, JSON rules/cache) | no database; everything inspectable |
| Dev env | uv virtualenv | fast, isolated deps |

There is **no database and no server backend**. All state is files on disk
(`reports/`, `rules.json`, `token_cache.bin`). That's what keeps it private and
easy to read.

## The core idea: a normalized email dict

Everything past "fetch" operates on a plain dict with provider-neutral keys
(`id, folder, subject, sender_name, sender_addr, preview, received, unsub_url,
spf, dkim, dmarc, …`). The AI, reporting, and UI code never touch Microsoft
Graph directly — so swapping in Gmail means writing one new provider class and
nothing downstream changes.

## Layers

```
                  ┌─ screen.py  (CLI: fetch → triage → report)
 ENTRY POINTS ────┤
                  └─ app.py     (web server: interactive review & act)
                        │
   ┌────────────────────┼─────────────────────────────┐
   │ 1. MAIL ACCESS     │ 2. INTELLIGENCE             │ 3. PRESENTATION
   │ (provider-specific)│ (provider-agnostic)         │
   │                    │                             │
   │ providers.py ──┐   │ engine.py ──┬─ rules.py     │ visualize.py (static HTML)
   │ graph_client.py│   │  (triage)   └─ classifier.py│ app.py        (Flask + JS)
   │ auth.py ───────┘   │                (Claude)     │
   └────────────────────┴─────────────────────────────┘
```

### 1. Mail access (the only provider-specific code)
- **providers.py** — `MailProvider` abstract base + factory. `OutlookProvider`
  is built; `GmailProvider` is a documented stub. Pick with `--provider`.
- **graph_client.py** — raw Microsoft Graph REST calls (fetch/move) plus header
  parsing for unsubscribe links and SPF/DKIM/DMARC signals.
- **auth.py** — OAuth device-code login and token caching.

### 2. Intelligence (provider-agnostic)
- **engine.py** — `triage()`: the priority chain **rules → cache → Claude**.
  Saved rules win first (free), then previously-cached verdicts (free), then only
  genuinely new mail is sent to Claude. This is why re-runs are nearly free.
- **rules.py** — persistent allow/block rules by sender or `@domain`.
- **classifier.py** — the Claude call: the rubric/prompt, batching, structured
  JSON output, prompt caching.

### 3. Presentation
- **visualize.py** — builds a static, read-only HTML dashboard (charts + table).
- **app.py** — Flask server + an embedded single-page HTML/JS app that performs
  live actions (move, unsubscribe, save rules) against the mailbox.

## Data flow — `python screen.py`

```
auth.get_access_token            (auth.py, via OutlookProvider)
  → provider.fetch inbox + junk  (graph_client.py)  → normalized email dicts
  → engine.triage                (rules → cache → classifier/Claude)
  → write_report CSV             (screen.py)         → reports/report_*.csv
  → visualize.build_dashboard    → reports/dashboard_*.html  (opens in browser)
```

## Data flow — `python app.py`

```
provider.authenticate            (login, reused token)
  → load newest report CSV into memory
  → serve interactive page at http://127.0.0.1:5000
  → user actions POST to /api/move, /api/unsubscribe, /api/rule
        move        → graph_client move (provider)
        unsubscribe → one-click POST + append reports/unsubscribed.csv
        rule        → rules.add() (rules.json) + reflect in-memory
```

## Where state lives (all gitignored)

| File | What |
|------|------|
| `.env` | your two secrets (Anthropic key, Graph client id) |
| `token_cache.bin` | Microsoft login token (so you don't re-login) |
| `rules.json` | your saved allow/block rules |
| `reports/report_*.csv` | each run's classification results |
| `reports/classify_cache.json` | per-message verdict cache (makes re-runs cheap) |
| `reports/unsubscribed.csv` | audit log of unsubscribes |

## Suggested reading order

`rules.py` → `auth.py` → `graph_client.py` → `providers.py` → `classifier.py`
→ `engine.py` → `visualize.py` → `screen.py` → `app.py`

Start at `main()` in `screen.py` and follow each call down — that's the whole
pipeline end to end.
