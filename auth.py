"""Microsoft Graph authentication via OAuth device-code flow.

Personal Hotmail/Outlook accounts can't use basic-auth IMAP anymore, so we use
the modern path: you log in once in a browser, the token is cached to disk, and
subsequent runs are silent until the refresh token expires.
"""
import os
import sys
import atexit

import msal

# "consumers" = personal Microsoft accounts (Hotmail/Outlook.com/Live).
AUTHORITY = "https://login.microsoftonline.com/consumers"

# Mail.ReadWrite lets the optional phase-2 "move" step run without a second
# login. The screener itself only ever reads — moving is opt-in (see screen.py).
SCOPES = ["Mail.ReadWrite"]

_CACHE_PATH = os.path.join(os.path.dirname(__file__), "token_cache.bin")


def _load_cache() -> msal.SerializableTokenCache:
    cache = msal.SerializableTokenCache()
    if os.path.exists(_CACHE_PATH):
        cache.deserialize(open(_CACHE_PATH, "r").read())
    atexit.register(
        lambda: open(_CACHE_PATH, "w").write(cache.serialize()) if cache.has_state_changed else None
    )
    return cache


def get_access_token() -> str:
    client_id = os.environ.get("GRAPH_CLIENT_ID")
    if not client_id:
        sys.exit("GRAPH_CLIENT_ID is not set. Copy .env.example to .env and fill it in (see README step 1).")

    cache = _load_cache()
    app = msal.PublicClientApplication(client_id, authority=AUTHORITY, token_cache=cache)

    # Try silent first (uses the cached refresh token).
    accounts = app.get_accounts()
    if accounts:
        result = app.acquire_token_silent(SCOPES, account=accounts[0])
        if result and "access_token" in result:
            return result["access_token"]

    # Fall back to interactive device-code login.
    flow = app.initiate_device_flow(scopes=SCOPES)
    if "user_code" not in flow:
        sys.exit(f"Failed to start device flow: {flow.get('error_description', flow)}")

    print("\n" + "=" * 60)
    print("  Sign in to Microsoft to authorise mail access:")
    print(f"  1. Open: {flow['verification_uri']}")
    print(f"  2. Enter code: {flow['user_code']}")
    print("=" * 60 + "\n")

    result = app.acquire_token_by_device_flow(flow)  # blocks until you finish
    if "access_token" not in result:
        sys.exit(f"Login failed: {result.get('error_description', result)}")
    return result["access_token"]
