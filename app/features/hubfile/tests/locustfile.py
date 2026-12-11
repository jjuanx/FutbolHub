import random

from locust import HttpUser, TaskSet, between, task
from splent_framework.environment.host import get_host_for_locust_testing

FALLBACK_FILE_IDS = [1]


class HubfileBehavior(TaskSet):
    """Carga sobre visualización y descarga de ficheros (CSV de fútbol y UVL)."""

    def on_start(self):
        self.file_ids = list(FALLBACK_FILE_IDS)
        self.discover_files()

    def discover_files(self):
        """Descubre ficheros CSV de fútbol y UVL a través de Explore."""
        response = self.client.get(
            "/explore",
            params={"format": "json"},
            name="/explore [GET] file discovery",
        )
        if response.status_code != 200:
            return

        try:
            datasets = response.json()
        except ValueError:
            return

        file_ids = [f_item["id"] for ds in datasets for f_item in ds.get("files", []) if f_item.get("id")]
        if file_ids:
            self.file_ids = file_ids

    @task(8)
    def view_file(self):
        file_id = random.choice(self.file_ids)
        with self.client.get(f"/file/view/{file_id}", name="/file/view/[id]", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"File view failed: {response.status_code}")
                return
            try:
                payload = response.json()
            except ValueError:
                response.failure("File view did not return JSON")
                return
            if not payload.get("success"):
                response.failure(f"File view reported error: {payload.get('error')}")

    @task(2)
    def download_file(self):
        file_id = random.choice(self.file_ids)
        with self.client.get(f"/file/download/{file_id}", name="/file/download/[id]", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"File download failed: {response.status_code}")


class HubfileUser(HttpUser):
    tasks = [HubfileBehavior]
    wait_time = between(1, 3)
    host = get_host_for_locust_testing()
