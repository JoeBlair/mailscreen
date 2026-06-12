"""Mail provider abstraction.

Everything downstream (classifier, report, dashboard, app) works on a normalized
email dict, so adding a new mailbox means implementing ONE class here — nothing
else changes.

The canonical vocabulary is provider-neutral:
  - folders are "inbox" and "junk"
  - fetch() returns dicts with these keys:
      id, folder, subject, sender_name, sender_addr, preview, received, is_read,
      unsub_url, unsub_mailto, unsub_oneclick
A provider maps that vocabulary onto its own concepts (e.g. Gmail uses the
INBOX / SPAM *labels* instead of folders).
"""
from abc import ABC, abstractmethod

import requests


def one_click_unsubscribe(url: str) -> bool:
    """RFC 8058 one-click unsubscribe — provider-agnostic HTTP POST."""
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


class MailProvider(ABC):
    """Implement these three methods to support a new mailbox."""

    name: str = "base"

    @abstractmethod
    def authenticate(self) -> None:
        """Acquire whatever credential the provider needs (cached if possible)."""

    @abstractmethod
    def fetch(self, folder: str, limit: int | None = None) -> list[dict]:
        """Return normalized email dicts from 'inbox' or 'junk'."""

    @abstractmethod
    def move(self, message_id: str, dest: str) -> None:
        """Move a message to 'inbox' or 'junk'."""

    # Shared across providers — unsubscribe is a plain HTTP POST.
    def unsubscribe(self, url: str) -> bool:
        return one_click_unsubscribe(url)


class OutlookProvider(MailProvider):
    """Hotmail / Outlook.com / Live, via Microsoft Graph."""

    name = "outlook"

    def __init__(self) -> None:
        self._token: str | None = None

    def authenticate(self) -> None:
        import auth  # local import keeps provider deps lazy
        self._token = auth.get_access_token()

    def fetch(self, folder: str, limit: int | None = None) -> list[dict]:
        import graph_client
        return graph_client.fetch_folder(self._token, folder, limit)

    def move(self, message_id: str, dest: str) -> None:
        import graph_client
        graph_client.move_message(self._token, message_id, dest)


class GmailProvider(MailProvider):
    """Gmail, via the Gmail API.  --- EXTENSION POINT (not built yet) ---

    To implement, mirror OutlookProvider:
      authenticate(): run Google OAuth (google-auth-oauthlib), cache the token.
      fetch(folder):  list messages where folder 'inbox' -> label INBOX,
                      'junk' -> label SPAM. Read headers (format='metadata',
                      metadataHeaders=['From','Subject','List-Unsubscribe',
                      'List-Unsubscribe-Post']) and reuse the SAME unsub parser
                      shape as graph_client._extract_unsub. Return the normalized
                      dicts documented at the top of this file.
      move(dest):     add/remove labels — moving out of spam means
                      removeLabelIds=['SPAM'], addLabelIds=['INBOX'] (and vice
                      versa). Gmail "moves" are label edits, not folder changes.
    """

    name = "gmail"

    def authenticate(self) -> None:
        raise NotImplementedError(
            "Gmail provider isn't built yet. See the docstring in providers.py "
            "(GmailProvider) for exactly what to implement."
        )

    def fetch(self, folder: str, limit: int | None = None) -> list[dict]:
        raise NotImplementedError

    def move(self, message_id: str, dest: str) -> None:
        raise NotImplementedError


_PROVIDERS = {
    "outlook": OutlookProvider,
    "hotmail": OutlookProvider,  # alias
    "gmail": GmailProvider,
}


def get_provider(name: str) -> MailProvider:
    key = name.lower()
    if key not in _PROVIDERS:
        raise SystemExit(f"Unknown provider '{name}'. Choose from: {', '.join(sorted(_PROVIDERS))}")
    return _PROVIDERS[key]()
