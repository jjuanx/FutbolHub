"""Browser-driven end-to-end tests for datasets.

Runs against the live app and the selenium grid started by
``docker compose -f docker/docker-compose.dev.yml up``, so it uses the
seeded development database rather than the test database. Run with::

    rosemary test dataset --e2e

Almost every test only reads: it logs in as the seeded users, browses their
dataset lists and opens dataset pages by DOI. The football upload test is the
exception: it creates one local dataset for user1 with a unique title, so it
can run again on the same development database.
"""

import uuid
import zipfile

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.file_detector import LocalFileDetector
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from tests.selenium_support import close_driver, get_host_for_selenium_testing, initialize_driver

pytestmark = pytest.mark.e2e

PASSWORD = "1234"

# Seeded development data: each user owns two UVL datasets and two football datasets, all synchronized.
DATASETS_BY_OWNER = {
    "user1@example.com": {"Sample dataset 1", "Sample dataset 3", "LaLiga 2024-25", "Premier League 2024-25"},
    "user2@example.com": {"Sample dataset 2", "Sample dataset 4", "LaLiga 2023-24", "Serie A 2023-24"},
}
ALL_SEEDED_TITLES = set().union(*DATASETS_BY_OWNER.values())

# "Sample dataset 1" and the three UVL files seeded under it.
SAMPLE_DOI = "10.1234/dataset1"
SAMPLE_TITLE = "Sample dataset 1"
SAMPLE_DESCRIPTION = "Description for dataset 1"
SAMPLE_AUTHOR = "Author 1"
SAMPLE_FILES = {"file1.uvl", "file2.uvl", "file3.uvl"}

LOGGED_IN = (By.CSS_SELECTOR, 'a[href="/logout"]')


def log_in(driver, host, email):
    driver.get(f"{host}/login")
    driver.find_element(By.NAME, "email").send_keys(email)
    driver.find_element(By.NAME, "password").send_keys(PASSWORD)
    driver.find_element(By.ID, "submit").click()
    WebDriverWait(driver, 15).until(EC.presence_of_element_located(LOGGED_IN))


@pytest.mark.parametrize("path", ["/dataset/list", "/dataset/upload"])
def test_anonymous_visitors_are_sent_to_the_login_form(path):
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        driver.get(f"{host}{path}")

        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.NAME, "password")))
        assert "/login" in driver.current_url
        # login_required keeps the destination so the visitor lands there
        # after authenticating.
        assert path.replace("/", "%2F") in driver.current_url
        assert not driver.find_elements(*LOGGED_IN)
    finally:
        close_driver(driver)


@pytest.mark.parametrize("email", sorted(DATASETS_BY_OWNER))
def test_dataset_list_shows_only_the_datasets_owned_by_the_logged_in_user(email):
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        log_in(driver, host, email)
        driver.get(f"{host}/dataset/list")

        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.CSS_SELECTOR, "table.table")))
        assert driver.find_element(By.CSS_SELECTOR, "h1").text.strip() == "My datasets"

        rows = driver.find_elements(By.CSS_SELECTOR, "table.table tbody tr")
        titles = {row.find_element(By.CSS_SELECTOR, "td a").text.strip() for row in rows}

        # At least the seeded ones: the upload test below adds a dataset of its own to the same database.
        assert DATASETS_BY_OWNER[email] <= titles
        assert not (titles & (ALL_SEEDED_TITLES - DATASETS_BY_OWNER[email]))
    finally:
        close_driver(driver)


def test_dataset_list_rows_carry_the_doi_and_download_links_of_the_dataset():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        log_in(driver, host, "user1@example.com")
        driver.get(f"{host}/dataset/list")

        row = WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.XPATH, f"//table//tr[td//a[normalize-space()='{SAMPLE_TITLE}']]"))
        )

        cells = row.find_elements(By.TAG_NAME, "td")
        assert cells[1].text.strip() == SAMPLE_DESCRIPTION
        assert cells[2].text.strip() == "Data Management Plan"

        assert any(SAMPLE_DOI in link.get_attribute("href") for link in row.find_elements(By.TAG_NAME, "a"))
        assert row.find_elements(By.CSS_SELECTOR, 'a[href^="/dataset/download/"]')
    finally:
        close_driver(driver)


def test_upload_page_offers_the_dataset_metadata_form():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        log_in(driver, host, "user1@example.com")
        driver.get(f"{host}/dataset/upload")

        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.NAME, "title")))
        assert driver.find_element(By.CSS_SELECTOR, "h1").text.strip() == "Upload dataset"

        assert driver.find_element(By.CSS_SELECTOR, 'textarea[name="desc"]').is_displayed()
        assert driver.find_element(By.NAME, "tags").is_displayed()
        assert driver.find_element(By.ID, "add_author").is_displayed()

        # The UVL files are collected by a dropzone posting to the file
        # endpoint, not by a plain file input.
        dropzone = driver.find_element(By.ID, "myDropzone")
        assert dropzone.get_attribute("action").endswith("/dataset/file/upload")

        publication_type = Select(driver.find_element(By.NAME, "publication_type"))
        values = [option.get_attribute("value") for option in publication_type.options]
        assert "datamanagementplan" in values

        # Uploading stays blocked until a UVL model has been dropped in.
        assert not driver.find_element(By.ID, "upload_dataset").is_displayed()
        assert not driver.find_element(By.ID, "upload_button").is_enabled()
    finally:
        close_driver(driver)


def test_upload_page_switches_to_the_football_form_with_a_csv_dropzone():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        log_in(driver, host, "user1@example.com")
        driver.get(f"{host}/dataset/upload")

        selector = WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, "dataset_type_select")))
        assert driver.find_element(By.ID, "uvl_section").is_displayed()
        assert not driver.find_element(By.ID, "football_section").is_displayed()

        Select(selector).select_by_value("football")

        assert driver.find_element(By.ID, "dataset_type").get_attribute("value") == "football"
        assert not driver.find_element(By.ID, "uvl_section").is_displayed()
        for name in ("competition", "country", "season", "number_of_teams", "data_source"):
            assert driver.find_element(By.NAME, name).is_displayed()

        dropzone = driver.find_element(By.ID, "csvDropzone")
        assert dropzone.get_attribute("action").endswith("/dataset/file/upload")

        # Nothing is uploaded: the button stays hidden until a valid CSV is dropped in.
        assert not driver.find_element(By.ID, "upload_dataset").is_displayed()
    finally:
        close_driver(driver)


FOOTBALL_CSV = """jornada,fecha,local,visitante,goles_local,goles_visitante
1,2024-08-15,Athletic,Getafe,1,1
1,2024-08-16,Betis,Girona,2,0
2,2024-08-22,Getafe,Betis,0,1
2,2024-08-23,Girona,Athletic,1,3
"""


def drop_csv_file(driver, path):
    """Hand a file to the CSV dropzone through the hidden input Dropzone adds for it."""
    # Dropzone appends one hidden input per dropzone to <body>, in the order they are created:
    # the UVL one first and the CSV one second.
    hidden_input = driver.find_elements(By.CSS_SELECTOR, "input.dz-hidden-input")[-1]
    driver.execute_script("arguments[0].style.visibility = 'visible'; arguments[0].style.height = '1px';", hidden_input)
    hidden_input.send_keys(str(path))


def fill_upload_field(driver, name, value):
    """Focus a settled field and verify that the browser received its text."""
    field = WebDriverWait(driver, 15).until(EC.element_to_be_clickable((By.NAME, name)))
    # The theme animates scrolling. Finish moving before focusing and typing,
    # including when switching between the two columns of the football form.
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', behavior: 'instant'});", field)
    field.click()
    field.clear()
    field.send_keys(value)
    WebDriverWait(driver, 15).until(lambda d: field.get_property("value") == value)


def test_a_football_dataset_can_be_uploaded_from_a_csv_file(tmp_path):
    title = f"Selenium football {uuid.uuid4().hex[:8]}"
    csv_path = tmp_path / "liga.csv"
    csv_path.write_text(FOOTBALL_CSV, encoding="utf-8")

    driver = initialize_driver()
    try:
        # With a remote grid, the file is sent to the browser node instead of being read there.
        driver.file_detector = LocalFileDetector()
        host = get_host_for_selenium_testing()
        log_in(driver, host, "user1@example.com")
        driver.get(f"{host}/dataset/upload")

        selector = WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, "dataset_type_select")))
        Select(selector).select_by_value("football")

        # The publication type and DOI are not part of a football dataset.
        assert not driver.find_element(By.NAME, "publication_type").is_displayed()
        assert not driver.find_element(By.NAME, "publication_doi").is_displayed()

        for name, value in {
            "title": title,
            "desc": "Uploaded by the e2e tests",
            "competition": "LaLiga",
            "country": "España",
            "season": "2024-25",
            "number_of_teams": "4",
            "data_source": "openfootball",
        }.items():
            fill_upload_field(driver, name, value)

        drop_csv_file(driver, csv_path)

        # The file is validated on upload and listed with its name.
        WebDriverWait(driver, 15).until(EC.text_to_be_present_in_element((By.ID, "csv-file-list"), "liga"))
        assert not driver.find_element(By.ID, "csv-alerts").is_displayed()
        WebDriverWait(driver, 15).until(EC.visibility_of_element_located((By.ID, "upload_dataset")))

        # The agreement and the button are at the bottom of a long page and a Chrome viewport is shorter than
        # the window (its toolbar takes space), so a native click can land outside the visible area.
        # Clicking from the page keeps the same events (click and change) without depending on the geometry.
        driver.execute_script("arguments[0].click();", driver.find_element(By.ID, "agreeCheckbox"))
        upload_button = driver.find_element(By.ID, "upload_button")
        WebDriverWait(driver, 15).until(lambda d: upload_button.is_enabled())
        driver.execute_script("arguments[0].click();", upload_button)

        # Once created, the page goes to "My datasets", where the new dataset is listed.
        WebDriverWait(driver, 30).until(EC.url_contains("/dataset/list"))
        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.XPATH, f"//table//a[normalize-space()='{title}']"))
        )
    finally:
        close_driver(driver)


def test_dataset_page_shows_the_metadata_and_uvl_files_behind_its_doi():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        driver.get(f"{host}/doi/{SAMPLE_DOI}/")

        heading = WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.CSS_SELECTOR, "h1 b")))
        assert heading.text.strip() == SAMPLE_TITLE

        body = driver.find_element(By.TAG_NAME, "body").text
        assert SAMPLE_DESCRIPTION in body
        assert SAMPLE_AUTHOR in body
        assert "Data Management Plan" in body
        # Uploaded by: the profile of the seeded owner.
        assert "Doe, John" in body

        # Each UVL file is listed as "<name>" over its "(<size>)".
        files = {
            cell.text.splitlines()[0].strip()
            for cell in driver.find_elements(By.CSS_SELECTOR, ".list-group-item div.col-8")
            if cell.text.strip()
        }
        assert files == SAMPLE_FILES

        badge = driver.find_element(By.XPATH, "//h4[normalize-space()='UVL models']/following::span[1]")
        assert badge.text.strip() == str(len(SAMPLE_FILES))
    finally:
        close_driver(driver)


# Seeded "LaLiga 2024-25" (#23): two CSV files, 20 teams, 38 rounds; FC Barcelona first with 88 points.
FOOTBALL_DOI = "10.1234/laliga-2024-25"


def test_football_dataset_page_shows_the_standings_and_the_matches_by_round():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        driver.get(f"{host}/doi/{FOOTBALL_DOI}/")

        table = WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, "standings")))
        rows = table.find_elements(By.CSS_SELECTOR, "tbody tr.standings-row")
        assert len(rows) == 20
        first = [cell.text.strip() for cell in rows[0].find_elements(By.TAG_NAME, "td")]
        assert (first[0], first[1], first[2], first[-1]) == ("1", "FC Barcelona", "38", "88")

        rounds = driver.find_elements(By.CSS_SELECTOR, "#rounds details.round")
        assert len(rounds) == 38
        assert rounds[0].get_attribute("open") is not None

        # The CSV files take the place of the UVL models.
        assert driver.find_element(By.XPATH, "//h4[normalize-space()='Results files']").is_displayed()
        assert not driver.find_elements(By.XPATH, "//h4[normalize-space()='UVL models']")
    finally:
        close_driver(driver)


def test_dataset_page_links_back_to_explore_and_to_the_full_download():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        driver.get(f"{host}/doi/{SAMPLE_DOI}/")

        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.CSS_SELECTOR, "h1 b")))

        assert driver.find_element(By.CSS_SELECTOR, 'a.btn[href="/explore"]').is_displayed()

        download = driver.find_element(By.CSS_SELECTOR, 'a.btn[href^="/dataset/download/"]')
        assert "Download all" in download.text
    finally:
        close_driver(driver)


def test_an_unknown_doi_answers_with_the_not_found_page():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        driver.get(f"{host}/doi/10.1234/there-is-no-such-dataset/")

        heading = WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.CSS_SELECTOR, "h1")))
        assert heading.text.strip() == "404"
        assert "Page Not Found" in driver.find_element(By.CSS_SELECTOR, "p.lead").text
    finally:
        close_driver(driver)


def zip_with(path, entries):
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)


def open_football_form_and_drop(driver, host, path):
    driver.file_detector = LocalFileDetector()
    log_in(driver, host, "user1@example.com")
    driver.get(f"{host}/dataset/upload")
    selector = WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, "dataset_type_select")))
    Select(selector).select_by_value("football")
    drop_csv_file(driver, path)
    WebDriverWait(driver, 15).until(EC.visibility_of_element_located((By.ID, "import-report-table")))


def report_rows(driver):
    """``{file: (status, text of the reason cell)}`` of the import report on the page."""
    rows = driver.find_elements(By.CSS_SELECTOR, "#import-report-table tbody tr")
    return {
        row.get_attribute("data-file"): (row.get_attribute("data-status"), row.find_elements(By.TAG_NAME, "td")[2].text)
        for row in rows
    }


def test_a_zip_import_shows_which_files_were_imported_and_which_were_skipped(tmp_path):
    suffix = uuid.uuid4().hex[:6]
    zip_path = tmp_path / "temporada.zip"
    zip_with(zip_path, {f"informe_{suffix}.csv": FOOTBALL_CSV, "leeme.txt": "notas"})

    driver = initialize_driver()
    try:
        open_football_form_and_drop(driver, get_host_for_selenium_testing(), zip_path)

        rows = report_rows(driver)
        assert rows[f"informe_{suffix}.csv"][0] == "imported"
        assert rows["leeme.txt"] == ("skipped", "Not a CSV file: ignored")
        assert "1 imported, 1 skipped" in driver.find_element(By.ID, "import-report-summary").text
        # The imported CSV is also listed to be part of the dataset; remove it so the run leaves nothing behind.
        WebDriverWait(driver, 15).until(EC.text_to_be_present_in_element((By.ID, "csv-file-list"), suffix))
        # Clicked from the page: the button can fall outside the visible area of the window, as in the upload test.
        driver.execute_script("arguments[0].click();", driver.find_element(By.CSS_SELECTOR, "#csv-file-list button"))
    finally:
        close_driver(driver)


def test_a_rejected_zip_shows_the_row_and_the_reason_of_each_invalid_file(tmp_path):
    suffix = uuid.uuid4().hex[:6]
    broken = FOOTBALL_CSV.replace("1,2024-08-15,Athletic,Getafe,1,1", "1,2024-08-15,Athletic,Getafe,x,1")
    zip_path = tmp_path / "temporada.zip"
    zip_with(zip_path, {f"buena_{suffix}.csv": FOOTBALL_CSV, f"jornada/rota_{suffix}.csv": broken, "../evil.csv": "x"})

    driver = initialize_driver()
    try:
        open_football_form_and_drop(driver, get_host_for_selenium_testing(), zip_path)

        rows = report_rows(driver)
        assert rows[f"buena_{suffix}.csv"][0] == "not_imported"
        status, reason = rows[f"jornada/rota_{suffix}.csv"]
        assert status == "rejected"
        assert "Not a valid results CSV" in reason
        assert "Row 2" in reason
        assert rows["../evil.csv"][0] == "rejected"
        assert "zip slip" in rows["../evil.csv"][1]
        # Nothing was imported, so nothing is listed to be uploaded.
        assert driver.find_elements(By.CSS_SELECTOR, "#csv-file-list li") == []
        assert not driver.find_element(By.ID, "upload_dataset").is_displayed()
    finally:
        close_driver(driver)
