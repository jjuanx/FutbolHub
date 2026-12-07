"""The evidence that ``close_driver`` keeps of a failing Selenium test (#53). No browser needed."""

import pytest

from tests import selenium_support

pytestmark = pytest.mark.unit


class FakeDriver:
    page_source = "<html><body>fallo</body></html>"

    def __init__(self):
        self.quit_called = False

    def save_screenshot(self, path):
        with open(path, "wb") as image:
            image.write(b"png")

    def quit(self):
        self.quit_called = True


@pytest.fixture
def driver(monkeypatch):
    fake = FakeDriver()
    monkeypatch.setattr(selenium_support, "_framework_close_driver", lambda d: d.quit())
    return fake


def _close_while_failing(driver):
    with pytest.raises(AssertionError):
        try:
            raise AssertionError("the test failed")
        finally:
            selenium_support.close_driver(driver)


def test_a_failing_test_leaves_a_screenshot_and_the_page_source(driver, monkeypatch, tmp_path):
    monkeypatch.setenv("SELENIUM_ARTIFACTS_DIR", str(tmp_path / "out"))

    _close_while_failing(driver)

    # Named after the running test (pytest keeps PYTEST_CURRENT_TEST up to date): file, "::" and test name.
    page, screenshot = sorted((tmp_path / "out").iterdir())  # .html before .png
    assert (
        screenshot.name
        == "tests_test_selenium_support.py_test_a_failing_test_leaves_a_screenshot_and_the_page_source.png"
    )
    assert screenshot.read_bytes() == b"png"
    assert page.suffix == ".html"
    assert "fallo" in page.read_text(encoding="utf-8")
    assert driver.quit_called


def test_a_passing_test_leaves_nothing(driver, monkeypatch, tmp_path):
    monkeypatch.setenv("SELENIUM_ARTIFACTS_DIR", str(tmp_path / "out"))

    selenium_support.close_driver(driver)

    assert not (tmp_path / "out").exists()
    assert driver.quit_called


def test_nothing_is_saved_when_no_folder_is_configured(driver, monkeypatch, tmp_path):
    monkeypatch.delenv("SELENIUM_ARTIFACTS_DIR", raising=False)
    monkeypatch.chdir(tmp_path)

    _close_while_failing(driver)

    assert list(tmp_path.iterdir()) == []
    assert driver.quit_called


def test_a_driver_that_cannot_give_evidence_does_not_hide_the_failure_nor_stay_open(driver, monkeypatch, tmp_path):
    monkeypatch.setenv("SELENIUM_ARTIFACTS_DIR", str(tmp_path / "out"))
    monkeypatch.setattr(driver, "save_screenshot", lambda path: (_ for _ in ()).throw(RuntimeError("browser gone")))

    _close_while_failing(driver)  # the AssertionError of the test is still the one that propagates

    assert driver.quit_called


def test_closing_no_driver_is_allowed():
    selenium_support.close_driver(None)
