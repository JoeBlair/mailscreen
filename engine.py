"""Triage orchestration: rules + cache + Claude, in that order of priority.

For each email:
  1. if a saved rule matches the sender -> use it (no API call)
  2. else if we've classified this exact message before -> reuse the cache
  3. else -> send it to Claude

This makes re-runs nearly free (only genuinely new mail hits the API) and makes
the tool learn: once you save a rule for a sender, it's never re-judged.
"""
import json
import os

import classifier
import rules

CACHE_PATH = os.path.join(os.path.dirname(__file__), "reports", "classify_cache.json")
SUGGEST = {  # the single source of truth for "where should this live"
    "legit_important": "inbox",
    "legit_promotional": "inbox",
    "spam": "junk",
    "phishing": "junk",
}
_FIELDS = ("category", "confidence", "reason")


def _load_cache() -> dict:
    if os.path.exists(CACHE_PATH):
        try:
            with open(CACHE_PATH, encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _save_cache(cache: dict) -> None:
    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f)


def triage(emails: list[dict], use_cache: bool = True) -> list[dict]:
    rdata = rules.load()
    cache = _load_cache() if use_cache else {}
    to_classify: list[dict] = []
    ruled = cached = 0

    for e in emails:
        forced = rules.match(e["sender_addr"], rdata)
        if forced:
            e.update(category=forced, confidence="high", reason="your saved rule", ruled=True)
            ruled += 1
        elif use_cache and e["id"] in cache:
            e.update(cache[e["id"]])
            cached += 1
        else:
            to_classify.append(e)

    if to_classify:
        classified = {c["id"]: c for c in classifier.classify_all(to_classify)}
        for e in emails:
            ce = classified.get(e["id"])
            if ce:
                for k in _FIELDS:
                    e[k] = ce[k]
                cache[e["id"]] = {k: ce[k] for k in _FIELDS}

    # one consistent rule for the suggested folder, whatever the source
    for e in emails:
        e["suggested_folder"] = SUGGEST.get(e["category"], "junk")

    if use_cache:
        _save_cache(cache)
    if ruled or cached:
        print(f"  ({ruled} by your rules, {cached} from cache, {len(to_classify)} newly classified)")
    return emails
