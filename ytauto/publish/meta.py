"""Instagram Reels + Facebook Page Reels via the Meta Graph API (resumable uploads, no public URL needed).

Credentials: a never-expiring Page access token, saved as a network secret for graph.facebook.com and
rupload.facebook.com so the cloud proxy injects it. Locally you can set META_PAGE_TOKEN instead.
IDs (not secret) live in config.yaml under meta.page_id / meta.ig_user_id.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import requests


class Meta:
    def __init__(self, cfg: dict):
        m = cfg.get("meta", {})
        self.v = m.get("graph_version", "v23.0")
        self.page_id = m.get("page_id")
        self.ig_id = m.get("ig_user_id")
        self.token = os.environ.get("META_PAGE_TOKEN", "proxy-injected")
        self.graph = f"https://graph.facebook.com/{self.v}"

    def _h(self, scheme="Bearer"):
        return {"Authorization": f"{scheme} {self.token}"}

    def _check(self, r, what):
        if r.status_code >= 400:
            raise RuntimeError(f"{what} failed: {r.status_code} {r.text[:500]}")
        return r.json()

    def whoami(self) -> dict:
        r = requests.get(f"{self.graph}/me", params={"fields": "id,name,instagram_business_account"},
                         headers=self._h(), timeout=30)
        return self._check(r, "whoami")

    def _rupload(self, url: str, video: Path):
        size = Path(video).stat().st_size
        with open(video, "rb") as f:
            r = requests.post(url, data=f, timeout=600,
                              headers={**self._h("OAuth"), "offset": "0", "file_size": str(size)})
        return self._check(r, "rupload")

    # ---------------------------------------------------------------- Instagram Reels
    # Instagram's upload endpoint gives up after ~30 s per request, and uploads from the cloud
    # container are slow, so Instagram gets a compact 720p copy (flat graphics compress very well);
    # if it still times out we retry with a smaller file.
    IG_CRFS = (32, 35, 38)

    def _ig_copy(self, video: Path, crf: int) -> Path:
        import subprocess

        out = Path(video).with_name(Path(video).stem + f".ig{crf}.mp4")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf", "scale=720:1280:flags=lanczos",
                        "-c:v", "libx264", "-preset", "slow", "-tune", "animation", "-crf", str(crf),
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "80k", "-movflags", "+faststart", str(out)],
                       check=True)
        return out

    def instagram_reel(self, video: Path, caption: str) -> dict:
        last_err = None
        for crf in self.IG_CRFS:
            small = self._ig_copy(video, crf)
            r = requests.post(f"{self.graph}/{self.ig_id}/media", headers=self._h(), timeout=60, data={
                "media_type": "REELS", "upload_type": "resumable", "caption": caption[:2200], "share_to_feed": "true"})
            c = self._check(r, "IG container")
            try:
                self._rupload(c["uri"], small)
            except RuntimeError as e:
                last_err = e
                print(f"IG upload at crf {crf} failed ({str(e)[:80]}), retrying smaller")
                continue
            finally:
                small.unlink(missing_ok=True)
            for _ in range(60):  # wait for IG to process (up to ~5 min)
                s = self._check(requests.get(f"{self.graph}/{c['id']}", params={"fields": "status_code,status"},
                                             headers=self._h(), timeout=30), "IG status")
                if s.get("status_code") == "FINISHED":
                    break
                if s.get("status_code") in ("ERROR", "EXPIRED"):
                    raise RuntimeError(f"IG processing failed: {s}")
                time.sleep(5)
            else:
                raise RuntimeError("IG processing timed out")
            p = self._check(requests.post(f"{self.graph}/{self.ig_id}/media_publish", data={"creation_id": c["id"]},
                                          headers=self._h(), timeout=60), "IG publish")
            link = self._check(requests.get(f"{self.graph}/{p['id']}", params={"fields": "permalink"},
                                            headers=self._h(), timeout=30), "IG permalink")
            return {"id": p["id"], "url": link.get("permalink")}
        raise RuntimeError(f"IG upload failed at every size: {last_err}")

    # ---------------------------------------------------------------- Facebook Page Reels
    def facebook_reel(self, video: Path, description: str) -> dict:
        start = self._check(requests.post(f"{self.graph}/{self.page_id}/video_reels", data={"upload_phase": "start"},
                                          headers=self._h(), timeout=60), "FB reel start")
        vid = start["video_id"]
        self._rupload(start["upload_url"], video)
        self._check(requests.post(f"{self.graph}/{self.page_id}/video_reels", headers=self._h(), timeout=60, data={
            "upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED", "description": description[:2200]}),
            "FB reel finish")
        return {"id": vid, "url": f"https://www.facebook.com/reel/{vid}"}
