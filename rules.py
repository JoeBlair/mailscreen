"""Persistent allow/block rules — the tool learns your decisions.

A rule maps a sender to a forced category, so you never re-judge the same sender.
A rule's `match` is either a full address (``deals@groupon.com``) or a whole
domain (``@groupon.com``). Exact-address rules win over domain rules.

Stored in rules.json (gitignored — it's your personal data). Edited from the CLI
or from the web app's group-by-sender view.

  python rules.py list
  python rules.py allow newsletter@strava.com      # -> always legit_important
  python rules.py block @spammydomain.com          # -> always spam
  python rules.py add  deals@groupon.com legit_promotional
  python rules.py remove @groupon.com
"""
import json
import os
import sys
import datetime as dt

RULES_PATH = os.path.join(os.path.dirname(__file__), "rules.json")
VALID = ("legit_important", "legit_promotional", "spam", "phishing")


def load() -> dict:
    if os.path.exists(RULES_PATH):
        with open(RULES_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {"rules": {}}


def _save(data: dict) -> None:
    with open(RULES_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)


def _key(sender: str) -> str:
    s = (sender or "").strip().lower()
    return s if s.startswith("@") else s  # addresses and @domains both stored lowercased


def match(sender_addr: str, data: dict | None = None) -> str | None:
    """Return the forced category for a sender, or None. Exact addr beats domain."""
    data = data if data is not None else load()
    rules = data.get("rules", {})
    addr = (sender_addr or "").strip().lower()
    if addr in rules:
        return rules[addr]["category"]
    if "@" in addr:
        domain = "@" + addr.split("@", 1)[1]
        if domain in rules:
            return rules[domain]["category"]
    return None


def add(sender: str, category: str) -> None:
    if category not in VALID:
        sys.exit(f"Invalid category '{category}'. Choose from: {', '.join(VALID)}")
    data = load()
    data.setdefault("rules", {})[_key(sender)] = {
        "category": category,
        "added": dt.datetime.now().isoformat(timespec="seconds"),
    }
    _save(data)


def remove(sender: str) -> bool:
    data = load()
    removed = data.get("rules", {}).pop(_key(sender), None) is not None
    if removed:
        _save(data)
    return removed


def _cli() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd = sys.argv[1]
    if cmd == "list":
        rules = load().get("rules", {})
        if not rules:
            print("No rules yet.")
        for k, v in sorted(rules.items()):
            print(f"  {k:<35} -> {v['category']:<18} (added {v['added'][:10]})")
    elif cmd == "allow" and len(sys.argv) == 3:
        add(sys.argv[2], "legit_important"); print(f"Always inbox: {sys.argv[2]}")
    elif cmd == "block" and len(sys.argv) == 3:
        add(sys.argv[2], "spam"); print(f"Always junk: {sys.argv[2]}")
    elif cmd == "add" and len(sys.argv) == 4:
        add(sys.argv[2], sys.argv[3]); print(f"Rule: {sys.argv[2]} -> {sys.argv[3]}")
    elif cmd == "remove" and len(sys.argv) == 3:
        print("Removed." if remove(sys.argv[2]) else "No such rule.")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    _cli()
