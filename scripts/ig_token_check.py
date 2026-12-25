"""Renew the Instagram access token's 60-day life and warn if it changed.

Instagram long-lived tokens can be refreshed once they are at least a day old.
If the refresh returns a different token, the GitHub secret must be updated,
so this exits non-zero and the workflow opens an issue (GitHub emails the owner).
"""
import os
import sys

import requests

token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
if not token:
    print("IG_ACCESS_TOKEN is not set; nothing to do.")
    sys.exit(0)
if not token.startswith("IG"):
    print("System-user token: it does not expire, so there is nothing to renew.")
    sys.exit(0)
r = requests.get("https://graph.instagram.com/refresh_access_token",
                 params={"grant_type": "ig_refresh_token", "access_token": token}, timeout=60)
if r.status_code >= 400:
    print(f"Refresh failed: {r.status_code} {r.text[:300]}")
    sys.exit(1)
data = r.json()
days = int(data.get("expires_in", 0)) // 86400
print(f"Token refreshed; valid for about {days} days.")
if data.get("access_token") and data["access_token"] != token:
    print("Instagram returned a new token string: update the IG_ACCESS_TOKEN secret.")
    sys.exit(2)
