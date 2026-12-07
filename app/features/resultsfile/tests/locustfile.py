import random

from locust import HttpUser, TaskSet, between, task
from splent_framework.environment.host import get_host_for_locust_testing

FALLBACK_FOOTBALL_DOIS = [
    "10.1234/laliga-2024-25",
    "10.1234/laliga-2023-24",
    "10.1234/premier-league-2024-25",
    "10.1234/serie-a-2023-24",
]


class ResultsfileBehavior(TaskSet):
    """Carga sobre la feature resultsfile y el acceso a datasets de fútbol sembrados."""

    @task(2)
    def index(self):
        with self.client.get("/resultsfile", name="/resultsfile", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"Resultsfile index failed: {response.status_code}")

    @task(3)
    def view_seeded_football_season(self):
        doi = random.choice(FALLBACK_FOOTBALL_DOIS)
        with self.client.get(f"/doi/{doi}/", name="/doi/[football-doi]/", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"Football dataset view failed: {response.status_code}")


class ResultsfileUser(HttpUser):
    tasks = [ResultsfileBehavior]
    wait_time = between(1, 3)
    host = get_host_for_locust_testing()
