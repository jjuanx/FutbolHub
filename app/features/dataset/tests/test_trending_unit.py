"""Invalid ranking options are rejected before reaching the database."""

from unittest.mock import Mock

import pytest

from app.features.dataset.trending import TrendingService

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "options",
    [
        {"metric": "likes"},
        {"metric": None},
        {"metric": "downloads; DROP TABLE data_set"},
        {"period": "year"},
        {"period": None},
        {"limit": 0},
        {"limit": -1},
        {"limit": 101},
        {"limit": True},
        {"limit": 1.5},
        {"limit": "5"},
        {"limit": None},
        {"now": "2026-12-04"},
    ],
)
def test_invalid_options_are_rejected_without_querying_the_repository(options):
    service = TrendingService()
    service.repository = Mock()
    with pytest.raises(ValueError):
        service.rank(**options)
    service.repository.rank.assert_not_called()
