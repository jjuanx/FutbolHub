"""The history of versions of a dataset and the DOIs of the older versions (#36).

Same setup as the new version of #35: the application publishes in its own Fakenodo through real HTTP.
"""

from types import SimpleNamespace

import pytest

from app.features.dataset.models import FootballDataSet
from app.features.dataset.tests.test_new_version_integration import (  # noqa: F401 (local_fakenodo is a fixture)
    ROUND_2,
    _new_version,
    _published_season,
    _sign_up,
    local_fakenodo,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def two_versions(test_client, local_fakenodo):  # noqa: F811
    """A season published as v1.0 and then as v2.0 with one more file. Returns the (first, second) versions."""
    _sign_up(test_client)
    first_id = _published_season(test_client)
    assert _new_version(test_client, first_id, files=[("vuelta.csv", ROUND_2)]).status_code == 302
    second = FootballDataSet.query.filter(FootballDataSet.id != first_id).one()
    first = FootballDataSet.query.get(first_id)
    # Plain values: every request ends the session that loaded the datasets.
    return tuple(
        SimpleNamespace(
            id=dataset.id,
            dataset_doi=dataset.ds_meta_data.dataset_doi,
            dataset_concept_doi=dataset.ds_meta_data.dataset_concept_doi,
        )
        for dataset in (first, second)
    )


def test_the_doi_of_an_older_version_still_opens_that_version(test_client, two_versions):
    old, new = two_versions

    response = test_client.get(f"/doi/{old.dataset_doi}/")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'id="newer-version"' in html
    assert f"/doi/{new.dataset_doi}/" in html
    # Its own files: the download of that page is the one of the old version.
    assert f'href="/dataset/download/{old.id}"' in html
    files_panel = html[html.index("Results files") : html.index('id="download_csv"')]
    assert "ida.csv" in files_panel and "vuelta.csv" not in files_panel


def test_the_latest_version_lists_every_version_with_its_doi(test_client, two_versions):
    old, new = two_versions

    html = test_client.get(f"/doi/{new.dataset_doi}/").get_data(as_text=True)

    assert 'id="newer-version"' not in html
    history = html[html.index('id="versions"') : html.index("</table>", html.index('id="versions"'))]
    assert history.count('<tr class="version') == 2
    # Newest first, each one linking to its own DOI.
    assert history.index("v2.0") < history.index("v1.0")
    assert f"/doi/{new.dataset_doi}/" in history and f"/doi/{old.dataset_doi}/" in history
    assert "latest" in history and "this one" in history


def test_the_concept_doi_opens_the_latest_version(test_client, two_versions):
    old, new = two_versions
    assert old.dataset_concept_doi == new.dataset_concept_doi

    response = test_client.get(f"/doi/{old.dataset_concept_doi}/")

    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/doi/{new.dataset_doi}/")


def test_the_older_version_can_still_be_downloaded_with_its_own_files(test_client, two_versions):
    import io
    import zipfile

    old, new = two_versions

    old_zip = test_client.get(f"/dataset/download/{old.id}")
    new_zip = test_client.get(f"/dataset/download/{new.id}")

    assert old_zip.status_code == new_zip.status_code == 200
    old_zip.direct_passthrough = new_zip.direct_passthrough = False
    old_names = sorted(n.split("/")[-1] for n in zipfile.ZipFile(io.BytesIO(old_zip.get_data())).namelist())
    new_names = sorted(n.split("/")[-1] for n in zipfile.ZipFile(io.BytesIO(new_zip.get_data())).namelist())
    assert (old_names, new_names) == (["ida.csv"], ["ida.csv", "vuelta.csv"])


def test_a_dataset_with_one_version_shows_no_history(test_client, local_fakenodo):  # noqa: F811
    _sign_up(test_client)
    dataset_id = _published_season(test_client)
    doi = FootballDataSet.query.get(dataset_id).ds_meta_data.dataset_doi

    html = test_client.get(f"/doi/{doi}/").get_data(as_text=True)

    assert 'id="versions"' not in html and 'id="newer-version"' not in html


def test_an_unknown_concept_doi_is_still_not_found(test_client):
    assert test_client.get("/doi/10.5072/fakenodo.concept.999/").status_code == 404
