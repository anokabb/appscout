"""Apps the user saved from the dashboard, kept in data/saved.json (separate from the scouting database)."""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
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


_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class GitHubSavedStore:
    """Same interface as SavedStore, but the list lives in saved.json of a private GitHub repo (via the `gh` CLI).

    A local copy is kept in `cache_path` so the dashboard still shows your list when GitHub is unreachable.
    """

    def __init__(self, repo: str, cache_path: Path):
        if not _REPO_RE.match(repo or ""):
            raise ValueError("saved_repo must look like owner/name")
        self.repo, self.cache = repo, SavedStore(cache_path)

    def _gh(self, args):
        try:
            res = subprocess.run(["gh", "api"] + args, capture_output=True, timeout=60)
        except (FileNotFoundError, subprocess.TimeoutExpired) as e:
            raise RuntimeError("GitHub unavailable: %s" % type(e).__name__)
        return res.returncode, res.stdout.decode("utf-8", "replace"), res.stderr.decode("utf-8", "replace")

    def _fetch(self):
        """Return (items, sha). Missing file -> ([], None)."""
        code, out, err = self._gh(["repos/%s/contents/saved.json" % self.repo])
        if code != 0:
            if "404" in err or "Not Found" in err:
                return [], None
            raise RuntimeError("GitHub read failed: %s" % err.strip()[:200])
        meta = json.loads(out)
        data = json.loads(base64.b64decode(meta["content"]).decode("utf-8") or "[]")
        return (data if isinstance(data, list) else []), meta["sha"]

    def _push(self, items, sha) -> bool:
        args = ["-X", "PUT", "repos/%s/contents/saved.json" % self.repo, "-f", "message=update saved apps",
                "-f", "content=" + base64.b64encode(json.dumps(items, indent=1).encode("utf-8")).decode("ascii")]
        if sha:
            args += ["-f", "sha=" + sha]
        code, _, err = self._gh(args)
        if code != 0:
            if "409" in err or "does not match" in err:
                return False  # someone else (another device) wrote first
            raise RuntimeError("GitHub write failed: %s" % err.strip()[:200])
        return True

    def load(self):
        try:
            items, _ = self._fetch()
        except RuntimeError:
            return self.cache.load()  # offline: show the last copy
        if not items:  # first use: carry over anything saved locally before the move
            items = self.cache.load()
            if items:
                self._push(items, None) if self._fetch()[1] is None else None
        self.cache._write(items)
        return items

    def _modify(self, fn):
        for _ in range(3):
            items, sha = self._fetch()
            new = fn(items)
            if self._push(new, sha):
                self.cache._write(new)
                return
        raise RuntimeError("Could not save: the list kept changing on GitHub, try again.")

    def upsert(self, entry):
        def fn(items):
            rest = [i for i in items if i.get("app_id") != entry["app_id"]]
            if len(rest) >= MAX_SAVED:
                raise ValueError("saved list is full (%d apps)" % MAX_SAVED)
            return [entry] + rest
        self._modify(fn)

    def remove(self, app_id):
        self._modify(lambda items: [i for i in items if i.get("app_id") != app_id])


def get_store(cfg) -> "SavedStore":
    if getattr(cfg, "saved_repo", ""):
        return GitHubSavedStore(cfg.saved_repo, cfg.saved_file)
    return SavedStore(cfg.saved_file)
