"""Classify emails with Claude Haiku.

Emails are sent in batches to keep cost/latency low. The rubric lives in the
system prompt and is prompt-cached, so it's only billed in full once per run.
"""
import json

import anthropic

MODEL = "claude-haiku-4-5"
BATCH_SIZE = 20

CATEGORIES = ["legit_important", "legit_promotional", "spam", "phishing"]

SYSTEM_PROMPT = """You are an email triage assistant. You are given a batch of emails \
pulled from a personal Hotmail account. Some are real and important, some are newsletters \
or promotions, some are spam, and some are phishing/scam attempts. The account's own spam \
filter is unreliable: real mail ends up in Junk and junk ends up in the Inbox, so DO NOT \
trust the folder an email is currently in — judge it on its own merits.

For each email, decide:

category — one of:
  - legit_important   : a real message the user likely wants (personal mail, receipts,
                        account/security notices from services they actually use, bills,
                        appointments, work, shipping updates).
  - legit_promotional : legitimate but low-priority (newsletters, marketing from real
                        companies the user has a relationship with, sales).
  - spam              : unsolicited bulk junk, not necessarily malicious.
  - phishing          : attempts to steal credentials/money or impersonate a brand/person —
                        fake "your account is locked", lottery/prize, invoice scams,
                        sextortion, spoofed senders, mismatched/suspicious links.

confidence — high | medium | low.

suggested_folder — where it SHOULD live:
  - "inbox" for legit_important.
  - "junk"  for spam and phishing.
  - For legit_promotional, use "inbox" (leave it) — the user sorts those themselves.

reason — one short clause (max ~12 words) explaining the call.

Phishing signals to weight heavily: urgency + a link, sender display name not matching the
email domain, generic greetings, requests for passwords/payment/gift cards, lookalike
domains, "you won"/"unclaimed funds", threats. When something looks like phishing, prefer
phishing over spam.

Some emails include an "auth:" line with the results of the receiving server's
anti-spoofing checks (SPF / DKIM / DMARC) and whether the Reply-To address is on a
different domain than the sender. SPF/DKIM/DMARC = "fail" (especially DMARC fail) and a
mismatched reply-to domain are strong indicators of spoofing/phishing — weight them
heavily. Conversely, "pass" on all three is mild evidence a brand email is genuine.

Return your answer strictly in the requested JSON schema. The "ref" field MUST echo back
the integer ref you were given for each email, in the same order."""

SCHEMA = {
    "type": "object",
    "properties": {
        "classifications": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "ref": {"type": "integer"},
                    "category": {"type": "string", "enum": CATEGORIES},
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                    "suggested_folder": {"type": "string", "enum": ["inbox", "junk"]},
                    "reason": {"type": "string"},
                },
                "required": ["ref", "category", "confidence", "suggested_folder", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["classifications"],
    "additionalProperties": False,
}


def _render_batch(emails: list[dict], start: int) -> str:
    lines = []
    for i, e in enumerate(emails):
        ref = start + i
        block = [
            f"--- ref {ref} ---",
            f"currently_in: {e['folder']}",
            f"from: {e['sender_name']} <{e['sender_addr']}>",
            f"subject: {e['subject']}",
        ]
        auth = []
        if e.get("spf") or e.get("dkim") or e.get("dmarc"):
            auth.append(
                f"spf={e.get('spf') or '?'} dkim={e.get('dkim') or '?'} dmarc={e.get('dmarc') or '?'}"
            )
        if e.get("reply_mismatch"):
            auth.append("reply-to on a different domain than sender")
        if auth:
            block.append("auth: " + "; ".join(auth))
        block.append(f"preview: {e['preview']}")
        lines.append("\n".join(block))
    return "\n\n".join(lines)


def classify_all(emails: list[dict]) -> list[dict]:
    """Return the input emails, each with classification fields merged in."""
    client = anthropic.Anthropic()
    results_by_ref: dict[int, dict] = {}

    for start in range(0, len(emails), BATCH_SIZE):
        batch = emails[start : start + BATCH_SIZE]
        print(f"  classifying {start + 1}-{start + len(batch)} of {len(emails)}...")
        resp = client.messages.create(
            model=MODEL,
            max_tokens=4096,
            system=[
                {
                    "type": "text",
                    "text": SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            messages=[{"role": "user", "content": _render_batch(batch, start)}],
            output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
        )
        text = next(b.text for b in resp.content if b.type == "text")
        for item in json.loads(text)["classifications"]:
            results_by_ref[item["ref"]] = item

    # Merge results back onto the emails by position.
    merged = []
    for ref, e in enumerate(emails):
        c = results_by_ref.get(ref, {
            "category": "spam", "confidence": "low",
            "suggested_folder": "junk", "reason": "classification missing",
        })
        merged.append({**e, **{k: c[k] for k in ("category", "confidence", "suggested_folder", "reason")}})
    return merged
