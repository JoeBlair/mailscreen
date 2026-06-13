"""Screen a Hotmail inbox + junk folder and write a review report.

Default mode is report-only: nothing in your mailbox is changed. It writes a CSV
you can eyeball, flagging which messages look misfiled.

  python screen.py                 # fetch all, classify, write report
  python screen.py --limit 100     # only the newest 100 per folder (quick test)
  python screen.py --move          # ALSO move misfiled mail (asks first)
"""
import argparse
import csv
import os
import datetime as dt
from collections import Counter

import webbrowser

from dotenv import load_dotenv

import providers
import classifier
import engine
import visualize

load_dotenv()


def needs_move(e: dict) -> bool:
    """A message is 'misfiled' if where it should be differs from where it is."""
    return e["suggested_folder"] != e["folder"]


REPORT_DIR = os.path.join(os.path.dirname(__file__), "reports")
UNSUB_LOG = os.path.join(REPORT_DIR, "unsubscribed.csv")


def _already_unsubscribed() -> set[str]:
    """Sender addresses we've already successfully unsubscribed from."""
    done: set[str] = set()
    if os.path.exists(UNSUB_LOG):
        with open(UNSUB_LOG, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row.get("status") == "ok":
                    done.add((row.get("sender_addr") or "").lower())
    return done


def _log_unsubscribe(e: dict, status: str) -> None:
    os.makedirs(REPORT_DIR, exist_ok=True)
    new_file = not os.path.exists(UNSUB_LOG)
    with open(UNSUB_LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(["timestamp", "status", "sender_name", "sender_addr", "subject", "unsub_url"])
        w.writerow([
            dt.datetime.now().isoformat(timespec="seconds"), status,
            e["sender_name"], e["sender_addr"], e["subject"], e.get("unsub_url", ""),
        ])


def write_report(emails: list[dict]) -> str:
    os.makedirs(REPORT_DIR, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(REPORT_DIR, f"report_{stamp}.csv")
    cols = [
        "action", "current_folder", "suggested_folder", "category", "confidence",
        "unsubscribe", "unsub_url", "sender_name", "sender_addr", "subject",
        "received", "reason", "message_id",
    ]
    # Misfiled + high-confidence problems first, so the top of the file is what matters.
    emails_sorted = sorted(emails, key=lambda e: (not needs_move(e), e["category"]))
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for e in emails_sorted:
            action = (
                f"MOVE {e['folder']} -> {e['suggested_folder']}" if needs_move(e) else "keep"
            )
            unsub = (
                "one-click" if e.get("unsub_oneclick")
                else "link" if e.get("unsub_url")
                else "email" if e.get("unsub_mailto")
                else ""
            )
            w.writerow([
                action, e["folder"], e["suggested_folder"], e["category"], e["confidence"],
                unsub, e.get("unsub_url", ""), e["sender_name"], e["sender_addr"],
                e["subject"], e["received"], e["reason"], e["id"],
            ])
    return path


def print_summary(emails: list[dict]) -> None:
    cats = Counter(e["category"] for e in emails)
    misfiled = [e for e in emails if needs_move(e)]
    good_in_junk = [e for e in misfiled if e["folder"] == "junk"]
    junk_in_inbox = [e for e in misfiled if e["folder"] == "inbox"]

    print("\n" + "=" * 50)
    print(f"Screened {len(emails)} emails")
    print("-" * 50)
    for cat in classifier.CATEGORIES:
        print(f"  {cat:<20} {cats.get(cat, 0)}")
    print("-" * 50)
    print(f"  Good mail stuck in Junk:   {len(good_in_junk)}  -> should move to Inbox")
    print(f"  Spam/phishing in Inbox:    {len(junk_in_inbox)}  -> should move to Junk")
    unsub = sum(1 for e in emails if e.get("unsub_oneclick") and e["category"] == "legit_promotional")
    print(f"  Promotional, 1-click unsub: {unsub}  -> --unsubscribe to clear out")
    print("=" * 50)


def do_moves(provider, emails: list[dict]) -> None:
    misfiled = [e for e in emails if needs_move(e)]
    if not misfiled:
        print("Nothing to move.")
        return
    print(f"\nAbout to move {len(misfiled)} messages between Inbox and Junk.")
    if input("Type 'yes' to proceed: ").strip().lower() != "yes":
        print("Aborted — no changes made.")
        return
    for i, e in enumerate(misfiled, 1):
        provider.move(e["id"], e["suggested_folder"])
        print(f"  [{i}/{len(misfiled)}] moved: {e['subject'][:60]}")
    print("Done.")


def do_unsubscribe(provider, emails: list[dict]) -> None:
    """One-click unsubscribe — restricted to legitimate promotional mail.

    We deliberately do NOT auto-unsubscribe from spam or phishing: hitting their
    unsubscribe endpoint confirms your address is live and invites more. Those
    are better handled by moving to Junk. Use the dashboard's clickable links if
    you want to unsubscribe from something manually.
    """
    already = _already_unsubscribed()
    targets = [
        e for e in emails
        if e.get("unsub_oneclick") and e["category"] == "legit_promotional"
        and (e["sender_addr"] or "").lower() not in already
    ]
    skipped = sum(
        1 for e in emails
        if e.get("unsub_oneclick") and e["category"] == "legit_promotional"
        and (e["sender_addr"] or "").lower() in already
    )
    if skipped:
        print(f"Skipping {skipped} sender(s) already unsubscribed (logged in {UNSUB_LOG}).")
    if not targets:
        print("Nothing new to unsubscribe from.")
        return
    print(f"\nFound {len(targets)} promotional senders with one-click unsubscribe:")
    for e in targets:
        print(f"  - {e['sender_name'] or e['sender_addr']}: {e['subject'][:50]}")
    if input("\nType 'yes' to unsubscribe from all of these: ").strip().lower() != "yes":
        print("Aborted — no unsubscribes sent.")
        return
    ok = 0
    for i, e in enumerate(targets, 1):
        success = provider.unsubscribe(e["unsub_url"])
        ok += success
        _log_unsubscribe(e, "ok" if success else "failed")
        print(f"  [{i}/{len(targets)}] {'OK ' if success else 'FAILED'} {e['sender_name'] or e['sender_addr']}")
    print(f"Done. {ok}/{len(targets)} succeeded. Logged to {UNSUB_LOG}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="max messages per folder")
    ap.add_argument("--move", action="store_true", help="move misfiled mail (asks first)")
    ap.add_argument("--unsubscribe", action="store_true",
                    help="one-click unsubscribe from promotional mail (asks first)")
    ap.add_argument("--provider", default="outlook",
                    help="mailbox to screen: outlook (default) | gmail")
    ap.add_argument("--no-cache", action="store_true",
                    help="re-classify everything, ignoring the cache")
    args = ap.parse_args()

    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit(
            "ANTHROPIC_API_KEY is not set. Copy .env.example to .env and add your key "
            "(see SETUP.md). Get one at https://console.anthropic.com/settings/keys"
        )

    provider = providers.get_provider(args.provider)
    provider.authenticate()

    print(f"Fetching mail ({provider.name})...")
    inbox = provider.fetch("inbox", args.limit)
    junk = provider.fetch("junk", args.limit)
    emails = inbox + junk
    print(f"  inbox: {len(inbox)}   junk: {len(junk)}")

    if not emails:
        print("No messages found.")
        return

    print("Triaging (rules -> cache -> Claude)...")
    emails = engine.triage(emails, use_cache=not args.no_cache)

    path = write_report(emails)
    print_summary(emails)
    print(f"\nReport written to: {path}")

    dashboard = visualize.build_dashboard(path)
    print(f"Dashboard:         {dashboard}")
    webbrowser.open("file://" + os.path.abspath(dashboard))

    if args.move:
        do_moves(provider, emails)
    if args.unsubscribe:
        do_unsubscribe(provider, emails)
    if not (args.move or args.unsubscribe):
        print("\nReport-only mode (the dashboard that just opened is read-only).")
        print("To ACT on this — move mail, unsubscribe, group by sender — run:")
        print("    python app.py")
        print("Or bulk from the CLI: python screen.py --move --unsubscribe")


if __name__ == "__main__":
    main()
