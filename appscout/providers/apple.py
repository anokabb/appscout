"""Free provider: Apple's public iTunes RSS charts and Lookup API (no key needed)."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import List, Optional

from .base import FREE, GROSSING, PAID, AppInfo, ChartEntry, Provider

FEEDS = {GROSSING: "topgrossingapplications", FREE: "topfreeapplications", PAID: "toppaidapplications"}
USER_AGENT = "appscout/0.1"
MAX_SCREENSHOTS = 6


class AppleProvider(Provider):
    name = "apple"

    def __init__(self, delay: float = 0.4):
        self.delay = delay

    def _get_json(self, url: str, retries: int = 3) -> dict:
        last = None
        for attempt in range(retries):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    body = resp.read().decode("utf-8")
                time.sleep(self.delay)
                return json.loads(body)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last = exc
                time.sleep(1.5 * (attempt + 1))
        raise RuntimeError("request failed: %s (%s)" % (url, last))

    def fetch_chart(self, country: str, chart: str, genre_id: Optional[str], limit: int) -> List[ChartEntry]:
        genre = "/genre=%s" % genre_id if genre_id else ""
        url = "https://itunes.apple.com/%s/rss/%s/limit=%d%s/json" % (country, FEEDS[chart], limit, genre)
        data = self._get_json(url)
        entries = data.get("feed", {}).get("entry", [])
        if isinstance(entries, dict):  # a single result comes back as an object
            entries = [entries]
        out = []
        for i, e in enumerate(entries, start=1):
            out.append(ChartEntry(rank=i, app_id=int(e["id"]["attributes"]["im:id"]), name=e["im:name"]["label"]))
        return out

    def fetch_apps(self, app_ids: List[int], country: str) -> List[AppInfo]:
        out = []
        for i in range(0, len(app_ids), 150):
            batch = app_ids[i:i + 150]
            url = "https://itunes.apple.com/lookup?id=%s&country=%s&entity=software" % (
                ",".join(str(a) for a in batch), country)
            for r in self._get_json(url).get("results", []):
                if r.get("kind") != "software" and r.get("wrapperType") != "software":
                    continue
                out.append(AppInfo(
                    app_id=int(r["trackId"]),
                    name=r.get("trackName", ""),
                    seller=r.get("sellerName", ""),
                    genre=r.get("primaryGenreName", ""),
                    price=float(r.get("price") or 0.0),
                    rating=r.get("averageUserRating"),
                    rating_count=int(r.get("userRatingCount") or 0),
                    release_date=r.get("releaseDate", ""),
                    updated_date=r.get("currentVersionReleaseDate", ""),
                    size_mb=round(int(r.get("fileSizeBytes") or 0) / 1e6, 1),
                    description=r.get("description", ""),
                    url=r.get("trackViewUrl", ""),
                    icon_url=r.get("artworkUrl512") or r.get("artworkUrl100") or "",
                    screenshots=list((r.get("screenshotUrls") or r.get("ipadScreenshotUrls") or [])[:MAX_SCREENSHOTS]),
                ))
        return out
