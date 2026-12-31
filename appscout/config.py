from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parent.parent

# Only these storefronts are supported: US, Canada and the top-paying European markets.
SUPPORTED_COUNTRIES = ("us", "ca", "gb", "de", "fr", "nl", "ch", "se", "no", "dk")


@dataclass
class Config:
    provider: str = "apple"
    countries: List[str] = field(default_factory=lambda: ["us"])
    genres: Dict[str, str] = field(default_factory=dict)
    chart_limit: int = 100
    max_ratings: int = 25000  # fallback when a country has no entry below
    max_ratings_by_country: Dict[str, int] = field(default_factory=dict)
    primary_country: str = "us"  # main market: drives the top ideas list
    abroad_ideas: int = 10  # max ideas shown in 'rising in other markets'
    monetization: str = "subscription"
    max_build_weeks: int = 2
    top_ideas: int = 25
    history_days: int = 7
    request_delay_seconds: float = 0.4
    saved_repo: str = ""  # optional private owner/name that stores saved.json (see README)
    github_repo: str = ""  # owner/name; the dashboard reads the `data` branch from here
    dashboard_port: int = 8765
    db_path: str = "data/appscout.db"
    reports_dir: str = "reports"

    def ratings_limit(self, country: str) -> int:
        return int(self.max_ratings_by_country.get(country, self.max_ratings))

    @property
    def db_file(self) -> Path:
        return ROOT / self.db_path

    @property
    def saved_file(self) -> Path:
        return self.db_file.parent / "saved.json"  # next to the database; data/ is git-ignored

    @property
    def reports_path(self) -> Path:
        return ROOT / self.reports_dir


def load_config(path: Path = None) -> Config:
    path = path or ROOT / "config.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    known = {k: v for k, v in data.items() if k in Config.__dataclass_fields__}
    cfg = Config(**known)
    cfg.countries = [c.lower() for c in cfg.countries]
    cfg.primary_country = cfg.primary_country.lower()
    if cfg.primary_country not in cfg.countries:
        raise SystemExit('primary_country %r must be listed in countries' % cfg.primary_country)
    bad = [c for c in cfg.countries if c not in SUPPORTED_COUNTRIES]
    if bad:
        raise SystemExit("Unsupported countries in config.json: %s. Supported: %s"
                         % (", ".join(bad), ", ".join(SUPPORTED_COUNTRIES)))
    return cfg
