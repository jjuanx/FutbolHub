"""Pruebas unitarias de la descarga de un repositorio público de GitHub (#31).

No hay red: ``requests.get`` se sustituye por una respuesta simulada en todas las pruebas, y cualquier
llamada que no se haya simulado hace fallar la prueba.

Categoría: @pytest.mark.unit (sin app context ni base de datos).
"""

import pytest
import requests

from app.features.dataset import github_import
from app.features.dataset.github_import import (
    GitHubImportError,
    GitHubSource,
    fetch_repository_zip,
    parse_source,
)

pytestmark = pytest.mark.unit


# ═══════════════════════════════════════════════════════════════════════════════
# 1. URL DEL REPOSITORIO
# ═══════════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://github.com/openfootball/espana", GitHubSource("openfootball", "espana")),
        ("https://github.com/openfootball/espana/", GitHubSource("openfootball", "espana")),
        ("https://github.com/openfootball/espana.git", GitHubSource("openfootball", "espana")),
        ("  https://www.github.com/openfootball/espana  ", GitHubSource("openfootball", "espana")),
        ("https://github.com/openfootball/espana/tree/main", GitHubSource("openfootball", "espana", "main")),
        (
            "https://github.com/openfootball/espana/tree/main/2024-25/laliga",
            GitHubSource("openfootball", "espana", "main", "2024-25/laliga"),
        ),
        ("https://github.com/o/football.json", GitHubSource("o", "football.json")),
    ],
)
def test_parse_source_lee_propietario_repositorio_rama_y_carpeta(url, expected):
    assert parse_source(url) == expected


def test_parse_source_da_prioridad_a_la_rama_y_la_carpeta_indicadas_aparte():
    source = parse_source("https://github.com/o/r/tree/main/viejo", branch="dev", folder="/nuevo/datos/")

    assert source == GitHubSource("o", "r", "dev", "nuevo/datos")


def test_parse_source_admite_ramas_con_barras_si_se_indican_aparte():
    assert parse_source("https://github.com/o/r", branch="feature/jornadas").branch == "feature/jornadas"


@pytest.mark.parametrize(
    "url",
    [
        "",
        None,
        "github.com/o/r",
        "http://github.com/o/r",
        "ftp://github.com/o/r",
        "https://gitlab.com/o/r",
        "https://github.com.evil.com/o/r",
        "https://evil.com/github.com/o/r",
        "https://github.com@evil.com/o/r",
        "https://user:pass@github.com/o/r",
        "https://github.com:8443/o/r",
        "https://github.com/o",
        "https://github.com/",
        "https://github.com/o/r/issues/3",
        "https://github.com/o/r/blob/main/datos.csv",
        "https://github.com/-o/r",
        "https://github.com/o/..",
        "https://github.com/o/r%00",
    ],
)
def test_parse_source_rechaza_lo_que_no_es_un_repositorio_de_github(url):
    with pytest.raises(GitHubImportError) as error:
        parse_source(url)

    assert error.value.code == 400


@pytest.mark.parametrize("folder", ["../fuera", "datos/../../fuera", "datos\\fuera", "C:/datos", "a\x00b"])
def test_parse_source_rechaza_carpetas_que_salen_del_repositorio(folder):
    with pytest.raises(GitHubImportError, match="folder"):
        parse_source("https://github.com/o/r", folder=folder)


@pytest.mark.parametrize("branch", ["../main", "-main", "/main", "ma in", "main;rm", "a" * 201])
def test_parse_source_rechaza_ramas_no_validas(branch):
    with pytest.raises(GitHubImportError, match="branch"):
        parse_source("https://github.com/o/r", branch=branch)


# ═══════════════════════════════════════════════════════════════════════════════
# 2. DESCARGA (GitHub simulado)
# ═══════════════════════════════════════════════════════════════════════════════


class FakeResponse:
    def __init__(self, status=200, chunks=(b"PK",), headers=None):
        self.status_code = status
        self._chunks = chunks
        self.headers = headers or {}

    def iter_content(self, chunk_size=1):
        yield from self._chunks

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def github(monkeypatch):
    """Sustituye ``requests.get``: ``github.answers`` son las respuestas en orden y ``github.urls`` las pedidas."""

    class Github:
        def __init__(self):
            self.answers = []
            self.urls = []

        def get(self, url, **kwargs):
            self.urls.append(url)
            assert kwargs.get("timeout"), "toda petición lleva timeout"
            if not self.answers:
                raise AssertionError(f"petición no simulada: {url}")
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

    fake = Github()
    monkeypatch.setattr(github_import.requests, "get", fake.get)
    return fake


def test_fetch_descarga_la_rama_por_defecto_del_repositorio(github):
    github.answers = [FakeResponse(chunks=(b"PK", b"\x03\x04"))]

    content = fetch_repository_zip(GitHubSource("o", "r"))

    assert content == b"PK\x03\x04"
    assert github.urls == ["https://codeload.github.com/o/r/zip/HEAD"]


def test_fetch_descarga_la_rama_indicada(github):
    github.answers = [FakeResponse()]

    fetch_repository_zip(GitHubSource("o", "r", "feature/jornadas"))

    assert github.urls == ["https://codeload.github.com/o/r/zip/refs/heads/feature/jornadas"]


def test_fetch_dice_que_el_repositorio_no_existe_o_es_privado(github):
    github.answers = [FakeResponse(status=404)]

    with pytest.raises(GitHubImportError) as error:
        fetch_repository_zip(GitHubSource("o", "r"))

    assert error.value.code == 404
    assert error.value.message == "The repository o/r does not exist or is private"
    assert len(github.urls) == 1


def test_fetch_distingue_una_rama_que_no_existe_de_un_repositorio_que_no_existe(github):
    github.answers = [FakeResponse(status=404), FakeResponse(status=200)]

    with pytest.raises(GitHubImportError) as error:
        fetch_repository_zip(GitHubSource("o", "r", "inventada"))

    assert error.value.code == 404
    assert error.value.message == "The branch 'inventada' does not exist in o/r"
    assert github.urls[1] == "https://api.github.com/repos/o/r"


def test_fetch_con_rama_y_repositorio_inexistente_o_privado_no_culpa_a_la_rama(github):
    github.answers = [FakeResponse(status=404), FakeResponse(status=404)]

    with pytest.raises(GitHubImportError, match="does not exist or is private"):
        fetch_repository_zip(GitHubSource("o", "r", "main"))


@pytest.mark.parametrize("status, headers", [(429, {}), (403, {"X-RateLimit-Remaining": "0"})])
def test_fetch_avisa_cuando_github_limita_las_peticiones(github, status, headers):
    github.answers = [FakeResponse(status=status, headers=headers)]

    with pytest.raises(GitHubImportError) as error:
        fetch_repository_zip(GitHubSource("o", "r"))

    assert error.value.code == 429
    assert "limiting" in error.value.message


def test_fetch_responde_502_si_github_falla(github):
    github.answers = [FakeResponse(status=500)]

    with pytest.raises(GitHubImportError) as error:
        fetch_repository_zip(GitHubSource("o", "r"))

    assert error.value.code == 502


@pytest.mark.parametrize("failure", [requests.ConnectionError(), requests.Timeout()])
def test_fetch_responde_502_si_no_hay_conexion_con_github(github, failure):
    github.answers = [failure]

    with pytest.raises(GitHubImportError) as error:
        fetch_repository_zip(GitHubSource("o", "r"))

    assert error.value.code == 502
    assert "not available" in error.value.message


def test_fetch_responde_502_si_falla_la_comprobacion_de_la_rama(github):
    github.answers = [FakeResponse(status=404), requests.ConnectionError()]

    with pytest.raises(GitHubImportError) as error:
        fetch_repository_zip(GitHubSource("o", "r", "main"))

    assert error.value.code == 502


def test_fetch_rechaza_un_repositorio_que_declara_ser_demasiado_grande_sin_descargarlo(github, monkeypatch):
    monkeypatch.setattr(github_import, "MAX_GITHUB_ZIP_SIZE", 10)
    github.answers = [FakeResponse(headers={"Content-Length": "11"}, chunks=())]

    with pytest.raises(GitHubImportError, match="too large"):
        fetch_repository_zip(GitHubSource("o", "r"))


def test_fetch_corta_la_descarga_aunque_la_cabecera_no_declare_el_tamano(github, monkeypatch):
    monkeypatch.setattr(github_import, "MAX_GITHUB_ZIP_SIZE", 10)
    github.answers = [FakeResponse(chunks=(b"x" * 6, b"x" * 6, b"x" * 6))]

    with pytest.raises(GitHubImportError, match="too large"):
        fetch_repository_zip(GitHubSource("o", "r"))


def test_fetch_acepta_un_repositorio_justo_en_el_limite(github, monkeypatch):
    monkeypatch.setattr(github_import, "MAX_GITHUB_ZIP_SIZE", 10)
    github.answers = [FakeResponse(chunks=(b"x" * 5, b"x" * 5))]

    assert fetch_repository_zip(GitHubSource("o", "r")) == b"x" * 10


def test_fetch_corta_una_descarga_que_tarda_demasiado(github, monkeypatch):
    monkeypatch.setattr(github_import, "DOWNLOAD_DEADLINE", -1)
    github.answers = [FakeResponse(chunks=(b"x",))]

    with pytest.raises(GitHubImportError) as error:
        fetch_repository_zip(GitHubSource("o", "r"))

    assert error.value.code == 504


@pytest.mark.parametrize("headers", [{}, {"X-RateLimit-Remaining": "12"}])
def test_fetch_no_presenta_como_limite_un_403_con_cuota_disponible(github, headers):
    github.answers = [FakeResponse(status=403, headers=headers)]

    with pytest.raises(GitHubImportError) as error:
        fetch_repository_zip(GitHubSource("o", "r"))

    assert error.value.code == 502


def test_fetch_no_encadena_el_error_de_red_para_no_registrar_la_url(github):
    github.answers = [requests.ConnectionError("https://codeload.github.com/o/r")]

    with pytest.raises(GitHubImportError) as error:
        fetch_repository_zip(GitHubSource("o", "r"))

    assert error.value.__cause__ is None
    assert error.value.__suppress_context__


@pytest.mark.parametrize(
    "folder, expected", [("./datos", "datos"), ("datos/./csv", "datos/csv"), ("datos//csv/", "datos/csv"), (".", "")]
)
def test_parse_source_normaliza_los_componentes_vacios_y_punto_de_la_carpeta(folder, expected):
    assert parse_source("https://github.com/o/r", folder=folder).folder == expected
