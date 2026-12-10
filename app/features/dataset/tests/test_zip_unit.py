"""Unit tests for the ZIP treatment of #30 and its report (#32): pure logic, no app context and no database.

``DataSetService._read_zip_csv_files`` and the helpers around it only take bytes and return lists, so the limits
against zip slip and zip bomb and the report are checked here without Flask. The service tests
(``test_service.py``) check the same rules end to end, with the temp folder and the database.
"""

import io
import zipfile

import pytest

from app.features.dataset import services
from app.features.dataset.services import (
    DataSetService,
    ZipUploadError,
    _free_name,
    _is_unsafe_zip_path,
    _problems_message,
    _rejected_report,
    _report_entry,
)

pytestmark = pytest.mark.unit

HEADER = "jornada,fecha,local,visitante,goles_local,goles_visitante"
CSV_IDA = f"{HEADER}\n1,2024-08-15,Athletic,Getafe,1,1\n1,2024-08-15,Betis,Girona,2,0\n"
CSV_VUELTA = f"{HEADER}\n20,2025-01-17,Getafe,Athletic,0,2\n20,2025-01-18,Girona,Betis,1,1\n"
CSV_INVALID = f"{HEADER}\n1,2024-08-15,Athletic,Getafe,-1,1\n"


def _zip(entries, encrypted=()):
    """A ZIP in memory from ``{name: str or bytes}``; the names are written as given, without sanitising."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            info = zipfile.ZipInfo("entry")
            info.filename = name
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content)
    data = bytearray(buffer.getvalue())
    # zipfile clears the flags when it writes, so the "encrypted" bit is set afterwards in the central
    # directory, which is what ``infolist()`` reads. The content does not matter: it is rejected before reading.
    start = 0
    while (start := data.find(b"PK\x01\x02", start)) != -1:
        name_length = int.from_bytes(data[start + 28 : start + 30], "little")
        if data[start + 46 : start + 46 + name_length].decode() in encrypted:
            data[start + 8] |= 0x1
        start += 46 + name_length
    return bytes(data)


def _read(entries, scope=None, **kwargs):
    return DataSetService._read_zip_csv_files(_zip(entries, **kwargs), scope=scope)


def _rejection(entries, scope=None, **kwargs):
    with pytest.raises(ZipUploadError) as error:
        _read(entries, scope=scope, **kwargs)
    return error.value


def _statuses(report):
    return {item["file"]: item["status"] for item in report}


# --------------------------------------------------------------------------
# Zip slip: which entry names would leave the destination folder
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "",  # no name at all
        "/etc/passwd.csv",  # absolute path
        "../fuera.csv",  # leaves the folder
        "temporada/../../fuera.csv",  # leaves it from a subfolder
        "..",  # the parent folder itself
        "datos\\jornada1.csv",  # Windows separator
        "C:jornada1.csv",  # drive letter without slash
        "C:/jornada1.csv",  # drive letter with slash
        "jornada\x001.csv",  # NUL byte
    ],
)
def test_unsafe_zip_paths_are_detected(name):
    assert _is_unsafe_zip_path(name) is True


@pytest.mark.parametrize(
    "name",
    [
        "jornada1.csv",
        "temporada/jornada1.csv",
        "a..b.csv",  # ".." inside a name is not a path component
        "..oculto.csv",
        "./jornada1.csv",
        "c",  # one character: cannot be a drive letter
    ],
)
def test_safe_zip_paths_are_accepted(name):
    assert _is_unsafe_zip_path(name) is False


# --------------------------------------------------------------------------
# Names in the temp folder
# --------------------------------------------------------------------------


def test_free_name_keeps_a_name_that_is_free(tmp_path):
    assert _free_name(str(tmp_path), "ida.csv") == "ida.csv"


def test_free_name_numbers_a_name_already_in_the_folder(tmp_path):
    (tmp_path / "ida.csv").write_text("x")
    (tmp_path / "ida (1).csv").write_text("x")

    assert _free_name(str(tmp_path), "ida.csv") == "ida (2).csv"


def test_free_name_also_avoids_the_names_taken_in_the_same_zip(tmp_path):
    assert _free_name(str(tmp_path), "ida.csv", {"ida.csv"}) == "ida (1).csv"


# --------------------------------------------------------------------------
# Report entries and the message of a rejected ZIP
# --------------------------------------------------------------------------


def test_report_entry_has_details_only_when_there_are_some():
    assert _report_entry("a.csv", "imported") == {"file": "a.csv", "status": "imported", "reason": ""}
    assert _report_entry("a.csv", "rejected", "bad", []) == {"file": "a.csv", "status": "rejected", "reason": "bad"}
    entry = _report_entry("a.csv", "rejected", "bad", [{"row": 2}])
    assert entry["details"] == [{"row": 2}]


def test_rejected_report_blames_the_file_and_marks_the_valid_ones_as_not_imported():
    report = [
        _report_entry("ida.csv", "imported"),
        _report_entry("leeme.txt", "skipped", "Not a CSV file: ignored"),
        _report_entry("larguisimo.csv", "imported"),
    ]

    result = _rejected_report(report, {"larguisimo.csv": "The file name is too long"})

    assert [(item["file"], item["status"], item["reason"]) for item in result] == [
        ("ida.csv", "not_imported", "Not imported: the ZIP is rejected as a whole"),
        ("leeme.txt", "skipped", "Not a CSV file: ignored"),
        ("larguisimo.csv", "rejected", "The file name is too long"),
    ]


@pytest.mark.parametrize(
    "problems, expected",
    [
        ({"invalid": "a.csv", "corrupt": "b.csv", "link": "c.csv", "unsafe": "../d.csv"}, "unsafe path: '../d.csv'"),
        ({"invalid": "a.csv", "corrupt": "b.csv", "link": "c.csv"}, "symbolic link: 'c.csv'"),
        ({"invalid": "a.csv", "corrupt": "b.csv"}, "corrupt or uses an unsupported format: 'b.csv'"),
        ({"invalid": "a.csv"}, "CSV files that are not valid"),
    ],
)
def test_the_message_names_the_most_serious_problem_first(problems, expected):
    assert expected in _problems_message(problems)


# --------------------------------------------------------------------------
# Reading the archive: what is taken and what the report says
# --------------------------------------------------------------------------


def test_a_valid_zip_gives_its_csv_files_and_a_report_of_every_file_in_order():
    csv_files, report = _read({"ida.csv": CSV_IDA, "leeme.txt": "notas", "datos/vuelta.CSV": CSV_VUELTA})

    assert [(base, path) for base, _data, path in csv_files] == [
        ("ida.csv", "ida.csv"),
        ("vuelta.CSV", "datos/vuelta.CSV"),
    ]
    assert csv_files[0][1] == CSV_IDA.encode()
    assert [(item["file"], item["status"]) for item in report] == [
        ("ida.csv", "imported"),
        ("leeme.txt", "skipped"),
        ("datos/vuelta.CSV", "imported"),
    ]


def test_metadata_of_finder_and_hidden_files_are_ignored_and_not_reported():
    csv_files, report = _read({"ida.csv": CSV_IDA, "__MACOSX/._ida.csv": b"\x00\x05", ".DS_Store": b"\x00"})

    assert [base for base, _data, _path in csv_files] == ["ida.csv"]
    assert _statuses(report) == {"ida.csv": "imported"}


def test_bytes_that_are_not_a_zip_are_rejected_without_report():
    with pytest.raises(ZipUploadError) as error:
        DataSetService._read_zip_csv_files(b"PK not really a zip")

    assert error.value.message == "The file is not a valid ZIP archive"
    assert error.value.report is None


def test_a_zip_without_csv_files_is_rejected_and_lists_what_was_skipped():
    error = _rejection({"leeme.txt": "notas"})

    assert error.message == "The ZIP does not contain any CSV file"
    assert _statuses(error.report) == {"leeme.txt": "skipped"}


def test_one_invalid_csv_rejects_the_whole_zip_with_its_row_and_column():
    error = _rejection({"ida.csv": CSV_IDA, "roto.csv": CSV_INVALID})

    assert error.message == "The ZIP contains CSV files that are not valid"
    assert _statuses(error.report) == {"ida.csv": "not_imported", "roto.csv": "rejected"}
    rejected = error.report[1]
    assert rejected["reason"] == "Not a valid results CSV: 1 error(s)"
    assert rejected["details"][0]["row"] == 2
    assert rejected["details"][0]["column"] == "goles_local"
    assert error.errors[0]["file"] == "roto.csv"


def test_every_unsafe_path_is_reported_not_only_the_first():
    error = _rejection({"ida.csv": CSV_IDA, "../uno.csv": CSV_IDA, "/dos.csv": CSV_VUELTA})

    assert error.message == "The ZIP contains an unsafe path: '../uno.csv'"
    assert _statuses(error.report) == {"ida.csv": "not_imported", "../uno.csv": "rejected", "/dos.csv": "rejected"}


def test_an_encrypted_entry_rejects_the_zip_before_reading_anything():
    error = _rejection({"ida.csv": CSV_IDA, "secreto.csv": CSV_VUELTA}, encrypted={"secreto.csv"})

    assert error.message == "Encrypted ZIP files are not supported"
    assert error.report is None


# --------------------------------------------------------------------------
# Zip bomb: limits on entries, on each CSV and on all of them, at their boundary
# --------------------------------------------------------------------------


def test_the_number_of_entries_is_limited_at_the_boundary(monkeypatch):
    monkeypatch.setattr(services, "MAX_ZIP_ENTRIES", 3)
    entries = {"a.csv": CSV_IDA, "b.txt": "x", "c.txt": "y"}

    csv_files, _report = _read(entries)
    assert len(csv_files) == 1  # exactly the limit: accepted

    error = _rejection({**entries, "d.txt": "z"})  # one more: rejected
    assert error.message == "The ZIP has too many files: at most 3"
    assert error.report is None


def test_one_csv_is_limited_once_decompressed_at_the_boundary(monkeypatch):
    size = len(CSV_IDA.encode())
    monkeypatch.setattr(services, "MAX_ZIP_CSV_SIZE", size)
    csv_files, _report = _read({"ida.csv": CSV_IDA})
    assert len(csv_files) == 1

    monkeypatch.setattr(services, "MAX_ZIP_CSV_SIZE", size - 1)
    assert _rejection({"ida.csv": CSV_IDA}).message == "The ZIP is too large once decompressed"


def test_all_the_csv_files_together_are_limited_at_the_boundary(monkeypatch):
    total = len(CSV_IDA.encode()) + len(CSV_VUELTA.encode())
    entries = {"ida.csv": CSV_IDA, "vuelta.csv": CSV_VUELTA}
    monkeypatch.setattr(services, "MAX_ZIP_UNCOMPRESSED_SIZE", total)
    csv_files, _report = _read(entries)
    assert len(csv_files) == 2

    monkeypatch.setattr(services, "MAX_ZIP_UNCOMPRESSED_SIZE", total - 1)
    assert _rejection(entries).message == "The ZIP is too large once decompressed"


# --------------------------------------------------------------------------
# The ZIP of a GitHub repository (#31): one root folder and an optional folder inside it
# --------------------------------------------------------------------------


def test_a_repository_drops_its_root_folder_and_does_not_list_other_files():
    csv_files, report = _read(
        {"espana-main/": b"", "espana-main/README.md": "x", "espana-main/ida.csv": CSV_IDA}, scope=""
    )

    assert [(base, path) for base, _data, path in csv_files] == [("ida.csv", "ida.csv")]
    assert _statuses(report) == {"ida.csv": "imported"}


def test_a_repository_folder_takes_only_the_csv_files_under_it():
    entries = {"espana-main/2024-25/ida.csv": CSV_IDA, "espana-main/2023-24/roto.csv": CSV_INVALID}

    csv_files, report = _read(entries, scope="2024-25")

    assert [path for _base, _data, path in csv_files] == ["2024-25/ida.csv"]
    assert _statuses(report) == {"2024-25/ida.csv": "imported"}


def test_a_repository_folder_without_csv_files_says_which_folder():
    error = _rejection({"espana-main/README.md": "x"}, scope="2024-25")

    assert error.message == "No CSV file found in the folder 2024-25"


def test_a_repository_without_csv_files_says_the_repository():
    assert _rejection({"espana-main/README.md": "x"}, scope="").message == "No CSV file found in the repository"


def test_a_repository_may_have_more_files_than_a_zip_but_not_more_csv_files(monkeypatch):
    monkeypatch.setattr(services, "MAX_ZIP_ENTRIES", 2)
    files = {f"espana-main/notas{i}.txt": "x" for i in range(5)}
    csv_files, _report = _read({**files, "espana-main/ida.csv": CSV_IDA}, scope="")
    assert len(csv_files) == 1  # six entries, more than an uploaded ZIP may have: allowed in a repository

    three_csv = {f"espana-main/j{i}.csv": CSV_IDA for i in range(3)}
    assert _rejection(three_csv, scope="").message == "There are too many CSV files: at most 2"


def test_an_unsafe_path_rejects_the_repository_even_outside_the_folder():
    error = _rejection({"espana-main/2024-25/ida.csv": CSV_IDA, "espana-main/../fuera.csv": CSV_IDA}, scope="2024-25")

    assert error.message.startswith("The ZIP contains an unsafe path")
