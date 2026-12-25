"""Fetch a public Instagram account's recent photos for Claude to choose from.

Uses Instagram's Business Discovery API (an official endpoint that reads public
business and creator accounts) with Maison Diario's own token. Images land in
_ig_source/<username>/ (not part of the built site) along with index.json,
and the result of each run is written to _ig_source/<username>/status.txt.

Usage: IG_ACCESS_TOKEN=... IG_USER_ID=... python scripts/ig_source.py casagredohotel [other ...]
"""
import json
import os
import sys

import requests

TOKEN = os.environ.get("IG_ACCESS_TOKEN", "").strip()
USER = os.environ.get("IG_USER_ID", "").strip()
GRAPH = "https://graph.facebook.com/v23.0"
LIMIT = int(os.environ.get("SOURCE_LIMIT", "40"))
FIELDS = ("business_discovery.username({u}){{username,name,media.limit(50)"
          "{{id,media_type,media_url,permalink,timestamp,like_count,caption,"
          "children{{id,media_type,media_url}}}}}}")


def fetch(username):
    out = os.path.join("_ig_source", username)
    os.makedirs(out, exist_ok=True)
    r = requests.get(f"{GRAPH}/{USER}", params={"fields": FIELDS.format(u=username),
                                                 "access_token": TOKEN}, timeout=60)
    if r.status_code >= 400:
        msg = r.text.replace(TOKEN, "***")[:600]
        try:  # which permissions the token carries, to see what is missing
            d = requests.get(f"{GRAPH}/debug_token", params={"input_token": TOKEN, "access_token": TOKEN},
                             timeout=60).json().get("data", {})
            msg += f" | token scopes: {', '.join(d.get('scopes', []))} | type: {d.get('type')}"
        except Exception:
            pass
        open(os.path.join(out, "status.txt"), "w").write(f"error: {r.status_code} {msg}\n")
        print(username, "error", r.status_code, msg)
        return False
    media = r.json()["business_discovery"].get("media", {}).get("data", [])
    index, n = [], 0
    for m in media:
        items = m.get("children", {}).get("data") if m["media_type"] == "CAROUSEL_ALBUM" else [m]
        for k, c in enumerate(items or []):
            if c.get("media_type") != "IMAGE" or not c.get("media_url") or n >= LIMIT:
                continue
            name = f"{m['id']}-{k + 1}.jpg"
            img = requests.get(c["media_url"], timeout=60)
            if img.ok:
                open(os.path.join(out, name), "wb").write(img.content)
                n += 1
                index.append({"file": name, "permalink": m.get("permalink"),
                              "timestamp": m.get("timestamp"), "likes": m.get("like_count"),
                              "caption": (m.get("caption") or "")[:300]})
    json.dump(index, open(os.path.join(out, "index.json"), "w"), indent=1, ensure_ascii=False)
    open(os.path.join(out, "status.txt"), "w").write(f"ok: {n} images from @{username}\n")
    print(username, "ok", n)
    return True


if __name__ == "__main__":
    if not (TOKEN and USER):
        sys.exit("IG_ACCESS_TOKEN or IG_USER_ID is not set")
    names = [a.strip().lstrip("@") for arg in sys.argv[1:] for a in arg.replace(",", " ").split() if a.strip()]
    results = [fetch(u) for u in names]
    sys.exit(0 if any(results) else 1)
