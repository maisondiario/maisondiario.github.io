"""Read (never change) the account's and recent posts' numbers. Output is encrypted because this repo is public."""
import json, os, requests
T = os.environ["IG_ACCESS_TOKEN"]; U = os.environ["IG_USER_ID"]
G = "https://graph.instagram.com" if T.startswith("IG") else "https://graph.facebook.com/v23.0"

def get(path, **p):
    r = requests.get(f"{G}/{path}", params={**p, "access_token": T}, timeout=60)
    return r.json() if r.ok else {"error": r.text.replace(T, "***")[:300]}

out = {"account": get(U, fields="username,name,biography,website,followers_count,follows_count,media_count"), "media": [], "days": {}}
for m in ("reach", "views", "profile_views", "accounts_engaged", "total_interactions", "website_clicks"):
    out["days"][m] = get(f"{U}/insights", metric=m, period="day", metric_type="total_value")
out["reach_by_follow"] = get(f"{U}/insights", metric="reach", period="day", metric_type="total_value", breakdown="follow_type")
for b in ("country", "age,gender"):
    out["followers_" + b] = get(f"{U}/insights", metric="follower_demographics", period="lifetime", metric_type="total_value", breakdown=b)
for m in get(f"{U}/media", fields="id,timestamp,media_type,media_product_type,permalink,like_count,comments_count,caption", limit=20).get("data", []):
    m["caption"] = (m.get("caption") or "")[:70]
    m["ins"] = {}
    for k in ("reach", "views", "saved", "shares", "follows", "profile_visits", "ig_reels_avg_watch_time"):
        r = get(f"{m['id']}/insights", metric=k)
        try: m["ins"][k] = r["data"][0]["values"][0]["value"]
        except Exception: pass
    out["media"].append(m)
json.dump(out, open("/tmp/insights.json", "w"))
