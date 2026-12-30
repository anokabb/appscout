from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Dict, Iterable, List

from .providers.base import AppInfo, ChartEntry, Estimate

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    snap_date TEXT NOT NULL, country TEXT NOT NULL, chart TEXT NOT NULL,
    genre_id TEXT NOT NULL, rank INTEGER NOT NULL, app_id INTEGER NOT NULL,
    PRIMARY KEY (snap_date, country, chart, genre_id, app_id)
);
CREATE TABLE IF NOT EXISTS apps (
    app_id INTEGER NOT NULL, country TEXT NOT NULL, name TEXT, seller TEXT, genre TEXT,
    price REAL, rating REAL, rating_count INTEGER, release_date TEXT, updated_date TEXT,
    size_mb REAL, description TEXT, url TEXT, fetched_at TEXT,
    PRIMARY KEY (app_id, country)
);
CREATE TABLE IF NOT EXISTS estimates (
    snap_date TEXT NOT NULL, country TEXT NOT NULL, app_id INTEGER NOT NULL,
    downloads INTEGER, revenue REAL, PRIMARY KEY (snap_date, country, app_id)
);
CREATE INDEX IF NOT EXISTS idx_snap_app ON snapshots (app_id, country, chart, genre_id, snap_date);
"""


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """Add columns introduced after the first release (older databases keep working)."""
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(apps)")}
        for name in ("icon_url", "screenshots"):
            if name not in cols:
                self.conn.execute("ALTER TABLE apps ADD COLUMN %s TEXT DEFAULT ''" % name)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def save_chart(self, snap_date: str, country: str, chart: str, genre_id: str, entries: Iterable[ChartEntry]) -> None:
        self.conn.executemany(
            "INSERT OR REPLACE INTO snapshots VALUES (?,?,?,?,?,?)",
            [(snap_date, country, chart, genre_id, e.rank, e.app_id) for e in entries])
        self.conn.commit()

    def save_apps(self, country: str, apps: Iterable[AppInfo], fetched_at: str) -> None:
        self.conn.executemany(
            "INSERT OR REPLACE INTO apps (app_id, country, name, seller, genre, price, rating, rating_count, "
            "release_date, updated_date, size_mb, description, url, fetched_at, icon_url, screenshots) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(a.app_id, country, a.name, a.seller, a.genre, a.price, a.rating, a.rating_count,
              a.release_date, a.updated_date, a.size_mb, (a.description or "")[:600], a.url, fetched_at,
              a.icon_url, json.dumps(a.screenshots)) for a in apps])
        self.conn.commit()

    def save_estimates(self, snap_date: str, country: str, est: Dict[int, Estimate]) -> None:
        self.conn.executemany(
            "INSERT OR REPLACE INTO estimates VALUES (?,?,?,?,?)",
            [(snap_date, country, k, v.downloads, v.revenue) for k, v in est.items()])
        self.conn.commit()

    def latest_date(self) -> str:
        row = self.conn.execute("SELECT MAX(snap_date) AS d FROM snapshots").fetchone()
        return row["d"] if row and row["d"] else ""

    def date_on_or_before(self, date: str) -> str:
        row = self.conn.execute("SELECT MAX(snap_date) AS d FROM snapshots WHERE snap_date <= ?", (date,)).fetchone()
        return row["d"] if row and row["d"] else ""

    def chart_ranks(self, snap_date: str, country: str, chart: str, genre_id: str) -> Dict[int, int]:
        rows = self.conn.execute(
            "SELECT app_id, rank FROM snapshots WHERE snap_date=? AND country=? AND chart=? AND genre_id=?",
            (snap_date, country, chart, genre_id)).fetchall()
        return {r["app_id"]: r["rank"] for r in rows}

    def chart_app_ids(self, snap_date: str, country: str, chart: str) -> Dict[int, int]:
        """app_id -> best rank across all genre charts of one country/chart."""
        rows = self.conn.execute(
            "SELECT app_id, MIN(rank) AS rank FROM snapshots WHERE snap_date=? AND country=? AND chart=? GROUP BY app_id",
            (snap_date, country, chart)).fetchall()
        return {r["app_id"]: r["rank"] for r in rows}

    def apps_by_id(self, country: str, app_ids: List[int]) -> Dict[int, sqlite3.Row]:
        out = {}
        for i in range(0, len(app_ids), 500):
            chunk = app_ids[i:i + 500]
            q = "SELECT * FROM apps WHERE country=? AND app_id IN (%s)" % ",".join("?" * len(chunk))
            for r in self.conn.execute(q, [country] + chunk):
                out[r["app_id"]] = r
        return out

    def estimates_for(self, snap_date: str, country: str) -> Dict[int, sqlite3.Row]:
        rows = self.conn.execute("SELECT * FROM estimates WHERE snap_date=? AND country=?", (snap_date, country))
        return {r["app_id"]: r for r in rows}

    def known_apps(self) -> List[sqlite3.Row]:
        return self.conn.execute("SELECT DISTINCT country, app_id FROM apps ORDER BY country").fetchall()

    def snapshot_dates(self) -> List[str]:
        return [r["snap_date"] for r in self.conn.execute("SELECT DISTINCT snap_date FROM snapshots ORDER BY 1")]
