"""Provider interface.

A provider supplies three kinds of data. Only charts and app details are required.
Estimates (revenue / downloads) are optional: free sources return an empty dict, and a
paid source (Appfigures, GetAppNiche, ...) can implement `fetch_estimates`.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional

# Chart names used across the project.
GROSSING = "grossing"
FREE = "free"
PAID = "paid"


@dataclass
class ChartEntry:
    rank: int
    app_id: int
    name: str = ""


@dataclass
class AppInfo:
    app_id: int
    name: str
    seller: str = ""
    genre: str = ""
    price: float = 0.0
    rating: Optional[float] = None
    rating_count: int = 0
    release_date: str = ""
    updated_date: str = ""
    size_mb: float = 0.0
    description: str = ""
    url: str = ""
    icon_url: str = ""
    screenshots: List[str] = field(default_factory=list)


@dataclass
class Estimate:
    downloads: Optional[int] = None  # monthly, if the provider offers it
    revenue: Optional[float] = None  # monthly USD, if the provider offers it


class Provider(ABC):
    name = "base"
    supports_estimates = False

    @abstractmethod
    def fetch_chart(self, country: str, chart: str, genre_id: Optional[str], limit: int) -> List[ChartEntry]:
        """Return ranked entries for one chart. genre_id None means the overall chart."""

    @abstractmethod
    def fetch_apps(self, app_ids: List[int], country: str) -> List[AppInfo]:
        """Return metadata for the given apps."""

    def fetch_estimates(self, app_ids: List[int], country: str) -> Dict[int, Estimate]:
        return {}
