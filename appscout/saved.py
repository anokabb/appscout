"""Apps the user saved from the dashboard, kept in data/saved.json (separate from the scouting database)."""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

STATUSES = ["idea", "researching", "building", "shipped", "dropped"]
MAX_NOTES = 4000
MAX_SAVED = 500
_STR = ("name", "seller", "genre", "genre_id", "country", "url", "icon_url", "description")
_NUM = ("app_id", "gross_rank", "free_rank", "rank_change", "rating", "rating_count", "price",
        "updated_days", "released_days", "size_mb", "score", "est_revenue", "est_downloads")


def _num(v: Any):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return v


def clean_entry(raw: Dict[str, Any], safe_image, now: float = None) -> Dict[str, Any]:
    """Whitelist and size-limit everything a client sends before it is stored or served back."""
    idea = raw.get("idea") if isinstance(raw.get("idea"), dict) else {}
    out: Dict[str, Any] = {}
    for k in _STR:
        v = idea.get(k)
        out[k] = v[:600] if isinstance(v, str) else ""
    for k in _NUM:
        out[k] = _num(idea.get(k))
    if out["app_id"] is None:
        raise ValueError("app_id is required")
    out["app_id"] = int(out["app_id"])
    if not out["url"].startswith("https://apps.apple.com/"):
        out["url"] = ""
    out["icon_url"] = safe_image(out["icon_url"])
    shots = idea.get("screenshots") if isinstance(idea.get("screenshots"), list) else []
    out["screenshots"] = [u for u in (safe_image(x) for x in shots[:6] if isinstance(x, str)) if u]
    for k in ("reasons", "flags"):
        vals = idea.get(k) if isinstance(idea.get(k), list) else []
        out[k] = [v[:200] for v in vals[:10] if isinstance(v, str)]
    status = raw.get("status", "idea")
    out["status"] = status if status in STATUSES else "idea"
    notes = raw.get("notes", "")
    out["notes"] = notes[:MAX_NOTES] if isinstance(notes, str) else ""
    out["saved_at"] = raw.get("saved_at") if isinstance(raw.get("saved_at"), str) and len(raw["saved_at"]) <= 40 else \
        time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now or time.time()))
    return out


class SavedStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> List[Dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _write(self, items: List[Dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(items, f, indent=1)
        os.replace(tmp, self.path)  # atomic: a crash never leaves half a file

    def upsert(self, entry: Dict[str, Any]) -> None:
        items = [i for i in self.load() if i.get("app_id") != entry["app_id"]]
        if len(items) >= MAX_SAVED:
            raise ValueError("saved list is full (%d apps)" % MAX_SAVED)
        items.insert(0, entry)
        self._write(items)

    def remove(self, app_id: int) -> None:
        self._write([i for i in self.load() if i.get("app_id") != app_id])
