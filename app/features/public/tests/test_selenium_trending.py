"""Real browser check of the trends section against the seeded development app."""

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from tests.selenium_support import close_driver, get_host_for_selenium_testing, initialize_driver

pytestmark = pytest.mark.e2e


def read_trending_rows(block):
    rows = block.find_elements(By.CSS_SELECTOR, "li[data-dataset-id]")
    assert 1 <= len(rows) <= 5, "Seeded activity should produce a top-five ranking"
    result = []
    for row in rows:
        title = row.find_element(By.CSS_SELECTOR, ".trending-title")
        assert title.text.strip()
        assert "/doi/" in title.get_attribute("href")
        assert row.find_element(By.CSS_SELECTOR, ".trending-author").text.strip()
        downloads = int(row.find_element(By.CSS_SELECTOR, ".trending-downloads").text)
        views = int(row.find_element(By.CSS_SELECTOR, ".trending-views").text)
        assert downloads > 0 and views >= 0
        result.append((row.get_attribute("data-dataset-id"), downloads, views))
    assert [row[1] for row in result] == sorted((row[1] for row in result), reverse=True)
    return result


def test_homepage_trending_section_changes_period_in_a_real_browser():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        driver.get(f"{host}/?period=week")
        wait = WebDriverWait(driver, 15)
        block = wait.until(EC.presence_of_element_located((By.ID, "trending-datasets")))
        assert block.is_displayed()
        assert "Trending datasets" in block.text
        assert block.get_attribute("data-period") == "week"
        weekly = read_trending_rows(block)

        Select(driver.find_element(By.ID, "trending-period")).select_by_value("month")
        driver.find_element(By.ID, "trending-apply").click()
        wait.until(EC.staleness_of(block))
        block = wait.until(EC.presence_of_element_located((By.ID, "trending-datasets")))
        assert "period=month" in driver.current_url
        assert block.get_attribute("data-period") == "month"
        assert (
            Select(driver.find_element(By.ID, "trending-period")).first_selected_option.get_attribute("value")
            == "month"
        )
        monthly = read_trending_rows(block)
        assert weekly != monthly, "The seed has different weekly and monthly activity profiles"
    finally:
        close_driver(driver)
