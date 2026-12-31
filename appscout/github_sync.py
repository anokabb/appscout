"""Download the published database from the repo's `data` branch using the GitHub CLI (`gh`)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Optional

from .config import ROOT

CACHE_DB = ROOT / "data" / "github_cache.db"
CACHE_META = ROOT / "data" / "github_cache.json"
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def _gh(args, binary: bool = False):
    try:
        res = subprocess.run(["gh"] + args, capture_output=True, timeout=180)
    except FileNotFoundError:
        raise RuntimeError("GitHub CLI (`gh`) not found. Install it and run `gh auth login`.")
    except subprocess.TimeoutExpired:
        raise RuntimeError("GitHub request timed out.")
    if res.returncode != 0:
        raise RuntimeError("gh failed: %s" % res.stderr.decode("utf-8", "replace").strip()[:300])
    return res.stdout if binary else res.stdout.decode("utf-8")


def refresh(repo: str) -> dict:
    if not _REPO_RE.match(repo or ""):
        raise RuntimeError("github_repo in config.json must look like owner/name.")
    data = _gh(["api", "repos/%s/contents/data/appscout.db?ref=data" % repo,
                "-H", "Accept: application/vnd.github.raw"], binary=True)
    if not data.startswith(b"SQLite format 3"):
        raise RuntimeError("Downloaded file is not a SQLite database.")
    commit = json.loads(_gh(["api", "repos/%s/commits/data" % repo]))
    CACHE_DB.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_DB.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(str(tmp), str(CACHE_DB))
    meta = {"repo": repo, "published_at": commit.get("commit", {}).get("committer", {}).get("date", ""),
            "downloaded_at": int(time.time()), "bytes": len(data)}
    CACHE_META.write_text(json.dumps(meta))
    return meta


def dispatch(repo: str, workflow: str = "daily.yml") -> None:
    """Start a manual run of the daily workflow (needs `gh` logged in with workflow permission)."""
    if not _REPO_RE.match(repo or ""):
        raise RuntimeError("github_repo in config.json must look like owner/name.")
    _gh(["workflow", "run", workflow, "-R", repo])


def cached_meta() -> Optional[dict]:
    if CACHE_DB.exists() and CACHE_META.exists():
        try:
            return json.loads(CACHE_META.read_text())
        except ValueError:
            return None
    return None
