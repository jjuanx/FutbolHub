import io
import random
import uuid
import zipfile

from locust import HttpUser, TaskSet, between, task
from splent_framework.environment.host import get_host_for_locust_testing
from splent_framework.locust.common import get_csrf_token

# Cuenta sembrada utilizada para la navegación autenticada y subidas temporales limpiables.
SEEDED_EMAIL = "user1@example.com"
SEEDED_PASSWORD = "1234"

# Valores de respaldo basados en ResultsFileSeeder (#23) y DataSetSeeder.
FALLBACK_FOOTBALL_DOIS = [
    "10.1234/laliga-2024-25",
    "10.1234/laliga-2023-24",
    "10.1234/premier-league-2024-25",
    "10.1234/serie-a-2023-24",
]
FALLBACK_DATASET_IDS = [1]

SAMPLE_FOOTBALL_CSV = (
    "jornada,fecha,local,visitante,goles_local,goles_visitante\n"
    "1,2024-08-15,Sevilla FC,Real Betis,2,1\n"
    "1,2024-08-16,Real Madrid,Valencia CF,3,0\n"
    "2,2024-08-23,Real Betis,Real Madrid,1,2\n"
    "2,2024-08-24,Valencia CF,Sevilla FC,0,0\n"
)


def build_sample_zip_bytes(csv_filename: str = "jornada_1.csv") -> bytes:
    """Genera en memoria un archivo ZIP válido con un CSV de resultados de fútbol."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(csv_filename, SAMPLE_FOOTBALL_CSV.encode("utf-8"))
    return buffer.getvalue()


class DatasetBehavior(TaskSet):
    """Carga sobre los flujos de datasets de FutbolHub (#55).

    Ejercita:
    - Visualización de la página del dataset de fútbol (con clasificación y partidos).
    - Descarga de datasets (ZIP) y de ficheros CSV individuales.
    - Endpoints de la API de datasets y estadísticas.
    - Subida y validación de un fichero CSV y de un ZIP en `/dataset/file/upload`
      (con limpieza posterior mediante `/dataset/file/delete` para no acumular basura).
    """

    def on_start(self):
        self.football_dois = list(FALLBACK_FOOTBALL_DOIS)
        self.football_file_ids = []
        self.download_dataset_ids = list(FALLBACK_DATASET_IDS)
        logged_in = self.login()
        self.discover_catalog()
        # Garantiza en smokes cortos que cada flujo clave (página, descargas y subidas CSV/ZIP)
        # se ejecuta al menos una vez antes de pasar al bucle de tareas aleatorias.
        self.view_football_dataset_page()
        self.download_dataset_zip()
        self.download_football_csv_file()
        if logged_in:
            self.upload_football_csv()
            self.upload_football_zip()

    def login(self) -> bool:
        with self.client.get("/login", name="/login [GET]", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"Login form failed: {response.status_code}")
                return False
            try:
                csrf_token = get_csrf_token(response)
            except ValueError:
                response.failure("CSRF token missing on /login")
                return False

        with self.client.post(
            "/login",
            name="/login [POST]",
            data={
                "email": SEEDED_EMAIL,
                "password": SEEDED_PASSWORD,
                "csrf_token": csrf_token,
            },
            catch_response=True,
        ) as response:
            if response.status_code != 200 or response.url.rstrip("/").endswith("/login"):
                response.failure(f"Login rejected or stayed on /login (status={response.status_code})")
                return False
        return True

    def discover_catalog(self):
        """Descubre datasets de fútbol y sus ficheros CSV a partir de los datos sembrados."""
        explore_resp = self.client.get(
            "/explore",
            params={"format": "json"},
            name="/explore [GET] catalog discovery",
        )
        if explore_resp.status_code == 200:
            try:
                datasets = explore_resp.json()
            except ValueError:
                datasets = []

            football_dois = []
            football_file_ids = []
            for ds in datasets:
                if ds.get("dataset_type") == "football":
                    doi = ds.get("dataset_doi")
                    if doi:
                        football_dois.append(doi)
                    for f_item in ds.get("files", []):
                        if f_item.get("id"):
                            football_file_ids.append(f_item["id"])
            if football_dois:
                self.football_dois = football_dois
            if football_file_ids:
                self.football_file_ids = football_file_ids

        api_resp = self.client.get("/api/v1/datasets/", name="/api/v1/datasets/")
        if api_resp.status_code == 200:
            try:
                items = api_resp.json().get("items", [])
            except ValueError:
                items = []
            dataset_ids = [item["dataset_id"] for item in items if item.get("dataset_id")]
            if dataset_ids:
                self.download_dataset_ids = dataset_ids

    @task(6)
    def view_football_dataset_page(self):
        """Página pública del dataset de fútbol (metadatos, clasificación y partidos)."""
        doi = random.choice(self.football_dois)
        with self.client.get(f"/doi/{doi}/", name="/doi/[football-doi]/", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"Football dataset page failed: {response.status_code}")

    @task(3)
    def list_own_datasets(self):
        with self.client.get("/dataset/list", name="/dataset/list", catch_response=True) as response:
            if response.status_code != 200 or "/login" in response.url:
                response.failure(f"Dataset list failed or redirected to login: {response.status_code}")

    @task(2)
    def api_list_and_stats(self):
        dataset_id = random.choice(self.download_dataset_ids)
        with self.client.get(
            f"/api/v1/datasets/{dataset_id}/stats",
            name="/api/v1/datasets/[id]/stats",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"Dataset stats failed: {response.status_code}")

    @task(2)
    def download_dataset_zip(self):
        """Descarga del paquete ZIP completo de un dataset."""
        dataset_id = random.choice(self.download_dataset_ids)
        with self.client.get(
            f"/dataset/download/{dataset_id}",
            name="/dataset/download/[id]",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"Dataset download failed: {response.status_code}")

    @task(2)
    def download_football_csv_file(self):
        """Descarga directa de un fichero CSV de resultados de fútbol."""
        if not self.football_file_ids:
            return
        file_id = random.choice(self.football_file_ids)
        with self.client.get(
            f"/file/download/{file_id}",
            name="/file/download/[csv-id]",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"CSV file download failed: {response.status_code}")

    @task(2)
    def open_upload_form(self):
        with self.client.get("/dataset/upload", name="/dataset/upload [GET]", catch_response=True) as response:
            if response.status_code != 200 or "/login" in response.url:
                response.failure(f"Upload form failed or redirected to login: {response.status_code}")

    @task(2)
    def upload_football_csv(self):
        """Sube y valida un fichero CSV de resultados de fútbol y limpia el temporal."""
        unique_name = f"locust_{uuid.uuid4().hex[:8]}.csv"
        files = {"file": (unique_name, SAMPLE_FOOTBALL_CSV.encode("utf-8"), "text/csv")}
        saved_filename = None
        with self.client.post(
            "/dataset/file/upload",
            files=files,
            name="/dataset/file/upload [CSV]",
            catch_response=True,
        ) as response:
            if response.status_code != 200 or "/login" in response.url:
                response.failure(f"CSV upload failed: {response.status_code}")
                return
            try:
                saved_filename = response.json().get("filename")
            except ValueError:
                response.failure("CSV upload did not return JSON")
                return

        if saved_filename:
            self.client.post(
                "/dataset/file/delete",
                json={"file": saved_filename},
                name="/dataset/file/delete [CSV cleanup]",
            )

    @task(1)
    def upload_football_zip(self):
        """Sube y valida un archivo ZIP con CSVs de fútbol y limpia los temporales."""
        unique_id = uuid.uuid4().hex[:8]
        zip_bytes = build_sample_zip_bytes(f"locust_zip_{unique_id}.csv")
        files = {"file": (f"season_{unique_id}.zip", zip_bytes, "application/zip")}
        saved_filenames = []
        with self.client.post(
            "/dataset/file/upload",
            files=files,
            name="/dataset/file/upload [ZIP]",
            catch_response=True,
        ) as response:
            if response.status_code != 200 or "/login" in response.url:
                response.failure(f"ZIP upload failed: {response.status_code}")
                return
            try:
                saved_filenames = response.json().get("filenames", [])
            except ValueError:
                response.failure("ZIP upload did not return JSON")
                return

        for fname in saved_filenames:
            self.client.post(
                "/dataset/file/delete",
                json={"file": fname},
                name="/dataset/file/delete [ZIP cleanup]",
            )


class DatasetUser(HttpUser):
    tasks = [DatasetBehavior]
    wait_time = between(1, 3)
    host = get_host_for_locust_testing()
