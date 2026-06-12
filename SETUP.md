# Quick setup checklist

Two things to sign up for, two things to install. ~5 minutes total.

## Sign up for (get 2 keys)

**1. Anthropic API key** — pays for the classification.
- Go to <https://console.anthropic.com> → sign up / log in
- Settings → API Keys → Create key → copy it (starts with `sk-ant-`)
- Add a few dollars of credit under Billing (this whole job costs cents)

**2. Microsoft app registration** — lets the script read your Hotmail. Free.
- Go to <https://entra.microsoft.com> → sign in with your Hotmail account
- **App registrations → New registration**
  - Name: `mailscreen`
  - Account types: **Personal Microsoft accounts only**
  - Redirect URI: leave blank → **Register**
- Copy the **Application (client) ID** from the overview page
- **Authentication → Advanced settings → "Allow public client flows" → Yes → Save**

## Install

```bash
cd /Users/joseph/Dev/mailscreen
uv venv && source .venv/bin/activate && uv pip install -r requirements.txt
```

(No `uv`? `brew install uv` first.)

## Put the keys in

```bash
cp .env.example .env
open -e .env        # paste both values, save
```

`.env` should look like (your real values, no quotes, no spaces around `=`):

```
ANTHROPIC_API_KEY=sk-ant-api03-xxxx
GRAPH_CLIENT_ID=1a2b3c4d-5e6f-7890-abcd-ef1234567890
```

## Run

```bash
python screen.py --limit 50     # small test; first run asks you to log in
python screen.py                # full sweep -> writes report CSV
python screen.py --move         # apply fixes (asks first; nothing deleted)
```

First run prints a URL + code: open the URL, enter the code, sign in, approve.
After that the login is remembered.
