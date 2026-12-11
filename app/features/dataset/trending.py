"""Public dataset rankings for the homepage (#45); rendering belongs to #46."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.features.dataset.models import BaseDataset
from app.features.dataset.trending_repository import TrendingRepository


@dataclass(frozen=True)
class TrendingDataset:
    dataset: BaseDataset
    downloads: int
    views: int


class TrendingService:
    def __init__(self):
        self.repository = TrendingRepository()

    def rank(self, metric="downloads", period="week", limit=5, *, now=None) -> list[TrendingDataset]:
        """Rank published UVL/football datasets within an inclusive, rolling UTC window.

        ``week`` means seven days, ``month`` thirty. Zero-activity datasets are
        omitted for the selected metric; ties use ascending dataset id.
        Naive ``now`` values are treated as UTC, matching stored record dates.
        """
        if metric not in ("downloads", "views"):
            raise ValueError("metric must be downloads or views")
        if period not in ("week", "month"):
            raise ValueError("period must be week or month")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer between 1 and 100")
        end = datetime.now(timezone.utc) if now is None else now
        if not isinstance(end, datetime):
            raise ValueError("now must be a datetime")
        if end.tzinfo is not None:
            end = end.astimezone(timezone.utc).replace(tzinfo=None)
        start = end - timedelta(days=7 if period == "week" else 30)
        rows = self.repository.rank(metric=metric, start=start, end=end, limit=limit)
        return [TrendingDataset(dataset=row[0], downloads=row.downloads, views=row.views) for row in rows]
