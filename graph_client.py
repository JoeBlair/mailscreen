"""Thin Microsoft Graph client: fetch messages and (optionally) move them."""
import re

import requests

GRAPH = "https://graph.microsoft.com/v1.0"

# Well-known folder names in Graph.
FOLDERS = {"inbox": "inbox", "junk": "junkemail"}


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _extract_unsub(headers: list[dict] | None) -> tuple[str, str, bool]:
    """Pull unsubscribe info from a message's internet headers.

    Returns (https_url, mailto, is_one_click). The List-Unsubscribe header
    holds one or both of an https link and a mailto; List-Unsubscribe-Post
    with 'One-Click' means we can unsubscribe with a single POST (RFC 8058).
    """
    hmap: dict[str, str] = {}
    for h in headers or []:
        hmap.setdefault((h.get("name") or "").lower(), h.get("value") or "")
    url = mailto = ""
    for target in re.findall(r"<([^>]+)>", hmap.get("list-unsubscribe", "")):
        if target.lower().startswith("http") and not url:
            url = target
        elif target.lower().startswith("mailto:") and not mailto:
            mailto = target
    one_click = "one-click" in hmap.get("list-unsubscribe-post", "").lower() and bool(url)
    return url, mailto, one_click


def fetch_folder(token: str, folder: str, limit: int | None = None) -> list[dict]:
    """Return messages from a well-known folder (folder = 'inbox' or 'junk')."""
    well_known = FOLDERS[folder]
    url = (
        f"{GRAPH}/me/mailFolders/{well_known}/messages"
        "?$select=id,subject,from,bodyPreview,receivedDateTime,isRead,internetMessageHeaders"
        "&$top=50"
    )
    out: list[dict] = []
    while url:
        resp = requests.get(url, headers=_headers(token), timeout=30)
        resp.raise_for_status()
        data = resp.json()
        for m in data.get("value", []):
            sender = (m.get("from") or {}).get("emailAddress") or {}
            unsub_url, unsub_mailto, one_click = _extract_unsub(m.get("internetMessageHeaders"))
            out.append(
                {
                    "id": m["id"],
                    "folder": folder,
                    "subject": m.get("subject") or "(no subject)",
                    "sender_name": sender.get("name", ""),
                    "sender_addr": sender.get("address", ""),
                    "preview": (m.get("bodyPreview") or "")[:400],
                    "received": m.get("receivedDateTime", ""),
                    "is_read": m.get("isRead", False),
                    "unsub_url": unsub_url,
                    "unsub_mailto": unsub_mailto,
                    "unsub_oneclick": one_click,
                }
            )
            if limit and len(out) >= limit:
                return out
        url = data.get("@odata.nextLink")
    return out


def one_click_unsubscribe(url: str) -> bool:
    """POST the RFC 8058 one-click unsubscribe. Returns True on a 2xx."""
    try:
        resp = requests.post(
            url,
            data="List-Unsubscribe=One-Click",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=20,
        )
        return resp.ok
    except requests.RequestException:
        return False


def move_message(token: str, message_id: str, dest_folder: str) -> None:
    """Move a message to a well-known folder ('inbox' or 'junk'). Phase-2 only."""
    well_known = FOLDERS[dest_folder]
    resp = requests.post(
        f"{GRAPH}/me/messages/{message_id}/move",
        headers={**_headers(token), "Content-Type": "application/json"},
        json={"destinationId": well_known},
        timeout=30,
    )
    resp.raise_for_status()
