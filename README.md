# mailscreen

**An AI mail-screening tool that fixes your spam filter's mistakes — privately.**

Screen a spam-flooded **Hotmail / Outlook.com** account with Claude: rescue real
mail buried in Junk, catch spam and phishing sitting in your Inbox, and bulk
one-click-unsubscribe from newsletters — all from your own machine.

It connects to your mailbox with the Microsoft Graph API, classifies every
message with Claude (legit / promotional / spam / phishing), and gives you a
visual dashboard and an interactive review app. **It changes nothing until you
tell it to.**

Unlike hosted inbox cleaners, your mail never passes through a third party's
servers — you run it yourself with your own keys. See [Privacy](#privacy).

## What you need

- Python 3.10+
- An **Anthropic API key** — https://console.anthropic.com/settings/keys
- A free **Microsoft app registration** (one-time, ~3 minutes — step 1 below)

## Setup

### 1. Register a Microsoft app (one-time)

This is how Microsoft lets a script read your personal mailbox securely. It's
free and you only do it once.

1. Go to <https://entra.microsoft.com> (or the Azure Portal → "App registrations") and sign in with your Hotmail account.
2. **App registrations → New registration.**
   - Name: `mailscreen` (anything).
   - Supported account types: **"Personal Microsoft accounts only"**.
   - Leave Redirect URI blank. Click **Register**.
3. Copy the **Application (client) ID** shown on the overview page.
4. Left menu → **Authentication** → scroll to **Advanced settings** →
   set **"Allow public client flows"** to **Yes** → **Save**.
   (This enables the device-code login the script uses.)

No client secret is needed. Permissions (`Mail.ReadWrite`) are requested at
login time and you approve them in the browser.

### 2. Install and configure

```bash
cd mailscreen
pip install -r requirements.txt
cp .env.example .env
# edit .env: paste your ANTHROPIC_API_KEY and the GRAPH_CLIENT_ID from step 1
```

## Use

Start small to confirm it works end-to-end:

```bash
python screen.py --limit 50
```

The first run prints a URL and a code — open the URL, enter the code, sign in,
and approve. The login is cached (`token_cache.bin`), so later runs are silent.

Then run the full sweep:

```bash
python screen.py
```

It writes `report_<timestamp>.csv` and prints a summary like:

```
Screened 1843 emails
  legit_important      221
  legit_promotional    640
  spam                 812
  phishing             170
  Good mail stuck in Junk:   34  -> should move to Inbox
  Spam/phishing in Inbox:    118 -> should move to Junk
```

Open the CSV (misfiled messages are sorted to the top). The `action` column
shows what *would* happen. Nothing has changed in your mailbox yet.

### Applying changes (phase 2)

Once you trust the report, let it move the misfiled mail. It asks for
confirmation and only moves between Inbox and Junk — nothing is deleted:

```bash
python screen.py --move
```

To also clear out newsletters, one-click-unsubscribe from **legitimate
promotional** senders (asks first). For safety this skips spam and phishing —
unsubscribing from those just confirms your address is live. Use the dashboard's
clickable **Unsub** links to handle anything manually:

```bash
python screen.py --unsubscribe          # or combine: --move --unsubscribe
```

## Interactive review (pick & act)

For hands-on control — overriding the AI's category and choosing exactly which
messages to act on — run the local web app instead of the static dashboard:

```bash
python app.py
```

It loads your most recent report, opens <http://127.0.0.1:5000>, and lets you:

- **tick rows** and click **Move selected** or **Unsubscribe selected**
- **change a row's category** with the dropdown — the move target updates live
  (e.g. re-label a "spam" as "legit_important" and it'll now move to Inbox)
- filter/search/sort exactly like the static dashboard

Actions run against your live mailbox the moment you click (with a confirm
prompt); unsubscribes are still one-click-only, skip phishing, and are logged.
Press Ctrl-C in the terminal to stop the server.

## Notes

- **Cost:** Haiku is cheap — thousands of emails classify for roughly a few US
  cents. The rubric is prompt-cached so it isn't re-billed every batch.
- **Privacy:** sender, subject, and a 400-character preview of each email are
  sent to the Anthropic API for classification. Bodies/attachments are not.
- **Scope:** the app requests `Mail.ReadWrite` so the optional `--move` step
  works without a second login. Without `--move`, the script only ever reads.
- **Tuning:** edit the rubric in `classifier.py` (`SYSTEM_PROMPT`) to match how
  you personally draw the spam / promotional / important lines.

## Rules — it learns your decisions

Once you've judged a sender, you shouldn't have to again. Saved rules force a
sender (or whole domain) to a category, and they take priority over the AI on
every future run — so a sender you've ruled is never re-classified (and never
costs an API call).

You create rules two ways:

- **In the web app** — switch to **Group by sender**, then click **Always Inbox**
  / **Always Junk** on a sender. That saves the rule *and* moves their existing
  mail immediately. (Bulk **Unsub all** is there too.)
- **From the CLI:**
  ```bash
  python rules.py allow newsletter@strava.com     # always Inbox
  python rules.py block @spammydomain.com          # always Junk (whole domain)
  python rules.py add deals@groupon.com legit_promotional
  python rules.py list
  python rules.py remove @groupon.com
  ```

Rules live in `rules.json` (gitignored — your personal data). Exact-address
rules beat domain rules.

**Caching:** classifications are cached by message, so re-running only sends
genuinely new mail to Claude — repeat runs are nearly free. Force a fresh pass
with `python screen.py --no-cache`.

## Privacy

This is a self-hosted tool — it runs entirely on your machine with your own
credentials. There is no mailscreen server.

- **What stays local:** your login token (`token_cache.bin`), all reports, and
  the unsubscribe log. All are gitignored and never leave your computer.
- **What leaves your machine:** for each email, only the **sender, subject, and
  a ~400-character preview** are sent to the Anthropic API for classification.
  Full bodies, attachments, and your address book are never sent.
- **Mailbox access** is a direct OAuth connection between your machine and
  Microsoft. Credentials are never written into the code or reports.

If that tradeoff isn't acceptable for you, you can swap the LLM classifier in
[classifier.py](classifier.py) for a local/offline model — the rest of the tool
is provider-agnostic.

## Disclaimer

Provided as-is under the MIT license, with no warranty. It moves and unsubscribes
real mail in your account — start with `--limit` and report-only mode, review the
results, and use the actions at your own risk.

## Mailboxes / providers

Pick the mailbox per run with `--provider` (default `outlook`):

```bash
python screen.py --provider outlook
python app.py --provider outlook
```

The mail-access layer is abstracted in [providers.py](providers.py); everything
downstream (classifier, report, dashboard, app) is provider-agnostic and works
on a normalized email dict. Adding a new mailbox = implementing one class:

- **`OutlookProvider`** — Hotmail / Outlook.com / Live (built, via Microsoft Graph).
- **`GmailProvider`** — stub with a step-by-step docstring for what to implement
  (Gmail API; "Junk" is the `SPAM` label, moves are label edits). Selecting
  `--provider gmail` runs but raises a clear "not built yet" message.

## Understanding the code

See [ARCHITECTURE.md](ARCHITECTURE.md) for the stack, the layer diagram, and the
end-to-end data flow — plus a suggested reading order.

## Files

| File | Purpose |
|------|---------|
| [providers.py](providers.py) | Provider abstraction + factory (Outlook built, Gmail stub) |
| [auth.py](auth.py) | Microsoft device-code login + token cache |
| [graph_client.py](graph_client.py) | Low-level Microsoft Graph calls + unsubscribe/auth signals |
| [classifier.py](classifier.py) | Batched Claude Haiku classification + rubric |
| [rules.py](rules.py) | Saved allow/block rules (learns your decisions) + CLI |
| [engine.py](engine.py) | Triage: rules → cache → Claude |
| [screen.py](screen.py) | Orchestrator: fetch → triage → report → (move/unsubscribe) |
| [visualize.py](visualize.py) | Static HTML dashboard from a report |
| [app.py](app.py) | Interactive local web app: pick rows & act |
