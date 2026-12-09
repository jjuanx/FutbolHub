from locust import HttpUser, TaskSet, between, task
from splent_framework.environment.host import get_host_for_locust_testing


class ResultsfileBehavior(TaskSet):
    """Carga sobre la feature resultsfile de FutbolHub."""

    @task
    def index(self):
        with self.client.get("/resultsfile", name="/resultsfile", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"Resultsfile index failed: {response.status_code}")


class ResultsfileUser(HttpUser):
    tasks = [ResultsfileBehavior]
    wait_time = between(1, 3)
    host = get_host_for_locust_testing()
