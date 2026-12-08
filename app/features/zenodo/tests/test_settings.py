import pytest

from app.features.zenodo.settings import api_url, record_url

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "environment,configured,expected",
    [
        ("production", None, "https://zenodo.org/records/7"),
        ("development", None, "https://sandbox.zenodo.org/records/7"),
        ("testing", None, "https://sandbox.zenodo.org/records/7"),
        (
            "production",
            "http://127.0.0.1:5000/fakenodo/api/deposit/depositions/",
            "/fakenodo/api/deposit/depositions/7",
        ),
        ("testing", "http://localhost:5000/fakenodo/api/deposit/depositions", "/fakenodo/api/deposit/depositions/7"),
        (
            "development",
            "https://example.test/api/deposit/depositions",
            "https://example.test/api/deposit/depositions/7",
        ),
        ("production", "https://sandbox.zenodo.org/api/deposit/depositions", "https://sandbox.zenodo.org/records/7"),
    ],
)
def test_record_links_follow_the_api_configuration(monkeypatch, environment, configured, expected):
    monkeypatch.setenv("FLASK_ENV", environment)
    monkeypatch.delenv("ZENODO_API_URL", raising=False)
    if configured:
        monkeypatch.setenv("ZENODO_API_URL", configured)
    assert record_url(7) == expected
    assert not api_url().endswith("/")


@pytest.mark.parametrize(
    "value", ["javascript:alert(1)", "file:///tmp/fake", "/relative", "https://example.test/api?token=x"]
)
def test_invalid_api_urls_are_rejected(monkeypatch, value):
    monkeypatch.setenv("ZENODO_API_URL", value)
    with pytest.raises(ValueError):
        api_url()
