"""Homepage trends use actual activity rows and the same public ranking as #45."""

from datetime import datetime, timedelta, timezone

import pytest
from bs4 import BeautifulSoup

from app import db
from app.features.auth.models import User
from app.features.dataset.models import Author, DataSet, DSDownloadRecord, DSMetaData, DSViewRecord, PublicationType

pytestmark = pytest.mark.integration


@pytest.fixture
def trending_catalog(test_app, clean_database):
    with test_app.app_context():
        owner = User(email="homepage-ranking@example.com", password="testpass")
        db.session.add(owner)
        db.session.flush()
        now = datetime.now(timezone.utc)
        ids = []
        for title, doi, downloads, views, days, author in [
            ("Weekly leader", "10.1234/weekly", 2, 3, 1, "Ada Weekly"),
            ("Monthly leader", "10.1234/monthly", 4, 5, 10, "Bob Monthly"),
            ("Private draft", None, 6, 6, 1, "Private author"),
        ]:
            metadata = DSMetaData(
                title=title,
                description="A ranked dataset",
                publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
                dataset_doi=doi,
                authors=[Author(name=author), Author(name="Additional author")],
            )
            dataset = DataSet(user_id=owner.id, ds_meta_data=metadata)
            db.session.add(dataset)
            db.session.flush()
            ids.append(dataset.id)
            when = now - timedelta(days=days)
            db.session.add_all(
                DSDownloadRecord(dataset_id=dataset.id, download_date=when, download_cookie=f"d-{index}")
                for index in range(downloads)
            )
            db.session.add_all(
                DSViewRecord(dataset_id=dataset.id, view_date=when, view_cookie=f"v-{index}") for index in range(views)
            )
        db.session.commit()
        return ids


def section(response):
    assert response.status_code == 200
    return BeautifulSoup(response.data, "html.parser").select_one("#trending-datasets")


def test_default_period_shows_the_weekly_counts_author_and_relative_link(test_client, trending_catalog):
    block = section(test_client.get("/"))
    assert block["data-period"] == "week"
    assert block.select_one("option[selected]")["value"] == "week"
    rows = block.select("li[data-dataset-id]")
    assert [row.select_one(".trending-title").text for row in rows] == ["Weekly leader"]
    assert rows[0].select_one(".trending-author").text == "Ada Weekly"
    assert rows[0].select_one(".trending-downloads").text == "2"
    assert rows[0].select_one(".trending-views").text == "3"
    assert rows[0].select_one("a")["href"] == "/doi/10.1234/weekly/"
    assert "Private" not in block.text
    assert "Additional author" not in block.text


def test_month_selection_changes_order_and_keeps_the_chosen_option(test_client, trending_catalog):
    block = section(test_client.get("/?period=month"))
    assert block["data-period"] == "month"
    assert block.select_one("option[selected]")["value"] == "month"
    rows = block.select("li[data-dataset-id]")
    assert [row.select_one(".trending-title").text for row in rows] == ["Monthly leader", "Weekly leader"]
    assert [row.select_one(".trending-downloads").text for row in rows] == ["4", "2"]
    assert [row.select_one(".trending-views").text for row in rows] == ["5", "3"]


@pytest.mark.parametrize("value", ["", "year", "<script>alert(1)</script>"])
def test_invalid_period_falls_back_to_week_without_breaking_the_homepage(test_client, trending_catalog, value):
    block = section(test_client.get("/", query_string={"period": value}))
    assert block["data-period"] == "week"
    assert block.select_one("option[selected]")["value"] == "week"


def test_empty_database_has_an_explanation_and_a_working_period_selector(test_client):
    block = section(test_client.get("/?period=month"))
    assert block.select_one("#trending-empty") is not None
    assert not block.select("li[data-dataset-id]")
    assert block.select_one("select")["name"] == "period"
    assert block.select_one("button")["type"] == "submit"


def test_missing_author_and_user_provided_markup_are_rendered_safely(test_app, test_client, trending_catalog):
    with test_app.app_context():
        metadata = db.session.get(DataSet, trending_catalog[0]).ds_meta_data
        metadata.title = "<script>unsafe-title</script>"
        metadata.authors.clear()
        db.session.commit()
    block = section(test_client.get("/"))
    assert block.select_one(".trending-title").text == "<script>unsafe-title</script>"
    assert block.select_one("script") is None
    assert block.select_one(".trending-author").text == "Author not provided"
