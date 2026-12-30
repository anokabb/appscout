"""Turn chart snapshots into ranked build ideas.

Signals (all derived from free data):
  * grossing rank inside a genre chart  -> money is being made
  * few ratings                         -> small / young competitor, easy to beat
  * grossing rank much better than free rank -> high revenue per user (strong paywall)
  * low rating or stale updates         -> beatable product
  * rank momentum vs. history           -> rising apps (only once history exists)
Free apps in the grossing chart earn through in-app purchases, so for a subscription/IAP
model we only keep price == 0 apps.
"""
from __future__ import annotations

import json
import math
import re
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from .config import Config
from .db import Database
from .providers.base import FREE, GROSSING

# Words suggesting the app needs a backend / network effects / heavy tech, so it is
# unlikely to be a 1-2 week build.
COMPLEX_HINTS = re.compile(
    r"\b(social network|chat with friends|multiplayer|live stream|video call|vpn|marketplace|"
    r"matchmaking|dating|ride|delivery|telehealth|doctor|bank account|brokerage|trading)\b", re.I)
AI_HINTS = re.compile(r"\b(ai|gpt|chatbot|generative)\b", re.I)

WEIGHTS = {"gross": 0.40, "low_comp": 0.25, "gap": 0.15, "weak": 0.10, "momentum": 0.10}


@dataclass
class Idea:
    app_id: int
    name: str
    genre_id: str
    genre: str
    country: str
    gross_rank: int
    free_rank: Optional[int]
    rank_change: Optional[int]  # positive = climbed
    rating: Optional[float]
    rating_count: int
    price: float
    updated_days: Optional[int]
    released_days: Optional[int]
    size_mb: float
    seller: str
    url: str
    score: float
    reasons: List[str] = field(default_factory=list)
    flags: List[str] = field(default_factory=list)
    est_revenue: Optional[float] = None
    est_downloads: Optional[int] = None
    icon_url: str = ""
    screenshots: List[str] = field(default_factory=list)
    description: str = ""


def _days_since(iso: str, now: datetime) -> Optional[int]:
    if not iso:
        return None
    try:
        dt = datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return max((now - dt).days, 0)


def score_app(gross_rank: int, free_rank: Optional[int], rating_count: int, rating: Optional[float],
              updated_days: Optional[int], rank_change: Optional[int], limit: int, max_ratings: int):
    """Return (score 0..1, components dict). Momentum is dropped and weights renormalised without history."""
    gross = 1.0 - (gross_rank - 1) / float(limit)
    low_comp = 1.0 - min(math.log10(rating_count + 1) / math.log10(max_ratings + 1), 1.0)
    if free_rank is None:
        gap = 1.0  # earns grossing rank without being a top free download: niche that monetizes well
    else:
        gap = max(0.0, min((free_rank - gross_rank) / float(limit), 1.0))
    weak_rating = 0.0 if rating is None else max(0.0, min((4.3 - rating) / 1.3, 1.0))
    stale = 0.0 if updated_days is None else max(0.0, min((updated_days - 180) / 540.0, 1.0))
    weak = (weak_rating + stale) / 2.0
    comps = {"gross": gross, "low_comp": low_comp, "gap": gap, "weak": weak}
    weights = {k: WEIGHTS[k] for k in comps}
    if rank_change is not None:
        comps["momentum"] = max(0.0, min(rank_change / 50.0, 1.0))
        weights["momentum"] = WEIGHTS["momentum"]
    total_w = sum(weights.values())
    return sum(comps[k] * weights[k] for k in comps) / total_w, comps


def build_ideas(db: Database, cfg: Config, snap_date: str, now: Optional[datetime] = None) -> List[Idea]:
    now = now or datetime.now(timezone.utc)
    past_target = (datetime.strptime(snap_date, "%Y-%m-%d") - timedelta(days=cfg.history_days)).strftime("%Y-%m-%d")
    past_date = db.date_on_or_before(past_target)
    if past_date == snap_date:
        past_date = ""
    ideas: List[Idea] = []
    for country in cfg.countries:
        est = db.estimates_for(snap_date, country)
        limit_r = cfg.ratings_limit(country)
        for genre_id, genre_name in cfg.genres.items():
            gross = db.chart_ranks(snap_date, country, GROSSING, genre_id)
            free = db.chart_ranks(snap_date, country, FREE, genre_id)
            past = db.chart_ranks(past_date, country, GROSSING, genre_id) if past_date else {}
            apps = db.apps_by_id(country, list(gross))
            for app_id, g_rank in gross.items():
                a = apps.get(app_id)
                if a is None:
                    continue
                if cfg.monetization in ("subscription", "iap", "consumable") and (a["price"] or 0) > 0:
                    continue  # paid-upfront apps don't fit an IAP model
                if (a["rating_count"] or 0) > limit_r:
                    continue
                rank_change = None
                if past:
                    rank_change = (past[app_id] - g_rank) if app_id in past else 50  # new entrant counts as a big climb
                updated_days = _days_since(a["updated_date"], now)
                s, comps = score_app(g_rank, free.get(app_id), a["rating_count"] or 0, a["rating"],
                                     updated_days, rank_change, cfg.chart_limit, limit_r)
                text = "%s %s" % (a["name"], (a["description"] or "")[:600])
                flags = []
                if COMPLEX_HINTS.search(text) or (a["size_mb"] or 0) > 250:
                    flags.append("complex: probably not a %d-week build" % cfg.max_build_weeks)
                    s *= 0.6
                if AI_HINTS.search(a["name"] or ""):
                    flags.append("AI app: check API running costs")
                reasons = []
                if comps["gross"] > 0.8:
                    reasons.append("top %d grossing in %s" % (g_rank, genre_name))
                else:
                    reasons.append("#%d grossing in %s" % (g_rank, genre_name))
                if (a["rating_count"] or 0) < 2000:
                    reasons.append("only %d ratings" % (a["rating_count"] or 0))
                if free.get(app_id) is None:
                    reasons.append("not in top-%d free but still grossing" % cfg.chart_limit)
                elif comps["gap"] > 0.3:
                    reasons.append("grossing #%d vs free #%d" % (g_rank, free[app_id]))
                if a["rating"] is not None and a["rating"] < 4.0:
                    reasons.append("weak rating %.1f" % a["rating"])
                if updated_days is not None and updated_days > 365:
                    reasons.append("not updated in %d days" % updated_days)
                if rank_change is not None and rank_change >= 15:
                    reasons.append("climbed %d places" % rank_change if app_id in past else "new in chart")
                e = est.get(app_id)
                try:
                    shots = json.loads(a["screenshots"] or "[]")
                except ValueError:
                    shots = []
                ideas.append(Idea(
                    app_id=app_id, name=a["name"], genre_id=genre_id, genre=genre_name, country=country,
                    gross_rank=g_rank, free_rank=free.get(app_id), rank_change=rank_change if past else None,
                    rating=a["rating"], rating_count=a["rating_count"] or 0, price=a["price"] or 0.0,
                    updated_days=updated_days, released_days=_days_since(a["release_date"], now),
                    size_mb=a["size_mb"] or 0.0, seller=a["seller"] or "", url=a["url"] or "",
                    score=round(s, 4), reasons=reasons, flags=flags,
                    est_revenue=e["revenue"] if e else None, est_downloads=e["downloads"] if e else None,
                    icon_url=a["icon_url"] or "", screenshots=shots, description=a["description"] or ""))
    # an app can appear in several genre charts; keep its best entry
    best: Dict[tuple, Idea] = {}
    for i in ideas:
        k = (i.app_id, i.country)
        if k not in best or i.score > best[k].score:
            best[k] = i
    return sorted(best.values(), key=lambda i: i.score, reverse=True)


def genre_summary(db: Database, cfg: Config, snap_date: str) -> List[dict]:
    rows = []
    for country in cfg.countries:
        for genre_id, genre_name in cfg.genres.items():
            gross = db.chart_ranks(snap_date, country, GROSSING, genre_id)
            apps = db.apps_by_id(country, list(gross))
            counts = [apps[i]["rating_count"] or 0 for i in gross if i in apps and (apps[i]["price"] or 0) == 0]
            if not counts:
                continue
            small = [c for c in counts if c <= cfg.ratings_limit(country)]
            rows.append({
                "country": country, "genre": genre_name, "free_grossing_apps": len(counts),
                "limit": cfg.ratings_limit(country),
                "within_limit": len(small), "share_within_limit": len(small) / float(len(counts)),
                "median_ratings": int(statistics.median(counts)),
                "under_2000": len([c for c in counts if c < 2000]),
            })
    return sorted(rows, key=lambda r: r["share_within_limit"], reverse=True)


def movers(db: Database, cfg: Config, snap_date: str, countries: List[str], limit: int = 10) -> Dict[str, list]:
    """Biggest climbers and new entrants in grossing charts vs. history_days ago."""
    target = (datetime.strptime(snap_date, "%Y-%m-%d") - timedelta(days=cfg.history_days)).strftime("%Y-%m-%d")
    past_date = db.date_on_or_before(target)
    if not past_date or past_date == snap_date:
        return {"climbers": [], "new": [], "past_date": ""}
    climbers, new = [], []
    for country in countries:
        for genre_id, genre_name in cfg.genres.items():
            now_r = db.chart_ranks(snap_date, country, GROSSING, genre_id)
            old_r = db.chart_ranks(past_date, country, GROSSING, genre_id)
            apps = db.apps_by_id(country, list(now_r))
            for app_id, r in now_r.items():
                a = apps.get(app_id)
                if a is None or (a["rating_count"] or 0) > cfg.ratings_limit(country):
                    continue
                row = {"name": a["name"], "genre": genre_name, "country": country, "rank": r, "url": a["url"],
                       "ratings": a["rating_count"] or 0, "icon_url": a["icon_url"] or ""}
                if app_id in old_r:
                    if old_r[app_id] - r >= 10:
                        row["change"] = old_r[app_id] - r
                        climbers.append(row)
                else:
                    new.append(row)
    climbers.sort(key=lambda x: x["change"], reverse=True)
    new.sort(key=lambda x: x["rank"])
    return {"climbers": climbers[:limit], "new": new[:limit], "past_date": past_date}


def rising_abroad(db: Database, cfg: Config, ideas: List[Idea], snap_date: str) -> List[dict]:
    """Ideas from non-primary markets, grouped by app, flagged when not yet in the primary market's grossing chart.

    Apps already grossing in the primary market are shown too, but ranked after the ones that are not,
    because 'working abroad but absent from the US chart' is the interesting gap.
    """
    primary_gross = db.chart_app_ids(snap_date, cfg.primary_country, GROSSING)
    groups: Dict[int, dict] = {}
    for i in ideas:
        if i.country == cfg.primary_country:
            continue
        g = groups.setdefault(i.app_id, {"best": i, "countries": []})
        g["countries"].append((i.country, i.gross_rank))
        if i.score > g["best"].score:
            g["best"] = i
    out = []
    for app_id, g in groups.items():
        best = g["best"]
        us_rank = primary_gross.get(app_id)
        rising = best.rank_change is not None and best.rank_change >= 15
        out.append({"idea": best, "countries": sorted(g["countries"], key=lambda x: x[1]),
                    "primary_rank": us_rank, "in_primary": us_rank is not None, "rising": rising,
                    "multi": len(g["countries"]) > 1})
    # not in primary market first, then rising, then seen in several countries, then score
    out.sort(key=lambda r: (r["in_primary"], not r["rising"], not r["multi"], -r["idea"].score))
    return out
