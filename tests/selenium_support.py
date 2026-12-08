"""Driver and host resolution for the e2e layer.

Since splent_framework 1.7.1 the framework itself can drive a Selenium Grid:
``initialize_driver`` attaches to ``SELENIUM_GRID_URL`` over
``webdriver.Remote``, and ``get_host_for_selenium_testing`` honours
``SELENIUM_TARGET_URL``. This module is now a thin product-level wrapper that
supplies uvlhub's defaults and its deterministic viewport, so the eight e2e
files keep a single import point.

What it adds on top of the framework helpers:

* Defaults for the grid and target URLs matching the container names that
  ``docker/docker-compose.dev.yml`` fixes, applied only under Docker and only
  when the variables are not already set.
* A pinned 1920x1080 window. Chrome nodes open at about 945px and firefox at
  about 1280px, and below the responsive breakpoint the sidebar collapses
  off-canvas, so an unpinned viewport makes the same test pass on one browser
  and fail on the other.
* Evidence of failures (#53): when ``SELENIUM_ARTIFACTS_DIR`` is set (the CI
  does), ``close_driver`` saves a screenshot and the page source of a test
  that fails, so a red run can be read without reproducing it.
"""

import os
import re
import sys

from splent_framework.environment.host import get_host_for_selenium_testing
from splent_framework.selenium.common import close_driver as _framework_close_driver
from splent_framework.selenium.common import initialize_driver as _framework_driver

__all__ = ["close_driver", "get_host_for_selenium_testing", "initialize_driver"]

# Explicit container_name entries in the compose file, so these hold whatever
# project name the stack is brought up under. Only defaulted in Docker: a
# local run without a grid should keep launching a local browser.
if os.getenv("WORKING_DIR", "") == "/workspace/":
    os.environ.setdefault("SELENIUM_GRID_URL", "http://selenium_hub_container:4444")
    os.environ.setdefault("SELENIUM_TARGET_URL", "http://nginx_web_server_container")


def _save_failure_evidence(driver, folder: str) -> None:
    """Screenshot and page source of the browser, named after the running test. Never raises."""
    try:
        current = os.getenv("PYTEST_CURRENT_TEST", "unknown test").split(" ")[0]
        name = re.sub(r"[^A-Za-z0-9_.-]+", "_", current).strip("_")[-120:] or "test"
        os.makedirs(folder, exist_ok=True)
        driver.save_screenshot(os.path.join(folder, f"{name}.png"))
        with open(os.path.join(folder, f"{name}.html"), "w", encoding="utf-8") as page:
            page.write(driver.page_source)
    except Exception:  # the evidence must never hide the failure of the test
        pass


def close_driver(driver):
    """Close the driver; if the test is failing (an exception is propagating), keep evidence first.

    The tests close the driver in a ``finally``, where ``sys.exc_info()`` still holds the exception
    of the failing test, so no test needs to change.
    """
    folder = os.getenv("SELENIUM_ARTIFACTS_DIR")
    if driver is not None and folder and sys.exc_info()[0] is not None:
        _save_failure_evidence(driver, folder)
    _framework_close_driver(driver)


def initialize_driver(browser: str | None = None):
    driver = _framework_driver(browser)
    driver.set_window_size(1920, 1080)
    return driver
