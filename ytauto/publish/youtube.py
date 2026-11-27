"""YouTube Shorts upload via the Data API v3 (resumable upload).

Credentials:
  * Client ID + secret: saved as a network secret (HTTP Basic) on oauth2.googleapis.com, so the
    cloud proxy injects them. Locally you can set YT_CLIENT_ID / YT_CLIENT_SECRET instead.
  * YT_REFRESH_TOKEN: environment variable (from the OAuth Playground, scopes youtube.upload + youtube.readonly).
"""
from __future__ import annotations

import os
from pathlib import Path

import requests

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"


def access_token() -> str:
    refresh = os.environ.get("YT_REFRESH_TOKEN")
    if not refresh:
        raise RuntimeError("YT_REFRESH_TOKEN is not set (add it in the ytauto environment's variables)")
    cid = os.environ.get("YT_CLIENT_ID", "proxy-injected")
    secret = os.environ.get("YT_CLIENT_SECRET", "proxy-injected")
    r = requests.post(TOKEN_URL, auth=(cid, secret),
                      data={"grant_type": "refresh_token", "refresh_token": refresh}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"YouTube token refresh failed: {r.status_code} {r.text[:300]}")
    return r.json()["access_token"]


def channel(token: str | None = None) -> dict:
    token = token or access_token()
    r = requests.get("https://www.googleapis.com/youtube/v3/channels", params={"part": "snippet", "mine": "true"},
                     headers={"Authorization": f"Bearer {token}"}, timeout=30)
    r.raise_for_status()
    items = r.json().get("items", [])
    return {"id": items[0]["id"], "title": items[0]["snippet"]["title"]} if items else {}


def upload(video: Path, title: str, description: str, tags: list[str], privacy: str = "public",
           category: str = "27") -> dict:
    token = access_token()
    size = Path(video).stat().st_size
    meta = {
        "snippet": {"title": title[:100], "description": description[:5000], "tags": tags[:30],
                    "categoryId": category},  # 27 = Education
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False, "embeddable": True},
    }
    r = requests.post(UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status"}, json=meta,
                      headers={"Authorization": f"Bearer {token}", "X-Upload-Content-Type": "video/mp4",
                               "X-Upload-Content-Length": str(size)}, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"YouTube upload init failed: {r.status_code} {r.text[:500]}")
    with open(video, "rb") as f:
        up = requests.put(r.headers["Location"], data=f, timeout=600,
                          headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"})
    if up.status_code not in (200, 201):
        raise RuntimeError(f"YouTube upload failed: {up.status_code} {up.text[:500]}")
    body = up.json()
    return {"id": body["id"], "url": f"https://youtube.com/shorts/{body['id']}",
            "privacy": body.get("status", {}).get("privacyStatus")}


def recent_videos(limit: int = 50) -> list[dict]:
    """The channel's most recent uploads (newest first) with title, description and tags."""
    token = access_token()
    h = {"Authorization": f"Bearer {token}"}
    ch = requests.get("https://www.googleapis.com/youtube/v3/channels",
                      params={"part": "contentDetails", "mine": "true"}, headers=h, timeout=30).json()
    uploads = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, page = [], None
    while len(ids) < limit:
        r = requests.get("https://www.googleapis.com/youtube/v3/playlistItems", headers=h, timeout=30, params={
            "part": "contentDetails", "playlistId": uploads, "maxResults": 50, **({"pageToken": page} if page else {})}).json()
        ids += [it["contentDetails"]["videoId"] for it in r.get("items", [])]
        page = r.get("nextPageToken")
        if not page or not r.get("items"):
            break
    out = []
    ids = ids[:limit]
    for k in range(0, len(ids), 50):
        r = requests.get("https://www.googleapis.com/youtube/v3/videos", headers=h, timeout=30,
                         params={"part": "snippet", "id": ",".join(ids[k:k + 50])}).json()
        for v in r.get("items", []):
            sn = v["snippet"]
            out.append({"id": v["id"], "title": sn["title"], "description": sn.get("description", ""),
                        "tags": sn.get("tags", []), "published": sn["publishedAt"]})
    out.sort(key=lambda v: v["published"], reverse=True)
    return out


def recent_questions(limit: int = 50) -> list[str]:
    """Questions from the channel's recent uploads (each description lists them as 'Q1. ...')."""
    import re

    qs = []
    for v in recent_videos(limit):
        qs += re.findall(r"^Q\d+\. (.+)$", v["description"], flags=re.M)
    return qs


def recent_items(fmt: str, limit: int = 50) -> list[str]:
    """Answers/items of recent ladder videos of one format (newest first), stored invisibly as tags
    'kio-<fmt>:<item>' so the description doesn't spoil the answers."""
    prefix = f"kio-{fmt}:"
    items = []
    for v in recent_videos(limit):
        items += [t[len(prefix):] for t in v["tags"] if t.startswith(prefix)]
    return items
