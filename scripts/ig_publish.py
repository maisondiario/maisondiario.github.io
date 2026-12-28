"""Publish approved Instagram posts from _instagram/*.yml.

A post file looks like:

    publish_at: 2027-01-05 18:00      # Europe/London (default slot 18:00)
    status: approved                  # draft | approved | posted
    post: ca-sagredo                  # journal slug (optional)
    images:                           # 1 to 10 JPEGs under the site, 4:5 to 1.91:1
      - /assets/ig/ca-sagredo-1.jpg
    caption: |
      ...

A carousel can mix photos with MP4 clips (H.264 and AAC, cropped to 4:5).
For a reel, use these two fields instead of images:

    video: /assets/ig/ca-sagredo.mp4         # MP4, H.264 and AAC, 9:16
    cover: /assets/ig/ca-sagredo-cover.jpg   # optional JPEG, 9:16

Only files with status "approved" whose publish_at has passed are posted.
After posting, the file is updated to status "posted" with the media id.
"""
import glob
import os
import re
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
import yaml

SITE = os.environ.get("SITE_URL", "https://maisondiario.com").rstrip("/")
TOKEN = os.environ.get("IG_ACCESS_TOKEN", "").strip()
# Instagram-login tokens start with "IG"; Facebook/system-user tokens use the Graph API host.
GRAPH = "https://graph.instagram.com" if TOKEN.startswith("IG") else "https://graph.facebook.com/v23.0"
USER = os.environ.get("IG_USER_ID", "").strip()
LONDON = ZoneInfo("Europe/London")
DRY = os.environ.get("DRY_RUN") == "1"
# GitHub often starts scheduled runs late, so a run up to 35 minutes early waits for the slot.
EARLY_WINDOW = 35 * 60


def api(method, path, **params):
    params["access_token"] = TOKEN
    r = requests.request(method, f"{GRAPH}/{path}", params=params, timeout=60)
    if r.status_code >= 400:
        raise RuntimeError(f"{method} {path} failed: {r.status_code} {r.text[:500]}")
    return r.json()


def wait_ready(container_id, tries=30):
    for _ in range(tries):
        status = api("GET", container_id, fields="status_code").get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"container {container_id} status {status}")
        time.sleep(5)
    raise RuntimeError(f"container {container_id} not ready in time")


def publish(images, caption):
    urls = [SITE + i if i.startswith("/") else i for i in images]
    if len(urls) == 1:
        container = api("POST", f"{USER}/media", image_url=urls[0], caption=caption)["id"]
    else:
        children = []
        for u in urls[:10]:
            is_video = u.lower().endswith(".mp4")
            media = {"media_type": "VIDEO", "video_url": u} if is_video else {"image_url": u}
            cid = api("POST", f"{USER}/media", is_carousel_item="true", **media)["id"]
            wait_ready(cid, tries=120 if is_video else 30)
            children.append(cid)
        container = api("POST", f"{USER}/media", media_type="CAROUSEL",
                        children=",".join(children), caption=caption)["id"]
    wait_ready(container)
    return api("POST", f"{USER}/media_publish", creation_id=container)["id"]


def publish_reel(video, cover, caption):
    full = lambda p: SITE + p if p.startswith("/") else p
    params = {"media_type": "REELS", "video_url": full(video), "caption": caption, "share_to_feed": "true"}
    if cover:
        params["cover_url"] = full(cover)
    container = api("POST", f"{USER}/media", **params)["id"]
    wait_ready(container, tries=120)  # video takes longer to process: allow 10 minutes
    return api("POST", f"{USER}/media_publish", creation_id=container)["id"]


def mark_posted(path, media_id):
    text = open(path, encoding="utf-8").read()
    stamp = datetime.now(LONDON).strftime("%Y-%m-%d %H:%M")
    text = re.sub(r"^status:.*$", "status: posted", text, count=1, flags=re.M)
    text = f"posted_id: \"{media_id}\"\nposted_at: {stamp}\n" + text
    open(path, "w", encoding="utf-8").write(text)


def check_account():
    """Record whether the token reaches the account, in a file Claude can read.

    Only rewritten when the result changes, so it does not create a commit every run.
    """
    try:
        name = api("GET", USER, fields="username").get("username", "?")
        status = f"connected: @{name}\n"
    except Exception as e:
        status = "error: " + str(e).replace(TOKEN, "***")[:400] + "\n"
    path = "_instagram/account-status.txt"
    old = open(path).read() if os.path.exists(path) else ""
    if old != status:
        open(path, "w").write(status)
    print(status.strip())
    return status.startswith("connected")


def publish_article(slug):
    """Make the matching journal article live (published: false -> true)."""
    for path in glob.glob(f"_posts/*-{slug}.md"):
        text = open(path, encoding="utf-8").read()
        new = re.sub(r"^published: false$", "published: true", text, count=1, flags=re.M)
        if new != text:
            open(path, "w", encoding="utf-8").write(new)
            print(f"{path}: article published")


def main():
    if not DRY and not (TOKEN and USER):
        print("IG_ACCESS_TOKEN or IG_USER_ID is not set; nothing to do.")
        return 0
    if not DRY and not check_account():
        return 1
    now = datetime.now(LONDON)
    failures = 0
    for path in sorted(glob.glob("_instagram/*.yml")):
        data = yaml.safe_load(open(path, encoding="utf-8")) or {}
        if data.get("status") != "approved":
            continue
        when = datetime.strptime(str(data["publish_at"]), "%Y-%m-%d %H:%M").replace(tzinfo=LONDON)
        wait = (when - datetime.now(LONDON)).total_seconds()
        if wait > EARLY_WINDOW:
            continue
        if wait > 0 and not DRY:  # due soon: wait so it goes out on the minute
            print(f"{path}: waiting {int(wait)}s until {when:%H:%M}")
            time.sleep(wait)
        images = data.get("images") or []
        caption = (data.get("caption") or "").strip()
        video = data.get("video")
        if not images and not video:
            print(f"{path}: no images or video, skipped")
            continue
        if DRY:
            print(f"{path}: would post " + ("a reel" if video else f"{len(images)} image(s)"))
            continue
        try:
            media_id = publish_reel(video, data.get("cover"), caption) if video else publish(images, caption)
            mark_posted(path, media_id)
            if data.get("post"):
                publish_article(data["post"])
            print(f"{path}: posted {media_id}")
        except Exception as e:  # keep going with the other posts
            failures += 1
            print(f"{path}: FAILED {e}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
