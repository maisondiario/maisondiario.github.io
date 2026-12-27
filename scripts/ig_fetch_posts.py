"""Fetch specific Instagram posts, given their links, for Claude to work from.

For each link: find the account that posted it (Instagram's oEmbed endpoint, or
the public page as a fallback), then find the post in that account's media via
Business Discovery and save its images, caption and details to
_ig_source/posts/<shortcode>/. Results go in _ig_source/posts/<shortcode>/status.txt.

Usage: python scripts/ig_fetch_posts.py "<link> <link> ..."
"""
import json
import os
import re
import sys

import requests

TOKEN = os.environ.get("IG_ACCESS_TOKEN", "").strip()
USER = os.environ.get("IG_USER_ID", "").strip()
GRAPH = "https://graph.facebook.com/v23.0"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 Safari/605.1.15"}


def shortcode(link):
    m = re.search(r"instagram\.com/(?:[^/]+/)?(?:p|reel)/([A-Za-z0-9_-]+)", link)
    return m.group(1) if m else None


def find_username(code, notes):
    url = f"https://www.instagram.com/p/{code}/"
    try:
        r = requests.get(f"{GRAPH}/instagram_oembed", params={"url": url, "access_token": TOKEN}, timeout=30)
        if r.ok and r.json().get("author_name"):
            return r.json()["author_name"]
        notes.append("oembed: " + r.text.replace(TOKEN, "***")[:200])
    except Exception as e:
        notes.append(f"oembed: {e}")
    try:
        html = requests.get(url, headers=UA, timeout=30).text
        for pat in [r'"username":"([A-Za-z0-9_.]+)"', r'@([A-Za-z0-9_.]+) on Instagram',
                    r'content="[^"]*?- ([A-Za-z0-9_.]+) on [A-Z]', r'instagram\.com/([A-Za-z0-9_.]+)/p/' + code]:
            m = re.search(pat, html)
            if m:
                return m.group(1)
        notes.append("page: username not found")
    except Exception as e:
        notes.append(f"page: {e}")
    return None


def find_post(username, code):
    fields = ("business_discovery.username({u}){{username,name,biography,website,"
              "media.limit(50){after}{{id,media_type,media_url,permalink,timestamp,caption,"
              "children{{media_type,media_url}}}}}}")
    after, pages = "", 0
    while pages < 8:
        f = fields.format(u=username, after=f".after({after})" if after else "")
        r = requests.get(f"{GRAPH}/{USER}", params={"fields": f, "access_token": TOKEN}, timeout=60)
        if not r.ok:
            raise RuntimeError(r.text.replace(TOKEN, "***")[:400])
        bd = r.json()["business_discovery"]
        media = bd.get("media", {})
        for m in media.get("data", []):
            if f"/{code}/" in (m.get("permalink") or ""):
                return bd, m
        after = media.get("paging", {}).get("cursors", {}).get("after")
        if not after:
            break
        pages += 1
    return bd, None


def fetch(link):
    code = shortcode(link)
    if not code:
        print("not a post link:", link)
        return False
    out = os.path.join("_ig_source", "posts", code)
    os.makedirs(out, exist_ok=True)
    notes = []
    username = find_username(code, notes)
    if not username:
        open(os.path.join(out, "status.txt"), "w").write("error: account not found | " + " | ".join(notes) + "\n")
        return False
    try:
        bd, m = find_post(username, code)
    except Exception as e:
        open(os.path.join(out, "status.txt"), "w").write(f"error: @{username}: {e}\n")
        return False
    if not m:
        open(os.path.join(out, "status.txt"), "w").write(f"error: post not in @{username}'s last 400\n")
        return False
    items = m.get("children", {}).get("data") if m["media_type"] == "CAROUSEL_ALBUM" else [m]
    files = []
    for k, c in enumerate(items or [], 1):
        if c.get("media_type") == "IMAGE" and c.get("media_url"):
            img = requests.get(c["media_url"], timeout=60)
            if img.ok:
                name = f"{k}.jpg"
                open(os.path.join(out, name), "wb").write(img.content)
                files.append(name)
    meta = {"username": username, "name": bd.get("name"), "biography": bd.get("biography"),
            "website": bd.get("website"), "permalink": m.get("permalink"), "timestamp": m.get("timestamp"),
            "media_type": m.get("media_type"), "caption": m.get("caption"), "files": files}
    json.dump(meta, open(os.path.join(out, "meta.json"), "w"), indent=1, ensure_ascii=False)
    open(os.path.join(out, "status.txt"), "w").write(f"ok: {len(files)} images from @{username}\n")
    print(code, "ok", username, len(files))
    return True


if __name__ == "__main__":
    if not (TOKEN and USER):
        sys.exit("IG_ACCESS_TOKEN or IG_USER_ID is not set")
    links = " ".join(sys.argv[1:]).split()
    results = [fetch(l) for l in links]
    sys.exit(0 if any(results) else 1)
